"""Named betting systems, written down in advance and tracked two ways: a backtest on games before the system was added,
and a forward record on games after. Counts only; a card says when a game fits a system, never what to do about it.
Last game = the team's most recent game that this tracker saw, so a game we missed is not counted."""
import html
import re
import json
import os
from datetime import datetime, timezone, timedelta

import model_pair
from glance import wilson

STATS_OUT = "docs/systems.json"
ET = timezone(timedelta(hours=-5))
MIN_FWD, MIN_WIN, BREAK_EVEN = 50, 55.0, 52.4          # the bar, fixed in advance
D10, D11, D12, D17 = (datetime(2026, 12, 10, 0, 0, tzinfo=ET), datetime(2026, 12, 11, 0, 0, tzinfo=ET),
                      datetime(2026, 12, 12, 0, 0, tzinfo=ET), datetime(2026, 12, 17, 0, 0, tzinfo=ET))

# side: 'away' | 'home' | 'dog' (whichever team is the underdog). lo/hi are the line on that team, e.g. home favorite -8.5 to -2.5.
# conf: 'same' | 'non' | None. cost: American price range on the system's side, or None. last: lost and did not cover last game.
SYSTEMS = [
    {"id": "ats_dog_9_15", "short": "ATS Dog 9.5-15", "added": D11,
     "name": "Against the Spread Underdog by 9.5 to 15 pts",
     "side": "dog", "lo": 9.5, "hi": 15.0, "conf": None, "cost": (-130, -101), "last": False,
     "src": "Source reports 56.6% hit rate, 7.8% ROI, +67.3u from last season to now; 2026 season so far 49.6%, -6.4u (not our data)."},
    {"id": "low_vig_road_dog", "short": "Low Vig Road Dog 7.5-12.5", "added": D11,
     "name": "Low Vig Point Spread Road Underdog by 7.5 to 12.5 pts (same conference)",
     "side": "away", "lo": 7.5, "hi": 12.5, "conf": "same", "cost": (-130, -101), "last": False,
     "src": "Source reports 57.34% (375-279-2, 656 bets), 9.18% ROI, +60.01u (not our data; time period not shown)."},
    {"id": "fade_home_fav_after_loss", "short": "Road Dog +2.5-8.5 vs Home Fav after loss", "added": D11,
     "name": "Road Underdog +2.5 to +8.5 at a home favorite (same conference) that lost and did not cover its last game",
     "side": "away", "lo": 2.5, "hi": 8.5, "conf": "same", "cost": None, "last": True, "last_of": "home",
     "src": "This tracks the road underdog, which is the opposite side of the source's system 'Home Point Spread Favorite favored by 2.5 to 8.5 pts after a loss and failing to cover'. "
            "Source reports that home-favorite side at 46.8% and -34.7u over the last year, and 33.3% and -5.5u so far this season (not our data)."},
    {"id": "low_vig_road_fav", "short": "Home Dog vs Low Vig Road Fav", "added": D12,
     "name": "Home Underdog hosting a road favorite priced 1.77 to 1.99 (same conference)",
     "side": "home", "lo": 0.5, "hi": 99.0, "conf": "same", "cost": (-130, -101), "cost_of": "away", "last": False,
     "src": "This tracks the home underdog, the opposite side of the source's system 'Low Vig Point Spread Favorite, visiting team, price -130 to -101 (1.77 to 1.99), same conference'. "
            "Source reports that road-favorite side at 47.96% and -100.52u over the last year, and 51.72% and -0.17u so far this season (not our data). "
            "The opposite side of 47.96% is 52.04% before ties, only about break-even at these prices; the units on one side do not flip to the other."},
    {"id": "low_vig_road_dog_95_13", "short": "Low Vig Road Dog 9.5-13", "added": D17,
     "name": "Low Vig Point Spread Road Underdog by 9.5 to 13 pts",
     "side": "away", "lo": 9.5, "hi": 13.0, "conf": None, "cost": (-130, -101), "last": False,
     "src": "Source reports 56.3% (395-306-2), 7.6% ROI, +53.5u over the last year; '26 season so far 55.0% (104-85-1), 5.0% ROI, +9.4u (not our data). No conference filter."},
    {"id": "ats_road_dog_7_155", "short": "ATS Road Dog 7-15.5 (same conf)", "added": D17,
     "name": "Against the Spread Road Underdog by 7 to 15.5 pts (same conference)",
     "side": "away", "lo": 7.0, "hi": 15.5, "conf": "same", "cost": (-130, -101), "last": False,
     "src": "Source reports 55.83% (517-409-5, 931 bets), 6.63% ROI, +61.35u (not our data; time period not shown)."},
    {"id": "low_vig_road_dog_125_13", "short": "Low Vig Road Dog 12.5-13", "added": D17,
     "name": "Low Vig Favorites Point Spread: road underdog by 12.5 to 13 pts",
     "side": "away", "lo": 12.5, "hi": 13.0, "conf": None, "cost": (-130, -101), "last": False,
     "src": "Source reports 61.9% (91-56-1, 148 bets), 18.1% ROI, +26.61u (not our data; time period not shown in the screenshot). Only two line values, so few games."},
]


