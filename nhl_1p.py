"""NHL first-period goals model: expected 1P goals (lambda) -> P(over 0.5 / 1.5 / 2.5) and fair decimal prices.

Run by .github/workflows/nhl_1p.yml. Everything is automatic:
  python nhl_1p.py update   -> backfills history the first time, adds new finished games, fits the model once,
                               prices today's slate, freezes each game's numbers at puck drop, grades finished games.
  python nhl_1p.py fit      -> refit the frozen parameters on demand (normally never needed).

Data (all free, public):
  - NHL API (api-web.nhle.com): schedule, scoring by period, final scores.
  - MoneyPuck season CSVs: team xG for/against and goalie goals vs expected goals.
  - DailyFaceoff starting goalies page: projected / confirmed starters.
  - ESPN NHL scoreboard: full-game total and over/under prices (market anchor).
If any source is down or changes format, that part is skipped and the card says so; the rest still runs.

Model (parameters fitted on 2024-25, tested on 2025-26, then frozen in nhl_1p_params.json):
  team lambda  = league home/away 1P rate x attack x opponent defence x back-to-back factors,
                 attack/defence = shrunk blend of 1P goals and full-game goals (and MoneyPuck xG live),
                 goalie factor from the starter's goals vs expected goals (shrunk, capped).
  market lambda = full-game mean implied by the vig-free total x first-period share of goals.
  final lambda  = 50/50 blend of market and team when a market total exists, else team.
Each variant is logged separately so the results page shows which one actually grades best.
"""
import csv
import io
import json
import math
import os
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

ET = ZoneInfo("America/New_York")
GAMES = "nhl_1p_games.csv"
PREDS = "nhl_1p_preds.csv"
PARAMS = "nhl_1p_params.json"
STATUS = "nhl_1p_status.json"

SCORE_URL = "https://api-web.nhle.com/v1/score/{d}"
SCHED_URL = "https://api-web.nhle.com/v1/schedule/{d}"
MP_URL = "https://moneypuck.com/moneypuck/playerData/seasonSummary/{y}/regular/{kind}.csv"
ESPN_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates={ymd}"
DFO_URL = "https://www.dailyfaceoff.com/starting-goalies/{d}"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"}

FIRST_SEASON = 2023          # 2023-24 is used only as the prior for 2024-25
FIT_SEASON, TEST_SEASON = 2024, 2025

# Fixed before looking at any results (not tuned):
LEAGUE_PRIOR_GAMES = 100     # early-season league rates lean on last season until ~100 games are played
GOALIE_K = 25.0              # goalie shrinkage, in expected goals faced
GOALIE_CAP = (0.85, 1.15)
MARKET_WEIGHT = 0.5          # blend weight on the market lambda when a total exists
XG_WEIGHT = 0.5              # live: full-game component = 50% goals ratio + 50% MoneyPuck xG ratio

GAME_FIELDS = ["game_id", "season", "date_et", "start_utc", "away", "home", "state",
               "away_1p", "home_1p", "away_final", "home_final", "ok", "away_reg", "home_reg", "last_period"]
PRED_FIELDS = ["game_id", "date_et", "start_et", "away", "home",
               "away_goalie", "away_goalie_status", "away_gfac", "home_goalie", "home_goalie_status", "home_gfac",
               "b2b_away", "b2b_home", "lam_team_goals", "lam_team_xg", "mkt_total", "mkt_over", "mkt_under",
               "mkt_book", "lam_mkt", "lam_final", "p_o05", "p_o15", "p_o25", "fair_o15", "fair_u15",
               "first_seen_et", "updated_et", "frozen", "away_1p", "home_1p", "total_1p"]

TEAM_NAMES = {
    "ANA": "Anaheim Ducks", "BOS": "Boston Bruins", "BUF": "Buffalo Sabres", "CAR": "Carolina Hurricanes",
    "CBJ": "Columbus Blue Jackets", "CGY": "Calgary Flames", "CHI": "Chicago Blackhawks", "COL": "Colorado Avalanche",
    "DAL": "Dallas Stars", "DET": "Detroit Red Wings", "EDM": "Edmonton Oilers", "FLA": "Florida Panthers",
    "LAK": "Los Angeles Kings", "MIN": "Minnesota Wild", "MTL": "Montreal Canadiens", "NJD": "New Jersey Devils",
    "NSH": "Nashville Predators", "NYI": "New York Islanders", "NYR": "New York Rangers", "OTT": "Ottawa Senators",
    "PHI": "Philadelphia Flyers", "PIT": "Pittsburgh Penguins", "SEA": "Seattle Kraken", "SJS": "San Jose Sharks",
    "STL": "St. Louis Blues", "TBL": "Tampa Bay Lightning", "TOR": "Toronto Maple Leafs", "UTA": "Utah Mammoth",
    "VAN": "Vancouver Canucks", "VGK": "Vegas Golden Knights", "WPG": "Winnipeg Jets", "WSH": "Washington Capitals",
}
ALIASES = {"L.A": "LAK", "LA": "LAK", "N.J": "NJD", "NJ": "NJD", "S.J": "SJS", "SJ": "SJS", "T.B": "TBL",
           "TB": "TBL", "UTAH": "UTA", "UTA": "UTA", "ARI": "UTA", "MON": "MTL", "WAS": "WSH", "VEG": "VGK",
           "CLB": "CBJ", "NAS": "NSH", "CAL": "CGY"}


