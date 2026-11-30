"""Shared tags: the same icons and labels appear on game cards and in the results report.

Card tags (shown on cards): reverse move, money outweighs bets, fast move, favorite flip, model gaps, plus one on a watch list
(moved with the crowd, money-led) because its record stands out; re-audit before keeping it.
Detail tags (kept for the report's audit section, not shown on cards): the older crowd/majority/split tags.
"""
import re

MOVE_MIN = {"spread": 1.0, "total": 1.5}   # points the line must move to count as a move
LEAN_MIN = 60    # a side "holds the crowd" with this % of bets or money
MAJ = 60         # majority cutoff (bets or money)
GAP_MIN = 10     # money % minus bets % on one side, in points
GAP_BIG = 20
FAST_MIN = 60                              # minutes
FAST_PTS = {"spread": 1.5, "total": 2.0}   # points inside FAST_MIN
MODEL_GAP = {"spread": 3.0, "total": 4.0}  # model vs market, points
MODELS = {"warren": "mwarren", "haslam": "mhaslam"}

# code: (kind, icon, short label, what it means, shown on cards)
TAGS = {
    "reverse": ("move", "\U0001F500", "Reverse move",
                "Line moved toward a side while the other side held 60%+ of the money (bets alone don't count)", True),
    "gap": ("gap", "\U0001F4C8", "Money outweighs bets",
            "Money % is 10 or more points above bets % on one side", True),
    "fast": ("fast", "⚡", "Fast move",
             "The line jumped 1.5+ points (spread) or 2+ (total) within an hour; points to the side it moved toward", True),
    "flip": ("flip", "\U0001F504", "Favorite flip",
             "The spread crossed zero between the first line seen and the close; points to the side that became the favorite", True),
    "mwarren": ("model", "\U0001F4CA", "WarrenNolan gap",
                "WarrenNolan's projection is 3+ points (spread) or 4+ (total) from the closing line; points to the side it prefers", True),
    "mhaslam": ("model", "\U0001F4CA", "Haslametrics gap",
                "Haslametrics' projection is 3+ points (spread) or 4+ (total) from the closing line; points to the side it prefers", True),
    "crowd": ("move", "\U0001F465", "Moved with the crowd",
              "Line moved toward a side that held 60%+ of the money (bets alone don't count)", True),
    "split": ("move", "↔️", "Moved, no clear crowd",
              "Line moved, but neither side held 60% of the money", False),
    "nodata": ("move", "❔", "Moved, no percentages", "Line moved but the percentages were missing", False),
    "money": ("maj", "\U0001F4B0", "Money majority only",
              "One side holds 60%+ of the money; neither side holds 60% of the bets", False),
    "bets": ("maj", "\U0001F39F️", "Bets majority only",
             "One side holds 60%+ of the bets; neither side holds 60% of the money", False),
    "same": ("maj", "\U0001F91D", "Money and bets majority, same side",
             "The same side holds 60%+ of both money and bets", False),
    "opposite": ("maj", "⚔️", "Money and bets majority, opposite sides",
                 "One side has 60%+ of the money, the other has 60%+ of the bets (graded: the money side)", False),
    "gapmid": ("gap", "\U0001F4C8", "Money outweighs bets by 10-19",
               "Money % is 10-19 points above bets % on one side", False),
    "gapbig": ("gap", "\U0001F680", "Money outweighs bets by 20+",
               "Money % is 20 or more points above bets % on one side", False),
}
ORDER = list(TAGS)
CARD_CODES = [c for c in ORDER if TAGS[c][4]]
DETAIL_CODES = [c for c in ORDER if not TAGS[c][4]]
DIRS = {"spread": ["Favorite", "Underdog", "Pick'em"], "total": ["Over", "Under"]}


def side_dir(market, side_a, close):
    if market == "total":
        return "Over" if side_a else "Under"
    line = close if side_a else -close          # the line on that side
    return "Favorite" if line < 0 else ("Underdog" if line > 0 else "Pick'em")


def key(market, kind, code, d):
    return f"{market}|{kind}|{code}|{d}"


def _num(s):
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(s) if s is not None else "")
    return float(m.group()) if m else None


