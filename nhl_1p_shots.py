"""Pull MoneyPuck shot data and boil it down to two small files the model uses.

  nhl_1p_shots.csv        one row per game: first-period and full-game xG for each side, each side's starting goalie
  nhl_1p_goalie_games.csv one row per goalie per game: xG faced and goals allowed (empty-net shots excluded)

Past seasons are pulled once. The current season is re-pulled once a day (MoneyPuck updates it nightly).
Runs inside the NHL job in collect.yml; if MoneyPuck is down or its columns change, it prints why and changes nothing.
"""
import csv
import io
import json
import os
import sys
import tempfile
import zipfile
from datetime import datetime

import nhl_1p as m

URL = "https://peter-tanner.com/moneypuck/downloads/shots_{y}.zip"
SHOTS = "nhl_1p_shots.csv"
GOALIE_GAMES = "nhl_1p_goalie_games.csv"
STATE = "nhl_1p_shots_state.json"
SHOT_FIELDS = ["game_id", "season", "home", "away", "h_xg1", "a_xg1", "h_xgf", "a_xgf", "h_start", "a_start"]
GOALIE_FIELDS = ["game_id", "season", "goalie", "team", "xg", "ga"]

# column names in MoneyPuck's shot files, with fallbacks
COLS = {"game": ["game_id", "gameId"], "season": ["season"], "period": ["period"], "time": ["time"],
        "home": ["isHomeTeam"], "team": ["teamCode"], "hteam": ["homeTeamCode"], "ateam": ["awayTeamCode"],
        "xg": ["xGoal"], "goal": ["goal"], "goalie": ["goalieNameForShot"], "empty": ["shotOnEmptyNet"],
        "playoff": ["isPlayoffGame"]}
REQUIRED = ["game", "season", "period", "home", "xg", "goal", "goalie", "hteam", "ateam"]


def nhl_id(season, gid):
    g = str(gid).split(".")[0]
    if len(g) >= 10:
        return g
    return str(int(season) * 1000000 + int(g))


def pull(y):
    """Download one season and return (games, goalie_games) dicts, or None with a printed reason."""
    url = URL.format(y=y)
    try:
        r = m.SESSION.get(url, timeout=180, stream=True)
        r.raise_for_status()
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
        for chunk in r.iter_content(1 << 20):
            tmp.write(chunk)
        tmp.close()
    except Exception as e:
        print(f"shots {y}: download failed ({str(e)[:120]})")
        return None
    try:
        zf = zipfile.ZipFile(tmp.name)
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        fh = io.TextIOWrapper(zf.open(name), encoding="utf-8", errors="replace")
        rd = csv.reader(fh)
        header = next(rd)
        idx = {}
        for key, cands in COLS.items():
            for c in cands:
                if c in header:
                    idx[key] = header.index(c)
                    break
        missing = [k for k in REQUIRED if k not in idx]
        if missing:
            print(f"shots {y}: columns not found {missing}; header starts {header[:40]}")
            return None
        games, gg = {}, {}
        first = {}
        n = 0
        for row in rd:
            try:
                if "playoff" in idx and row[idx["playoff"]] in ("1", "1.0"):
                    continue
                gid = nhl_id(row[idx["season"]], row[idx["game"]])
                if gid[4:6] != "02":
                    continue
                per = int(float(row[idx["period"]]))
                if per > 4:
                    continue
                home_shot = row[idx["home"]] in ("1", "1.0", "True", "true")
                xg = float(row[idx["xg"]] or 0)
                goal = 1 if row[idx["goal"]] in ("1", "1.0") else 0
            except (ValueError, IndexError):
                continue
            n += 1
            g = games.get(gid)
            if g is None:
                g = games[gid] = {"game_id": gid, "season": gid[:4], "home": m.team_code(row[idx["hteam"]]),
                                  "away": m.team_code(row[idx["ateam"]]), "h_xg1": 0.0, "a_xg1": 0.0,
                                  "h_xgf": 0.0, "a_xgf": 0.0, "h_start": "", "a_start": ""}
            side = "h" if home_shot else "a"
            g[f"{side}_xgf"] += xg
            if per == 1:
                g[f"{side}_xg1"] += xg
            empty = "empty" in idx and row[idx["empty"]] in ("1", "1.0")
            goalie = row[idx["goalie"]].strip()
            if goalie and not empty:
                dside = "a" if home_shot else "h"            # the goalie defending this shot
                t = g["away"] if home_shot else g["home"]
                k = (gid, goalie)
                s = gg.setdefault(k, {"game_id": gid, "season": gid[:4], "goalie": goalie, "team": t, "xg": 0.0, "ga": 0})
                s["xg"] += xg
                s["ga"] += goal
                tm = float(row[idx["time"]]) if "time" in idx and row[idx["time"]] else n
                key = (gid, dside)
                if key not in first or tm < first[key][0]:
                    first[key] = (tm, goalie)
        for (gid, dside), (_, goalie) in first.items():
            games[gid][f"{dside}_start"] = goalie
        print(f"shots {y}: {n} shots, {len(games)} games, {len(gg)} goalie-games")
        return games, gg
    except Exception as e:
        print(f"shots {y}: could not read ({str(e)[:160]})")
        return None
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def main(force=False):
    now = datetime.now(m.ET)
    cur = m.current_season(now.date())
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    shots = {r["game_id"]: r for r in m.read_csv(SHOTS)}
    gg = {(r["game_id"], r["goalie"]): r for r in m.read_csv(GOALIE_GAMES)}
    have = {int(r["season"]) for r in shots.values()}
    todo = [y for y in range(m.FIRST_SEASON, cur) if y not in have]
    tried = state.get("current_tried", "")
    recently = tried and (now - datetime.fromisoformat(tried)).total_seconds() < 3600
    if force or (state.get("current_pulled") != now.date().isoformat() and not recently):
        if now.hour >= 9 or force or cur not in have:      # MoneyPuck refreshes overnight; retry at most hourly
            todo.append(cur)
            state["current_tried"] = now.isoformat()
            json.dump(state, open(STATE, "w"), indent=1)
    if not todo:
        print("shots: up to date")
        return
    changed = False
    for y in todo:
        res = pull(y)
        if not res:
            continue
        g, gs = res
        shots = {k: v for k, v in shots.items() if int(v["season"]) != y}
        gg = {k: v for k, v in gg.items() if int(v["season"]) != y}
        shots.update(g)
        gg.update(gs)
        changed = True
        if y == cur:
            state["current_pulled"] = now.date().isoformat()
    if changed:
        rows = sorted(shots.values(), key=lambda r: r["game_id"])
        for r in rows:
            for k in ("h_xg1", "a_xg1", "h_xgf", "a_xgf"):
                r[k] = f"{float(r[k]):.3f}"
        m.write_csv(SHOTS, rows, SHOT_FIELDS)
        grows = sorted(gg.values(), key=lambda r: (r["game_id"], r["goalie"]))
        for r in grows:
            r["xg"] = f"{float(r['xg']):.3f}"
        m.write_csv(GOALIE_GAMES, grows, GOALIE_FIELDS)
        state["updated_et"] = m.fmt_et(now)
        json.dump(state, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    main(force="--force" in sys.argv)
