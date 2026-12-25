"""How many separate views point at each side of a game's spread.

Views on a side: the spread card tags (reverse move, moved with the crowd, money outweighs bets, fast move,
favorite flip, WarrenNolan gap, Haslametrics gap, our model gap) plus two moneyline views (price moved toward the side,
60%+ of the moneyline money on the side). This is a count, not a recommendation. Several views use the same
money data, so they overlap and are not independent signals. Graded: the leading side vs the closing spread.
"""
import html
import json
import os

STATS_OUT = "docs/alignstats.json"
NAMES = {"reverse": "reverse move", "crowd": "moved with the crowd", "gap": "money over bets", "fast": "fast move",
         "flip": "favorite flip", "mwarren": "WarrenNolan", "mhaslam": "Haslametrics", "mours": "our model"}
CARD = tuple(NAMES)
MONEY_LEAD = 60


def views(cs, mlrecs, skip=()):
    """{'a': [names], 'h': [names]} for the away and home side of the spread. skip = tag codes to leave out."""
    out = {"a": [], "h": []}
    if not cs:
        return out
    for t in cs["tags"]:
        if t["code"] in CARD and t["card"] and t["code"] not in skip:
            out["a" if t["side_a"] else "h"].append(NAMES[t["code"]])
    for r in mlrecs or []:
        k = "a" if r["away"] else "h"
        if r["rel"] == "toward":
            out[k].append("moneyline price")
        if r["money"] is not None and r["money"] >= MONEY_LEAD:
            out[k].append("moneyline money")
    return out


def lead(cs, v):
    """(leading side 'a'/'h', net lead, direction 'Favorite'/'Underdog') or None when level or no spread."""
    if not cs:
        return None
    a, h = len(v["a"]), len(v["h"])
    if a == h:
        return None
    side = "a" if a > h else "h"
    close = cs["close"]
    line = close if side == "a" else -close
    d = "Favorite" if line < 0 else ("Underdog" if line > 0 else "Pick'em")
    return side, abs(a - h), d


def net_label(n):
    return "3+" if n >= 3 else str(n)


def key(d, n):
    return f"{d}|net{net_label(n)}"


def write_stats(stats):
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(stats, open(STATS_OUT, "w"))


def read_stats():
    try:
        return json.load(open(STATS_OUT, encoding="utf-8"))
    except Exception:
        return {}


def note(cs, mlrecs, a_name, b_name, stats):
    """One HTML paragraph for a game card, or '' when no view points anywhere."""
    v = views(cs, mlrecs)
    if not v["a"] and not v["h"]:
        return ""
    parts = []
    for side, nm in (("a", a_name), ("h", b_name)):
        if v[side]:
            parts.append(f"<b>{len(v[side])}</b> on {html.escape(nm)} ({html.escape(', '.join(v[side]))})")
    txt = "Views lined up: " + " · ".join(parts)
    ld = lead(cs, v)
    if ld:
        side, n, d = ld
        who = a_name if side == "a" else b_name
        w, l = stats.get(key(d, n), [0, 0])
        hist = (f"past games where {'an' if d == 'Underdog' else 'a'} {d.lower()} led by {net_label(n)}: covered {w}-{l} ({100 * w / (w + l):.0f}%)"
                + (" · small sample" if w + l < 30 else "")) if w + l else \
            f"no graded games yet where {'an' if d == 'Underdog' else 'a'} {d.lower()} led by {net_label(n)}"
        txt += f".<br>{html.escape(who)} leads by {n} · {hist}"
    else:
        txt += ".<br>Level: both sides have the same number of views."
    return (f'<p class="sides"><b>Views lined up</b> (count only, not a pick; several views share the same money data): '
            f'{txt[len("Views lined up: "):]}</p>')
