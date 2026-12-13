"""Even Money Moneyline: a team priced at exactly 2.00 (+100 or -100). Written down before it was graded.

Price = the DraftKings moneyline in ESPN's feed (booklines.csv), saved about every 15 minutes and frozen at tip-off, so the
last save is the closing price. Counts and records only, no picks. Rule fixed in advance:
  fits       = a team's closing price is exactly 2.00 (graded on that)
  touched    = a team was 2.00 at ANY save before tip-off (first price, history, or closing); a second, looser record
  bar        = at least 50 forward games and a 95% range (Wilson) whose low end is at or above 50% (break-even at 2.00)
"""
import csv
import html
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import systems

ET = ZoneInfo("America/New_York")
ADDED = datetime(2026, 12, 13, 8, 0, tzinfo=ET)
ID, SHORT = "even_money_ml", "Even Money ML 2.00"
NAME = "Even Money Moneyline (a team priced at exactly 2.00)"
MIN_FWD, BREAK_EVEN = 50, 50.0
STATS_OUT = "docs/mlsystem.json"
HIST, BOOK = "ml_history.csv", "booklines.csv"
SRC = "Source reports 65.4% win rate (119-63), 30.8% ROI over the last year; 56.7% so far this season (not our data)."


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def even(x):
    v = _f(x)
    return v is not None and abs(v) == 100


def read_rows():
    book, hist = {}, {}
    if os.path.exists(BOOK):
        for r in csv.DictReader(open(BOOK, encoding="utf-8-sig")):
            book[r["slug"]] = r
    if os.path.exists(HIST):
        for r in csv.DictReader(open(HIST, encoding="utf-8-sig")):
            hist.setdefault(r["slug"], []).append(r)
    return book, hist


def sides_now(bl):
    """['away'|'home'] priced exactly 2.00 at the latest save."""
    return [s for s in ("away", "home") if even((bl or {}).get("ml_" + s))]


def sides_touched(bl, hist):
    out = set()
    for s in ("away", "home"):
        vals = [(bl or {}).get("ml_" + s), (bl or {}).get("first_ml_" + s)] + [h.get("ml_" + s) for h in hist or []]
        if any(even(v) for v in vals):
            out.add(s)
    return out


def records(games, book, hist):
    z = lambda: {"back": [0, 0], "fwd": [0, 0]}
    out = {k: z() for k in ("close", "close_away", "close_home", "touch")}
    for g in sorted(games, key=lambda g: g["tip"]):
        bl, res = book.get(g["slug"]), g.get("res")
        if not bl or not res:
            continue
        aw = res["a"] > res["h"]
        if res["a"] == res["h"]:
            continue
        part = "fwd" if g["tip"] >= ADDED else "back"
        neutral = bl.get("neutral") == "1"
        for s in sides_now(bl):
            won = aw if s == "away" else not aw
            out["close"][part][0 if won else 1] += 1
            if not neutral:
                out["close_" + s][part][0 if won else 1] += 1
        for s in sides_touched(bl, hist.get(g["slug"])):
            won = aw if s == "away" else not aw
            out["touch"][part][0 if won else 1] += 1
    return out


def status(fwd):
    w, l = fwd
    n = w + l
    if n < MIN_FWD:
        return f"still testing: {n} of {MIN_FWD} forward games"
    lo, _ = systems.wilson(w, l)
    return "meets the bar" if lo >= BREAK_EVEN else "does not meet the bar"


