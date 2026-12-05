"""Combinations and situational tables for the results report (#11 and #13).

Everything here is graded against the closing line, with rules written down before looking at results:
  - total move up/down: first-to-close change of 1.5+ points (same as the total tags)
  - moneyline shift: change of 2+ points in implied win chance (same as ml_report.py)
  - spread move: 1.0+ points (same as the spread tags)
Every table is small-sample until the groups reach about 100 games. Information only.
"""
import csv
import html
import math
import os
from collections import defaultdict
from datetime import timedelta

import build_page as bp
import ml_report as ml
import align
import spread_report
import tags as tg

TOTAL_MOVE, SPREAD_MOVE = 1.5, 1.0
WATCH_START = "2026-12-02"       # the WarrenNolan-spread / total-gap watch pair is graded from this date forward
WATCH_GOAL = 30
SWING_START = "2026-12-05"       # the money-swing / WarrenNolan spread pair is graded from this date forward
BREAK_EVEN = 0.524


def wil(w, n, z=1.96):
    if not n:
        return None
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, c - h), min(1, c + h)


def sample(n):
    return "small" if n < 30 else ("growing" if n < 100 else "ok")


def wl_cells(w, l):
    n = w + l
    if not n:
        return "<td>0</td><td>-</td><td>-</td><td></td>"
    lo, hi = wil(w, n)
    return f"<td>{n}</td><td>{w}-{l}</td><td>{100 * w / n:.0f}%</td><td>{100 * lo:.0f}-{100 * hi:.0f}%</td>"


def table(head, rows):
    th = "".join(f"<th class='l'>{h}</th>" if i == 0 else f"<th>{h}</th>" for i, h in enumerate(head))
    return f"<div class='tw'><table><tr>{th}</tr>{''.join(rows)}</table></div>"


def tally(items):
    return sum(1 for x in items if x == "win"), sum(1 for x in items if x == "loss")


def dog_cover(res, line):
    """True when the underdog covers the closing spread (line is the away line), None on a push or pick'em."""
    if line == 0:
        return None
    v = (res["a"] - res["h"]) + line
    if v == 0:
        return None
    return (v > 0) == (line > 0)          # away is the dog when its line is positive


def collect(data, results, tips, projs):
    games = []
    for slug, mk in data.items():
        res, tip = results.get(slug), tips.get(slug)
        if not res or tip is None:
            continue
        g = {"slug": slug, "res": res, "tip": tip, "cs": None, "ct": None, "sp": [], "mlp": []}
        if "spread" in mk:
            g["sp"] = [s for s in bp.prep(mk["spread"]) if s["line"] is not None and s["t"] < tip]
            g["cs"] = tg.classify("spread", bp.prep(mk["spread"]), tip, projs.get(slug))
        if "total" in mk:
            g["ct"] = tg.classify("total", bp.prep(mk["total"]), tip, projs.get(slug))
        if "moneyline" in mk:
            g["mlp"] = [s for s in bp.prep(mk["moneyline"])
                        if s["line"] is not None and s.get("line_b") is not None and s["t"] < tip]
        games.append(g)
    return games


# ---------------------------------------------------------------- A. cross-market: total move vs spread result
def cross_market(games, outcome):
    by_total = defaultdict(lambda: [0, 0])          # total move class -> [dog covered, fav covered]
    by_spread = defaultdict(lambda: [0, 0])         # spread move class -> [over, under]
    for g in games:
        res, cs, ct = g["res"], g["cs"], g["ct"]
        if cs and ct:
            d = ct["close"] - ct["first"]
            tcls = "Total moved up 1.5+" if d >= TOTAL_MOVE else ("Total moved down 1.5+" if d <= -TOTAL_MOVE else "Total flat")
            dc = dog_cover(res, cs["close"])
            if dc is not None:
                by_total[tcls][0 if dc else 1] += 1
                by_total["All games"][0 if dc else 1] += 1
        if cs and ct:
            if not cs["moved"]:
                scls = "Spread flat"
            else:
                fav_toward = (cs["close"] < 0) == bool(cs["toward_a"]) if cs["close"] != 0 else None
                scls = "Spread moved toward the favorite" if fav_toward else "Spread moved toward the underdog"
            v = (res["a"] + res["h"]) - ct["close"]
            if v != 0:
                by_spread[scls][0 if v > 0 else 1] += 1
                by_spread["All games"][0 if v > 0 else 1] += 1
    out = "<h3>Total move vs who covers the spread</h3>"
    rows = []
    for k in ("All games", "Total moved up 1.5+", "Total flat", "Total moved down 1.5+"):
        w, l = by_total[k]
        rows.append(f"<tr><td class='l'>{k}</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>")
    out += ("<p class='sub'>Win = the underdog covered the closing spread. First line seen to close on the total.</p>"
            + table(["Group", "Games", "Dog covered", "Dog %", "95% range", "Sample"], rows))
    out += "<h3>Spread move vs Over/Under result</h3>"
    rows = []
    for k in ("All games", "Spread flat", "Spread moved toward the favorite", "Spread moved toward the underdog"):
        w, l = by_spread[k]
        rows.append(f"<tr><td class='l'>{k}</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>")
    out += ("<p class='sub'>Win = the game went Over the closing total.</p>"
            + table(["Group", "Games", "Over", "Over %", "95% range", "Sample"], rows))
    return out


