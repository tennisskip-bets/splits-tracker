"""Test: when our NHL model disagreed with the market in past games, who was right?

Step 1 reads Polymarket US winner prices (public, read-only, no account) for every NHL game since November 2025 and saves
them in nhl_market_prices.csv. Games already saved are not asked for again. Step 2 replays our model for the same games,
each one using only earlier results and the settings fitted on 2024-25, and writes nhl_market_test.txt.
Changes no tracker file. Rules below were fixed on 2026-12-25, before any of these prices had been compared with the model.
"""
import csv
import json
import math
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import nhl_model as nm

ET = ZoneInfo("America/New_York")
URL = "https://gateway.polymarket.us/v1/price-history"
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}
PRICES, REPORT, FROM = "nhl_market_prices.csv", "nhl_market_test.txt", "2025-11-01"
CODE = {"TBL": "tb", "LAK": "la", "NJD": "nj", "SJS": "sj", "NSH": "nas", "MTL": "mon", "VGK": "veg", "WSH": "was"}
FIELDS = ["game_id", "date", "away", "home", "slug", "status", "close_away", "close_home", "close_min", "early_away", "early_home", "early_min"]
CLOSE_MAX = 180          # the closing price must be from the last 3 hours before puck drop
EARLY = (480, 1440)      # the early price: latest one at least 8 hours before puck drop
MAX_COST = 0.08          # skip games where the two prices add up to more than 1.08 (nobody was really trading)
BANDS = (("0-2.9%", 0, .03), ("3-5.9%", .03, .06), ("6-9.9%", .06, .10), ("10%+", .10, 99))   # same as the NHL page
OUT = []


def say(s=""):
    print(s)
    OUT.append(str(s))


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- step 1: prices
def pull(symbol, start):
    import requests
    p = {"symbol": symbol, "timestamp.startTimestamp": start - 86340, "timestamp.endTimestamp": start, "fidelity": 1}
    for wait in (0, 8, 25):
        time.sleep(wait + 0.3)
        r = requests.get(URL, params=p, headers=UA, timeout=40)
        if r.status_code != 429 and r.status_code < 500:
            break
    if r.status_code in (400, 404):
        return []
    r.raise_for_status()
    return r.json().get("history") or []


