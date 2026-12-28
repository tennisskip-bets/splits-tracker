"""Version 2 of the site, at docs/v2/. It only reads what the trackers saved, so the current pages are not touched.

Pages so far: Home and NBA. The other tabs open the current pages until their version 2 is built.
A pick needs a record of MIN_N+ games whose win % is at least CUSHION points above what the price needs. Every pick is
written to v2_picks.csv the first time it shows, with the line and price at that moment, and graded after the game.
Rules fixed 2026-12-28.
"""
import csv
import html
import os
import re
import subprocess
import sys
from datetime import datetime

import fairprice
import nav
import nba_tracker as nba

E, num, ET, dec = html.escape, nba.num, nba.ET, fairprice.dec
OUT, PICKS = "docs/v2", "v2_picks.csv"
PF = ["key", "seen", "sport", "game", "bet", "side", "pick", "line", "price", "need", "why", "tip", "ref", "result"]
MIN_N, CUSHION, FEW, ML_TRUST = 100, 1.0, 30, 0.5
AWAY, HOME = "#1d5fc4", "#c2540a"
ICON = {
    "home": "M4 11 L12 4 L20 11 M6 9.5 V20 H18 V9.5 M10 20 V14 H14 V20",
    "nba": "M12 3 a9 9 0 1 0 0.01 0 M3 12 H21 M12 3 V21 M5.6 5.6 C9 9 9 15 5.6 18.4 M18.4 5.6 C15 9 15 15 18.4 18.4",
    "ncaab": "M2 9 L12 4 L22 9 L12 14 Z M6 11.5 V16 C8 19 16 19 18 16 V11.5 M22 9 V15",
    "ncaaw": "M4 4 H20 V13 H16 M8 13 H4 V4 M8 11 H16 M8 11 L10 20 H14 L16 11 M9 15.5 H15",
    "nhl": "M3 9 C3 5.5 21 5.5 21 9 C21 12.5 3 12.5 3 9 Z M3 9 V15 C3 18.5 21 18.5 21 15 V9",
    "tennis": "M12 3 a9 9 0 1 0 0.01 0 M5.2 6.2 C10 9 10 15 5.2 17.8 M18.8 6.2 C14 9 14 15 18.8 17.8"}
TABS = (("home", "index.html", "Home"), ("nba", "nba.html", "NBA"), ("ncaab", "../ncaab.html", "NCAAB"), ("ncaaw", "../ncaaw.html", "NCAAW"),
        ("nhl", "../nhl.html", "NHL"), ("tennis", "../tennis.html", "Tennis"))
