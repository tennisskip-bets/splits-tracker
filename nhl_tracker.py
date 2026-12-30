"""NHL tracker: ScoresAndOdds splits, lines and prices saved until puck drop, our game model's prices, systems, grading.

Reads ScoresAndOdds with the same parsers as the NCAAB and NBA trackers (league name swapped). Results and our model come
from the NHL API data the first-period job keeps (nhl_1p_games.csv, nhl_1p_shots.csv). Writes nhl_games.csv, nhl_log.csv,
nhl_state.json, nhl_model_params.json (via nhl_model) and docs/nhl.html.

Puck line convention: the AWAY team's line (+1.5 or -1.5). Prices are kept as ScoresAndOdds shows them (American) and
shown in decimal. Every bet is graded at the closing price (the last price seen before puck drop).
"""
import difflib
import json
import math
import os
import sys
from datetime import date, datetime, timedelta

import requests

import fairprice
import gapcheck
import nav
import nba_tracker as nb
import nhl_1p as m1
import nhl_model as nm

ET = nb.ET
SAO = "https://www.scoresandodds.com/nhl"
GAMES, LOG, STATE = "nhl_games.csv", "nhl_log.csv", "nhl_state.json"
OUT = "docs/nhl.html"
GF = ["game", "date", "slug", "away", "home", "away_code", "home_code", "game_id", "tip_et", "first_seen", "last_seen",
      "open_spread", "spread", "spread_apx", "spread_hpx", "open_total", "total", "over_px", "under_px", "ml_a", "ml_h",
      "m_lh", "m_la", "m_pa", "m_ph", "m_pa15", "m_ph15", "m_tot", "m_at",
      "g_away", "g_away_st", "g_home", "g_home_st", "g_away_usual", "g_home_usual",
      "away_final", "home_final", "last_period", "nda_ph", "nda_at",
      "nda_gate", "nda_pick", "reg_pa", "reg_ph", "reg_at", "p1_o15", "p1_a", "p1_h", "p1_lam", "p1_at", "e_ml", "e_to", "e_pl"]
LF = ["ts", "game", "spread", "spread_apx", "spread_hpx", "total", "over_px", "under_px", "ml_a", "ml_h",
      "sb", "sm", "tb", "tm", "mb", "mm"]                 # b/m = bets/money % on the away team, or on the over
NICK = {"ducks": "ANA", "bruins": "BOS", "sabres": "BUF", "hurricanes": "CAR", "blue jackets": "CBJ", "flames": "CGY",
        "blackhawks": "CHI", "avalanche": "COL", "stars": "DAL", "red wings": "DET", "oilers": "EDM", "panthers": "FLA",
        "kings": "LAK", "wild": "MIN", "canadiens": "MTL", "devils": "NJD", "predators": "NSH", "islanders": "NYI",
        "rangers": "NYR", "senators": "OTT", "flyers": "PHI", "penguins": "PIT", "kraken": "SEA", "sharks": "SJS",
        "blues": "STL", "lightning": "TBL", "maple leafs": "TOR", "mammoth": "UTA", "utah": "UTA", "canucks": "VAN",
        "golden knights": "VGK", "jets": "WPG", "capitals": "WSH"}
# labels ScoresAndOdds may use on the splits page, per team code
LABELS = {"ANA": "ANA", "BOS": "BOS", "BUF": "BUF", "CAR": "CAR", "CBJ": "CBJ CLB", "CGY": "CGY CAL", "CHI": "CHI",
          "COL": "COL", "DAL": "DAL", "DET": "DET", "EDM": "EDM", "FLA": "FLA", "LAK": "LA LAK", "MIN": "MIN",
          "MTL": "MTL MON", "NJD": "NJ NJD", "NSH": "NSH NAS", "NYI": "NYI", "NYR": "NYR", "OTT": "OTT", "PHI": "PHI",
          "PIT": "PIT", "SEA": "SEA", "SJS": "SJ SJS", "STL": "STL", "TBL": "TB TBL", "TOR": "TOR", "UTA": "UTA UTAH",
          "VAN": "VAN", "VGK": "VGK VEG LV", "WPG": "WPG WIN", "WSH": "WSH WAS"}
SYSTEMS = (("S1", "CAR moneyline at 1.01-2.00"), ("S2", "CAR road puck line favorite (-1.5)"),
           ("S3", "MTL moneyline at 2.00+"), ("S4", "BUF road puck line (±1.5)"), ("S5", "EDM road puck line"),
           ("S6", "Against VAN at home, moneyline"))      # added 2026-12-26 after a backtest (36-8); counts only games from then on
EDGE_BANDS = (("0-2.9%", 0, .03), ("3-5.9%", .03, .06), ("6-9.9%", .06, .10), ("10%+", .10, 9))
CROWD = 60


def num(x):
    return nb.num(x)


def code(name):
    n = (name or "").lower().strip()
    if n in NICK:
        return NICK[n]
    for k, v in NICK.items():
        if n.endswith(k):
            return v
    return m1.code_from_name(name) or ""


def dec(a):
    """American price -> decimal (float) or None."""
    a = num(a)
    if not a or abs(a) < 100:
        return None
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def dtxt(a):
    d = dec(a)
    return f"{d:.2f}" if d else "–"


def side_pcts(row, A, H):
    """(bets %, money %) on the away team or the over, or None if the labels can't be matched."""
    if row["bets_a"] is None:
        return None
    if row["market"] == "total":
        first = row["side_a"].lower().startswith("over")
    else:
        lab = row["side_a"].upper().split()[0] if row["side_a"] else ""
        if lab in LABELS.get(A, "").split():
            first = True
        elif lab in LABELS.get(H, "").split():
            first = False
        else:
            return None
    return (row["bets_a"], row["money_a"]) if first else (row["bets_b"], row["money_b"])


# ---------------------------------------------------------------- collecting
def collect(now, games, log, note, state):
    st = nb.module("splits_tracker.py", [("ncaab", "nhl")])
    pr = nb.module("prices.py", [("ncaab", "nhl")])
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    last = {}
    for r in log:
        last[r["game"]] = r
    for i in range(2):
        day = (now + timedelta(days=i)).strftime("%Y-%m-%d")
        try:
            main = nb.get(SAO, date=day).text
            if st.page_date(main) not in (day, None):
                continue
            cons = nb.get(SAO + "/consensus-picks", date=day).text
            rows = st.parse(cons) if st.page_date(cons) == day else []
        except Exception as e:
            note.append(f"ScoresAndOdds {day}: {str(e)[:100]}")
            continue
        teams, tips, px, ml = st.parse_teams(main), st.parse_tips(main)[0], pr.parse_prices(main), st.parse_ml_odds(main)
        todo = {}
        for slug, (away, home) in teams.items():
            tip = nb.parse_time(tips.get(slug))
            if tip and now >= tip:
                continue                                                   # frozen at puck drop
            todo[slug] = (away, home, code(away), code(home))
        try:
            extra = st.details_rows(main, {(s, mk) for s in teams if s not in todo for mk in st.MARKETS}, limit=16)
        except Exception:
            extra = []
        pc, unmatched = {}, set()
        for r in [x for x in rows if x["bets_a"] is not None] + extra:
            if r["slug"] in todo:
                v = side_pcts(r, todo[r["slug"]][2], todo[r["slug"]][3])
                if v:
                    pc[(r["slug"], r["market"])] = v
                elif r["market"] != "total":
                    unmatched.add(f"{r['slug']}:{r['side_a']}")
        got = {r["slug"] for r in extra}
        own = set(state.get("own_page", []))
        for slug in todo:
            k = f"{day}_{slug}"
            if slug in got:
                own.add(k)
            elif k in own and k in last:                                   # its own page failed this time: keep the last numbers
                for mk, (b, y) in (("spread", ("sb", "sm")), ("total", ("tb", "tm")), ("moneyline", ("mb", "mm"))):
                    if last[k].get(b) and last[k].get(y):
                        pc[(slug, mk)] = (int(last[k][b]), int(last[k][y]))
                    else:
                        pc.pop((slug, mk), None)
        state["own_page"] = sorted(k for k in own if k[:10] >= now.strftime("%Y-%m-%d"))
        for slug, (away, home, ca, ch) in todo.items():
            k = f"{day}_{slug}"
            g = games.setdefault(k, {"game": k, "date": day, "slug": slug, "first_seen": stamp})
            g.update(away=away, home=home, away_code=ca, home_code=ch, last_seen=stamp)
            if tips.get(slug):
                g["tip_et"] = tips[slug]
            p = px.get(slug, {})
            for src, dst in (("open_spread_away", "open_spread"), ("open_total", "open_total"), ("spread_away", "spread"),
                             ("spread_away_price", "spread_apx"), ("spread_home_price", "spread_hpx"), ("total", "total"),
                             ("over_price", "over_px"), ("under_price", "under_px")):
                if p.get(src) not in (None, ""):
                    g[dst] = nb.fmt(p[src]) if isinstance(p[src], float) else str(p[src])
            if slug in ml:
                g["ml_a"], g["ml_h"] = ml[slug]
            row = {c: str(g.get(c, "")) for c in ("spread", "spread_apx", "spread_hpx", "total", "over_px", "under_px", "ml_a", "ml_h")}
            row["game"] = k
            for mk, (b, y) in (("spread", ("sb", "sm")), ("total", ("tb", "tm")), ("moneyline", ("mb", "mm"))):
                v = pc.get((slug, mk))
                row[b], row[y] = (str(v[0]), str(v[1])) if v else ("", "")
            prev = last.get(k)
            if any(row[c] for c in LF[2:]) and (prev is None or any(str(prev.get(c, "")) != row[c] for c in LF[2:])):
                row["ts"] = stamp                                          # only changes are logged
                log.append(row)
                last[k] = row
        bad = [s for s, v in todo.items() if not v[2] or not v[3]]
        note.append(f"{day}: {len(todo)} games before puck drop, splits for {len({s for s, _ in pc})} "
                    f"({len(got & set(todo))} from their own pages)" + (f"; unknown teams: {', '.join(bad)}" if bad else "")
                    + (f"; unmatched labels: {', '.join(sorted(unmatched)[:6])}" if unmatched else ""))


