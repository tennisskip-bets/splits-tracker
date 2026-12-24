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
import combos_report
import fullseason
import ml_report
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
    w_, l_, _ = tally(oc)
    be_td = f"<td>{a - 52.4:+.1f}</td><td>{w_ * 0.909 - l_:+.1f}</td>" if a is not None else "<td></td><td></td>"
    return f"<tr class='{cls}'><td class='l'>{text}</td>{cells(oc)}{exp_td}{diff_td}{be_td}{fcells}</tr>"


def head(first=False, first_col="Group"):
    h = (f"<tr><th class='l'>{first_col}</th><th>Games</th><th>Won</th><th>Lost</th><th>Push</th>"
         "<th>Win %</th><th>95% range</th><th>Expected</th><th>vs exp</th><th>vs 52.4%</th><th>Units @1.91</th>")
    if first:
        h += "<th>Games</th><th>Won</th><th>Lost</th><th>Push</th><th>Win %</th><th>95% range</th>"
    top = ""
    if first:
        top = ("<tr><th class='l'></th><th colspan='10'>Vs closing line</th><th colspan='6'>Vs first line seen</th></tr>")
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
    return body or "<tr><td class='l' colspan='11'>No graded games yet</td></tr>"


def seg_section(m, title, recs, basewin):
    """One collapsible block per market: every card tag split into its fixed slices (see tags.seg_dims)."""
    body, cells_n, cells_edge = "", 0, 0
    for code in tg.CARD_CODES:
        for d in tg.DIRS[m]:
            items = [r for r in recs[m] if r["code"] == code and r["dir"] == d]
            dims = tg.seg_dims(code, m)
            if not items or not dims:
                continue
            w, l, _ = tally([r["oc"] for r in items])
            rows = (f"<tr class='bh'><td class='l'>All {label(code)} · {d}</td><td>{w + l}</td><td>{w}-{l}</td>"
                    f"<td>{100 * w / (w + l):.1f}%</td>" if w + l else "")
            if w + l:
                wf, lf, _ = tally([r["of"] for r in items])
                rows += (f"<td>{wf}-{lf}</td><td>{100 * wf / (wf + lf):.1f}%</td><td>{sample(w + l)}</td></tr>"
                         if wf + lf else "<td></td><td></td><td></td></tr>")
            for dim, labels in dims:
                rows += f"<tr><td class='l' colspan='7'><i>{html.escape(tg.dim_text(dim))}</i></td></tr>"
                for lab in labels:
                    sub = [r for r in items if r["seg"].get(dim) == lab]
                    ws, ls_, _ = tally([r["oc"] for r in sub])
                    n = ws + ls_
                    if not n:
                        rows += f"<tr><td class='l'>&nbsp;&nbsp;{html.escape(tg.lab_text(lab))}</td><td>0</td><td>-</td><td>-</td><td></td><td></td><td></td></tr>"
                        continue
                    wf, lf, _ = tally([r["of"] for r in sub])
                    lo, hi = wilson(ws, n)
                    if n >= 10:
                        cells_n += 1
                        cells_edge += 1 if (lo > 0.524 or hi < 0.476) else 0
                    rows += (f"<tr><td class='l'>&nbsp;&nbsp;{html.escape(tg.lab_text(lab))}</td><td>{n}</td><td>{ws}-{ls_}</td>"
                             f"<td>{100 * ws / n:.1f}%</td><td>{wf}-{lf}</td>"
                             f"<td>{(100 * wf / (wf + lf)):.1f}%</td><td>{sample(n)}</td></tr>"
                             if wf + lf else
                             f"<tr><td class='l'>&nbsp;&nbsp;{html.escape(tg.lab_text(lab))}</td><td>{n}</td><td>{ws}-{ls_}</td>"
                             f"<td>{100 * ws / n:.1f}%</td><td></td><td></td><td>{sample(n)}</td></tr>")
            body += (f"<div class='tw'><table><tr><th class='l'>Slice</th><th>Games</th><th>vs close</th><th>Win %</th>"
                     f"<th>vs first</th><th>Win %</th><th>Sample</th></tr>{rows}</table></div>")
    if not body:
        body = "<p class='sub'>Nothing graded yet.</p>"
    luck = (f"<p class='note'><b>Luck check:</b> {cells_n} slices here have 10+ graded games, and {cells_edge} of them have "
            f"a 95% range fully above 52.4% or below 47.6%. With that many slices, about {cells_n * 0.05:.1f} would look "
            "that way by luck alone, so a slice only means something if it keeps holding on new games.</p>")
    return (f"<details class='sec'><summary class='big'>{title}: slices of each tag</summary>"
            "<p class='sub'>Each card tag split by fixed slices (size of the move or gap, how much money, agreement "
            "between the models, timing). The same slices show under each chip on the game cards, with the current "
            "game's slice in bold. Graded the same way as the chips: the side the tag points to against the close "
            "(and against the first line seen).</p>" + body + luck + "</details>")