CSS = """:root{color-scheme:light;--line:#b9c4bd;--text:#12261f;--card:#fff}*{box-sizing:border-box}body{margin:0;background:#edf0ed;color:#14211b;font:15px/1.4 Inter,system-ui,sans-serif;-webkit-text-size-adjust:100%}
main{max-width:520px;margin:0 auto}h1,h2,h3{font-family:'Barlow Condensed',sans-serif;font-weight:700;margin:0;line-height:1.1}h1{font-size:38px}h2{font-size:26px}h3{font-size:25px}p{margin:0}a{color:#1a5a3e}button{font-family:inherit}
:focus-visible{outline:3px solid #2f8f63;outline-offset:2px}.bar{background:#12261f;position:sticky;top:0;z-index:20}.bar nav{max-width:520px;margin:0 auto;padding:8px;display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:2px}
.bar a{height:58px;border-radius:12px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;color:#e6eee9;text-decoration:none;font-size:12px;font-weight:600}.bar a.on{background:#c9f26b;color:#12261f}
header{padding:22px 16px 16px}.sub{font-size:14px;color:#4a5750}.sec{padding:26px 16px 12px}.tiles{margin:0 16px;background:#12261f;border-radius:16px;padding:6px 0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
.tiles div{padding:14px 16px}.tiles b{display:block;font:700 42px/1 'Barlow Condensed',sans-serif;color:#c9f26b;margin-bottom:4px;white-space:nowrap}.tiles span{display:block;font-size:13px;line-height:1.35;color:#d5e0da}
.list{padding:0 16px;display:flex;flex-direction:column;gap:12px}.card{background:#fff;border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:14px;scroll-margin-top:84px}.hd{display:flex;justify-content:space-between;align-items:baseline;gap:12px}.hd span{font-size:14px;color:#4a5750;white-space:nowrap}
.mk{display:grid;gap:5px}.mk button{min-height:52px;border:1px solid #b9c4bd;border-radius:10px;background:#fff;color:#14211b;padding:4px;cursor:pointer;font-size:13px;line-height:1.3}.mk b{display:block;font-size:14px}.mk .y{background:#dcf59f}.mk button.on{background:#12261f;border-color:#12261f;color:#fff}.mk .y.on{color:#c9f26b}
.pn{display:flex;flex-direction:column;gap:14px}.pn[hidden]{display:none}.v{background:#e3e7e4;border-radius:10px;padding:11px 12px;font-size:14px;color:#2c3a33}.v b{display:block;font-size:16px;line-height:1.25;color:#14211b;margin-bottom:2px}.v.y{background:#dcf59f}.v.y b{font-size:20px}.v i{display:block;font-style:normal;font-weight:600;margin-top:4px}
.t{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr) minmax(0,1fr);gap:4px;align-items:center;text-align:center;font-size:14px;line-height:1.2}.t .l{text-align:left;font-size:13px;line-height:1.3;color:#3f4c45}.t .l b{display:block;color:#14211b}.c{border-radius:8px;min-height:44px;font-size:16px;font-weight:700;display:flex;flex-direction:column;align-items:center;justify-content:center}.c small{font-size:12px;font-weight:500;color:#3f4c45}.g{background:#edf0ed}.w{background:#dcf59f}
.ch{background:#edf0ed;border-radius:10px;padding:11px 12px;font-size:13px;color:#2c3a33}.ch svg{display:block;width:100%;font-family:Inter,sans-serif;margin-bottom:6px}.tg{display:flex;flex-wrap:wrap;gap:6px}.tg span{border:1px solid #b9c4bd;border-radius:8px;padding:5px 9px;font-size:13px}
details{font-size:14px;color:#2c3a33}summary{min-height:44px;border:1px solid #b9c4bd;border-radius:10px;color:#1a5a3e;font-weight:600;cursor:pointer;display:flex;align-items:center;justify-content:center;list-style:none}summary::-webkit-details-marker{display:none}details p{margin-top:8px}
.sy{display:grid;grid-template-columns:minmax(0,1fr) repeat(4,43px);gap:3px;align-items:center;font-size:13px;line-height:1.3}.sy .h{font-size:11px;color:#4a5750;text-align:center;line-height:1.2}.sy .n{border-radius:7px;height:34px;display:flex;align-items:center;justify-content:center;font-weight:700}
.row{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 0;border-top:1px solid #d5dbd6;font-size:14px;color:inherit;text-decoration:none}.row:first-child{border-top:0;padding-top:0}.row:last-child{padding-bottom:0}.row span span{display:block;font-size:13px;color:#4a5750}.row em{font-style:normal;font-weight:700;text-align:right;white-space:nowrap}.btn{min-height:44px;border-radius:10px;background:#12261f;color:#fff;font-size:14px;font-weight:600;text-decoration:none;display:flex;align-items:center;justify-content:center}.foot{padding:16px 16px 90px;font-size:13px;color:#4a5750}"""
JS = """document.addEventListener('click',function(e){var b=e.target.closest('.mk button');if(!b)return;var c=b.closest('.card'),i=b.dataset.i;c.querySelectorAll('.mk button').forEach(function(x){var o=x===b;x.classList.toggle('on',o);x.setAttribute('aria-pressed',o)});c.querySelectorAll('.pn').forEach(function(p){p.hidden=p.dataset.i!==i})})"""


# ---- small helpers
def need(p):
    return 100 / p


def split(r):
    w, l = (int(x) for x in r.split("-")[:2])
    return w, l


def clears(w, l, price):
    """The one rule for a pick: enough games, and a win % that beats what the price needs by the cushion."""
    return bool(price) and w + l >= MIN_N and 100 * w / (w + l) >= need(price) + CUSHION


def worst_price(w, l):
    """Lowest price that still clears the rule."""
    p = 100 / (100 * w / (w + l) - CUSHION)
    return int(p * 100 + 0.9999) / 100


# ---- pick log
def read_picks():
    return {r["key"]: r for r in nba.read(PICKS)} if os.path.exists(PICKS) else {}


def log_pick(P, now, **k):
    key = f"{k['ref']}|{k['bet']}"
    if key not in P:
        P[key] = {"key": key, "seen": now.strftime("%Y-%m-%d %H:%M"), "result": "", **k}


def grade(P, done):
    """Grade each pick at the line it was first shown at, not the closing line."""
    try:
        col = {r["slug"]: r for r in nba.read("results.csv")}
    except OSError:
        col = {}
    for r in P.values():
        if r["result"]:
            continue
        if r["sport"] == "NBA":
            s = done.get(r["ref"].split("/")[-1])
            a, h = (s["as"], s["hs"]) if s else (None, None)
        else:
            s = col.get(r["ref"])
            a, h = (num(s["away_score"]), num(s["home_score"])) if s else (None, None)
        if a is None or h is None:
            continue
        line = float(r["line"])
        x = (a - h + line if r["side"] == "a" else h - a + line) if r["bet"] == "Spread" else (a + h - line) * (1 if r["side"] == "a" else -1)
        r["result"] = "push" if x == 0 else "won" if x > 0 else "lost"


def tally(P, sport=None):
    L = [r for r in P.values() if r["result"] in ("won", "lost") and sport in (None, r["sport"])]
    w = sum(r["result"] == "won" for r in L)
    u = sum(float(r["price"]) - 1 if r["result"] == "won" else -1 for r in L)
    return w, len(L) - w, u


