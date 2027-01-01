"""Women's college basketball page: our model and WarrenNolan next to the sportsbook line, with fair prices and records.

Lines and schedule: ESPN's scoreboard (DraftKings). Everything about a game locks at tip-off.
wbb_games.csv keeps one row per game: the opener, the first line this tracker saw (with our number at that moment), the
latest line before tip, and the result. wbb_history.csv holds the 1,180 games the model was tested on.
"""
import csv
import html
import json
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

import booklines
import fairprice as fp
import gapcheck
import nav
import nba_tracker as nba
import projections as pj
import wbb_model as wm

ET = ZoneInfo("America/New_York")
GAMES, HIST, OUT, STATUS, STATE = "wbb_games.csv", "wbb_history.csv", "docs/ncaaw.html", "wbb_status.txt", "wbb_state.json"
BOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard?dates={}&groups=50&limit=400"
WARREN = "https://www.warrennolan.com/womens-college-basketball/d1/{}/predict/winners/all/{}"
SAO = ("ncaaw", "wncaab", "ncaawb", "womens-college-basketball")
F = ["event_id", "date", "tip", "away_id", "home_id", "away", "home", "neutral", "our_spread", "our_total", "out_away", "out_home", "wn_spread", "wn_total",
     "open_spread", "open_total", "first_spread", "first_total", "first_seen", "first_our_spread", "first_our_total", "first_px_away", "first_px_home",
     "spread", "total", "px_away", "px_home", "px_over", "px_under", "ml_away", "ml_home", "seen", "away_score", "home_score", "conf", "note"]
BANDS = (("0–1.9", 0, 2), ("2–3.9", 2, 4), ("4–5.9", 4, 6), ("6+", 6, 99))
# A plain link. Kalshi's numbers stay in the private project; this page never reads or shows them.
KALSHI = ("<p style='margin:0 0 12px'><a href='https://github.com/tennisskip-bets/kalshi-tracker#readme' style='display:inline-block;padding:8px 14px;border-radius:9px;"
          "border:1px solid color-mix(in srgb,currentColor 25%,transparent);text-decoration:none'>Kalshi movement (private) ›</a></p>")
E, num, sgn = html.escape, nba.num, nba.sgn


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8", newline=""))) if os.path.exists(p) else []


def g_(x):
    return "" if x is None else f"{x:g}"


def line_of(x):
    m = re.search(r"[+-]?\d+(?:\.\d+)?", str(x or ""))
    return float(m.group()) if m else None


def odds_of(comp):
    """DraftKings numbers for one game: spread from the away side, total, prices, and the opener."""
    o = (comp.get("odds") or [None])[0] or {}
    s, t = o.get("pointSpread") or {}, o.get("total") or {}
    at = lambda d, a, b, k: ((d.get(a) or {}).get(b) or {}).get(k)
    px = lambda v: re.sub("(?i)even", "+100", str(v or "")).lstrip("+")
    e = booklines.parse_event({"competitions": [comp]}) or {}
    sp = line_of(at(s, "away", "close", "line"))
    to = line_of(at(t, "over", "close", "line"))
    op, ot = line_of(at(s, "away", "open", "line")), line_of(at(t, "over", "open", "line"))
    sp, to = e.get("line_away") if sp is None else sp, e.get("total") if to is None else to
    if None not in (op, sp) and ((abs(sp - op) >= 6 and abs(sp + op) < 3) or abs(sp - op) > 12):
        op = None                                                     # a typo, not an opener
    return dict(spread=sp, total=to, open_spread=op, open_total=ot, px_away=px(at(s, "away", "close", "odds")), px_home=px(at(s, "home", "close", "odds")),
                px_over=px(at(t, "over", "close", "odds")), px_under=px(at(t, "under", "close", "odds")), ml_away=e.get("ml_away"), ml_home=e.get("ml_home"))