# Second opinion: NHL Daily Analytics by JBrady0850, MIT licence, updated about 10 AM and 5:45 PM ET. We save its own win chance
# (model_home_win_prob), not the one it shows, which has been half betting market since 2026-11-08.
NDA_URL = "https://raw.githubusercontent.com/JBrady0850/nhl-daily-analytics/HEAD/app/data/latest.json"
NDA_PAGE = "https://github.com/JBrady0850/nhl-daily-analytics"


def second_opinion(now, games, state, note):
    """Save NHL Daily Analytics' home win chance for games that haven't started. Asks at most once an hour."""
    last = nb.parse_time(state.get("nda_try", ""))
    if last and timedelta(0) <= now - last < timedelta(minutes=55):
        return
    state["nda_try"] = now.strftime("%Y-%m-%d %H:%M")
    j = requests.get(NDA_URL, timeout=20).json()
    by, n, L = {g.get("game_id"): g for g in games.values() if g.get("game_id")}, 0, j["slate"]["games"]
    for x in L:
        g, p, tip = by.get(str(x.get("game_id"))), x.get("model_home_win_prob"), None
        if g is None:                                                          # our file gets the league's id a little later than the game
            g = next((q for q in games.values() if (q.get("away_code"), q.get("home_code"), q.get("date")) == (x.get("away"), x.get("home"), j.get("date"))), None)
        tip = nb.parse_time(g.get("tip_et")) if g else None
        if not g or (g.get("away_code"), g.get("home_code")) != (x.get("away"), x.get("home")) or not tip or now >= tip:
            continue
        if isinstance(p, (int, float)) and 0.02 < p < 0.98:
            g["nda_ph"], g["nda_at"] = f"{p:.4f}", state["nda_try"]
            pick = {g["away_code"]: "a", g["home_code"]: "b"}.get(x.get("projected"), "")
            g["nda_gate"], g["nda_pick"] = "" if not pick or not isinstance(x.get("gate_cleared"), bool) else str(int(x["gate_cleared"])), pick      # gate: one of the day's biggest rating gaps
            n += 1
    note.append(f"NHL Daily Analytics: saved {n} of {len(L)} games on its {j.get('date')} slate" + ("" if n or not L else ". Page opened but no upcoming game matched ours"))


# Regulation (three-way) prices from the NHL's own odds feed, which carries its US betting partner's lines. Only the last one before the start is kept.
REG_URL = "https://api-web.nhle.com/v1/partner-game/US/now"


def regulation_prices(now, games, note):
    j = requests.get(REG_URL, timeout=20).json()
    L = j.get("games") or []
    up = {k: g for k, g in games.items() if nb.parse_time(g.get("tip_et")) and nb.parse_time(g["tip_et"]) > now}
    n, matched = 0, 0

    def find_game(x):
        """By the league's game number, or by the two teams and a start within 12 hours."""
        ids = {str(v).split(".")[0] for k, v in x.items() if k.lower() in ("gameid", "id", "game_id")}
        g = next((g for g in up.values() if g.get("game_id") and str(g["game_id"]) in ids), None)
        if g:
            return g
        code = lambda t: (lambda v: v.get("default") if isinstance(v, dict) else v)((x.get(t) or {}).get("abbrev"))
        a, h = (m1.team_code(code(t) or "") for t in ("awayTeam", "homeTeam"))
        for g in up.values():
            if a and (g.get("away_code"), g.get("home_code")) == (a, h):
                try:
                    start = datetime.fromisoformat(str(x.get("startTimeUTC")).replace("Z", "+00:00"))
                except ValueError:
                    continue
                if abs((start - nb.parse_time(g["tip_et"])).total_seconds()) <= 43200:
                    return g
        return None

    def price(team):
        """American price to win in regulation. The feed lists the draw under the same name, marked in the qualifier. Values can be American or decimal."""
        for o in team.get("odds") or []:
            if str(o.get("description")) != "MONEY_LINE_3_WAY" or "draw" in str(o.get("qualifier") or "").lower():
                continue
            t = str(o.get("value")).strip().upper().replace("+", "")
            v = 100.0 if t in ("EVEN", "EV") else num(t)
            if v is not None and 1 < v < 50:
                v = (v - 1) * 100 if v >= 2 else -100 / (v - 1)
            if v is not None and abs(v) >= 100:
                return f"{v:+.0f}"
        return ""
    for x in L:
        g = find_game(x)
        if not g:
            continue
        matched += 1
        a, h = price(x.get("awayTeam") or {}), price(x.get("homeTeam") or {})
        if a and h:
            g["reg_pa"], g["reg_ph"], g["reg_at"] = a, h, now.strftime("%Y-%m-%d %H:%M")
            n += 1
    note.append(f"Regulation prices: saved {n}, matched {matched} of {len(L)} games in the NHL feed")
    if L and not n:                                              # enough to see what changed, for one game
        x = L[0]
        q = [{k: o.get(k) for k in o} for o in (x.get("homeTeam") or {}).get("odds") or [] if "3_WAY" in str(o.get("description"))]
        note.append(f"Regulation feed sample: keys {sorted(x)}, id {x.get('gameId')}, away {(x.get('awayTeam') or {}).get('abbrev')}, start {x.get('startTimeUTC')}, odds {q}"[:600])


# Early lines: the first time our chance is 1+ point above what a price needs, more than 12 hours before the start. One bet per game and bet type, saved once and never changed:
# e_ml, e_to, e_pl = side|line|price|our chance|when. Rules fixed on 2026-12-30.
EARLY_HOURS, EARLY_EDGE = 12, 1.0


def early_edge(g, P, mk):
    """(side, line, price, our chance %) for the better side of one bet type right now, if it beats its price by enough."""
    v, best = model_view(g, P), None
    if not v or mk not in v:
        return None
    for i, side in enumerate("ab"):
        p, q = price_of(g, mk, side), v[mk][i]
        if p and q is not None and 100 * q - 100 / p >= EARLY_EDGE and (not best or 100 * q - 100 / p > best[3] - 100 / best[2]):
            best = (side, {"ml": "", "to": g.get("total"), "pl": g.get("spread")}[mk], p, 100 * q)
    return best


def early_lines(now, games, P, note):
    n = 0
    for g in games.values():
        tip = nb.parse_time(g.get("tip_et"))
        if not tip or (tip - now).total_seconds() <= EARLY_HOURS * 3600:
            continue
        for mk in ("ml", "to", "pl"):
            x = None if g.get(f"e_{mk}") else early_edge(g, P, mk)
            if x:
                g[f"e_{mk}"] = f"{x[0]}|{x[1]}|{x[2]:.4f}|{x[3]:.1f}|{now:%Y-%m-%d %H:%M}"
                n += 1
    note.append(f"Early lines: {n} new")


