"""NBA tracker: splits, lines, prices, projections and injuries, saved until tip-off, then graded against the closing line.

Reads ScoresAndOdds with the NCAAB parsers (league name swapped) and ESPN for schedule, BPI projections, injuries, scores
and closing lines. Writes only nba_* files and docs/nba.html. Games are keyed by date + matchup, because NBA teams meet
several times a season and the matchup name alone would mix those games together.

Spread convention everywhere: the AWAY team's line. It equals the home margin the market expects (away -4.5 -> home by -4.5).
"""
import csv
import html
import io
import json
import os
import re
import sys
import time
import types
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

import fairprice
import gapcheck
import nav
import splitchart

ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}
SAO = "https://www.scoresandodds.com/nba"
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{e}/competitions/{e}/predictor"
SEASON_START = "2026-10-20"
GAMES, LOG, BACK, STATE, SEASON = "nba_games.csv", "nba_log.csv", "nba_ratings.csv", "nba_state.json", "nba_season_games.csv"
INJ, INJLOG, PLAYERS = "nba_injuries.csv", "nba_injury_log.csv", "nba_players.csv"
INJF = ["ts", "team", "player", "was", "now", "espn_date", "game", "src"]
INJC = ["game", "team", "player", "status", "src", "asof"]
GF = ["game", "date", "slug", "away", "home", "event_id", "tip_et", "first_seen", "last_seen",
      "open_spread", "open_total", "spread", "spread_apx", "spread_hpx", "total", "over_px", "under_px", "ml_a", "ml_h",
      "bpi_hm", "bpi_tot", "bpi_pa", "bpi_saved", "our_hm", "our_tot", "our_saved", "our_adj", "our_if", "inj_a", "inj_h", "inj_sa", "inj_sh", "e_to"]
LF = ["ts", "game", "spread", "total", "ml_a", "ml_h", "sb", "sm", "tb", "tm", "mb", "mm"]   # b/m = bets/money % on away or over
# ---- tag rules, fixed 2026-12-24 before any NBA splits were graded ----
MOVE = {"spread": 1.0, "total": 1.5}
BIG = {"spread": 4.5, "total": 6.0}          # moves this large are usually news, so they are kept out of the other move tags
FAST = {"spread": 1.5, "total": 2.0}         # within 60 minutes
CROWD, GAP = 60, 10
# Injury timing, also fixed 2026-12-24. Both sides are read about every 15 minutes, so changes in the same run count as "same time".
STAR_PPG = 15                                # news on a player this big makes our ratings unreliable for that game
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


SEV = {"out": 4, "doubtful": 3, "questionable": 2, "day-to-day": 2, "probable": 1, "available": 0, "not listed": 0}


def sev(st):
    return SEV.get(st.lower(), 2)


def key_of(name):
    """Same key for 'Jimmy Butler III', 'ButlerIII,Jimmy' and accented spellings."""
    if "," in name:
        last, first = name.split(",", 1)
        name = first + " " + last
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    t = re.sub(r"(?<=[a-z.])\s*(Jr|Sr|II|III|IV)\.?$", "", t.strip())
    return re.sub(r"[^a-z]", "", t.lower())


def pretty(squeezed):
    """'WilliamsIII,Robert' -> 'Robert Williams III', for players we have no other spelling for."""
    last, _, first = squeezed.partition(",")
    sp = lambda x: re.sub(r"(?<=[a-z.])(?=[A-Z])", " ", x).strip()
    return f"{sp(first)} {sp(last)}".strip()


PDF = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_%s.pdf"
STAT = "Out|Questionable|Doubtful|Probable|Available"


def report_lines(data):
    """Text lines of the PDF with all spaces removed, because the report's spacing is unreliable."""
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            rows = []
            for w in sorted(page.extract_words(), key=lambda w: (w["top"], w["x0"])):
                if rows and abs(rows[-1][0] - w["top"]) <= 3:
                    rows[-1][1].append(w)
                else:
                    rows.append([w["top"], [w]])
            out += [re.sub(r"\s", "", "".join(w["text"] for w in sorted(ws, key=lambda w: w["x0"]))) for _, ws in rows]
    return out


def parse_report(lines):
    """{(game date, team nickname): {"in": submitted?, "players": {key: (name, status)}}}. G League players are left out."""
    sq = lambda x: re.sub(r"\s", "", x)
    names = {sq(t["name"]): t["name"] for t in read("nba_season_teams.csv")}
    names.update({"LAClippers": "LA Clippers", "LosAngelesClippers": "LA Clippers"})
    nick = {k: next((n for n in ABBR if same_team(v, n)), None) for k, v in names.items()}
    team_re = "|".join(sorted((re.escape(k) for k in names), key=len, reverse=True))
    head = re.compile(r"^(?P<d>\d\d/\d\d/\d{4})?(?P<t>\d\d:\d\d\(ET\))?(?P<m>[A-Z]{3}@[A-Z]{3})?(?P<team>" + team_re + r")?(?P<rest>.*)$")
    row = re.compile(r"^(?P<n>[^,\d/;]{2,30},[^,\d/;]{1,25}?)(?P<s>" + STAT + r")(?P<why>$|[A-Z\-].*)")
    out, day, team = {}, None, None
    for ln in lines:
        m = head.match(ln)
        if m["d"]:
            day = datetime.strptime(m["d"], "%m/%d/%Y").strftime("%Y-%m-%d")
        if m["m"] and not m["team"]:
            team = None
        if m["team"]:
            team = nick[m["team"]]
        if not day or not team:
            continue
        rest = m["rest"]
        if rest.upper().startswith("NOTYETSUBMITTED"):
            out.setdefault((day, team), {"in": False, "players": {}})
            continue
        x = row.match(rest)
        if x or m["team"]:
            b = out.setdefault((day, team), {"in": True, "players": {}})
            if x and not x["why"].upper().startswith("GLEAGUE"):
                b["players"][key_of(x["n"])] = (pretty(x["n"]), x["s"])
    return out


def report_time(tag):
    return datetime.strptime(tag, "%Y-%m-%d_%I_%M%p").replace(tzinfo=ET)