# ---- chart: line on top, money % minus bets % below (blue = away or over, orange = home or under)
def chart(rows, col, b, m, up, dn, kind, last_seen):
    L = []
    for r in rows:
        v = dec(r[col]) if kind == "price" else num(r[col])
        if v is None:
            continue
        x, y = num(r[b]), num(r[m])
        q = None if x is None or y is None else y - x
        t = nba.when(r["ts"])
        if not L or (v, q) != L[-1][1:]:
            L.append((t, v, q))
    if not L:
        return ""
    end = max(L[-1][0], nba.when(last_seen)) if last_seen else L[-1][0]
    L.append((end, *L[-1][1:]))
    t0, span = L[0][0], max((end - L[0][0]).total_seconds(), 1)
    X = lambda t: f"{318 * (t - t0).total_seconds() / span:.1f}"
    vs, gs = [v for _, v, _ in L], [(t, q) for t, _, q in L if q is not None]
    lo, hi = min(vs), max(vs)
    Y = lambda v: f"{40 if hi == lo else 56 - 32 * (v - lo) / (hi - lo):.1f}"
    top = max([20] + [abs(q) for _, q in gs])
    Z = lambda q: f"{144 - 34 * q / top:.1f}"
    f = (lambda v: f"{v:.2f}") if kind == "price" else nba.sgn if kind == "spread" else (lambda v: f"{v:g}")
    name = {"spread": f"Spread, {up}", "total": "Total", "price": f"Price, {up}"}[kind]
    line = " ".join(f"H{X(t)}V{Y(v)}" if i else f"M{X(t)} {Y(v)}" for i, (t, v, _) in enumerate(L))
    T = 'font-size="13" font-weight="600"'
    s = (f'<text x="0" y="13" {T}>{E(name)}</text><text x="318" y="13" {T} text-anchor="end">{f(vs[0])} \u2192 {f(vs[-1])}</text>'
         f'<path d="{line}" fill="none" stroke="#14211b" stroke-width="2"/>')
    alt, words, yx, H = f"{name} went from {f(vs[0])} to {f(vs[-1])}.", "No bets or money posted yet", 74, 78
    if gs:
        yx, H, q = 208, 212, gs[-1][1]
        area = lambda g: f"M{X(gs[0][0])} 144 " + " ".join(f"H{X(t)}V{Z(g(v))}" for t, v in gs) + " V144 Z"
        big = 0.05 if kind == "price" else 0.5
        mv = "".join(f'<path d="M{X(t)} 110 V178" stroke="#7d8a83" stroke-dasharray="2 4"/>' for (_, v0, _), (t, v, _) in zip(L, L[1:]) if abs(v - v0) >= big - 1e-9)
        who = "Even" if q == 0 else f"{up if q > 0 else dn} +{abs(q):.0f}"
        hal = 'font-size="12" font-weight="700" stroke="#edf0ed" stroke-width="4" paint-order="stroke"'
        s += (f'<path d="M0 68 H320" stroke="#c6cfc9"/><text x="0" y="88" {T}>Money % minus bets %</text>'
              f'<text x="318" y="88" {T} text-anchor="end" fill="{"#14211b" if q == 0 else AWAY if q > 0 else "#b04a06"}">{E(who)}</text>{mv}'
              f'<path d="{area(lambda v: max(v, 0))}" fill="{AWAY}"/><path d="{area(lambda v: min(v, 0))}" fill="{HOME}"/><path d="M0 144 H318" stroke="#14211b"/>'
              f'<text x="0" y="105" fill="{AWAY}" {hal}>{E(up)}</text><text x="0" y="192" fill="#b04a06" {hal}>{E(dn)}</text>')
        r = next(r for r in reversed(rows) if num(r[b]) is not None and num(r[m]) is not None)
        words = f"{E(up)}: {num(r[b]):.0f}% of bets, {num(r[m]):.0f}% of money"
        alt += f" Money minus bets: {who}."
    s += f'<text x="0" y="{yx}" font-size="11" fill="#4a5750">{nba.t12(t0)}</text><text x="318" y="{yx}" font-size="11" fill="#4a5750" text-anchor="end">{nba.t12(end)}</text>'
    return f'<div class="ch"><svg viewBox="0 0 320 {H}" role="img" aria-label="{E(alt)}" fill="#14211b">{s}</svg>{words}</div>'


# ---- one bet type on a card
def cell(big="", small="", cls=""):
    return f"<span class='c {cls}'>{big}{f'<small>{small}</small>' if small else ''}</span>"