def one(g):
    start = int(datetime.fromisoformat(g["start_utc"].replace("Z", "+00:00")).timestamp())
    base = f"aec-nhl-{CODE.get(g['away'], g['away'].lower())}-{CODE.get(g['home'], g['home'].lower())}-{g['date_et']}"
    row = {"game_id": g["game_id"], "date": g["date_et"], "away": g["away"], "home": g["home"], "slug": base, "status": "none"}
    try:
        for slug in (base, base + "-v2"):
            h = []
            for x in pull(slug, start):
                a, b, t = fl(x.get("longPrice")), fl(x.get("shortPrice")), int(x["timestamp"])
                if a and b and 0 < a < 1 and 0 < b < 1 and t <= start:
                    h.append((t, a, b))
            if h:
                h.sort()
                c = h[-1]
                row.update(slug=slug, status="ok", close_away=c[1], close_home=c[2], close_min=(start - c[0]) // 60)
                e = [x for x in h if EARLY[0] * 60 <= start - x[0] <= EARLY[1] * 60]
                if e:
                    row.update(early_away=e[-1][1], early_home=e[-1][2], early_min=(start - e[-1][0]) // 60)
                break
    except Exception as e:
        row["status"] = f"error {type(e).__name__} {str(e)[:60]}"
    return row


def fetch(games):
    have = {}
    if os.path.exists(PRICES):
        have = {r["game_id"]: r for r in csv.DictReader(open(PRICES, encoding="utf-8", newline="")) if not r["status"].startswith("error")}
    todo = [g for g in games if g["game_id"] not in have]
    print(f"{len(have)} games already saved, {len(todo)} to ask for")
    for i in range(0, len(todo), 80):
        with ThreadPoolExecutor(4) as ex:
            part = list(ex.map(one, todo[i:i + 80]))
        have.update({r["game_id"]: r for r in part})
        with open(PRICES, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, FIELDS, restval="")
            w.writeheader()
            w.writerows(sorted(have.values(), key=lambda r: (r["date"], str(r["game_id"]))))
        print(i + len(part), sum(r["status"] == "ok" for r in have.values()), "found")
        if all(r["status"].startswith("error") for r in part):
            print("Stopping: every request in this batch failed.", part[0]["status"])
            break
    return have


# ---------------------------------------------------------------- step 2: our model against those prices
def logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def trust(R):
    """Best share of our disagreement to believe: 0 = the market alone, 1 = our model alone. (share, low, high)"""
    X = [(logit(r["mkt"]), logit(r["mod"]) - logit(r["mkt"]), r["y"]) for r in R]
    w = 0.0
    for _ in range(60):
        g = h = 0.0
        for o, d, y in X:
            p = 1 / (1 + math.exp(-(o + w * d)))
            g += (y - p) * d
            h += p * (1 - p) * d * d
        if not h:
            return None
        step = max(-1, min(1, g / h))
        w += step
        if abs(step) < 1e-9:
            break
    se = 1 / math.sqrt(h)
    return w, w - 1.96 * se, w + 1.96 * se


def ll(R, k):
    return sum(nm._ll(r[k], r["y"]) for r in R) / len(R)


def tally(B):
    """B = [(won, decimal price)] at one unit each."""
    n = len(B)
    if not n:
        return "no games"
    w = sum(b[0] for b in B)
    L = [(d - 1) if won else -1 for won, d in B]
    u, m = sum(L), sum(L) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in L) / n) if n > 1 else 0
    need = sum(1 / d for _, d in B) / n
    roi, e = 100 * m, 196 * sd / math.sqrt(n)
    return (f"{w}-{n - w}, won {100 * w / n:.1f}%, needed {100 * need:.1f}%, {u:+.1f} units, return {roi:+.1f}% "
            f"(likely range {roi - e:+.0f}% to {roi + e:+.0f}%)" + (" small sample" if n < 30 else ""))


def replay():
    P = json.load(open(nm.PARAMS))["params"]
    rows = nm.finals()
    xg = nm.load_xg()
    for y, r, f in nm.snapshots(rows, xg):
        if r["date_et"] >= FROM:
            lh, la = nm.lambdas(f, P)
            yield r, nm.probs(lh, la, P["rho"], P["e"])["p_away"]