def official_reports(now, state, note):
    """New NBA reports since the last one read, oldest first: [(time, parsed)]. Empty when the site or the format lets us down."""
    try:
        if not state.get("official_ok"):                      # one check against a report whose contents we know
            got = parse_report(report_lines(get(PDF % "2026-11-19_11_30AM").content))
            wolves, blazers = got.get(("2026-11-19", "timberwolves")), got.get(("2026-11-19", "trail blazers"))
            ok = bool(wolves and wolves["players"].get("anthonyedwards", ("", ""))[1] == "Out" and blazers
                      and blazers["players"].get("deniavdija", ("", ""))[1] == "Questionable" and not got.get(("2026-11-19", "bucks"), {"in": True})["in"])
            state["official_check"] = {f"{d} {t}": (sorted(f"{a}: {b}" for a, b in v["players"].values()) if v["in"] else "not submitted") for (d, t), v in got.items()}
            if not ok:
                state["official_lines"] = report_lines(get(PDF % "2026-11-19_11_30AM").content)[:45]
                note.append("NBA report: the format check failed, using ESPN")
                return []
            state["official_ok"] = now.strftime("%Y-%m-%d %H:%M")
            state.pop("official_lines", None)
        tags = re.findall(r"Injury-Report_(\d{4}-\d\d-\d\d_\d\d_\d\d[AP]M)\.pdf", get("https://official.nba.com/nba-injury-report").text)
        if not tags:
            raise ValueError("no reports on the page")
        new = max(report_time(t) for t in tags)
        last = parse_time(state.get("official_last"))
        L, t = [], new
        while len(L) < 12 and (t > last if last else not L):
            L.append(t)
            t -= timedelta(minutes=15)
        out = []
        for t in reversed(L):
            time.sleep(1)
            try:                                              # one bad file must not block the reports after it
                x = requests.get(PDF % t.strftime("%Y-%m-%d_%I_%M%p"), headers=UA, timeout=30)
                p = parse_report(report_lines(x.content)) if x.ok else None
            except Exception:
                p = None
            if p:
                out.append((t, p))
        if out:
            state["official_last"] = out[-1][0].strftime("%Y-%m-%d %H:%M")
            v = out[-1][1].values()
            note.append(f"NBA report {t12(out[-1][0])}: {sum(b['in'] for b in v)} of {len(v)} teams filed")
        return out
    except Exception as e:
        note.append(f"NBA report: {type(e).__name__} {str(e)[:90]}, using ESPN")
        return []


def track_injuries(now, games, injlog, state, ppg, note):
    """Each upcoming game keeps its own list per team: the NBA's report once that team has filed, ESPN until then.
    Status changes are logged; switching from ESPN to the NBA report is not a change unless the player's outlook really differs."""
    up = [g for g in games.values() if parse_time(g.get("tip_et")) and parse_time(g["tip_et"]) > now]
    cur, stamp = {}, now.strftime("%Y-%m-%d %H:%M:%S")
    for x in read(INJ):
        if x.get("game"):                                     # the first row of a team, with no player, says where the list came from
            b = cur.setdefault((x["game"], x["team"]), {"src": x["src"], "asof": x["asof"], "p": {}})
            if x["player"]:
                b["p"][key_of(x["player"])] = (x["player"], x["status"])
    known = {key_of(n): n for n in ppg}
    espn = None
    try:
        espn = fetch_injuries()
        if len(espn) < 0.6 * int(state.get("espn_n") or 0) or not espn:       # a half-empty answer would look like everyone got healthy
            note.append(f"ESPN injuries: only {len(espn)} players came back, kept the last list")
            espn = None
        else:
            state["espn_n"] = len(espn)
            known.update({key_of(x["player"]): x["player"] for x in espn})
    except Exception as e:
        note.append(f"ESPN injuries: {str(e)[:100]}")
    n = 0

    def put(g, nick, src, asof, players):
        nonlocal n
        old = cur.get((g["game"], nick))
        if old:
            for k in sorted(set(old["p"]) | set(players)):
                a, b = old["p"].get(k, ("", "Not listed")), players.get(k, ("", "Not listed"))
                x, y = sev(a[1]), sev(b[1])
                if x == y or (old["src"] != src and 0 < x < 4 and 0 < y < 4):
                    continue
                injlog.append({"ts": asof, "team": nick, "player": b[0] or a[0], "was": a[1], "now": b[1], "game": g["game"], "src": src})
                n += 1
        cur[(g["game"], nick)] = {"src": src, "asof": asof, "p": players}

    for t, rep in official_reports(now, state, note):
        for g in up:
            for nick in (g["away"], g["home"]):
                b = rep.get((g["date"], nick.lower()))
                if b and b["in"]:
                    put(g, nick, "NBA", t.strftime("%Y-%m-%d %H:%M:%S"), {k: (known.get(k, nm), st) for k, (nm, st) in b["players"].items()})
    for g in up:
        for nick, c, sc in ((g["away"], "inj_a", "inj_sa"), (g["home"], "inj_h", "inj_sh")):
            if espn is not None and cur.get((g["game"], nick), {}).get("src") != "NBA":
                put(g, nick, "ESPN", stamp, {key_of(x["player"]): (x["player"], x["status"]) for x in espn if same_team(x["team"], nick)})
            b = cur.get((g["game"], nick))
            if b:
                g[c], g[sc] = inj_text(b["p"].values(), ppg), b["src"] + " " + b["asof"]
    live = {g["game"] for g in up}
    out = []
    for (gm, nick), b in sorted(cur.items()):
        if gm in live:
            base = {"game": gm, "team": nick, "src": b["src"], "asof": b["asof"]}
            out += [base] + [{**base, "player": p, "status": st} for p, st in sorted(b["p"].values())]
    write(INJ, INJC, out)
    note.append(f"Injuries: {n} status changes this run")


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


def inj_text(players, ppg):
    L = sorted((-(ppg.get(p) or 0), -sev(st), p, st) for p, st in players if st.lower() != "available")
    return "; ".join(f"{p} ({st}{f', {-v:.1f} pts' if v else ''})" for v, _, p, st in L)


def same_team(full, nick):
    return full.lower() == nick.lower() or full.lower().endswith(" " + nick.lower())


def collect(now, games, log, note, state=None):
    state = state if state is not None else {}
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
        # Each game's own page is the main source: the all-games splits page can sit unchanged for hours in the NBA.
        # The all-games page only fills in what a game page doesn't have.
        try:
            extra = st.details_rows(main, {(s, m) for s in teams if s not in todo for m in st.MARKETS}, limit=16)
        except Exception:
            extra = []
        pc = {}
        for r in [x for x in rows if x["bets_a"] is not None] + extra:
            if r["slug"] in todo:
                v = side_pcts(r, *todo[r["slug"]])
                if v:
                    pc[(r["slug"], r["market"])] = v
        got = {r["slug"] for r in extra}
        own = set(state.get("own_page", []))                                  # games already read from their own page
        for slug in todo:
            k = f"{day}_{slug}"
            if slug in got:
                own.add(k)
            elif k in own and k in last:                                     # that page failed this time: keep its last numbers, don't mix sources
                for m, (b, y) in (("spread", ("sb", "sm")), ("total", ("tb", "tm")), ("moneyline", ("mb", "mm"))):
                    if last[k].get(b) and last[k].get(y):
                        pc[(slug, m)] = (int(last[k][b]), int(last[k][y]))
                    else:
                        pc.pop((slug, m), None)
        state["own_page"] = sorted(k for k in own if k[:10] >= now.strftime("%Y-%m-%d"))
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
        note.append(f"{day}: {len(todo)} games before tip-off, splits for {len({s for s, _ in pc})} ({len(got & set(todo))} from their own pages)")
    return seen