def classify(market, snaps, tip, proj=None):
    """Tags for one game-market from pregame snapshots (all of them when tip is unknown).

    proj is {source: projection row} for this game, if any.
    """
    if market not in MOVE_MIN or not snaps:
        return None
    pre = [s for s in snaps if tip is None or s["t"] < tip]
    ls = [s for s in pre if s["line"] is not None]
    pp = [s for s in pre if s["gap"] is not None]
    if not ls:
        return None
    first, close = ls[0]["line"], ls[-1]["line"]
    delta = close - first
    moved = len(ls) >= 2 and abs(delta) >= MOVE_MIN[market]
    toward_a = ((delta < 0) if market == "spread" else (delta > 0)) if moved else None
    a, b = snaps[-1]["a"], snaps[-1]["b"]
    out = {"first": first, "close": close, "moved": moved, "toward_a": toward_a, "a": a, "b": b,
           "has_pct": bool(pp), "tags": []}

    def sline(side_a, x):
        """A line as that side sees it: '+4.5' / '-3.5' for spreads, '150.5' for totals."""
        return f"{(x if side_a else -x):+g}" if market == "spread" else f"{x:g}"

    def add(code, side_a, detail="", why=""):
        kind = TAGS[code][0]
        d = side_dir(market, side_a, close)
        rel = "flat" if not moved else ("toward" if toward_a == side_a else "away")
        out["tags"].append({"kind": kind, "code": code, "side_a": side_a, "team": a if side_a else b,
                            "dir": d, "rel": rel, "key": key(market, kind, code, d),
                            "card": TAGS[code][4], "detail": detail, "why": why})

    if moved:
        if not pp:
            add("nodata", toward_a)
        else:
            lp = pp[-1]
            tb = lp["bets"] if toward_a else 100 - lp["bets"]
            tm = lp["money"] if toward_a else 100 - lp["money"]
            tname, oname = (a, b) if toward_a else (b, a)
            moved_txt = (f"{tname} {sline(toward_a, first)} to {sline(toward_a, close)}" if market == "spread"
                         else f"total {first:g} to {close:g}")
            if 100 - tm >= LEAN_MIN:
                who_o = oname if market == "spread" else ("the Under" if toward_a else "the Over")
                add("reverse", toward_a, why=f"The line moved toward {tname if market == 'spread' else ('the Over' if toward_a else 'the Under')} "
                    f"({moved_txt}) while {who_o} holds {100 - tm}% of the money and {100 - tb}% of the bets.")
            elif tm >= LEAN_MIN:
                add("crowd", toward_a, why=f"The line moved toward {tname if market == 'spread' else ('the Over' if toward_a else 'the Under')} "
                    f"({moved_txt}) and that side holds {tm}% of the money and {tb}% of the bets.")
            else:
                add("split", toward_a)
    if pp:
        lp = pp[-1]
        ba, ma = lp["bets"], lp["money"]
        side = lambda x: True if x >= MAJ else (False if 100 - x >= MAJ else None)
        bs, ms = side(ba), side(ma)
        if bs is not None and ms is not None:
            add("same" if bs == ms else "opposite", ms)
        elif ms is not None:
            add("money", ms)
        elif bs is not None:
            add("bets", bs)
        ga = ma - ba
        if abs(ga) >= GAP_MIN:
            gs_name = (a if ga > 0 else b) if market == "spread" else ("the Over" if ga > 0 else "the Under")
            gm = ma if ga > 0 else 100 - ma
            gb = ba if ga > 0 else 100 - ba
            add("gap", ga > 0, f"{abs(ga)} pts", why=f"{gs_name} holds {gm}% of the money on {gb}% of the bets.")
            add("gapbig" if abs(ga) >= GAP_BIG else "gapmid", ga > 0)
    # fast move: the last big jump inside an hour, between consecutive pregame lines
    fast = None
    for p, c in zip(ls, ls[1:]):
        if (c["t"] - p["t"]).total_seconds() / 60 <= FAST_MIN and abs(c["line"] - p["line"]) >= FAST_PTS[market]:
            fast = (p, c)
    if fast:
        d = fast[1]["line"] - fast[0]["line"]
        add("fast", (d < 0) if market == "spread" else (d > 0), f"{abs(d):g} pts")
    # favorite flip: the away-side spread crossed zero
    if market == "spread":
        if first > 0 and close <= 0:
            add("flip", True, f"{first:+g} to {close:+g}")
        elif first < 0 and close >= 0:
            add("flip", False, f"{-first:+g} to {-close:+g}")
    # model gaps against the closing line
    for src, code in MODELS.items():
        r = (proj or {}).get(src)
        if not r:
            continue
        v = _num(r.get("proj_total" if market == "total" else "spread_away"))
        if v is None:
            continue
        g = v - close
        if abs(g) < MODEL_GAP[market]:
            continue
        add(code, (g > 0) if market == "total" else (g < 0), f"{g:+.1f} vs line")
    return out