# ---------------------------------------------------------------- B. moneyline shift vs spread move
def ml_vs_spread(games):
    cells = defaultdict(lambda: [0, 0])
    xs, ys = [], []
    for g in games:
        sp, mlp, res = g["sp"], g["mlp"], g["res"]
        if not sp or not mlp:
            continue
        t0 = mlp[0]["t"]
        before = [s for s in sp if s["t"] <= t0]
        start = before[-1] if before else sp[0]           # the spread as of the first saved moneyline price
        f, c = start["line"], sp[-1]["line"]
        if c == 0:
            continue
        fav_away = c < 0
        dx = (c - f) if fav_away else (-c + f)             # the favorite's own number: negative = moved toward it
        a1, a2 = ((ml.dec(mlp[0]["line"]), ml.dec(mlp[-1]["line"])) if fav_away
                  else (ml.dec(mlp[0]["line_b"]), ml.dec(mlp[-1]["line_b"])))
        if not a1 or not a2:
            continue
        dy = 100 * (1 / a2 - 1 / a1)
        xs.append(dx)
        ys.append(dy)
        scls = "Spread moved toward the favorite" if dx <= -SPREAD_MOVE else (
            "Spread moved toward the underdog" if dx >= SPREAD_MOVE else "Spread flat")
        mcls = "Favorite's moneyline shortened" if dy >= ml.MOVE_PTS else (
            "Favorite's moneyline lengthened" if dy <= -ml.MOVE_PTS else "Favorite's moneyline flat")
        v = (res["a"] - res["h"]) + c
        if v != 0:
            cells[(mcls, scls)][0 if (v > 0) == fav_away else 1] += 1
    n = len(xs)
    r_txt = "not enough games"
    if n >= 10:
        mx, my = sum(xs) / n, sum(ys) / n
        den = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
        if den:
            r = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / den
            r_txt = f"{r:+.2f}"
    rows = []
    for m in ("Favorite's moneyline shortened", "Favorite's moneyline flat", "Favorite's moneyline lengthened"):
        tds = ""
        for s in ("Spread moved toward the favorite", "Spread flat", "Spread moved toward the underdog"):
            w, l = cells[(m, s)]
            tds += f"<td>{w + l} games · fav covered {w}-{l}</td>" if w + l else "<td>0</td>"
        rows.append(f"<tr><td class='l'>{m}</td>{tds}</tr>")
    note = (f"<p class='sub'>{n} finished games with spread and moneyline history, with the spread measured from the time "
            "of the first saved moneyline price so both moves cover the same window. The correlation between the two "
            f"moves is {r_txt} (if they moved together it would be strongly negative on the way this is measured). "
            "Moneyline prices were only saved from Nov 29, and heavy favorites barely move on the moneyline, so most "
            "games sit in the flat row.</p>")
    return "<h3>Moneyline shift vs spread move (favorite's view)</h3>" + note + table(
        ["", "Spread toward favorite", "Spread flat", "Spread toward underdog"], rows)



# ---------------------------------------------------------------- B2. moneyline price move vs outright win and spread cover
def side_cover(r, res, away_line):
    """True when this side covers the closing spread, None on a push. away_line is the away team's closing line."""
    line = away_line if r["away"] else -away_line
    margin = (res["a"] - res["h"]) if r["away"] else (res["h"] - res["a"])
    v = margin + line
    return None if v == 0 else v > 0


