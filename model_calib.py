"""Does the distance between a model and the closing line say anything about how often the model's side covers?

Every graded game with a model number is counted, not only the ones far from the line. Graded against the closing
spread or total; pushes left out. Counts only, no recommendation. Bands were fixed before looking at results.
"""
import html
import json
import os

import tags as tg
from model_pair import _band, _cells, _graded, explain, model_side

STATS_OUT = "docs/modelcalib.json"
SMALL = 30
BANDS = {"spread": (("0-0.9", 1), ("1-1.9", 2), ("2-2.9", 3), ("3-4.9", 5), ("5-7.9", 8), ("8+", None)),
         "total": (("0-1.9", 2), ("2-3.9", 4), ("4-5.9", 6), ("6-9.9", 10), ("10+", None))}
MODELS = (("warren", "WarrenNolan"), ("haslam", "Haslametrics"), ("ours", "Our model"))


def _stype(market, close, side_a):
    """Which kind of side the model is on: spread -> 'dog' or 'fav' (by the book line); total -> 'over' or 'under'."""
    if market == "total":
        return "over" if side_a else "under"
    return "dog" if ((close > 0) if side_a else (close < 0)) else "fav"


_SLAB = {"dog": "underdog", "fav": "favorite", "over": "Over", "under": "Under"}


def records(games, projs):
    """{'market|model|band': [won, lost], plus '|first' and '|second' for the earlier and later half of games}."""
    out = {}
    ordered = sorted(games, key=lambda g: g["tip"])
    half = len(ordered) // 2
    for i, g in enumerate(ordered):
        part = "first" if i < half else "second"
        for market, ck in (("spread", "cs"), ("total", "ct")):
            c = g.get(ck)
            if not c or (market == "spread" and c["close"] == 0):
                continue
            if market == "spread":
                _p = projs.get(g["slug"]) or {}
                _w, _h = model_side("spread", c["close"], _p.get("warren")), model_side("spread", c["close"], _p.get("haslam"))
                if _w and _h and 1 <= _w[0] < 3 and 1 <= _h[0] < 3:
                    _d = _graded("spread", g["res"], c, c["close"] > 0)
                    if _d is not None:
                        _r = out.setdefault("spread|both12|dog", [0, 0])
                        _r[0 if _d else 1] += 1
            for code, _ in MODELS:
                ms = model_side(market, c["close"], (projs.get(g["slug"]) or {}).get(code))
                if not ms:
                    continue
                cv = _graded(market, g["res"], c, ms[1])
                if cv is None:
                    continue
                b = _band(ms[0], BANDS[market])
                st = _stype(market, c["close"], ms[1])
                for k in (f"{market}|{code}|{b}", f"{market}|{code}|{b}|{part}", f"{market}|{code}|all", f"{market}|{code}|all|{part}",
                          f"{market}|{code}|{b}|{st}"):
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


def _pct(r):
    n = r[0] + r[1]
    return f"{100 * r[0] / n:.0f}%" if n else "-"


def _trow(label, r, bold=False):
    n = r[0] + r[1]
    t = (lambda x: f"<b>{x}</b>") if bold else (lambda x: x)
    if not n:
        return f"<tr><td class='l'>{t(label)}</td><td colspan='3'>none yet</td></tr>"
    small = " <small>(small sample)</small>" if n < SMALL else ""
    return (f"<tr><td class='l'>{t(label)}{small}</td><td>{t(n)}</td><td>{t(f'{r[0]}-{r[1]}')}</td>"
            f"<td>{t(_pct(r))}</td></tr>")


