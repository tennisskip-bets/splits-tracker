"""Moneyline grading for the results report.

Each finished game gives two records, one per side. A side wins or loses outright, so we also show the
return per 1 unit bet at the price, because win % alone says nothing about whether a price paid.
Cutoffs below were chosen before looking at results.
"""
import html
import json
import os

import build_page as bp

MONEY_LEAD = 60      # % of the money a side must hold (same rule as the spread and total tags)
MOVE_PTS = 2.0       # price move that counts: change in implied win probability, in points
SMALL, OK = 30, 100
# closing decimal price bands, fixed before looking at results
PRICE_BANDS = (("under 1.30", 1.30), ("1.30-1.49", 1.50), ("1.50-1.59", 1.60), ("1.60-1.69", 1.70),
               ("1.70-1.79", 1.80), ("1.80-1.89", 1.90), ("1.90-1.99", 2.00), ("2.00-2.09", 2.10),
               ("2.10-2.19", 2.20), ("2.20-2.29", 2.30), ("2.30-2.39", 2.40), ("2.40-2.49", 2.50),
               ("2.50-2.69", 2.70), ("2.70-2.99", 3.00), ("3.00-3.49", 3.50), ("3.50-4.99", 5.00), ("5+", None))


def price_band(close):
    c = round(close, 2)                                   # band on the price as it is displayed
    for label, upper in PRICE_BANDS:
        if upper is None or c < upper:
            return label


def dec(american):
    if american is None or american == 0:
        return None
    return 1 + american / 100 if american > 0 else 1 + 100 / abs(american)


def side_records(snaps, tip, res):
    """Two records (away, home) for one finished game, or [] when the odds were not saved."""
    pre = [s for s in snaps if (tip is None or s["t"] < tip) and s["line"] is not None and s.get("line_b") is not None]
    if not pre:
        return []
    f, c = pre[0], pre[-1]
    fa, fh, ca, ch = dec(f["line"]), dec(f["line_b"]), dec(c["line"]), dec(c["line_b"])
    if None in (fa, fh, ca, ch) or res["a"] == res["h"]:
        return []
    pm = [s for s in pre if s["money"] is not None]
    m_a = pm[-1]["money"] if pm else None
    out = []
    for away in (True, False):
        first_o, close_o = (fa, ca) if away else (fh, ch)
        other_close = ch if away else ca
        won = (res["a"] > res["h"]) == away
        money = None if m_a is None else (m_a if away else 100 - m_a)
        shift = 100 * (1 / close_o - 1 / first_o)      # + means the price shortened (side got more likely)
        rel = "toward" if shift >= MOVE_PTS else ("away" if shift <= -MOVE_PTS else "flat")
        if abs(close_o - other_close) < 0.005:
            continue                                     # a true pick'em has no favorite to compare against
        out.append({"dir": "Favorite" if close_o < other_close else "Underdog", "rel": rel, "money": money,
                    "won": won, "close": close_o, "first": first_o, "away": away})
    return out


def groups(recs):
    """(title, filter) pairs. Every group is shown split into favorites and underdogs."""
    led = lambda r: r["money"] is not None and r["money"] >= MONEY_LEAD
    return [
        ("All sides (baseline)", lambda r: True),
        ("Price moved toward the side", lambda r: r["rel"] == "toward"),
        ("Price moved away from the side", lambda r: r["rel"] == "away"),
        (f"Reverse: {MONEY_LEAD}%+ of the money, price moved away", lambda r: led(r) and r["rel"] == "away"),
        (f"With the money: {MONEY_LEAD}%+ of the money, price moved toward", lambda r: led(r) and r["rel"] == "toward"),
        (f"{MONEY_LEAD}%+ of the money, price flat", lambda r: led(r) and r["rel"] == "flat"),
    ]


def line(label, items, cls=""):
    n = len(items)
    if not n:
        return ""
    w = sum(1 for r in items if r["won"])
    be = 100 * sum(1 / r["close"] for r in items) / n
    uc = sum((r["close"] - 1) if r["won"] else -1 for r in items)
    uf = sum((r["first"] - 1) if r["won"] else -1 for r in items)
    smp = "small" if n < SMALL else ("growing" if n < OK else "ok")
    return (f"<tr class='{cls}'><td class='l'>{label}</td><td>{n}</td><td>{w}</td><td>{100 * w / n:.1f}%</td>"
            f"<td>{be:.1f}%</td><td>{100 * w / n - be:+.1f}</td><td>{uc:+.1f}</td><td>{uc / n:+.2f}</td>"
            f"<td>{uf / n:+.2f}</td><td>{smp}</td></tr>")


STATS_OUT = "docs/mlstats.json"