def panel(i, on, m, ch):
    rows = ""
    if m["pa"] and m["ph"]:
        rows = "<span class='l'><b>Price</b></span>" + "".join(cell(f"{p:.2f}", f"needs {need(p):.0f}%") for p in (m["pa"], m["ph"]))
    rows += "".join(f"<span class='l'><b>{E(n)}</b>{E(sub)}</span>{a}{b}" for n, sub, a, b in m["rows"])
    t = f"<div class='t'><span class='l'>{m['hd']}</span><b>{E(m['a'])}</b><b>{E(m['h'])}</b>{rows}</div>" if rows else ""
    till = f"<i>{E(m['till'])}</i>" if m.get("till") else ""
    return (f"<div class='pn' data-i='{i}'{'' if on else ' hidden'}><div class='v{' y' if m['yes'] else ''}'><b>{E(m['pick'])}</b>{E(m['why'])}{till}</div>{t}{ch}</div>")


def card(gid, title, when, M, after=""):
    """M = [(market, chart html)]. Opens on the first pick, or on the first bet type."""
    on = next((i for i, (m, _) in enumerate(M) if m["yes"]), 0)
    b = "".join(f"<button type='button' data-i='{i}' class='{'y ' if m['yes'] else ''}{'on' if i == on else ''}' aria-pressed='{'true' if i == on else 'false'}'><b>{m['name']}</b>{m['st']}</button>" for i, (m, _) in enumerate(M))
    return (f"<article class='card' id='{E(gid)}'><div class='hd'><h3>{E(title)}</h3><span>{when}</span></div><div class='mk' style='grid-template-columns:repeat({len(M)},minmax(0,1fr))'>{b}</div>"
            + "".join(panel(i, i == on, m, ch) for i, (m, ch) in enumerate(M)) + after + "</article>")


