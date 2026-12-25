"""One-time check: which leagues does Polymarket US cover, and can past NHL, NBA and college prices be read for free?

Uses only the public read-only price pages (no account, no key, no betting). Writes polymarket_probe.txt and changes
nothing else. Each check stands alone, so one failure never hides the others. A refusal is reported, not worked around.
"""
import csv
import re
import time
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

BASE = "https://gateway.polymarket.us"
ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}
DATE = re.compile(r"^(.+?)-([a-z0-9]+)-([a-z0-9]+)-(\d{4}-\d\d-\d\d)$")
OUT = []


def say(s=""):
    print(s)
    OUT.append(str(s))


def get(path, **p):
    time.sleep(0.25)
    r = requests.get(BASE + path, params=p, headers=UA, timeout=40)
    if r.status_code == 429:                                # asked to slow down: wait once, then accept the answer
        time.sleep(20)
        r = requests.get(BASE + path, params=p, headers=UA, timeout=40)
    r.raise_for_status()
    return r.json()


def check(title, fn, *a):
    say(f"\n{title}")
    try:
        return fn(*a)
    except Exception as e:
        say(f"  FAILED {type(e).__name__} {str(e)[:160]}")


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def leagues():
    L = []
    for off in range(0, 500, 50):
        j = get("/v2/leagues", limit=50, offset=off).get("leagues") or []
        L += j
        if len(j) < 50:
            break
    say(f"  {len(L)} leagues")
    for x in L:
        say(f"  {x.get('slug')} | {x.get('name')} | operational: {x.get('isOperational')}")
    return L


def pick(L, sport):
    """The league for a sport, by slug or name. Prints what it chose, so a wrong match is visible."""
    want = {"NHL": ("nhl",), "NBA": ("nba",), "NCAAB": ("cbb", "ncaab", "ncaamb", "cbbm", "mcbb", "ncaam")}[sport]
    for x in L:
        if (x.get("slug") or "").lower() in want or (x.get("abbreviation") or "").lower() in want:
            return x["slug"]
    if sport == "NCAAB":
        for x in L:
            n = (x.get("name") or "").lower()
            if ("college" in n or "ncaa" in n) and "basketball" in n and "women" not in n:
                return x["slug"]
    return None


def events(slug):
    """Posted games in a league, the market types on them, and how the winner market is named."""
    E = []
    for off in range(0, 1000, 50):
        j = get(f"/v2/leagues/{slug}/events", limit=50, offset=off).get("events") or []
        new = [e for e in j if e.get("id") not in {x.get("id") for x in E}]
        E += new
        if len(j) < 50 or not new:
            break
    st = sorted(e.get("startTime") or e.get("startDate") or "" for e in E)
    say(f"  league '{slug}': {len(E)} games posted, {sum(bool(e.get('closed')) for e in E)} already closed"
        + (f", from {st[0][:16]} to {st[-1][:16]}" if E else ""))
    types, prefix, teams = Counter(), Counter(), set()
    for e in E:
        for m in e.get("markets") or []:
            types[m.get("sportsMarketType") or "?"] += 1
            x = DATE.match(m.get("slug") or "")
            if x:
                prefix[x.group(1)] += 1
                teams |= {x.group(2), x.group(3)}
    say(f"  market types: {dict(types.most_common(12))}")
    say(f"  slug starts: {dict(prefix.most_common(5))}")
    if teams:
        say(f"  team codes: {' '.join(sorted(teams))[:900]}")
    if E:
        e = E[0]
        say(f"  example game: {e.get('title')} | {e.get('slug')} | start {e.get('startTime')}")
        for m in (e.get("markets") or [])[:6]:
            sides = "; ".join(f"{s.get('description')} {s.get('price')} (yes side: {s.get('long')})" for s in m.get("marketSides") or [])
            say(f"    {m.get('sportsMarketType')} | {m.get('slug')} | {sides}")
    return prefix.most_common(1)[0][0] if prefix else None


def history(symbol, start=None):
    if start:
        p = {"timestamp.startTimestamp": start - 6 * 3600, "timestamp.endTimestamp": start, "fidelity": 1}
    else:
        p = {"fixedInterval": "INTERVAL_ALL", "fidelity": 180}
    return get("/v1/price-history", symbol=symbol, **p).get("history") or []


