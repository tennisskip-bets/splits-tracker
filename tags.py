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
MODELS = {"warren": "mwarren", "haslam": "mhaslam", "ours": "mours"}
MODEL_CODES = tuple(MODELS.values())
SWING_MIN = 20                             # money-share points between two pregame snapshots
SWING_LINE = 0.5                           # the line must stay within this of the first line seen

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
    "mours": ("model", "\U0001F4CA", "Our model gap",
              "Our own model's projection is 3+ points (spread) or 4+ (total) from the closing line; points to the side it prefers", True),
    "swing": ("swing", "\U0001F30A", "Money swing, line flat",
              "A side's share of the money moved 20+ points between two snapshots while the line stayed within 0.5 of the first line; points to the side the money moved toward", True),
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


# ---- segments: fixed slices of each card tag, written down before looking at results -----------------------------
# The same bands feed the report's slice tables and the tap-open text under each chip on the game cards.
MOVE_BANDS = {"spread": (("1-1.9", 2.0), ("2-2.9", 3.0), ("3+", None)),
              "total": (("1.5-2.4", 2.5), ("2.5-3.9", 4.0), ("4+", None))}
JUMP_BANDS = {"spread": (("1.5-1.9", 2.0), ("2-2.9", 3.0), ("3+", None)),
              "total": (("2-2.9", 3.0), ("3-4.9", 5.0), ("5+", None))}
MODEL_BANDS = {"spread": (("3-4.9", 5.0), ("5-7.9", 8.0), ("8+", None)),
               "total": (("4-5.9", 6.0), ("6-9.9", 10.0), ("10+", None))}
GAP_BANDS = (("10-19", 20), ("20-29", 30), ("30+", None))
SWING_BANDS = (("20-29", 30), ("30+", None))
SPREAD_SIZE = (("0-3.5", 4.0), ("4-7.5", 8.0), ("8-12.5", 13.0), ("13+", None))   # closing spread size, spread tags only
MONEY_VS_BETS = ("Money 10+ above bets", "Money and bets within 10", "Bets 10+ above money")
TIMING = ("Last move within 2h of tip", "Last move 2-6h before tip", "Last move over 6h before tip")
AGREE = ("Other model: same side", "Other model: opposite side", "Other model: no chip")


def seg_dims(code, market):
    """[(dimension, [labels in display order])] for a tag. Empty for tags with no slices."""
    d = _seg_dims(code, market)
    if d and market == "spread":
        d = d + [("Spread size", [x[0] for x in SPREAD_SIZE])]
    return d


def _seg_dims(code, market):
    mv, jp, md = MOVE_BANDS[market], JUMP_BANDS[market], MODEL_BANDS[market]
    if code == "reverse":
        return [("Move size", [x[0] for x in mv]), ("Money on the side it moved away from", ["60-69%", "70%+"]),
                ("Money vs bets (side it moved toward)", list(MONEY_VS_BETS)), ("Timing", list(TIMING))]
    if code == "crowd":
        return [("Move size", [x[0] for x in mv]), ("Money on this side", ["60-69%", "70%+"]),
                ("Money vs bets", list(MONEY_VS_BETS)), ("Timing", list(TIMING))]
    if code == "gap":
        return [("Gap size", [x[0] for x in GAP_BANDS]), ("Money on this side", ["Under 40%", "40-59%", "60%+"])]
    if code == "swing":
        return [("Swing size", [x[0] for x in SWING_BANDS]), ("Timing", list(TIMING)),
                ("Money on this side now", ["Under 40%", "40-59%", "60%+"])]
    if code == "fast":
        return [("Jump size", [x[0] for x in jp]), ("Timing", list(TIMING))]
    if code == "flip":
        return [("Landed", ["At pick'em", "Crossed to a real favorite"])]
    if code in MODEL_CODES:
        return [("Gap size", [x[0] for x in md]), ("Other model", list(AGREE)),
                ("Money on the model's side", ["50%+", "Under 50%"])]
    return []


