"""Both models on the same side: record overall, by the smaller of the two gaps, and by how far apart the models are.

Graded: the shared side against the closing line. Counts only, no recommendation. Bands were fixed before looking.
"""
import html
import json
import os

import tags as tg

STATS_OUT = "docs/modelpair.json"
SMALL = 30
GAP_BANDS = {"spread": (("0-0.9", 1), ("1-1.9", 2), ("2-2.9", 3), ("3-3.9", 4), ("4-4.9", 5), ("5+", None)),
             "total": (("0-1.9", 2), ("2-3.9", 4), ("4-4.9", 5), ("5+", None))}
DIST_BANDS = (("0-1.9", 2), ("2-3.9", 4), ("4-5.9", 6), ("6-8.9", 9), ("9+", None))
SIDES = {"spread": ("Favorite", "Underdog"), "total": ("Over", "Under")}


def _band(x, bands):
    for lab, up in bands:
        if up is None or x < up:
            return lab


def model_side(market, close, r):
    """(gap size, side_a, model number) for one model, or None."""
    if not r or close is None:
        return None
    v = tg._num(r.get("proj_total" if market == "total" else "spread_away"))
    if v is None:
        return None
    gap = v - close
    if gap == 0:
        return None
    return abs(gap), ((gap > 0) if market == "total" else (gap < 0)), v


def pair(market, c, proj):
    """None unless both models have a side and agree. Else dict with side label, smaller gap, distance, numbers."""
    if not c or not proj:
        return None
    mw, mh = model_side(market, c["close"], proj.get("warren")), model_side(market, c["close"], proj.get("haslam"))
    if not mw or not mh or mw[1] != mh[1]:
        return None
    side_a = mw[1]
    if market == "total":
        label = "Over" if side_a else "Under"
    else:
        if c["close"] == 0:
            return None
        dog_is_a = c["close"] > 0
        label = "Underdog" if side_a == dog_is_a else "Favorite"
    return {"label": label, "side_a": side_a, "small": min(mw[0], mh[0]), "dist": abs(mw[2] - mh[2]),
            "w": mw, "h": mh}


def trio(market, c, proj):
    """None unless WarrenNolan, Haslametrics and our model all like the same side. Else pair() plus ours and the closest gap."""
    p = pair(market, c, proj)
    mo = model_side(market, c["close"], proj.get("ours")) if p else None
    if not mo or mo[1] != p["side_a"]:
        return None
    return {**p, "o": mo, "small": min(p["small"], mo[0])}


def _graded(market, res, c, side_a):
    if market == "spread":
        margin = (res["a"] - res["h"]) if side_a else (res["h"] - res["a"])
        v = margin + (c["close"] if side_a else -c["close"])
    else:
        t = res["a"] + res["h"] - c["close"]
        v = t if side_a else -t
    return None if v == 0 else v > 0


def records(games, projs):
    out = {}
    for market, ck in (("spread", "cs"), ("total", "ct")):
        for g in games:
            c = g.get(ck)
            p = pair(market, c, projs.get(g["slug"]))
            if not p:
                continue
            cv = _graded(market, g["res"], c, p["side_a"])
            if cv is None:
                continue
            if market == "spread" and 1 <= p["w"][0] < 3 and 1 <= p["h"][0] < 3:
                r = out.setdefault(f"spread|{p['label']}|both12", [0, 0])
                r[0 if cv else 1] += 1
            q = trio(market, c, projs.get(g["slug"]))
            mo = model_side(market, c["close"], (projs.get(g["slug"]) or {}).get("ours"))
            extra = ([f"{market}|{p['label']}|all3", f"{market}|{p['label']}|gap3|{_band(q['small'], GAP_BANDS[market])}"] if q
                     else [f"{market}|{p['label']}|oursopp"] if mo else [])
            for k in (*extra, f"{market}|{p['label']}|all",
                      f"{market}|{p['label']}|gap|{_band(p['small'], GAP_BANDS[market])}",
                      f"{market}|{p['label']}|dist|{_band(p['dist'], DIST_BANDS)}"):
                r = out.setdefault(k, [0, 0])
                r[0 if cv else 1] += 1
    return out