def schedule(now, notes):
    """Every Division I game from two days ago to four days ahead."""
    out, bad = {}, 0
    for i in range(-2, 5):
        d = now + timedelta(days=i)
        try:
            j = requests.get(BOARD.format(f"{d:%Y%m%d}"), headers=pj.BROWSER, timeout=30).json()
        except Exception as e:
            bad += 1
            print("scoreboard", d.date(), type(e).__name__)
            continue
        for ev in j.get("events") or []:
            try:
                c = ev["competitions"][0]
                t = {x["homeAway"]: x for x in c["competitors"]}
                tip = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET)
                st = (ev.get("status") or c.get("status") or {}).get("type") or {}
                nm = lambda s: t[s]["team"].get("location") or t[s]["team"].get("displayName") or ""
                out[str(ev["id"])] = dict(event_id=str(ev["id"]), date=f"{tip - timedelta(hours=4):%Y-%m-%d}", tip=tip, away_id=str(t["away"]["team"]["id"]), home_id=str(t["home"]["team"]["id"]),
                                          away=nm("away"), home=nm("home"), neutral="1" if c.get("neutralSite") else "0", conf="1" if c.get("conferenceCompetition") else "0",
                                          note=" | ".join(n.get("headline") or "" for n in c.get("notes") or [] if n.get("headline")), state=st.get("name", ""),
                                          final=bool(st.get("completed")), away_score=num(t["away"].get("score")), home_score=num(t["home"].get("score")), odds=odds_of(c))
            except (KeyError, ValueError, TypeError) as e:
                print("event skipped", repr(e)[:100])
    if bad:
        notes.append(f"ESPN didn't answer for {bad} of 7 days.")
    return out


def warren(now, season, sched, notes):
    """{event_id: (home margin, total)} for today and the next two days."""
    out, seen, miss = {}, 0, []
    for i in range(3):
        d = f"{now + timedelta(days=i):%Y-%m-%d}"
        day = [g for g in sched.values() if g["date"] == d]
        if not day:
            continue
        try:
            text = pj.fetch(WARREN.format(season, d))
            L = pj.parse_warren(text)
            if not L:
                notes.append(f"WarrenNolan's page for {d} opened ({len(text):,} characters) but no games could be read from it.")
        except Exception as e:
            notes.append(f"WarrenNolan could not be read for {d} ({type(e).__name__}).")
            continue
        seen += len(L)
        for w in L:
            if not w["t1"] or not w["t2"]:                              # say what the page looks like, so the reader can be fixed
                miss.append("no team name in: " + " ".join(w.get("raw", "").split())[:1500] if not miss else "no team name")
                continue
            best, flip = (0, None), False
            for g in day:
                for f, a, b in ((False, "away", "home"), (True, "home", "away")):
                    s = min(pj.sim(w["t1"], g[a]), pj.sim(w["t2"], g[b]))
                    if s > best[0]:
                        best, flip = (s, g), f
            if best[0] >= .88:
                m = w["p2"] - w["p1"]
                out[best[1]["event_id"]] = (-m if flip else m, w["p1"] + w["p2"])
            else:
                miss.append(f"{w['t1']} at {w['t2']}")
    return out, seen, miss


def probe(state):
    """Once: does ScoresAndOdds have a women's page with bets and money percentages?"""
    if "sao" in state:
        return
    res = {}
    for p in SAO:
        for tail in ("", "/consensus-picks"):
            try:
                r = requests.get(f"https://www.scoresandodds.com/{p}{tail}", headers=pj.BROWSER, timeout=20)
                res[p + tail] = f"{r.status_code}, {len(r.text)} characters, final page {r.url.split('.com')[-1]}, percent bets shown: {'% of Bets' in r.text or 'of bets' in r.text.lower()}"
            except Exception as e:
                res[p + tail] = type(e).__name__
    state["sao"] = res