# ----------------------------------------------------------------------------------------------- helpers
SESSION = requests.Session()
SESSION.headers.update(UA)


def fetch_json(url):
    r = SESSION.get(url, timeout=25)
    r.raise_for_status()
    return r.json()


def fetch_text(url):
    r = SESSION.get(url, timeout=25)
    r.raise_for_status()
    return r.text


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    os.replace(tmp, path)


def num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def team_code(x):
    if isinstance(x, dict):
        x = x.get("abbrev") or x.get("abbreviation") or x.get("default")
        if isinstance(x, dict):
            x = x.get("default")
    x = str(x or "").strip().upper()
    return ALIASES.get(x, x)


def norm_name(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s).strip()


NAME_TO_CODE = {norm_name(v): k for k, v in TEAM_NAMES.items()}
NAME_TO_CODE.update({norm_name("Utah Hockey Club"): "UTA", norm_name("Utah HC"): "UTA",
                     norm_name("Montréal Canadiens"): "MTL", norm_name("St Louis Blues"): "STL"})


def code_from_name(s):
    n = norm_name(s)
    if n in NAME_TO_CODE:
        return NAME_TO_CODE[n]
    for full, code in NAME_TO_CODE.items():        # nickname or city alone ("Maple Leafs", "toronto-maple-leafs")
        if n and (n.replace("-", " ") in full or full.split()[-1] == n.split()[-1]):
            return code
    return None