# First period from the sportsbook's own game total and money line: this season's average first period, moved by how far the total and the favorite are from normal.
# Fitted 2026-12-30 on 1,452 games (2025-26 and 2026-27). Checked by fitting on one season and testing on the other, both ways: over 1.5 beat our old number each time.
P1_BASE, P1_TOTAL, P1_ML = 0.0226, 0.1436, 0.1442


def first_period(now, games, note):
    """Save each upcoming game's first period chances. They stop changing at the start, so they can be graded."""
    up = [g for g in games.values() if nb.parse_time(g.get("tip_et")) and nb.parse_time(g["tip_et"]) > now]
    if not up:
        return
    T, L, prior, _ = m1.live_state(m1.load_games(), now.date(), m1.current_season(now.date()))
    f, n = m1.snapshot(T, L, prior, "", "", False, False), 0
    for g in up:
        a, h, t, o, u = price_of(g, "ml", "a"), price_of(g, "ml", "b"), num(g.get("total")), num(g.get("over_px")), num(g.get("under_px"))
        mu = m1.implied_mean(t, o, u) if None not in (a, h, t, o, u) else None
        if not mu:
            continue
        z, x = math.log(a / h) - 0.2, mu - 6.25
        lh, la = f["Lh"] * math.exp(P1_BASE + P1_TOTAL * x + P1_ML * z), f["La"] * math.exp(P1_BASE + P1_TOTAL * x - P1_ML * z)
        g.update(p1_o15=f"{m1.pois_over(lh + la)[1]:.4f}", p1_a=f"{1 - math.exp(-la):.4f}", p1_h=f"{1 - math.exp(-lh):.4f}", p1_lam=f"{lh + la:.3f}", p1_at=now.strftime("%Y-%m-%d %H:%M"))
        n += 1
    note.append(f"First period: priced {n} of {len(up)} games from the total and money line")


def reg_result(g, side):
    """1 if this side ('a' or 'b') won in regulation, 0 if not, None if the game isn't over."""
    a, h = num(g.get("away_final")), num(g.get("home_final"))
    if a is None or h is None or not g.get("last_period"):
        return None
    return int(g["last_period"] == "REG" and (a > h) == (side == "a"))


def three_views(g, P):
    """(ours, theirs, book) chance the away team wins, with None for anything missing. The book's margin is removed."""
    e, a, h, t = edges(g, model_view(g, P)).get("ml"), price_of(g, "ml", "a"), price_of(g, "ml", "b"), num(g.get("nda_ph"))
    if not e or None in e or not a or not h:
        return None
    return (1 + e[0]) / a, None if t is None else 1 - t, (1 / a) / (1 / a + 1 / h)


def second_record(games, P):
    """How each win chance has done on the same finished games, and the bets where both models are 5+ points above the book."""
    L = []
    for g in games.values():
        v = three_views(g, P) if g.get("away_final") not in (None, "") else None
        if v and v[1] is not None:
            L.append((g, v, int(int(g["away_final"]) > int(g["home_final"]))))
    head = ("<div class='card' id='second'><h3>Second opinion: results</h3>"
            f"<p class='note'>Ours against <a href='{NDA_PAGE}'>NHL Daily Analytics</a> on the same games. Miss score: lower is better, and 0.693 is a coin flip.</p>"
            "<table><tr><th class='l'>Miss score</th><th>Past test</th><th>Live</th></tr>")
    ll = lambda i: "\u2013" if not L else f"{sum(-math.log(max(p if y else 1 - p, 0.001)) for _, v, y in L for p in [(v[0] + v[1]) / 2 if i == 3 else v[i]]) / len(L):.4f}"
    t = "".join(f"<tr><td class='l'>{n}</td><td>{b}</td><td>{ll(i)}</td></tr>" for n, b, i in
                (("Our model", "0.6674", 0), ("NHL Daily Analytics", "0.6714", 1), ("Average of the two", "0.6672", 3), ("The market", "0.6645", 2)))
    w = l = 0
    u = 0.0
    for g, (o, q, b), y in L:
        for side, s_o, s_q, s_b, won in (("a", o, q, b, y), ("b", 1 - o, 1 - q, 1 - b, 1 - y)):
            if min(s_o, s_q) - s_b >= 0.05:
                w, l, u = w + won, l + 1 - won, u + (price_of(g, "ml", side) - 1 if won else -1)
    live = f"{w}-{l}, {u:+.1f} units" if w + l else "none yet"
    return (head + t + f"</table><p class='note'>Past test: 487 games this season through Dec 27, using our number with recent form. Live: {len(L)} games.</p>"
            f"<p class='note'><b>Both models 5+ points above the book:</b> past test 37-57, +6.2 units at closing prices before fees, which is small enough to be luck. Live: {live}.</p></div>")


def link_results(games):
    """Attach NHL game ids and final scores from nhl_1p_games.csv (matched on teams and start time)."""
    nhl = m1.load_games()
    idx = {}
    for r in nhl.values():
        idx.setdefault((r["away"], r["home"]), []).append(r)
    for g in games.values():
        if not g.get("away_code") or not g.get("home_code"):
            continue
        r = None
        if g.get("game_id") and g["game_id"] in nhl:
            r = nhl[g["game_id"]]
        else:
            tip = nb.parse_time(g.get("tip_et"))
            best = None
            for c in idx.get((g["away_code"], g["home_code"]), []):
                st = m1.utc_to_et(c["start_utc"])
                d = abs((st - tip).total_seconds()) if st and tip else (0 if c["date_et"] == g["date"] else 9e9)
                if d < 6 * 3600 and (best is None or d < best[0]):
                    best = (d, c)
            if best:
                r = best[1]
                g["game_id"] = r["game_id"]
        if r and r["state"] in ("FINAL", "OFF") and r.get("ok") == "1" and r.get("away_final") not in (None, ""):
            g["away_final"], g["home_final"], g["last_period"] = r["away_final"], r["home_final"], r.get("last_period", "")


def project(now, games, note):
    P = nm.params()
    if not P:
        note.append("Game model not fitted yet (waiting for regulation scores in the NHL history).")
        return None
    up = [g for g in games.values() if nb.parse_time(g.get("tip_et")) and nb.parse_time(g["tip_et"]) > now
          and g.get("away_code") and g.get("home_code")]
    if not up:
        return P
    L = nm.Live(now.date())
    hist = m1.load_games()
    for g in up:
        dprev = (date.fromisoformat(g["date"]) - timedelta(days=1)).isoformat()
        b2b = lambda t: m1.played_on(hist, t, dprev)
        pr = L.price(g["home_code"], g["away_code"], b2b(g["home_code"]), b2b(g["away_code"]), P["params"],
                     g.get("g_home"), g.get("g_away"))
        g["g_home_usual"] = L.names.get(L.S.usual_starter(g["home_code"]), "")
        g["g_away_usual"] = L.names.get(L.S.usual_starter(g["away_code"]), "")
        g.update(m_lh=f"{pr['lh']:.3f}", m_la=f"{pr['la']:.3f}", m_pa=f"{pr['p_away']:.4f}", m_ph=f"{pr['p_home']:.4f}",
                 m_pa15=f"{pr['p_away_m15']:.4f}", m_ph15=f"{pr['p_home_m15']:.4f}", m_tot=f"{pr['exp_total']:.2f}",
                 m_at=now.strftime("%Y-%m-%d %H:%M"))
    note.append(f"Our model priced {len(up)} games ({L.games} games played this season)")
    return P


# ---------------------------------------------------------------- goalies, injuries, players
INJ, INJLOG, GLOG, PLAYERS = "nhl_injuries.csv", "nhl_injury_log.csv", "nhl_goalie_log.csv", "nhl_players.csv"
INJF = ["team", "player", "pos", "status", "espn_date", "detail"]
INJLF = ["ts", "team", "player", "was", "now"]
GLF = ["ts", "game", "side", "goalie", "status"]
PLF = ["key", "name", "team", "gp", "toi", "ppg"]
ESPN_INJ = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries"
KEY_TOI, KEY_PPG = 18.0, 0.7          # a player counts as key at 18+ minutes a game or 0.7+ points a game
IR_WORDS = ("injured reserve", "ir", "ltir", "long-term")