def write_stats(stats):
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(stats, open(STATS_OUT, "w"))


def read_stats():
    try:
        return json.load(open(STATS_OUT, encoding="utf-8"))
    except Exception:
        return {}


def _rec(r):
    w, l = r
    n = w + l
    if not n:
        return "no graded games yet"
    return f"{w}-{l} ({100 * w / n:.0f}%)" + (" · small sample" if n < SMALL else "")


def _row(market, lab, kind, bands, cur, stats):
    bits = []
    for b, _ in bands:
        w, l = stats.get(f"{market}|{lab}|{kind}|{b}", [0, 0])
        txt = f"{b}: {w}-{l}" + (f" ({100 * w / (w + l):.0f}%)" if w + l else "") if w + l else f"{b}: none yet"
        bits.append(f"<b>{txt}</b>" if b == cur else txt)
    return " · ".join(bits)


def note(market, c, proj, stats):
    """HTML paragraph for a market block, or '' when the models are on different sides or one has no number."""
    p = pair(market, c, proj)
    if not p:
        return ""
    lab = p["label"]
    side_txt = lab if market == "total" else lab.lower() + " side"
    gb, db = _band(p["small"], GAP_BANDS[market]), _band(p["dist"], DIST_BANDS)
    near = "WarrenNolan" if p["w"][0] <= p["h"][0] else "Haslametrics"
    unit = "total" if market == "total" else "spread"
    first = (f"<b>Both models on the {html.escape(side_txt)}</b>: " + (
        f"WarrenNolan {p['w'][2]:g} ({p['w'][0]:.1f} from the line), Haslametrics {p['h'][2]:g} ({p['h'][0]:.1f} from the line)"
        if market == "total" else
        f"WarrenNolan {p['w'][0]:.1f} from the line, Haslametrics {p['h'][0]:.1f} from the line")
        + f", {p['dist']:.1f} points apart.")
    w, l = stats.get(f"{market}|{lab}|all", [0, 0])
    allr = f"{w}-{l} ({100 * w / (w + l):.0f}%)" if w + l else "no graded games yet"
    return ('<p class="sides">' + first + "<br>"
            f'<i>Record of the shared side against the closing {unit} (this game\'s group in bold):</i><br>'
            f"All past games with both on the {html.escape(side_txt)}: {allr}<br>"
            f"<i>Closer model's distance from the line</i> ({near}, {p['small']:.1f}) "
            + _row(market, lab, "gap", GAP_BANDS[market], gb, stats) + "<br>"
            f"<i>Distance between the two models' numbers</i> ({p['dist']:.1f}) "
            + _row(market, lab, "dist", DIST_BANDS, db, stats) + "</p>")


def _trow(label, r, bold=False):
    w, l = r
    n = w + l
    t = lambda x: f"<b>{x}</b>" if bold else x
    if not n:
        return f"<tr><td class='l'>{t(label)}</td><td colspan='3'>none yet</td></tr>"
    return f"<tr><td class='l'>{t(label)}</td><td>{t(n)}</td><td>{t(f'{w}-{l}')}</td><td>{t(f'{100 * w / n:.0f}%')}</td></tr>"


def explain(market, close, name, ms, names=None):
    """One plain sentence: the model's number, the book number, which team/side the model is on, and what the distance is measured against."""
    gap, side_a, v = ms
    if market == "total":
        return (f"{name} has {v:g} against the book's {close:g}: its side is the {'Over' if side_a else 'Under'}, "
                f"{gap:.1f} points from the book total.")
    a, b = (names or ("the away team", "the home team"))
    a, b = html.escape(str(a)), html.escape(str(b))
    team, line = (a, close) if side_a else (b, -close)
    role = "pick'em" if line == 0 else ("favorite" if line < 0 else "underdog")
    return (f"{name} has {a} {v:+g} against the book's {close:+g}: its side is {team} {line:+g} ({role}), "
            f"{gap:.1f} points from the book spread.")