DIM_TEXT = {
    "Money on the side it moved away from": "Share of the money on the other side (the side the line moved away from)",
    "Money vs bets (side it moved toward)": "Money share compared with bets share, on the side the line moved toward",
    "Money vs bets": "Money share compared with bets share, on this side",
    "Money on this side": "Share of the money on this side",
    "Timing": "When the last line move happened",
    "Move size": "Size of the move (points)",
    "Money on the model's side": "Share of the money on the side the model prefers",
    "Money on this side now": "Share of the money on this side now",
}
LAB_TEXT = {
    "Money 10+ above bets": "money 10+ points above bets",
    "Money and bets within 10": "money and bets within 10 points",
    "Bets 10+ above money": "bets 10+ points above money",
    "Last move within 2h of tip": "within 2 hours of tip",
    "Last move 2-6h before tip": "2-6 hours before tip",
    "Last move over 6h before tip": "more than 6 hours before tip",
}


def dim_text(dim):
    return DIM_TEXT.get(dim, dim)


def lab_text(lab):
    return LAB_TEXT.get(lab, lab)


def _band(x, bands):
    for label, upper in bands:
        if upper is None or x < upper:
            return label
    return bands[-1][0]


def _segments(market, out, ls, pp, tip, fast, delta, close):
    """Attach t['seg'] = {dimension: label} to every card tag."""
    lp = pp[-1] if pp else None
    models = {t["code"]: t for t in out["tags"] if t["code"] in MODEL_CODES}
    last_change = None
    for p, c in zip(ls, ls[1:]):
        if c["line"] != p["line"]:
            last_change = c["t"]

    def timing(when):
        if tip is None or when is None:
            return None
        mins = (tip - when).total_seconds() / 60
        return TIMING[0] if mins <= 120 else (TIMING[1] if mins <= 360 else TIMING[2])

    def mvb(diff):
        return MONEY_VS_BETS[0] if diff >= 10 else (MONEY_VS_BETS[2] if diff <= -10 else MONEY_VS_BETS[1])

    for t in out["tags"]:
        seg, code, sa = {}, t["code"], t["side_a"]
        mine = (lambda v: v if sa else 100 - v)
        if code in ("reverse", "crowd"):
            seg["Move size"] = _band(abs(delta), MOVE_BANDS[market])
            if lp:
                tm, tb = mine(lp["money"]), mine(lp["bets"])
                if code == "reverse":
                    other = 100 - tm
                    seg["Money on the side it moved away from"] = "70%+" if other >= 70 else "60-69%"
                    seg["Money vs bets (side it moved toward)"] = mvb(tm - tb)
                else:
                    seg["Money on this side"] = "70%+" if tm >= 70 else "60-69%"
                    seg["Money vs bets"] = mvb(tm - tb)
            tm_ = timing(last_change)
            if tm_:
                seg["Timing"] = tm_
        elif code == "gap" and lp:
            g = abs(lp["money"] - lp["bets"])
            seg["Gap size"] = _band(g, GAP_BANDS)
            m = mine(lp["money"])
            seg["Money on this side"] = "Under 40%" if m < 40 else ("40-59%" if m < 60 else "60%+")
        elif code == "swing" and out.get("swing"):
            sp, sc, sd = out["swing"]
            seg["Swing size"] = _band(abs(sd), SWING_BANDS)
            tm_ = timing(sc["t"])
            if tm_:
                seg["Timing"] = tm_
            if lp:
                m = mine(lp["money"])
                seg["Money on this side now"] = "Under 40%" if m < 40 else ("40-59%" if m < 60 else "60%+")
        elif code == "fast" and fast:
            seg["Jump size"] = _band(abs(fast[1]["line"] - fast[0]["line"]), JUMP_BANDS[market])
            tm_ = timing(fast[1]["t"])
            if tm_:
                seg["Timing"] = tm_
        elif code == "flip":
            seg["Landed"] = "At pick'em" if close == 0 else "Crossed to a real favorite"
        elif code in MODEL_CODES:
            g = _num(t["detail"])
            if g is not None:
                seg["Gap size"] = _band(abs(g), MODEL_BANDS[market])
            if code == "mours":                     # ours is compared with both outside models; opposite if either one is opposite
                sides = [models[c]["side_a"] == sa for c in ("mwarren", "mhaslam") if c in models]
                seg["Other model"] = AGREE[2] if not sides else (AGREE[0] if all(sides) else AGREE[1])
            else:
                other = models.get("mhaslam" if code == "mwarren" else "mwarren")
                seg["Other model"] = AGREE[2] if not other else (AGREE[0] if other["side_a"] == sa else AGREE[1])
            if lp:
                seg["Money on the model's side"] = "50%+" if mine(lp["money"]) >= 50 else "Under 50%"
        if market == "spread" and seg:
            seg["Spread size"] = _band(abs(close), SPREAD_SIZE)
        t["seg"] = seg
    out.pop("swing", None)