# ---------------------------------------------------------------- records. Everything is in home-margin terms: a line of +5 means the away team gets 5.
def past(rows):
    """Finished games as dicts of numbers, from the test file and from the live tracker."""
    out = []
    for r in read(HIST):
        a, h = num(r["away_score"]), num(r["home_score"])
        out.append(dict(kind=r["season"], m=num(r["our_spread"]), t=num(r["our_total"]), first=num(r["open_spread"]), fm=num(r["our_spread"]), close=num(r["close_spread"]), ftot=num(r["open_total"]),
                        ft=num(r["our_total"]), ctot=num(r["close_total"]), mar=h - a, tot=h + a, pa=r["px_open_away"], ph=r["px_open_home"]))
    for r in rows:
        a, h = num(r["away_score"]), num(r["home_score"])
        if None in (a, h) or num(r["our_spread"]) is None or num(r["spread"]) is None and num(r["total"]) is None:
            continue
        out.append(dict(kind="live", m=num(r["our_spread"]), t=num(r["our_total"]), first=num(r["first_spread"]), fm=num(r["first_our_spread"]), close=num(r["spread"]), ftot=num(r["first_total"]),
                        ft=num(r["first_our_total"]), ctot=num(r["total"]), mar=h - a, tot=h + a, pa=r["first_px_away"], ph=r["first_px_home"], wm=num(r["wn_spread"]), wt=num(r["wn_total"])))
    return out


def wl(L, mine, line, final, lo=0, hi=99):
    w = l = 0
    for r in L:
        a, b, c = r.get(mine), r.get(line), r[final]
        if None in (a, b) or a == b or c == b or not lo <= round(abs(a - b), 1) < hi:
            continue
        ok = (a > b) == (c > b)
        w, l = w + ok, l + (not ok)
    return w, l


def rec(x):
    return f"{x[0]}-{x[1]} ({100 * x[0] / sum(x):.0f}%)" if sum(x) else "–"


def miss(L, a, b):
    v = [abs(r[a] - r[b]) for r in L if r.get(a) is not None]
    return sum(v) / len(v) if v else None


def board(P):
    groups = (("2026", "2025-26 (test)"), ("2027", "2026-27 (test)"), ("live", "Live since Dec 25"))
    tab = lambda title, m, l, f: (f"<h4>{title}</h4><table><tr><th class='l'>Gap from the line</th>" + "".join(f"<th>{n}</th>" for _, n in groups) + "</tr>" + "".join(
        f"<tr><td class='l'>{n}</td>" + "".join(f"<td>{rec(wl([r for r in P if r['kind'] == k], m, l, f, lo, hi))}</td>" for k, _ in groups) + "</tr>" for n, lo, hi in BANDS) + "</table>")
    live = [r for r in P if r["kind"] == "live" and r["close"] is not None]
    cmp_ = [r for r in live if r.get("wm") is not None]
    v = ""
    if len(cmp_) >= 1:
        v = (f"<p class='note'>Average miss on {len(cmp_)} live games with all three numbers: us {miss(cmp_, 'm', 'mar'):.1f}, WarrenNolan {miss(cmp_, 'wm', 'mar'):.1f}, "
             f"closing spread {miss(cmp_, 'close', 'mar'):.1f}. WarrenNolan against the closing spread: {rec(wl(cmp_, 'wm', 'close', 'mar'))}.</p>")
    return ("<div class='card'><h3>How our side has done</h3><p class='note'>Wins and losses if you always took our side. You need 52.4% at a price of 1.91.</p>"
            + tab("Spread, against the first line", "fm", "first", "mar") + tab("Spread, against the closing line", "m", "close", "mar") + v
            + "<details><summary>Totals</summary>" + tab("Total, against the first line", "ft", "ftot", "tot") + tab("Total, against the closing line", "t", "ctot", "tot") + "</details>"
            "<p class='note'>In the test columns, the first line is DraftKings' opener. In the live column, it's the first line this page saw. The test used only what was known before each game, "
            "but it was run after those games were played, so the live column is the one to trust as it fills up.</p></div>")