def project(now, games, rat, note, squads=None, S=()):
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
    ok, err, lists = 0, "", read(INJ)
    for g in up:
        ev = next((x for x in evs.get(g["date"], []) if same_team(x["away"], g["away"]) and same_team(x["home"], g["home"])), None)
        if not ev:
            continue
        g["event_id"] = ev["id"]
        try:
            b = parse_bpi(get(CORE.format(e=ev["id"])).json())
            if b:
                g.update(bpi_hm=fmt(b["hm"], 2), bpi_tot=fmt(b["tot"], 1), bpi_pa=fmt(b["pa"], 1), bpi_saved=stamp)
                ok += 1
        except Exception as e:
            err = str(e)[:120]
        if rat:
            y = (datetime.strptime(g["date"], "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
            ids = {t for x in S if x["date"] == y for t in (x["a"], x["h"])}                        # finished yesterday, or still on that day's slate
            nick = {t.lower() for x in games.values() if x["date"] == y for t in (x["away"], x["home"])}
            ba, bh = (int(ev[k + "_id"] in ids or g[k].lower() in nick) for k in ("away", "home"))
            p = rate_game(rat, squads, ev, [x for x in lists if x.get("game") == g["game"]], ba, bh)
            if p:
                g.update(p, our_saved=stamp)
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


# Player adjustment. Settings come from a day-by-day backtest of 1,372 games (Oct 2025 - Dec 2026), see the notes in the chat:
# average margin miss 11.50 -> 11.03 last season and 11.12 -> 11.05 this season, against 10.95 and 10.84 for the closing line.
REPLACE, HL_GAMES, K_GAMES = 0.30, 25, 8     # replacement production per minute, half-life in games, pull toward zero
B_OWN, B_OPP = 0.30, 0.20                    # points a team loses, and its opponent gains, per point of missing player value
OUT_SHARE = {4: 1.0, 3: 0.75, 2: 0.5}        # Out, Doubtful, Questionable / Day-To-Day
B2B = 1.5                                    # points a team on the second night of a back-to-back gives up (sized on last season, checked on this one)
RATING_V = "p3"
# Ratings learn from points with half of the shooting luck taken out and overtime scaled back to 48 minutes. Both picked on last season only,
# then checked on this one: see the note under Our ratings.
LUCK, L3, LFT = 0.5, 0.355, 0.78             # share of hot / cold shooting removed; ordinary 3-point and free throw accuracy
OT_ADD = 1.2                                 # points overtime adds to an average game's total
BOX, HIST = "nba_box.csv", "nba_hist_games.csv"
BOXF = ["event_id", "team_id", "pid", "name", "start", "min", "pts", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "oreb", "dreb", "ast", "to", "stl", "blk", "pf", "pm"]


def fit(train, day):
    """Points scored = league level + offense - opponent defense + home edge, after adding back what missing players cost.
    So the ratings describe each team at full strength. Recent games weigh more, and ratings shrink to average."""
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
        mh, ma = g.get("mh", 0.0), g.get("ma", 0.0)
        for off, dfn, he, pts in ((g["h"], g["a"], e, g.get("hx", g["hs"]) + B_OWN * mh - B_OPP * ma), (g["a"], g["h"], -e, g.get("ax", g["as"]) + B_OWN * ma - B_OPP * mh)):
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


def predict(r, away, home, neutral, ma=0.0, mh=0.0, ba=0, bh=0):
    """(home margin, total); ma / mh = value missing from the away / home team, ba / bh = 1 if it played yesterday."""
    if away not in r["off"] or home not in r["off"]:
        return None
    o, d = r["off"], r["alw"]
    return (o[home] + d[away] - o[away] - d[home] + (0 if neutral else r["home"]) - (B_OWN + B_OPP) * (mh - ma) + B2B * (ba - bh),
            2 * r["base"] + OT_ADD + o[home] + d[away] + o[away] + d[home] - (B_OWN - B_OPP) * (mh + ma))


def season_rows(path=SEASON, start=SEASON_START, sn=2027):
    out = []
    for r in read(path):
        if r["date_et"] < start or num(r["home_score"]) is None:
            continue
        out.append({"id": r["event_id"], "date": r["date_et"], "d": datetime.strptime(r["date_et"], "%Y-%m-%d"), "a": r["away_id"], "h": r["home_id"], "sn": sn,
                    "as": num(r["away_score"]), "hs": num(r["home_score"]), "n": r["neutral"] == "1", "cs": num(r["spread_away"]), "ct": num(r["total"])})
    return out


def all_rows():
    """Last season and this one, oldest first. Without box scores only this season is used, as before."""
    return (season_rows(HIST, "2025-10-01", 2026) if os.path.exists(BOX) else []) + season_rows()


def mark_b2b(S):
    """bh / ba = 1 when the home / away team also played the day before."""
    played = {(g["date"], t) for g in S for t in (g["h"], g["a"])}
    for g in S:
        y = (g["d"] - timedelta(days=1)).strftime("%Y-%m-%d")
        g["bh"], g["ba"] = int((y, g["h"]) in played), int((y, g["a"]) in played)


def update_boxes(S, note, limit=40):
    """Box scores for finished games we don't have yet."""
    if not os.path.exists(BOX):
        return
    rows = read(BOX)
    have = {r["event_id"] for r in rows}
    todo, got = [g["id"] for g in S if g["id"] not in have][-limit:], 0
    for eid in todo:
        try:
            j = get("https://site.web.api.espn.com/apis/site/v2/sports/basketball/nba/summary", region="us", lang="en", contentorigin="espn", event=eid).json()
            new = []
            for t in (j.get("boxscore") or {}).get("players") or []:
                for st in t.get("statistics") or []:
                    ix = {k: n for n, k in enumerate(st.get("labels") or st.get("names") or [])}
                    for a in st.get("athletes") or []:
                        v = a.get("stats") or []
                        if not ix or len(v) < len(ix) or str(v[ix["MIN"]]) in ("", "--", "0"):
                            continue
                        c = lambda k: str(v[ix[k]])
                        new.append(dict(zip(BOXF, [eid, str(t["team"]["id"]), str(a["athlete"]["id"]), a["athlete"]["displayName"], int(bool(a.get("starter"))),
                                                   c("MIN").split(":")[0], c("PTS"), *c("FG").split("-"), *c("3PT").split("-"), *c("FT").split("-"), c("OREB"), c("DREB"),
                                                   c("AST"), c("TO"), c("STL"), c("BLK"), c("PF"), c("+/-").lstrip("+")])))
            if len({x["team_id"] for x in new}) == 2:
                rows += new
                got += 1
        except Exception as e:
            note.append(f"Box score {eid}: {str(e)[:80]}")
            break
        time.sleep(0.3)
    if got:
        write(BOX, BOXF, rows)
    if todo:
        note.append(f"Box scores: {got} of {len(todo)} new games loaded")


def replay(S):
    """Walk through every game in order. Sets mh / ma on each game: the value of players who were on the team but did not play,
    judged only by their earlier games. Returns the current picture: {team id: {player key: {name, value, recent}}}, or None without box scores."""
    if not os.path.exists(BOX):
        return None
    box, shot = {}, {}
    for r in read(BOX):
        n = lambda k: float(r[k] or 0)
        x = shot.setdefault((r["event_id"], r["team_id"]), [0.0] * 5)
        for i, k in enumerate(("min", "tpm", "tpa", "ftm", "fta")):
            x[i] += n(k)
        gs = (n("pts") + .4 * n("fgm") - .7 * n("fga") - .4 * (n("fta") - n("ftm")) + .7 * n("oreb") + .3 * n("dreb") + n("stl") + .7 * n("ast")
              + .7 * n("blk") - .4 * n("pf") - n("to"))
        box.setdefault(r["event_id"], []).append((r["pid"], r["team_id"], gs - REPLACE * n("min"), r["name"]))
    st, roster, name, last, sn = {}, {}, {}, {}, None                          # roster: player -> team, this season only
    fade = 0.5 ** (1 / HL_GAMES)
    value = lambda p: max(0.0, st[p][1] / st[p][0]) * st[p][2] / (st[p][2] + K_GAMES)
    days = {}
    for g in S:
        days.setdefault(g["date"], []).append(g)
    for day in sorted(days):
        if days[day][0]["sn"] != sn:
            sn, roster, last = days[day][0]["sn"], {}, {}
        teams = {}
        for p, t in roster.items():
            teams.setdefault(t, []).append(p)
        for g in days[day]:
            b = box.get(g["id"])
            g["box"] = bool(b)
            h, a = shot.get((g["id"], g["h"])), shot.get((g["id"], g["a"]))
            if h and a:                                                        # what each team would score with ordinary shooting in 48 minutes
                ot = max(0, round((max(h[0], a[0]) - 240) / 25))
                g["hx"], g["ax"] = ((p - LUCK * (3 * (x[1] - L3 * x[2]) + x[3] - LFT * x[4])) * 48 / (48 + 5 * ot) for p, x in ((g["hs"], h), (g["as"], a)))
            if b:
                played = {x[0] for x in b}
                g["mh"], g["ma"] = (sum(value(p) for p in teams.get(t, ()) if p not in played) for t in (g["h"], g["a"]))
        for g in days[day]:
            b = box.get(g["id"], ())
            for t in {x[1] for x in b}:
                last.setdefault(t, []).append({x[0] for x in b if x[1] == t})
            for p, t, v, nm in b:
                w, sv, c = st.get(p, (0.0, 0.0, 0))
                st[p] = (w * fade + 1, sv * fade + v, c + 1)
                roster[p], name[p] = t, nm
    out = {}
    for p, t in roster.items():
        out.setdefault(t, {})[key_of(name[p])] = {"name": name[p], "value": value(p), "recent": any(p in x for x in last.get(t, [])[-5:])}
    return out


def missing(squad, statuses, force=None):
    """(total value missing, [(name, points it costs)] for players on the injury list). `force` = {player key: share out} overrides a status.
    Someone not on the list counts as playing only if he appeared in the team's last five games, the same way the backtest saw it."""
    tot, L = 0.0, []
    for k, x in squad.items():
        s = statuses.get(k)
        share = OUT_SHARE.get(sev(s), 0.0) if s else 0.0 if x["recent"] else 1.0
        if force and k in force:
            share = force[k]
        tot += share * x["value"]
        if s and share:
            L.append((x["name"], share * x["value"] * (B_OWN + B_OPP)))
    return tot, sorted(L, key=lambda t: -t[1])


def rate_game(rat, squads, ev, inj, ba=0, bh=0):
    """Our number for one upcoming game with tonight's injuries: fields for nba_games.csv."""
    st = {t: {key_of(x["player"]): x["status"] for x in inj if x["player"] and same_team(ev[t], x["team"])} for t in ("away", "home")}
    ids = {"away": ev["away_id"], "home": ev["home_id"]}
    if squads is None:
        p = predict(rat, ids["away"], ids["home"], ev["neutral"], 0, 0, ba, bh)
        return {"our_hm": fmt(p[0], 2), "our_tot": fmt(p[1], 1), "our_adj": "", "our_if": ""} if p else {}
    M = {t: missing(squads.get(ids[t], {}), st[t]) for t in ids}
    p = predict(rat, ids["away"], ids["home"], ev["neutral"], M["away"][0], M["home"][0], ba, bh)
    if not p:
        return {}
    un = [(squads.get(ids[t], {})[k]["value"], t, k) for t in ids for k, s in st[t].items() if sev(s) in (2, 3) and k in squads.get(ids[t], {})]
    iff = ""
    if un and max(un)[0] * (B_OWN + B_OPP) >= 1.5:                             # the undecided player who matters most: both ways
        _, t, k = max(un)
        both = []
        for share in (0.0, 1.0):
            m = {**{x: M[x][0] for x in ids}, t: missing(squads[ids[t]], st[t], {k: share})[0]}
            both += [fmt(z, 1) for z in predict(rat, ids["away"], ids["home"], ev["neutral"], m["away"], m["home"], ba, bh)]
        iff = json.dumps([squads[ids[t]][k]["name"]] + both)
    return {"our_hm": fmt(p[0], 2), "our_tot": fmt(p[1], 1), "our_if": iff,
            "our_adj": json.dumps({**{t: [[n, round(v, 1)] for n, v in M[t][1] if v >= 0.5] for t in ids}, "b2b": [t for t, x in (("away", ba), ("home", bh)) if x]}, ensure_ascii=False)}


def backfill_ratings(S):
    """What the ratings would have said before each finished game, using only earlier days of that season. Each game is computed once and kept."""
    v = RATING_V if os.path.exists(BOX) else ""
    old = {r["event_id"]: r for r in read(BACK) if (r.get("v") or "") == v}
    fresh = max((g["date"] for g in S), default="")
    ready = lambda g: g["id"] not in old and (not v or g.get("box") or g["date"] < fresh)      # give a missing box score a day to arrive
    for sn in sorted({g["sn"] for g in S}):
        T = [g for g in S if g["sn"] == sn]
        for day in sorted({g["date"] for g in T if ready(g)}):
            m = fit([g for g in T if g["date"] < day], day)
            for g in T:
                if g["date"] == day and ready(g):
                    p = predict(m, g["a"], g["h"], g["n"], g.get("ma", 0.0), g.get("mh", 0.0), g["ba"], g["bh"]) if m else None
                    old[g["id"]] = {"event_id": g["id"], "date": day, "hm": fmt(p[0], 2) if p else "", "tot": fmt(p[1], 1) if p else "", "v": v}
    write(BACK, ["event_id", "date", "hm", "tot", "v"], sorted(old.values(), key=lambda r: (r["date"], r["event_id"])))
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
    return [x for x in injlog if t0 < x["ts"] < end and x.get("game") in (None, "", g["game"]) and (same_team(x["team"], g["away"]) or same_team(x["team"], g["home"]))
            and (not key_only or (ppg.get(x["player"]) or 0) >= KEY_PPG)]


def timing(g, rows, mk, side, news):
    """Which came first for the line's move toward this side: 'after', 'same', 'before', 'none', or 'pre' when most of it happened before tracking."""
    L = [(r["ts"], num(r[mk])) for r in rows if num(r[mk]) is not None]
    if not L:
        return None
    sign = (-1 if side == "a" else 1) if mk == "spread" else (1 if side == "a" else -1)
    if mk == "spread":                                      # losing a player only explains a move against his team; getting one back, toward it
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
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1e;--text:#f5f5f2;--text2:#d8d8d3;--muted:#bcbcb7;--line:#4a4a47;--accent:#6aa0f0;--warn:#f0c56a;--warnbg:#3a2f14;--nd:#454542}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}main{max-width:680px;margin:0 auto;padding:14px}
h1{font-size:18px;font-weight:600;margin:0}h2.day{font-size:14px;margin:18px 0 8px;color:var(--text2)}.sub,.note{color:var(--muted);font-size:12px;margin:2px 0 10px}a{color:var(--accent)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:0 0 12px}.card h3{font-size:16px;font-weight:600;margin:0;display:flex;justify-content:space-between;gap:8px}
.card h3 span{color:var(--muted);font-weight:400;font-size:13px;white-space:nowrap}h4{font-size:13px;margin:12px 0 2px;display:flex;justify-content:space-between;gap:8px}h4 span{font-weight:400;color:var(--text2);text-align:right}
.b{display:grid;grid-template-columns:48px 1fr;gap:8px;align-items:center;font-size:12px;color:var(--text2);margin:3px 0}.b i{font-style:normal;display:grid;grid-template-columns:36px 1fr 36px;gap:6px;align-items:center}
.b u{display:block;height:7px;border-radius:4px;background:var(--nd);overflow:hidden}.b u s{display:block;height:100%;background:var(--accent)}.b em{font-style:normal;text-align:right}
table{width:100%;border-collapse:collapse;font-size:13px;margin:6px 0}th,td{padding:4px 5px;text-align:right;border-top:1px solid var(--line)}th{font-weight:500;color:var(--muted);font-size:12px}th.l,td.l{text-align:left}
.t{font-size:12px;background:var(--warnbg);color:var(--warn);padding:5px 10px;border-radius:8px;margin:6px 0 0}.inj small{color:var(--muted);font-size:11px}.inj{font-size:12px;color:var(--text2);margin:8px 0 0}
.pj td{vertical-align:top}.pj small{display:block;font-size:12px;color:var(--muted)}.pj .w{color:var(--text2)}.pj .w b{color:var(--text)}.rd{font-size:13px;margin:8px 0 0}.rd.w{color:var(--warn)}.nw{font-size:13px;margin:6px 0 0;padding-left:9px;border-left:3px solid var(--accent)}.nw span{color:var(--text2)}.ln{table-layout:fixed}.ln th:first-child,.ln td:first-child{width:92px}.ln .pk{color:var(--accent)}.ln small b{color:var(--text)}.fd{display:block;text-decoration:none;color:inherit;font-size:13px;padding:7px 0;border-top:1px solid var(--line)}.fd small{display:block;color:var(--muted);font-size:12px}.tl{display:grid;grid-template-columns:92px 1fr;gap:8px;font-size:13px;margin:5px 0;color:var(--text2)}.tl b{color:var(--text)}details{margin:8px 0 0}summary{font-size:13px;color:var(--accent);cursor:pointer}svg{display:block;width:100%;height:auto}""" + splitchart.CSS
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


def tag_side(g, mk, side):
    return ("Over" if side == "a" else "Under") if mk == "total" else (g["away"] if side == "a" else g["home"])


def last_name(x):
    return re.sub(r"\s+(Jr\.?|Sr\.?|II|III|IV)$", "", x).split(" ")[-1]


def news_text(x, ppg):
    p = ppg.get(x["player"])
    return f"{x['player']}{f' ({p:.1f} pts)' if p else ''}: {x['was']} \u2192 {x['now']}"


def rating_blind(g, injlog, ppg):
    """Stars our own number misses: none once it is adjusted for tonight's injuries."""
    return [] if g.get("our_adj") else star_news(g, injlog, ppg)


def star_news(g, injlog, ppg):
    """Stars whose outlook really changed since tracking began."""
    seen = {}
    for x in game_news(g, injlog, ppg):
        if (ppg.get(x["player"]) or 0) >= STAR_PPG:
            seen.setdefault(x["player"], [x["was"], x["now"]])[1] = x["now"]
    return [p for p, (a, b) in seen.items() if abs(sev(a) - sev(b)) >= 2]


def undecided(g, inj, ppg):
    """[(player, status, points)] who are Questionable, Doubtful or Day-To-Day and average 10+ points."""
    L = [(x["player"], x["status"], ppg.get(x["player"]) or 0) for x in inj if x.get("game") == g["game"] and x["player"] and sev(x["status"]) in (2, 3)]
    return sorted((x for x in L if x[2] >= KEY_PPG), key=lambda x: -x[2])


def since(g, rows, ts):
    """How far the lines have moved since just before `ts`."""
    out, late = [], False
    for mk in ("spread", "total"):
        L = [(r["ts"], num(r[mk])) for r in rows if num(r[mk]) is not None]
        old = [v for t, v in L if t < ts]
        late = late or bool(L and not old)
        ref = old[-1] if old else L[0][1] if L else None                      # no line before the news: start from the first one after it
        if L and L[-1][1] != ref:
            out.append(f"{g['away']} {sgn(ref)} \u2192 {sgn(L[-1][1])}" if mk == "spread" else f"total {ref:g} \u2192 {L[-1][1]:g}")
    if not any(num(r[mk]) is not None for r in rows for mk in ("spread", "total")):
        return "No line posted yet"
    if late:
        return "The line was posted after this news" + (". Since then: " + ", ".join(out) if out else " and hasn't moved")
    return "Line since: " + ", ".join(out) if out else "The line hasn't moved since"


def abbr(g, team):
    """Short code for the team a player is on, from this game's two teams."""
    nm = next((n for n in (g["away"], g["home"]) if same_team(team, n)), team)
    return (ABBR.get(nm.lower(), "").split(" ")[-1] or nm)


def wait_block(g, und, inj):
    """Each undecided player: his team, and our spread if he plays and if he sits. Then whether our side depends on them."""
    A, H = g["away"], g["home"]
    team = {x["player"]: x["team"] for x in inj if x.get("game") == g["game"] and x["player"]}
    h, sp = num(g.get("our_hm")), num(g.get("spread"))                       # both as the away team's spread
    adj = json.loads(g.get("our_adj") or "{}")
    cost = {t: {key_of(n): v for n, v in adj.get(t, [])} for t in ("away", "home")}
    line = lambda x: f"{E(A)} {sgn(round(x, 1))}"
    o, lo, hi = "<p class='rd w'>\u23F3 <b>Waiting on</b></p>", h, h
    for i, (p, st, v) in enumerate(und):
        t = "away" if same_team(team[p], A) else "home"
        c, share = cost[t].get(key_of(p)), OUT_SHARE[sev(st)]                  # the points already counted, and how much of him that is
        txt = ""
        if h is not None and g.get("our_adj"):
            if c is None:
                txt = "<br><span>Moves our number less than a point</span>"
            else:
                d = 1 if t == "away" else -1                                   # losing an away player helps the home team
                plays, sits = h - d * c, h + d * (c / share - c)
                lo, hi = lo - abs(c if d > 0 else c / share - c), hi + abs(c / share - c if d > 0 else c)
                txt = f"<br>Plays: <b>{line(plays)}</b> \u00b7 Sits: <b>{line(sits)}</b> <span>(worth {c / share:.1f})</span>"
        if i < 4:
            o += f"<p class='nw'><b>{E(abbr(g, team[p]))} {E(p)}</b> <span>{v:.1f} pts, {E(st)}</span>{txt}</p>"
    if None not in (h, sp) and g.get("our_adj"):
        side = lambda x: 0 if abs(x - sp) < 1 else 1 if x > sp else -1
        a, b = side(lo), side(hi)
        both = "whoever plays" if len(und) > 1 else "whether he plays or not"
        if a == b:
            say = f"Our number stays on the {E(H if a > 0 else A)} side {both}." if a else f"Our number stays within a point of the line {both}."
        elif a and b:
            say = "Our side flips depending on who plays, so our number can't help until that's settled."
        else:
            far = lo if a else hi
            tm = H if a + b > 0 else A
            if len(und) == 1:
                p, plays_lo = und[0][0], same_team(team[und[0][0]], A)         # an away player playing gives the low end
                on = (far == lo) == plays_lo
                say = f"If {E(p)} {'plays' if on else 'sits'}, our number likes the <b>{E(tm)}</b> by {abs(far - sp):.1f}. If he {'sits' if on else 'plays'}, no real difference."
            else:
                say = f"Our number likes the <b>{E(tm)}</b>, by up to {abs(far - sp):.1f}, only if most of these go their way. Otherwise no real difference."
        o += f"<p class='rd'>Line: <b>{line(sp)}</b>. Our range: <b>{sgn(round(lo, 1))} to {sgn(round(hi, 1))}</b>. {say}</p>"
    return o


def news_block(g, rows, injlog, ppg, inj):
    """The top of the card: who is still undecided, then the newest key injuries and what the line did after them."""
    und = undecided(g, inj, ppg)
    late = [n for n, c in ((g["away"], "inj_sa"), (g["home"], "inj_sh")) if not (g.get(c) or "").startswith("NBA")]
    if und:
        o = wait_block(g, und, inj)
    elif late:
        o = f"<p class='rd w'>\u23F3 <b>Waiting on the {E(' and '.join(late))} injury report</b></p>"
    else:
        o = "<p class='rd'>\u2705 No 10+ point scorers undecided</p>"
    seen, cur = set(), {x["player"]: x["status"] for x in inj if x.get("game") == g["game"]}
    for x in sorted(game_news(g, injlog, ppg), key=lambda x: x["ts"], reverse=True):
        if x["player"] in seen or len(seen) == 2:
            continue
        seen.add(x["player"])
        o += f"<p class='nw'><b>{t12(when(x['ts']))}</b> \u00b7 {E(abbr(g, x['team']))} {E(news_text(x, ppg))}{E(f", now {cur[x['player']]}") if cur.get(x["player"], x["now"]) != x["now"] else ""}<br><span>{E(since(g, rows, x['ts']))}</span></p>"
    return o


def feed(games, by, injlog, ppg, limit=6):
    """Newest events across upcoming games: key injuries, spread moves of 1+ and total moves of 1.5+. [(time, game, text)]"""
    ev = []
    for g in games:
        ev += [(x["ts"], g, "\U0001F3E5 " + news_text(x, ppg)) for x in game_news(g, injlog, ppg)]
        prev = {}
        for r in by.get(g["game"], []):
            t = []
            for mk in ("spread", "total"):
                v = num(r[mk])
                if v is not None and prev.get(mk) is not None and abs(v - prev[mk]) >= MOVE[mk]:
                    t.append(f"{g['away']} {sgn(prev[mk])} \u2192 {sgn(v)}" if mk == "spread" else f"Total {prev[mk]:g} \u2192 {v:g}")
                prev[mk] = v if v is not None else prev.get(mk)
            if t:
                ev.append((r["ts"], g, "\U0001F4C9 " + " \u00b7 ".join(t)))
    return sorted(ev, key=lambda x: x[0], reverse=True)[:limit]


def fast_step(rows, mk):
    """The biggest line change inside 60 minutes: (from, to, time it was seen)."""
    T = [(when(r["ts"]), num(r[mk])) for r in rows if num(r[mk]) is not None]
    best = max(((x1, x2, t2) for i, (t1, x1) in enumerate(T) for t2, x2 in T[i + 1:] if t2 - t1 <= timedelta(minutes=60)), key=lambda z: abs(z[1] - z[0]), default=None)
    return best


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
           "gap": f"{pc(b)} of bets, {pc(m)} of money" if last else "", "fast": ""}[code]
    if code == "fast":
        x1, x2, t2 = fast_step(rows, mk)
        why = (f"{g['away']} {sgn(x1)} \u2192 {sgn(x2)}" if mk == "spread" else f"{x1:g} \u2192 {x2:g}") + f" by {t12(t2)}"
    tm = timing(g, rows, mk, side, news) if code != "gap" else None
    late = max(news, key=lambda x: x["ts"], default=None)
    if tm == "none" and late:                             # outside the 45-minute grading window, but still worth knowing
        why += f" \u00b7 latest news: {last_name(late['player'])} {late['now']}, {t12(when(late['ts']))}"
    elif tm:
        why += f" \u00b7 {'mostly ' if tm == 'pre' else ''}{NEWS[tm]}"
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


def band_record(G, gap, i):
    """(record, win %) from the model table row that matches this gap. i = 1 for spreads, 2 for totals."""
    gap = round(gap, 1)                                    # the same rounding the card shows
    if not G or gap == 0:
        return None
    row = next((b for b, (_, lo, hi) in zip(G["bands"], BANDS) if lo <= gap < hi), None)
    return row[i] if row and row[i][0] != "0-0" else None


LEAN = {"spread": 1.0, "total": 2.0}        # closer to the line than this is shown as no lean
FEW = 30                                    # under this many games a win % says nothing, so it isn't shown


def lean_of(mk, mine, line):
    """'a' (away, or under), 'b' (home, or over), '' for no lean, None with no number. mine and line are the away spread or the total."""
    if mine is None or line is None:
        return None
    gap = round(abs(mine - line), 1)
    return "" if gap < LEAN[mk] else "b" if mine > line else "a"


def by_text(A, H, x):
    """Away spread as plain words: Mavericks by 4.6."""
    x = round(x, 1)
    return "an even game" if x == 0 else f"{H if x > 0 else A} by {abs(x):g}"


def lean_block(g, grades, blind):
    """Which side each model likes, in words: the pick, what it's based on and how that lean has done."""
    A, H, o = g["away"], g["home"], "<h4>Which way each model leans</h4>"
    for mk, i in (("spread", 1), ("total", 2)):
        line = num(g.get(mk))
        pick = (lambda c: f"{A} {sgn(line)}" if c == "a" else f"{H} {sgn(-line)}") if mk == "spread" else (lambda c: f"{'Under' if c == 'a' else 'Over'} {line:g}")
        head = "no line yet" if line is None else f"line says {by_text(A, H, line)}" if mk == "spread" else f"line is {line:g}"
        rows, L = "", {}
        for nm, k in (("Our model", "our"), ("ESPN BPI", "bpi")):
            mine = num(g.get(k + ("_hm" if mk == "spread" else "_tot")))
            if mine is None:
                rows += f"<tr><td class='l'>{nm}</td><td class='l'>No number</td></tr>"
                continue
            says = f"Says {by_text(A, H, mine)}" if mk == "spread" else f"Says {mine:.1f} points"
            if blind and k == "our":
                rows += f"<tr><td class='l'>{nm}</td><td class='l'><b>Skip, out of date</b><small>{E(says)}, before the latest injury news</small></td></tr>"
                continue
            c = lean_of(mk, mine, line)
            if c is None:
                rows += f"<tr><td class='l'>{nm}</td><td class='l'>{E(says)}</td></tr>"
                continue
            L[k], gap = c, round(abs(mine - line), 1)
            if not c:
                rows += f"<tr><td class='l'>{nm}</td><td class='l'><b>No lean</b><small>{E(says)}, {'the same as' if gap == 0 else 'about the same as'} the line</small></td></tr>"
                continue
            rc = band_record((grades or {}).get(k), gap, i)
            w = sum(int(x) for x in rc[0].split("-")[:2]) if rc else 0
            past = "No record yet" if not w else f"Record on leans this size: {rc[0]}, " + ("too few games to judge" if w < FEW else f"<b>{rc[1]}</b>")
            rows += (f"<tr><td class='l'>{nm}</td><td class='l'><b class='pk'>\u2192 {E(pick(c))}</b><small>{E(says)}, {gap:g} {'points from' if mk == 'spread' else 'more than' if c == 'b' else 'less than'} the line</small>"
                     f"<small>{past}</small></td></tr>")
        end = ""
        if len(L) == 2:
            a, b = L["our"], L["bpi"]
            end = (f"Both lean {pick(a)}." if a and a == b else f"They disagree: ours {pick(a)}, ESPN {pick(b)}." if a and b else
                   f"Only our model leans: {pick(a)}." if a else f"Only ESPN leans: {pick(b)}." if b else "Neither leans. Both are close to the line.")
        o += (f"<table class='pj ln'><tr><th class='l'>{mk.capitalize()}</th><th class='l'>{E(head[0].upper() + head[1:])}</th></tr>{rows}"
              + (f"<tr><td class='l' colspan='2'><b>{E(end)}</b></td></tr>" if end else "") + "</table>")
    return o + (f"<p class='note'>No lean means within {LEAN['spread']:g} point of the spread or {LEAN['total']:g} of the total. A record needs 52.4% to break even at a price of 1.91.</p>")


def check_first(g, G, injlog, ppg, inj):
    """Warning box when our own rating is 6+ points from the line: what it may be missing for this game."""
    if rating_blind(g, injlog, ppg):                       # the card already says to skip our number
        return ""
    A, H = g["away"], g["home"]
    sp, to, h, t = (num(g.get(k)) for k in ("spread", "total", "our_hm", "our_tot"))
    heads, checks = [], []
    for mk, mine, line, op, i in (("spread", h, sp, num(g.get("open_spread")), 1), ("total", t, to, num(g.get("open_total")), 2)):
        gap = None if mine is None or line is None else abs(mine - line)
        if not gapcheck.far(gap, gapcheck.NBA_MIN[mk]):
            continue
        side = (H if mine > line else A) if mk == "spread" else ("the over" if mine > line else "the under")
        rc = band_record(G, gap, i)
        w, l = (int(x) for x in rc[0].split("-")) if rc else (0, 0)
        heads.append(f"{mk.capitalize()}: {gap:.1f} points toward {side}. " + gapcheck.record(w, l, "at 6+ points"))
        checks.append(gapcheck.moved(mine, line, op, f"{A} spread" if mk == "spread" else "total"))
    if not heads:
        return ""
    und = undecided(g, inj, ppg)
    if und:
        checks.append("Still undecided, so we count half: " + ", ".join(f"{p} ({v:.1f} pts, {st})" for p, st, v in und[:4]) + ".")
    late = [n for n, c in ((A, "inj_sa"), (H, "inj_sh")) if not (g.get(c) or "").startswith("NBA")]
    if late:
        checks.append(f"No official NBA injury report yet: {' and '.join(late)}.")
    return gapcheck.box(heads, [c for c in checks if c] or ["Nothing obvious. Known injuries are already counted, so look for lineup or rest news."])


def fair_block(g, FP, injlog, ppg):
    """Our fair prices for this game and what is left of each edge after the pull toward the market."""
    sp, to, h, t = (num(g.get(k)) for k in ("spread", "total", "our_hm", "our_tot"))
    if not FP or h is None or rating_blind(g, injlog, ppg):
        return ""
    A, H, d = g["away"], g["home"], fairprice.dec
    S, T, M = FP["spread"], FP["total"], []
    x = fairprice.above(h, sp, S)
    if x is not None and d(g.get("spread_apx")):
        M.append(("Spread", f"{A} {sgn(sp)}", f"{H} {sgn(-sp)}", 1 - x, d(g.get("spread_apx")), d(g.get("spread_hpx")), S["w"]))
    x = fairprice.above(t, to, T)
    if x is not None and d(g.get("over_px")):
        M.append((f"Total {to:g}", "Over", "Under", x, d(g.get("over_px")), d(g.get("under_px")), T["w"]))
    x = fairprice.above(h, 0, S)
    if x is not None and d(g.get("ml_a")) and d(g.get("ml_h")) and max(d(g["ml_a"]), d(g["ml_h"])) < fairprice.LONG:
        M.append(("Moneyline", A, H, 1 - x, d(g.get("ml_a")), d(g.get("ml_h")), FP["ml"]))
    return fairprice.table(M) + fairprice.note(S["n"]) if M else ""


def card(g, rows, records, injlog, ppg, grades=None, inj=()):
    A, H = g["away"], g["home"]
    sp, to, tip = num(g.get("spread")), num(g.get("total")), parse_time(g.get("tip_et"))
    lastv = lambda c: next((r[c] for r in reversed(rows) if r.get(c) not in (None, "")), None)
    o = [f"<div class='card' id='{E(g['game'])}'><h3>{E(A)} @ {E(H)}<span>{t12(tip) + ' ET' if tip else ''}</span></h3>"]
    chips, news = tags_for(g, rows), game_news(g, injlog, ppg)
    o.append(news_block(g, rows, injlog, ppg, inj))
    blind = rating_blind(g, injlog, ppg)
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
    o.append(lean_block(g, grades, blind))
    o.append(fair_block(g, (grades or {}).get("fair"), injlog, ppg))
    o.append(check_first(g, (grades or {}).get("our"), injlog, ppg, inj))
    adj = json.loads(g.get("our_adj") or "{}")
    tired = [A if t == "away" else H for t in adj.pop("b2b", [])]
    L = sorted((x for t in adj.values() for x in t), key=lambda x: -x[1])
    if L:
        o.append(f"<p class='note'><b>Our number counts:</b> {E(', '.join(f'{n} (-{v:g})' if v >= 1 else n for n, v in L if v >= 1)) or 'only small absences'}. Points each absence costs his team; Questionable counts half.</p>")
    if tired:
        o.append(f"<p class='note'><b>Back-to-back:</b> {E(' and '.join(tired))} played the night before (-{B2B:g} each){', so it cancels out' if len(tired) == 2 else ''}.</p>")
    if g.get("our_if") and not undecided(g, inj, ppg):                        # otherwise it's at the top of the card
        nm, h1, t1, h0, t0 = json.loads(g["our_if"])
        o.append(f"<p class='nw'><b>If {E(nm)} plays:</b> {E(A)} {sgn(float(h1))}, total {float(t1):g}<br><b>If he sits:</b> {E(A)} {sgn(float(h0))}, total {float(t0):g}</p>")
    if blind:
        o.append(f"<p class='note'>\u26A0\uFE0F Our ratings don't know about {E(' and '.join(blind))}, so skip them for this game.</p>")
    if star_news(g, injlog, ppg):
        o.append(f"<p class='note'>ESPN's number may not include the news on {E(' and '.join(star_news(g, injlog, ppg)))}.</p>")
    for nm, k, c in ((A, "inj_a", "inj_sa"), (H, "inj_h", "inj_sh")):
        src, _, ts = (g.get(c) or "").partition(" ")
        if g.get(k) or src == "NBA":
            lab = f"NBA report, {t12(when(ts))}" if src == "NBA" else "ESPN, NBA report not filed yet" if src else ""
            o.append(f"<p class='inj'><b>{E(nm)}:</b> {E(g.get(k) or 'no one listed')}{f' <small>({lab})</small>' if lab else ''}</p>")
    o.append(timeline(g, rows, injlog, ppg))
    o.append("<details><summary>Line and money charts</summary>" + splitchart.KEY + splitchart.block(f"Spread ({A})", rows, "spread", "sb", "sm", A, H, "spread", g.get("last_seen"))
             + splitchart.block("Total", rows, "total", "tb", "tm", "Over", "Under", "total", g.get("last_seen"))
             + splitchart.block(f"Moneyline ({A} price)", rows, "ml_a", "mb", "mm", A, H, "price", g.get("last_seen")) + "</details></div>")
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
    inj = read(INJ)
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
    now_ = grade_model([(num(b["hm"]), num(b["tot"]), done[i]) for i, b in back.items() if i in done and done[i]["sn"] == 2027 and num(b["hm"]) is not None])
    add = lambda G, i: "-".join(str(sum(int(r[i][0].split("-")[j]) for r in G["bands"])) for j in (0, 1))
    ours_note = "Adjusted for who was out and for back-to-backs. Each game is projected from earlier results only, over last season and this one." + (
        f" This season alone: {add(now_, 1)} on spreads, {add(now_, 2)} on totals." if now_ else "")
    past = [(num(b["hm"]), num(b["tot"]), done[i]) for i, b in back.items() if i in done and num(b["hm"]) is not None]
    fair = {"spread": fairprice.pack([(h, s["cs"], s["hs"] - s["as"]) for h, _, s in past]),
            "total": fairprice.pack([(t, s["ct"], s["hs"] + s["as"]) for _, t, s in past])}
    px = {r["event_id"]: r for f in (HIST, SEASON) for r in read(f)}
    ml = []
    for i, b in back.items():
        s, r, h = done.get(i), px.get(i) or {}, num(b["hm"])
        da, db = fairprice.dec(r.get("ml_away")), fairprice.dec(r.get("ml_home"))
        x = fairprice.above(h, 0, fair["spread"]) if s and da and db else None
        if x is not None:
            ml.append((1 - x, fairprice.market(da, db), int(s["as"] > s["hs"])))
    fair["ml"] = fairprice.trust_probs(ml)
    bpi = grade_model([(num(g["bpi_hm"]), num(g.get("bpi_tot")), done[g["event_id"]]) for g in games.values() if g.get("event_id") in done and num(g.get("bpi_hm")) is not None])
    up = sorted((g for g in games.values() if parse_time(g.get("tip_et")) and parse_time(g["tip_et"]) > now), key=lambda g: g["tip_et"])
    o = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>NBA tracker</title><style>{CSS}</style></head><body data-ts='{int(now.timestamp())}'><main>" + nav.tabs("nba"),
         f"<h1>NBA tracker</h1><p class='sub'>Updated {t12(now)} ET · <a href='#models'>Model records</a> · <a href='#tags'>Tag records</a></p>"]
    day = None
    for g in up:
        if g["date"] != day:
            day = g["date"]
            o.append(f"<h2 class='day'>{datetime.strptime(day, '%Y-%m-%d'):%A, %B %-d}</h2>")
        o.append(card(g, by.get(g["game"], []), records, injlog, ppg, {"our": ours, "bpi": bpi, "fair": fair}, inj))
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
    o.append(model_table("Our ratings", ours, ours_note))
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
             f"\"After\" is a move within {AFTER_MIN} minutes of the change; \"before\" is a move up to {BEFORE_MIN // 60} hours ahead of it. If a move has several parts, the largest part sets the label. For spreads, the news also has to point the same way as the move. Status comes from the NBA's official report once a team files it, and from ESPN before that.</p></div>")
    o.append(f"<p class='note'>Last run: {E(' · '.join(note))}</p></main></body></html>")
    os.makedirs("docs", exist_ok=True)
    open("docs/nba.html", "w", encoding="utf-8").write("".join(o))
    return ours, bpi