_BOOK = None


def _book_open():
    """slug -> (first, latest) away-side spread from DraftKings, only when that book's line crossed zero."""
    global _BOOK
    if _BOOK is None:
        _BOOK = {}
        try:
            import csv, os
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "booklines.csv"), newline="") as fh:
                for r in csv.DictReader(fh):
                    try:
                        a, b = float(r["first_line_away"]), float(r["line_away"])
                    except (TypeError, ValueError, KeyError):
                        continue
                    if (a > 0 and b <= 0) or (a < 0 and b >= 0):
                        _BOOK[r["slug"]] = (a, b)
        except Exception:
            pass
    return _BOOK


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

    def move_phrase(toward, tname):
        """Plain-words sentence for what the line did, naming the direction for totals."""
        if market == "spread":
            return f"The spread moved toward {tname} ({tname} {sline(toward, first)} to {sline(toward, close)})"
        side = "the Over" if toward else "the Under"
        return (f"The total moved {'up' if close > first else 'down'} {abs(close - first):g} points "
                f"({first:g} to {close:g}), toward {side},")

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
                add("reverse", toward_a, why=f"{move_phrase(toward_a, tname)} while {who_o} holds {100 - tm}% of the money and "
                    f"{100 - tb}% of the bets.")
            elif tm >= LEAN_MIN:
                add("crowd", toward_a, why=f"{move_phrase(toward_a, tname)} and that side holds {tm}% of the money and "
                    f"{tb}% of the bets.")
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
    # money swing with the line flat: the biggest change in a side's money share between two pregame snapshots
    if len(pp) >= 2 and abs(delta) < SWING_LINE:
        best = None
        for i, p in enumerate(pp):
            for c in pp[i + 1:]:
                d = c["money"] - p["money"]
                if abs(d) >= SWING_MIN and (best is None or abs(d) > abs(best[2])):
                    best = (p, c, d)
        if best:
            p, c, d = best
            toward_a_money = d > 0
            nm = (a if toward_a_money else b) if market == "spread" else ("the Over" if toward_a_money else "the Under")
            m0, m1 = (p["money"], c["money"]) if toward_a_money else (100 - p["money"], 100 - c["money"])
            clk = lambda x: x["t"].strftime("%I:%M %p").lstrip("0")
            add("swing", toward_a_money, f"{abs(d)} pts",
                why=f"{nm}'s share of the money went from {m0}% to {m1}% between {clk(p)} and {clk(c)} while the line "
                    f"stayed within half a point of where it started.")
            out["swing"] = best
    # fast move: the last big jump inside an hour, between consecutive pregame lines
    fast = None
    for p, c in zip(ls, ls[1:]):
        if (c["t"] - p["t"]).total_seconds() / 60 <= FAST_MIN and abs(c["line"] - p["line"]) >= FAST_PTS[market]:
            fast = (p, c)
    if fast:
        d = fast[1]["line"] - fast[0]["line"]
        add("fast", (d < 0) if market == "spread" else (d > 0), f"{abs(d):g} pts")
    # favorite flip: the away-side spread crossed zero (splits history, or the DraftKings opening line when it saw it first)
    if market == "spread":
        f0, c0 = first, close
        bk = _book_open().get(snaps[-1].get("slug"))
        if not ((f0 > 0 and c0 <= 0) or (f0 < 0 and c0 >= 0)) and bk is not None:
            f0, c0 = bk
        if f0 > 0 and c0 <= 0:
            add("flip", True, f"{f0:+g} to {c0:+g}")
        elif f0 < 0 and c0 >= 0:
            add("flip", False, f"{-f0:+g} to {-c0:+g}")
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
    _segments(market, out, ls, pp, tip, fast, delta, close)
    return out