# ---- NBA
class Nba:
    def __init__(self, now):
        self.now, S = now, nba.all_rows()
        self.done = {s["id"]: s for s in S}
        back = {r["event_id"]: r for r in nba.read(nba.BACK)}
        games = nba.read(nba.GAMES)
        self.by, tags = {}, {}
        for r in nba.read(nba.LOG):
            self.by.setdefault(r["game"], []).append(r)
        for g in games:
            s = self.done.get(g.get("event_id"))
            if s:
                for mk, code, side in nba.tags_for(g, self.by.get(g["game"], [])):
                    tags.setdefault((mk, code), []).append(nba.result(mk, side, s))
        self.tags = {k: nba.rec(v) for k, v in tags.items()}
        past = [(num(b["hm"]), num(b["tot"]), self.done[i]) for i, b in back.items() if i in self.done and num(b["hm"]) is not None]
        self.G = {"our": nba.grade_model(past),
                  "bpi": nba.grade_model([(num(g["bpi_hm"]), num(g.get("bpi_tot")), self.done[g["event_id"]]) for g in games if g.get("event_id") in self.done and num(g.get("bpi_hm")) is not None])}
        self.spread = fairprice.pack([(h, s["cs"], s["hs"] - s["as"]) for h, _, s in past])
        px, ml = {r["event_id"]: r for f in (nba.HIST, nba.SEASON) for r in nba.read(f)}, []
        for i, b in back.items():
            s, r, h = self.done.get(i), px.get(i) or {}, num(b["hm"])
            da, db = dec(r.get("ml_away")), dec(r.get("ml_home"))
            x = fairprice.above(h, 0, self.spread) if s and da and db else None
            if x is not None:
                ml.append((1 - x, fairprice.market(da, db), int(s["as"] > s["hs"])))
        self.trust = fairprice.trust_probs(ml)
        self.injlog, self.ppg, self.inj = nba.read(nba.INJLOG), nba.ppg_map(), nba.read(nba.INJ)
        self.up = sorted((g for g in games if nba.parse_time(g.get("tip_et")) and nba.parse_time(g["tip_et"]) > now), key=lambda g: g["tip_et"])

    def good_to(self, mk, mine, line, side, price):
        """The worst line this pick still clears at the same price, moving half a point at a time."""
        i, best = (1, line) if mk == "spread" else (2, line)
        step = -0.5 if side == ("a" if mk == "spread" else "b") else 0.5      # each half point here is worse for our side
        x = line + step
        while abs(x - line) <= 6:
            lean = nba.lean_of(mk, mine, x)
            if not lean or lean != nba.lean_of(mk, mine, line):
                break
            rc = nba.band_record(self.G["our"], abs(mine - x), i)
            if not rc or not clears(*split(rc[0]), price):
                break
            best, x = x, x + step
        return best

    def lines(self, g, mk, P):
        """Spread or total. Side 'a' is away or over, 'h' is home or under."""
        A, H, sp = g["away"], g["home"], mk == "spread"
        i, line = (1 if sp else 2), num(g.get(mk))
        name = "Spread" if sp else "Total"
        pa, ph = (dec(g.get(k)) for k in (("spread_apx", "spread_hpx") if sp else ("over_px", "under_px")))
        blind, stars, und = nba.rating_blind(g, self.injlog, self.ppg), nba.star_news(g, self.injlog, self.ppg), nba.undecided(g, self.inj, self.ppg)
        label = lambda s, x=line: "" if x is None else (f"{A} {nba.sgn(x)}" if s == "a" else f"{H} {nba.sgn(-x)}") if sp else f"{'Over' if s == 'a' else 'Under'} {x:g}"
        rows, S = [], {}
        for nm, k in (("Our model", "our"), ("ESPN BPI", "bpi")):
            mine = num(g.get(k + ("_hm" if sp else "_tot")))
            if mine is None:
                continue
            sub = nba.by_text(A, H, mine)[0].upper() + nba.by_text(A, H, mine)[1:] if sp else f"Says {mine:.1f}"
            if k == "our" and blind:
                rows.append((nm, "Out of date, injury news", "", ""))
                continue
            if k == "bpi" and stars:
                sub += ", may miss injury news"
            c = nba.lean_of(mk, mine, line)                                   # 'b' = toward home or over
            if not c:
                rows.append((nm, sub + ("" if line is None else ", no lean"), cell(), cell()))
                S[k] = (c, 0, 0, mine)
                continue
            side = ("h" if c == "b" else "a") if sp else ("a" if c == "b" else "h")
            rc = nba.band_record(self.G[k], abs(mine - line), i)
            w, l = split(rc[0]) if rc else (0, 0)
            ok = clears(w, l, pa if side == "a" else ph)
            x = cell(f"{100 * w / (w + l):.0f}%", rc[0], "w" if ok else "g") if w + l >= FEW else cell(rc[0] if rc else "This side", "too few" if rc else "no record", "g")
            rows.append((nm, sub, x if side == "a" else cell(), x if side == "h" else cell()))
            S[k] = (side, w, l, mine)
        m = {"name": name, "a": label("a"), "h": label("h"), "pa": pa, "ph": ph, "rows": rows, "hd": "Past win % on its side" if line is not None else "Projections", "yes": False}
        if line is None or not pa or not ph:
            return {**m, "pick": "Waiting on a line", "why": "No sportsbook line has been saved for this yet.", "st": "Waiting", "pa": None, "ph": None}
        side, w, l, mine = S.get("our", ("", 0, 0, None))
        price = pa if side == "a" else ph
        b = S.get("bpi", ("",))[0]
        ref, old = f"{g['game']}/{g['event_id']}", None
        old = P.get(f"{ref}|{name}")
        if side and clears(w, l, price):
            gt, wp = self.good_to(mk, mine, line, "a" if side == "a" else "b", price), worst_price(w, l)
            why = f"Our model's leans this size win {100 * w / (w + l):.0f}% ({w}-{l}). This price needs {need(price):.0f}%."
            why += " ESPN leans the same way." if b == side else " ESPN leans the other way." if b else ""
            if und:
                why += f" Waiting on {und[0][0]} ({und[0][1]})."
            ln = (line if side == "a" else -line) if sp else line
            log_pick(P, self.now, sport="NBA", game=f"{A} @ {H}", bet=name, side=side, pick=label(side), line=f"{ln:g}", price=f"{price:.2f}", need=f"{need(price):.1f}",
                     why=f"our model {w}-{l}", tip=g["tip_et"], ref=ref)
            return {**m, "yes": True, "st": "Take", "pick": f"Take {label(side)} at {price:.2f}", "why": why, "till": f"Good down to {label(side, gt)}, or a price of {wp:.2f}." if gt != line and (sp or side == "h") else f"Good up to {label(side, gt)}, or a price of {wp:.2f}." if gt != line else f"Only at this number, and down to a price of {wp:.2f}."}
        if blind:
            why = f"Our number doesn't know about {' and '.join(blind)} yet, so skip it for now."
        elif not side:
            why = "Our model is too close to the line to like a side."
        elif w + l < MIN_N:
            why = f"Our model likes {label(side)}, but leans this size have only {w + l} graded games."
        elif 100 * w / (w + l) < need(price):
            why = f"Our model likes {label(side)}, but leans this size win {100 * w / (w + l):.0f}% and {price:.2f} needs {need(price):.0f}%."
        else:
            why = f"Our model likes {label(side)}, but its {100 * w / (w + l):.1f}% record is less than {CUSHION:g} point above the {need(price):.1f}% this price needs."
        if old:
            why = f"{old['pick']} at {old['price']} was a pick at {nba.t12(datetime.strptime(old['seen'], '%Y-%m-%d %H:%M'))}. " + why
        return {**m, "pick": "No bet now" if old else "No bet", "st": "No bet now" if old else "No bet", "why": why}

    def money(self, g):
        A, H, pa, ph, h = g["away"], g["home"], dec(g.get("ml_a")), dec(g.get("ml_h")), num(g.get("our_hm"))
        m = {"name": "Money line", "a": A, "h": H, "pa": pa, "ph": ph, "rows": [], "hd": "Chance to win", "yes": False, "pick": "No bet", "st": "No bet"}
        if not pa or not ph:
            return {**m, "pick": "Waiting on a price", "st": "Waiting", "why": "No money line price has been saved for this yet.", "pa": None, "ph": None, "hd": ""}
        x = None if nba.rating_blind(g, self.injlog, self.ppg) or max(pa, ph) >= fairprice.LONG else fairprice.above(h, 0, self.spread)
        if x is None:
            return {**m, "why": "We don't have a fair chance to compare with this price."}
        c = (100 * (1 - x), 100 * x)
        up = (c[0] - need(pa), c[1] - need(ph))
        m["rows"] = [("Our model", "", *(cell(f"{v:.0f}%", "", "w" if d >= CUSHION else "g") for v, d in zip(c, up)))]
        if max(up) < CUSHION:
            return {**m, "why": "Our chance doesn't beat what either price needs."}
        who = A if up[0] >= up[1] else H
        return {**m, "why": f"We have {who} {max(up):.0f} points better than the price, but past games show our money line numbers aren't reliable enough to bet on their own."}

    def markets(self, g, P):
        rows, A, H, ls = self.by.get(g["game"], []), g["away"], g["home"], g.get("last_seen")
        return [(self.lines(g, "spread", P), chart(rows, "spread", "sb", "sm", A, H, "spread", ls)), (self.lines(g, "total", P), chart(rows, "total", "tb", "tm", "Over", "Under", "total", ls)),
                (self.money(g), chart(rows, "ml_a", "mb", "mm", A, H, "price", ls))]

    def after(self, g):
        rows, t = self.by.get(g["game"], []), ""
        for mk, code, side in nba.tags_for(g, rows):
            r = self.tags.get((mk, code))
            t += f"<span><b>{nba.TAGS[code][1]}, {E(nba.tag_side(g, mk, side))}</b> {f'{r[1]} ({r[0]})' if r and r[0] != '0-0' else 'no record yet'}</span>"
        d = ""
        for nm, k, c in ((g["away"], "inj_a", "inj_sa"), (g["home"], "inj_h", "inj_sh")):
            src = "" if (g.get(c) or "").startswith("NBA") else " NBA report not filed yet."
            d += f"<p><b>{E(nm)}:</b> {E(g.get(k) or 'no one listed')}.{src}</p>"
        for ts, x in ((x["ts"], x) for x in nba.game_news(g, self.injlog, self.ppg)[-4:]):
            d += f"<p><b>{nba.t12(nba.when(ts))}:</b> {E(nba.news_text(x, self.ppg))}</p>"
        return (f"<div class='tg'>{t}</div>" if t else "") + f"<details><summary>Injuries and details</summary>{d}<p><a href='../nba.html#{E(g['game'])}'>Full card on the current page</a></p></details>"

    def cards(self, P):
        """[(game, has a pick, html)] for games with a spread or total, and the games still without one."""
        full, wait = [], []
        for g in self.up:
            if num(g.get("spread")) is None and num(g.get("total")) is None:
                wait.append(g)
                continue
            M = self.markets(g, P)
            full.append((g, sum(m["yes"] for m, _ in M), card(g["game"], f"{g['away']} @ {g['home']}", nba.t12(nba.parse_time(g["tip_et"])), M, self.after(g))))
        return full, wait