def write_stats(recs):
    """Per group and direction: [sides, won, return per bet at close, break-even %] for the moneyline card notes."""
    out = {}
    for title, fn in groups(recs):
        for d in ("Favorite", "Underdog"):
            items = [r for r in recs if fn(r) and r["dir"] == d]
            n = len(items)
            if not n:
                continue
            w = sum(1 for r in items if r["won"])
            u = sum((r["close"] - 1) if r["won"] else -1 for r in items) / n
            out[f"{title}|{d}"] = [n, w, round(u, 3), round(100 * sum(1 / r["close"] for r in items) / n, 1)]
    for band, _ in PRICE_BANDS:
        for rel in ("all", "toward", "away", "flat"):
            items = [r for r in recs if price_band(r["close"]) == band and (rel == "all" or r["rel"] == rel)]
            n = len(items)
            if n:
                w = sum(1 for r in items if r["won"])
                u = sum((r["close"] - 1) if r["won"] else -1 for r in items) / n
                out[f"price|{band}|{rel}"] = [n, w, round(u, 3), round(100 * sum(1 / r["close"] for r in items) / n, 1)]
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(out, open(STATS_OUT, "w"))


def read_stats():
    try:
        return json.load(open(STATS_OUT, encoding="utf-8"))
    except Exception:
        return {}


def game_note(snaps, tip, away_name, home_name, stats):
    """HTML lines for a moneyline card: which report groups each side falls into and how they have done."""
    recs = side_records(snaps, tip, {"a": 1, "h": 0})
    lines = []
    for r in recs:
        who = away_name if r["away"] else home_name
        for title, fn in groups(recs)[1:]:                   # skip the all-sides baseline
            if not fn(r):
                continue
            n, w, u, be = stats.get(f"{title}|{r['dir']}", [0, 0, 0, 0])
            hist = (f"{n} sides, won {w} ({100 * w / n:.0f}%), {u:+.2f} per bet at the close (needs {be:.0f}% to break even)"
                    + (" · small sample" if n < SMALL else "")) if n else "no graded games yet"
            lines.append(f"<b>{html.escape(who)}</b> ({r['dir'].lower()}): {html.escape(title)} - {hist}")
        band = price_band(r["close"])
        for rel, text in (("all", "all sides"), (r["rel"], f"price {'moved toward' if r['rel'] == 'toward' else 'moved away' if r['rel'] == 'away' else 'flat'}")):
            if rel == "all" or r["rel"] != "all":
                n, w, u, be = stats.get(f"price|{band}|{rel}", [0, 0, 0, 0])
                hist = (f"{n} sides, won {w} ({100 * w / n:.0f}%), {u:+.2f} per bet at the close (needs {be:.0f}% to break even)"
                        + (" · small sample" if n < SMALL else "")) if n else "no graded games yet"
                lines.append(f"<b>{html.escape(who)}</b> (closing price in {band}): {text} - {hist}")
    return lines


def _plain(title, d, who_dir):
    """Plain-language row label for a report group, written for the side's role (favorite or underdog)."""
    pl = f"{who_dir}s"
    return {
        "Price moved toward the side": f"{pl} whose price moved toward them",
        "Price moved away from the side": f"{pl} whose price moved away from them",
    }.get(title) or (
        f"{pl} with {MONEY_LEAD}%+ of the money, price moved away (a reverse move)" if title.startswith("Reverse") else
        f"{pl} with {MONEY_LEAD}%+ of the money, price moved toward them" if title.startswith("With the money") else
        f"{pl} with {MONEY_LEAD}%+ of the money, price flat" if "price flat" in title else title)


def _row(label, st, bold=False, tag_small=False):
    n, w, u, be = st
    if not n:
        return f"<tr><td class='l'>{label}</td><td colspan='5'>no graded games yet</td></tr>"
    if tag_small and n < SMALL:
        label += " <small>(small sample)</small>"
    t = (lambda x: f"<b>{x}</b>") if bold else (lambda x: x)
    return (f"<tr><td class='l'>{t(label)}</td><td>{t(n)}</td><td>{t(w)}</td><td>{t(f'{100 * w / n:.0f}%')}</td>"
            f"<td>{t(f'{be:.0f}%')}</td><td>{t(f'{u:+.2f}')}</td></tr>")


