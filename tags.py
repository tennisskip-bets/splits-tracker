"""Shared tags: the same icons and labels appear on game cards and in the results report."""

MOVE_MIN = {"spread": 1.0, "total": 1.5}   # points the line must move to count as a move
LEAN_MIN = 60    # a side "holds the crowd" with this % of bets or money
MAJ = 60         # majority cutoff (bets or money)
GAP_MIN = 10     # money % minus bets % on one side, in points
GAP_BIG = 20

# code: (kind, icon, short label, what it means)
TAGS = {
    "reverse": ("move", "\U0001F500", "Reverse move",
                "Line moved toward a side while the other side held 60%+ of bets or money"),
    "crowd": ("move", "\U0001F465", "Moved with the crowd",
              "Line moved toward a side that held 60%+ of bets or money"),
    "split": ("move", "↔️", "Moved, no clear crowd",
              "Line moved, but neither side held 60% of bets or money"),
    "nodata": ("move", "❔", "Moved, no percentages", "Line moved but the percentages were missing"),
    "money": ("maj", "\U0001F4B0", "Money majority only",
              "One side holds 60%+ of the money; neither side holds 60% of the bets"),
    "bets": ("maj", "\U0001F39F️", "Bets majority only",
             "One side holds 60%+ of the bets; neither side holds 60% of the money"),
    "same": ("maj", "\U0001F91D", "Money and bets majority, same side",
             "The same side holds 60%+ of both money and bets"),
    "opposite": ("maj", "⚔️", "Money and bets majority, opposite sides",
                 "One side has 60%+ of the money, the other has 60%+ of the bets (graded: the money side)"),
    "gapmid": ("gap", "\U0001F4C8", "Money outweighs bets by 10-19",
               "Money % is 10-19 points above bets % on one side"),
    "gapbig": ("gap", "\U0001F680", "Money outweighs bets by 20+",
               "Money % is 20 or more points above bets % on one side"),
}
ORDER = list(TAGS)
DIRS = {"spread": ["Favorite", "Underdog", "Pick'em"], "total": ["Over", "Under"]}


def side_dir(market, side_a, close):
    if market == "total":
        return "Over" if side_a else "Under"
    line = close if side_a else -close          # the line on that side
    return "Favorite" if line < 0 else ("Underdog" if line > 0 else "Pick'em")


def key(market, kind, code, d):
    return f"{market}|{kind}|{code}|{d}"


def classify(market, snaps, tip):
    """Tags for one game-market from pregame snapshots (all of them when tip is unknown)."""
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

    def add(code, side_a):
        kind = TAGS[code][0]
        d = side_dir(market, side_a, close)
        rel = "flat" if not moved else ("toward" if toward_a == side_a else "away")
        out["tags"].append({"kind": kind, "code": code, "side_a": side_a, "team": a if side_a else b,
                            "dir": d, "rel": rel, "key": key(market, kind, code, d)})

    if moved:
        if not pp:
            add("nodata", toward_a)
        else:
            lp = pp[-1]
            tb = lp["bets"] if toward_a else 100 - lp["bets"]
            tm = lp["money"] if toward_a else 100 - lp["money"]
            if 100 - tb >= LEAN_MIN or 100 - tm >= LEAN_MIN:
                add("reverse", toward_a)
            elif tb >= LEAN_MIN or tm >= LEAN_MIN:
                add("crowd", toward_a)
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
            add("gapbig" if abs(ga) >= GAP_BIG else "gapmid", ga > 0)
    return out