# ---- men's college systems, from the records the NCAAB report keeps
def college(now, P):
    """[(tip, html)] for games where a system with a good enough record likes a side, plus (games ahead, games that fit any system)."""
    import build_page as bp
    import prices
    import systems
    if not systems.read_stats():
        subprocess.run([sys.executable, "build_report.py"], capture_output=True, timeout=300)
    st, tips, teams, books, px = systems.read_stats(), bp.read_tips(), bp.read_teams(), {r["slug"]: r for r in nba.read("booklines.csv")}, prices.read_prices()
    up = {s: t for s, t in tips.items() if t and t > now}
    out, fits = [], 0
    for slug, tip in sorted(up.items(), key=lambda x: x[1]):
        tm, p, bk = teams.get(slug), px.get(slug) or {}, books.get(slug) or {}
        raw = num(p.get("spread_away")) if num(p.get("spread_away")) is not None else num(bk.get("line_away"))
        if not tm or raw is None:
            continue
        L = [(s, e) for s in systems.SYSTEMS for e in [systems.evaluate(s, raw, tm[0], tm[1], systems._conf(bk.get("conf")), systems._last(st), p)] if e["state"] == "fit"]
        fits += bool(L)
        rows, best = "", None
        for s, e in L:
            r, price = st["records"][s["id"]], systems._dec(e["price"])
            w, l = r["back"][0] + r["fwd"][0], r["back"][1] + r["fwd"][1]
            if clears(w, l, price) and (best is None or w / (w + l) > best[1] / (best[1] + best[2])):
                best = (s, w, l, e, price)
            src = re.findall(r"([\d.]+)%", systems.SRC_WIN.get(s["id"], ""))[:2]
            C = [(f"{float(v):.0f}%", float(v) >= 52.4) for v in src] + [("\u2013", False)] * (2 - len(src))
            for a, b in (r["back"], r["fwd"]):
                C.append((f"{a}-{b}" if a + b < 10 else f"{100 * a / (a + b):.0f}%", a + b >= 10 and 100 * a / (a + b) >= 52.4))
            rows += f"<span><b>{systems.tag(s)}</b> {E(s['short'])}</span>" + "".join(f"<span class='n {'w' if ok else 'g'}'>{v}</span>" for v, ok in C)
        if not best:
            continue
        s, w, l, e, price = best
        name = f"{tm[0]} @ {tm[1]}"
        pick = f"{e['team']} {nba.sgn(e['line'])}"
        log_pick(P, now, sport="NCAAB", game=name, bet="Spread", side="a" if e["side"] == "away" else "h", pick=pick, line=f"{e['line']:g}", price=f"{price:.2f}", need=f"{need(price):.1f}",
                 why=f"{systems.tag(s)} {w}-{l}", tip=tip.strftime("%Y-%m-%d %H:%M"), ref=slug)
        lo, hi = max(s["lo"], 0.5), s["hi"]
        out.append((tip, f"<article class='card'><div class='hd'><h3>{E(name)}</h3><span>{nba.t12(tip)}</span></div><div class='v y'><b>Take {E(pick)} at {price:.2f}</b>System {systems.tag(s)} wins {100 * w / (w + l):.0f}% in our records ({w}-{l}). This price needs {need(price):.0f}%."
                    f"<i>Good from {nba.sgn(lo)} to {nba.sgn(hi)}, down to a price of {worst_price(w, l):.2f}.</i></div>"
                    f"<div class='sy'><span class='l'>Fits {len(L)} system{'' if len(L) == 1 else 's'}</span><span class='h'>Source<br>last yr</span><span class='h'>Source<br>this yr</span><span class='h'>Our<br>test</span><span class='h'>Since<br>added</span>{rows}</div>"
                    f"<a class='btn' href='../ncaab.html#{systems.gid(name)}'>Models and charts</a></article>"))
    return out, len(up), fits


