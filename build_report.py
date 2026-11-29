#!/usr/bin/env python3
"""Build docs/report.html: how line-move signals did against final scores.

Reads splits_log.csv, tip_times.csv and results.csv. For each game and market
(spread, total) it takes the pregame snapshots only, finds which side the line
moved toward, sorts the game into a group, and grades the side the line moved
toward against the closing line (the last pregame snapshot) and against the
first line we saw. Pushes are shown separately and left out of the win %.

Information only. A hit rate on a few games is noise, and -110 pricing means a
side needs to win about 52.4% just to break even.
"""
import csv
import html
import math
import os
from datetime import datetime

import build_page as bp

RESULTS = "results.csv"
OUT = "docs/report.html"
MIN_GAMES = 100  # below this per group, say so loudly
# Chosen before looking at any results, so they are not tuned to look good:
TOTAL_GAP = 4.0   # model total vs closing market total, in points
SPREAD_GAP = 3.0  # model spread vs closing market spread, in points

GROUPS = [
    ("reverse", "Reverse move",
     "Line moved toward a side while the other side held 60%+ of bets or money"),
    ("crowd", "Line moved with the crowd",
     "Line moved toward a side that held 60%+ of bets or money"),
    ("split", "Moved, no clear crowd",
     "Line moved, but neither side held 60% of bets or money"),
    ("nodata", "Moved, no percentages",
     "Line moved but the percentages were missing"),
]


def read_results():
    out = {}
    if not os.path.exists(RESULTS):
        return out
    for r in csv.DictReader(open(RESULTS, encoding="utf-8-sig")):
        try:
            out[r["slug"]] = {"away": r["away"], "home": r["home"],
                              "a": int(r["away_score"]), "h": int(r["home_score"])}
        except (KeyError, ValueError):
            pass
    return out


def outcome(market, res, line, toward_a):
    """Result for the side the line moved toward, against `line`."""
    if market == "spread":
        v = (res["a"] - res["h"]) + line          # >0 means away covers
    else:
        v = (res["a"] + res["h"]) - line          # >0 means Over
    if v == 0:
        return "push"
    a_wins = v > 0
    return "win" if a_wins == toward_a else "loss"


def signal(market, snaps, tip):
    """Group, direction and lines for one game-market, using pregame snapshots only."""
    pre = [s for s in snaps if tip is not None and s["t"] < tip]
    ls = [s for s in pre if s["line"] is not None]
    if len(ls) < 2:
        return None
    first, close = ls[0]["line"], ls[-1]["line"]
    delta = close - first
    if abs(delta) < bp.MOVE_MIN[market]:
        return {"group": None, "first": first, "close": close}
    toward_a = (delta < 0) if market == "spread" else (delta > 0)
    pp = [s for s in pre if s["gap"] is not None]
    if not pp:
        group = "nodata"
    else:
        lp = pp[-1]
        tb = lp["bets"] if toward_a else 100 - lp["bets"]
        tm = lp["money"] if toward_a else 100 - lp["money"]
        ob, om = 100 - tb, 100 - tm
        if ob >= bp.LEAN_MIN or om >= bp.LEAN_MIN:
            group = "reverse"
        elif tb >= bp.LEAN_MIN or tm >= bp.LEAN_MIN:
            group = "crowd"
        else:
            group = "split"
    return {"group": group, "toward_a": toward_a, "first": first, "close": close,
            "a": snaps[-1]["a"], "b": snaps[-1]["b"]}


def model_groups(data, tips, results, projs):
    """Grade the side a model prefers over the closing market line, per source."""
    out = {}
    for slug, mk in data.items():
        res, tip, pr = results.get(slug), tips.get(slug), projs.get(slug)
        if not res or tip is None or not pr:
            continue
        for market in ("total", "spread"):
            if market not in mk:
                continue
            pre = [x for x in bp.prep(mk[market]) if x["t"] < tip and x["line"] is not None]
            if not pre:
                continue
            close = pre[-1]["line"]
            for src, r in pr.items():
                v = bp.num(r.get("proj_total" if market == "total" else "spread_away"))
                if v is None:
                    continue
                gap = v - close
                if market == "total":
                    if abs(gap) < TOTAL_GAP:
                        continue
                    key = (market, src, "Model total 4+ above market (graded: Over)" if gap > 0
                           else "Model total 4+ below market (graded: Under)")
                    aligned_a = gap > 0
                else:
                    if abs(gap) < SPREAD_GAP:
                        continue
                    # model gives the away team more points than the market: it likes home more
                    key = (market, src, "Model likes home 3+ pts more than market (graded: home covers)" if gap > 0
                           else "Model likes away 3+ pts more than market (graded: away covers)")
                    aligned_a = gap < 0
                out.setdefault(key, []).append(outcome(market, res, close, aligned_a))
    return out