def ml_cover(games):
    cells = defaultdict(list)                       # (dir, band, rel) -> [(won, covered)]
    for g in games:
        if not g["cs"] or not g["mlp"]:
            continue
        for r in ml.side_records(g["mlp"], g["tip"], g["res"]):
            cv = side_cover(r, g["res"], g["cs"]["close"])
            if cv is None:
                continue
            band = ml.price_band(r["close"])
            for b in (band, "All prices"):
                for rel in (r["rel"], "any move"):
                    cells[(r["dir"], b, rel)].append((r["won"], cv))
    out = "<h3>Moneyline price move: outright win vs spread cover</h3>"
    out += ("<p class='sub'>Each finished game gives two sides. For every side we check whether it won outright and whether it "
            "covered the closing spread (pushes left out). Price move uses the same 2-point rule as the moneyline section; price "
            "bands are the same as the moneyline table. The question: when the price moved toward a side and it did not win, did it "
            "at least cover?</p>")
    order = ["All prices"] + [b for b, _ in ml.PRICE_BANDS]
    for d, lose_txt in (("Underdog", "Lost outright"), ("Favorite", "Won outright")):
        rows = []
        for b in order:
            for rel, text in (("any move", "any price move"), ("toward", "price moved toward"), ("flat", "price flat"),
                              ("away", "price moved away")):
                it = cells.get((d, b, rel), [])
                n = len(it)
                if not n:
                    continue
                won = sum(1 for w, c in it if w)
                cov = sum(1 for w, c in it if c)
                if d == "Underdog":
                    sub = [c for w, c in it if not w]          # lost outright: did they cover?
                else:
                    sub = [c for w, c in it if w]              # won outright: did they cover?
                sw = sum(1 for c in sub if c)
                subtxt = f"{len(sub)}"
                subp = f"{sw}-{len(sub) - sw} ({100 * sw / len(sub):.0f}%)" if sub else "-"
                lab = f"<b>{b}</b> · {text}" if rel == "any move" else f"&nbsp;&nbsp;{text}"
                rows.append(f"<tr class='{'bh' if rel == 'any move' else ''}'><td class='l'>{lab}</td><td>{n}</td>"
                            f"<td>{100 * won / n:.0f}%</td><td>{100 * cov / n:.0f}%</td><td>{subtxt}</td><td>{subp}</td>"
                            f"<td>{sample(n)}</td></tr>")
        out += (f"<h4>{d} sides</h4>"
                + table(["Group", "Sides", "Won outright", "Covered spread", lose_txt, "Of those, covered", "Sample"], rows))
    return out


# ---------------------------------------------------------------- B3. how many views line up on a side
def alignment(games):
    cells = defaultdict(lambda: [0, 0])
    for g in games:
        cs = g["cs"]
        if not cs:
            continue
        mlr = ml.side_records(g["mlp"], g["tip"], g["res"]) if g["mlp"] else []
        v = align.views(cs, mlr)
        ld = align.lead(cs, v)
        if not ld:
            continue
        side, n, d = ld
        cv = side_cover({"away": side == "a"}, g["res"], cs["close"])
        if cv is None or d == "Pick'em":
            continue
        cells[align.key(d, n)][0 if cv else 1] += 1
    align.write_stats({k: v for k, v in cells.items()})
    rows = []
    for d in ("Favorite", "Underdog"):
        for n in (1, 2, 3):
            w, l = cells.get(align.key(d, n), [0, 0])
            lab = f"{d} leads by {align.net_label(n)}"
            rows.append(f"<tr><td class='l'>{lab}</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>")
    return ("<h3>Views lined up: does the side with more views cover?</h3>"
            "<p class='sub'>For each game we count the views pointing at each side of the spread: the spread card tags "
            "(reverse move, moved with the crowd, money outweighs bets, fast move, favorite flip, WarrenNolan gap, Haslametrics "
            "gap) plus two moneyline views (price moved toward the side, 60%+ of the moneyline money on it). The side with more "
            "views &ldquo;leads&rdquo;; win = that side covered the closing spread. Games with equal counts are left out. "
            "Several views use the same money data, so they overlap and are not independent signals.</p>"
            + table(["Group", "Games", "Led side covered", "Cover %", "95% range", "Sample"], rows))



# ---------------------------------------------------------------- B4. model gap sizes, one model and both models
GAP_SIZES = {"spread": (("0-0.9", 1), ("1-1.9", 2), ("2-2.9", 3), ("3-3.9", 4), ("4-4.9", 5), ("5+", None)),
             "total": (("0-1.9", 2), ("2-3.9", 4), ("4-4.9", 5), ("5+", None))}


def _gband(x, mk):
    for lab, up in GAP_SIZES[mk]:
        if up is None or x < up:
            return lab