def chip(market, c, proj, stats, names=None):
    """Tap-to-open chip for both models on the same side, or ''."""
    p = pair(market, c, proj)
    if not p:
        return ""
    lab = p["label"]
    side_txt = lab if market == "total" else lab.lower() + " side"
    gb, db = _band(p["small"], GAP_BANDS[market]), _band(p["dist"], DIST_BANDS)
    near = "WarrenNolan" if p["w"][0] <= p["h"][0] else "Haslametrics"
    unit = "total" if market == "total" else "spread"
    allr = stats.get(f"{market}|{lab}|all", [0, 0])
    n = allr[0] + allr[1]
    gr = stats.get(f"{market}|{lab}|gap|{gb}", [0, 0])
    gn = gr[0] + gr[1]
    head = (f"closer model {gb} from line: {gr[0]}-{gr[1]} ({100 * gr[0] / gn:.0f}%)" + (" \u00b7 small sample" if gn < SMALL else "")
            + f" \u00b7 all {allr[0]}-{allr[1]} ({100 * allr[0] / n:.0f}%)") if gn and n \
        else "no graded games yet"
    rows = _trow(f"All games with both on the {html.escape(side_txt)}", allr)
    if market == "spread":
        rows += _trow("Both models 1-2.9 from the line", stats.get(f"spread|{lab}|both12", [0, 0]),
                      1 <= p["w"][0] < 3 and 1 <= p["h"][0] < 3)
    rows += f"<tr><td class='l' colspan='4'><i>How far the closer model ({near}, {p['small']:.1f}) is from the line</i></td></tr>"
    for b, _ in GAP_BANDS[market]:
        rows += _trow("&nbsp;&nbsp;" + b, stats.get(f"{market}|{lab}|gap|{b}", [0, 0]), b == gb)
    rows += f"<tr><td class='l' colspan='4'><i>How far apart the two models' numbers are ({p['dist']:.1f})</i></td></tr>"
    for b, _ in DIST_BANDS:
        rows += _trow("&nbsp;&nbsp;" + b, stats.get(f"{market}|{lab}|dist|{b}", [0, 0]), b == db)
    nums = (explain(market, c["close"], "WarrenNolan", p["w"], names) + " " + explain(market, c["close"], "Haslametrics", p["h"], names)
            + f" The two models are {p['dist']:.1f} points apart")
    mo = model_side(market, c["close"], proj.get("ours"))
    if mo and mo[1] != p["side_a"]:
        rows += _trow("Our model on the opposite side (this game); record of the shared side", stats.get(f"{market}|{lab}|oursopp", [0, 0]), True)
    return trio_chip(market, c, proj, stats, names) + (f'<details class="tgd"><summary class="tg">\U0001F91D WarrenNolan + Haslametrics on the {html.escape(side_txt)}'
            f'<small> {head}</small></summary><div class="tgx"><p class="mln" style="margin:0 0 4px">{nums}.</p><table class="mlt"><tr><th class="l">Past games in this group</th><th>Games</th>'
            f'<th>Won</th><th>Win %</th></tr>{rows}</table><p class="mln">Won = the shared side beat the closing {unit}. '
            'Your game\'s group is in bold. Groups with fewer than 30 games are small samples.</p></div></details>')