def direction(market, sig):
    """Which kind of move this was, for direction-matched comparisons."""
    if market == "total":
        return "Over side (total went up)" if sig["toward_a"] else "Under side (total went down)"
    line = sig["close"] if sig["toward_a"] else -sig["close"]   # line on the side moved toward
    if line < 0:
        return "Toward the favorite"
    if line > 0:
        return "Toward the underdog"
    return "Toward a pick'em (line 0)"


DIRS = {"spread": ["Toward the favorite", "Toward the underdog", "Toward a pick'em (line 0)"],
        "total": ["Over side (total went up)", "Under side (total went down)"]}


# Chosen before looking at any results:
MAJ = 60        # a side "holds the majority" at 60%+ of bets or of money
GAP_MIN = 10    # money % minus bets % on one side, in points
GAP_BIG = 20


def pregame_view(snaps, tip):
    """Last pregame percentages plus first and closing line, or None."""
    pre = [x for x in snaps if tip is not None and x["t"] < tip]
    ls = [x for x in pre if x["line"] is not None]
    pp = [x for x in pre if x["gap"] is not None]
    if not ls or not pp:
        return None
    return {"first": ls[0]["line"], "close": ls[-1]["line"], "bets_a": pp[-1]["bets"], "money_a": pp[-1]["money"]}


def majority_kind(v):
    ba, ma = v["bets_a"], v["money_a"]
    side = lambda x: True if x >= MAJ else (False if 100 - x >= MAJ else None)
    bs, ms = side(ba), side(ma)
    if bs is None and ms is None:
        return None, None
    if bs is not None and ms is not None:
        return ("same" if bs == ms else "opposite"), ms
    return ("money", ms) if ms is not None else ("bets", bs)


def collect_extra(market, res, snaps, tip, store):
    v = pregame_view(snaps, tip)
    if not v:
        return
    close = v["close"]
    for side_a in (True, False):   # every game, both sides: the direction baselines
        d = direction(market, {"toward_a": side_a, "close": close})
        store["base"].append((d, outcome(market, res, close, side_a)))
    kind, side_a = majority_kind(v)
    if kind:
        d = direction(market, {"toward_a": side_a, "close": close})
        delta = close - v["first"]
        if abs(delta) < bp.MOVE_MIN[market]:
            rel = "flat"
        else:
            toward_a = (delta < 0) if market == "spread" else (delta > 0)
            rel = "toward" if toward_a == side_a else "away"
        store["maj"].append((d, kind, rel, outcome(market, res, close, side_a)))
    ga = v["money_a"] - v["bets_a"]
    if abs(ga) >= GAP_MIN:
        side_a = ga > 0
        d = direction(market, {"toward_a": side_a, "close": close})
        store["gap"].append((d, "big" if abs(ga) >= GAP_BIG else "mid", outcome(market, res, close, side_a)))


def pct_win(items):
    w, l, _ = tally(items)
    return 100 * w / (w + l) if w + l else None


def diff_cell(items, base_items):
    a, b = pct_win(items), pct_win(base_items)
    return "<td>-</td>" if a is None or b is None else f"<td>{a - b:+.1f}</td>"


HEAD7 = ("<tr><th class='l'>Direction / group</th><th>Games</th><th>Won</th><th>Lost</th><th>Push</th>"
         "<th>Win %</th><th>95% range</th><th>vs base</th></tr>")


