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
D10, D11, D12, D17, D20 = (datetime(2026, 12, 10, 0, 0, tzinfo=ET), datetime(2026, 12, 11, 0, 0, tzinfo=ET),
                      datetime(2026, 12, 12, 0, 0, tzinfo=ET), datetime(2026, 12, 17, 0, 0, tzinfo=ET), datetime(2026, 12, 20, 0, 0, tzinfo=ET))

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
     "src": "Source reports 57.7% (373-274-1, 648 bets), 9.8% ROI, +63.2u over the last year; '26 season so far 47.1% (16-18), -10.5% ROI, -3.6u (not our data)."},
    {"id": "fade_home_fav_after_loss", "short": "Road Dog +2.5-8.5 vs Home Fav after loss", "added": D11,
     "name": "Road Underdog +2.5 to +8.5 at a home favorite (same conference) that lost and did not cover its last game",
     "side": "away", "lo": 2.5, "hi": 8.5, "conf": "same", "cost": None, "last": True, "last_of": "home",
     "src": "This tracks the road underdog, which is the opposite side of the source's system 'Home Point Spread Favorite favored by 2.5 to 8.5 pts after a loss and failing to cover'. "
            "Source reports that home-favorite side at 47.6% (157-173, 330 bets, -9.1% ROI, -30.1u) over the last year, and 40.9% (9-13, 22 bets, -5.0u) so far this season (not our data). The opposite side is 173-157 (52.4%) for the year and 13-9 (59.1%) for the season, before ties; the units on one side do not flip to the other."},
    {"id": "low_vig_road_fav", "short": "Home Dog vs Low Vig Road Fav", "added": D12,
     "name": "Home Underdog hosting a road favorite priced 1.77 to 1.99 (same conference)",
     "side": "home", "lo": 0.5, "hi": 99.0, "conf": "same", "cost": (-130, -101), "cost_of": "away", "last": False,
     "src": "This tracks the home underdog, the opposite side of the source's system 'Low Vig Point Spread Favorite, visiting team, price -130 to -101 (1.77 to 1.99), same conference'. "
            "Source reports that road-favorite side at 48.22% (596-640-1, 1,237 bets, avg price -109, -7.7% ROI, -95.14u) over the last year, and 59.46% (22-15, 37 bets, +5.21u) so far this season (not our data). "
            "The opposite side is 640-596 (51.8%) for the year and 15-22 (40.5%) for the season, before ties; the units on one side do not flip to the other."},
    {"id": "low_vig_road_dog_95_13", "short": "Low Vig Road Dog 9.5-13", "added": D17,
     "name": "Low Vig Point Spread Road Underdog by 9.5 to 13 pts",
     "side": "away", "lo": 9.5, "hi": 13.0, "conf": None, "cost": (-130, -101), "last": False,
     "src": "Source reports 56.3% (395-306-2), 7.6% ROI, +53.5u over the last year; '26 season so far 55.0% (104-85-1), 5.0% ROI, +9.4u (not our data). No conference filter."},
    {"id": "ats_road_dog_7_155", "short": "ATS Road Dog 7-15.5 (same conf)", "added": D17,
     "name": "Against the Spread Road Underdog by 7 to 15.5 pts (same conference)",
     "side": "away", "lo": 7.0, "hi": 15.5, "conf": "same", "cost": (-130, -101), "last": False,
     "src": "Source reports 56.3% (513-398-5, 916 bets), 7.5% ROI, +68.7u over the last year; '26 season so far 50.0% (19-19), -4.8% ROI, -1.8u (not our data)."},
    {"id": "low_vig_road_dog_125_13", "short": "Low Vig Road Dog 12.5-13", "added": D17,
     "name": "Low Vig Favorites Point Spread: road underdog by 12.5 to 13 pts",
     "side": "away", "lo": 12.5, "hi": 13.0, "conf": None, "cost": (-130, -101), "last": False,
     "src": "Source reports 62.1% (95-58-1, 154 bets), 18.4% ROI, +28.3u over the last year; '26 season so far 59.2% (29-20-1), 12.3% ROI, +6.2u (not our data). Only two line values, so few games."},
    {"id": "road_dog_12_125", "short": "Road Dog 12-12.5 (no price filter)", "added": D20,
     "name": "Road Point Spread Underdog by 12 to 12.5 pts (no price or conference filter)",
     "side": "away", "lo": 12.0, "hi": 12.5, "conf": None, "cost": None, "last": False,
     "src": "Source reports 60.0% (96-64, 160 bets), 14.6% ROI, +23.4u over the last year; '26 season so far 62.7% (32-19), 19.5% ROI, +9.9u (not our data). No price or conference filter."}
]


