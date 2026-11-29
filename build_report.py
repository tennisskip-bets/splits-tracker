#!/usr/bin/env python3
"""Build docs/report.html and docs/tagstats.json: how the tags did against final scores.

Every tag (see tags.py) is the same one shown on the game cards. For each finished game
and market (spread, total) the pregame snapshots are tagged, and the side each tag points
to is graded against the closing line (the last pregame snapshot) and, for line moves,
against the first line seen. Pushes are shown separately and left out of the win %.

Information only. A hit rate on a few games is noise, and -110 pricing means a
side needs to win about 52.4% just to break even.
"""
import csv
import html
import json
import math
import os
from datetime import datetime

import build_page as bp
import tags as tg

RESULTS = "results.csv"
OUT = "docs/report.html"
STATS_OUT = "docs/tagstats.json"
MIN_GAMES = 100   # below this per group, say so loudly
SMALL = 30        # below this a row is marked "small"
# Chosen before looking at any results, so they are not tuned to look good:
TOTAL_GAP = 4.0   # model total vs closing market total, in points
SPREAD_GAP = 3.0  # model spread vs closing market spread, in points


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


def pct_win(items):
    w, l, _ = tally(items)
    return 100 * w / (w + l) if w + l else None


def sample(n):
    return "small" if n < SMALL else ("growing" if n < MIN_GAMES else "ok")


def label(code):
    return f"{tg.TAGS[code][1]} {tg.TAGS[code][2]}"


def expected(items, basewin):
    """Direction-matched expectation: the average baseline win % for the sides these games point to."""
    vals = [basewin[d] for d, oc, of in items if oc in ("win", "loss") and d in basewin]
    return sum(vals) / len(vals) if vals else None


def row(text, items, basewin, first=False, base=False, cls=""):
    oc = [x[1] for x in items]
    e = None if base else expected(items, basewin)
    a = pct_win(oc)
    exp_td = f"<td>{e:.1f}%</td>" if e is not None else "<td></td>"
    diff_td = f"<td>{a - e:+.1f}</td>" if e is not None and a is not None else "<td></td>"
    fcells = cells([x[2] for x in items]) if first else ""
    return f"<tr class='{cls}'><td class='l'>{text}</td>{cells(oc)}{exp_td}{diff_td}{fcells}</tr>"


def head(first=False, first_col="Group"):
    h = (f"<tr><th class='l'>{first_col}</th><th>Games</th><th>Won</th><th>Lost</th><th>Push</th>"
         "<th>Win %</th><th>95% range</th><th>Expected</th><th>vs exp</th>")
    if first:
        h += "<th>Games</th><th>Won</th><th>Lost</th><th>Push</th><th>Win %</th><th>95% range</th>"
    top = ""
    if first:
        top = ("<tr><th class='l'></th><th colspan='8'>Vs closing line</th><th colspan='6'>Vs first line seen</th></tr>")
    return f"{top}{h}</tr>"


def dir_blocks(market, recs, base, codes, basewin, first=False):
    """One block per direction: baseline row, then a row per tag code in that direction."""
    body = ""
    for d in tg.DIRS[market]:
        b = [(dd, o, o) for dd, o in base[market] if dd == d]
        if not b:
            continue
        body += row(f"<b>{d} side: every game</b><br><small>Baseline for this side</small>", b, basewin[market],
                    first=first, base=True, cls="bh")
        for code in codes:
            gi = [(r["dir"], r["oc"], r["of"]) for r in recs[market] if r["code"] == code and r["dir"] == d]
            if gi:
                body += row("&nbsp;&nbsp;" + label(code), gi, basewin[market], first=first)
    return body or "<tr><td class='l' colspan='9'>No graded games yet</td></tr>"