def _model_side(mk, g, c, r):
    """(gap size, side_a) for one model on one game, or None."""
    if not r:
        return None
    v = tg._num(r.get("proj_total" if mk == "total" else "spread_away"))
    if v is None or c is None:
        return None
    gap = v - c["close"]
    if gap == 0:
        return None
    return abs(gap), ((gap > 0) if mk == "total" else (gap < 0))


def _graded(mk, g, c, side_a):
    if mk == "spread":
        return side_cover({"away": side_a}, g["res"], c["close"])
    t = g["res"]["a"] + g["res"]["h"] - c["close"]
    return None if t == 0 else ((t > 0) == side_a)


def model_gaps(games, projs):
    names = (("warren", "WarrenNolan"), ("haslam", "Haslametrics"))
    out = ""
    for mk, title in (("spread", "Spread"), ("total", "Total")):
        one = defaultdict(lambda: [0, 0])            # (band, model) -> [covered, not]
        same = defaultdict(lambda: [0, 0])           # smaller of the two gaps' band -> [covered, not]
        opp = defaultdict(lambda: [0, 0])            # model -> record while the models disagree
        both_big = defaultdict(lambda: [0, 0])
        for g in games:
            c = g["cs"] if mk == "spread" else g["ct"]
            pr = projs.get(g["slug"]) or {}
            ms = {k: _model_side(mk, g, c, pr.get(k)) for k, _ in names}
            for k, _ in names:
                if ms[k]:
                    cv = _graded(mk, g, c, ms[k][1])
                    if cv is not None:
                        one[(_gband(ms[k][0], mk), k)][0 if cv else 1] += 1
            if ms["warren"] and ms["haslam"]:
                (gw, sw), (gh, sh) = ms["warren"], ms["haslam"]
                if sw == sh:
                    cv = _graded(mk, g, c, sw)
                    if cv is not None:
                        same[_gband(min(gw, gh), mk)][0 if cv else 1] += 1
                else:
                    for k, (gg, ss) in (("warren", ms["warren"]), ("haslam", ms["haslam"])):
                        cv = _graded(mk, g, c, ss)
                        if cv is not None:
                            opp[k][0 if cv else 1] += 1
                            if min(gw, gh) >= tg.MODEL_GAP[mk]:
                                both_big[k][0 if cv else 1] += 1
        rows = []
        for lab, _ in GAP_SIZES[mk]:
            for k, nm in names:
                w, l = one.get((lab, k), [0, 0])
                rows.append(f"<tr><td class='l'>{lab}</td><td class='l'>{nm}</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>")
        out += (f"<details class='sec'><summary class='big'>{title}: model gap sizes, one model and both</summary>"
                f"<p class='sub'>Graded: the side a model prefers, against the closing {'spread' if mk == 'spread' else 'total'}, "
                "for every game with a projection, however small the gap. Bands are fixed in advance. The card chip appears at "
                f"{tg.MODEL_GAP[mk]:g}+.</p>"
                + table(["Gap from line", "Model", "Games", "Won", "Win %", "95% range", "Sample"], rows)
                + "<h3>Both models point to the same side</h3><p class='sub'>Grouped by the smaller of the two gaps "
                "(so &ldquo;0-0.9&rdquo; means at least one model is barely off the line). Graded: the shared side.</p>")
        rows = []
        for lab, _ in GAP_SIZES[mk]:
            w, l = same.get(lab, [0, 0])
            rows.append(f"<tr><td class='l'>{lab}</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>")
        tw = sum(v[0] for v in same.values())
        tl = sum(v[1] for v in same.values())
        rows.append(f"<tr class='bh'><td class='l'>All same-side games</td>{wl_cells(tw, tl)}<td>{sample(tw + tl)}</td></tr>")
        out += table(["Smaller gap", "Games", "Won", "Win %", "95% range", "Sample"], rows)
        rows = []
        for k, nm in names:
            for lab, dd in (("Models on opposite sides", opp), (f"Opposite sides, both gaps {tg.MODEL_GAP[mk]:g}+", both_big)):
                w, l = dd.get(k, [0, 0])
                rows.append(f"<tr><td class='l'>{lab} · {nm}'s side</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>")
        out += ("<h3>The models disagree</h3>" + table(["Group", "Games", "Won", "Win %", "95% range", "Sample"], rows)
                + "</details>")
    return out



# ---------------------------------------------------------------- B5. distance between the two models' own numbers
DIST_BANDS = (("0-1.9", 2), ("2-3.9", 4), ("4-5.9", 6), ("6-8.9", 9), ("9+", None))


def _dband(x):
    for lab, up in DIST_BANDS:
        if up is None or x < up:
            return lab


