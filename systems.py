"""Named betting systems, written down in advance and tracked two ways: a backtest on games before the system was added,
and a forward record on games after. Counts only; a card says when a game fits a system, never what to do about it.
Last game = the team's most recent game that this tracker saw, so a game we missed is not counted."""
import html
import json
import os
from collections import defaultdict
from datetime import datetime, timezone, timedelta

import model_pair
from glance import wilson

STATS_OUT = "docs/systems.json"
ET = timezone(timedelta(hours=-5))
MIN_FWD, MIN_WIN, BREAK_EVEN = 50, 55.0, 52.4          # the bar, fixed in advance
ADDED = datetime(2026, 12, 10, 0, 0, tzinfo=ET)        # games from here on count as forward

SYSTEMS = [
    {"id": "away_dog_7_15", "name": "Visiting underdogs +7 to +15.5, same conference",
     "short": "Away dog +7 to +15.5", "side": "away", "need_conf": True, "lo": 7.0, "hi": 15.5, "last": False, "cost": (-130, -101)},
    {"id": "home_fav_after_loss", "name": "Home favorites -2.5 to -8.5, lost and did not cover last game, same conference",
     "short": "Home fav after loss", "side": "home", "need_conf": True, "lo": -8.5, "hi": -2.5, "last": True},
]


def _cost_ok(s, price):
    """price = the American price on the system's side, as text. None when not captured."""
    if not s.get("cost"):
        return True
    try:
        p = float(price)
    except (TypeError, ValueError):
        return None
    return s["cost"][0] <= p <= s["cost"][1]


def fits(s, close, away, home, conf, last, price=None, need_price=True):
    """True/False/None (None = cannot tell: a needed fact is missing). close = away team's line.
    price: American price on the system's side. need_price False skips the cost check (the backtest has no prices)."""
    if close is None:
        return None
    line = close if s["side"] == "away" else -close          # the line on the system's side
    if not (s["lo"] <= line <= s["hi"]):
        return False
    if s["need_conf"]:
        if conf is None:
            return None
        if not conf:
            return False
    if need_price and s.get("cost"):
        ok = _cost_ok(s, price)
        if ok is None:
            return None
        if not ok:
            return False
    if s["last"]:
        lg = last.get(home if s["side"] == "home" else away)
        if not lg:
            return None
        return bool((not lg[0]) and lg[1] is False)
    return True


def _lasts(games, teams, before=None):
    """{team: (won, covered, tip)} for each team's latest graded game strictly before `before` (or overall)."""
    out = {}
    for g in sorted(games, key=lambda g: g["tip"]):
        if before is not None and g["tip"] >= before:
            break
        c, res, tm = g.get("cs"), g["res"], teams.get(g["slug"])
        if not c or not tm:
            continue
        cvA = model_pair._graded("spread", res, c, True)
        for team, is_away in ((tm[0], True), (tm[1], False)):
            won = (res["a"] > res["h"]) if is_away else (res["h"] > res["a"])
            cov = cvA if is_away else (None if cvA is None else (not cvA))
            out[team] = (won, cov, g["tip"])
    return out


def records(games, teams, conf, prices=None):
    prices = prices or {}
    out = {s["id"]: {"back": [0, 0], "fwd": [0, 0]} for s in SYSTEMS}
    ordered = sorted(games, key=lambda g: g["tip"])
    last = {}
    for g in ordered:
        c, res, tm = g.get("cs"), g["res"], teams.get(g["slug"])
        if c and tm and c["close"] != 0:
            cvA = model_pair._graded("spread", res, c, True)
            for s in SYSTEMS:
                fwd = g["tip"] >= ADDED
                pr = prices.get(g["slug"]) or {}
                price = pr.get("spread_away_price" if s["side"] == "away" else "spread_home_price")
                if fits(s, c["close"], tm[0], tm[1], conf.get(g["slug"]), last, price, need_price=fwd) is True and cvA is not None:
                    cv = cvA if s["side"] == "away" else (not cvA)
                    out[s["id"]]["fwd" if g["tip"] >= ADDED else "back"][0 if cv else 1] += 1
        if c and tm:                                                  # update each team's last game after grading this one
            cvA = model_pair._graded("spread", res, c, True)
            for team, is_away in ((tm[0], True), (tm[1], False)):
                won = (res["a"] > res["h"]) if is_away else (res["h"] > res["a"])
                cov = cvA if is_away else (None if cvA is None else (not cvA))
                last[team] = (won, cov, g["tip"])
    return {"records": out, "last": {t: [v[0], v[1], v[2].isoformat()] for t, v in last.items()}}


def status(fwd):
    w, l = fwd
    n = w + l
    if n < MIN_FWD:
        return f"still testing: {n} of {MIN_FWD} forward games"
    pct = 100 * w / n
    lo, _ = wilson(w, l)
    return "meets the bar" if (pct >= MIN_WIN and lo >= BREAK_EVEN) else "does not meet the bar"