def starters(now, games, glog, note):
    """Projected / confirmed starters from DailyFaceoff for games that have not started; changes go to the goalie log."""
    days = sorted({g["date"] for g in games.values() if nb.parse_time(g.get("tip_et")) and nb.parse_time(g["tip_et"]) > now})
    found = {}
    for d in days:
        found.update(m1.dailyfaceoff(date.fromisoformat(d)))
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    n = 0
    for g in games.values():
        tip = nb.parse_time(g.get("tip_et"))
        if not tip or tip <= now:
            continue
        f = found.get((g.get("away_code"), g.get("home_code")))
        if not f:
            continue
        n += 1
        for side in ("away", "home"):
            name, st = f.get(side, ("", ""))
            if name and (name, st) != (g.get(f"g_{side}"), g.get(f"g_{side}_st")):
                glog.append({"ts": stamp, "game": g["game"], "side": side, "goalie": name, "status": st})
                g[f"g_{side}"], g[f"g_{side}_st"] = name, st
    note.append(f"Starting goalies posted for {n} games")


def injuries(now, inj_old, injlog, note):
    """Today's ESPN injury list; every status change (new, changed, removed) goes to the injury log."""
    try:
        data = nb.get(ESPN_INJ).json()
    except Exception as e:
        note.append(f"ESPN injuries: {str(e)[:80]}")
        return inj_old
    rows = []
    for t in data.get("injuries", []):
        team = m1.code_from_name(t.get("displayName", "")) or ""
        for i in t.get("injuries", []):
            a = i.get("athlete") or {}
            nm_, st = a.get("displayName"), str(i.get("status") or "")
            if nm_ and st and team:
                det = i.get("details") or {}
                detail = " ".join(str(det.get(k)) for k in ("type", "detail") if det.get(k)) or str(i.get("shortComment") or "")[:60]
                rows.append({"team": team, "player": nm_, "pos": ((a.get("position") or {}).get("abbreviation") or ""),
                             "status": st, "espn_date": str(i.get("date") or "")[:10], "detail": detail})
    if not rows and inj_old:
        note.append("ESPN injuries: empty list this run, keeping the last one")
        return inj_old
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    old = {(r["team"], r["player"]): r["status"] for r in inj_old}
    new = {(r["team"], r["player"]): r["status"] for r in rows}
    if inj_old:                                       # the very first run has nothing to compare with
        for k in set(old) | set(new):
            a, b = old.get(k, "Not listed"), new.get(k, "Not listed")
            if a != b:
                injlog.append({"ts": stamp, "team": k[0], "player": k[1], "was": a, "now": b})
    note.append(f"Injuries: {len(rows)} listed league-wide")
    return rows


def players(now, state, note):
    """Minutes and points per game for every skater this season (MoneyPuck), refreshed once a day."""
    if state.get("players") == now.strftime("%Y-%m-%d") and os.path.exists(PLAYERS):
        return {r["key"]: r for r in nb.read(PLAYERS)}
    season = m1.current_season(now.date())
    try:
        import csv as _csv, io as _io
        txt = m1.fetch_text(m1.MP_URL.format(y=season, kind="skaters"))
        out = []
        for r in _csv.DictReader(_io.StringIO(txt)):
            if r.get("situation") != "all":
                continue
            gp = num(r.get("games_played")) or 0
            if not gp:
                continue
            out.append({"key": m1.norm_name(r.get("name")), "name": r.get("name"), "team": m1.team_code(r.get("team")),
                        "gp": int(gp), "toi": f"{(num(r.get('icetime')) or 0) / 60 / gp:.1f}",
                        "ppg": f"{(num(r.get('I_F_points')) or 0) / gp:.2f}"})
        if out:
            nb.write(PLAYERS, PLF, out)
            state["players"] = now.strftime("%Y-%m-%d")
            note.append(f"Player minutes and points: {len(out)} skaters")
    except Exception as e:
        note.append(f"MoneyPuck players: {str(e)[:80]}")
    return {r["key"]: r for r in nb.read(PLAYERS)}


def is_ir(st):
    s = st.lower()
    return any(w == s or s.startswith(w) for w in IR_WORDS)


def is_key(p):
    return bool(p) and ((num(p.get("toi")) or 0) >= KEY_TOI or (num(p.get("ppg")) or 0) >= KEY_PPG)


def pinfo(pl, name):
    p = pl.get(m1.norm_name(name))
    if not p:
        return "", False
    return f"{num(p['toi']):.0f} min, {num(p['ppg']):.2f} pts/gm", is_key(p)


# ---------------------------------------------------------------- model prices for a game
def model_view(g, P):
    """Fair probabilities for each side of the three markets at the game's current (or closing) lines."""
    lh, la = num(g.get("m_lh")), num(g.get("m_la"))
    if lh is None or la is None or not P:
        return None
    pr = nm.probs(lh, la, P["params"]["rho"], P["params"]["e"])
    v = {"ml": (pr["p_away"], pr["p_home"]), "lh": lh, "la": la, "tot": pr["exp_total"]}
    sp = num(g.get("spread"))
    if sp is not None and abs(abs(sp) - 1.5) < 1e-9:
        v["pl"] = (1 - pr["p_home_m15"], pr["p_home_m15"]) if sp > 0 else (pr["p_away_m15"], 1 - pr["p_away_m15"])
    to = num(g.get("total"))
    if to is not None:
        v["to"] = nm.p_over(pr, to)
    return v


def edges(g, v):
    """{market: (edge away/over, edge home/under)} at the game's saved prices."""
    out = {}
    for mk, (pa, pb) in (("ml", ("ml_a", "ml_h")), ("pl", ("spread_apx", "spread_hpx")), ("to", ("over_px", "under_px"))):
        if v and mk in v:
            da, db = dec(g.get(pa)), dec(g.get(pb))
            if da and db:
                out[mk] = (v[mk][0] * da - 1, v[mk][1] * db - 1)
    return out


# ---------------------------------------------------------------- grading
def outcome(g, mk, side):
    """1 win, 0 loss, None push / no result, for a side ('a' away/over, 'b' home/under)."""
    af, hf = num(g.get("away_final")), num(g.get("home_final"))
    if af is None or hf is None:
        return None
    if mk == "ml":
        return int((af > hf) == (side == "a"))
    if mk == "pl":
        sp = num(g.get("spread"))
        if sp is None:
            return None
        x = af - hf + sp
        return None if x == 0 else int((x > 0) == (side == "a"))
    to = num(g.get("total"))
    if to is None:
        return None
    x = af + hf - to
    return None if x == 0 else int((x > 0) == (side == "a"))


def price_of(g, mk, side):
    cols = {"ml": ("ml_a", "ml_h"), "pl": ("spread_apx", "spread_hpx"), "to": ("over_px", "under_px")}[mk]
    return dec(g.get(cols[0] if side == "a" else cols[1]))


class Rec:
    def __init__(self):
        self.w = self.l = 0
        self.units = 0.0
        self.brk = []

    def add(self, res, d):
        if res is None or not d:
            return
        self.brk.append(1 / d)
        if res:
            self.w += 1
            self.units += d - 1
        else:
            self.l += 1
            self.units -= 1

    def n(self):
        return self.w + self.l

    def cells(self):
        n = self.n()
        if not n:
            return "<td>0-0</td><td>–</td><td>–</td><td>–</td>"
        be = sum(self.brk) / len(self.brk)
        return (f"<td>{self.w}-{self.l}</td><td>{100 * self.w / n:.0f}%</td><td>{100 * be:.0f}%</td>"
                f"<td>{self.units:+.1f}</td>")


def last_pcts(rows):
    out = {}
    for c in ("sb", "sm", "tb", "tm", "mb", "mm"):
        out[c] = next((num(r[c]) for r in reversed(rows) if r.get(c) not in (None, "")), None)
    return out