def model_distance(games, projs):
    out = ""
    for mk, title in (("spread", "Spread"), ("total", "Total")):
        opp = defaultdict(lambda: [[0, 0], [0, 0]])      # band -> [WarrenNolan side W-L, Haslametrics side W-L]
        same = defaultdict(lambda: [0, 0])               # band -> shared side W-L
        for g in games:
            c = g["cs"] if mk == "spread" else g["ct"]
            pr = projs.get(g["slug"]) or {}
            pw, ph = pr.get("warren"), pr.get("haslam")
            if not pw or not ph or not c:
                continue
            key = "proj_total" if mk == "total" else "spread_away"
            vw, vh = tg._num(pw.get(key)), tg._num(ph.get(key))
            mw, mh = _model_side(mk, g, c, pw), _model_side(mk, g, c, ph)
            if vw is None or vh is None or not mw or not mh:
                continue
            b = _dband(abs(vw - vh))
            cw, ch = _graded(mk, g, c, mw[1]), _graded(mk, g, c, mh[1])
            if cw is None or ch is None:
                continue
            if mw[1] == mh[1]:
                same[b][0 if cw else 1] += 1
            else:
                opp[b][0][0 if cw else 1] += 1
                opp[b][1][0 if ch else 1] += 1
        r1, r2 = [], []
        for lab, _ in DIST_BANDS:
            (ww, wl), (hw, hl) = opp[lab] if lab in opp else ([0, 0], [0, 0])
            n = ww + wl
            if n:
                r1.append(f"<tr><td class='l'>{lab}</td><td>{n}</td><td>{ww}-{wl}</td><td>{100 * ww / n:.0f}%</td>"
                          f"<td>{hw}-{hl}</td><td>{100 * hw / n:.0f}%</td><td>{sample(n)}</td></tr>")
            sw, sl = same.get(lab, [0, 0])
            r2.append(f"<tr><td class='l'>{lab}</td>{wl_cells(sw, sl)}<td>{sample(sw + sl)}</td></tr>")
        out += (f"<details class='sec'><summary class='big'>{title}: distance between the two models</summary>"
                "<p class='sub'>Distance = how far apart WarrenNolan's and Haslametrics' own numbers are, in points. Graded "
                f"against the closing {mk}. Bands are fixed in advance. Games where either model had no projection are left out.</p>"
                "<h3>Models on opposite sides</h3>"
                + table(["Distance", "Games", "WarrenNolan's side", "Win %", "Haslametrics's side", "Win %", "Sample"],
                        r1 or ["<tr><td class='l' colspan='7'>None yet</td></tr>"])
                + "<h3>Models on the same side</h3><p class='sub'>Graded: the shared side.</p>"
                + table(["Distance", "Games", "Won", "Win %", "95% range", "Sample"], r2) + "</details>")
    return out


# ---------------------------------------------------------------- C. every card tag against every other tag
def cross_reference(games, outcome):
    inst = []
    for g in games:
        one = []
        for m, key in (("spread", "cs"), ("total", "ct")):
            c = g[key]
            if not c:
                continue
            for t in c["tags"]:
                if t["card"]:
                    one.append((m, t["code"], outcome(m, g["res"], c["close"], t["side_a"])))
        if one:
            inst.append(one)
    name = {c: f"{tg.TAGS[c][1]} {tg.TAGS[c][2]}" for c in tg.TAGS}
    single = defaultdict(list)
    pair = defaultdict(lambda: [[], []])
    for one in inst:
        for m, c, o in one:
            single[(m, c)].append(o)
        for i in range(len(one)):
            for j in range(i + 1, len(one)):
                a, b = one[i], one[j]
                if (a[0], a[1]) == (b[0], b[1]):
                    continue
                if (a[0], a[1]) > (b[0], b[1]):
                    a, b = b, a
                pair[((a[0], a[1]), (b[0], b[1]))][0].append(a[2])
                pair[((a[0], a[1]), (b[0], b[1]))][1].append(b[2])
    rows = []
    for k, v in sorted(single.items(), key=lambda x: -len(x[1])):
        w, l = tally(v)
        if w + l < 8:
            continue
        rows.append(f"<tr><td class='l'>{k[0].title()} · {name[k[1]]}</td><td>{w + l}</td><td>{w}-{l} ({100 * w / (w + l):.0f}%)</td>"
                    f"<td>{l}-{w} ({100 * l / (w + l):.0f}%)</td></tr>")
    out = ("<h3>Each card tag: bet it or fade it</h3><p class='sub'>Bet = the side the tag points to beat the closing line. "
           "Fade = the other side did. Fading is the mirror image, so it only helps if the bet side is clearly below 50%.</p>"
           + table(["Tag", "Games", "Bet", "Fade"], rows))
    prow, tested, edge = [], 0, 0
    for k, (oa, ob) in sorted(pair.items(), key=lambda x: -len(x[1][0])):
        for idx, (key_, o, other) in enumerate(((k[0], oa, k[1]), (k[1], ob, k[0]))):
            w, l = tally(o)
            if w + l < 10:
                continue
            lo, hi = wil(w, w + l)
            tested += 1
            edge += 1 if (lo > BREAK_EVEN or hi < 1 - BREAK_EVEN) else 0
            prow.append(f"<tr><td class='l'>{key_[0].title()} · {name[key_[1]]}<br><small>when with {other[0]} · {name[other[1]]}</small></td>"
                        f"{wl_cells(w, l)}</tr>")
    out += ("<h3>Tag pairs on the same game</h3><p class='sub'>One row per tag in each pair, graded for its own side. "
            "Pairs can sit in different markets or on opposite sides.</p>"
            + table(["Tag, with partner", "Games", "Bet", "Win %", "95% range"], prow[:40] or ["<tr><td class='l'>Nothing with 10+ games yet</td></tr>"]))
    out += (f"<p class='note'><b>Luck check:</b> {tested} pair records have 10+ games, and {edge} have a 95% range fully above "
            f"52.4% or below 47.6%. About {tested * 0.05:.1f} would look that way by luck alone. Looking at this many "
            "pairs, the best-looking one is expected to be luck until it keeps holding on new games.</p>")
    return out