# What the source reports (win %), for the key. S3 and S4 track the opposite side of the source's system, so those
# percentages are flipped (100 minus the source's number, before ties) and marked as such.
SRC_PCT = {"ats_dog_9_15": "57%", "low_vig_road_dog": "57%", "fade_home_fav_after_loss": "53%*", "low_vig_road_fav": "52%*",
           "low_vig_road_dog_95_13": "56%", "ats_road_dog_7_155": "56%", "low_vig_road_dog_125_13": "62%"}
SRC_WIN = {
    "ats_dog_9_15": "56.6% last year · 49.6% this season",
    "low_vig_road_dog": "57.34% (375-279-2, 656 bets, 9.18% ROI, +60.01u; period not shown)",
    "fade_home_fav_after_loss": "flipped: 53.2% last year · 66.7% this season (source's home-favorite side: 46.8%, 33.3%)",
    "low_vig_road_fav": "flipped: 52.0% last year · 48.3% this season (source's road-favorite side: 47.96%, 51.72%)",
    "low_vig_road_dog_95_13": "56.3% last year · 55.0% this season",
    "ats_road_dog_7_155": "55.83% (517-409-5, 931 bets, 6.63% ROI, +61.35u; period not shown)",
    "low_vig_road_dog_125_13": "61.9% (91-56-1, 148 bets, 18.1% ROI, +26.61u; period not shown)",
}


# Static team -> conference table (conferences.csv, one row per team). Used instead of ESPN's per-game flag, which is often blank.
# Schools that are not Division I never share a conference with anyone on the slate.
NON_D1 = {"Alice Lloyd", "Allen", "Arkansas Baptist", "Arkansas-Monticello", "Augustana College", "Central Penn College",
          "Champion Christian College", "Clinton College", "Colorado Christian", "Cumberland", "Eastern Oregon", "Kentucky Christian",
          "LSU New Orleans", "La Sierra", "Life University", "Lincoln (CA)", "Malone", "Medgar Evers", "Montreat", "NC Wesleyan",
          "Oakwood", "Our Lady of the Lake", "Peru State", "Piedmont", "Point University", "Puget Sound", "Reinhardt",
          "Saint Xavier", "Toccoa Falls", "University of the Southwest", "West Florida", "Western Oregon", "Wheaton College (MA)",
          "Winston-Salem State"}
_CONF = None


def conf_table():
    global _CONF
    if _CONF is None:
        _CONF = {}
        try:
            import csv as _csv
            for r in _csv.DictReader(open("conferences.csv", encoding="utf-8-sig")):
                _CONF[r["team"]] = r["conf"]
        except Exception:
            pass
    return _CONF


def conf_same(away, home):
    """True / False from the static table; None when either team is not in it (then ESPN's flag is the fallback)."""
    if away in NON_D1 or home in NON_D1:
        return False
    c = conf_table()
    if away in c and home in c:
        return c[away] == c[home]
    return None


def tag(s):
    """Short key used in lists and badges: S1, S2, ..."""
    return "S" + str(SYSTEMS.index(s) + 1)


def gid(name):
    """Anchor id of a game's card, built from 'Away @ Home' so lists can link to it."""
    return "g-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _link(name):
    return f'<a class="gl" href="#{gid(name)}" data-t="{gid(name)}">{html.escape(name)}</a>'


def _dec(american):
    try:
        a = float(american)
    except (TypeError, ValueError):
        return None
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def _team_side(s, close):
    """('away'|'home', line on that team) or None. close = away team's line."""
    if close is None:
        return None
    if s["side"] == "away":
        return "away", close
    if s["side"] == "home":
        return "home", -close
    if close > 0:
        return "away", close
    if close < 0:
        return "home", -close
    return None