def systems_for(g):
    """[(code, market, side)] for the NHL systems, at the game's saved prices."""
    out = []
    A, H = g.get("away_code"), g.get("home_code")
    da, dh, sp = dec(g.get("ml_a")), dec(g.get("ml_h")), num(g.get("spread"))
    for t, side, d in ((A, "a", da), (H, "b", dh)):
        if t == "CAR" and d and 1.01 <= d <= 2.0 + 1e-9:
            out.append(("S1", "ml", side))
        if t == "MTL" and d and d >= 2.0 - 1e-9:
            out.append(("S3", "ml", side))
    if H == "VAN" and da and (g.get("date") or "") >= "2026-12-26":
        out.append(("S6", "ml", "a"))
    if sp is not None and abs(abs(sp) - 1.5) < 1e-9:
        if A == "CAR" and sp < 0:
            out.append(("S2", "pl", "a"))
        if A == "BUF":
            out.append(("S4", "pl", "a"))
        if A == "EDM":
            out.append(("S5", "pl", "a"))
    return out


def grade(games, by, P):
    model = {(mk, b): Rec() for mk in ("ml", "pl", "to") for b, _, _ in EDGE_BANDS}
    model_all = {mk: Rec() for mk in ("ml", "pl", "to")}
    money = {(mk, who): Rec() for mk in ("ml", "pl", "to") for who in ("money", "bets", "gap")}
    systems = {c: Rec() for c, _ in SYSTEMS}
    n = 0
    for g in games.values():
        if g.get("away_final") in (None, ""):
            continue
        n += 1
        v = model_view(g, P)
        for mk, (ea, eb) in edges(g, v).items():
            side, e = ("a", ea) if ea >= eb else ("b", eb)
            if e > 0:
                res, d = outcome(g, mk, side), price_of(g, mk, side)
                model_all[mk].add(res, d)
                for b, lo, hi in EDGE_BANDS:
                    if lo <= e < hi:
                        model[(mk, b)].add(res, d)
        lp = last_pcts(by.get(g["game"], []))
        for mk, (b, y) in (("ml", ("mb", "mm")), ("pl", ("sb", "sm")), ("to", ("tb", "tm"))):
            bets, mon = lp[b], lp[y]
            if mon is not None and max(mon, 100 - mon) >= CROWD:
                s = "a" if mon >= CROWD else "b"
                money[(mk, "money")].add(outcome(g, mk, s), price_of(g, mk, s))
            if bets is not None and max(bets, 100 - bets) >= CROWD:
                s = "a" if bets >= CROWD else "b"
                money[(mk, "bets")].add(outcome(g, mk, s), price_of(g, mk, s))
            if bets is not None and mon is not None and abs(mon - bets) >= 10:
                s = "a" if mon > bets else "b"
                money[(mk, "gap")].add(outcome(g, mk, s), price_of(g, mk, s))
        for c, mk, side in systems_for(g):
            systems[c].add(outcome(g, mk, side), price_of(g, mk, side))
    return {"model": model, "model_all": model_all, "money": money, "systems": systems, "n": n}


# ---------------------------------------------------------------- page
CSS = nb.CSS + """.sys{font-size:11px;font-weight:600;background:var(--accent);color:#fff;border-radius:6px;padding:1px 6px;margin-left:4px}
.mt td,.mt th{font-size:13px}.mt .e{color:var(--muted)}.mt .pos{color:#2d6a4f;font-weight:600}@media (prefers-color-scheme:dark){.mt .pos{color:#74c69d}}
.sub2{display:flex;gap:8px;margin:0 0 12px}.sub2 a{font-size:13px;padding:4px 12px;border:1px solid var(--line);border-radius:8px;text-decoration:none;color:var(--text2)}
.sub2 a.on{background:var(--text);color:var(--bg);border-color:var(--text)}.sl{font-size:13px;margin:4px 0}.sl a{text-decoration:none}"""
E = nb.E


def t12(t):
    return t.strftime("%a %-I:%M %p") + " EST" if t else ""


def ecell(e):
    if e is None:
        return "<td class='e'>–</td>"
    if gapcheck.far(100 * e, 100 * gapcheck.NHL_EDGE):
        return f"<td style='color:var(--warn);font-weight:600'>\u26A0\uFE0F {100 * e:+.1f}%</td>"
    return f"<td class='{'pos' if e > 0 else 'e'}'>{100 * e:+.1f}%</td>"


def check_first(g, A, H, ed, inj, pl, G):
    """Warning box when a price gap is 10%+: what our price leaves out for this game."""
    names = {"ml": (f"{A} moneyline", f"{H} moneyline"), "to": ("Over", "Under")}
    sp, to = num(g.get("spread")), num(g.get("total"))
    if sp is not None:
        names["pl"] = (f"{A} {nb.sgn(sp)}", f"{H} {nb.sgn(-sp)}")
    if to is not None:
        names["to"] = (f"Over {to:g}", f"Under {to:g}")
    heads = []
    for mk, pair in ed.items():
        for i, e in enumerate(pair):
            if gapcheck.far(100 * e, 100 * gapcheck.NHL_EDGE):
                note = band_note(G, mk, e)
                heads.append(f"{names[mk][i]} shows {100 * e:+.1f}%" + (f" ({note})" if note else ""))
    if not heads:
        return ""
    checks = []
    for t in (A, H):
        out = [r for r in inj if r["team"] == t]
        key = [f"{r['player']} ({'injured list' if is_ir(r['status']) else r['status']})" for r in out if pinfo(pl, r["player"])[1]]
        if out:
            checks.append(f"{t} injuries aren't in our price: {len(out)} listed" + (f", key players {', '.join(key)}." if key else ", none of them key players."))
    wait = [t for s, t in (("away", A), ("home", H)) if not (g.get(f"g_{s}_st") or "").lower().startswith("confirm")]
    if wait:
        checks.append(f"Starting goalie not confirmed: {' and '.join(wait)}.")
    for s, t in (("away", A), ("home", H)):
        n, u = g.get(f"g_{s}"), g.get(f"g_{s}_usual")
        if n and u and difflib.SequenceMatcher(None, m1.norm_name(n), m1.norm_name(u)).ratio() < 0.9:   # same man, accents dropped
            verb = "is starting" if (g.get(f"g_{s}_st") or "").lower().startswith("confirm") else "may start"
            checks.append(f"{t} {verb} {n} instead of the usual {u}. Our price doesn't adjust for goalies.")
    return gapcheck.box(heads, checks or ["Nothing obvious. Our price still leaves out goalies and injuries."])


def band_note(G, mk, e):
    if e is None or e <= 0:
        return ""
    for b, lo, hi in EDGE_BANDS:
        if lo <= e < hi:
            r = G["model"][(mk, b)]
            return f"{r.w}-{r.l}, {r.units:+.1f}u at this edge" if r.n() else "no record yet at this edge"
    return ""


# Our moneyline picks at past prices, redone 2026-12-29 with recent form in the model: 1,855 games, Oct 2025 - Dec 25 2026.
# DraftKings pregame prices (github.com/justinjjlee/NHL-Analytics, MIT), Polymarket closes where those are missing. Prices saved after puck drop left out.
PAST = {"0-2.9%": (189, 219, -37.7), "3-5.9%": (124, 152, -29.7), "6-9.9%": (120, 118, 18.3), "10%+": (151, 219, -14.1)}
PAST_ALL = (584, 708, -63.1)
MARKETS = (("ml", "Moneyline"), ("pl", "Puck line"), ("to", "Total"))


def picks(g, P):
    """{market: (side, words, price, edge)}: the side with the bigger edge when it is above zero. The same rule the records are graded by."""
    A, H = g.get("away_code") or g["away"], g.get("home_code") or g["home"]
    sp, to, out = num(g.get("spread")), num(g.get("total")), {}
    for mk, (ea, eb) in edges(g, model_view(g, P)).items():
        side, e = ("a", ea) if ea >= eb else ("b", eb)
        if e > 0:
            team = A if side == "a" else H
            words = team + " moneyline" if mk == "ml" else f"{team} {nb.sgn(sp if side == 'a' else -sp)}" if mk == "pl" else f"{'Over' if side == 'a' else 'Under'} {to:g}"
            out[mk] = (side, words, price_of(g, mk, side), e)
        else:
            out[mk] = ("", "", None, e)
    return out