# ---------------------------------------------------------------- D. the watch pair, graded forward only
def watch_pair(games, outcome):
    rows, sp, tf = [], [], []
    for g in games:
        if g["tip"].strftime("%Y-%m-%d") < WATCH_START or not g["cs"] or not g["ct"]:
            continue
        w = [t for t in g["cs"]["tags"] if t["code"] == "mwarren"]
        gp = [t for t in g["ct"]["tags"] if t["code"] == "gap"]
        if not w or not gp:
            continue
        so = outcome("spread", g["res"], g["cs"]["close"], w[0]["side_a"])
        to = outcome("total", g["res"], g["ct"]["close"], gp[0]["side_a"])
        sp.append(so)
        tf.append("win" if to == "loss" else ("loss" if to == "win" else "push"))
    sw, sl = tally(sp)
    fw, fl = tally(tf)
    both_w, both_l = sw + fw, sl + fl
    n = len(sp)
    status = (f"{n} of {WATCH_GOAL} games so far" if n < WATCH_GOAL else f"{n} games, past the {WATCH_GOAL}-game mark")
    rows = [f"<tr><td class='l'>Take the WarrenNolan spread chip's side</td>{wl_cells(sw, sl)}</tr>",
            f"<tr><td class='l'>Fade the total money-outweighs-bets chip's side</td>{wl_cells(fw, fl)}</tr>",
            f"<tr><td class='l'>Both together (one bet each)</td>{wl_cells(both_w, both_l)}</tr>"]
    return ("<h3>Watch pair (graded forward only)</h3><p class='sub'>Rule written Dec 2 and not changed: when the WarrenNolan "
            f"spread gap chip and the total money-outweighs-bets chip are on the same game, grade the spread chip's side "
            f"and the opposite of the total chip's side. Games from {WATCH_START} on only. {status}. It is only worth "
            f"taking seriously if it is still above about 55% after {WATCH_GOAL} games.</p>"
            + table(["Rule", "Games", "Record", "Win %", "95% range"], rows))


