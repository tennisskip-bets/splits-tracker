"""NBA tracker: splits, lines, prices, projections and injuries, saved until tip-off, then graded against the closing line.

Reads ScoresAndOdds with the NCAAB parsers (league name swapped) and ESPN for schedule, BPI projections, injuries, scores
and closing lines. Writes only nba_* files and docs/nba.html. Games are keyed by date + matchup, because NBA teams meet
several times a season and the matchup name alone would mix those games together.

Spread convention everywhere: the AWAY team's line. It equals the home margin the market expects (away -4.5 -> home by -4.5).
"""
import csv
import html
import json
import os
import re
import sys
import time
import types
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}
SAO = "https://www.scoresandodds.com/nba"
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{e}/competitions/{e}/predictor"
SEASON_START = "2026-10-20"
GAMES, LOG, BACK, STATE, SEASON = "nba_games.csv", "nba_log.csv", "nba_ratings.csv", "nba_state.json", "nba_season_games.csv"
INJ, INJLOG, PLAYERS = "nba_injuries.csv", "nba_injury_log.csv", "nba_players.csv"
INJF = ["ts", "team", "player", "was", "now", "espn_date"]
GF = ["game", "date", "slug", "away", "home", "event_id", "tip_et", "first_seen", "last_seen",
      "open_spread", "open_total", "spread", "spread_apx", "spread_hpx", "total", "over_px", "under_px", "ml_a", "ml_h",
      "bpi_hm", "bpi_tot", "bpi_pa", "bpi_saved", "our_hm", "our_tot", "our_saved", "inj_a", "inj_h"]
LF = ["ts", "game", "spread", "total", "ml_a", "ml_h", "sb", "sm", "tb", "tm", "mb", "mm"]   # b/m = bets/money % on away or over
# ---- tag rules, fixed 2026-12-24 before any NBA splits were graded ----
MOVE = {"spread": 1.0, "total": 1.5}
BIG = {"spread": 4.5, "total": 6.0}          # moves this large are usually news, so they are kept out of the other move tags
FAST = {"spread": 1.5, "total": 2.0}         # within 60 minutes
CROWD, GAP = 60, 10
# Injury timing, also fixed 2026-12-24. Both sides are read about every 15 minutes, so changes in the same run count as "same time".
KEY_PPG = 10                                 # a status change counts as news when the player averages 10+ points
AFTER_MIN, BEFORE_MIN = 45, 120              # line moved up to 45 min after the change, or up to 2 hours before it
NEWS = {"after": "after injury news", "same": "same time as injury news", "before": "before injury news", "none": "no injury news", "pre": "before tracking began"}
TAGS = {"reverse": ("\U0001F500", "Reverse move", "the line moved toward this side while the other side held 60%+ of the money"),
        "gap": ("\U0001F4C8", "Money outweighs bets", "this side's money % is 10+ points above its bets %"),
        "crowd": ("\U0001F465", "Moved with the crowd", "the line moved toward this side and it held 60%+ of the money"),
        "fast": ("⚡", "Fast move", "the line jumped 1.5+ (spread) or 2+ (total) toward this side within an hour"),
        "big": ("⚠️", "Big move", "the line moved 4.5+ (spread) or 6+ (total) from the opener; check injury news first")}
BANDS = (("0-1.9", 0, 2), ("2-3.9", 2, 4), ("4-5.9", 4, 6), ("6+", 6, 999))
ABBR = {"hawks": "ATL", "celtics": "BOS", "nets": "BKN BRK", "hornets": "CHA CHO", "bulls": "CHI", "cavaliers": "CLE", "mavericks": "DAL",
        "nuggets": "DEN", "pistons": "DET", "warriors": "GS GSW", "rockets": "HOU", "pacers": "IND", "clippers": "LAC", "lakers": "LAL",
        "grizzlies": "MEM", "heat": "MIA", "bucks": "MIL", "timberwolves": "MIN", "pelicans": "NO NOP", "knicks": "NY NYK", "thunder": "OKC",
        "magic": "ORL", "76ers": "PHI", "suns": "PHO PHX", "trail blazers": "POR", "kings": "SAC", "spurs": "SA SAS", "raptors": "TOR",
        "jazz": "UTA UTAH", "wizards": "WAS WSH"}


def num(x):
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(x) if x is not None else "")
    return float(m.group()) if m else None


def fmt(x, nd=1):
    return "" if x is None else f"{round(x, nd):g}"


def read(path):
    return list(csv.DictReader(open(path, encoding="utf-8-sig"))) if os.path.exists(path) else []


def write(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in fields} for r in rows)


def module(path, swaps):
    src = open(path, encoding="utf-8").read()
    for a, b in swaps:
        src = src.replace(a, b)
    m = types.ModuleType("nba_" + path[:-3])
    exec(compile(src, path, "exec"), m.__dict__)
    return m


def get(url, **params):
    r = requests.get(url, params=params or None, headers=UA, timeout=30)
    r.raise_for_status()
    return r


def parse_time(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=ET)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- collecting
def side_pcts(row, away, home):
    """(bets %, money %) on the away team, or on the over. None when the page's labels can't be matched to a team."""
    if row["bets_a"] is None:
        return None
    if row["market"] == "total":
        a_first = row["side_a"].lower().startswith("over")
    else:
        lab = row["side_a"].upper().split()[0] if row["side_a"] else ""
        if lab in ABBR.get(away.lower(), "").split():
            a_first = True
        elif lab in ABBR.get(home.lower(), "").split():
            a_first = False
        else:
            return None
    return (row["bets_a"], row["money_a"]) if a_first else (row["bets_b"], row["money_b"])