def picks_block(g, P, G):
    """What our model would take in each market, why, and how picks like it have done."""
    K = picks(g, P)
    if not K:
        return ""
    rows = ""
    for mk, nm_ in MARKETS:
        if mk not in K:
            continue
        side, words, d, e = K[mk]
        if not side:
            rows += f"<tr><td class='l'>{nm_}</td><td class='l'><b>No pick</b><small>The book's price is worse than ours on both sides</small></td></tr>"
            continue
        band = next(b for b, lo, hi in EDGE_BANDS if lo <= e < hi)
        live = G["model"][(mk, band)]
        past = f"Past picks this size: {PAST[band][0]}-{PAST[band][1]}, {PAST[band][2]:+.1f} units. " if mk == "ml" else ""
        rows += (f"<tr><td class='l'>{nm_}</td><td class='l'><b class='pk'>\u2192 {E(words)}</b> at {d:.2f}<small>We give it a {100 * (1 + e) / d:.0f}% chance. Fair price {d / (1 + e):.2f}, a {100 * e:.1f}% edge</small>"
                 f"<small>{past}{f'Live: {live.w}-{live.l}, {live.units + 0.0:+.1f} units' if live.n() else 'Live: none yet'}</small></td></tr>")
    return f"<h4>Our model's picks</h4><table class='pj ln'>{rows}</table>"


def win_line(g, P, A, H):
    """Our win chances, the second opinion's and the book's, then what they add up to."""
    v = three_views(g, P)
    if not v:
        return ""
    o, q, b = v
    row = lambda n, p: f"<tr><td class='l'>{n}</td><td>{100 * p:.0f}%</td><td>{100 * (1 - p):.0f}%</td></tr>"
    link = f"<a href='{NDA_PAGE}'>NHL Daily Analytics</a>"
    if q is None:
        two, say = f"<tr><td class='l'>{link}</td><td colspan='2'>not posted yet</td></tr>", ""
    else:
        two, d, e = row(link, q), o - b, q - b
        if min(abs(d), abs(e)) >= 0.05 and d * e > 0:
            say = f"Both models like <b>{E(A if d > 0 else H)}</b> 5+ points more than the book. Worth a closer look."
        elif max(abs(d), abs(e)) < 0.05:
            say = "Both models are within 5 points of the book. Nothing here."
        elif d * e < 0 and min(abs(d), abs(e)) >= 0.02:
            say = f"The models disagree: ours leans {E(A if d > 0 else H)}, theirs leans {E(A if e > 0 else H)}. Skip."
        else:
            say = f"Only {'ours' if abs(d) >= 0.05 else 'theirs'} is 5+ points from the book, toward {E(A if (d if abs(d) >= 0.05 else e) > 0 else H)}. Not enough."
    return (f"<table class='pj'><tr><th class='l'>Chance to win</th><th>{E(A)}</th><th>{E(H)}</th></tr>{row('Our model', o)}{two}{row('The book, margin removed', b)}</table>"
            + (f"<p class='rd'>{say}</p>" if say else ""))


def picks_today(up, P):
    """Every upcoming pick in one list, biggest edge first in each game."""
    L = []
    for g in up:
        K = [v for v in picks(g, P).values() if v[0]]
        if K:
            L.append(f"<p class='sl'><a href='#{E(g['game'])}'>{E(g.get('away_code') or g['away'])} @ {E(g.get('home_code') or g['home'])}</a> \u00b7 "
                     + E(" \u00b7 ".join(f"{w} {d:.2f} ({100 * e:+.0f}%)" for _, w, d, e in sorted(K, key=lambda v: -v[3]))) + "</p>")
    w, l, u = PAST_ALL
    return (f"<div class='card'><details><summary>All upcoming model picks ({len(L)} games)</summary>{''.join(L) or '<p class=note>No picks right now.</p>'}"
            f"<p class='note'>The % is our edge at the book's price. A pick means the price looks too high, not that the team is favored. These are for tracking, not betting: over 1,855 past games our moneyline picks went {w}-{l} for {u:+.0f} units, and bigger edges did no better. <a href='#second'>Second opinion results</a> \u00b7 "
            "<a href='#picks'>Results so far</a></p></details></div>")


def recent_picks(games, P):
    """The latest graded picks, one line each, so the record can be checked by hand."""
    done, rows = sorted((g for g in games.values() if g.get("away_final") not in (None, "")), key=lambda g: g.get("tip_et") or "", reverse=True), ""
    n = 0
    for g in done:
        for mk, _ in MARKETS:
            side, words, d, e = picks(g, P).get(mk, ("", "", None, 0))
            if not side or n >= 30:
                continue
            res = outcome(g, mk, side)
            n += 1
            rows += (f"<tr><td class='l'>{E(g.get('away_code') or g['away'])} {g['away_final']}, {E(g.get('home_code') or g['home'])} {g['home_final']}</td><td class='l'>{E(words)}</td><td>{d:.2f}</td>"
                     f"<td>{100 * e:+.0f}%</td><td class='{'pos' if res else 'e'}'>{'Push' if res is None else 'Won' if res else 'Lost'}</td></tr>")
    if not rows:
        return ""
    return ("<details open><summary>Latest picks</summary><table class='mt'><tr><th class='l'>Final</th><th class='l'>Pick</th><th>Close</th><th>Edge</th><th></th></tr>" + rows + "</table></details>")


def goalie_line(g, A, H):
    out = []
    for side, t in (("away", A), ("home", H)):
        nm_, st = g.get(f"g_{side}"), g.get(f"g_{side}_st") or ""
        if nm_:
            cls = "color:#2d6a4f" if st.lower().startswith("confirm") else "color:var(--warn)"
            out.append(f"{E(t)}: {E(nm_)} <span style='{cls};font-size:12px'>{E(st)}</span>")
        elif g.get(f"g_{side}_usual"):
            out.append(f"{E(t)}: not posted <span style='color:var(--muted);font-size:12px'>(usual starter {E(g[f'g_{side}_usual'])})</span>")
    return f"<p class='inj'><b>Goalies</b> · {' · '.join(out)}</p>" if out else ""


def injury_block(g, A, H, inj, pl):
    o = []
    for t in (A, H):
        L = [r for r in inj if r["team"] == t]
        if not L:
            o.append(f"<p class='inj'><b>{E(t)}:</b> no injuries listed</p>")
            continue
        ir = [r for r in L if is_ir(r["status"])]
        act = [r for r in L if not is_ir(r["status"])]
        bits = []
        for r in sorted(act, key=lambda r: (not pinfo(pl, r["player"])[1], r["player"])):
            info, key = pinfo(pl, r["player"])
            txt = f"{r['player']} ({r['pos']}) {r['status']}" + (f" · {info}" if info else "")
            bits.append(f"<b>{E(txt)}</b>" if key else E(txt))
        keyir = [r["player"] for r in ir if pinfo(pl, r["player"])[1]]
        irtxt = (f" · on IR: {len(ir)}" + (f" (incl. {', '.join(keyir)})" if keyir else "")) if ir else ""
        o.append(f"<p class='inj'><b>{E(t)}:</b> {'; '.join(bits) or 'none day to day'}{E(irtxt)}</p>")
    return "".join(o) + f"<p class='note'>ESPN injury list. Bold = key player ({KEY_TOI:g}+ min or {KEY_PPG:g}+ pts a game). Injuries aren't in our price.</p>"


def timeline(g, rows, A, H, injlog, glog, pl):
    """Price and line moves, injury news and goalie news for this game, newest first."""
    ev, prev = [], {}
    for x in rows:
        for c, lab in (("ml_a", f"{A} ML"), ("ml_h", f"{H} ML"), ("spread_apx", f"{A} puck line price"), ("total", "Total"), ("over_px", "Over price")):
            v = x.get(c)
            if v and prev.get(c) and v != prev[c]:
                a, b = (prev[c], v) if c == "total" else (dtxt(prev[c]), dtxt(v))
                ev.append((x["ts"], "\U0001F4C8", f"{lab}: {a} \u2192 {b}", False))
            if v:
                prev[c] = v
    t0 = g.get("first_seen", "")
    tip = nb.parse_time(g.get("tip_et"))
    end = tip.strftime("%Y-%m-%d %H:%M:%S") if tip else "9"
    for x in injlog:
        if t0 < x["ts"] < end and x["team"] in (A, H):
            info, key = pinfo(pl, x["player"])
            ev.append((x["ts"], "\U0001F3E5", f"{x['team']} {x['player']}{' (' + info + ')' if info else ''}: {x['was']} \u2192 {x['now']}", key))
    for x in glog:
        if x["game"] == g["game"]:
            ev.append((x["ts"], "\U0001F945", f"{A if x['side'] == 'away' else H} goalie: {x['goalie']} ({x['status']})", x["status"].lower().startswith("confirm")))
    ev.sort(key=lambda t: t[0], reverse=True)
    w = lambda ts: datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").strftime("%a %-I:%M %p")
    body = "".join(f"<p class='tl'><span>{w(t)}</span><span>{ic} {'<b>' if k else ''}{E(tx)}{'</b>' if k else ''}</span></p>" for t, ic, tx, k in ev)
    start = f"<p class='tl'><span>{w(t0)}</span><span>Tracking began</span></p>" if t0 else ""
    return (f"<details><summary>Timeline: price moves, injuries and goalies ({len(ev)})</summary>{body}{start}"
            "<p class='note'>Checked about every 15 minutes, times EST. Bold = key player or a confirmed goalie.</p></details>")