def trio_chip(market, c, proj, stats, names=None):
    """Tap-to-open chip when all three models like the same side, or ''."""
    q = trio(market, c, proj)
    if not q:
        return ""
    lab, unit = q["label"], "total" if market == "total" else "spread"
    side_txt = lab if market == "total" else lab.lower() + " side"
    gb = _band(q["small"], GAP_BANDS[market])
    allr = stats.get(f"{market}|{lab}|all3", [0, 0])
    rows = _trow(f"All games with all three on the {html.escape(side_txt)}", allr)
    rows += f"<tr><td class='l' colspan='4'><i>How far the closest of the three ({q['small']:.1f}) is from the line</i></td></tr>"
    for b, _ in GAP_BANDS[market]:
        rows += _trow("&nbsp;&nbsp;" + b, stats.get(f"{market}|{lab}|gap3|{b}", [0, 0]), b == gb)
    nums = " ".join(explain(market, c["close"], nm, q[k], names) for nm, k in (("WarrenNolan", "w"), ("Haslametrics", "h"), ("Our model", "o")))
    return (f'<details class="tgd"><summary class="tg">\U0001F3AF All three models on the {html.escape(side_txt)}<small> {_rec(allr)}</small></summary>'
            f'<div class="tgx"><p class="mln" style="margin:0 0 4px">{nums}</p><table class="mlt"><tr><th class="l">Past games in this group</th><th>Games</th>'
            f'<th>Won</th><th>Win %</th></tr>{rows}</table><p class="mln">Won = the shared side beat the closing {unit}. Break-even at 1.91 is 52.4%. '
            'Our model\'s numbers for games through Dec 23 were filled in afterward, using only earlier results.</p></div></details>')


def section(games, projs):
    stats = records(games, projs)
    write_stats(stats)
    out = ""
    for market, title in (("spread", "Spread"), ("total", "Total")):
        rows = ""
        for side in SIDES[market]:
            r = stats.get(f"{market}|{side}|all", [0, 0])
            rows += f"<tr class='bh'><td class='l'>WarrenNolan + Haslametrics on the {side}</td>{_cells(r)}</tr>"
            for lab, _ in GAP_BANDS[market]:
                rows += f"<tr><td class='l'>&nbsp;&nbsp;smaller gap {lab}</td>{_cells(stats.get(f'{market}|{side}|gap|{lab}', [0, 0]))}</tr>"
            for lab, _ in DIST_BANDS:
                rows += f"<tr><td class='l'>&nbsp;&nbsp;models {lab} points apart</td>{_cells(stats.get(f'{market}|{side}|dist|{lab}', [0, 0]))}</tr>"
        for side in SIDES[market]:
            rows += f"<tr class='bh'><td class='l'>All three models on the {side}</td>{_cells(stats.get(f'{market}|{side}|all3', [0, 0]))}</tr>"
            for lab, _ in GAP_BANDS[market]:
                rows += f"<tr><td class='l'>&nbsp;&nbsp;closest of the three {lab} off</td>{_cells(stats.get(f'{market}|{side}|gap3|{lab}', [0, 0]))}</tr>"
            rows += f"<tr><td class='l'>WarrenNolan + Haslametrics on the {side}, our model opposite</td>{_cells(stats.get(f'{market}|{side}|oursopp', [0, 0]))}</tr>"
        out += (f"<details class='sec'><summary class='big'>{title}: models on the same side, by side and gap</summary>"
                f"<p class='sub'>Graded: the shared side against the closing {market}. The two cut-ups are the smaller of the two "
                "gaps from the line, and how far apart the models' own numbers are. Bands were fixed in advance.</p>"
                "<div class='tw'><table><tr><th class='l'>Group</th><th>Games</th><th>Won</th><th>Win %</th><th>Sample</th></tr>"
                f"{rows}</table></div></details>")
    return out


def _cells(r):
    w, l = r
    n = w + l
    if not n:
        return "<td>0</td><td>-</td><td>-</td><td></td>"
    return f"<td>{n}</td><td>{w}-{l}</td><td>{100 * w / n:.0f}%</td><td>{'small' if n < SMALL else ('growing' if n < 100 else 'ok')}</td>"
