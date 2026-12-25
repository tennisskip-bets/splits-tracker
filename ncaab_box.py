"""College box scores from ESPN, for our own NCAAB projection model.

Reads the finished games in season_games.csv and saves, for each one:
  ncaab_team_box.csv        one row per team per game: shooting, rebounds, turnovers, and how many periods were played
  ncaab_box_<season>.csv    one row per player per game (a file per season keeps each one small)
  ncaab_players.csv         player id -> name
  ncaab_box_status.txt      what the last run did, plus a check of the box scores against the final scores

Resumable: a game already in ncaab_team_box.csv is never asked for again, so the first runs do the backfill and later
runs only add new games. If ESPN stops answering, it saves what it has and carries on next time.

Env: BOX_SECONDS (default 2100) time budget, BOX_LIMIT (default 0 = no limit) most games per run.
"""
import csv
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

ET = ZoneInfo("America/New_York")
URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
TEAM, PLAYERS, STATUS = "ncaab_team_box.csv", "ncaab_players.csv", "ncaab_box_status.txt"
SHOTS = ["fgm", "fga", "tpm", "tpa", "ftm", "fta"]
REST = ["oreb", "dreb", "ast", "to", "stl", "blk", "pf"]
TEAMF = ["event_id", "season", "team_id", "periods", "players", "pts"] + SHOTS + REST + ["team_to"]
BOXF = ["event_id", "team_id", "pid", "start", "min", "pts"] + SHOTS + REST
STOP_AFTER = 40          # this many failed requests in a row means ESPN is refusing us: stop and save
WORKERS = 8
_local = threading.local()