def card(g, rows, P, G, inj=(), injlog=(), glog=(), pl=None):
    pl = pl or {}
    A, H = g.get("away_code") or g["away"], g.get("home_code") or g["home"]
    tip = nb.parse_time(g.get("tip_et"))
    sysb = "".join(f"<span class='sys'>{c}</span>" for c, _, _ in systems_for(g))
    o = [f"<div class='card' id='{E(g['game'])}'><h3><span style='color:var(--text);font-size:16px;font-weight:600'>{E(A)} @ {E(H)}{sysb}</span><span>{t12(tip)}</span></h3>"]
    v = model_view(g, P)
    ed = edges(g, v)
    if v:
        o.append(f"<p class='rd'>Our projection: <b>{E(A)} {v['la']:.1f} – {v['lh']:.1f} {E(H)}</b> · total {v['tot']:.1f}</p>")
        o.append(win_line(g, P, A, H))
        o.append(picks_block(g, P, G))
        rows_t = []
        sp, to = num(g.get("spread")), num(g.get("total"))
        for mk, lab, l_a, l_b, pa, pb in (("ml", "Moneyline", A, H, "ml_a", "ml_h"),
                                          ("pl", f"Puck line", f"{A} {nb.sgn(sp)}" if sp is not None else A,
                                           f"{H} {nb.sgn(-sp)}" if sp is not None else H, "spread_apx", "spread_hpx"),
                                          ("to", f"Total {to:g}" if to is not None else "Total", "Over", "Under", "over_px", "under_px")):
            if mk not in v:
                continue
            fa, fb = v[mk]
            ea, eb = ed.get(mk, (None, None))
            w = G.get("trust", {}).get("ml", (0, 0))[0] if mk != "to" else 0.0
            da, db = dec(g.get(pa)), dec(g.get(pb))
            q = fairprice.pulled(fa, da, db, w)
            xa, xb = (fairprice.adj_text(q[0] * da - 1), fairprice.adj_text(q[1] * db - 1)) if q else ("–", "–")
            rows_t.append(f"<tr><td class='l'><b>{E(lab)}</b></td><td></td><td></td><td></td><td></td></tr>"
                          f"<tr><td class='l'>{E(l_a)}</td><td>{1 / fa:.2f}</td><td>{dtxt(g.get(pa))}</td>{ecell(ea)}<td>{xa}</td></tr>"
                          f"<tr><td class='l'>{E(l_b)}</td><td>{1 / fb:.2f}</td><td>{dtxt(g.get(pb))}</td>{ecell(eb)}<td>{xb}</td></tr>")
        o.append("<table class='mt'><tr><th class='l'></th><th>Fair</th><th>Book</th><th>Edge</th><th>Adj. edge</th></tr>" + "".join(rows_t) + "</table>")
        w, n = G.get("trust", {}).get("ml", (0, 0))
        o.append(f"<p class='note'>Adj. edge: what is left after pulling our number toward the market. In {n:,} past games, the record has proved {100 * w:.0f}% of our disagreement with the "
                 "winner price real. Puck lines use the same share, and totals count as 0% because they didn't beat the market in our test.</p>")
        o.append(check_first(g, A, H, ed, inj, pl, G))
    else:
        o.append("<p class='note'>Our model has no number for this game yet.</p>")
    o.append(goalie_line(g, A, H))
    o.append(injury_block(g, A, H, inj, pl))
    lp = last_pcts(rows)
    if g.get("ml_a"):
        o.append(f"<h4>Moneyline<span>{E(A)} {dtxt(g['ml_a'])} / {E(H)} {dtxt(g['ml_h'])}</span></h4>")
        o.append(f"<div class='b'><span></span><i><span>{E(A)}</span><span></span><em>{E(H)}</em></i></div>"
                 + nb.bar("Bets", lp["mb"], A, H) + nb.bar("Money", lp["mm"], A, H))
    if num(g.get("spread")) is not None:
        os_ = num(g.get("open_spread"))
        o.append(f"<h4>Puck line: {E(A)} {nb.sgn(num(g['spread']))}<span>{'opened ' + nb.sgn(os_) + ' · ' if os_ is not None else ''}{dtxt(g.get('spread_apx'))} / {dtxt(g.get('spread_hpx'))}</span></h4>")
        o.append(nb.bar("Bets", lp["sb"], A, H) + nb.bar("Money", lp["sm"], A, H))
    if num(g.get("total")) is not None:
        ot = num(g.get("open_total"))
        o.append(f"<h4>Total: {num(g['total']):g}<span>{f'opened {ot:g} · ' if ot is not None else ''}{dtxt(g.get('over_px'))} / {dtxt(g.get('under_px'))}</span></h4>")
        o.append("<div class='b'><span></span><i><span>Over</span><span></span><em>Under</em></i></div>" + nb.bar("Bets", lp["tb"], "", "") + nb.bar("Money", lp["tm"], "", ""))
    first = rows[0] if rows else None
    if first:
        ch = []
        for c, lab in (("ml_a", f"{A} ML"), ("ml_h", f"{H} ML"), ("spread_apx", f"{A} puck line"), ("total", "Total"), ("over_px", "Over price")):
            if first.get(c) and g.get(c) and first[c] != g[c]:
                ch.append(f"{lab} {dtxt(first[c]) if c != 'total' else first[c]} → {dtxt(g[c]) if c != 'total' else g[c]}")
        if ch:
            o.append(f"<p class='note'>Since first seen: {E(' · '.join(ch))}</p>")
    o.append(timeline(g, rows, A, H, injlog, glog, pl))
    o.append("<details><summary>Line and money charts</summary>" + nb.splitchart.KEY
             + nb.splitchart.block(f"Moneyline ({A} price)", rows, "ml_a", "mb", "mm", A, H, "price", g.get("last_seen"))
             + nb.splitchart.block(f"Puck line ({A} {nb.sgn(num(g['spread']))} price)" if num(g.get("spread")) is not None else "Puck line",
                                   [r if num(r.get("spread")) == num(g.get("spread")) else {**r, "spread_apx": ""} for r in rows], "spread_apx", "sb", "sm", A, H, "price", g.get("last_seen"))
             + nb.splitchart.block("Total", rows, "total", "tb", "tm", "Over", "Under", "total", g.get("last_seen")) + "</details></div>")
    return "".join(o)