def chip(market, c, proj, stats, names=None):
    """Tap-to-open chip: how far each model is from the line, with the record for that distance. '' when no model number."""
    if not c or not proj or (market == "spread" and c["close"] == 0):
        return ""
    unit = "total" if market == "total" else "spread"
    rows, heads = "", []
    for code, name in MODELS:
        ms = model_side(market, c["close"], proj.get(code))
        if not ms:
            continue
        cur = _band(ms[0], BANDS[market])
        heads.append(f"{name} {ms[0]:.1f}")
        rows += f"<tr><td class='l' colspan='4'><i>{explain(market, c['close'], name, ms, names)}</i></td></tr>"
        for b, _ in BANDS[market]:
            rows += _trow("&nbsp;&nbsp;" + b, stats.get(f"{market}|{code}|{b}", [0, 0]), b == cur)
        st = _stype(market, c["close"], ms[1])
        rows += (f"<tr><td class='l' colspan='4'><i>Same distances, only when {name}{chr(39) if name.endswith('s') else chr(39) + 's'} side is the {_SLAB[st]} "
                 f"(as in this game):</i></td></tr>")
        for b, _ in BANDS[market]:
            rows += _trow("&nbsp;&nbsp;" + b, stats.get(f"{market}|{code}|{b}|{st}", [0, 0]), b == cur)
    if not rows:
        return ""
    if market == "spread":
        _w, _h = model_side("spread", c["close"], proj.get("warren")), model_side("spread", c["close"], proj.get("haslam"))
        if _w and _h and 1 <= _w[0] < 3 and 1 <= _h[0] < 3:
            rows += ("<tr><td class='l' colspan='4'><i>WarrenNolan and Haslametrics both 1-2.9 from the line (this game)</i></td></tr>"
                     + _trow("&nbsp;&nbsp;Underdog covered, either model side", stats.get("spread|both12|dog", [0, 0]), True))
    return (f'<details class="tgd"><summary class="tg">\U0001F4CF Model distance from the {unit}'
            f'<small> {" · ".join(heads)} from the line</small></summary><div class="tgx">'
            f'<table class="mlt"><tr><th class="l">Past games, by distance from the book line</th><th>Games</th><th>Won</th><th>Win %</th></tr>{rows}</table>'
            f'<p class="mln">Distance = how far the model\'s own number is from the book\'s number. The model\'s side is the team the model likes more than the book does. Every past game with a model number counts, however close to the line. Won = the model\'s side '
            f'beat the closing {unit}. Break-even at -110 is 52.4%. Your game\'s distance is in bold. Groups under 30 games are small samples.</p>'
            '</div></details>')


def section(games, projs):
    stats = records(games, projs)
    write_stats(stats)
    out = ""
    for market, title in (("spread", "Spread"), ("total", "Total")):
        rows = ""
        for code, name in MODELS:
            rows += f"<tr class='bh'><td class='l'>{name}: all games</td>{_cells(stats.get(f'{market}|{code}|all', [0, 0]))}</tr>"
            for b, _ in BANDS[market]:
                rows += f"<tr><td class='l'>&nbsp;&nbsp;{b} from the line</td>{_cells(stats.get(f'{market}|{code}|{b}', [0, 0]))}</tr>"
        halves = ""
        for code, name in MODELS:
            bits = []
            for part, lab in (("first", "earlier half"), ("second", "later half")):
                r = stats.get(f"{market}|{code}|all|{part}", [0, 0])
                bits.append(f"{lab} {r[0]}-{r[1]} ({_pct(r)})")
            halves += f"{name}: " + " · ".join(bits) + "<br>"
        out += (f"<details class='sec'><summary class='big'>{title}: model's side by distance from the line</summary>"
                f"<p class='sub'>Every graded game with a model number, however close to the line. Graded against the closing {market}. "
                "If a model carries information, the win % should rise as the distance grows. Break-even at -110 is 52.4%. "
                f"Bands were fixed in advance.<br>Stability check (games split by date):<br>{halves}</p>"
                "<div class='tw'><table><tr><th class='l'>Group</th><th>Games</th><th>Won</th><th>Win %</th><th>Sample</th></tr>"
                f"{rows}</table></div></details>")
    return out