# Early totals: the first time our total is 4+ points off the sportsbook's, more than 12 hours before tip. Saved once per game and never changed:
# e_to = side|total|price|our total|when, side 'a' = over, 'b' = under. Rules fixed on 2026-12-30.
EARLY_HOURS, EARLY_GAP = 12, 4.0


def early_total(g):
    """(side, total, decimal price, our total) if our number is far enough off the total right now."""
    line, mine = num(g.get("total")), num(g.get("our_tot"))
    if line is None or mine is None or round(abs(mine - line), 1) < EARLY_GAP:
        return None
    side = "a" if mine > line else "b"
    p = dec(g.get("over_px" if side == "a" else "under_px"))
    return (side, line, float(p), mine) if p else None


def early_totals(now, games, note):
    n = 0
    for g in games.values():
        tip = parse_time(g.get("tip_et"))
        if not tip or (tip - now).total_seconds() <= EARLY_HOURS * 3600 or g.get("e_to"):
            continue
        x = early_total(g)
        if x:
            g["e_to"] = f"{x[0]}|{x[1]:g}|{x[2]:.4f}|{x[3]:.1f}|{now:%Y-%m-%d %H:%M}"
            n += 1
    note.append(f"Early totals: {n} new")


def main(now=None):
    now = now or datetime.now(ET)
    note = []
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    refresh_season(now, state, note)
    update_boxes(season_rows(), note)
    S = all_rows()
    mark_b2b(S)
    squads = replay(S)
    back = backfill_ratings(S)
    rat = fit([g for g in S if g["sn"] == 2027], now.strftime("%Y-%m-%d"))
    games, log = {g["game"]: g for g in read(GAMES)}, read(LOG)
    collect(now, games, log, note, state)
    refresh_players(now, state, note)
    injlog, ppg = read(INJLOG), ppg_map()
    track_injuries(now, games, injlog, state, ppg, note)
    write(INJLOG, INJF, injlog)
    project(now, games, rat, note, squads, S)
    try:
        early_totals(now, games, note)
    except Exception as e:                                  # the test never stops the tracker
        note.append(f"Error in early totals: {type(e).__name__} {str(e)[:120]}")
    for k in ("official", "official_day", "inj_since"):
        state.pop(k, None)
    write(GAMES, GF, sorted(games.values(), key=lambda g: g["game"]))
    write(LOG, LF, log)
    ours, bpi = build(now, games, log, S, back, note, injlog, ppg)
    state.update(run=now.strftime("%Y-%m-%d %H:%M"), note=note, finished=sum(g["sn"] == 2027 for g in S), log_rows=len(log))
    json.dump(state, open(STATE, "w"), indent=1)
    print("\n".join(note))
    return ours, bpi


if __name__ == "__main__":
    main()