def evaluate(s, close, away, home, conf, last, price_row):
    known = conf_same(away, home)
    if known is not None:
        conf = known
    """{'state': 'fit' | 'partial' | 'near' | 'out', 'team', 'line', 'missing': [...], 'reasons': [...], 'price'}.
    out = the line is outside the system's range; near = line fits but a known condition fails; partial = nothing fails but facts are missing."""
    ts = _team_side(s, close)
    if not ts:
        return {"state": "out", "missing": [], "reasons": []}
    side, line = ts
    team = away if side == "away" else home
    out = {"state": "out", "team": team, "side": side, "line": line, "missing": [], "reasons": [], "price": None}
    if not (s["lo"] <= line <= s["hi"]):
        return out
    pr = price_row or {}
    price = pr.get("spread_away_price" if side == "away" else "spread_home_price")
    out["price"] = price
    if s["conf"]:
        if conf is None:
            out["missing"].append("conference")
        elif s["conf"] == "same" and not conf:
            out["reasons"].append("non-conference game")
        elif s["conf"] == "non" and conf:
            out["reasons"].append("conference game")
    if s.get("cost"):
        try:
            cside = s.get("cost_of", side)       # cost_of: whose price the range applies to (default the tracked team)
            cp = pr.get("spread_away_price" if cside == "away" else "spread_home_price")
            p = float(cp)
            if not (s["cost"][0] <= p <= s["cost"][1]):
                d = _dec(cp)
                out["reasons"].append(f"price {d:.2f} outside {_dec(s['cost'][0]):.2f} to {_dec(s['cost'][1]):.2f}")
        except (TypeError, ValueError):
            out["missing"].append("price")
    if s["last"]:
        lt = home if s.get("last_of") == "home" else team
        lg = last.get(lt)
        if not lg:
            out["missing"].append("last game")
        elif not ((not lg[0]) and lg[1] is False):
            out["reasons"].append(f"{lt}'s last tracked game was a " + ("win" if lg[0] else "loss") + ", " +
                                  ("covered the spread" if lg[1] else "did not cover" if lg[1] is False else "cover result unknown")
                                  + " (the system needs a loss that also failed to cover)")
    out["state"] = "near" if out["reasons"] else ("partial" if out["missing"] else "fit")
    return out


def records(games, teams, conf):
    out = {s["id"]: {"back": [0, 0], "fwd": [0, 0]} for s in SYSTEMS}
    last = {}
    for g in sorted(games, key=lambda g: g["tip"]):
        c, res, tm = g.get("cs"), g["res"], teams.get(g["slug"])
        if not (c and tm):
            continue
        cvA = model_pair._graded("spread", res, c, True)
        if c["close"] != 0 and cvA is not None:
            for s in SYSTEMS:
                # prices are only captured from Dec 11 on, so the cost range is ignored here (said in the report)
                s2 = dict(s, cost=None)
                e = evaluate(s2, c["close"], tm[0], tm[1], conf.get(g["slug"]), last, None)
                if e["state"] == "fit":
                    cv = cvA if e["side"] == "away" else (not cvA)
                    out[s["id"]]["fwd" if g["tip"] >= s["added"] else "back"][0 if cv else 1] += 1
        for team, is_away in ((tm[0], True), (tm[1], False)):             # update each team's last game after grading this one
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
    data = records(games, teams, conf)
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(data, open(STATS_OUT, "w"))
    rows = ""
    for s in SYSTEMS:
        r = data["records"][s["id"]]
        w, l = r["fwd"]
        lo, hi = wilson(w, l) if w + l else (0, 0)
        src = f"<br><small>{html.escape(s['src'])}</small>" if s["src"] else ""
        rows += (f"<tr><td class='l'>{html.escape(s['name'])}{src}</td><td>{_rec(r['back'])}</td><td>{_rec(r['fwd'])}</td>"
                 f"<td>{('%.0f-%.0f%%' % (lo, hi)) if w + l else '-'}</td><td class='l'>{status(r['fwd'])}</td></tr>")
    return ("<details class='sec'><summary class='big'>Systems: tracked two ways</summary>"
            f"<p class='sub'>Each system was written down before it was graded. Backtest = games before the date it was added (Dec 10 or Dec 11), "
            f"forward = games from then on. Only the forward record counts toward the bar: at least {MIN_FWD} forward games, a win % of {MIN_WIN:.0f}% or more, "
            f"and a 95% range that stays above break-even ({BREAK_EVEN}% at -110). That bar is strict on purpose. Conference is known for only some games, "
            "'last game' is the last game this tracker saw, and prices are only captured from Dec 11 on, so our backtest and forward rows ignore the cost range "
            "and are thinner than the real system. Adding more systems makes some look good by luck.</p>"
            "<div class='tw'><table><tr><th class='l'>System</th><th>Backtest</th><th>Forward</th><th>Fwd 95% range</th><th class='l'>Status</th></tr>"
            f"{rows}</table></div></details>")


def read_stats():
    try:
        return json.load(open(STATS_OUT, encoding="utf-8"))
    except Exception:
        return {}


def _conf(conf_raw):
    return None if conf_raw in (None, "") else (str(conf_raw) == "1")


def _last(stats):
    return {t: (v[0], v[1], v[2]) for t, v in (stats.get("last") or {}).items()}


