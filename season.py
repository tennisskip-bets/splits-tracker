"""Full-season game log from ESPN: every team's schedule, final scores, and DraftKings closing spread, total and moneyline.

Writes season_teams.csv and season_games.csv. Resumable: each run fetches schedules, then looks up the odds of up to
MAX_ODDS finished games that have not been checked yet, so a big backfill takes a few runs and then only the new
games each day. If ESPN is unreachable or changes its format, it prints why and keeps what it already has.

Env: SEASONS (default "2027,2026,2025": ESPN's season label is the year the season ends), MAX_ODDS (default 1500).
"""
import csv
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

ET = ZoneInfo("America/New_York")
BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball"
TEAMS_URL = BASE + "/teams?groups=50&limit=500"
SCHED_URL = BASE + "/teams/{t}/schedule?season={s}"
SB_URL = BASE + "/scoreboard?dates={ymd}&groups=50&limit=400"
CORE = ("https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball/"
        "events/{e}/competitions/{e}/odds")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
TEAM_FIELDS = ["id", "location", "abbr", "name"]
GAME_FIELDS = ["event_id", "season", "date_et", "away_id", "home_id", "away", "home", "away_score", "home_score",
               "neutral", "conf", "spread_away", "total", "ml_away", "ml_home", "provider", "odds_checked",
               "away_h1", "home_h1", "half_tried",
               "open_checked", "open_spread_away", "open_total", "spread_px_away", "spread_px_home", "over_px", "under_px"]
BUDGET_SECONDS = 420
DEBUG_SAMPLE = None


def read_csv(path):
    if not os.path.exists(path):
        return []
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


def get(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (404, 400):
                return None
        except Exception:
            pass
        time.sleep(1 + i)
    return None


def fnum(x):
    try:
        return float(str(x).replace("+", ""))
    except (TypeError, ValueError):
        return None


def fmt(x):
    return "" if x is None else f"{x:g}"


def score_of(c):
    s = c.get("score")
    if isinstance(s, dict):
        s = s.get("value", s.get("displayValue"))
    return fnum(s)


def team_list():
    j = get(TEAMS_URL)
    out = []
    try:
        for t in j["sports"][0]["leagues"][0]["teams"]:
            t = t["team"]
            out.append({"id": str(t["id"]), "location": t.get("location") or t.get("shortDisplayName") or "",
                        "abbr": t.get("abbreviation", ""), "name": t.get("displayName", "")})
    except Exception:
        return []
    return out


def schedule_events(args):
    tid, season = args
    j = get(SCHED_URL.format(t=tid, s=season))
    res = []
    for ev in (j or {}).get("events", []):
        try:
            comp = ev["competitions"][0]
            if not comp["status"]["type"].get("completed"):
                continue
            cs = {c["homeAway"]: c for c in comp["competitors"]}
            a, h = cs["away"], cs["home"]
            sa, sh = score_of(a), score_of(h)
            if sa is None or sh is None:
                continue
            dt = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET)
            res.append({"event_id": str(ev["id"]), "season": str(season), "date_et": dt.strftime("%Y-%m-%d"),
                        "away_id": str(a["team"]["id"]), "home_id": str(h["team"]["id"]),
                        "away": a["team"].get("location") or a["team"].get("displayName", ""),
                        "home": h["team"].get("location") or h["team"].get("displayName", ""),
                        "away_score": fmt(sa), "home_score": fmt(sh),
                        "neutral": "1" if comp.get("neutralSite") else "0",
                        "conf": "1" if comp.get("conferenceCompetition") else "0"})
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return res


def american(block, *path):
    """Dig block[path...] -> american price/line as float, else None."""
    cur = block
    for p in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    if isinstance(cur, dict):
        cur = cur.get("american", cur.get("alternateDisplayValue"))
    s = str(cur).strip().upper().replace("EVEN", "+100").replace("PK", "0") if cur is not None else ""
    return fnum(s)


def odds_for(event_id):
    """-> (checked, dict). checked False means the call failed and should be retried next run."""
    j = get(CORE.format(e=event_id))
    if j is None:
        return False, {}
    items = j.get("items") or []
    if not items:
        return True, {}
    it = next((x for x in items if str((x.get("provider") or {}).get("id")) == "100"), items[0])
    ao, ho = it.get("awayTeamOdds") or {}, it.get("homeTeamOdds") or {}
    spread = american(ao, "close", "pointSpread")
    if spread is None:
        s = fnum(it.get("spread"))
        if s is not None:
            spread = -abs(s) if ao.get("favorite") else abs(s)
            if s == 0:
                spread = 0.0
    ml_a, ml_h = american(ao, "close", "moneyLine"), american(ho, "close", "moneyLine")
    if ml_a is None:
        ml_a = fnum(ao.get("moneyLine"))
    if ml_h is None:
        ml_h = fnum(ho.get("moneyLine"))
    # opening line and closing prices (American). Each is None when ESPN does not carry it for the game.
    op_sp = american(ao, "open", "pointSpread")
    op_tot = american(it, "open", "total")
    px = {"spread_px_away": american(ao, "close", "spread"), "spread_px_home": american(ho, "close", "spread"),
          "over_px": american(it, "close", "over"), "under_px": american(it, "close", "under")}
    global DEBUG_SAMPLE
    if DEBUG_SAMPLE is None:
        DEBUG_SAMPLE = json.dumps({"event": event_id, "open": it.get("open"), "close": it.get("close"),
                                   "away_open": ao.get("open"), "away_close": ao.get("close")}, default=str)[:3500]
    out = {"spread_away": fmt(spread), "total": fmt(fnum(it.get("overUnder"))), "ml_away": fmt(ml_a),
           "ml_home": fmt(ml_h), "provider": (it.get("provider") or {}).get("name", ""),
           "open_spread_away": fmt(op_sp), "open_total": fmt(op_tot), "open_checked": "1"}
    out.update({k: fmt(v) for k, v in px.items()})
    return True, out