# ---------------------------------------------------------------- cards
def side(gap, a, h):
    return h if gap > 0 else a


def card(r, FP, P):
    A, H = r["away"], r["home"]
    tip = datetime.fromisoformat(r["tip"])
    m, t, sp, to = (num(r[k]) for k in ("our_spread", "our_total", "spread", "total"))
    wn, wt, fs, ft = (num(r[k]) for k in ("wn_spread", "wn_total", "first_spread", "first_total"))
    op, ot = num(r["open_spread"]), num(r["open_total"])
    o = [f"<div class='card' id='g{r['event_id']}'><h3>{E(A)} {'vs' if r['neutral'] == '1' else '@'} {E(H)}<span>{tip:%-I:%M %p}</span></h3>"]
    cell = lambda v, l, tot=False: "–" if v is None else f"{v:.1f}" if tot else f"{sgn(round(v, 1))}"
    bet = lambda v, l, a, b: f"{b if v > l else a} {l:g}" if a == "Under" else f"{b} {sgn(-l)}" if v > l else f"{a} {sgn(l)}"      # the side and number it likes
    gapt = lambda v, l, a, b: "" if None in (v, l) or round(abs(v - l), 1) == 0 else f"<div style='font-size:13px'>{E(bet(v, l, a, b))}</div>"
    good = []

    def past_(v, l, a, b, keys, who):
        """How this model's side did against the close when it was about this far off."""
        if None in (v, l) or round(abs(v - l), 1) == 0:
            return ""
        g = round(abs(v - l), 1)
        lo, hi = next((x, y) for _, x, y in BANDS if x <= g < y)
        w, n = wl(P, *keys, lo, hi)[0], sum(wl(P, *keys, lo, hi))
        if n < 30:
            return f"<small>{w}-{n - w}, too few</small>" if n else "<small>no record yet</small>"
        ok = 100 * w / n >= 52.4
        if ok:
            good.append(f"{who} on {bet(v, l, a, b)}")
        return f"<div style='font-size:13px;white-space:nowrap'><b>{100 * w / n:.0f}%{' \u2713' if ok else ''}</b> <span style='color:var(--muted)'>({w}-{n - w})</span></div>"
    S_ = lambda v, k, who: gapt(v, sp, A, H) + past_(v, sp, A, H, (k, "close", "mar"), who)
    T_ = lambda v, k, who: gapt(v, to, "Under", "Over") + past_(v, to, "Under", "Over", (k, "ctot", "tot"), who)
    o.append(f"<table class='pj'><tr><th class='l'></th><th>{E(A)} spread</th><th>Total</th></tr>"
             f"<tr><td class='l'><b>DraftKings</b></td><td>{'–' if sp is None else sgn(sp)}</td><td>{'–' if to is None else f'{to:g}'}</td></tr>"
             f"<tr><td class='l'>Our model</td><td>{cell(m, sp)}{S_(m, 'm', 'Our model')}</td><td>{cell(t, to, True)}{T_(t, 't', 'Our model')}</td></tr>"
             f"<tr><td class='l'>WarrenNolan</td><td>{cell(wn, sp)}{S_(wn, 'wm', 'WarrenNolan')}</td><td>{cell(wt, to, True)}{T_(wt, 'wt', 'WarrenNolan')}</td></tr></table>")
    if sp is not None or to is not None:
        o.append("<p class='note' style='margin:6px 0 0'>" + (f"Past the 52.4% needed at 1.91: {E(', '.join(good))}." if good else "None of these has won the 52.4% needed at 1.91.") + "</p>")
    mv = []
    for n, a, b, c in ((f"{A} spread", op if op is not None else fs, sp, sgn), ("Total", ot if ot is not None else ft, to, lambda x: f"{x:g}")):
        if None not in (a, b):
            mv.append(f"{n} opened {c(a)}" + (f", now {c(b)}" if a != b else ", no move"))
    if mv:
        o.append(f"<p class='note' style='margin:6px 0 0'>{E('. '.join(mv))}.</p>")
    M = []
    x = fp.above(m, sp, FP["spread"])
    if x is not None and fp.dec(r["px_away"]) and fp.dec(r["px_home"]):
        M.append(("Spread", f"{A} {sgn(sp)}", f"{H} {sgn(-sp)}", 1 - x, fp.dec(r["px_away"]), fp.dec(r["px_home"]), FP["spread"]["w"]))
    x = fp.above(t, to, FP["total"])
    if x is not None and fp.dec(r["px_over"]) and fp.dec(r["px_under"]):
        M.append((f"Total {to:g}", "Over", "Under", x, fp.dec(r["px_over"]), fp.dec(r["px_under"]), FP["total"]["w"]))
    if M:
        o.append(f"<details><summary>Our fair price and edge</summary>{fp.table(M)}</details>")
    heads, checks = [], []
    for mk, mine, line, f, k, a, b in (("Spread", m, sp, "mar", ("m", "close"), A, H), ("Total", t, to, "tot", ("t", "ctot"), "the under", "the over")):
        if None not in (mine, line) and gapcheck.far(abs(mine - line), 6):
            w, l = wl(P, *k, f, 6)
            heads.append(f"{mk}: {abs(mine - line):.1f} points toward {b if mine > line else a}. " + gapcheck.record(w, l, "at 6+ points against the close"))
    if heads:
        checks.append("Injury and lineup news. We have no women's injury report, so look it up before trusting this.")
        if wn is not None and None not in (m, sp) and (wn > sp) != (m > sp):
            checks.append("WarrenNolan is on the other side of the spread.")
        o.append(gapcheck.box(heads, checks))
    out = [f"{n} ({num(v):.1f} points)" for n, v in ((A, r["out_away"]), (H, r["out_home"])) if (num(v) or 0) >= 1]
    if out:
        o.append(f"<p class='note' style='margin:6px 0 0'>Counted against a team because a regular missed its last game: {E(', '.join(out))}. If she's back, our number is too low on that team.</p>")
    return "".join(o) + "</div>"


