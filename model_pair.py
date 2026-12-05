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
            for k in (f"{market}|{p['label']}|all",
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


def note(market, c, proj, stats):
    """HTML paragraph for a market block, or '' when the models are on different sides or one has no number."""
    p = pair(market, c, proj)
    if not p:
        return ""
    lab = p["label"]
    gb, db = _band(p["small"], GAP_BANDS[market]), _band(p["dist"], DIST_BANDS)
    unit = "total" if market == "total" else "spread"
    first = (f"<b>Both models on the {html.escape(lab.lower() if market == 'spread' else lab)}</b>"
             f"{' side' if market == 'spread' else ''}: " + (
                 f"WarrenNolan {p['w'][2]:g} ({p['w'][0]:.1f} from the line), Haslametrics {p['h'][2]:g} "
                 f"({p['h'][0]:.1f} from the line)" if market == "total" else
                 f"WarrenNolan {p['w'][0]:.1f} from the line, Haslametrics {p['h'][0]:.1f} from the line")
             + f", {p['dist']:.1f} points apart.")
    lines = [first,
             f"All past games with both on the {lab.lower() if market == 'spread' else lab}: " + _rec(stats.get(f"{market}|{lab}|all", [0, 0])),
             f"Smaller of the two gaps {gb}: " + _rec(stats.get(f"{market}|{lab}|gap|{gb}", [0, 0])),
             f"Models {db} points apart: " + _rec(stats.get(f"{market}|{lab}|dist|{db}", [0, 0]))]
    return ('<p class="sides">' + "<br>".join(lines[:1]) + "<br>"
            f'<i>Record of the shared side against the closing {unit}:</i><br>' + "<br>".join(lines[1:]) + "</p>")


def section(games, projs):
    stats = records(games, projs)
    write_stats(stats)
    out = ""
    for market, title in (("spread", "Spread"), ("total", "Total")):
        rows = ""
        for side in SIDES[market]:
            r = stats.get(f"{market}|{side}|all", [0, 0])
            rows += f"<tr class='bh'><td class='l'>Both models on the {side}</td>{_cells(r)}</tr>"
            for lab, _ in GAP_BANDS[market]:
                rows += f"<tr><td class='l'>&nbsp;&nbsp;smaller gap {lab}</td>{_cells(stats.get(f'{market}|{side}|gap|{lab}', [0, 0]))}</tr>"
            for lab, _ in DIST_BANDS:
                rows += f"<tr><td class='l'>&nbsp;&nbsp;models {lab} points apart</td>{_cells(stats.get(f'{market}|{side}|dist|{lab}', [0, 0]))}</tr>"
        out += (f"<details class='sec'><summary class='big'>{title}: both models on the same side, by side and gap</summary>"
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