def half_scores(date_et):
    """{event_id: (away_h1, home_h1)} for the finished games on one scoreboard day (the team schedule feed has no half scores)."""
    j = get(SB_URL.format(ymd=date_et.replace("-", "")))
    out = {}
    for ev in (j or {}).get("events", []):
        try:
            comp = ev["competitions"][0]
            cs = {c["homeAway"]: c for c in comp["competitors"]}
            vals = {}
            for side in ("away", "home"):
                for ls in cs[side].get("linescores") or []:
                    if ls.get("period") == 1:
                        vals[side] = fnum(ls.get("value", ls.get("displayValue")))
            if len(vals) == 2 and None not in vals.values():
                out[str(ev["id"])] = (vals["away"], vals["home"])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return out


def write(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in fields} for r in rows)


def main():
    t0 = time.time()
    seasons = [s.strip() for s in os.environ.get("SEASONS", "2027,2026,2025").split(",") if s.strip()]
    max_odds = int(os.environ.get("MAX_ODDS", "1500"))
    teams = team_list()
    if not teams:
        old = read_csv("season_teams.csv")
        if not old:
            print("season: could not read ESPN's team list, nothing saved")
            return
        teams = old
    else:
        write("season_teams.csv", TEAM_FIELDS, teams)
    print(f"season: {len(teams)} teams")
    games = {r["event_id"]: r for r in read_csv("season_games.csv")}
    jobs = [(t["id"], s) for s in seasons for t in teams]
    new = 0
    with ThreadPoolExecutor(8) as ex:
        for res in ex.map(schedule_events, jobs):
            for g in res:
                if g["event_id"] not in games:
                    games[g["event_id"]] = dict(g, odds_checked="")
                    new += 1
                else:                                   # keep odds, refresh scores
                    games[g["event_id"]].update({k: g[k] for k in ("away_score", "home_score", "date_et")})
    print(f"season: {len(games)} finished games on file ({new} new)")
    # games still without lines first (newest first), then games checked before opening lines and prices were saved
    todo = [g for g in games.values() if g.get("odds_checked") != "1" or g.get("open_checked") != "1"]
    todo = sorted(todo, key=lambda g: g["date_et"], reverse=True)               # newest first
    todo = sorted(todo, key=lambda g: g.get("odds_checked") == "1")[:max_odds]   # games with no lines yet come before re-checks
    done = with_lines = 0

    def look(g):
        if time.time() - t0 > BUDGET_SECONDS:
            return g, None
        return g, odds_for(g["event_id"])

    with ThreadPoolExecutor(8) as ex:
        for g, r in ex.map(look, todo):
            if r is None or not r[0]:
                continue
            g["odds_checked"] = "1"
            g["open_checked"] = "1"
            g.update(r[1])
            done += 1
            with_lines += 1 if r[1].get("spread_away") not in (None, "") else 0
    if DEBUG_SAMPLE:
        open("season_debug.txt", "w").write(DEBUG_SAMPLE + "\n")
    print(f"season: odds checked for {done} games this run ({with_lines} had a spread); "
          f"{sum(1 for g in games.values() if g.get('odds_checked') != '1')} still to check; "
          f"{sum(1 for g in games.values() if g.get('open_checked') != '1')} still without opening lines")
    # first-half scores: one scoreboard call per day that still has games without them (also tries the day before for late-night tips)
    need = [g for g in games.values() if g.get("away_h1") in (None, "") and g.get("half_tried") != "1"]
    days = sorted({g["date_et"] for g in need}, reverse=True)[:400]
    got = 0
    if time.time() - t0 < BUDGET_SECONDS:
        with ThreadPoolExecutor(8) as ex:
            by_day = dict(zip(days, ex.map(half_scores, days)))
        for g in need:
            hs = by_day.get(g["date_et"], {}).get(g["event_id"])
            if hs is None:
                prev = datetime.strptime(g["date_et"], "%Y-%m-%d").date().fromordinal(
                    datetime.strptime(g["date_et"], "%Y-%m-%d").date().toordinal() - 1).isoformat()
                if prev not in by_day:
                    by_day[prev] = half_scores(prev)
                hs = by_day[prev].get(g["event_id"])
            if hs is not None:
                g["away_h1"], g["home_h1"] = fmt(hs[0]), fmt(hs[1])
                got += 1
            else:
                g["half_tried"] = "1"              # no half score on ESPN for this game: do not ask again
    print(f"season: first-half scores added for {got} games; "
          f"{sum(1 for g in games.values() if g.get('away_h1') in (None, ''))} still without")
    rows = sorted(games.values(), key=lambda g: (g["date_et"], g["event_id"]))
    write("season_games.csv", GAME_FIELDS, rows)


if __name__ == "__main__":
    main()