# ---- pages
def shell(active, title, h1, sub, body, now):
    tabs = "".join(f"<a href='{u}'{' class=on aria-current=page' if k == active else ''}><svg width='24' height='24' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='{ICON[k]}'/></svg>{n}</a>" for k, u, n in TABS)
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'><title>{title}</title>"
            "<link rel='preconnect' href='https://fonts.gstatic.com' crossorigin><link rel='stylesheet' href='https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Inter:wght@400;500;600;700&display=swap'>"
            f"<style>{CSS}</style></head><body data-ts='{int(now.timestamp())}'>{nav.FRESH}{nav.TOP}<div class='bar'><nav aria-label='Sports'>{tabs}</nav></div><main><header><h1>{h1}</h1><p class='sub'>{sub}</p></header>{body}</main><script>{JS}</script></body></html>")


def tiles(*T):
    return "<section class='tiles' aria-label='Scoreboard'>" + "".join(f"<div><b>{n}</b><span>{E(l)}</span></div>" for n, l in T) + "</section>"


def sec(h, s=""):
    return f"<div class='sec'><h2>{h}</h2>{f'<p class=sub>{s}</p>' if s else ''}</div>"


def record_tile(P, sport=None):
    w, l, u = tally(P, sport)
    return (f"{w}-{l}", f"Picks since version 2 started, {u:+.1f} units") if w + l else ("0-0", "Picks since version 2 started, none graded yet")


def history(P, sport=None):
    L = sorted((r for r in P.values() if r["result"] and sport in (None, r["sport"])), key=lambda r: r["tip"], reverse=True)[:10]
    if not L:
        return ""
    return sec("Past picks", "Graded at the number shown when each pick first appeared.") + "<div class='list'><div class='card' style='gap:0'>" + "".join(
        f"<div class='row'><span><b>{E(r['pick'])}</b> at {r['price']}<span>{E(r['game'])}</span></span><em>{r['result'].capitalize()}</em></div>" for r in L) + "</div></div>"


RULE = f"A pick needs at least {MIN_N} past games and a win % at least {CUSHION:g} point above what the price needs. Past results don't promise future ones."


def ahead(file, tip, done=lambda r: False, parse=nba.parse_time, now=None):
    try:
        T = [parse(r[tip]) for r in nba.read(file) if r.get(tip) and not done(r)]
        return sorted(t for t in T if t and t > now)
    except Exception as e:
        print(file, "skipped:", repr(e)[:120])
        return []