def espn_events(day):
    """[{id, away, home, tip, away_id, home_id}] for one day; names are full display names."""
    out = []
    for ev in get(f"{SITE}/scoreboard", dates=day.replace("-", "")).json().get("events", []):
        try:
            cs = {c["homeAway"]: c["team"] for c in ev["competitions"][0]["competitors"]}
            tip = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET)
            out.append({"id": str(ev["id"]), "away": cs["away"]["displayName"], "home": cs["home"]["displayName"],
                        "away_id": str(cs["away"]["id"]), "home_id": str(cs["home"]["id"]), "tip": tip.strftime("%Y-%m-%d %H:%M"),
                        "neutral": bool(ev["competitions"][0].get("neutralSite"))})
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return out


def parse_bpi(j):
    """ESPN predictor -> {hm, tot, pa}: home margin, total and away win %. ESPN fills in one side or both."""
    for side, sign in (("homeTeam", 1), ("awayTeam", -1)):
        st = {s.get("name", "").lower(): s.get("value") for s in (j.get(side) or {}).get("statistics") or []}
        if st.get("teampredptdiff") is None or st.get("gameprojection") is None:
            continue
        own, opp = st.get("teamexpectedpts"), st.get("oppexpectedpts")
        p = float(st["gameprojection"])
        return {"hm": sign * float(st["teampredptdiff"]), "tot": own + opp if own is not None and opp is not None else None,
                "pa": p if side == "awayTeam" else 100 - p}
    return None


def fetch_injuries():
    """[{team, player, status, espn_date}] for the whole league."""
    out = []
    for t in get(f"{SITE}/injuries").json().get("injuries", []):
        for i in t.get("injuries", []):
            nm, st = (i.get("athlete") or {}).get("displayName"), str(i.get("status") or "")
            if nm and st:
                out.append({"team": t.get("displayName", ""), "player": nm, "status": st, "espn_date": str(i.get("date") or "")})
    return out


def track_injuries(now, injlog, state, note):
    """Compare with the last run and log every status change. The first run only sets the starting point."""
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    try:
        cur = {(x["team"], x["player"]): x for x in fetch_injuries()}
    except Exception as e:
        note.append(f"Injuries: {str(e)[:100]}")
        return None
    old = {(x["team"], x["player"]): x for x in read(INJ)}
    if len(cur) < 0.6 * len(old) or not cur:                                 # a half-empty answer would look like everyone got healthy
        note.append(f"Injuries: only {len(cur)} players came back, kept the last list")
        return old
    n = 0
    if old:
        for k in sorted(set(old) | set(cur)):
            was, is_ = old.get(k, {}).get("status", ""), cur.get(k, {}).get("status", "")
            if was != is_:
                injlog.append({"ts": stamp, "team": k[0], "player": k[1], "was": was or "Not listed", "now": is_ or "Not listed",
                               "espn_date": cur.get(k, {}).get("espn_date", "")})
                n += 1
    else:
        state["inj_since"] = stamp
    write(INJ, ["team", "player", "status", "espn_date"], sorted(cur.values(), key=lambda x: (x["team"], x["player"])))
    note.append(f"Injuries: {len(cur)} players listed, {n} status changes this run")
    return cur


def refresh_players(now, state, note):
    """Points per game for every player, once a day."""
    if state.get("players") == now.strftime("%Y-%m-%d") and os.path.exists(PLAYERS):
        return
    url = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/statistics/byathlete"
    try:
        out, page, pages = [], 1, 1
        while page <= min(pages, 10):
            j = get(url, region="us", lang="en", contentorigin="espn", isqualified="false", page=page, limit=100,
                    sort="offensive.avgPoints:desc", season=2027, seasontype=2).json()
            pages = int((j.get("pagination") or {}).get("pages") or 1)
            for a in j.get("athletes", []):
                off = next((c for c in a.get("categories", []) if c.get("name") == "offensive"), {})
                v = off.get("values") or []
                if v:
                    out.append({"player": a["athlete"]["displayName"], "ppg": fmt(float(v[0]), 1)})
            page += 1
        p = [float(x["ppg"]) for x in out]
        if len(out) < 200 or p[:50] != sorted(p[:50], reverse=True) or not 20 < p[0] < 45:     # sanity check: the field is unlabeled
            raise ValueError(f"unexpected scoring list ({len(out)} players)")
        write(PLAYERS, ["player", "ppg"], out)
        state["players"] = now.strftime("%Y-%m-%d")
        note.append(f"Scoring averages: {len(out)} players")
    except Exception as e:
        note.append(f"Scoring averages: {str(e)[:100]}")


def ppg_map():
    return {x["player"]: num(x["ppg"]) for x in read(PLAYERS)}


def inj_text(cur, team, ppg):
    L = [(-(ppg.get(x["player"]) or 0), 0 if x["status"].lower() == "out" else 1, x) for x in cur.values() if x["team"] == team]
    return "; ".join(f"{x['player']} ({x['status']}{f', {-p:.1f} pts' if p else ''})" for p, _, x in sorted(L, key=lambda t: t[:2]))


def test_official(now, state):
    """Once a day until it works: can this script read the NBA's own injury report files, today's and an older one?"""
    if state.get("official_day") == now.strftime("%Y-%m-%d"):
        return
    state["official_day"], out = now.strftime("%Y-%m-%d"), []
    page = ""
    for name, url in (("page", "https://official.nba.com/nba-injury-report"), ("old file", "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-11-19_11_30AM.pdf")):
        try:
            x = requests.get(url, headers=UA, timeout=20)
            out.append(f"{name}: {x.status_code}, {len(x.content)} bytes, {x.headers.get('content-type', '')}, starts {x.content[:5]!r}")
            page = x.text if name == "page" and x.ok else page
        except Exception as e:
            out.append(f"{name}: {type(e).__name__}")
    links = re.findall(r"https://[^\"']+Injury-Report_[^\"']+\.pdf", page)
    out.append(f"links on the page: {len(links)}" + (f", last {links[-1]}" if links else ""))
    if links:
        try:
            x = requests.get(links[-1], headers=UA, timeout=20)
            out.append(f"latest file: {x.status_code}, {len(x.content)} bytes, starts {x.content[:5]!r}")
        except Exception as e:
            out.append(f"latest file: {type(e).__name__}")
    state["official"] = out