def box_path(season):
    return f"ncaab_box_{season}.csv"


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(path, fields, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def fetch(eid):
    """The game's page as a dict; {} when ESPN says there is no such page; None when the request failed."""
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        _local.s.headers.update(UA)
    for i in range(3):
        try:
            r = _local.s.get(URL, params={"event": eid}, timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (400, 404):
                return {}
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1 + 2 * i)
    return None


def whole(x):
    try:
        return int(float(str(x).split(":")[0]))
    except (TypeError, ValueError):
        return 0


def pair(x):
    a, _, b = str(x or "").partition("-")
    return whole(a), whole(b)


def parse(j, eid, season):
    """(two team rows, player rows, {pid: name}). Empty lists when ESPN has no player stats for the game."""
    box = j.get("boxscore") or {}
    periods = 0
    for comp in (j.get("header") or {}).get("competitions") or []:
        for c in comp.get("competitors") or []:
            periods = max(periods, len(c.get("linescores") or []))
    team_to = {}
    for t in box.get("teams") or []:
        st = {s.get("name"): s.get("displayValue") for s in t.get("statistics") or []}
        v = st.get("totalTurnovers") or st.get("turnovers")
        if v not in (None, ""):
            team_to[str((t.get("team") or {}).get("id"))] = whole(v)
    rows, names, teams = [], {}, []
    for t in box.get("players") or []:
        tid = str((t.get("team") or {}).get("id"))
        mine = []
        for st in t.get("statistics") or []:
            labels = [str(k).upper() for k in (st.get("labels") or st.get("names") or [])]
            for a in st.get("athletes") or []:
                v = a.get("stats") or []
                who = a.get("athlete") or {}
                if a.get("didNotPlay") or not who.get("id") or not labels or len(v) < len(labels):
                    continue
                s = dict(zip(labels, v))
                r = {"event_id": eid, "team_id": tid, "pid": str(who["id"]), "start": int(bool(a.get("starter"))),
                     "min": whole(s.get("MIN")), "pts": whole(s.get("PTS"))}
                for k, (m, n) in {"FG": ("fgm", "fga"), "3PT": ("tpm", "tpa"), "FT": ("ftm", "fta")}.items():
                    r[m], r[n] = pair(s.get(k))
                for k in REST:
                    r[k] = whole(s.get(k.upper()))
                if not any(r[k] for k in ["min", "pts", "fga", "fta"] + REST):
                    continue
                mine.append(r)
                names[r["pid"]] = who.get("displayName") or ""
        if mine:
            tot = {k: sum(r[k] for r in mine) for k in ["pts"] + SHOTS + REST}
            teams.append({"event_id": eid, "season": season, "team_id": tid, "periods": periods or "", "players": len(mine),
                          **tot, "team_to": team_to.get(tid, "")})
            rows += mine
    if len(teams) != 2 or teams[0]["team_id"] == teams[1]["team_id"]:
        return [], [], {}
    return teams, rows, names


def main():
    t0 = time.time()
    budget, limit = float(os.environ.get("BOX_SECONDS") or 2100), int(os.environ.get("BOX_LIMIT") or 0)
    games = read("season_games.csv")
    if not games:
        print("college boxes: season_games.csv is missing or empty, nothing to do")
        return
    d1 = {t["id"] for t in read("season_teams.csv")}
    if d1:                                                       # the ratings only use games between two D1 teams
        games = [g for g in games if g["away_id"] in d1 and g["home_id"] in d1]
    team = read(TEAM)
    have = {r["event_id"] for r in team}
    todo = sorted((g for g in games if g["event_id"] not in have), key=lambda g: g["date_et"], reverse=True)
    if limit:
        todo = todo[:limit]
    recent = (datetime.now(ET) - timedelta(days=3)).strftime("%Y-%m-%d")
    new_team, new_players, names = [], {}, {r["pid"]: r["name"] for r in read(PLAYERS)}
    n = {"loaded": 0, "empty": 0, "failed": 0, "in_a_row": 0}
    lock, stop = threading.Lock(), threading.Event()

    def one(g):
        if stop.is_set() or time.time() - t0 > budget:
            return
        j = fetch(g["event_id"])
        out = None
        if j is not None:
            try:
                out = parse(j, g["event_id"], g["season"])
            except (KeyError, TypeError, ValueError, AttributeError) as e:
                print(f"college boxes: could not read {g['event_id']}: {str(e)[:80]}")
        with lock:
            if out is None:
                n["failed"] += 1
                if j is None:
                    n["in_a_row"] += 1
                    if n["in_a_row"] >= STOP_AFTER:
                        stop.set()
                return
            n["in_a_row"] = 0
            teams, rows, nm = out
            if teams:
                n["loaded"] += 1
                new_team.extend(teams)
                new_players.setdefault(g["season"], []).extend(rows)
                names.update(nm)
            else:
                n["empty"] += 1
                if g["date_et"] < recent:                        # an old game with no box score: note it and never ask again
                    new_team.append({"event_id": g["event_id"], "season": g["season"], "team_id": "", "players": 0})
            if (n["loaded"] + n["empty"]) % 1000 == 0:
                print(f"college boxes: {n['loaded']} loaded, {time.time() - t0:.0f} seconds")

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))

    if new_team:
        for season, rows in new_players.items():                 # player rows first, so a crash never marks a game done without them
            write(box_path(season), BOXF, read(box_path(season)) + rows)
        write(PLAYERS, ["pid", "name"], [{"pid": k, "name": v} for k, v in sorted(names.items())])
        team += new_team
        write(TEAM, TEAMF, team)

    # check: do each team's player points add up to the final score?
    final = {g["event_id"]: {g["away_id"]: whole(g["away_score"]), g["home_id"]: whole(g["home_score"])} for g in games}
    checked = good = 0
    done = {}
    for r in team:
        if r["team_id"]:
            done.setdefault(str(r["season"]), set()).add(r["event_id"])
            want = final.get(r["event_id"], {}).get(r["team_id"])
            if want is not None:
                checked += 1
                good += int(whole(r["pts"]) == want)
    marked = {r["event_id"] for r in team}
    left = sum(1 for g in games if g["event_id"] not in marked)
    lines = [f"College box scores, run {datetime.now(ET).strftime('%Y-%m-%d %I:%M %p')} ET",
             f"this run: {n['loaded']} loaded, {n['empty']} with no box score, {n['failed']} failed, {time.time() - t0:.0f} seconds",
             "on file: " + (", ".join(f"{s}: {len(v)} games" for s, v in sorted(done.items())) or "nothing yet"),
             f"still to load: {left}",
             f"player points match the final score for {good} of {checked} team games"]
    if stop.is_set():
        lines.append("stopped early: ESPN refused too many requests in a row; the next run carries on from here")
    open(STATUS, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