def game_chips(snaps, tip, away_name, home_name, stats):
    """Tap-to-open chip per side with a small table of the report groups the side falls into, or ''."""
    recs = side_records(snaps, tip, {"a": 1, "h": 0})
    out = ""
    for r in recs:
        who = away_name if r["away"] else home_name
        band = price_band(r["close"])
        move = {"toward": "moved toward them", "away": "moved away from them", "flat": "stayed flat"}[r["rel"]]
        items = [(f"All sides priced {band}", stats.get(f"price|{band}|all", [0, 0, 0, 0])),
                 (f"Sides priced {band} whose price {move}", stats.get(f"price|{band}|{r['rel']}", [0, 0, 0, 0]))]
        for title, fn in groups(recs)[1:]:
            if fn(r):
                items.append((html.escape(_plain(title, r["dir"], r["dir"])), stats.get(f"{title}|{r['dir']}", [0, 0, 0, 0])))
        rows = "".join(_row(lab, st, bold=(i == len(items) - 1 and len(items) > 1), tag_small=True)
                       for i, (lab, st) in enumerate(items))
        intro = (f"<p class='mln' style='margin:0 0 4px'>{html.escape(who)} is in all {len(items)} groups below. "
                 "The bottom row (bold) has the most conditions, so it is the closest match to this game.</p>"
                 if len(items) > 1 else "")
        n, w, u, be = stats.get(f"price|{band}|all", [0, 0, 0, 0])
        head = (f"{n} sides at this price: won {w} ({100 * w / n:.0f}%) · needs {be:.0f}%"
                + (" · small sample" if n < SMALL else "")) if n else "no graded games yet"
        out += (f'<details class="tgd"><summary class="tg">\U0001F4B5 {html.escape(who)} \u00b7 {r["dir"].lower()} \u00b7 '
                f'price {r["close"]:.2f}<small> {head}</small></summary><div class="tgx">{intro}'
                "<table class='mlt'><tr><th class='l'>Past sides in this group</th><th>Sides</th><th>Won</th><th>Win %</th>"
                f"<th>Needs*</th><th>Profit per 1 bet**</th></tr>{rows}</table>"
                "<p class='mln'>* The win % at which betting every side in the group would break even at its closing price. "
                "** Average profit if you bet 1 unit on each side in the group at its closing price. Prices are decimal. "
                "Groups with fewer than 30 sides are small samples.</p></div></details>")
    return out



def section(rows_by_slug, results, tips):
    recs = []
    for slug, mk in rows_by_slug.items():
        res, tip = results.get(slug), tips.get(slug)
        if not res or "moneyline" not in mk:
            continue
        recs += side_records(bp.prep(mk["moneyline"]), tip, res)
    write_stats(recs)
    games = len(recs) // 2
    body = ""
    for title, fn in groups(recs):
        sub = [r for r in recs if fn(r)]
        body += line(f"<b>{html.escape(title)}</b>", sub, "bh")
        for d in ("Favorite", "Underdog"):
            body += line("&nbsp;&nbsp;" + d, [r for r in sub if r["dir"] == d])
    pbody = ""
    for band, _ in PRICE_BANDS:
        pr = [r for r in recs if price_band(r["close"]) == band]
        if not pr:
            continue
        pbody += line(f"<b>Closing price {band}</b>", pr, "bh")
        for rel, text in (("toward", "Price moved toward"), ("flat", "Price flat"), ("away", "Price moved away")):
            pbody += line("&nbsp;&nbsp;" + text, [r for r in pr if r["rel"] == rel])
    head = ("<tr><th class='l'>Group</th><th>Sides</th><th>Won</th><th>Win %</th><th>Break-even</th>"
            "<th>vs B/E</th><th>Units</th><th>Per bet</th><th>Per bet at first price</th><th>Sample</th></tr>")
    return (
        "<details class='sec' id='moneyline'><summary class='big'>Moneyline</summary>"
        f"<p class='sub'>{games} finished games with saved odds (saving began Nov 29). Each game gives two rows, one "
        "per side. <b>Break-even</b> is the win % a side needs at its closing decimal price (1 divided by the odds). "
        "<b>Units</b> is profit if you bet 1 unit on every side in the group at the closing price; <b>Per bet</b> divides "
        "that by the number of sides. A price moves &ldquo;toward&rdquo; a side when its implied win chance rises "
        f"{MOVE_PTS:g}+ points between the first price we saw and the close.</p>"
        f"<div class='tw'><table>{head}{body or '<tr><td class=l colspan=10>No graded games yet</td></tr>'}</table></div>"
        "<h3>By closing price</h3><p class='sub'>The same sides grouped by the decimal price they closed at, so a 2.10 "
        "favorite-sized underdog is not pooled with a 4.00 long shot. Bands were fixed before looking at results.</p>"
        f"<div class='tw'><table>{head}{pbody or '<tr><td class=l colspan=10>No graded games yet</td></tr>'}</table></div>"
        "<p class='note'>Every number here is small-sample until each row is in the hundreds. Games where both sides "
        "closed at the same price are left out. Favorites win most of the time and still can lose money, so look at "
        "Per bet and not just Win %.</p></details>")