def results_html(G, P, games=None):
    hdr = "<tr><th class='l'></th><th>W-L</th><th>Win</th><th>Need</th><th>Units</th></tr>"
    names = {"ml": "Moneyline", "pl": "Puck line", "to": "Total"}
    t = ""
    for mk in ("ml", "pl", "to"):
        t += f"<tr><td class='l'><b>{names[mk]}</b></td>{G['model_all'][mk].cells()}</tr>"
        for b, _, _ in EDGE_BANDS:
            t += f"<tr><td class='l'>&nbsp;&nbsp;edge {b}</td>{G['model'][(mk, b)].cells()}</tr>"
    w, l, u = PAST_ALL
    o = [f"<div class='card' id='picks'><h3>Our model's picks: results<span>{G['n']} graded games</span></h3>"
         "<p class='note'>Every game where our fair price beat the book's closing price, on the side with the bigger edge, "
         "graded at the closing price. Need = win rate needed to break even at those prices.</p>"
         f"<table>{hdr}{t}</table><p class='note'>Before live tracking, the same moneyline rule went {w}-{l}, {u:+.1f} units, over 1,855 past games at prices saved before puck drop.</p>{recent_picks(games or {}, P)}</div>"]
    o.append(second_record(games or {}, P))
    t = ""
    for mk in ("ml", "pl", "to"):
        t += f"<tr><td class='l'><b>{names[mk]}</b></td><td></td><td></td><td></td><td></td></tr>"
        for who, lab in (("money", "60%+ of the money"), ("bets", "60%+ of the bets"), ("gap", "money 10+ pts above bets")):
            t += f"<tr><td class='l'>&nbsp;&nbsp;{lab}</td>{G['money'][(mk, who)].cells()}</tr>"
    o.append(f"<div class='card'><h3>Following the splits</h3><p class='note'>The side the public money or bets were on just before puck drop, graded at the closing price.</p><table>{hdr}{t}</table></div>")
    t = "".join(f"<tr><td class='l'><b>{c}</b> {E(nm_)}</td>{G['systems'][c].cells()}</tr>" for c, nm_ in SYSTEMS)
    o.append(f"<div class='card'><h3>Systems</h3><p class='note'>Graded at the closing price from the day tracking began. Puck lines graded on the final score including overtime; a shootout win counts as one goal.</p><table>{hdr}{t}</table></div>")
    if P:
        tm, tb = P["test"]["model"], P["test"]["baseline"]
        rows = "".join(f"<tr><td class='l'>{lab}</td><td>{tm[k]['logloss']:.4f}</td><td>{tb[k]['logloss']:.4f}</td></tr>"
                       for k, lab in (("ml", "Moneyline (home win)"), ("pl_home", "Home -1.5"), ("pl_away", "Away -1.5"),
                                      ("o55", "Over 5.5"), ("o65", "Over 6.5")))
        p = P["params"]
        cal = "".join(f"<tr><td class='l'>{100 * c['lo']:.0f}–{100 * c['hi']:.0f}%</td><td>{c['n']}</td><td>{100 * c['pred']:.1f}%</td><td>{100 * c['obs']:.1f}%</td></tr>"
                      for c in tm.get("ml_calibration", []))
        o.append(f"<div class='card'><h3>Model backtest<span>{E(P['tested_on'])}</span></h3>"
                 f"<p class='note'>Fitted on {E(P['fitted_on'])}, tested on {E(P['tested_on'])} ({P['games']['test']} games the fit never saw), "
                 "each game using only earlier results. Log loss: lower is better; the baseline gives every game the league-average home and away scoring. "
                 "There were no saved book lines for past seasons, so the real test is the record above.</p>"
                 f"<table><tr><th class='l'>Log loss</th><th>Model</th><th>Baseline</th></tr>{rows}</table>"
                 f"<table><tr><th class='l'>Model home win %</th><th>Games</th><th>Predicted</th><th>Actual</th></tr>{cal}</table>"
                 f"<p class='note'>Settings: xG weight {p['wx']:g} (rest regulation goals), shrinkage {p['k']} games, last-season carry-over {p['c']:g}, "
                 f"recent form (last 10 games, sized on both seasons), back-to-back ×{p['b2b_s']:g} scoring / ×{p['b2b_c']:g} allowed, tie boost {p['rho']:g}, one-goal leads made two by an empty net {100 * p['e']:.0f}%.</p></div>")
    return "".join(o)


def build(now, games, log, P, note, inj=(), injlog=(), glog=(), pl=None):
    pl = pl or {}
    by = {}
    for r in log:
        by.setdefault(r["game"], []).append(r)
    G = grade(games, by, P)
    G["trust"] = fairprice.nhl_trust(games.values())
    up = sorted((g for g in games.values() if nb.parse_time(g.get("tip_et")) and nb.parse_time(g["tip_et"]) > now - timedelta(hours=3)
                 and g.get("away_final") in (None, "")), key=lambda g: g["tip_et"])
    sys_lines = []
    for g in up:
        s = systems_for(g)
        if s:
            A, H = g.get("away_code") or g["away"], g.get("home_code") or g["home"]
            bets = []
            for c, mk, side in s:
                team = A if side == "a" else H
                bets.append(f"{c} {team} {'ML' if mk == 'ml' else 'puck line ' + nb.sgn(num(g['spread']) if side == 'a' else -num(g['spread']))} {dtxt(g.get({'ml': ('ml_a', 'ml_h'), 'pl': ('spread_apx', 'spread_hpx')}[mk][0 if side == 'a' else 1]))}")
            sys_lines.append(f"<p class='sl'><a href='#{E(g['game'])}'>{E(A)} @ {E(H)}</a> · {E(' · '.join(bets))}</p>")
    key = "".join(f"<tr><td class='l'><b>{c}</b> {E(n)}</td>{G['systems'][c].cells()}</tr>" for c, n in SYSTEMS)
    sysbox = (f"<div class='card'><h3>Systems today</h3>{''.join(sys_lines) or '<p class=note>No games fit a system right now.</p>'}"
              f"<details><summary>Key and records</summary><table><tr><th class='l'></th><th>W-L</th><th>Win</th><th>Need</th><th>Units</th></tr>{key}</table></details></div>")
    days, cards = {}, []
    for g in up:
        days.setdefault(g["date"], []).append(g)
    for d, L in days.items():
        cards.append(f"<h2 class='day'>{datetime.strptime(d, '%Y-%m-%d').strftime('%A %b %-d')}</h2>")
        cards.extend(card(g, by.get(g["game"], []), P, G, inj, injlog, glog, pl) for g in L)
    warn = "".join(f"<p class='t'>{E(n)}</p>" for n in note if n.startswith(("ScoresAndOdds", "Game model", "Error")))
    page = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>NHL tracker</title><style>{CSS}</style></head><body data-ts='{int(now.timestamp())}'><main>{nav.tabs('nhl')}"
            "<div class='sub2'><a class='on' href='nhl.html'>Games</a><a href='nhl1p.html'>1st period</a></div>"
            f"<h1>NHL</h1><p class='sub'>Updated {t12(now)} · prices in decimal · edge = our fair chance × book price − 1 · shot-quality data from <a href='https://moneypuck.com'>MoneyPuck.com</a></p>{warn}{sysbox}"
            + ("".join(cards) or "<p class='note'>No games posted yet.</p>")
            + "<h2 class='day'>Records</h2>" + picks_today(up, P) + results_html(G, P, games) + "</main></body></html>")
    os.makedirs("docs", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)


def main(now=None):
    now = now or datetime.now(ET)
    games = {g["game"]: g for g in nb.read(GAMES)}
    log = nb.read(LOG)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    note = []
    try:
        collect(now, games, log, note, state)
    except Exception as e:
        note.append(f"Error collecting: {str(e)[:160]}")
    try:
        link_results(games)
    except Exception as e:
        note.append(f"Error linking results: {str(e)[:160]}")
    glog, injlog = nb.read(GLOG), nb.read(INJLOG)
    inj = nb.read(INJ)
    try:
        starters(now, games, glog, note)
    except Exception as e:
        note.append(f"Error reading starting goalies: {str(e)[:120]}")
    try:
        inj = injuries(now, inj, injlog, note)
    except Exception as e:
        note.append(f"Error reading injuries: {str(e)[:120]}")
    try:
        pl = players(now, state, note)
    except Exception as e:
        pl = {}
        note.append(f"Error reading players: {str(e)[:120]}")
    P = None
    try:
        P = project(now, games, note)
    except Exception as e:
        note.append(f"Error in game model: {str(e)[:160]}")
    try:
        second_opinion(now, games, state, note)
    except Exception as e:
        note.append(f"Error reading NHL Daily Analytics: {str(e)[:120]}")
    try:
        early_lines(now, games, P, note)
    except Exception as e:
        note.append(f"Error in early lines: {type(e).__name__} {str(e)[:120]}")
    try:
        first_period(now, games, note)
    except Exception as e:
        note.append(f"Error in first period: {type(e).__name__} {str(e)[:120]}")
    try:
        regulation_prices(now, games, note)
    except Exception as e:
        note.append(f"Error reading regulation prices: {type(e).__name__} {str(e)[:120]}")
    nb.write(GAMES, GF, sorted(games.values(), key=lambda g: (g.get("tip_et", ""), g["game"])))
    nb.write(LOG, LF, log)
    nb.write(GLOG, GLF, glog)
    nb.write(INJLOG, INJLF, injlog)
    nb.write(INJ, INJF, inj)
    state.update(run=now.strftime("%Y-%m-%d %H:%M"), note=note)
    json.dump(state, open(STATE, "w"), indent=1)
    build(now, games, log, P, note, inj, injlog, glog, pl)
    print("\n".join(note))


if __name__ == "__main__":
    main()