def swing_pair(games, outcome):
    """Rule written Dec 4 and not changed: when the spread money-swing chip and the spread WarrenNolan chip are on the
    same game, take WarrenNolan's side (which fades the swing when they disagree). Games from SWING_START on only."""
    grp = {"agree": [], "disagree": [], "wn_fav": [], "wn_dog": [], "swing_fav_disagree": []}
    for g in games:
        c = g["cs"]
        if g["tip"].strftime("%Y-%m-%d") < SWING_START or not c:
            continue
        w = [t for t in c["tags"] if t["code"] == "mwarren"]
        s = [t for t in c["tags"] if t["code"] == "swing"]
        if not w or not s:
            continue
        o = outcome("spread", g["res"], c["close"], w[0]["side_a"])
        same = w[0]["side_a"] == s[0]["side_a"]
        grp["agree" if same else "disagree"].append(o)
        grp["wn_fav" if w[0]["dir"] == "Favorite" else "wn_dog"].append(o)
        if not same and s[0]["dir"] == "Favorite":
            grp["swing_fav_disagree"].append(o)
    dog = []                                        # separate forward rule: any spread money-swing chip on the underdog
    for g in games:
        c = g["cs"]
        if g["tip"].strftime("%Y-%m-%d") < SWING_START or not c:
            continue
        for t in c["tags"]:
            if t["code"] == "swing" and t["dir"] == "Underdog":
                dog.append(outcome("spread", g["res"], c["close"], t["side_a"]))
    allo = grp["agree"] + grp["disagree"]
    n = len([x for x in allo if x != "push"])
    status = (f"{n} of {WATCH_GOAL} games so far" if n < WATCH_GOAL else f"{n} games, past the {WATCH_GOAL}-game mark")
    lab = [("All games: take WarrenNolan's side", allo),
           ("Tags agree (same side)", grp["agree"]),
           ("Tags disagree (WarrenNolan side = fade the swing)", grp["disagree"]),
           ("&nbsp;&nbsp;of which: swing on the favorite, WarrenNolan on the dog", grp["swing_fav_disagree"]),
           ("WarrenNolan on the favorite", grp["wn_fav"]),
           ("WarrenNolan on the underdog", grp["wn_dog"])]
    rows = [f"<tr><td class='l'>{t}</td>{wl_cells(*tally(o))}</tr>" for t, o in lab]
    dw, dl = tally(dog)
    dstat = f"{dw + dl} of {WATCH_GOAL} games so far" if dw + dl < WATCH_GOAL else f"{dw + dl} games, past the {WATCH_GOAL}-game mark"
    rows.append("<tr><td class='l' colspan='5'><b>Separate rule: \U0001F30A money swing on the underdog</b> (written Dec 4, "
                f"any game, with or without a model chip; {dstat}; first look through Dec 4: 22-9 on the underdog)</td></tr>")
    rows.append(f"<tr><td class='l'>Take the underdog the money swung toward</td>{wl_cells(dw, dl)}</tr>")
    return ("<h3>Swing pair (graded forward only)</h3><p class='sub'>Rule written Dec 4 and not changed: when the spread "
            "\U0001F30A money-swing chip and the spread \U0001F4CA WarrenNolan chip are on the same game, take WarrenNolan's "
            f"side. Games from {SWING_START} on only. {status}. First look before the rule (through Dec 4, chosen after "
            "looking): WarrenNolan side 16-4; agree 9-2, disagree 7-2; WarrenNolan dog with a swing chip 13-2. "
            f"Only worth taking seriously if still above about 55% after {WATCH_GOAL} new games.</p>"
            + table(["Rule", "Games", "Record", "Win %", "95% range"], rows))