def same_team(full, nick):
    return full.lower() == nick.lower() or full.lower().endswith(" " + nick.lower())


def collect(now, games, log, note):
    st = module("splits_tracker.py", [("ncaab", "nba")])
    pr = module("prices.py", [("ncaab", "nba")])
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    last = {}
    for r in log:
        last[r["game"]] = r
    seen = 0
    for i in range(2):
        day = (now + timedelta(days=i)).strftime("%Y-%m-%d")
        try:
            main = get(SAO, date=day).text
            if st.page_date(main) not in (day, None):
                continue
            cons = get(SAO + "/consensus-picks", date=day).text
            rows = st.parse(cons) if st.page_date(cons) == day else []
        except Exception as e:
            note.append(f"ScoresAndOdds {day}: {str(e)[:100]}")
            continue
        teams, tips, px, ml = st.parse_teams(main), st.parse_tips(main)[0], pr.parse_prices(main), st.parse_ml_odds(main)
        todo = {}
        for slug, (away, home) in teams.items():
            tip = parse_time(tips.get(slug))
            if tip and now >= tip:
                continue                                                     # frozen at tip-off
            todo[slug] = (away, home)
        have = {(r["slug"], r["market"]) for r in rows if r["bets_a"] is not None}
        try:
            extra = [r for r in st.details_rows(main, have | {(s, m) for s in teams if s not in todo for m in st.MARKETS}, limit=16)]
        except Exception:
            extra = []
        pc = {}
        for r in [x for x in rows if x["bets_a"] is not None] + extra:
            if r["slug"] in todo:
                v = side_pcts(r, *todo[r["slug"]])
                if v:
                    pc[(r["slug"], r["market"])] = v
        for slug, (away, home) in todo.items():
            k = f"{day}_{slug}"
            g = games.setdefault(k, {"game": k, "date": day, "slug": slug, "first_seen": stamp})
            g.update(away=away, home=home, last_seen=stamp)
            if tips.get(slug):
                g["tip_et"] = tips[slug]
            p = px.get(slug, {})
            for src, dst in (("open_spread_away", "open_spread"), ("open_total", "open_total"), ("spread_away", "spread"),
                             ("spread_away_price", "spread_apx"), ("spread_home_price", "spread_hpx"), ("total", "total"),
                             ("over_price", "over_px"), ("under_price", "under_px")):
                if p.get(src) not in (None, ""):
                    g[dst] = fmt(p[src]) if isinstance(p[src], float) else p[src]
            if slug in ml:
                g["ml_a"], g["ml_h"] = ml[slug]
            row = {"game": k, "spread": g.get("spread", ""), "total": g.get("total", ""), "ml_a": g.get("ml_a", ""), "ml_h": g.get("ml_h", "")}
            for mk, (b, m) in (("spread", ("sb", "sm")), ("total", ("tb", "tm")), ("moneyline", ("mb", "mm"))):
                v = pc.get((slug, mk))
                row[b], row[m] = (str(v[0]), str(v[1])) if v else ("", "")
            row = {c: str(row.get(c, "")) for c in LF if c != "ts"}
            prev = last.get(k)
            if any(row[c] for c in LF[2:]) and (prev is None or any(str(prev.get(c, "")) != row[c] for c in LF[2:])):
                row["ts"] = stamp                                            # only changes are logged
                log.append(row)
                last[k] = row
            seen += 1
        note.append(f"{day}: {len(todo)} games before tip-off, splits for {len({s for s, _ in pc})}")
    return seen


def project(now, games, rat, inj, ppg, note):
    """ESPN ids, BPI, our ratings and injuries for games that have not tipped off."""
    up = [g for g in games.values() if g.get("tip_et") and parse_time(g["tip_et"]) and parse_time(g["tip_et"]) > now]
    if not up:
        return
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    evs = {}
    for d in sorted({g["date"] for g in up}):
        try:
            evs[d] = espn_events(d)
        except Exception as e:
            note.append(f"ESPN schedule {d}: {str(e)[:100]}")
    ok, err = 0, ""
    for g in up:
        ev = next((x for x in evs.get(g["date"], []) if same_team(x["away"], g["away"]) and same_team(x["home"], g["home"])), None)
        if not ev:
            continue
        g["event_id"] = ev["id"]
        if inj is not None:
            g["inj_a"], g["inj_h"] = inj_text(inj, ev["away"], ppg), inj_text(inj, ev["home"], ppg)
        try:
            b = parse_bpi(get(CORE.format(e=ev["id"])).json())
            if b:
                g.update(bpi_hm=fmt(b["hm"], 2), bpi_tot=fmt(b["tot"], 1), bpi_pa=fmt(b["pa"], 1), bpi_saved=stamp)
                ok += 1
        except Exception as e:
            err = str(e)[:120]
        if rat:
            p = predict(rat, ev["away_id"], ev["home_id"], ev["neutral"])
            if p:
                g.update(our_hm=fmt(p[0], 2), our_tot=fmt(p[1], 1), our_saved=stamp)
    note.append(f"ESPN BPI: saved for {ok} of {len(up)} games" + (f" ({err})" if err else ""))


# ---------------------------------------------------------------- our ratings (plain Python, no extra packages)
HALF_LIFE, SHRINK, MIN_GAMES = 60, 5.0, 150