def side_table(market, title, sub, base, groups):
    """groups: [(label, [(dir, outcome)])]; one block per direction with its own baseline."""
    body = ""
    for d in DIRS[market]:
        b = [o for dd, o in base if dd == d]
        if not b:
            continue
        body += (f"<tr class='bh'><td class='l'><b>{d}: every game</b><br><small>Baseline for this side</small>"
                 f"</td>{cells(b)}<td></td></tr>")
        for label, items in groups:
            gi = [o for dd, o in items if dd == d]
            if gi:
                body += f"<tr><td class='l'>&nbsp;&nbsp;{label}</td>{cells(gi)}{diff_cell(gi, b)}</tr>"
    if not body:
        body = "<tr><td class='l' colspan='8'>No graded games yet</td></tr>"
    return (f"<h2>{title}</h2><p class='sub'>{sub}</p><div class='tw'><table>{HEAD7}{body}</table></div>")


def wilson(w, n, z=1.96):
    if n == 0:
        return None
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, c - h), min(1, c + h)


def tally(items):
    w = sum(1 for x in items if x == "win")
    l = sum(1 for x in items if x == "loss")
    p = sum(1 for x in items if x == "push")
    return w, l, p


def cells(items):
    w, l, p = tally(items)
    n = w + l
    if n == 0:
        return f"<td>{len(items)}</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td>"
    lo, hi = wilson(w, n)
    return (f"<td>{len(items)}</td><td>{w}</td><td>{l}</td><td>{p}</td>"
            f"<td>{100 * w / n:.1f}%</td><td>{100 * lo:.0f}-{100 * hi:.0f}%</td>")