# ---------------------------------------------------------------- E. situational spots (#13)
def situational(games, tips, teams, results, booklines_path="booklines.csv"):
    # every tracked game (finished or not) gives each team a place in the schedule
    sched = defaultdict(list)
    for slug, tip in tips.items():
        if slug in teams:
            for team in teams[slug]:
                sched[team].append((tip, slug))
    for v in sched.values():
        v.sort()

    def history(team, tip):
        prev = [(t, s) for t, s in sched[team] if t < tip]
        rest = (tip - prev[-1][0]).total_seconds() / 86400 if prev else None
        last5 = 1 + sum(1 for t, _ in prev if tip - t <= timedelta(days=5))
        return prev, rest, last5

    rest_rows, tot_rows, fat_rows, bounce = [0, 0], defaultdict(lambda: [0, 0]), [0, 0], [0, 0]
    known = 0
    for g in games:
        slug, tip, res, cs, ct = g["slug"], g["tip"], g["res"], g["cs"], g["ct"]
        if slug not in teams:
            continue
        away, home = teams[slug]
        pa, ra, la = history(away, tip)
        ph, rh, lh = history(home, tip)
        if cs and cs["close"] is not None and ra is not None and rh is not None:
            known += 1
            v = (res["a"] - res["h"]) + cs["close"]
            if v != 0 and abs(ra - rh) >= 2:
                rester_is_away = ra > rh
                rest_rows[0 if (v > 0) == rester_is_away else 1] += 1
        if ct and ra is not None and rh is not None:
            v = (res["a"] + res["h"]) - ct["close"]
            if v != 0:
                cls = ("A team played within the last 2 days" if min(ra, rh) <= 2
                       else "Both teams had 3+ days of rest")
                tot_rows[cls][0 if v > 0 else 1] += 1
        if cs:
            v = (res["a"] - res["h"]) + cs["close"]
            if v != 0:
                for team, plays_away, n5 in ((away, True, la), (home, False, lh)):
                    if n5 >= 3:
                        fat_rows[0 if (v > 0) == plays_away else 1] += 1
                # home bounce-back: the home team's last tracked game was a home loss by 15+
                if ph:
                    last_slug = ph[-1][1]
                    lr = results.get(last_slug)
                    if lr and last_slug in teams and teams[last_slug][1] == home and lr["h"] - lr["a"] <= -15:
                        bounce[0 if v < 0 else 1] += 1
    out = ("<p class='sub'>Rest and schedule are worked out from the games the tracker has seen (since late November), so "
           f"a team's earlier games are missing for part of the sample. Rest known for both teams in {known} games. "
           "Rules fixed in advance: rest advantage means 2+ more days than the opponent; fatigue means the team's "
           "third tracked game in five days.</p>")
    rows = [f"<tr><td class='l'>Team with 2+ more days of rest covered the spread</td>{wl_cells(*rest_rows)}<td>{sample(sum(rest_rows))}</td></tr>",
            f"<tr><td class='l'>A team on its 3rd game in 5 days covered the spread</td>{wl_cells(*fat_rows)}<td>{sample(sum(fat_rows))}</td></tr>",
            f"<tr><td class='l'>Home team off a home loss by 15+ covered the spread</td>{wl_cells(*bounce)}<td>{sample(sum(bounce))}</td></tr>"]
    for k in ("A team played within the last 2 days", "Both teams had 3+ days of rest"):
        w, l = tot_rows[k]
        rows.append(f"<tr><td class='l'>Went Over the total: {k.lower()}</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>")
    out += table(["Spot", "Games", "Record", "Win %", "95% range", "Sample"], rows)
    # conference vs non-conference, from the ESPN feed (saved only since the book-line fallback went in)
    conf = {}
    if os.path.exists(booklines_path):
        for r in csv.DictReader(open(booklines_path, encoding="utf-8-sig")):
            if r.get("conf") in ("1", "0"):
                conf[r["slug"]] = r["conf"] == "1"
    crow = defaultdict(lambda: {"ou": [0, 0], "dog": [0, 0]})
    for g in games:
        if g["slug"] not in conf:
            continue
        lab = "Conference games" if conf[g["slug"]] else "Non-conference games"
        if g["ct"]:
            v = (g["res"]["a"] + g["res"]["h"]) - g["ct"]["close"]
            if v != 0:
                crow[lab]["ou"][0 if v > 0 else 1] += 1
        if g["cs"]:
            dc = dog_cover(g["res"], g["cs"]["close"])
            if dc is not None:
                crow[lab]["dog"][0 if dc else 1] += 1
    out += ("<p class='sub'>Conference flag: the ESPN feed marks conference games, saved from the day the book-line fallback "
            f"went in. {len(conf)} games have it so far, so this stays thin for a while.</p>")
    if conf:
        rows2 = []
        for lab in ("Conference games", "Non-conference games"):
            rows2.append(f"<tr><td class='l'>{lab}: went Over</td>{wl_cells(*crow[lab]['ou'])}</tr>")
            rows2.append(f"<tr><td class='l'>{lab}: underdog covered</td>{wl_cells(*crow[lab]['dog'])}</tr>")
        out += table(["Group", "Games", "Record", "Win %", "95% range"], rows2)
    return "<h3>Situational spots</h3>" + out


def section(data, results, tips, projs, teams, outcome):
    games = collect(data, results, tips, projs)
    parts = []
    for fn in (lambda: cross_market(games, outcome), lambda: ml_vs_spread(games), lambda: spread_report.section(games), lambda: ml_cover(games), lambda: model_gaps(games, projs), lambda: model_distance(games, projs), lambda: alignment(games),
               lambda: cross_reference(games, outcome), lambda: watch_pair(games, outcome), lambda: swing_pair(games, outcome),
               lambda: situational(games, tips, teams, results)):
        try:
            parts.append(fn())
        except Exception as e:                       # one table failing must not take the rest of the report down
            print("combinations table skipped:", repr(e)[:160])
    body = "".join(parts)
    return ("<details class='sec'><summary class='big'>Combinations and situational spots</summary>"
            f"<p class='sub'>{len(games)} finished games. Every table is graded against the closing line, with the rules "
            "written before looking at results. Treat anything under about 100 games as a question, not an answer.</p>"
            + body + "</details>")