def report(have):
    R, stale, wide = [], 0, 0
    for g, pa in replay():
        q = have.get(g["game_id"])
        if not q or q["status"] != "ok":
            continue
        a, b = fl(q["close_away"]), fl(q["close_home"])
        if fl(q["close_min"]) > CLOSE_MAX:
            stale += 1
            continue
        if not -0.02 <= a + b - 1 <= MAX_COST:
            wide += 1
            continue
        x = {"g": g, "season": g["season"], "mod": pa, "mkt": a / (a + b), "a": a, "b": b, "y": int(int(g["away_final"]) > int(g["home_final"]))}
        ea, eb = fl(q["early_away"]), fl(q["early_home"])
        if ea and eb and -0.02 <= ea + eb - 1 <= MAX_COST:
            x["early"] = ea / (ea + eb)
        R.append(x)
    ok = sum(r["status"] == "ok" for r in have.values())
    err = sum(r["status"].startswith("error") for r in have.values())
    say(f"NHL model against Polymarket prices, run {datetime.now(ET):%Y-%m-%d %I:%M %p} ET")
    say(f"Games asked for: {len(have)}. Prices found: {ok}. Errors: {err}. Left out: {stale} with an old last price, {wide} with prices too far apart.")
    say(f"Games tested: {len(R)}" + (f", {R[0]['g']['date_et']} to {R[-1]['g']['date_et']}. Average cost in the two prices: {100 * sum(r['a'] + r['b'] - 1 for r in R) / len(R):.1f} cents." if R else ""))
    if err:
        say("Example error: " + next(r["status"] for r in have.values() if r["status"].startswith("error")))
    if len(R) < 50:
        say("Too few games to test.")
        return
    groups = [("All games", R)] + [(f"{n} season", [r for r in R if r["season"] == s]) for s, n in (("2025", "2025-26"), ("2026", "2026-27"))]
    say("\n1. CHECK: is the price data read the right way round?")
    for lo, hi in ((0, .35), (.35, .45), (.45, .55), (.55, .65), (.65, 1.01)):
        S = [r for r in R if lo <= r["mkt"] < hi]
        if S:
            say(f"  Market gave the away team {100 * lo:.0f}-{min(100, 100 * hi):.0f}%: {len(S)} games, average {100 * sum(r['mkt'] for r in S) / len(S):.1f}%, actually won {100 * sum(r['y'] for r in S) / len(S):.1f}%")
    say("\n2. WHO WAS CLOSER? (log loss, lower is better)")
    for n, S in groups:
        if len(S) >= 30:
            say(f"  {n}: market {ll(S, 'mkt'):.4f}, our model {ll(S, 'mod'):.4f} ({len(S)} games)")
    say("\n3. HOW MUCH OF OUR DISAGREEMENT TO BELIEVE (0% = trust the market, 100% = trust our model)")
    for n, S in groups:
        t = trust(S) if len(S) >= 30 else None
        if t:
            say(f"  {n}: {100 * t[0]:.0f}% (likely range {100 * t[1]:.0f}% to {100 * t[2]:.0f}%)")
    say("\n4. BETTING OUR EDGE (one unit on the side with the bigger edge, at the last price before puck drop, before fees)")
    B = {}
    for r in R:
        da, db = 1 / r["a"], 1 / r["b"]
        ea, eb = r["mod"] * da - 1, (1 - r["mod"]) * db - 1
        e, won, d = (ea, r["y"], da) if ea >= eb else (eb, 1 - r["y"], db)
        if e > 0:
            band = next(b for b, lo, hi in BANDS if lo <= e < hi)
            for k in ((band,), ("all",), (band, r["season"]), (band, "dog" if d >= 2 else "fav")):
                B.setdefault(k, []).append((won, d))
    say(f"  Every edge: {tally(B.get(('all',), []))}")
    for b, _, _ in BANDS:
        say(f"  Edge {b}: {tally(B.get((b,), []))}")
        for k, n in (("2025", "2025-26"), ("2026", "2026-27"), ("dog", "price 2.00+"), ("fav", "price under 2.00")):
            say(f"      {n}: {tally(B.get((b, k), []))}")
    say("\n5. DID THE PRICE MOVE TOWARD OUR NUMBER? (from 8+ hours before puck drop to the last price)")
    E = [r for r in R if "early" in r]
    for n, cut in (("Any disagreement", 0), ("Disagreed by 3+ points", .03), ("Disagreed by 6+ points", .06)):
        M = [(r["mkt"] - r["early"]) * (1 if r["mod"] > r["early"] else -1) for r in E if abs(r["mod"] - r["early"]) >= cut]
        if M:
            m = sum(M) / len(M)
            se = math.sqrt(sum((x - m) ** 2 for x in M) / len(M)) / math.sqrt(len(M))
            say(f"  {n}: toward us {sum(x > 0.0025 for x in M)}, away {sum(x < -0.0025 for x in M)}, flat {sum(abs(x) <= 0.0025 for x in M)}; average {100 * m:+.2f} points (likely range {100 * (m - 1.96 * se):+.2f} to {100 * (m + 1.96 * se):+.2f})")
    say("\n6. YOUR MONEYLINE SYSTEMS AT THESE PRICES (before fees)")
    for code, team, lo, hi, lab in (("S1", "CAR", 1.01, 2.0, "Carolina at 1.01-2.00"), ("S3", "MTL", 2.0, 99, "Montreal at 2.00+")):
        for n, S in groups:
            X = []
            for r in S:
                if team in (r["g"]["away"], r["g"]["home"]):
                    aw = r["g"]["away"] == team
                    d = 1 / (r["a"] if aw else r["b"])
                    if lo <= d <= hi:
                        X.append((r["y"] if aw else 1 - r["y"], d))
            say(f"  {code} {lab}, {n.lower()}: {tally(X)}")


def main():
    games = [g for g in nm.finals() if g["date_et"] >= FROM]
    have = fetch(games)
    report(have)
    open(REPORT, "w", encoding="utf-8").write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