def page(now, rows, P, FP, notes, info):
    up = sorted((r for r in rows if datetime.fromisoformat(r["tip"]) > now), key=lambda r: r["tip"])
    lined = [r for r in up if num(r["spread"]) is not None or num(r["total"]) is not None]
    rest = [r for r in up if r not in lined and num(r["our_spread"]) is not None]
    o, day = [], None
    for r in lined:
        d = datetime.fromisoformat(r["tip"])
        if d.date() != day:
            day = d.date()
            o.append(f"<h2 class='day'>{d:%A, %B} {d.day}</h2>")
        o.append(card(r, FP, P))
    if not lined:
        o.append("<div class='card'><p style='margin:0'>DraftKings, the one book this page checks, hasn't posted lines yet. Other books may have. Until it does, here is what each model says.</p></div>" if rest else
                 "<div class='card'><p style='margin:0'>No women's games with a DraftKings line right now.</p></div>")

    def says(r, sp, tot):
        """The favorite and by how much, with the total under it."""
        v, t = num(r[sp]), num(r[tot])
        if v is None:
            return "<small>not posted yet</small>"
        v = round(v, 1)
        return ("Even" if v == 0 else f"{E(r['home'] if v > 0 else r['away'])} {-abs(v):g}") + (f"<small>Total {t:.1f}</small>" if t is not None else "")
    days = {}
    for r in rest[:250]:
        days.setdefault(r["date"], []).append(r)
    for i, (d_, L) in enumerate(days.items()):                    # with no lines up, the next day's games are open at the top
        d = datetime.fromisoformat(d_)
        o.append(f"<div class='card'><details{' open' if i == 0 and not lined else ''}><summary>{d:%A, %B} {d.day}: {len(L)} game{'s' if len(L) != 1 else ''}, no DraftKings line yet</summary>"
                 "<table class='pj'><tr><th class='l'>Game</th><th>Our model</th><th>WarrenNolan</th></tr>" + "".join(
                     f"<tr><td class='l'>{E(r['away'])} {'vs' if r['neutral'] == '1' else '@'} {E(r['home'])}<small>{datetime.fromisoformat(r['tip']):%-I:%M %p}</small></td>"
                     f"<td>{says(r, 'our_spread', 'our_total')}</td><td>{says(r, 'wn_spread', 'wn_total')}</td></tr>" for r in L) + "</table></details></div>")
    warn = f"<div class='t' style='margin:0 0 12px'>{E(' '.join(notes))}</div>" if notes else ""
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>NCAAW tracker</title><style>{nba.CSS}</style></head>"
            f"<body data-ts='{int(now.timestamp())}'><main>{nav.tabs('ncaaw')}<h1>Women's college basketball</h1><p class='sub'>Updated {nba.t12(now)} ET. {E(info)}</p>{KALSHI}{warn}"
            + "".join(o) + board(P)
            + f"<p class='note'>Spreads are from the road team's side. Win % = how often that model's side covered the closing line in past games when it was about this far off (0\u20131.9, 2\u20133.9, 4\u20135.9 or 6+ points). \u2713 means past 52.4%, which can still be luck. Fair: this game replayed against our misses in {FP['spread']['n']:,} past games. Adj. edge: what's left after pulling our number toward the market. "
              f"Trust is how much of our disagreement with closing lines the record has proved real; it's measured again every run. Blue means still above zero, before any injury news. "
              "These markets have low limits, and lines can move quickly.</p></main></body></html>")