# What the source reports (win %), for the key. S3 and S4 track the opposite side of the source's system, so those
# percentages are flipped (100 minus the source's number, before ties) and marked as such.
SRC_PCT = {"road_dog_12_125": "60%", "ats_dog_9_15": "57%", "low_vig_road_dog": "58%", "fade_home_fav_after_loss": "52%*", "low_vig_road_fav": "52%*",
           "low_vig_road_dog_95_13": "56%", "ats_road_dog_7_155": "56%", "low_vig_road_dog_125_13": "62%"}
SRC_CARD = {
    "road_dog_12_125": "1Y (Dec 1, 2025 to Dec 20, 2026): 96-64, 60.0%, 14.6% ROI, +23.4u, 160 bets · '26 season: 32-19, 62.7%, 19.5% ROI, +9.9u, 51 bets",
    "ats_dog_9_15": "Last season to now: 56.6% hit rate, 7.8% ROI, +67.3u · '26 season: 49.6%, -6.4u (record and bets not provided)",
    "low_vig_road_dog": "1Y (Dec 20, 2025 to Dec 20, 2026): 373-274-1, 57.7%, 9.8% ROI, +63.2u, 648 bets · '26 season: 16-18, 47.1%, -10.5% ROI, -3.6u, 34 bets",
    "fade_home_fav_after_loss": "Source's home-favorite side, 1Y (Dec 20, 2025 to Dec 20, 2026): 157-173, 47.6%, -9.1% ROI, -30.1u, 330 bets · '26 season: 9-13, 40.9%, -22.6% ROI, -5.0u, 22 bets. We track the opposite side: 173-157 (52.4%) for the year, 13-9 (59.1%) for the season, before ties",
    "low_vig_road_fav": "Source's road-favorite side, 1Y (Dec 2025 to Dec 2026): 596-640-1, 48.22%, -7.7% ROI, -95.14u, 1,237 bets, avg price -109 · '26 season: 22-15, 59.46%, +5.21u, 14.08% ROI, 37 bets. We track the opposite side: 640-596 (51.8%) for the year, 15-22 (40.5%) for the season, before ties",
    "low_vig_road_dog_95_13": "Last year: 395-306-2, 56.3%, 7.6% ROI, +53.5u · '26 season: 104-85-1, 55.0%, 5.0% ROI, +9.4u",
    "ats_road_dog_7_155": "1Y (Dec 20, 2025 to Dec 20, 2026): 513-398-5, 56.3%, 7.5% ROI, +68.7u, 916 bets · '26 season: 19-19, 50.0%, -4.8% ROI, -1.8u, 38 bets",
    "low_vig_road_dog_125_13": "1Y (Dec 1, 2025 to Dec 20, 2026): 95-58-1, 62.1%, 18.4% ROI, +28.3u, 154 bets · '26 season: 29-20-1, 59.2%, 12.3% ROI, +6.2u, 50 bets",
}
SRC_WIN = {
    "road_dog_12_125": "60.0% last year · 62.7% this season",
    "ats_dog_9_15": "56.6% last year · 49.6% this season",
    "low_vig_road_dog": "57.7% last year · 47.1% this season",
    "fade_home_fav_after_loss": "flipped: 52.4% last year · 59.1% this season (source's home-favorite side: 47.6%, 40.9%)",
    "low_vig_road_fav": "flipped: 51.8% last year · 40.5% this season (source's road-favorite side: 48.22%, 59.46%)",
    "low_vig_road_dog_95_13": "56.3% last year · 55.0% this season",
    "ats_road_dog_7_155": "56.3% last year · 50.0% this season",
    "low_vig_road_dog_125_13": "62.1% last year · 59.2% this season",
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
    log = {s["id"]: [] for s in SYSTEMS}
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
                    log[s["id"]].append([g["tip"].isoformat(), 1 if cv else 0, e["team"],
                                         c["close"] if e["side"] == "away" else -c["close"], 1 if g["tip"] >= s["added"] else 0,
                                         f"{tm[0]} @ {tm[1]}"])
        for team, is_away in ((tm[0], True), (tm[1], False)):             # update each team's last game after grading this one
            won = (res["a"] > res["h"]) if is_away else (res["h"] > res["a"])
            cov = cvA if is_away else (None if cvA is None else (not cvA))
            last[team] = (won, cov, g["tip"])
    return {"records": out, "log": log, "last": {t: [v[0], v[1], v[2].isoformat()] for t, v in last.items()}}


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


UNIT_WIN = 100 / 110          # profit on a 1u win at -110 (1.91); a loss costs 1u. A flat assumption, stated on the cards.


def _stat_block(w, l):
    n = w + l
    if not n:
        return "<div class='sc-grid'><div><i>Profit</i><b>-</b></div><div><i>Record</i><b>0-0</b></div><div><i>Win rate</i><b>-</b></div><div><i>ROI</i><b>-</b></div><div><i>Bets</i><b>0</b></div></div>"
    prof = w * UNIT_WIN - l
    col = "#3fa66b" if prof >= 0 else "#d9534f"
    return (f"<div class='sc-grid'><div><i>Profit</i><b style='color:{col}'>{prof:+.1f}u</b></div><div><i>Record</i><b>{w}-{l}</b></div>"
            f"<div><i>Win rate</i><b>{100 * w / n:.1f}%</b></div><div><i>ROI</i><b style='color:{col}'>{100 * prof / n:+.1f}%</b></div>"
            f"<div><i>Bets</i><b>{n}</b></div></div>")


def _chart(rows):
    """Cumulative units at -110 over our graded games. rows: [iso, win, team, line, is_forward] in time order."""
    if not rows:
        return "<p class='mln'>No graded games yet.</p>"
    W, H, pad = 320, 120, 8
    cum, pts = 0.0, [(0, 0.0)]
    for i, r in enumerate(rows, 1):
        cum += UNIT_WIN if r[1] else -1
        pts.append((i, cum))
    n = len(rows)
    lo, hi = min(0, min(p[1] for p in pts)), max(0, max(p[1] for p in pts))
    span = (hi - lo) or 1
    X = lambda i: pad + (W - 2 * pad) * (i / max(n, 1))
    Y = lambda v: H - pad - (H - 2 * pad) * ((v - lo) / span)
    nb = sum(1 for r in rows if not r[4])                      # backtest games come first in time
    def path(a, b):
        return " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in pts[a:b + 1])
    final = pts[-1][1]
    fwd_u = final - pts[nb][1]                                  # forward-only profit
    col = "#3fa66b" if (fwd_u >= 0 if nb < n else final >= 0) else "#d9534f"
    s = (f"<svg viewBox='0 0 {W} {H}' width='100%' style='max-width:420px' role='img' aria-label='Cumulative units at -110'>"
         f"<line x1='{pad}' x2='{W - pad}' y1='{Y(0):.1f}' y2='{Y(0):.1f}' stroke='currentColor' opacity='.25' stroke-dasharray='3 3'/>")
    if nb:
        s += f"<polyline fill='none' stroke='currentColor' opacity='.45' stroke-width='1.6' points='{path(0, nb)}'/>"
    if nb < n:
        s += f"<polyline fill='none' stroke='{col}' stroke-width='2' points='{path(nb, n)}'/>"
    if 0 < nb < n:
        s += (f"<line x1='{X(nb):.1f}' x2='{X(nb):.1f}' y1='{pad}' y2='{H - pad}' stroke='currentColor' opacity='.4' stroke-dasharray='2 3'/>"
              f"<text x='{X(nb) + 3:.1f}' y='{pad + 8}' font-size='8' fill='currentColor' opacity='.6'>added</text>")
    s += f"<text x='{W - pad}' y='{Y(final) - 4:.1f}' font-size='9' text-anchor='end' fill='{col}'>{(str(format(fwd_u, '+.1f')) + 'u forward') if nb < n else (format(final, '+.1f') + 'u')}</text></svg>"
    d0, d1 = rows[0][0][5:10], rows[-1][0][5:10]
    return s + f"<div class='mln'>{d0} to {d1} · grey = backtest, colour = forward</div>"


def stat_cards(data):
    css = ("<style>.sc{border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:10px 0}"
           ".sc h3{margin:0 0 4px;font-size:14px}.sc-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;margin:4px 0 8px}"
           ".sc-grid i{display:block;font-style:normal;font-size:10px;opacity:.65}.sc-grid b{font-size:14px;font-weight:600}"
           ".sc .lab{font-size:11px;opacity:.7;margin-top:6px}.sc small{opacity:.75;display:block;margin-top:4px}</style>")
    out = ""
    for s in SYSTEMS:
        r = data["records"][s["id"]]
        rows = sorted(data.get("log", {}).get(s["id"], []))
        w, l = r["fwd"]
        lo, hi = wilson(w, l) if w + l else (0, 0)
        out += (f"<div class='sc'><h3>{tag(s)} · {html.escape(s['name'])}</h3>"
                f"<div class='lab'>FORWARD (counts toward the bar)</div>{_stat_block(w, l)}"
                f"<div class='lab'>BACKTEST (before the system was added)</div>{_stat_block(*r['back'])}"
                f"{_chart(rows)}"
                f"<small>Fwd 95% range {('%.0f-%.0f%%' % (lo, hi)) if w + l else '-'} · {status(r['fwd'])}</small>"
                f"<small><b>Source:</b> {html.escape(SRC_CARD.get(s['id'], 'not provided'))}</small></div>")
    return (css + "<details class='sec'><summary class='big'>Systems: stat cards and charts</summary>"
            "<p class='sub'>Profit, ROI and the chart assume a flat 1u bet at -110 (1.91) on every game, so systems can be compared with each other; "
            "they will not match the source's units, which use real prices. Pushes are left out. Backtest and forward ignore the price range "
            "(prices only exist from Dec 11). Small samples move a lot: a few results can swing a chart.</p>" + out + "</details>")



OVERLAP_FROM = D20            # the bucket rule (1, 2, 3+ systems) was fixed on this date; later games are the forward test


def overlap(stats):
    """{'back': {bucket: [w, l]}, 'fwd': {...}} by how many of the systems a graded game fit (1, 2, 3+)."""
    g = {}
    for sid, rows in (stats.get("log") or {}).items():
        for r in rows:
            k = (r[0], r[2])
            e = g.setdefault(k, [r[1], set()])
            e[1].add(sid)
    out = {"back": {"1": [0, 0], "2": [0, 0], "3+": [0, 0]}, "fwd": {"1": [0, 0], "2": [0, 0], "3+": [0, 0]}}
    for (tip, _), (win, ss) in g.items():
        b = "1" if len(ss) == 1 else "2" if len(ss) == 2 else "3+"
        part = "fwd" if tip >= OVERLAP_FROM.isoformat() else "back"
        out[part][b][0 if win else 1] += 1
    return out


def fits_now(stats, games):
    """{system id: [(tip, 'Away @ Home', team, line text, price text, state, missing)]} for games still to tip."""
    last = _last(stats)
    out = {s["id"]: [] for s in SYSTEMS}
    for tip, name, away, home, close, conf_raw, pr in sorted(games, key=lambda g: g[0]):
        for s in SYSTEMS:
            e = evaluate(s, close, away, home, _conf(conf_raw), last, pr)
            if e["state"] not in ("fit", "partial"):
                continue
            d = _dec((pr or {}).get("spread_away_price" if e["side"] == "away" else "spread_home_price"))
            out[s["id"]].append((tip, name, e["team"], f"{(close if e['side'] == 'away' else -close):+g}",
                                 f"{d:.2f}" if d else "-", e["state"], e["missing"]))
    return out


_TABS_CSS = """<style>
.stw{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:0 0 12px}
.stp{display:flex;gap:6px;overflow-x:auto;padding:2px 0 10px}
.stp button{flex:0 0 auto;font:inherit;font-size:13px;padding:4px 12px;border:1px solid var(--line);border-radius:999px;background:var(--bg);color:var(--text2)}
.stp button.on{background:var(--text);color:var(--bg);border-color:var(--text)}
.stn{margin:0;font-size:15px;font-weight:500}.sts{margin:2px 0 8px;font-size:12px;color:var(--muted)}
.stl{font-size:11px;color:var(--muted);letter-spacing:.02em;margin:8px 0 0}
.sc-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:4px;margin:4px 0 8px}
.sc-grid i{display:block;font-style:normal;font-size:11px;color:var(--muted)}.sc-grid b{font-size:14px;font-weight:500}
.stsrc{background:var(--nd);border-radius:8px;padding:8px 10px;font-size:12px;color:var(--text2);margin:6px 0 8px}
.str{display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-top:1px solid var(--line);font-size:13px}
.str small{display:block;color:var(--muted);font-size:11px}.stw .w{color:#2d6a4f;font-weight:600}.stw .l{color:#b03a2e;font-weight:600}
.stw .mln{font-size:10px;color:var(--muted);margin:4px 0 0}.stw .skey{border-top:1px solid var(--line);margin-top:6px;padding-top:4px}
.stw a.gl,.stw a.gl:visited,.sub a,.sub a:visited{color:var(--accent);text-decoration:underline dotted;-webkit-tap-highlight-color:transparent}
.stw li{font-size:13px;line-height:1.55;color:var(--text)}.stw li small,.stw .sts,.stw .stl,.stw .mln{color:var(--text2)}
.stw table{width:100%;border-collapse:collapse;font-size:12px}.stw th,.stw td{padding:3px 4px;border-bottom:1px solid var(--line);text-align:right}.stw th:first-child,.stw td:first-child{text-align:left}
</style>"""


def _panel(s, stats, fits):
    r = stats["records"][s["id"]]
    rows = sorted(stats.get("log", {}).get(s["id"], []))
    w, l = r["fwd"]
    lo, hi = wilson(w, l) if w + l else (0, 0)
    h = (f"<p class='stn'>{tag(s)} · {html.escape(s['name'])}</p>"
         f"<p class='sts'>{html.escape(s['short'])} · added {s['added'].strftime('%b %-d')} · {status(r['fwd'])}</p>"
         f"<div class='stl'>FORWARD (counts toward the {MIN_FWD}-game bar)</div>{_stat_block(w, l)}"
         f"<div class='stl'>BACKTEST (before the system was added)</div>{_stat_block(*r['back'])}"
         f"{_chart(rows)}"
         f"<p class='sts'>Fwd 95% range {('%.0f-%.0f%%' % (lo, hi)) if w + l else '-'} · flat 1u at 1.91 · grey = backtest, colour = forward</p>"
         f"<div class='stsrc'><b>Source (BettingPros):</b> {html.escape(SRC_CARD.get(s['id'], 'not provided'))}</div>"
         f"<div class='stl'>GAMES THAT FIT NOW</div>")
    f = fits.get(s["id"], [])
    if f:
        for tip, name, team, line, price, st, miss in f:
            note = "" if st == "fit" else f" · may fit ({html.escape(', '.join(miss))} unconfirmed)"
            h += (f"<div class='str'><div>{_link(name)}<small>{tip.strftime('%a %-I:%M %p')} ET · {html.escape(team)} {line}{note}</small></div>"
                  f"<div>{price}</div></div>")
    else:
        h += "<div class='str' style='color:var(--muted)'>No games fit right now</div>"
    h += "<div class='stl' style='margin-top:10px'>RECENT RESULTS (graded against the closing line)</div>"
    rec = rows[-10:][::-1]
    if rec:
        for tip, win, team, line, fwd, name in rec:
            h += (f"<div class='str'><div>{_link(name)}<small>{tip[5:10]} · {html.escape(team)} {line:+g}{' · forward' if fwd else ' · backtest'}</small></div>"
                  f"<div class='{'w' if win else 'l'}'>{'W' if win else 'L'}</div></div>")
    else:
        h += "<div class='str' style='color:var(--muted)'>No graded games yet</div>"
    return h


def _overlap_panel(stats):
    o = overlap(stats)
    def row(lbl, key):
        cells = ""
        for part in ("fwd", "back"):
            w, l = o[part][key]
            n = w + l
            cells += f"<td>{w}-{l}</td><td>{(str(round(100 * w / n)) + '%') if n else '-'}</td><td>{n}</td>"
        return f"<tr><td>{lbl}</td>{cells}</tr>"
    return ("<p class='stn'>Overlap · how many systems a game fits</p>"
            f"<p class='sts'>Buckets (1, 2, 3 or more) were fixed on {OVERLAP_FROM.strftime('%b %-d')}. Forward = games from that date. "
            "Backtest = earlier games, with all eight systems applied after the fact.</p>"
            "<table><tr><th rowspan=2>Systems a game fits</th><th colspan=3>Forward</th><th colspan=3>Backtest</th></tr>"
            "<tr><th>W-L</th><th>%</th><th>Games</th><th>W-L</th><th>%</th><th>Games</th></tr>"
            + row("1", "1") + row("2", "2") + row("3 or more", "3+") + "</table>"
            "<p class='mln'>Systems overlap heavily: S1, S5, S7 and S8 share many of the same 12 to 13 point road underdogs, so a game fitting four of them is "
            "one bucket seen four times, not four separate confirmations. Win % is against the closing line; break-even at -110 is 52.4%. "
            "The backtest groups were looked at after the fact, so read them as questions.</p>")


def pc_text(stats, tag_name):
    """'(src 57% · fwd 56%, 60 games)' for a tag like 'S1'."""
    s_ = next((x for x in SYSTEMS if tag(x) == tag_name), None)
    if not s_:
        return ""
    w_, l_ = stats["records"][s_["id"]]["fwd"]
    fw = f"{100 * w_ / (w_ + l_):.0f}%, {w_ + l_} games" if w_ + l_ else "no forward games"
    return f"(src {SRC_PCT.get(s_['id'], '-')} · fwd {fw})"


def tabs_html(stats, games):
    """Pill tabs: All, S1..S8, Overlap. Counts and records only."""
    if not stats:
        return ""
    fits = fits_now(stats, games)
    pills = ["All"] + [tag(s) for s in SYSTEMS] + ["Overlap"]
    panels = ["<div class='stpn' data-p='0'><p class='stn'>All systems · games that fit now</p>" + today_box(stats, games, bare=True) + "</div>"]
    for i, s in enumerate(SYSTEMS, 1):
        n = len(fits[s["id"]])
        pills[i] = f"{tag(s)}" + (f" ({n})" if n else "")
        panels.append(f"<div class='stpn' data-p='{i}' hidden>{_panel(s, stats, fits)}</div>")
    panels.append(f"<div class='stpn' data-p='{len(SYSTEMS) + 1}' hidden>{_overlap_panel(stats)}</div>")
    btns = "".join(f"<button type='button' data-p='{i}'{' class=\"on\"' if i == 0 else ''}>{p}</button>" for i, p in enumerate(pills))
    js = ("<script>(function(){var w=document.currentScript.parentNode;w.querySelectorAll('.stp button').forEach(function(b){b.addEventListener('click',function(){"
          "w.querySelectorAll('.stp button').forEach(function(x){x.classList.toggle('on',x===b)});"
          "w.querySelectorAll('.stpn').forEach(function(p){p.hidden=p.dataset.p!==b.dataset.p})})})})();</script>")
    return (_TABS_CSS + f"<div class='stw'><div class='stp' role='group' aria-label='Systems'>{btns}</div>{''.join(panels)}{js}</div>")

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
    return (stat_cards(data) + "<details class='sec'><summary class='big'>Systems: tracked two ways</summary>"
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


def today_box(stats, games, bare=False):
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
            nfit = sum(1 for _, st, _ in tgs if st == "fit")
            parts.append(f"{html.escape(wh)} · {tx}" + (f" · fits {nfit} system{'s' if nfit != 1 else ''}" if nfit > 1 else "")
                         + (f" <i>({html.escape(', '.join(miss))} unconfirmed)</i>" if miss else ""))
        rows.append(f"<li>{_link(name)} <small>{tip.strftime('%a %-I:%M %p')} ET · {' | '.join(parts)}</small></li>")
    none = [tag(s) for s in SYSTEMS if s["id"] not in used]
    def _line(s):
        r = stats["records"][s["id"]]
        return (f"<li><b>{tag(s)}</b> {html.escape(s['name'])}<br><small>Source: {html.escape(SRC_WIN.get(s['id'], 'none given'))}"
                f"<br>Our backtest: {_rec(r['back'])} · Forward: {_rec(r['fwd'])}</small></li>")
    key = "".join(_line(s) for s in SYSTEMS)
    if bare:
        return ((f"<ul>{''.join(rows)}</ul>" if rows else "<p class='mln'>No games fit a system right now.</p>")
                + (f"<p class='mln'>No games: {', '.join(none)}</p>" if none else "")
                + f"<details class='skey'><summary>Key to S1-S{len(SYSTEMS)}</summary><ul>{key}</ul>"
                  "<p class='mln'>Backtest = our games before the system was added (price range not applied); forward = games after. Flipped = 100 minus the source's number for the opposite side, before ties. src = win % the source reports (* = flipped); fwd = our win % on games after the system was added (number of games). A bold tag means every condition is met; a tag with ? means nothing fails but a fact is missing.</p></details>")
    return (f"<details class='top' open><summary>Systems today and tomorrow <small>{len(rows)} game{'s' if len(rows) != 1 else ''}</small></summary>"
            + (f"<ul>{''.join(rows)}</ul>" if rows else "<p class='mln'>No games fit a system right now.</p>")
            + (f"<p class='mln'>No games: {', '.join(none)}</p>" if none else "")
            + f"<details class='skey'><summary>Key to S1-S{len(SYSTEMS)}</summary><ul>{key}</ul>"
              "<p class='mln'>Backtest = our games before the system was added (price range not applied); forward = games after. Flipped = 100 minus the source's number for the opposite side, before ties. More detail is in the Results report. src = win % the source reports (* = flipped); fwd = our win % on games after the system was added (number of games). A bold tag means every condition is met; a tag with ? means nothing fails but a fact is missing.</p></details></details>")