def spread_out(L, n):
    return L if len(L) <= n else [L[int(i * (len(L) - 1) / (n - 1))] for i in range(n)]


def nhl_past(prefix):
    """Last price before puck drop on past NHL games, compared with the result."""
    G = [g for g in rows("nhl_1p_games.csv") if g["away_final"] and g["home_final"] and g["start_utc"]]
    for label, lo, hi in (("Last season (Nov 2025 to Apr 2026)", "2025-11-01", "2026-04-30"), ("This season", "2026-09-15", "2027-07-01")):
        S = spread_out([g for g in G if lo <= g["date_et"] <= hi], 40)
        found, fav_ok, spread, miss = 0, 0, [], []
        for g in S:
            slug = f"{prefix}-{g['away'].lower()}-{g['home'].lower()}-{g['date_et']}"
            t = int(datetime.fromisoformat(g["start_utc"].replace("Z", "+00:00")).timestamp())
            try:
                h = [x for x in history(slug, t) if x.get("longPrice") is not None and int(x["timestamp"]) <= t]
            except requests.HTTPError as e:
                miss.append(f"{slug} ({e.response.status_code})")
                continue
            if not h:
                miss.append(slug)
                continue
            last = max(h, key=lambda x: int(x["timestamp"]))
            p, won = float(last["longPrice"]), int(g["away_final"]) > int(g["home_final"])
            found += 1
            fav_ok += (p > 0.5) == won
            if last.get("shortPrice") is not None:
                spread.append(p + float(last["shortPrice"]) - 1)
            if found <= 4:
                say(f"    {slug}: yes price {p:.2f} before puck drop, away team {'won' if won else 'lost'}")
        say(f"  {label}: prices found for {found} of {len(S)} sampled games")
        if found:
            say(f"    reading 'yes' as the away team, the favorite won {fav_ok} of {found} (well under half would mean yes is the home team)")
        if spread:
            say(f"    average cost built into the two prices: {100 * sum(spread) / len(spread):.1f} cents")
        if miss:
            say(f"    not found, e.g.: {', '.join(miss[:6])}")


def nba_past(prefix):
    ab = {r["id"]: r["abbr"].lower() for r in rows("nba_season_teams.csv")}
    fix = {"gs": "gsw", "ny": "nyk", "no": "nop", "sa": "sas", "utah": "uta", "wsh": "was"}
    for label, path in (("Last season", "nba_hist_games.csv"), ("This season", "nba_season_games.csv")):
        G = [g for g in rows(path) if g["home_score"] and g["date_et"] >= "2025-11-01" and g["away_id"] in ab and g["home_id"] in ab]
        S, found, miss = spread_out(sorted(G, key=lambda g: g["date_et"]), 30), 0, []
        for g in S:
            a, h = ab[g["away_id"]], ab[g["home_id"]]
            ok = False
            for x, y in dict.fromkeys(((fix.get(a, a), fix.get(h, h)), (a, h))):
                try:
                    ok = bool(history(f"{prefix}-{x}-{y}-{g['date_et']}"))
                except requests.HTTPError:
                    ok = False
                if ok:
                    break
            found += ok
            if not ok:
                miss.append(f"{a}-{h}-{g['date_et']}")
        say(f"  {label}: prices found for {found} of {len(S)} sampled games" + (f"; not found, e.g.: {', '.join(miss[:6])}" if miss else ""))


def main():
    say(f"Polymarket US check, {datetime.now(ET):%Y-%m-%d %I:%M %p} ET")
    L = check("1. Leagues covered", leagues) or []
    pre = {}
    for sport in ("NHL", "NBA", "NCAAB"):
        slug = pick(L, sport)
        if not slug:
            say(f"\n2. {sport}: no matching league in the list above")
            continue
        pre[sport] = check(f"2. {sport}: games posted now", events, slug)
    say("\nThe past-price checks build each game's name the way the posted games are named (or 'aec-<league>' if none are posted).")
    check("3. NHL past prices", nhl_past, pre.get("NHL") or "aec-nhl")
    check("4. NBA past prices", nba_past, pre.get("NBA") or "aec-nba")
    open("polymarket_probe.txt", "w", encoding="utf-8").write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