def solve(A, y):
    n = len(y)
    M = [A[i][:] + [y[i]] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        pc = M[c]
        for r in range(c + 1, n):
            f = M[r][c] / pc[c]
            if f:
                Mr = M[r]
                for k in range(c, n + 1):
                    Mr[k] -= f * pc[k]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (M[i][n] - sum(M[i][k] * x[k] for k in range(i + 1, n))) / M[i][i]
    return x


def fit(train, day):
    """Points scored = league level + offense - opponent defense + home edge. Recent games weigh more, and ratings shrink to average."""
    if len(train) < MIN_GAMES:
        return None
    teams = sorted({g["a"] for g in train} | {g["h"] for g in train})
    ix, n = {t: i for i, t in enumerate(teams)}, len(teams)
    N = 2 * n + 2
    A = [[0.0] * N for _ in range(N)]
    y = [0.0] * N
    d0 = datetime.strptime(day, "%Y-%m-%d")
    for g in train:
        w = 0.5 ** ((d0 - g["d"]).days / HALF_LIFE)
        e = 0.0 if g["n"] else 0.5
        for off, dfn, he, pts in ((g["h"], g["a"], e, g["hs"]), (g["a"], g["h"], -e, g["as"])):
            v = ((ix[off], 1.0), (n + ix[dfn], 1.0), (N - 2, he), (N - 1, 1.0))
            for i, a in v:
                y[i] += w * a * pts
                for j, b in v:
                    A[i][j] += w * a * b
    for i in range(2 * n):
        A[i][i] += SHRINK
    A[N - 2][N - 2] += 1.0
    b = solve(A, y)
    return {"off": {t: b[ix[t]] for t in teams}, "alw": {t: b[n + ix[t]] for t in teams}, "home": b[N - 2], "base": b[N - 1]}


def predict(r, away, home, neutral):
    if away not in r["off"] or home not in r["off"]:
        return None
    o, d = r["off"], r["alw"]
    return (o[home] + d[away] - o[away] - d[home] + (0 if neutral else r["home"]),
            2 * r["base"] + o[home] + d[away] + o[away] + d[home])


def season_rows():
    out = []
    for r in read(SEASON):
        if r["date_et"] < SEASON_START or num(r["home_score"]) is None:
            continue
        out.append({"id": r["event_id"], "date": r["date_et"], "d": datetime.strptime(r["date_et"], "%Y-%m-%d"), "a": r["away_id"], "h": r["home_id"],
                    "as": num(r["away_score"]), "hs": num(r["home_score"]), "n": r["neutral"] == "1", "cs": num(r["spread_away"]), "ct": num(r["total"])})
    return out


def backfill_ratings(S):
    """What the ratings would have said before each finished game, using only earlier days. Each game is computed once and kept."""
    old = {r["event_id"]: r for r in read(BACK)}
    need = sorted({g["date"] for g in S if g["id"] not in old})
    for day in need:
        m = fit([g for g in S if g["date"] < day], day)
        for g in S:
            if g["date"] == day and g["id"] not in old:
                p = predict(m, g["a"], g["h"], g["n"]) if m else None
                old[g["id"]] = {"event_id": g["id"], "date": day, "hm": fmt(p[0], 2) if p else "", "tot": fmt(p[1], 1) if p else ""}
    write(BACK, ["event_id", "date", "hm", "tot"], sorted(old.values(), key=lambda r: (r["date"], r["event_id"])))
    return old


def refresh_season(now, state, note):
    """Scores and closing lines from ESPN, every three hours."""
    prev = parse_time(state.get("season", ""))
    if prev and now - prev < timedelta(hours=3) and os.path.exists(SEASON):
        return
    os.environ["SEASONS"] = "2027"
    try:
        module("season.py", [("mens-college-basketball", "nba"), ("groups=50&", ""), ("season_games.csv", SEASON),
                             ("season_teams.csv", "nba_season_teams.csv"), ("season_debug.txt", "nba_season_debug.txt")]).main()
        state["season"] = now.strftime("%Y-%m-%d %H:%M")
    except Exception as e:
        note.append(f"Season scores: {str(e)[:100]}")


# ---------------------------------------------------------------- tags and grading
def tags_for(g, rows):
    """[(market, code, side)] with side 'a' (away / over) or 'b' (home / under), from the rows saved before tip-off."""
    out = []
    for mk, b, m in (("spread", "sb", "sm"), ("total", "tb", "tm")):
        L = [(r["ts"], num(r[mk])) for r in rows if num(r[mk]) is not None]
        if not L:
            continue
        cur = L[-1][1]
        ref = num(g.get("open_" + mk))
        ref = L[0][1] if ref is None else ref
        # toward the away side means a smaller away line; toward the over means a larger total
        toward = lambda x: "a" if (x < 0) == (mk == "spread") else "b"
        mv = cur - ref
        last = next((r for r in reversed(rows) if num(r[m]) is not None and num(r[b]) is not None), None)
        big = abs(mv) >= BIG[mk]
        if big:
            out.append((mk, "big", toward(mv)))
        if last:
            money, bets = num(last[m]), num(last[b])
            if not big and abs(mv) >= MOVE[mk]:
                s = toward(mv)
                own = money if s == "a" else 100 - money
                if own >= CROWD:
                    out.append((mk, "crowd", s))
                elif 100 - own >= CROWD:
                    out.append((mk, "reverse", s))
            if abs(money - bets) >= GAP:
                out.append((mk, "gap", "a" if money > bets else "b"))
        if not big:
            T = [(datetime.strptime(t, "%Y-%m-%d %H:%M:%S"), x) for t, x in L]
            best = max(((x2 - x1) for i, (t1, x1) in enumerate(T) for t2, x2 in T[i + 1:] if t2 - t1 <= timedelta(minutes=60)), key=abs, default=0)
            if abs(best) >= FAST[mk]:
                out.append((mk, "fast", toward(best)))
    return out


def when(ts):
    return datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")


def game_news(g, injlog, ppg, key_only=True):
    """Status changes for either team between the first snapshot and tip-off."""
    tip, t0 = parse_time(g.get("tip_et")), g.get("first_seen", "")
    end = tip.strftime("%Y-%m-%d %H:%M:%S") if tip else "9"
    return [x for x in injlog if t0 < x["ts"] < end and (same_team(x["team"], g["away"]) or same_team(x["team"], g["home"]))
            and (not key_only or (ppg.get(x["player"]) or 0) >= KEY_PPG)]


def timing(g, rows, mk, side, news):
    """Which came first for the line's move toward this side: 'after', 'same', 'before', 'none', or 'pre' when most of it happened before tracking."""
    L = [(r["ts"], num(r[mk])) for r in rows if num(r[mk]) is not None]
    if not L:
        return None
    sign = (-1 if side == "a" else 1) if mk == "spread" else (1 if side == "a" else -1)
    if mk == "spread":                                      # losing a player only explains a move against his team; getting one back, toward it
        sev = lambda st: {"out": 2, "not listed": 0}.get(st.lower(), 1)
        helps = lambda x: x["team"] if sev(x["now"]) < sev(x["was"]) else None
        me, them = (g["away"], g["home"]) if side == "a" else (g["home"], g["away"])
        news = [x for x in news if (same_team(x["team"], me) if helps(x) else same_team(x["team"], them))]
    pts = dict.fromkeys(NEWS, 0.0)
    ref = num(g.get("open_" + mk))
    if ref is not None:
        pts["pre"] += max(0.0, sign * (L[0][1] - ref))
    for (_, x0), (t1, x1) in zip(L, L[1:]):
        step = sign * (x1 - x0)
        if step <= 0:
            continue
        d = [(when(t1) - when(x["ts"])).total_seconds() / 60 for x in news]
        lab = ("same" if any(abs(v) < 5 for v in d) else "after" if any(5 <= v <= AFTER_MIN for v in d)
               else "before" if any(-BEFORE_MIN <= v <= -5 for v in d) else "none")
        pts[lab] += step
    best = max(pts, key=pts.get)
    return best if pts[best] > 0 else None


def result(mk, side, s):
    """1 win, 0 loss, None push or no line: did this side beat the closing line?"""
    x = (s["as"] - s["hs"] + s["cs"]) if mk == "spread" and s["cs"] is not None else ((s["as"] + s["hs"] - s["ct"]) if mk == "total" and s["ct"] is not None else 0)
    return None if x == 0 else int((x > 0) == (side == "a"))


def rec(v):
    v = [x for x in v if x is not None]
    w = sum(v)
    return f"{w}-{len(v) - w}", (f"{100 * w / len(v):.0f}%" if v else "–")


def grade_model(pairs):
    """pairs = [(home margin, total, season row)] -> average misses and records by size of gap from the close."""
    P = [(h, t, s) for h, t, s in pairs if s["cs"] is not None and s["ct"] is not None]
    if not P:
        return None
    avg = lambda L: sum(L) / len(L) if L else None
    hm = lambda s: s["hs"] - s["as"]
    T = [(t, s) for _, t, s in P if t is not None]
    out = {"n": len(P), "mm": avg([abs(h - hm(s)) for h, _, s in P]), "cm": avg([abs(s["cs"] - hm(s)) for _, _, s in P]),
           "mt": avg([abs(t - s["as"] - s["hs"]) for t, s in T]), "ct": avg([abs(s["ct"] - s["as"] - s["hs"]) for _, s in T]), "bands": []}
    for name, lo, hi in BANDS:
        sp = [result("spread", "b" if h > s["cs"] else "a", s) for h, _, s in P if lo <= abs(h - s["cs"]) < hi and h != s["cs"]]
        to = [result("total", "a" if t > s["ct"] else "b", s) for t, s in T if lo <= abs(t - s["ct"]) < hi and t != s["ct"]]
        out["bands"].append((name, rec(sp), rec(to)))
    return out


# ---------------------------------------------------------------- page
CSS = """:root{--bg:#f6f6f4;--card:#fff;--text:#1c1c1a;--text2:#5d5d58;--muted:#72726d;--line:#e3e3df;--accent:#2f6fd6;--warn:#8a5a00;--warnbg:#fbf0d9;--nd:#d9d9d5}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1e;--text:#ececea;--text2:#b5b5b0;--muted:#9a9a95;--line:#343432;--accent:#6aa0f0;--warn:#f0c56a;--warnbg:#3a2f14;--nd:#454542}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}main{max-width:680px;margin:0 auto;padding:14px}
h1{font-size:18px;font-weight:600;margin:0}h2.day{font-size:14px;margin:18px 0 8px;color:var(--text2)}.sub,.note{color:var(--muted);font-size:12px;margin:2px 0 10px}a{color:var(--accent)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:0 0 12px}.card h3{font-size:16px;font-weight:600;margin:0;display:flex;justify-content:space-between;gap:8px}
.card h3 span{color:var(--muted);font-weight:400;font-size:13px;white-space:nowrap}h4{font-size:13px;margin:12px 0 2px;display:flex;justify-content:space-between;gap:8px}h4 span{font-weight:400;color:var(--text2);text-align:right}
.b{display:grid;grid-template-columns:48px 1fr;gap:8px;align-items:center;font-size:12px;color:var(--text2);margin:3px 0}.b i{font-style:normal;display:grid;grid-template-columns:36px 1fr 36px;gap:6px;align-items:center}
.b u{display:block;height:7px;border-radius:4px;background:var(--nd);overflow:hidden}.b u s{display:block;height:100%;background:var(--accent)}.b em{font-style:normal;text-align:right}
table{width:100%;border-collapse:collapse;font-size:13px;margin:6px 0}th,td{padding:4px 5px;text-align:right;border-top:1px solid var(--line)}th{font-weight:500;color:var(--muted);font-size:12px}th.l,td.l{text-align:left}
.t{font-size:12px;background:var(--warnbg);color:var(--warn);padding:5px 10px;border-radius:8px;margin:6px 0 0}.inj{font-size:12px;color:var(--text2);margin:8px 0 0}
.tl{display:grid;grid-template-columns:92px 1fr;gap:8px;font-size:13px;margin:5px 0;color:var(--text2)}.tl b{color:var(--text)}details{margin:8px 0 0}summary{font-size:13px;color:var(--accent);cursor:pointer}svg{display:block;width:100%;height:auto}"""
E = html.escape


def dec(a):
    a = num(a)
    return "" if not a else f"{(1 + a / 100 if a > 0 else 1 + 100 / abs(a)):.2f}"


def sgn(x):
    return "PK" if x == 0 else f"{x:+g}"


def t12(t, f="%a %-I:%M %p"):
    return t.strftime(f)


def bar(lab, a, l, r):
    a = num(a)
    if a is None:
        return ""
    return f"<div class='b'><span>{lab}</span><i><span>{a:.0f}%</span><u><s style='width:{a:.0f}%'></s></u><em>{100 - a:.0f}%</em></i></div>"


def gap_chart(rows, b, m, a_name, b_name, seen=None):
    P = [(datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S"), num(r[m]) - num(r[b])) for r in rows if num(r[m]) is not None and num(r[b]) is not None]
    if not P:
        return "<p class='note'>Percentages not posted yet.</p>"
    try:                                                    # only changes are logged, so the last value held until the latest check
        end = datetime.strptime(seen or "", "%Y-%m-%d %H:%M:%S")
        if end > P[-1][0]:
            P.append((end, P[-1][1]))
    except ValueError:
        pass
    t0, t1 = P[0][0], P[-1][0]
    span = (t1 - t0).total_seconds() or 1
    top = max(20, max(abs(y) for _, y in P) * 1.15)
    X, Y = lambda t: 8 + 324 * (t - t0).total_seconds() / span, lambda v: 47 - 30 * v / top
    d = f"M{X(t0):.1f},{Y(P[0][1]):.1f}" + "".join(f" H{X(t):.1f} V{Y(v):.1f}" for t, v in P[1:])     # steps: each value held until it changed
    v = P[-1][1]
    say = f"Money is {abs(v):.0f} points above bets on {a_name if v > 0 else b_name}" if v else "Money and bets are level"
    return (f"<svg viewBox='0 0 340 106' role='img' aria-label='{E(say)}'><line x1='8' x2='332' y1='47' y2='47' stroke='var(--line)'/>"
            f"<path d='{d}' fill='none' stroke='var(--accent)' stroke-width='2'/><circle cx='{X(t1):.1f}' cy='{Y(v):.1f}' r='3' fill='var(--accent)'/>"
            f"<g font-size='10' fill='var(--muted)'><text x='8' y='10'>More money than bets on {E(a_name)}</text><text x='8' y='90'>More on {E(b_name)}</text>"
            f"<text x='8' y='103'>{t12(t0)}</text><text x='332' y='103' text-anchor='end'>{t12(t1)}</text></g></svg><p class='note'>{E(say)}</p>")


def tag_side(g, mk, side):
    return ("Over" if side == "a" else "Under") if mk == "total" else (g["away"] if side == "a" else g["home"])


def tag_text(g, rows, mk, code, side, news):
    """The tag in words, with the numbers from the card that set it off."""
    ic, nm, _ = TAGS[code]
    who, away = tag_side(g, mk, side), side == "a"
    L = [num(r[mk]) for r in rows if num(r[mk]) is not None]
    ref = num(g.get("open_" + mk))
    ref = L[0] if ref is None else ref
    b, m = ("sb", "sm") if mk == "spread" else ("tb", "tm")
    last = next((r for r in reversed(rows) if num(r[m]) is not None and num(r[b]) is not None), None)
    pc = lambda c, own=True: f"{num(last[c]) if away == own else 100 - num(last[c]):.0f}%"
    line = f"{g['away']} {sgn(ref)} \u2192 {sgn(L[-1])}" if mk == "spread" else f"{ref:g} \u2192 {L[-1]:g}"
    other = tag_side(g, mk, "b" if away else "a")
    why = {"big": line, "crowd": f"{line}, {pc(m)} of money on {who}" if last else line,
           "reverse": f"{line}, but {pc(m, False)} of money on {other}" if last else line,
           "gap": f"{pc(b)} of bets, {pc(m)} of money" if last else "", "fast": "within an hour"}[code]
    tm = timing(g, rows, mk, side, news) if code != "gap" else None
    why += f" \u00b7 {'mostly ' if tm == 'pre' else ''}{NEWS[tm]}" if tm else ""
    return f"{ic} <b>{mk.capitalize()}: {nm.lower()} {'on' if code == 'gap' else 'toward'} {E(who)}</b><br>{E(why)}".replace("moved with the crowd toward", "moved with the crowd to")


def timeline(g, rows, injlog, ppg):
    """Line moves and status changes in one list, newest first."""
    ev, prev = [], {}
    for x in rows:
        for mk in ("spread", "total"):
            v = num(x[mk])
            if v is not None and prev.get(mk) is not None and v != prev[mk]:
                ev.append((x["ts"], "\U0001F4C9" if mk == "spread" else "\U0001F3AF",
                           f"Spread: {g['away']} {sgn(prev[mk])} \u2192 {sgn(v)}" if mk == "spread" else f"Total: {prev[mk]:g} \u2192 {v:g}", False))
            prev[mk] = v if v is not None else prev.get(mk)
    for x in game_news(g, injlog, ppg, key_only=False):
        p = ppg.get(x["player"])
        ev.append((x["ts"], "\U0001F3E5", f"{x['player']}{f' ({p:.1f} pts)' if p else ''}: {x['was']} \u2192 {x['now']}", (p or 0) >= KEY_PPG))
    ev.sort(key=lambda t: t[0], reverse=True)
    body = "".join(f"<p class='tl'><span>{t12(when(t))}</span><span>{ic} {'<b>' if key else ''}{E(tx)}{'</b>' if key else ''}</span></p>" for t, ic, tx, key in ev)
    start = f"<p class='tl'><span>{t12(when(g['first_seen']))}</span><span>Tracking began</span></p>" if g.get("first_seen") else ""
    return (f"<details><summary>Timeline: line moves and injuries ({len(ev)})</summary>{body}{start}"
            f"<p class='note'>Checked about every 15 minutes. Bold means a player averaging {KEY_PPG}+ points.</p></details>")


def card(g, rows, records, injlog, ppg):
    A, H = g["away"], g["home"]
    sp, to, tip = num(g.get("spread")), num(g.get("total")), parse_time(g.get("tip_et"))
    lastv = lambda c: next((r[c] for r in reversed(rows) if r.get(c) not in (None, "")), None)
    o = [f"<div class='card' id='{E(g['game'])}'><h3>{E(A)} @ {E(H)}<span>{t12(tip) + ' ET' if tip else ''}</span></h3>"]
    chips, news = tags_for(g, rows), game_news(g, injlog, ppg)
    for mk, code, side in chips:
        w = records.get((mk, code))
        o.append(f"<div class='t'>{tag_text(g, rows, mk, code, side, news)}{' · tag record ' + w[0] if w and w[0] != '0-0' else ''}</div>")
    os_, ot = num(g.get("open_spread")), num(g.get("open_total"))
    if sp is not None:
        o.append(f"<h4>Spread: {E(A)} {sgn(sp)}<span>{'opened ' + sgn(os_) + ' · ' if os_ is not None else ''}{dec(g.get('spread_apx'))} / {dec(g.get('spread_hpx'))}</span></h4>")
        o.append(f"<div class='b'><span></span><i><span>{E(ABBR.get(A.lower(), '').split(' ')[-1])}</span><span></span><em>{E(ABBR.get(H.lower(), '').split(' ')[-1])}</em></i></div>")
        o.append(bar("Bets", lastv("sb"), A, H) + bar("Money", lastv("sm"), A, H))
    if to is not None:
        o.append(f"<h4>Total: {to:g}<span>{f'opened {ot:g} · ' if ot is not None else ''}{dec(g.get('over_px'))} / {dec(g.get('under_px'))}</span></h4>")
        o.append("<div class='b'><span></span><i><span>Over</span><span></span><em>Under</em></i></div>" + bar("Bets", lastv("tb"), "", "") + bar("Money", lastv("tm"), "", ""))
    if g.get("ml_a"):
        o.append(f"<h4>Moneyline<span>{E(A)} {dec(g['ml_a'])} / {E(H)} {dec(g['ml_h'])}</span></h4>" + bar("Bets", lastv("mb"), A, H) + bar("Money", lastv("mm"), A, H))
    pr = []
    for nm, k in (("Our ratings", "our"), ("ESPN BPI", "bpi")):
        h, t = num(g.get(k + "_hm")), num(g.get(k + "_tot"))
        if h is None:
            pr.append(f"<tr><td class='l'>{nm}</td><td colspan='2'>not available</td></tr>")
            continue
        ds = "" if sp is None else (f" <small>({abs(h - sp):.1f} toward {E(H if h > sp else A)})</small>" if abs(h - sp) >= .05 else " <small>(same)</small>")
        dt = "" if to is None or t is None else (f" <small>({abs(t - to):.1f} {'over' if t > to else 'under'})</small>" if abs(t - to) >= .05 else " <small>(same)</small>")
        pr.append(f"<tr><td class='l'>{nm}</td><td>{E(A)} {sgn(round(h, 1))}{ds}</td><td>{f'{t:.1f}' if t is not None else ''}{dt}</td></tr>")
    o.append(f"<table><tr><th class='l'>Projection</th><th>Spread</th><th>Total</th></tr>{''.join(pr)}</table>")
    for nm, k in ((A, "inj_a"), (H, "inj_h")):
        if g.get(k):
            o.append(f"<p class='inj'><b>{E(nm)}:</b> {E(g[k])}</p>")
    o.append(timeline(g, rows, injlog, ppg))
    o.append("<details><summary>Money minus bets over time</summary><h4>Spread</h4>" + gap_chart(rows, "sb", "sm", A, H, g.get("last_seen")) + "<h4>Total</h4>" + gap_chart(rows, "tb", "tm", "Over", "Under", g.get("last_seen")) + "</details></div>")
    return "".join(o)


def model_table(nm, G, why):
    if not G:
        return f"<div class='card'><h3>{nm}</h3><p class='note'>{why} No graded games yet.</p></div>"
    f = lambda x: "–" if x is None else f"{x:.1f}"
    b = "".join(f"<tr><td class='l'>{n}</td><td>{s[0]}</td><td>{s[1]}</td><td>{t[0]}</td><td>{t[1]}</td></tr>" for n, s, t in G["bands"])
    return (f"<div class='card'><h3>{nm}<span>{G['n']} games</span></h3><p class='note'>{why}</p>"
            f"<table><tr><th class='l'>Average miss</th><th>Model</th><th>Closing line</th></tr><tr><td class='l'>Margin</td><td>{f(G['mm'])}</td><td>{f(G['cm'])}</td></tr>"
            f"<tr><td class='l'>Total</td><td>{f(G['mt'])}</td><td>{f(G['ct'])}</td></tr></table>"
            f"<table><tr><th class='l'>Gap from close</th><th>Spread</th><th>Win</th><th>Total</th><th>Win</th></tr>{b}</table></div>")


def build(now, games, log, S, back, note, injlog=(), ppg=None):
    ppg = ppg or {}
    by = {}
    for r in log:
        by.setdefault(r["game"], []).append(r)
    done = {s["id"]: s for s in S}
    R, N = {}, {}
    for g in games.values():
        s = done.get(g.get("event_id"))
        if s:
            rows, news = by.get(g["game"], []), game_news(g, injlog, ppg)
            for mk, code, side in tags_for(g, rows):
                R.setdefault((mk, code), []).append(result(mk, side, s))
                if code != "gap":
                    N.setdefault((mk, code, timing(g, rows, mk, side, news)), []).append(result(mk, side, s))
    records = {k: rec(v) for k, v in R.items()}
    ours = grade_model([(num(b["hm"]), num(b["tot"]), done[i]) for i, b in back.items() if i in done and num(b["hm"]) is not None])
    bpi = grade_model([(num(g["bpi_hm"]), num(g.get("bpi_tot")), done[g["event_id"]]) for g in games.values() if g.get("event_id") in done and num(g.get("bpi_hm")) is not None])
    up = sorted((g for g in games.values() if parse_time(g.get("tip_et")) and parse_time(g["tip_et"]) > now), key=lambda g: g["tip_et"])
    o = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>NBA tracker</title><style>{CSS}</style></head><body><main>",
         f"<h1>NBA tracker</h1><p class='sub'>Updated {t12(now)} ET · <a href='index.html'>NCAAB</a> · <a href='nhl1p.html'>NHL 1st period</a> · <a href='#models'>Model records</a> · <a href='#tags'>Tag records</a></p>"]
    day = None
    for g in up:
        if g["date"] != day:
            day = g["date"]
            o.append(f"<h2 class='day'>{datetime.strptime(day, '%Y-%m-%d'):%A, %B %-d}</h2>")
        o.append(card(g, by.get(g["game"], []), records, injlog, ppg))
    if not up:
        o.append("<div class='card'>No games before tip-off right now.</div>")
    fin = sorted((g for g in games.values() if g.get("event_id") in done), key=lambda g: g["tip_et"], reverse=True)[:15]
    if fin:
        o.append("<h2 class='day'>Recent finals</h2><div class='card'><table><tr><th class='l'>Game</th><th>Score</th><th>Close</th><th>Covered</th><th>Total</th></tr>")
        for g in fin:
            s = done[g["event_id"]]
            c, t = result("spread", "a", s), result("total", "a", s)
            o.append(f"<tr><td class='l'>{E(g['away'])} @ {E(g['home'])}</td><td style='white-space:nowrap'>{s['as']:.0f}-{s['hs']:.0f}</td><td>{sgn(s['cs']) if s['cs'] is not None else ''} / {fmt(s['ct'])}</td>"
                     f"<td>{'Push' if c is None else E(g['away'] if c else g['home'])}</td><td>{'Push' if t is None else 'Over' if t else 'Under'}</td></tr>")
        o.append("</table></div>")
    o.append("<h2 class='day' id='models'>Model records against the closing line</h2>")
    o.append(model_table("Our ratings", ours, "Each game is projected from earlier results only. No injuries or rest."))
    o.append(model_table("ESPN BPI", bpi, "Saved before tip-off, starting December 24."))
    o.append("<h2 class='day' id='tags'>Tag records against the closing line</h2><div class='card'><table><tr><th class='l'>Tag</th><th>Spread</th><th>Win</th><th>Total</th><th>Win</th></tr>")
    for c, (ic, nm, _) in TAGS.items():
        a, b = records.get(("spread", c), ("0-0", "–")), records.get(("total", c), ("0-0", "–"))
        o.append(f"<tr><td class='l'>{ic} {nm}</td><td>{a[0]}</td><td>{a[1]}</td><td>{b[0]}</td><td>{b[1]}</td></tr>")
    o.append("</table>" + "".join(f"<p class='note'><b>{ic} {nm}:</b> {E(w)}.</p>" for ic, nm, w in TAGS.values()) +
             "<p class='note'>At a price of 1.91 you need 52.4% to break even. Treat any record under 100 games as noise. The rules were fixed on December 24, before any NBA splits were graded.</p></div>")
    o.append("<h2 class='day' id='news'>Line moves by injury timing</h2><div class='card'><table><tr><th class='l'>Move</th><th>Spread</th><th>Win</th><th>Total</th><th>Win</th></tr>")
    for c in ("reverse", "crowd", "fast", "big"):
        o.append(f"<tr><td class='l' colspan='5'><b>{TAGS[c][0]} {TAGS[c][1]}</b></td></tr>")
        for k, nm in NEWS.items():
            a, b = rec(N.get(("spread", c, k), [])), rec(N.get(("total", c, k), []))
            if a[0] != "0-0" or b[0] != "0-0" or k in ("none", "after"):
                o.append(f"<tr><td class='l'>{nm.capitalize()}</td><td>{a[0]}</td><td>{a[1]}</td><td>{b[0]}</td><td>{b[1]}</td></tr>")
    o.append(f"</table><p class='note'>Did the side the line moved toward beat the close? News means a status change for a player averaging {KEY_PPG}+ points. "
             f"\"After\" is a move within {AFTER_MIN} minutes of the change; \"before\" is a move up to {BEFORE_MIN // 60} hours ahead of it. If a move has several parts, the largest part sets the label. For spreads, the news also has to point the same way as the move. ESPN can be slower than the news itself.</p></div>")
    o.append(f"<p class='note'>Last run: {E(' · '.join(note))}</p></main></body></html>")
    os.makedirs("docs", exist_ok=True)
    open("docs/nba.html", "w", encoding="utf-8").write("".join(o))
    return ours, bpi


def main(now=None):
    now = now or datetime.now(ET)
    note = []
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    refresh_season(now, state, note)
    S = season_rows()
    back = backfill_ratings(S)
    rat = fit(S, now.strftime("%Y-%m-%d"))
    games, log = {g["game"]: g for g in read(GAMES)}, read(LOG)
    collect(now, games, log, note)
    refresh_players(now, state, note)
    injlog, ppg = read(INJLOG), ppg_map()
    inj = track_injuries(now, injlog, state, note)
    write(INJLOG, INJF, injlog)
    project(now, games, rat, inj, ppg, note)
    test_official(now, state)
    write(GAMES, GF, sorted(games.values(), key=lambda g: g["game"]))
    write(LOG, LF, log)
    ours, bpi = build(now, games, log, S, back, note, injlog, ppg)
    state.update(run=now.strftime("%Y-%m-%d %H:%M"), note=note, finished=len(S), log_rows=len(log))
    json.dump(state, open(STATE, "w"), indent=1)
    print("\n".join(note))
    return ours, bpi


if __name__ == "__main__":
    main()