def build(now):
    P = read_picks()
    N = Nba(now)
    grade(P, N.done)
    full, wait = N.cards(P)
    try:
        col, cn, cf = college(now, P)
    except Exception as e:
        print("college skipped:", repr(e)[:200])
        col, cn, cf = [], None, 0
    run = nba.parse_time((__import__("json").load(open(nba.STATE)) or {}).get("run")) or now
    sub = f"{now:%A, %B %-d}. Updated {nba.t12(run, '%-I:%M %p')} ET, about every 15 min."
    npk = sum(k for _, k, _ in full)
    # NBA page: games with a pick first, then by start time
    order = sorted(full, key=lambda x: (not x[1], x[0]["tip_et"]))
    b = N.G["our"]["bands"] if N.G["our"] else []
    best = max((r[1][0] for r in b if sum(split(r[1][0])) >= MIN_N), key=lambda r: split(r)[0] / sum(split(r)), default="0-0")
    w, l = split(best)
    body = tiles((len(full), "Games with a line"), (npk, "Picks right now"), record_tile(P, "NBA"), (f"{100 * w / max(w + l, 1):.0f}%", f"Our best spread record by lean size, {best}"))
    body += sec("Picks first, then no bet", "Our model and ESPN BPI, side by side. Tap a bet type to switch the card.") + "<div class='list'>" + ("".join(h for _, _, h in order) or "<div class='card'>No games with a line right now.</div>") + "</div>"
    if wait:
        r = ""
        for g in wait:
            h, t = num(g.get("our_hm")), num(g.get("our_tot"))
            r += f"<div class='row'><span><b>{E(g['away'])} @ {E(g['home'])}</b><span>{nba.t12(nba.parse_time(g['tip_et']))}</span></span><em>{E(nba.by_text(g['away'], g['home'], h)) if h is not None else ''}{f'<br>total {t:.1f}' if t is not None else ''}</em></div>"
        body += sec("Waiting on a line", "Our model's number for each game until a sportsbook line is saved.") + f"<div class='list'><div class='card' style='gap:0'>{r}</div></div>"
    body += history(P, "NBA") + f"<p class='foot'>{RULE} <a href='../nba.html'>Current NBA page</a></p>"
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/nba.html", "w", encoding="utf-8").write(shell("nba", "NBA", "NBA games", sub, body, run))
    # Home: only the picks, then every sport
    wbb = ahead("wbb_games.csv", "tip", lambda r: not r.get("spread"), datetime.fromisoformat, now)
    nhl = ahead("nhl_games.csv", "tip_et", lambda r: r.get("away_final"), now=now)
    ten = [t.astimezone(ET) for t in ahead("tennis_log.csv", "start", lambda r: r.get("result"), lambda x: datetime.fromisoformat(x.replace("Z", "+00:00")), now)]
    cards = sorted([(nba.parse_time(g["tip_et"]), h) for g, k, h in full if k] + col, key=lambda x: x[0])
    total = npk + len(col)
    when = lambda T: f"Next {nba.t12(T[0])}" if T else "None posted yet"
    R = [("nba.html", "NBA", when([nba.parse_time(g["tip_et"]) for g in N.up]), f"{npk} pick{'' if npk == 1 else 's'}"),
         ("../ncaab.html", "NCAAB", "Couldn't load this time" if cn is None else f"{cn} games ahead, {cf} fit a system", f"{len(col)} pick{'' if len(col) == 1 else 's'}"),
         ("../ncaaw.html", "NCAAW", when(wbb), f"{len(wbb)} with a line"), ("../nhl.html", "NHL", when(nhl), f"{len(nhl)} games"), ("../tennis.html", "Tennis", when(ten), f"{len(ten)} matches")]
    body = tiles((total, "Pick right now" if total == 1 else "Picks right now"), (len(N.up) + (cn or 0) + len(nhl), "NBA, NCAAB and NHL games ahead"), record_tile(P), (nba.t12(cards[0][0], "%-I:%M %p") if cards else "\u2013", f"First pick starts, {cards[0][0]:%A}" if cards else "No pick to start"))
    body += sec("Soonest first", "Only bets that clear our bar, today and tomorrow. NHL, women's and tennis picks join as their new pages are built.") + "<div class='list'>" + ("".join(h for _, h in cards) or "<div class='card'>Nothing clears the bar right now. That's normal, and it means no bet.</div>") + "</div>"
    body += sec("Every sport") + "<div class='list'><div class='card' style='gap:0'>" + "".join(f"<a class='row' href='{u}'><span><b>{n}</b><span>{s}</span></span><em>{x}</em></a>" for u, n, s, x in R) + "</div></div>"
    body += history(P) + f"<p class='foot'>Version 2 preview. Home and NBA are new; the other tabs open the current pages. {RULE} <a href='../index.html'>Current home page</a></p>"
    open(f"{OUT}/index.html", "w", encoding="utf-8").write(shell("home", "Picks", "Picks right now", sub, body, run))
    with open(PICKS, "w", newline="", encoding="utf-8") as f:
        W = csv.DictWriter(f, PF)
        W.writeheader()
        W.writerows(P.values())
    print(f"v2: {npk} NBA picks, {len(col)} NCAAB picks, {len(full)} NBA cards, {len(wait)} waiting, {len(P)} logged")


if __name__ == "__main__":
    build(datetime.now(ET))