def main():
    rows = bp.read_rows()
    for r in rows:
        r["t"] = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=bp.ET)
        for k in ("bets_a", "bets_b", "money_a", "money_b"):
            r[k] = bp.pct(r[k])
    tips, results, teams = bp.read_tips(), read_results(), bp.read_teams()
    projs = bp.read_projections()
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
            c = tg.classify(market, bp.prep(mk[market]), tip, projs.get(slug))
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
                                     "oc": oc, "of": of, "key": t["key"], "seg": t.get("seg", {}), "slug": slug})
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
            for kk in (r["key"], f'{r["key"]}|{r["rel"]}') + tuple(f'{r["key"]}|s|{d}|{lab}' for d, lab in r["seg"].items()):
                s = stats.setdefault(kk, [0, 0, 0])
                s[{"win": 0, "loss": 1, "push": 2}[r["oc"]]] += 1
                sf = stats.setdefault(kk + "|F", [0, 0, 0])      # same games graded vs the first line seen
                sf[{"win": 0, "loss": 1, "push": 2}[r["of"]]] += 1
        for d in tg.DIRS[m]:
            s = [0, 0, 0]
            for dd, o in base[m]:
                if dd == d:
                    s[{"win": 0, "loss": 1, "push": 2}[o]] += 1
            stats[f"{m}|base|-|{d}"] = s
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump({"updated": bp.stamp(bp.NOW), "stats": stats}, open(STATS_OUT, "w"))

    # ---- legend
    def legend_rows(codes):
        return "".join(f"<tr><td class='l'>{tg.TAGS[c][1]} <b>{tg.TAGS[c][2]}</b></td>"
                       f"<td class='l'>{html.escape(tg.TAGS[c][3])}</td></tr>" for c in codes)
    legend_html = ("<details class='sec'><summary class='big'>Tag legend</summary>"
                   "<p class='sub'>Card tags (shown on the game cards):</p>"
                   f"<div class='tw'><table>{legend_rows(tg.CARD_CODES)}</table></div>"
                   "<p class='sub'>Detail tags (kept here for auditing, not shown on cards):</p>"
                   f"<div class='tw'><table>{legend_rows(tg.DETAIL_CODES)}</table></div>"
                   "<p class='note'>Each tag points to a side. Spread tags also say whether that side is the "
                   "favorite or underdog at the close; total tags say Over or Under.</p></details>")

    # ---- summary
    srows = ""
    for group_title, codes in (("Card tags", tg.CARD_CODES), ("Detail tags (not shown on cards)", tg.DETAIL_CODES)):
        part = ""
        for m, title in (("spread", "Spread"), ("total", "Total")):
            for code in codes:
                items = [(r["dir"], r["oc"], r["of"]) for r in recs[m] if r["code"] == code]
                if not items:
                    continue
                w, l, _ = tally([x[1] for x in items])
                part += row(f"{title} · {label(code)}", items, basewin[m]).replace(
                    "</tr>", f"<td>{sample(w + l)}</td></tr>")
        if part:
            srows += f"<tr class='bh'><td class='l' colspan='12'><b>{group_title}</b></td></tr>" + part
    summary_html = (
        "<h2>Summary</h2><p class='sub'>One row per tag, directions combined. <b>Expected</b> is the win % you would "
        "get by taking the same favorite/underdog or Over/Under sides at random games, so <b>vs exp</b> shows what the "
        "tag adds beyond that tilt. Sample: small is under 30 graded games, growing is 30-99, ok is 100+.</p>"
        "<div class='tw'><table>" + head().replace("</tr>", "<th>Sample</th></tr>", 1) +
        (srows or "<tr><td class='l' colspan='12'>Nothing graded yet</td></tr>") + "</table></div>")

    # ---- detail sections
    sections = ""
    for m, title in (("spread", "Spread"), ("total", "Total")):
        allrows = ""
        for code in [c for c in tg.ORDER if tg.TAGS[c][0] in ("move", "fast", "flip")]:
            items = [(r["dir"], r["oc"], r["of"]) for r in recs[m] if r["code"] == code]
            if items:
                allrows += row(label(code), items, basewin[m], first=True)
        move_codes = [c for c in tg.ORDER if tg.TAGS[c][0] in ("move", "fast", "flip")]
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
            + (rb or "<tr><td class='l' colspan='11'>No graded games yet</td></tr>") + "</table></div></details>")

    swing_html = ""
    for m, title in (("spread", "Spread"), ("total", "Total")):
        sc_ = [c for c in tg.ORDER if tg.TAGS[c][0] == "swing"]
        swing_html += (
            f"<details class='sec'><summary class='big'>{title}: money swings, line flat</summary>"
            f"<p class='sub'>Graded: the side the money moved toward, against the closing line. A swing is a {tg.SWING_MIN}+ "
            f"point change in one side's share of the money between any two pregame snapshots while the line stayed within "
            f"{tg.SWING_LINE:g} of the first line seen. Cutoffs were set before looking at results.</p>"
            f"<div class='tw'><table>{head()}{dir_blocks(m, recs, base, sc_, basewin)}</table></div></details>")
    model_html = ""
    for m, title in (("spread", "Spread"), ("total", "Total")):
        mc = [c for c in tg.ORDER if tg.TAGS[c][0] == "model"]
        model_html += (
            f"<details class='sec'><summary class='big'>{title}: model gaps</summary>"
            f"<p class='sub'>Graded: the side a model prefers when its projection is {tg.MODEL_GAP[m]:g}+ points from "
            "the closing line, using the projection saved before tip-off.</p>"
            f"<div class='tw'><table>{head()}{dir_blocks(m, recs, base, mc, basewin)}</table></div></details>")

    seg_html = seg_section('spread', 'Spread', recs, basewin) + seg_section('total', 'Total', recs, basewin)
    try:
        combos_html = combos_report.section(data, results, tips, projs, teams, outcome)
    except Exception as e:
        print("combinations section skipped:", repr(e)[:160])
        combos_html = ""
    try:
        ml_html = ml_report.section(data, results, tips)
    except Exception as e:                      # never let the moneyline section break the rest of the report
        print("moneyline section skipped:", e)
        ml_html = ""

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
    try:
        fs_html = fullseason.section()
    except Exception as e:
        print("full-season section skipped:", repr(e)[:160])
        fs_html = ""
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Results report</title><style>{bp.CSS}{EXTRA}</style></head><body><main>{__import__('nav').tabs('ncaab')}"
        "<h1>Results report</h1>"
        f'<p class="sub">{n_games} finished games graded · updated {bp.stamp(bp.NOW)} ET · '
        '<a href="ncaab.html">Back to games</a></p>' + warn + summary_html + legend_html + fs_html + sections +
        swing_html + model_html + seg_html + combos_html + ml_html + recent_html +
        '<p class="note">How to read this: only snapshots taken before tip-off are used. "Moved toward" is the '
        "side whose price got worse for bettors (the spread side getting fewer points, or the Over when the total "
        "rose). Grades use the closing line (our last pregame snapshot, up to 15 minutes before tip); line-move "
        "tables also show the first line we saw, which is not the true opening line. Pushes are excluded from Win %. "
        "At standard -110 pricing a side needs about 52.4% to break even. The 60% and 10-point cutoffs were set "
        "before looking at results. Groups are not independent: spread and total from the same game are both "
        "counted, and one game can carry several tags. With this many rows, a few will look good by luck; "
        "watch rows that stay good as the sample grows. Results describe the past, not a prediction. "
        "Information only, not betting advice.</p>"
        "</main><script>(function(){function go(){var h=location.hash.slice(1);if(!h)return;var e=document.getElementById(h);"
        "if(!e)return;if(e.tagName==='DETAILS')e.open=true;setTimeout(function(){e.scrollIntoView();},50);}"
        "go();window.addEventListener('hashchange',go);})();</script></body></html>")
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