def main(now=None, sched=None, model=None, wn=None):
    now = now or datetime.now(ET)
    base, notes = wm.settings(), []
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if now.year * 12 + now.month > base["season"] * 12 + 4 or now.year * 12 + now.month < base["season"] * 12 - 2:
        print("Out of season: nothing to do.")
        return
    sched = schedule(now, notes) if sched is None else sched
    if not sched and not os.path.exists(GAMES):
        notes.append("No schedule could be read yet.")
    extra = [dict(event_id=g["event_id"], date_et=g["date"], away_id=g["away_id"], home_id=g["home_id"], away_score=g["away_score"], home_score=g["home_score"], neutral=g["neutral"])
             for g in sched.values() if g["final"] and None not in (g["away_score"], g["home_score"])]
    info, M = "", None
    try:
        M, n, late, thr = model or wm.load(base, extra)
        d = datetime.fromisoformat(thr)
        info = f"Box scores through {d:%b} {d.day}."
    except Exception as e:
        print("model data failed", repr(e)[:200])
        notes.append("This season's box scores couldn't be read, so our numbers were not refreshed.")
    W, seen, missed = warren(now, base["season"], sched, notes) if wn is None else wn
    probe(state) if model is None else None
    rows = {r["event_id"]: r for r in read(GAMES)}
    stamp = f"{now:%Y-%m-%d %H:%M}"
    for i, g in sched.items():
        r = rows.get(i)
        if g["tip"] > now and "POSTPONED" not in g["state"] and "CANCELED" not in g["state"]:
            r = rows.setdefault(i, {k: "" for k in F})
            r.update(event_id=i, date=g["date"], tip=g["tip"].isoformat(timespec="minutes"), away_id=g["away_id"], home_id=g["home_id"], away=g["away"], home=g["home"], neutral=g["neutral"], conf=g["conf"], note=g["note"])
            if M and g["away_id"] in M.ix and g["home_id"] in M.ix:
                a, b, xa, xh = M.project(g["away_id"], g["home_id"], g["date"], g["neutral"] == "1")
                r.update(our_spread=f"{a:.1f}", our_total=f"{b:.1f}", out_away=f"{xa:.1f}", out_home=f"{xh:.1f}")
            if i in W:
                r.update(wn_spread=f"{W[i][0]:.1f}", wn_total=f"{W[i][1]:.1f}")
            o = g["odds"]
            for k in ("spread", "total", "open_spread", "open_total", "px_away", "px_home", "px_over", "px_under", "ml_away", "ml_home"):
                if o[k] not in (None, ""):
                    r[k] = o[k] if isinstance(o[k], str) else g_(o[k])
                    r["seen"] = stamp
            if not r["first_spread"] and o["spread"] is not None and r["our_spread"]:
                r.update(first_spread=g_(o["spread"]), first_our_spread=r["our_spread"], first_px_away=o["px_away"], first_px_home=o["px_home"], first_seen=r["first_seen"] or stamp)
            if not r["first_total"] and o["total"] is not None and r["our_total"]:
                r.update(first_total=g_(o["total"]), first_our_total=r["our_total"], first_seen=r["first_seen"] or stamp)
        elif r and g["final"] and None not in (g["away_score"], g["home_score"]):
            r.update(away_score=g_(g["away_score"]), home_score=g_(g["home_score"]))
        elif r and ("POSTPONED" in g["state"] or "CANCELED" in g["state"]) and not r["home_score"]:
            rows.pop(i)
    L = sorted(rows.values(), key=lambda r: (r["tip"], r["event_id"]))
    P = past(L)
    H = state.setdefault("lines", {})                                     # every line change for games ahead: [time, spread, total]
    for r in L:
        if datetime.fromisoformat(r["tip"]) > now and (num(r["spread"]) is not None or num(r["total"]) is not None):
            x, h = [num(r["spread"]), num(r["total"])], H.setdefault(r["event_id"], [])
            if not h or h[-1][1:] != x:
                h.append([f"{stamp}:00", *x])
    for i in [i for i in H if i not in rows or datetime.fromisoformat(rows[i]["tip"]) < now]:
        H.pop(i)
    FP = {"spread": fp.pack([(r["m"], r["close"], r["mar"]) for r in P]), "total": fp.pack([(r["t"], r["ctot"], r["tot"]) for r in P])}
    with open(GAMES, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, F, extrasaction="ignore")
        w.writeheader()
        w.writerows(L)
    os.makedirs("docs", exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(page(now, L, P, FP, notes, info))
    if M and getattr(M, "played", None):                          # rank, record and recent form for the cards
        try:
            import teamform
            lines = {r["event_id"]: (num(r["close_spread"]), num(r["close_total"])) for r in read("wbb_history.csv")}
            lines.update({r["event_id"]: (num(r["spread"]), num(r["total"])) for r in L})
            state["form"] = teamform.women(M, M.played, lines, f"{now:%Y-%m-%d}")
        except Exception as e:
            print("team form skipped:", repr(e)[:160])
    json.dump(state, open(STATE, "w"), separators=(",", ":"))
    ahead = [r for r in L if datetime.fromisoformat(r["tip"]) > now]
    S = [f"Women's college run {now:%Y-%m-%d %I:%M %p} ET", f"Games ahead: {len(ahead)}; with our number {sum(bool(r['our_spread']) for r in ahead)}, a spread {sum(bool(r['spread']) for r in ahead)}, WarrenNolan {sum(bool(r['wn_spread']) for r in ahead)}",
         f"WarrenNolan games read: {seen}. Not matched: {len(missed)} {'; '.join(missed[:8])}", info + (f" {late} newer finals added from the scoreboard." if M else ""),
         f"Trust: spread {100 * FP['spread']['w']:.0f}% on {FP['spread']['n']} games, total {100 * FP['total']['w']:.0f}% on {FP['total']['n']}", f"Live games graded: {sum(r['kind'] == 'live' for r in P)}"]
    S += [f"Note: {n}" for n in notes] + ["ScoresAndOdds women's pages: " + "; ".join(f"{k}: {v}" for k, v in state.get("sao", {}).items())]
    open(STATUS, "w", encoding="utf-8").write("\n".join(S) + "\n")
    print("\n".join(S))


if __name__ == "__main__":
    main()