def section(games, teams=None):
    book, hist = read_rows()
    data = records(games, book, hist)
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(data, open(STATS_OUT, "w"))
    lab = {"close": "Closing price is 2.00 (the system)", "close_away": "same, road team only (neutral sites left out)",
           "close_home": "same, home team only (neutral sites left out)", "touch": "Touched 2.00 at any save before tip-off (looser)"}
    rows = ""
    for k, name in lab.items():
        r = data[k]
        w, l = r["fwd"]
        lo, hi = systems.wilson(w, l) if w + l else (0, 0)
        rows += (f"<tr><td class='l'>{html.escape(name)}</td><td>{systems._rec(r['back'])}</td><td>{systems._rec(r['fwd'])}</td>"
                 f"<td>{('%.0f-%.0f%%' % (lo, hi)) if w + l else '-'}</td><td class='l'>{status(r['fwd']) if k == 'close' else ''}</td></tr>")
    return ("<details class='sec'><summary class='big'>Even Money Moneyline: tracked two ways</summary>"
            f"<p class='sub'>{html.escape(NAME)}. Price is the DraftKings moneyline in ESPN's feed, last save before tip-off. Backtest = games before Dec 13, "
            f"forward = games from then on (only forward counts). Bar: at least {MIN_FWD} forward games and a 95% range whose low end is at or above "
            f"{BREAK_EVEN:.0f}% (break-even at 2.00). ESPN moneylines are only saved from about Dec 4 and the price history starts Dec 13, so the backtest is thin. "
            f"{html.escape(SRC)}</p><div class='tw'><table><tr><th class='l'>Record</th><th>Backtest</th><th>Forward</th><th>Fwd 95% range</th>"
            f"<th class='l'>Status</th></tr>{rows}</table></div></details>")


def read_stats():
    try:
        return json.load(open(STATS_OUT, encoding="utf-8"))
    except Exception:
        return {}


def badge(bl):
    return f'<span class="badge sys">\U0001F4CB {html.escape(SHORT)}</span>' if sides_now(bl) else ""


def _px(x):
    d = systems._dec(x)
    return f"{d:.2f}" if d else "-"


def today_group(stats, teams, tips, now):
    """<details> group for the Systems box: games still to tip with a team at 2.00 now, and games that touched it earlier."""
    book, hist = read_rows()
    fits, earlier = [], []
    for slug, tp in sorted(((s, t) for s, t in tips.items() if t is not None and t >= now), key=lambda x: x[1]):
        tm, bl = teams.get(slug), book.get(slug)
        if not tm or not bl or not (bl.get("ml_away") and bl.get("ml_home")):
            continue
        name = f"{tm[0]} @ {tm[1]}"
        when = tp.strftime("%a %-I:%M %p")
        nowsides = sides_now(bl)
        neutral = " · neutral site" if bl.get("neutral") == "1" else ""
        both = f"{html.escape(tm[0])} {_px(bl['ml_away'])} / {html.escape(tm[1])} {_px(bl['ml_home'])}"
        if nowsides:
            who = ", ".join(tm[0] if s == "away" else tm[1] for s in nowsides)
            where = " · ".join("road team" if s == "away" else "home team" for s in nowsides)
            fits.append(f"<li><b>fits</b> · {systems._link(name)} <small>{when} ET · {html.escape(who)} at 2.00 ({where}{neutral}) · {both}</small></li>")
        else:
            t = sides_touched(bl, hist.get(slug))
            if t:
                who = ", ".join(tm[0] if s == "away" else tm[1] for s in sorted(t))
                earlier.append(f"<li>{systems._link(name)} <small>{when} ET · {html.escape(who)} was 2.00 earlier · now {both}</small></li>")
    r = stats or {}
    c = r.get("close") or {"back": [0, 0], "fwd": [0, 0]}
    cnt = f"{len(fits)} fit now" + (f", {len(earlier)} touched 2.00 earlier" if earlier else "") if (fits or earlier) else "none today"
    inner = (f"<p class='tn'><small>forward {systems._rec(c['fwd'])} · {status(c['fwd'])}</small> <small>{html.escape(SRC)} "
             "Price is the DraftKings line saved from ESPN's feed; other books can differ.</small></p>"
             + (f"<ul>{''.join(fits)}</ul>" if fits else "<p class='mln'>No team is priced at exactly 2.00 right now.</p>")
             + (f"<p class='mln'>Touched 2.00 earlier, not now (the looser record):</p><ul>{''.join(earlier)}</ul>" if earlier else ""))
    return f"<details class='tgrp'{' open' if len(fits) + len(earlier) <= 4 else ''}><summary><b>{html.escape(NAME)}</b> <small>{cnt}</small></summary>{inner}</details>"