def main():
    rows = bp.read_rows()
    for r in rows:
        r["t"] = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=bp.ET)
        for k in ("bets_a", "bets_b", "money_a", "money_b"):
            r[k] = bp.pct(r[k])
    tips, results, teams = bp.read_tips(), read_results(), bp.read_teams()
    data = {}
    for r in rows:
        data.setdefault(r["slug"], {}).setdefault(r["market"], []).append(r)

    markets = ("spread", "total")
    recs = {m: [] for m in markets}      # one record per tag per finished game
    base = {m: [] for m in markets}      # (direction, outcome) for both sides of every game with percentages
    detail, n_games = [], 0
    for slug, mk in data.items():
        res, tip = results.get(slug), tips.get(slug)
        if not res or tip is None:
            continue
        n_games += 1
        for market in markets:
            if market not in mk:
                continue
            c = tg.classify(market, bp.prep(mk[market]), tip)
            if not c:
                continue
            if c["has_pct"]:
                for side_a in (True, False):
                    base[market].append((tg.side_dir(market, side_a, c["close"]),
                                         outcome(market, res, c["close"], side_a)))
            for t in c["tags"]:
                oc = outcome(market, res, c["close"], t["side_a"])
                of = outcome(market, res, c["first"], t["side_a"])
                recs[market].append({"code": t["code"], "kind": t["kind"], "dir": t["dir"], "rel": t["rel"],
                                     "oc": oc, "of": of, "key": t["key"]})
                if t["code"] == "reverse":
                    sign = 1 if t["side_a"] else -1
                    f_, c_ = c["first"] * (sign if market == "spread" else 1), c["close"] * (sign if market == "spread" else 1)
                    detail.append((tip, bp.game_title(slug, teams), market, t["team"], f_, c_,
                                   f"{res['away']} {res['a']}, {res['home']} {res['h']}", oc, of))

    basewin = {m: {} for m in markets}
    for m in markets:
        for d in tg.DIRS[m]:
            v = pct_win([o for dd, o in base[m] if dd == d])
            if v is not None:
                basewin[m][d] = v

    # ---- the file the game cards read, so a card can show how its tag has done so far
    stats = {}
    for m in markets:
        for r in recs[m]:
            s = stats.setdefault(r["key"], [0, 0, 0])
            s[{"win": 0, "loss": 1, "push": 2}[r["oc"]]] += 1
        for d in tg.DIRS[m]:
            s = [0, 0, 0]
            for dd, o in base[m]:
                if dd == d:
                    s[{"win": 0, "loss": 1, "push": 2}[o]] += 1
            stats[f"{m}|base|-|{d}"] = s
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump({"updated": bp.stamp(bp.NOW), "stats": stats}, open(STATS_OUT, "w"))

    # ---- legend
    legend = "".join(f"<tr><td class='l'>{tg.TAGS[c][1]} <b>{tg.TAGS[c][2]}</b></td>"
                     f"<td class='l'>{html.escape(tg.TAGS[c][3])}</td></tr>" for c in tg.ORDER)
    legend_html = ("<details class='sec'><summary class='big'>Tag legend (same icons as the game cards)</summary>"
                   f"<div class='tw'><table>{legend}</table></div>"
                   "<p class='note'>Each tag points to a side: the side the line moved toward, the side holding the "
                   "majority, or the side where money outweighs bets. Spread tags also say whether that side is the "
                   "favorite or underdog at the close; total tags say Over or Under.</p></details>")

    # ---- summary
    srows = ""
    for m, title in (("spread", "Spread"), ("total", "Total")):
        for code in tg.ORDER:
            items = [(r["dir"], r["oc"], r["of"]) for r in recs[m] if r["code"] == code]
            if not items:
                continue
            w, l, _ = tally([x[1] for x in items])
            srows += row(f"{title} · {label(code)}", items, basewin[m]).replace(
                "</tr>", f"<td>{sample(w + l)}</td></tr>")
    summary_html = (
        "<h2>Summary</h2><p class='sub'>One row per tag, directions combined. <b>Expected</b> is the win % you would "
        "get by taking the same favorite/underdog or Over/Under sides at random games, so <b>vs exp</b> shows what the "
        "tag adds beyond that tilt. Sample: small is under 30 graded games, growing is 30-99, ok is 100+.</p>"
        "<div class='tw'><table>" + head() .replace("</tr>", "<th>Sample</th></tr>", 1) +
        (srows or "<tr><td class='l' colspan='10'>Nothing graded yet</td></tr>") + "</table></div>")

    # ---- detail sections
    sections = ""
    for m, title in (("spread", "Spread"), ("total", "Total")):
        allrows = ""
        for code in [c for c in tg.ORDER if tg.TAGS[c][0] == "move"]:
            items = [(r["dir"], r["oc"], r["of"]) for r in recs[m] if r["code"] == code]
            if items:
                allrows += row(label(code), items, basewin[m], first=True)
        move_codes = [c for c in tg.ORDER if tg.TAGS[c][0] == "move"]
        sections += (
            f"<details class='sec'><summary class='big'>{title}: line moves</summary>"
            "<p class='sub'>Graded: the side the line moved toward. The first block pools directions; the blocks "
            "below split by favorite/underdog (spread) or Over/Under (total), each against every game on that side.</p>"
            f"<div class='tw'><table>{head(True)}<tr><td class='l' colspan='15'><b>All directions</b></td></tr>"
            f"{allrows or '<tr><td class=l colspan=15>No graded moves yet</td></tr>'}"
            f"{dir_blocks(m, recs, base, move_codes, basewin, first=True)}</table></div></details>")
        split_codes = [c for c in tg.ORDER if tg.TAGS[c][0] in ("maj", "gap")]
        majs = [r for r in recs[m] if r["kind"] == "maj"]
        allmaj = [(r["dir"], r["oc"], r["oc"]) for r in majs]
        rb = ""
        for key_, text in (("toward", "Line moved toward the majority side"), ("away", "Line moved away from it"),
                           ("flat", "Line did not move enough to flag")):
            gi = [(r["dir"], r["oc"], r["oc"]) for r in majs if r["rel"] == key_]
            if gi:
                rb += row(text, gi, basewin[m])
        sections += (
            f"<details class='sec'><summary class='big'>{title}: splits, with or without a move</summary>"
            f"<p class='sub'>Graded: the side holding the majority ({tg.MAJ}%+ of money or bets) or where money "
            f"outweighs bets ({tg.GAP_MIN}+ points), at the last pregame snapshot, against the closing line. "
            "A line move is not needed.</p>"
            f"<div class='tw'><table>{head()}{dir_blocks(m, recs, base, split_codes, basewin)}</table></div>"
            f"<h3>Majority side, by what the line did</h3><div class='tw'><table>{head()}"
            + row("<b>Every majority side</b>", allmaj, basewin[m], cls="bh")
            + (rb or "<tr><td class='l' colspan='9'>No graded games yet</td></tr>") + "</table></div></details>")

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
        "<details class='sec'><summary class='big'>Model projections vs the market</summary>"
        "<p class='sub'>Graded: the side a model prefers over the closing market line, using the projection saved "
        "before tip-off.</p>"
        + ("<div class='tw'><table><tr><th class='l'>Group</th><th>Games</th><th>Won</th><th>Lost</th>"
           f"<th>Push</th><th>Win %</th><th>95% range</th></tr>{mrows}</table></div>" if mrows else
           "<p class='note'>No graded games with a saved projection yet. Projections are saved before tip-off, "
           "so results start to appear the day after the first collector run that includes them.</p>")
        + "</details>")

    detail.sort(key=lambda x: x[0], reverse=True)
    drows = "".join(
        f"<tr><td class='l'>{html.escape(n)}<br><small>{m} · toward {html.escape(s)} · "
        f"{bp.fmt_line(m, f)} to {bp.fmt_line(m, c)}</small></td><td>{html.escape(sc)}</td>"
        f"<td>{oc}</td><td>{of}</td></tr>" for _, n, m, s, f, c, sc, oc, of in detail[:40])
    recent_html = (
        "<details class='sec'><summary class='big'>Recent reverse moves</summary><div class='tw'><table>"
        "<tr><th class='l'>Game</th><th>Final</th><th>Vs close</th><th>Vs first</th></tr>"
        f"{drows or '<tr><td class=l colspan=4>None graded yet</td></tr>'}</table></div></details>")

    small = max((sum(1 for r in recs[m] if r["code"] == "reverse") for m in markets), default=0) < MIN_GAMES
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
        '<a href="index.html">Back to games</a></p>' + warn + summary_html + legend_html + sections +
        model_html + recent_html +
        '<p class="note">How to read this: only snapshots taken before tip-off are used. "Moved toward" is the '
        "side whose price got worse for bettors (the spread side getting fewer points, or the Over when the total "
        "rose). Grades use the closing line (our last pregame snapshot, up to 15 minutes before tip); line-move "
        "tables also show the first line we saw, which is not the true opening line. Pushes are excluded from Win %. "
        "At standard -110 pricing a side needs about 52.4% to break even. The 60% and 10-point cutoffs were set "
        "before looking at results. Groups are not independent: spread and total from the same game are both "
        "counted, and one game can carry several tags. With this many rows, a few will look good by luck; "
        "watch rows that stay good as the sample grows. Results describe the past, not a prediction. "
        "Information only, not betting advice.</p>"
        "</main></body></html>")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(page)
    print(f"wrote {OUT}: {n_games} graded games, {len(detail)} reverse moves")


EXTRA = """
.tw{overflow-x:auto}table{border-collapse:collapse;font-size:12px;margin:6px 0 14px}
th,td{padding:5px 7px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
td.l,th.l{text-align:left;white-space:normal;min-width:150px}
tr.bh td{background:var(--line)}h3{font-size:14px;font-weight:500;margin:10px 0 2px}
h2{font-size:16px;font-weight:500;margin:18px 0 2px}main{max-width:760px}
details.sec{border-top:1px solid var(--line);margin-top:10px;padding-top:6px}
summary.big{font-size:16px;color:var(--text);padding:4px 0}
"""

if __name__ == "__main__":
    main()