def card_note(stats, close, away, home, conf_raw, price_row=None):
    """Short paragraph for a spread block when the game fits (or may fit) a system, else ''."""
    if not stats or close is None or close == 0:
        return ""
    out = ""
    for s in SYSTEMS:
        e = evaluate(s, close, away, home, _conf(conf_raw), _last(stats), price_row)
        if e["state"] not in ("fit", "partial"):
            continue
        r = stats["records"][s["id"]]
        extra = f" Not confirmed yet: {', '.join(e['missing'])}." if e["missing"] else ""
        src = f" {html.escape(s['src'])}" if s["src"] else ""
        label = "This game fits a tracked system" if e["state"] == "fit" else "This game may fit a tracked system"
        out += (f"<p class='sides'>\U0001F4CB <b>{label}:</b> {html.escape(s['name'])} (side: {html.escape(e['team'])}). "
                f"Forward {_rec(r['fwd'])} · backtest {_rec(r['back'])} · {status(r['fwd'])}.{extra}{src}</p>")
    return out


def badges(stats, close, away, home, conf_raw, price_row=None):
    """[(short name, 'fit' | 'partial', missing)] for the card's top-right corner."""
    if not stats or close is None:
        return []
    out = []
    for s in SYSTEMS:
        e = evaluate(s, close, away, home, _conf(conf_raw), _last(stats), price_row)
        if e["state"] in ("fit", "partial"):
            out.append((tag(s), e["state"], e["missing"]))
    return out


def today_box(stats, games):
    """games: [(tip datetime, 'Away @ Home', away, home, close, conf_raw, price_row)] for games still to tip.
    One line per game, with the systems it fits as short tags (S1, S2 ...). 'S2?' = nothing fails but a fact is missing.
    Counts and conditions only."""
    if not stats:
        return ""
    last = _last(stats)
    rows, used = [], set()
    for tip, name, away, home, close, conf_raw, pr in sorted(games, key=lambda g: g[0]):
        by = {}
        for s in SYSTEMS:
            e = evaluate(s, close, away, home, _conf(conf_raw), last, pr)
            if e["state"] not in ("fit", "partial"):
                continue
            d = _dec((pr or {}).get("spread_away_price" if e["side"] == "away" else "spread_home_price"))
            wh = f"{e['team']} {(close if e['side'] == 'away' else -close):+g}" + (f" at {d:.2f}" if d else "")
            slot = by.setdefault(wh, [])
            slot.append((tag(s), e["state"], e["missing"]))
            used.add(s["id"])
        if not by:
            continue
        parts = []
        for wh, tgs in by.items():
            def _pc(t_):
                s_ = next(x for x in SYSTEMS if tag(x) == t_)
                w_, l_ = stats["records"][s_["id"]]["fwd"]
                fw = f"{100 * w_ / (w_ + l_):.0f}% ({w_ + l_})" if w_ + l_ else "no games"
                return f" <small>(src {SRC_PCT.get(s_['id'], '-')} · fwd {fw})</small>"
            tx = " ".join((f"<b>{t_}</b>" if st == "fit" else f"{t_}?") + _pc(t_) for t_, st, _ in tgs)
            miss = sorted({m for _, st, ms in tgs if st != "fit" for m in ms})
            parts.append(f"{html.escape(wh)} · {tx}" + (f" <i>({html.escape(', '.join(miss))} unconfirmed)</i>" if miss else ""))
        rows.append(f"<li>{_link(name)} <small>{tip.strftime('%a %-I:%M %p')} ET · {' | '.join(parts)}</small></li>")
    none = [tag(s) for s in SYSTEMS if s["id"] not in used]
    def _line(s):
        r = stats["records"][s["id"]]
        return (f"<li><b>{tag(s)}</b> {html.escape(s['name'])}<br><small>Source: {html.escape(SRC_WIN.get(s['id'], 'none given'))}"
                f"<br>Our backtest: {_rec(r['back'])} · Forward: {_rec(r['fwd'])}</small></li>")
    key = "".join(_line(s) for s in SYSTEMS)
    return (f"<details class='top' open><summary>Systems today and tomorrow <small>{len(rows)} game{'s' if len(rows) != 1 else ''}</small></summary>"
            + (f"<ul>{''.join(rows)}</ul>" if rows else "<p class='mln'>No games fit a system right now.</p>")
            + (f"<p class='mln'>No games: {', '.join(none)}</p>" if none else "")
            + f"<details class='tgrp'><summary>Key to S1-S{len(SYSTEMS)}</summary><ul>{key}</ul>"
              "<p class='mln'>Backtest = our games before the system was added (price range not applied); forward = games after. Flipped = 100 minus the source's number for the opposite side, before ties. More detail is in the Results report. src = win % the source reports (* = flipped); fwd = our win % on games after the system was added (number of games). A bold tag means every condition is met; a tag with ? means nothing fails but a fact is missing.</p></details></details>")