def utc_to_et(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(ET)
    except ValueError:
        return None


def fmt_et(dt):
    return dt.strftime("%Y-%m-%d %H:%M") if dt else ""


def pois_over(lam):
    """P(N>=1), P(N>=2), P(N>=3) for Poisson(lam)."""
    e = math.exp(-lam)
    p0, p1, p2 = e, lam * e, lam * lam / 2 * e
    return 1 - p0, 1 - p0 - p1, 1 - p0 - p1 - p2


def pois_cdf(k, mu):
    if k < 0:
        return 0.0
    term = s = math.exp(-mu)
    for i in range(1, k + 1):
        term *= mu / i
        s += term
    return s


def american_to_prob(a):
    a = num(a)
    if a is None or abs(a) < 100:
        return None
    return -a / (-a + 100) if a < 0 else 100 / (a + 100)


def implied_mean(line, over_price=None, under_price=None):
    """Full-game expected goals implied by a total and its prices (vig removed), assuming Poisson."""
    po, pu = american_to_prob(over_price), american_to_prob(under_price)
    target = 0.5 if po is None or pu is None else po / (po + pu)
    lo, hi = 1.0, 14.0
    for _ in range(60):
        mu = (lo + hi) / 2
        if abs(line - round(line)) < 1e-9:              # whole number: pushes removed
            over, under = 1 - pois_cdf(int(line), mu), pois_cdf(int(line) - 1, mu)
            p = over / (over + under)
        else:
            p = 1 - pois_cdf(math.floor(line), mu)
        lo, hi = (mu, hi) if p < target else (lo, mu)
    return (lo + hi) / 2


def season_dates(y, today):
    d, end = date(y, 10, 1), min(date(y + 1, 4, 22), today)
    while d <= end:
        yield d
        d += timedelta(days=1)


# ----------------------------------------------------------------------------------------------- NHL games
def parse_score_game(g):
    """One game from api-web /v1/score/{date} -> row dict, or None for non-regular-season games."""
    if g.get("gameType") not in (2, "2"):
        return None
    try:
        gid = str(g["id"])
        away, home = team_code(g["awayTeam"]), team_code(g["homeTeam"])
    except (KeyError, TypeError):
        return None
    start = g.get("startTimeUTC") or ""
    et = utc_to_et(start)
    day = g.get("gameDate") or (et.strftime("%Y-%m-%d") if et else "")
    state = str(g.get("gameState") or "")
    a1 = h1 = ar = hr = 0
    pa = ph = 0
    goals = g.get("goals") or []
    for gl in goals:
        pd = gl.get("periodDescriptor") or {}
        per = pd.get("number", gl.get("period"))
        sa, sh = gl.get("awayScore"), gl.get("homeScore")
        side = None
        if sa is not None and sh is not None:
            side = "a" if sa > pa else ("h" if sh > ph else None)
            pa, ph = sa, sh
        if side is None:
            side = {away: "a", home: "h"}.get(team_code(gl.get("teamAbbrev")))
        if str(per) == "1":
            if side == "a":
                a1 += 1
            elif side == "h":
                h1 += 1
        if str(per) in ("1", "2", "3"):
            if side == "a":
                ar += 1
            elif side == "h":
                hr += 1
    af, hf = (g.get("awayTeam") or {}).get("score"), (g.get("homeTeam") or {}).get("score")
    final = state in ("FINAL", "OFF")
    ok = "1"
    if final and (af or 0) + (hf or 0) > 0 and not goals:
        ok = "0"                                     # final with goals but no goal list: 1P unknown
    return {"game_id": gid, "season": gid[:4], "date_et": day, "start_utc": start, "away": away, "home": home,
            "state": state, "away_1p": a1 if final else "", "home_1p": h1 if final else "",
            "away_final": af if final else "", "home_final": hf if final else "", "ok": ok,
            "away_reg": ar if final else "", "home_reg": hr if final else "",
            "last_period": (((g.get("gameOutcome") or {}).get("lastPeriodType") or
                             ("REG" if ar != hr else "OT")) if final else "")}


def pull_dates(dates, games):
    n_new = 0
    for d in dates:
        try:
            data = fetch_json(SCORE_URL.format(d=d.isoformat()))
        except Exception as e:
            print(f"score {d}: skipped ({str(e)[:100]})")
            continue
        for g in data.get("games") or []:
            row = parse_score_game(g)
            if row:
                if row["game_id"] not in games:
                    n_new += 1
                old = games.get(row["game_id"])
                if old and old.get("state") in ("FINAL", "OFF") and row["state"] not in ("FINAL", "OFF"):
                    continue
                games[row["game_id"]] = row
        time.sleep(0.05)
    return n_new


def load_games():
    return {r["game_id"]: r for r in read_csv(GAMES)}


def save_games(games):
    rows = sorted(games.values(), key=lambda r: (r["start_utc"], r["game_id"]))
    write_csv(GAMES, rows, GAME_FIELDS)


def current_season(today):
    return today.year if today.month >= 8 else today.year - 1


def backfill_if_needed(games, today):
    have = {int(r["season"]) for r in games.values() if r.get("season")}
    cur = current_season(today)
    for y in range(FIRST_SEASON, cur + 1):
        if y in have:
            continue
        print(f"backfilling season {y}-{str(y + 1)[2:]} ...")
        n = pull_dates(list(season_dates(y, today)), games)
        print(f"  {n} games added")
    # one-time: re-pull finished games saved before regulation scores were added (for the game model)
    need = sorted({r["date_et"] for r in games.values() if r["state"] in ("FINAL", "OFF") and r.get("date_et")
                   and r.get("home_reg") in (None, "")})
    if need:
        print(f"adding regulation scores for {len(need)} past dates ...")
        pull_dates([date.fromisoformat(d) for d in need], games)
    # catch up any days missed since the last finished game (e.g. if runs were paused)
    done = [r["date_et"] for r in games.values() if r["state"] in ("FINAL", "OFF") and r["date_et"]]
    start = max(date.fromisoformat(max(done)) - timedelta(days=1), today - timedelta(days=60)) if done else today
    pull_dates([start + timedelta(days=i) for i in range((today - start).days + 1)], games)


def finals(games):
    out = []
    for r in games.values():
        if r["state"] in ("FINAL", "OFF") and r["ok"] == "1" and r["away_1p"] != "":
            out.append(r)
    out.sort(key=lambda r: (r["date_et"], r["start_utc"]))
    return out


# ----------------------------------------------------------------------------------------------- features
def season_totals(rows):
    """Per-team and league totals from a list of finished games."""
    T, L = {}, {"n": 0, "h1": 0, "a1": 0, "full": 0}
    for r in rows:
        a1, h1, af, hf = int(r["away_1p"]), int(r["home_1p"]), int(r["away_final"]), int(r["home_final"])
        for t, gf1, ga1, gff, gaf in ((r["home"], h1, a1, hf, af), (r["away"], a1, h1, af, hf)):
            s = T.setdefault(t, {"gp": 0, "gf1": 0, "ga1": 0, "gff": 0, "gaf": 0})
            s["gp"] += 1
            s["gf1"] += gf1
            s["ga1"] += ga1
            s["gff"] += gff
            s["gaf"] += gaf
        L["n"] += 1
        L["h1"] += h1
        L["a1"] += a1
        L["full"] += af + hf
    return T, L


def prior_from_season(rows):
    """Last season's league rates and each team's raw attack/defence ratios."""
    T, L = season_totals(rows)
    if not L["n"]:
        return None
    Lh, La = L["h1"] / L["n"], L["a1"] / L["n"]
    L1, Lf = (Lh + La) / 2, L["full"] / L["n"] / 2
    teams = {}
    for t, s in T.items():
        if s["gp"]:
            teams[t] = {"a1": s["gf1"] / s["gp"] / L1, "d1": s["ga1"] / s["gp"] / L1,
                        "af": s["gff"] / s["gp"] / Lf, "df": s["gaf"] / s["gp"] / Lf}
    return {"Lh": Lh, "La": La, "Lf": Lf, "teams": teams}


def snapshot(T, L, prior, t_home, t_away, b2b_h, b2b_a):
    """Raw ingredients for one game (state BEFORE the game day)."""
    p = prior or {"Lh": 0.95, "La": 0.85, "Lf": 3.05, "teams": {}}
    m = LEAGUE_PRIOR_GAMES
    n = L["n"]
    Lh = (L["h1"] + m * p["Lh"]) / (n + m)
    La = (L["a1"] + m * p["La"]) / (n + m)
    Lf = (L["full"] / 2 + m * p["Lf"]) / (n + m)
    f = {"Lh": Lh, "La": La, "Lf": Lf, "b2b_h": b2b_h, "b2b_a": b2b_a}
    for side, t in (("h", t_home), ("a", t_away)):
        s = T.get(t, {"gp": 0, "gf1": 0, "ga1": 0, "gff": 0, "gaf": 0})
        pt = p["teams"].get(t, {"a1": 1, "d1": 1, "af": 1, "df": 1})
        f[side] = dict(s, pa1=pt["a1"], pd1=pt["d1"], paf=pt["af"], pdf=pt["df"])
    return f


def ratio(x, gp, base, k, prior_ratio, c):
    pr = 1 + c * (prior_ratio - 1)
    return (x + k * base * pr) / (gp + k) / base


def team_lambda(f, P, xg=None):
    """Expected 1P goals (home, away) from a snapshot and parameters. xg: optional live xG ratios."""
    k, wf, c, bs, bc = P["k"], P["wf"], P["c"], P["b2b_score"], P["b2b_concede"]
    L1 = (f["Lh"] + f["La"]) / 2
    st = {}
    for side in ("h", "a"):
        s = f[side]
        a1 = ratio(s["gf1"], s["gp"], L1, k, s["pa1"], c)
        d1 = ratio(s["ga1"], s["gp"], L1, k, s["pd1"], c)
        af = ratio(s["gff"], s["gp"], f["Lf"], k, s["paf"], c)
        df = ratio(s["gaf"], s["gp"], f["Lf"], k, s["pdf"], c)
        if xg and side in xg:
            af = (1 - XG_WEIGHT) * af + XG_WEIGHT * xg[side]["att"]
            df = (1 - XG_WEIGHT) * df + XG_WEIGHT * xg[side]["def"]
        st[side] = ((1 - wf) * a1 + wf * af, (1 - wf) * d1 + wf * df)
    lh = f["Lh"] * st["h"][0] * st["a"][1]
    la = f["La"] * st["a"][0] * st["h"][1]
    if f["b2b_h"]:
        lh *= bs
        la *= bc
    if f["b2b_a"]:
        la *= bs
        lh *= bc
    return lh, la


def build_snapshots(rows):
    """Walk finished games in date order; each game sees only earlier dates of its own season."""
    by_season = {}
    for r in rows:
        by_season.setdefault(int(r["season"]), []).append(r)
    out = []
    for y in sorted(by_season):
        prior = prior_from_season(by_season.get(y - 1, []))
        if prior is None and y != FIRST_SEASON:
            prior = None
        season_rows = by_season[y]
        T, L = {}, {"n": 0, "h1": 0, "a1": 0, "full": 0}
        last_day = {}
        i = 0
        while i < len(season_rows):
            day = season_rows[i]["date_et"]
            todays = []
            while i < len(season_rows) and season_rows[i]["date_et"] == day:
                todays.append(season_rows[i])
                i += 1
            dprev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
            for r in todays:
                f = snapshot(T, L, prior, r["home"], r["away"],
                             last_day.get(r["home"]) == dprev, last_day.get(r["away"]) == dprev)
                out.append((y, r, f))
            T2, L2 = season_totals(todays)
            for t, s in T2.items():
                d = T.setdefault(t, {"gp": 0, "gf1": 0, "ga1": 0, "gff": 0, "gaf": 0})
                for kk in d:
                    d[kk] += s[kk]
            for kk in L:
                L[kk] += L2[kk]
            for r in todays:
                last_day[r["home"]] = last_day[r["away"]] = day
    return out


# ----------------------------------------------------------------------------------------------- fit
GRID = {"k": [10, 20, 35, 50, 80], "wf": [0, 0.25, 0.5, 0.75, 1.0], "c": [0, 0.33, 0.67],
        "b2b_score": [0.9, 0.95, 1.0], "b2b_concede": [1.0, 1.05, 1.1]}


def poisson_nll(lam, k):
    return lam - k * math.log(lam) + math.lgamma(k + 1)


def metrics(pairs):
    """pairs: (lam, actual_total). Poisson NLL, Brier and log loss on over 1.5, calibration, zero check."""
    if not pairs:
        return None
    n = len(pairs)
    nll = brier = ll = 0.0
    p0_sum = 0.0
    zeros = overs = 0
    lam_sum = act_sum = 0.0
    for lam, k in pairs:
        lam = max(lam, 0.05)
        nll += poisson_nll(lam, k)
        _, p15, _ = pois_over(lam)
        y = 1 if k >= 2 else 0
        brier += (p15 - y) ** 2
        p = min(max(p15, 1e-6), 1 - 1e-6)
        ll += -(y * math.log(p) + (1 - y) * math.log(1 - p))
        p0_sum += math.exp(-lam)
        zeros += k == 0
        overs += y
        lam_sum += lam
        act_sum += k
    return {"n": n, "nll": nll / n, "brier": brier / n, "logloss": ll / n, "avg_lam": lam_sum / n,
            "avg_goals": act_sum / n, "over_rate": overs / n, "pred_zero": p0_sum / n, "obs_zero": zeros / n}


def calibration(rows):
    """rows: (p_over15, hit). Buckets for the report."""
    edges = [0, 0.45, 0.5, 0.55, 0.6, 0.65, 1.01]
    out = []
    for lo, hi in zip(edges, edges[1:]):
        sel = [(p, y) for p, y in rows if lo <= p < hi]
        if sel:
            out.append({"lo": lo, "hi": min(hi, 1), "n": len(sel), "pred": sum(p for p, _ in sel) / len(sel),
                        "obs": sum(y for _, y in sel) / len(sel)})
    return out


def baseline_lam(f):
    return f["Lh"] + f["La"]


def shots_stamp():
    try:
        return json.load(open("nhl_1p_shots_state.json")).get("updated_et", "")
    except (OSError, ValueError):
        return ""


def fit(rows=None, verbose=True):
    rows = rows if rows is not None else finals(load_games())
    snaps = build_snapshots(rows)
    fit_s = [(r, f) for y, r, f in snaps if y == FIT_SEASON]
    test_s = [(r, f) for y, r, f in snaps if y == TEST_SEASON]
    if len(fit_s) < 300:
        print(f"fit: only {len(fit_s)} games in {FIT_SEASON}-{FIT_SEASON + 1 - 2000}; need history first")
        return None
    best = None
    keys = list(GRID)

    def combos(i=0, cur=None):
        cur = cur or {}
        if i == len(keys):
            yield dict(cur)
            return
        for v in GRID[keys[i]]:
            cur[keys[i]] = v
            yield from combos(i + 1, cur)

    acts = [int(r["away_1p"]) + int(r["home_1p"]) for r, _ in fit_s]
    for P in combos():
        tot = 0.0
        for (r, f), k in zip(fit_s, acts):
            lh, la = team_lambda(f, P)
            tot += poisson_nll(max(lh + la, 0.05), k)
        if best is None or tot < best[0]:
            best = (tot, P)
    P = best[1]

    def evaluate(sn, fn):
        return metrics([(fn(f), int(r["away_1p"]) + int(r["home_1p"])) for r, f in sn])

    def model_fn(f):
        return sum(team_lambda(f, P))

    res = {"params": P, "fitted_on": f"{FIT_SEASON}-{str(FIT_SEASON + 1)[2:]}",
           "tested_on": f"{TEST_SEASON}-{str(TEST_SEASON + 1)[2:]}", "fitted_at": fmt_et(datetime.now(ET)),
           "fixed": {"league_prior_games": LEAGUE_PRIOR_GAMES, "goalie_k": GOALIE_K, "goalie_cap": GOALIE_CAP,
                     "market_weight": MARKET_WEIGHT, "xg_weight": XG_WEIGHT},
           "fit": {"model": evaluate(fit_s, model_fn), "baseline": evaluate(fit_s, baseline_lam)},
           "test": {"model": evaluate(test_s, model_fn), "baseline": evaluate(test_s, baseline_lam)},
           "test_calibration": calibration([(pois_over(model_fn(f))[1],
                                             1 if int(r["away_1p"]) + int(r["home_1p"]) >= 2 else 0)
                                            for r, f in test_s])}
    # first-period share of all goals (shootout winner counts as a goal, as books grade totals)
    shares = {}
    for y in sorted({int(r["season"]) for r in rows}):
        sr = [r for r in rows if int(r["season"]) == y]
        g1 = sum(int(r["away_1p"]) + int(r["home_1p"]) for r in sr)
        gf = sum(int(r["away_final"]) + int(r["home_final"]) for r in sr)
        if gf:
            shares[str(y)] = {"games": len(sr), "share": g1 / gf, "avg_1p": g1 / len(sr), "avg_full": gf / len(sr)}
    pooled = [shares[s] for s in shares if int(s) in (FIT_SEASON, TEST_SEASON)] or list(shares.values())
    res["share_by_season"] = shares
    res["share"] = sum(s["share"] * s["games"] for s in pooled) / sum(s["games"] for s in pooled)
    res["v2_shots_stamp"] = shots_stamp()
    try:
        import nhl_1p_v2
        v2 = nhl_1p_v2.fit(rows, P)
        if v2:
            res["v2"] = v2
            res["live"] = v2.get("live", "v1")
    except Exception as e:
        print(f"v2 fit skipped ({str(e)[:160]})")
    with open(PARAMS, "w") as fh:
        json.dump(res, fh, indent=1)
    if verbose:
        print("fit params:", P)
        for part in ("fit", "test"):
            m, b = res[part]["model"], res[part]["baseline"]
            if m:
                print(f"  {part}: n={m['n']} logloss {m['logloss']:.4f} vs baseline {b['logloss']:.4f}; "
                      f"brier {m['brier']:.4f} vs {b['brier']:.4f}")
        print(f"  1P share {res['share']:.3f}")
    return res


# ----------------------------------------------------------------------------------------------- live inputs
def moneypuck(season):
    """Team xG ratios and goalie factors for the current season. Returns (teams, goalies) or ({}, {})."""
    teams, goalies = {}, {}
    try:
        txt = fetch_text(MP_URL.format(y=season, kind="teams"))
        rows = [r for r in csv.DictReader(io.StringIO(txt)) if r.get("situation") == "all"]
        tot_gp = sum(num(r.get("games_played")) or 0 for r in rows)
        tot_xf = sum(num(r.get("xGoalsFor")) or 0 for r in rows)
        if tot_gp:
            lg = tot_xf / tot_gp
            for r in rows:
                gp = num(r.get("games_played")) or 0
                xf, xa = num(r.get("xGoalsFor")), num(r.get("xGoalsAgainst"))
                if gp and xf is not None and xa is not None:
                    teams[team_code(r.get("team"))] = {"gp": gp, "xgf": xf, "xga": xa, "lg": lg}
    except Exception as e:
        print(f"moneypuck teams: skipped ({str(e)[:100]})")
    try:
        txt = fetch_text(MP_URL.format(y=season, kind="goalies"))
        for r in csv.DictReader(io.StringIO(txt)):
            if r.get("situation") != "all":
                continue
            xg, ga = num(r.get("xGoals")), num(r.get("goals"))
            if xg is None or ga is None:
                continue
            fac = (ga + GOALIE_K) / (xg + GOALIE_K)
            fac = min(max(fac, GOALIE_CAP[0]), GOALIE_CAP[1])
            nm = norm_name(r.get("name"))
            goalies[(nm, team_code(r.get("team")))] = {"name": r.get("name"), "fac": fac, "gsax": xg - ga,
                                                      "gp": num(r.get("games_played")) or 0}
    except Exception as e:
        print(f"moneypuck goalies: skipped ({str(e)[:100]})")
    print(f"moneypuck: {len(teams)} teams, {len(goalies)} goalies")
    return teams, goalies


def xg_ratios(mp_teams, team, k):
    s = mp_teams.get(team)
    if not s:
        return None
    lg = s["lg"]
    return {"att": (s["xgf"] + k * lg) / (s["gp"] + k) / lg, "def": (s["xga"] + k * lg) / (s["gp"] + k) / lg}


def find_goalie(goalies, name, team):
    if not name:
        return None
    n = norm_name(name)
    if (n, team) in goalies:
        return goalies[(n, team)]
    last = n.split()[-1] if n else ""
    cands = [g for (gn, gt), g in goalies.items() if gn.split() and gn.split()[-1] == last]
    same = [g for (gn, gt), g in goalies.items() if gt == team and gn.split() and gn.split()[-1] == last]
    if len(same) == 1:
        return same[0]
    if len(cands) == 1:
        return cands[0]
    return None


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def dailyfaceoff(day):
    """{(away, home): {'away': (name, status), 'home': (name, status)}} from DailyFaceoff, or {}."""
    out = {}
    try:
        html = fetch_text(DFO_URL.format(d=day.isoformat()))
    except Exception as e:
        print(f"dailyfaceoff {day}: skipped ({str(e)[:100]})")
        return out
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        print(f"dailyfaceoff {day}: page format not recognised")
        return out
    try:
        data = json.loads(m.group(1))
    except ValueError:
        print(f"dailyfaceoff {day}: bad JSON")
        return out
    for d in _walk(data):
        if not ("homeGoalieName" in d and "awayGoalieName" in d):
            continue
        teams = {}
        for side in ("home", "away"):
            code = None
            for key in (f"{side}TeamAbbreviation", f"{side}TeamAbbr", f"{side}TeamName", f"{side}TeamSlug"):
                v = d.get(key)
                if v:
                    code = team_code(v) if len(str(v)) <= 4 else code_from_name(str(v).replace("-", " "))
                    if code in TEAM_NAMES:
                        break
            teams[side] = code
            status = ""
            for key in (f"{side}NewsStrengthName", f"{side}GoalieStatus", f"{side}Strength"):
                if d.get(key):
                    status = str(d[key])
                    break
            teams[side + "_g"] = (d.get(f"{side}GoalieName") or "", status or "Unconfirmed")
        if teams.get("away") and teams.get("home"):
            out[(teams["away"], teams["home"])] = {"away": teams["away_g"], "home": teams["home_g"]}
    print(f"dailyfaceoff {day}: {len(out)} games")
    return out


def _price(x):
    if x is None:
        return None
    m = re.search(r"([+-]?\d{3,4})", str(x).upper().replace("EVEN", "+100"))
    return float(m.group(1)) if m else None


def espn_totals(day):
    """{(away, home): {'total','over','under','book'}} from ESPN's NHL scoreboard, or {}."""
    out = {}
    try:
        data = fetch_json(ESPN_URL.format(ymd=day.strftime("%Y%m%d")))
    except Exception as e:
        print(f"espn {day}: skipped ({str(e)[:100]})")
        return out
    for ev in data.get("events") or []:
        try:
            comp = ev["competitions"][0]
            t = {c["homeAway"]: team_code(c["team"].get("abbreviation")) for c in comp["competitors"]}
        except (KeyError, IndexError, TypeError):
            continue
        odds = (comp.get("odds") or [None])[0]
        if not odds:
            continue
        total = num(odds.get("overUnder"))
        over = _price(odds.get("overOdds"))
        under = _price(odds.get("underOdds"))
        tb = odds.get("total")
        if isinstance(tb, dict):
            for side in ("over", "under"):
                blk = tb.get(side) or {}
                for when in ("close", "open"):
                    c = blk.get(when) or {}
                    p = _price(c.get("odds"))
                    if p is not None and (over if side == "over" else under) is None:
                        if side == "over":
                            over = p
                        else:
                            under = p
                    if total is None and c.get("line"):
                        total = num(re.sub(r"^[ou]", "", str(c["line"]).lower()))
        if total:
            out[(t.get("away"), t.get("home"))] = {"total": total, "over": over, "under": under,
                                                   "book": (odds.get("provider") or {}).get("name", "")}
    print(f"espn {day}: {len(out)} totals")
    return out


def slate(days):
    """Upcoming/live regular-season games for the given ET days from the NHL schedule endpoint."""
    games = {}
    for d in days:
        try:
            data = fetch_json(SCHED_URL.format(d=d.isoformat()))
        except Exception as e:
            print(f"schedule {d}: skipped ({str(e)[:100]})")
            continue
        for wk in data.get("gameWeek") or []:
            if wk.get("date") != d.isoformat():
                continue
            for g in wk.get("games") or []:
                if g.get("gameType") not in (2, "2"):
                    continue
                gid = str(g.get("id"))
                games[gid] = {"game_id": gid, "date_et": d.isoformat(), "start_utc": g.get("startTimeUTC", ""),
                              "away": team_code(g.get("awayTeam")), "home": team_code(g.get("homeTeam")),
                              "state": str(g.get("gameState") or "")}
    return games


# ----------------------------------------------------------------------------------------------- update
def price_game(g, f, P, share, mp_teams, goalies, dfo, mkt, v2=None):
    """Full prediction row for one upcoming game."""
    home, away = g["home"], g["away"]
    lh, la = team_lambda(f, P)
    lam_goals = lh + la
    xg = {}
    for side, t in (("h", home), ("a", away)):
        r = xg_ratios(mp_teams, t, P["k"])
        if r:
            xg[side] = r
    gi = dfo.get((away, home), {})
    row = {"game_id": g["game_id"], "date_et": g["date_et"], "start_et": fmt_et(utc_to_et(g["start_utc"])),
           "away": away, "home": home, "b2b_away": int(f["b2b_a"]), "b2b_home": int(f["b2b_h"])}
    fac = {}
    for side, t in (("away", away), ("home", home)):
        name, status = gi.get(side, ("", ""))
        gd = find_goalie(goalies, name, t)
        fac[side] = gd["fac"] if gd else 1.0
        row[f"{side}_goalie"] = name
        row[f"{side}_goalie_status"] = status if name else ""
        row[f"{side}_gfac"] = ""
    lhx, lax = team_lambda(f, P, xg if len(xg) == 2 else None)
    # Goalie adjustment switched off (2026-12-19): four seasons of backtests showed goalie ratings, goalie
    # history, backup-vs-starter and recent goalie form did not improve first-period predictions.
    # Starters and their status are still shown on the cards.
    lam_xg = lhx + lax
    if v2:
        lv, P2 = v2
        lam_xg, facs, known = lv.price(home, away, f["b2b_h"], f["b2b_a"], gi["home"][0], gi["away"][0], P2)
        for side in ("away", "home"):
            if row[f"{side}_goalie"]:
                row[f"{side}_gfac"] = f"{facs[side]:.3f}" if known[side] and P2.get("gK") is not None else ""
    row["lam_team_goals"] = f"{lam_goals:.3f}"
    row["lam_team_xg"] = f"{lam_xg:.3f}"
    m = mkt.get((away, home))
    lam_mkt = None
    if m:
        mu = implied_mean(m["total"], m["over"], m["under"])
        lam_mkt = mu * share
        row.update({"mkt_total": f"{m['total']:g}", "mkt_over": "" if m["over"] is None else f"{m['over']:+.0f}",
                    "mkt_under": "" if m["under"] is None else f"{m['under']:+.0f}", "mkt_book": m["book"],
                    "lam_mkt": f"{lam_mkt:.3f}"})
    lam = MARKET_WEIGHT * lam_mkt + (1 - MARKET_WEIGHT) * lam_xg if lam_mkt else lam_xg
    p05, p15, p25 = pois_over(lam)
    row.update({"lam_final": f"{lam:.3f}", "p_o05": f"{p05:.4f}", "p_o15": f"{p15:.4f}", "p_o25": f"{p25:.4f}",
                "fair_o15": f"{1 / p15:.2f}", "fair_u15": f"{1 / (1 - p15):.2f}"})
    return row


def live_state(games, today, season):
    rows = finals(games)
    cur = [r for r in rows if int(r["season"]) == season and r["date_et"] < today.isoformat()]
    prev = [r for r in rows if int(r["season"]) == season - 1]
    T, L = season_totals(cur)
    last_day = {}
    for r in cur:
        last_day[r["home"]] = last_day[r["away"]] = r["date_et"]
    return T, L, prior_from_season(prev), last_day


def rolling_share(games, season, fallback):
    """First-period share of all goals for the current season, leaning on last season as LEAGUE_PRIOR_GAMES games."""
    rows = finals(games)
    cur = [r for r in rows if int(r["season"]) == season]
    prev = [r for r in rows if int(r["season"]) == season - 1]

    def sums(rs):
        return (sum(int(r["away_1p"]) + int(r["home_1p"]) for r in rs),
                sum(int(r["away_final"]) + int(r["home_final"]) for r in rs))
    c1, cf = sums(cur)
    p1, pf = sums(prev)
    if prev and pf:
        m = LEAGUE_PRIOR_GAMES
        num_, den = c1 + m * p1 / len(prev), cf + m * pf / len(prev)
    else:
        num_, den = c1, cf
    return (num_ / den if den else fallback), len(cur)


def played_on(games, team, day):
    return any(r["date_et"] == day and team in (r["home"], r["away"]) for r in games.values())


def update():
    now = datetime.now(ET)
    today = now.date()
    status = {"run_et": fmt_et(now), "notes": []}
    games = load_games()
    backfill_if_needed(games, today)
    pull_dates([today + timedelta(days=1)], games)
    save_games(games)
    P = None
    if os.path.exists(PARAMS):
        P = json.load(open(PARAMS))
    if not P or "params" not in P:
        P = fit()
    elif (os.path.exists("nhl_1p_shots.csv") and P.get("v2", {}).get("status") != "fitted"
          and P.get("v2_shots_stamp") != shots_stamp()):
        print("shot data available: fitting v2")
        P = fit() or P
    if not P:
        status["notes"].append("Model not fitted yet (history still loading).")
        json.dump(status, open(STATUS, "w"), indent=1)
        return
    params, share = P["params"], P["share"]
    season = current_season(today)
    T, L, prior, _ = live_state(games, today, season)
    share, n_share = rolling_share(games, season, share)
    status["share"] = round(share, 4)
    status["share_games"] = n_share

    v2 = None
    if P.get("live") == "v2":
        try:
            import nhl_1p_v2
            lv = nhl_1p_v2.Live(games, today, season)
            if lv.ok:
                v2 = (lv, P["v2"]["params"])
                status["model"] = f"v2 (1P xG + goalie history; shot data for {lv.shot_games} of {lv.cur_games} games)"
        except Exception as e:
            status["notes"].append(f"v2 unavailable this run, using v1 ({str(e)[:80]})")
    if not v2:
        status["model"] = "v1"
    preds = {r["game_id"]: r for r in read_csv(PREDS)}
    days = [today, today + timedelta(days=1)]
    sl = slate(days)
    upcoming = {gid: g for gid, g in sl.items()
                if g["state"] in ("FUT", "PRE", "") and (utc_to_et(g["start_utc"]) or now) > now}
    status["slate"] = len(sl)
    if upcoming:
        mp_teams, goalies = moneypuck(season)
        dfo, mkt = {}, {}
        for d in days:
            dfo.update(dailyfaceoff(d))
            mkt.update(espn_totals(d))
        if not mp_teams:
            status["notes"].append("MoneyPuck unavailable: team lambda uses goals only, no goalie factors.")
        if not dfo:
            status["notes"].append("Starting goalies unavailable this run.")
        if not mkt:
            status["notes"].append("No ESPN totals this run: lambda is team-only.")
        for gid, g in upcoming.items():
            if preds.get(gid, {}).get("frozen") == "1":
                continue
            gday = date.fromisoformat(g["date_et"])
            dprev = (gday - timedelta(days=1)).isoformat()
            f = snapshot(T, L, prior, g["home"], g["away"],
                         played_on(games, g["home"], dprev), played_on(games, g["away"], dprev))
            row = price_game(g, f, params, share, mp_teams, goalies, dfo, mkt, v2)
            old = preds.get(gid, {})
            row["first_seen_et"] = old.get("first_seen_et") or fmt_et(now)
            row["updated_et"] = fmt_et(now)
            row["frozen"] = "0"
            preds[gid] = row
    # freeze anything that has started; grade anything final
    for gid, r in preds.items():
        st = utc_to_et(sl.get(gid, {}).get("start_utc", "")) or (
            datetime.strptime(r["start_et"], "%Y-%m-%d %H:%M").replace(tzinfo=ET) if r.get("start_et") else None)
        if st and st <= now:
            r["frozen"] = "1"
        g = games.get(gid)
        if g and g["state"] in ("FINAL", "OFF") and g["ok"] == "1" and g["away_1p"] != "" and r.get("total_1p", "") == "":
            r["away_1p"], r["home_1p"] = g["away_1p"], g["home_1p"]
            r["total_1p"] = int(g["away_1p"]) + int(g["home_1p"])
            r["frozen"] = "1"
    write_csv(PREDS, sorted(preds.values(), key=lambda r: (r["start_et"], r["game_id"])), PRED_FIELDS)
    status["priced"] = len(upcoming)
    json.dump(status, open(STATUS, "w"), indent=1)
    print(f"priced {len(upcoming)} upcoming games; {sum(1 for r in preds.values() if r.get('total_1p') not in ('', None))} graded")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "update"
    if cmd == "fit":
        fit()
    else:
        update()