def main():
    rows = bp.read_rows()
    for r in rows:
        r["t"] = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=bp.ET)
        for k in ("bets_a", "bets_b", "money_a", "money_b"):
            r[k] = bp.pct(r[k])
    tips, results = bp.read_tips(), read_results()
    data = {}
    for r in rows:
        data.setdefault(r["slug"], {}).setdefault(r["market"], []).append(r)

    graded = {m: {g[0]: {"close": [], "first": []} for g in GROUPS} for m in ("spread", "total")}
    base = {m: {"close": []} for m in ("spread", "total")}
    moves = {"spread": [], "total": []}   # (direction, group, vs close, vs first)
    extra = {m: {"base": [], "maj": [], "gap": []} for m in ("spread", "total")}
    detail, n_games = [], 0
    for slug, mk in data.items():
        res, tip = results.get(slug), tips.get(slug)
        if not res or tip is None:
            continue
        n_games += 1
        for market in ("spread", "total"):
            if market not in mk:
                continue
            snaps = bp.prep(mk[market])
            collect_extra(market, res, snaps, tip, extra[market])
            sig = signal(market, snaps, tip)
            if not sig:
                continue
            base[market]["close"].append(outcome(market, res, sig["close"], True))
            if not sig["group"]:
                continue
            oc = outcome(market, res, sig["close"], sig["toward_a"])
            of = outcome(market, res, sig["first"], sig["toward_a"])
            graded[market][sig["group"]]["close"].append(oc)
            graded[market][sig["group"]]["first"].append(of)
            moves[market].append((direction(market, sig), sig["group"], oc, of))
            if sig["group"] == "reverse":
                side = sig["a"] if sig["toward_a"] else sig["b"]
                detail.append((tip, bp.pretty(slug), market, side, sig["first"], sig["close"],
                               f"{res['away']} {res['a']}, {res['home']} {res['h']}", oc, of))

    projs = {}
    if os.path.exists(bp.PROJ):
        for r in csv.DictReader(open(bp.PROJ, encoding="utf-8-sig")):
            projs.setdefault(r["slug"], {})[r["source"]] = r
    mg = model_groups(data, tips, results, projs)
    mrows = ""
    for (market, src, name), items in sorted(mg.items()):
        mrows += (f"<tr><td class='l'><b>{bp.SRC_NAMES.get(src, src)}</b> · {market}<br><small>{name}</small></td>"
                  f"{cells(items)}</tr>")
    model_html = (
        "<h2>Model projections vs the market</h2><p class='sub'>Graded: the side a model prefers over the "
        "closing market line, using the projection saved before tip-off.</p>"
        + ("<div class='tw'><table><tr><th class='l'>Group</th><th>Games</th><th>Won</th><th>Lost</th>"
           f"<th>Push</th><th>Win %</th><th>95% range</th></tr>{mrows}</table></div>" if mrows else
           "<p class='note'>No graded games with a saved projection yet. Projections are saved before tip-off, "
           "so results start to appear the day after the first collector run that includes them.</p>"))
    parts = []
    for market, title in (("spread", "Spread"), ("total", "Total")):
        what = "side the line moved toward covered" if market == "spread" else "side the line moved toward hit (Over if the total went up)"
        body = ""
        for key, name, desc in GROUPS:
            g = graded[market][key]
            body += (f"<tr><td class='l'><b>{name}</b><br><small>{html.escape(desc)}</small></td>"
                     f"{cells(g['close'])}{cells(g['first'])}</tr>")
        b = base[market]["close"]
        # baseline: the away side (spread) or Over (total) against the closing line
        body += ("<tr><td class='l'><b>Baseline</b><br><small>"
                 f"{'Away team covers' if market == 'spread' else 'Over hits'}, every game with 2+ pregame snapshots"
                 f"</small></td>{cells(b)}<td colspan='6'></td></tr>")
        parts.append(
            f"<h2>{title}</h2><p class='sub'>Graded: {what}.</p><div class='tw'><table>"
            "<tr><th class='l' rowspan='2'>Group</th><th colspan='6'>Vs closing line</th>"
            "<th colspan='6'>Vs first line seen</th></tr>"
            + "<tr>" + "<th>Games</th><th>Won</th><th>Lost</th><th>Push</th><th>Win %</th><th>95% range</th>" * 2
            + f"</tr>{body}</table></div>")

    for market, title in (("spread", "Spread"), ("total", "Total")):
        body = ""
        for d in DIRS[market]:
            mv = [m for m in moves[market] if m[0] == d]
            base_c, base_f = [m[2] for m in mv], [m[3] for m in mv]
            if not mv:
                body += f"<tr><td class='l' colspan='14'><b>{d}</b>: no graded moves yet</td></tr>"
                continue
            body += (f"<tr class='bh'><td class='l'><b>{d}: all moves</b><br><small>Baseline for this direction</small>"
                     f"</td>{cells(base_c)}<td></td>{cells(base_f)}</tr>")
            for key, name, desc in GROUPS:
                gi = [m for m in mv if m[1] == key]
                if not gi:
                    continue
                gc, gf = [m[2] for m in gi], [m[3] for m in gi]
                body += (f"<tr><td class='l'>&nbsp;&nbsp;{name}</td>{cells(gc)}{diff_cell(gc, base_c)}{cells(gf)}</tr>")
        parts.append(
            f"<h2>{title}: by direction</h2><p class='sub'>Each group is compared with all moves in the "
            "same direction, so a favorite-side or Over-side tilt is not mistaken for a reverse-move effect. "
            "The last column of the closing-line block is the group's win % minus that baseline, in points.</p>"
            "<div class='tw'><table><tr><th class='l' rowspan='2'>Direction / group</th>"
            "<th colspan='7'>Vs closing line</th><th colspan='6'>Vs first line seen</th></tr><tr>"
            "<th>Games</th><th>Won</th><th>Lost</th><th>Push</th><th>Win %</th><th>95% range</th><th>vs base</th>"
            "<th>Games</th><th>Won</th><th>Lost</th><th>Push</th><th>Win %</th><th>95% range</th></tr>"
            f"{body}</table></div>")

    KINDS = [("money", "Money majority only"), ("bets", "Bets majority only"),
             ("same", "Money and bets majority on the same side"),
             ("opposite", "Money and bets majority on opposite sides (graded: the money side)")]
    RELS = [("toward", "Line moved toward the majority side"), ("away", "Line moved away from it"),
            ("flat", "Line did not move enough to flag")]
    for market, title in (("spread", "Spread"), ("total", "Total")):
        ex = extra[market]
        parts.append(side_table(
            market, f"{title}: the side holding the majority",
            f"Graded: the side with {MAJ}%+ of the money or of the bets at the last pregame snapshot, against the "
            "closing line, whether or not the line moved. Each side is compared with every game on that side.",
            ex["base"], [(label, [(d, o) for d, k, r, o in ex["maj"] if k == key]) for key, label in KINDS]))
        allm = [o for d, k, r, o in ex["maj"]]
        rb = ""
        for key, label in RELS:
            gi = [o for d, k, r, o in ex["maj"] if r == key]
            if gi:
                rb += f"<tr><td class='l'>{label}</td>{cells(gi)}{diff_cell(gi, allm)}</tr>"
        parts.append(
            f"<h3>{title}: majority side, by what the line did</h3><div class='tw'><table>"
            f"{HEAD7.replace('Direction / group', 'Group')}"
            f"<tr class='bh'><td class='l'><b>Every majority side</b></td>{cells(allm)}<td></td></tr>"
            f"{rb or '<tr><td class=l colspan=8>No graded games yet</td></tr>'}</table></div>")
        parts.append(side_table(
            market, f"{title}: money outweighs bets",
            f"Graded: the side where money % is {GAP_MIN}+ points above bets %, at the last pregame snapshot, "
            "against the closing line. No majority needed.",
            ex["base"], [(f"Gap {GAP_MIN}-{GAP_BIG - 1} points", [(d, o) for d, g, o in ex["gap"] if g == "mid"]),
                         (f"Gap {GAP_BIG}+ points", [(d, o) for d, g, o in ex["gap"] if g == "big"])]))

    detail.sort(key=lambda x: x[0], reverse=True)
    drows = "".join(
        f"<tr><td class='l'>{html.escape(n)}<br><small>{m} · toward {html.escape(s)} · "
        f"{bp.fmt_line(m, f)} to {bp.fmt_line(m, c)}</small></td><td>{html.escape(sc)}</td>"
        f"<td>{oc}</td><td>{of}</td></tr>" for _, n, m, s, f, c, sc, oc, of in detail[:40])
    small = max((len(graded[m]["reverse"]["close"]) for m in graded), default=0) < MIN_GAMES
    warn = (f"<div class='warn'>Only {n_games} finished games have been graded so far, and the reverse-move "
            f"groups are well under {MIN_GAMES} games. Treat every percentage below as noise until the "
            "samples are much larger. The 95% range shows how wide the uncertainty still is.</div>"
            if small else "")
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Results report</title><style>{bp.CSS}{EXTRA}</style></head><body><main>"
        "<h1>Results report</h1>"
        f'<p class="sub">{n_games} finished games graded · updated {bp.stamp(bp.NOW)} ET · '
        '<a href="index.html">Back to games</a></p>' + warn + "".join(parts) + model_html +
        "<h2>Recent reverse moves</h2><div class='tw'><table><tr><th class='l'>Game</th><th>Final</th>"
        f"<th>Vs close</th><th>Vs first</th></tr>{drows or '<tr><td class=l colspan=4>None graded yet</td></tr>'}</table></div>"
        '<p class="note">How to read this: only snapshots taken before tip-off are used. "Moved toward" is the '
        "side whose price got worse for bettors (the spread side getting fewer points, or the Over when the total "
        "rose). Grades use the closing line (our last pregame snapshot, up to 15 minutes before tip) and the first "
        "line we saw, which is not the true opening line. The majority and gap tables use the closing line only. The 60% and 10-point cutoffs were set before looking at results. Pushes are excluded from Win %. At standard -110 pricing "
        "a side needs about 52.4% to break even. Groups are not independent: spread and total from the same game "
        "are both counted. Results here describe the past, not a prediction. Information only, not betting advice.</p>"
        "</main></body></html>")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(page)
    print(f"wrote {OUT}: {n_games} graded games, {len(detail)} reverse moves")


EXTRA = """
.tw{overflow-x:auto}table{border-collapse:collapse;font-size:12px;margin:6px 0 14px}
th,td{padding:5px 7px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
td.l,th.l{text-align:left;white-space:normal;min-width:150px}
tr.bh td{background:var(--line)}h3{font-size:14px;font-weight:500;margin:10px 0 2px}h2{font-size:16px;font-weight:500;margin:18px 0 2px}main{max-width:760px}
"""

if __name__ == "__main__":
    main()