def _rec(r):
    w, l = r
    n = w + l
    return f"{w}-{l} ({100 * w / n:.0f}%, {n} games)" if n else "no games yet"


def section(games, teams, conf, prices=None):
    data = records(games, teams, conf, prices)
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(data, open(STATS_OUT, "w"))
    rows = ""
    for s in SYSTEMS:
        r = data["records"][s["id"]]
        w, l = r["fwd"]
        lo, hi = wilson(w, l) if w + l else (0, 0)
        rows += (f"<tr><td class='l'>{html.escape(s['name'])}</td><td>{_rec(r['back'])}</td><td>{_rec(r['fwd'])}</td>"
                 f"<td>{('%.0f-%.0f%%' % (lo, hi)) if w + l else '-'}</td><td class='l'>{status(r['fwd'])}</td></tr>")
    return ("<details class='sec'><summary class='big'>Systems: tracked two ways</summary>"
            f"<p class='sub'>Each system was written down before it was graded. Backtest = games before Dec 10, forward = games from Dec 10 on. "
            f"Only the forward record counts toward the bar: at least {MIN_FWD} forward games, a win % of {MIN_WIN:.0f}% or more, and a 95% range "
            f"that stays above break-even ({BREAK_EVEN}% at -110). That bar is strict on purpose. Conference is known for only some games, and "
            "'last game' is the last game this tracker saw, and prices are only captured from Dec 11 on, so the backtest ignores the cost range while forward games must have a captured price. Both rows are thinner than the real system. Adding more systems makes some look good by luck.</p>"
            "<div class='tw'><table><tr><th class='l'>System</th><th>Backtest</th><th>Forward</th><th>Fwd 95% range</th><th class='l'>Status</th></tr>"
            f"{rows}</table></div></details>")


def read_stats():
    try:
        return json.load(open(STATS_OUT, encoding="utf-8"))
    except Exception:
        return {}


def card_note(stats, close, away, home, conf_raw, price_row=None):
    """Short paragraph for a spread block when the game fits a system, else ''."""
    if not stats or close is None or close == 0:
        return ""
    conf = None if conf_raw in (None, "") else (str(conf_raw) == "1")
    last = {t: (v[0], v[1], v[2]) for t, v in (stats.get("last") or {}).items()}
    out = ""
    for s in SYSTEMS:
        pr = price_row or {}
        price = pr.get("spread_away_price" if s["side"] == "away" else "spread_home_price")
        res = fits(s, close, away, home, conf, last, price)
        cost_unknown = False
        if res is None and s.get("cost"):                      # everything but the price fits? then say so
            res = fits(s, close, away, home, conf, last, need_price=False)
            cost_unknown = res is True
        if res is True:
            r = stats["records"][s["id"]]
            team = away if s["side"] == "away" else home
            extra = " The price on this side is not captured yet, so the cost range could not be checked." if cost_unknown else ""
            out += (f"<p class='sides'>\U0001F4CB <b>This game fits a tracked system:</b> {html.escape(s['name'])} "
                    f"(side: {html.escape(team)}). Forward {_rec(r['fwd'])} · backtest {_rec(r['back'])} · {status(r['fwd'])}.{extra}</p>")
    return out


def check(s, close, away, home, conf, last, price):
    """(state, missing): state 'fit' (every condition known and met), 'partial' (nothing contradicts it but some facts are
    missing; missing names them) or None (a known condition fails)."""
    if close is None or close == 0:
        return None, []
    line = close if s["side"] == "away" else -close
    if not (s["lo"] <= line <= s["hi"]):
        return None, []
    missing = []
    if s["need_conf"]:
        if conf is None:
            missing.append("conference")
        elif not conf:
            return None, []
    if s.get("cost"):
        ok = _cost_ok(s, price)
        if ok is None:
            missing.append("price")
        elif not ok:
            return None, []
    if s["last"]:
        lg = last.get(home if s["side"] == "home" else away)
        if not lg:
            missing.append("last game")
        elif not ((not lg[0]) and lg[1] is False):
            return None, []
    return ("partial" if missing else "fit"), missing


def badges(stats, close, away, home, conf_raw, price_row=None):
    """[(short name, 'fit' | 'partial', missing)] for the card's top-right corner."""
    if not stats:
        return []
    conf = None if conf_raw in (None, "") else (str(conf_raw) == "1")
    last = {t: (v[0], v[1], v[2]) for t, v in (stats.get("last") or {}).items()}
    out = []
    for s in SYSTEMS:
        pr = price_row or {}
        price = pr.get("spread_away_price" if s["side"] == "away" else "spread_home_price")
        st, miss = check(s, close, away, home, conf, last, price)
        if st:
            out.append((s["short"], st, miss))
    return out
