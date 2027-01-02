"""Tennis aces page: upcoming matches, projected aces, fair prices, and the record as results come in.

Match list and ace lines: PropLine (free plan, three requests per run, key from the PROPLINE_KEY secret). Results: TennisMyLife files.
A projection and its sportsbook line can change until the match starts, then both are locked and graded.
Only one line per player is kept (the most common one, with the best price on each side), never the full price feed.
"""
import csv
import html
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import nav
import tennis_model as tm

ET = ZoneInfo("America/New_York")
LOG, OUT, STATUS = "tennis_log.csv", "docs/tennis.html", "tennis_status.txt"
FIELDS = ["id", "tour", "start", "tournament", "surface", "best_of", "a", "b", "ka", "kb", "pa", "pb", "pt", "avg_a", "avg_b", "more_a",
          "lo_a", "hi_a", "lo_b", "hi_b", "lo_t", "hi_t", "n_a", "n_b", "made", "act_a", "act_b", "result"] + [f"{k}_{x}" for x in "ab" for k in ("line", "over", "obook", "under", "ubook", "mkt", "pover", "ppush", "lean", "seen")] + [
          "won", "win", "serve", "selo", "ea", "eb", "sa", "sb", "wp_a", "wbook_a", "wp_b", "wbook_b", "wmkt", "wn", "wseen", "t_side", "t_p", "t_price", "t_book", "t_mkt", "t_seen"]
SKIP = ("itf", "utr", "exhibition", "challenger", "125", "junior", "legends", "wheelchair")
SLAMS = {"australianopen": "Australian Open", "rolandgarros": "Roland Garros", "frenchopen": "Roland Garros", "wimbledon": "Wimbledon", "usopen": "US Open"}
ALIAS = {"asbclassic": "auckland", "frenchopen": "rolandgarros", "bnpparibasopen": "indianwells", "miamiopen": "miami", "internazionali": "rome", "italianopen": "rome",
         "mutuamadrid": "madrid", "nationalbank": "canada", "canadianopen": "canada", "westernsouthern": "cincinnati", "queensclub": "queensclub", "terrawortmann": "halle"}
THIN, MIN_CAREER, IDLE = 10, 5, 120
LEAN, FAR = .05, .12          # a lean needs a 5%+ edge at the best price; 12+ points away from the books gets a "check first". Both set before any results.
PICKEM = {"prizepicks", "underdog", "sleeper", "dabble", "parlayplay", "betr", "chalkboard", "draftkings_pick6"}      # their prices aren't real odds on one pick
BOOKS = {"draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "betrivers": "BetRivers", "hardrock": "Hard Rock", "hard_rock": "Hard Rock", "hardrockbet": "Hard Rock",
         "betonline": "BetOnline", "thescorebet": "theScore", "espnbet": "ESPN Bet", "prizepicks": "PrizePicks"}
# Winner test. Set January 2, 2027, before any results. Back a player the first time our chance is at least WIN_EDGE points above what the best price needs, at WIN_MAX or less,
# when both have THIN+ main-tour matches in the last year and have played in the last IDLE days. That first price is kept and graded. A match that isn't finished is no bet.
WIN_EDGE, WIN_MAX, WIN_N = 3.0, 5.0, 100
WIN_ON = False  # Turned down January 2, 2027. The same rule on 2023-2025 matches at real prices: men 1016-1606, -270.5 units. Women 874-1270, -124.1 units.
WIN_BOOKS = {"draftkings", "fanduel", "betmgm", "fanatics", "betrivers", "bovada", "betonline", "hardrock", "hard_rock", "hardrockbet", "thescorebet", "thescore", "espnbet", "caesars"}
E = html.escape

CSS = """:root{--bg:#f6f6f4;--card:#fff;--text:#1c1c1a;--text2:#5d5d58;--muted:#6b6b66;--line:#e3e3df;--accent:#2f6fd6;--warn:#8a5a00;--warnbg:#fbf0d9}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1e;--text:#f5f5f2;--text2:#d8d8d3;--muted:#bcbcb7;--line:#4a4a47;--accent:#6aa0f0;--warn:#f0c56a;--warnbg:#3a2f14}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}main{max-width:680px;margin:0 auto;padding:14px}
h1{font-size:18px;font-weight:600;margin:0}h2{font-size:14px;margin:18px 0 8px;color:var(--text2)}.sub,.note{color:var(--muted);font-size:12px;margin:2px 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:0 0 12px}.card h3{font-size:16px;font-weight:600;margin:0}.card .m{color:var(--muted);font-size:12px;margin:1px 0 8px}
table{width:100%;border-collapse:collapse;font-size:13px;margin:6px 0;font-variant-numeric:tabular-nums}th,td{padding:5px 4px;text-align:right;border-top:1px solid var(--line)}th{font-weight:500;color:var(--muted);font-size:12px}
th:first-child,td:first-child{text-align:left}tr.big td{font-size:20px;font-weight:600;padding:3px 4px}tr.big td:first-child{font-size:13px;font-weight:400;color:var(--text2)}
.s{font-size:11px;color:var(--muted)}td a{color:var(--accent)}td{vertical-align:top}.t{font-size:12px;background:var(--warnbg);color:var(--warn);padding:6px 10px;border-radius:8px;margin:8px 0 0}details{margin:8px 0 0}summary{font-size:13px;color:var(--accent);cursor:pointer;padding:4px 0}
.f{display:flex;gap:6px;margin:0 0 12px}.f button{flex:1;font:inherit;font-size:13px;min-height:40px;border:1px solid var(--line);background:var(--card);color:inherit;border-radius:9px;cursor:pointer}.f button[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:#fff}
@media (prefers-color-scheme:dark){.f button[aria-pressed=true]{color:#10131a}}[hidden]{display:none!important}"""
JS = """document.querySelectorAll('.f button').forEach(function(b){b.onclick=function(){document.querySelectorAll('.f button').forEach(function(x){x.setAttribute('aria-pressed',x===b)});
var n=0;document.querySelectorAll('[data-tour]').forEach(function(c){var s=b.dataset.k==='all'||c.dataset.tour===b.dataset.k;c.hidden=!s;n+=s});var z=document.getElementById('none');if(z)z.hidden=n>0}})"""


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8", newline=""))) if os.path.exists(p) else []


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


# ---------------------------------------------------------------- match list
def fetch(notes, path="events", what="the match list was not refreshed", **params):
    key = (os.environ.get("PROPLINE_KEY") or "").strip()
    if not key:
        notes.append(f"No PropLine key found, so {what}.")
        return None
    import requests
    try:
        r = requests.get(f"https://api.prop-line.com/v1/sports/tennis/{path}", params=params, headers={"X-API-Key": key}, timeout=60)
        if r.status_code != 200:
            notes.append(f"PropLine answered with code {r.status_code}, so {what}.")
            return None
        j = r.json()
        return j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), [])
    except Exception as e:
        notes.append(f"PropLine could not be reached ({type(e).__name__}), so {what}.")
        return None


def fetch_aces(notes):
    n = []
    j = fetch(n, "odds", "ace lines were not refreshed", markets="player_aces", bookmakers="all")
    if j is None and any("code 4" in x and "429" not in x for x in n):      # 'all' not accepted: use their default books
        n = []
        j = fetch(n, "odds", "ace lines were not refreshed", markets="player_aces")
    notes += n
    return j


def fetch_winners(notes):
    n = []
    j = fetch(n, "odds", "match winner prices were not refreshed", markets="h2h", bookmakers="all")
    if j is None and any("code 4" in x and "429" not in x for x in n):
        n = []
        j = fetch(n, "odds", "match winner prices were not refreshed", markets="h2h")
    notes += n
    return j


def winner_prices(data, M, rate):
    """{match id: the best price on each player, and the sportsbooks' average chance for player a with their cut taken out}."""
    ev, got = {m["eid"]: m for m in M}, {}
    names = {t: Names(r.info) for t, r in rate.items()}
    for g in data or []:
        m = ev.get(str(g.get("id"))) or same_match(g, M, names)
        if not m:
            continue
        for b in g.get("bookmakers") or []:
            bk = str(b.get("key") or "").lower()
            if bk not in WIN_BOOKS:
                continue
            for k in b.get("markets") or []:
                if k.get("key") != "h2h" or k.get("suspended_at") or k.get("period"):
                    continue
                v = {}
                for o in k.get("outcomes") or []:
                    who, d = names[m["tour"]].find(str(o.get("name") or "")), dec(o.get("price"))
                    if who in (m["a"], m["b"]) and d and 1 < d < 60:
                        v["a" if who == m["a"] else "b"] = d
                if len(v) == 2 and 1.0 <= 1 / v["a"] + 1 / v["b"] < 1.25:       # both sides, and a normal sportsbook cut
                    got.setdefault(m["id"], {})[bk] = v
    out = {}
    for i, B in got.items():
        q = {b: (1 / v["a"]) / (1 / v["a"] + 1 / v["b"]) for b, v in B.items()}
        mid = sorted(q.values())[len(q) // 2]
        B = {b: v for b, v in B.items() if abs(q[b] - mid) <= .10}               # one book far from the rest is usually a stale price
        a, b = max(B, key=lambda x: B[x]["a"]), max(B, key=lambda x: B[x]["b"])
        out[i] = dict(wp_a=round(B[a]["a"], 3), wbook_a=a, wp_b=round(B[b]["b"], 3), wbook_b=b, wmkt=round(sum(q[x] for x in B) / len(B), 4), wn=len(B))
    return out


def steady(m, rate):
    """Both players have enough recent main-tour matches for the winner test."""
    I, t = rate[m["tour"]].info, m["st"].date().toordinal()
    return all(I[m[x]][2] >= THIN and t - I[m[x]][4] <= IDLE for x in "ab")


def value(p, price):
    """Points our chance is above what this price needs, or None."""
    return None if not p or not price else 100 * (p - 1 / price)


def dec(p):
    """American price to decimal."""
    p = fl(p)
    return None if p is None or abs(p) < 100 else 1 + (p / 100 if p > 0 else 100 / -p)


def same_match(g, M, names):
    """The feed can list one match twice under two ids, so fall back to the two players and the start time."""
    try:
        st = when(g["commence_time"])
    except (KeyError, ValueError, AttributeError):
        return None
    for m in M:
        who = {names[m["tour"]].find(str(g.get(k) or "")) for k in ("home_team", "away_team")}
        if who == {m["a"], m["b"]} and abs((m["st"] - st).total_seconds()) < 48 * 3600:
            return m
    return None


def ace_lines(data, M, rate):
    """{(match id, 'a' or 'b'): one line}. The line most books use, with the best price on each side of it."""
    ev, out, got = {m["eid"]: m for m in M}, {}, {}
    names = {t: Names(r.info) for t, r in rate.items()}
    for g in data or []:
        m = ev.get(str(g.get("id"))) or same_match(g, M, names)
        if not m:
            continue
        for b in g.get("bookmakers") or []:
            bk = str(b.get("key") or "").lower()
            for k in b.get("markets") or []:
                if k.get("key") != "player_aces" or k.get("suspended_at") or k.get("period"):
                    continue
                for o in k.get("outcomes") or []:
                    side, pt = str(o.get("name") or "").lower(), fl(o.get("point"))
                    if side not in ("over", "under") or pt is None or pt <= 0 or o.get("dfs_odds_type") not in (None, "standard") or o.get("payout_multiplier") not in (None, 1, 1.0):
                        continue
                    who = names[m["tour"]].find(str(o.get("description") or ""))
                    x = "a" if who == m["a"] else "b" if who == m["b"] else None
                    if x:
                        got.setdefault((m["id"], x), {}).setdefault(pt, {}).setdefault(bk, {})[side] = dec(o.get("price"))
    for k, pts in got.items():
        real = {pt: {b: v for b, v in bb.items() if b not in PICKEM and v.get("over") and v.get("under")} for pt, bb in pts.items()}
        real = {pt: v for pt, v in real.items() if v}
        if real:
            def fair(v):
                q = [(1 / z["over"]) / (1 / z["over"] + 1 / z["under"]) for z in v.values()]
                return sum(q) / len(q)
            pt = max(real, key=lambda p: (len(real[p]), -abs(fair(real[p]) - .5)))      # most books, then the most even price
            v = real[pt]
            ob, ub = max(v, key=lambda b: v[b]["over"]), max(v, key=lambda b: v[b]["under"])
            out[k] = dict(line=pt, over=round(v[ob]["over"], 3), obook=ob, under=round(v[ub]["under"], 3), ubook=ub, mkt=round(fair(v), 4))
        else:                                                     # only a pick'em app has it: a line to compare with, but no real price
            pk = {pt: [b for b in bb if b in PICKEM] for pt, bb in pts.items()}
            pk = {pt: b for pt, b in pk.items() if b}
            if pk:
                pt = max(pk, key=lambda p: len(pk[p]))
                out[k] = dict(line=pt, over="", obook=pk[pt][0], under="", ubook="", mkt="")
    return out


def judge(f, L):
    """Add our chances at the sportsbook's line and the lean, if any. A whole-number line can push."""
    line, s = L["line"], sum(f)
    over = tm.over(f, line)
    push = f[int(line)] / s if line == int(line) else 0.0
    L.update(pover=round(over, 4), ppush=round(push, 4), lean="")
    if L["over"]:
        e = edges(L)
        best = max(e, key=e.get)
        L["lean"] = best if e[best] >= LEAN else ""
    return L


def edges(L):
    """Expected return per unit bet on each side at the best price, if our chance is right."""
    o, p = fl(L["pover"]), fl(L["ppush"])
    return {"over": o * fl(L["over"]) + p - 1, "under": (1 - o - p) * fl(L["under"]) + p - 1}


def far(L):
    o, p, m = fl(L["pover"]), fl(L["ppush"]), fl(L["mkt"])
    return m is not None and abs(o / (1 - p) - m) >= FAR


class Names:
    """Finds a player from the way a sportsbook spells the name: full name, any order, or first initial plus surname."""

    def __init__(self, info):
        self.full, self.sort, self.ini, self.words = {}, {}, {}, {}
        for k, v in info.items():
            w = [x for x in re.split(r"[^a-z]+", tm.plain(v[0])) if x]
            self.full[k] = k
            self.words[k] = w
            self.sort.setdefault("".join(sorted(w)), set()).add(k)
            for i in range(1, len(w)):
                self.ini.setdefault((w[0][0], "".join(w[i:])), set()).add(k)

    def find(self, s):
        w = [x for x in re.split(r"[^a-z]+", tm.plain(s)) if x]
        if not w:
            return None
        if "".join(w) in self.full:
            return "".join(w)
        c = self.sort.get("".join(sorted(w)), set())
        if len(c) == 1:
            return next(iter(c))
        for a, b in ((w[0], w[1:]), (w[-1], w[:-1])):               # 'I. Swiatek' and 'Swiatek I.' only, never a guess between two full first names
            if b and len(a) == 1:
                c = self.ini.get((a, "".join(b)), set())
                if len(c) == 1:
                    return next(iter(c))
        if len(w) >= 2:                                             # a second surname that only one list uses: 'Daniel Merida' and 'Daniel Merida Aguilar'. Same first two names, and only one such player.
            c = [k for k, v in self.words.items() if len(v) >= 2 and len(v) != len(w) and v[:min(len(v), len(w))] == w[:min(len(v), len(w))]]
            if len(c) == 1:
                return c[0]
        return None


def venue(name, vens, day):
    """(venue key, surface, was the surface assumed?)"""
    n = tm.nrm(re.sub(r"\d", "", name or ""))
    for a, b in ALIAS.items():
        if a in n:
            n = b
    hit = [k for k in vens if len(k) >= 4 and (k in n or (len(n) >= 5 and n in k))]
    if hit:
        k = max(hit, key=lambda k: (k == n, k in n, len(k), vens[k][2]))
        return k, vens[k][1], False
    md = (day.month, day.day)
    return n or "unknown", "Clay" if (4, 1) <= md < (6, 8) else "Grass" if (6, 8) <= md < (7, 14) else "Hard", True


def pick(events, rate, now, notes):
    """Main-tour singles where both players are known. -> list of matches, and why the rest were left out."""
    names, why, out, seen = {t: Names(r.info) for t, r in rate.items()}, Counter(), [], {}
    for e in events:
        lab = " ".join(str(e.get(k) or "") for k in ("tour", "tier", "tournament")).lower()
        if e.get("is_outright") or not e.get("commence_time"):
            continue
        if e.get("doubles") or "/" in str(e.get("home_team")) or "doubles" in lab:
            why["doubles"] += 1
            continue
        if any(x in lab for x in SKIP):
            why["lower level or exhibition"] += 1
            continue
        try:
            st = when(e["commence_time"])
        except ValueError:
            continue
        if not now < st < now + timedelta(days=5):
            why["started or more than 5 days away"] += 1
            continue
        if not e.get("tournament"):
            why["no tournament named"] += 1
            continue
        A, B = str(e.get("away_team")), str(e.get("home_team"))
        fit = [(t, names[t].find(A), names[t].find(B)) for t in rate]
        fit = [x for x in fit if x[1] and x[2] and x[1] != x[2]]
        if len(fit) > 1:
            fit = [x for x in fit if x[0] in lab] or fit[:0]
        if not fit:
            why["player not in our data"] += 1
            print("  no match:", A, "|", B, "|", e.get("tournament"))
            continue
        t, a, b = fit[0]
        if min(rate[t].info[a][1], rate[t].info[b][1]) < MIN_CAREER:
            why["too little history"] += 1
            continue
        k = (t, *sorted((a, b)))
        if k in seen and abs((seen[k] - st).total_seconds()) < 48 * 3600:
            why["listed twice"] += 1
            continue
        seen[k] = st
        ven, surf, guess = venue(e["tournament"], rate[t].vens, st.astimezone(ET).date())
        n = tm.nrm(e["tournament"])
        slam = any(x in n for x in SLAMS)
        bo = 5 if t == "atp" and slam and not e.get("qualifying") else 3
        out.append(dict(eid=str(e.get("id")), id=f"{st:%Y%m%d}-{t}-{k[1]}-{k[2]}", tour=t, st=st, tn=re.sub(r"\s*-\s*H2H$", "", e["tournament"]), a=a, b=b, ven=ven, surf=surf, guess=guess, bo=bo, last=10 if slam else 7))
    return out, why


# ---------------------------------------------------------------- grading
def grade(log, recent, now):
    today = now.date().toordinal()
    for r in log:
        if r["result"] or when(r["start"]) > now:
            continue
        d = when(r["start"]).date().toordinal()
        hit = [m for m in recent.get(r["tour"], []) if {m["a"], m["b"]} == {r["ka"], r["kb"]} and d - 16 <= m["D"] <= d + 2]
        if hit:
            m = min(hit, key=lambda m: abs(m["D"] - d))
            x, y = (m["A"][0], m["B"][0]) if m["a"] == r["ka"] else (m["B"][0], m["A"][0])
            r.update(act_a=int(x), act_b=int(y), result="unfinished" if m["bad"] else "done", won="a" if m["win"] == r["ka"] else "b")
        elif today - d > 30:
            r["result"] = "no stats"


def record(log):
    D = [r for r in log if r["result"] == "done"]
    out = {}
    for t in ("wta", "atp"):
        S = [r for r in D if r["tour"] == t]
        if not S:
            continue
        miss, own, inr, more, n = 0, 0, 0, [], 0
        for r in S:
            for x in "ab":
                p, a = fl(r["p" + x]), fl(r["act_" + x])
                v = fl(r["avg_" + x])
                miss += abs(p - a)
                own += abs((p if v is None else v) - a)
                inr += fl(r["lo_" + x]) <= a <= fl(r["hi_" + x])
                n += 1
            if fl(r["act_a"]) != fl(r["act_b"]):
                more.append((fl(r["more_a"]) > .5) == (fl(r["act_a"]) > fl(r["act_b"])))
        out[t] = dict(m=len(S), miss=miss / n, own=own / n, inr=100 * inr / n, more=(sum(more), len(more)),
                      tot=sum(abs(fl(r["pt"]) - fl(r["act_a"]) - fl(r["act_b"])) for r in S) / len(S))
    return out


def settle(r, x):
    """(units won, side) of the lean on player x at the locked price, or None."""
    L, a = (r.get("lean_" + x) or ""), fl(r["act_" + x])
    if not L or r["result"] != "done":
        return None
    line = fl(r["line_" + x])
    if a == line:
        return 0.0, L
    return (fl(r[f"{L}_{x}"]) - 1 if (a > line) == (L == "over") else -1.0), L


def winner_test(log):
    """The winner test: the first WIN_N finished bets decide it, once. Passed: units per bet at least 1.65 standard errors above zero. Turned down: no profit."""
    L = sorted((r for r in log if r.get("t_side") and r["result"] == "done" and r.get("won")), key=lambda r: (r["start"], r["id"]))
    u = [fl(r["t_price"]) - 1 if r["won"] == r["t_side"] else -1.0 for r in L]
    out = dict(w=sum(x > 0 for x in u), l=sum(x < 0 for x in u), u=sum(u), n=len(u), need=sum(100 / fl(r["t_price"]) for r in L) / len(L) if L else 0, L=L)
    if len(u) >= WIN_N:
        v = u[:WIN_N]
        m = sum(v) / WIN_N
        se = (sum((x - m) ** 2 for x in v) / (WIN_N - 1) / WIN_N) ** .5
        out["verdict"] = "Turned down" if m <= 0 else "Passed" if m >= 1.65 * se else "Not proven"
    return out


# ---------------------------------------------------------------- page
def last(n):
    w = n.split()
    return " ".join(w[1:]) if len(w) > 1 else n


def price(p):
    return f"{100 * p:.0f}% · {1 / p:.2f}" if .01 <= p <= .99 else ("under 1%" if p < .01 else "over 99%")


def lines(f, k):
    """k lines around the middle of the projection, low to high."""
    mid = tm.quant(f, .5)
    c = min((mid - .5, mid + .5), key=lambda x: abs(tm.over(f, x) - .5) if x > 0 else 9)
    L = [c + i for i in range(-(k // 2), k // 2 + 1)]
    return [x for x in L if x > 0]


def book(b):
    return BOOKS.get(b, b.replace("_", " ").title())


def lean_text(L):
    if not L["over"]:
        return "no price"
    if not L["lean"]:
        return "No lean"
    return f"<b>{L['lean'].title()}</b> +{100 * edges(L)[L['lean']]:.0f}%{' ⚠️' if far(L) else ''}"


def line_block(A, B, LL):
    """The sportsbook's line for each player against our number."""
    T = [(n, LL[x]) for n, x in ((A, "a"), (B, "b")) if x in LL]
    if not T:
        return "<p class='note' style='margin:6px 0'>No sportsbook ace line posted yet.</p>"
    o = ["<table><tr><th>Sportsbook line</th><th>Over</th><th>Under</th><th>Our lean</th></tr>"]
    w = []
    for n, L in T:
        ov, un = fl(L["pover"]), 1 - fl(L["pover"]) - fl(L["ppush"])
        c = lambda p, pr, b: f"{fl(pr):.2f}<br><span class='s'>{E(book(b))}</span><br><span class='s'>we say {100 * p:.0f}%</span>" if pr else f"<span class='s'>we say {100 * p:.0f}%</span>"
        o.append(f"<tr><td>{E(n)} {fl(L['line']):g}</td><td>{c(ov, L['over'], L['obook'])}</td><td>{c(un, L['under'], L['ubook'])}</td><td>{lean_text(L)}</td></tr>")
        if not L["over"]:
            w.append(f"{n}'s line is from {book(L['obook'])}, a pick'em app, so there's no real price to compare.")
        elif L["lean"] and far(L):
            w.append(f"Check first: we're far from the books on {n}. They may know something we don't, such as an injury.")
    seen = max(str(L.get("seen") or "") for _, L in T)
    if seen:
        t = when(seen).astimezone(ET)
        w.append(f"Lines read {t:%a} {t:%-I:%M %p} ET.")
    return "".join(o) + "</table>" + f"<p class='note' style='margin:4px 0 8px'>{E(' '.join(w))}</p>"


def lean_table(M, J, lines_by, rate):
    """Every player with a sportsbook line, biggest edge first."""
    T = []
    for m in M:
        for x in "ab":
            L = lines_by.get(m["id"], {}).get(x)
            if L:
                T.append((max(edges(L).values()) if L["over"] else -9, m, x, L))
    if not T:
        return ("<div class='card'><h3>Over/under leans</h3><p class='note' style='margin:4px 0 0'>No sportsbook has posted ace lines for these matches yet. "
                "We check every 3 hours, and they'll appear here on their own.</p></div>")
    T.sort(key=lambda t: (not t[3]["lean"], -t[0]))
    rows = "".join(f"<tr data-tour='{m['tour']}'><td><a href='#{m['id']}'>{E(last(rate[m['tour']].info[m[x]][0]))}</a></td><td>{fl(L['line']):g}</td><td>{J[m['id']]['m' + x]:.1f}</td><td>{lean_text(L)}</td></tr>" for _, m, x, L in T)
    return (f"<div class='card'><h3>Over/under leans</h3><table><tr><th>Player</th><th>Line</th><th>We project</th><th>Our lean</th></tr>{rows}</table>"
            f"<p class='note' style='margin:4px 0 0'>The % is our expected return at the best price. Under {100 * LEAN:.0f}% shows as no lean. ⚠️ means we're far from the books, so check for news first. "
            "Leans are unproven until the track record below fills in.</p></div>")


def card(m, R, j, LL=None):
    ia, ib = R.info[m["a"]], R.info[m["b"]]
    A, B = last(ia[0]), last(ib[0])
    st = m["st"].astimezone(ET)
    rng = lambda f: f"{tm.quant(f, .1)}\u2013{tm.quant(f, .9)}"
    avg = lambda i: f"{i[3] / i[2]:.1f}" if i[2] else "–"
    even = j["more"] + j["tie"] / 2
    fav, pf = (A, j["more"]) if even >= .5 else (B, 1 - j["more"] - j["tie"])
    tour = "Women" if m["tour"] == "wta" else "Men"
    o = [f"<div class='card' data-tour='{m['tour']}' id='{m['id']}'><h3>{E(ia[0])} vs {E(ib[0])}</h3>"
         f"<p class='m'>{st:%a %b} {st.day}, {st:%-I:%M %p} ET · {E(m['tn'])} · {tour} · {m['surf'].lower()}{', best of 5' if m['bo'] == 5 else ''}</p>",
         f"<table><tr><th>Aces</th><th>{E(A)}</th><th>{E(B)}</th><th>Match</th></tr>"
         f"<tr class='big'><td>Projected</td><td>{j['ma']:.1f}</td><td>{j['mb']:.1f}</td><td>{j['mt']:.1f}</td></tr>"
         f"<tr><td>Likely range</td><td>{rng(j['a'])}</td><td>{rng(j['b'])}</td><td>{rng(j['tot'])}</td></tr>"
         f"<tr><td>Own average, last year</td><td>{avg(ia)}</td><td>{avg(ib)}</td><td>–</td></tr></table>", line_block(A, B, LL or {})]
    row = lambda n, f, x: f"<tr><td>{E(n)} {x:g}</td><td>{price(tm.over(f, x))}</td><td>{price(1 - tm.over(f, x))}</td></tr>"
    trio = ((A, j["a"], 5), (B, j["b"], 5), ("Match", j["tot"], 7))
    head = "<tr><th>Our fair price</th><th>Over</th><th>Under</th></tr>"
    o.append(f"<table>{head}" + "".join(row(n, f, lines(f, 1)[0]) for n, f, _ in trio)
             + f"<tr><td>More aces: {E(fav)}</td><td>{price(pf)}</td><td>tie {100 * j['tie']:.0f}%</td></tr></table>")
    o.append("<details><summary>More numbers</summary>" + "".join(f"<table>{head}" + "".join(row(n, f, x) for x in lines(f, k)) + "</table>" for n, f, k in trio) + "</details>")
    why = []
    for i, k in ((ia, m["a"]), (ib, m["b"])):
        x = R.rt(k, m["st"].date().toordinal())              # how often this player gets aced, against average
        if x <= .75 or x >= 1.25:
            why.append(f"{last(i[0])} gets aced about {100 * abs(1 - x):.0f}% {'less' if x < 1 else 'more'} than most, which {'lowers' if x < 1 else 'raises'} the opponent's number.")
    if why:
        o.append(f"<p class='note' style='margin:6px 0 0'>{E(' '.join(why))}</p>")
    w, t = [], m["st"].date().toordinal()
    for i in (ia, ib):
        if i[2] < THIN:
            w.append(f"{i[0]} has only {i[2]} main-tour match{'' if i[2] == 1 else 'es'} in our data from the last year, so this number is shaky.")
        if t - i[4] > IDLE:
            w.append(f"{i[0]} hasn't played a main-tour match in our data since {date.fromordinal(i[4]):%B %Y}.")
    if m["guess"]:
        w.append(f"We don't know this venue, so we assumed {m['surf'].lower()} court from the time of year.")
    if m["tour"] == "wta" and m["surf"] == "Grass":
        w.append("On grass in 2026 our women's numbers ran about 0.3 aces too low.")
    if w:
        o.append("<div class='t'>\u26A0\uFE0F " + " ".join(E(x) for x in w) + "</div>")
    return "".join(o) + "</div>"


def board(log):
    rec = record(log)
    o = ["<div class='card'><h3>Track record</h3>"]
    if rec:
        o.append("<table><tr><th></th><th>Matches</th><th>Our miss</th><th>Own avg miss</th><th>In range</th><th>More aces</th></tr>")
        for t, n in (("wta", "Women"), ("atp", "Men")):
            r = rec.get(t)
            if r:
                o.append(f"<tr><td>{n}</td><td>{r['m']}</td><td>{r['miss']:.2f}</td><td>{r['own']:.2f}</td><td>{r['inr']:.0f}%</td><td>{r['more'][0]}-{r['more'][1] - r['more'][0]}</td></tr>")
        o.append("</table><p class='note'>Miss: average aces off per player; lower is better. Own avg miss: the same if you just used the player's average from the last year. "
                 "In range should sit around 80% or a little higher. Under about 100 matches, treat this as rough.</p>")
        L = sorted((r for r in log if r["result"] == "done"), key=lambda r: r["start"], reverse=True)[:25]
        o.append("<details><summary>Latest results</summary><table><tr><th>Match</th><th>Projected</th><th>Actual</th></tr>" + "".join(
            f"<tr data-tour='{r['tour']}'><td>{E(last(r['a']))} vs {E(last(r['b']))}</td><td>{fl(r['pa']):.1f} – {fl(r['pb']):.1f}</td><td>{r['act_a']} – {r['act_b']}</td></tr>" for r in L) + "</table></details>")
        U = [(z, r) for r in log for x in "ab" for z in [settle(r, x)] if z]
        if U:
            o.append("<table><tr><th>Leans vs the sportsbook line</th><th>Record</th><th>Units</th></tr>")
            for n, side in (("Overs", "over"), ("Unders", "under"), ("All", None)):
                S = [z[0] for z, _ in U if side in (None, z[1])]
                if S:
                    push = sum(x == 0 for x in S)
                    o.append(f"<tr><td>{n}</td><td>{sum(x > 0 for x in S)}-{sum(x < 0 for x in S)}{f'-{push}' if push else ''}</td><td>{sum(S):+.2f}</td></tr>")
            o.append("</table><p class='note'>One unit on every lean at the last price we saw before the match started. Under about 100 leans, this is mostly luck.</p>")
        else:
            o.append("<p class='note'>No leans against a sportsbook line have been graded yet.</p>")
    else:
        o.append("<p class='note'>Nothing graded yet. Projections lock when a match starts and are graded once its stats are published.</p>")
    o.append("<details><summary>How it did in testing</summary><table><tr><th></th><th>Players graded</th><th>Our miss</th><th>Own avg miss</th></tr>"
             "<tr><td>Women, 2024 to May 2026</td><td>9,924</td><td>1.65</td><td>1.84</td></tr><tr><td>Men, 2024 to Jan 2026</td><td>9,446</td><td>2.76</td><td>3.38</td></tr></table>"
             "<p class='note'>These settings were chosen on matches through 2023. This was never tested against real sportsbook lines, so it shows good projections, not a proven betting edge.</p></details></div>")
    return "".join(o)


def page(now, cards, log, rate, notes, leans=""):
    e = now.astimezone(ET)
    thr = " and ".join(f"{n} through {date.fromordinal(rate[t].through):%b} {date.fromordinal(rate[t].through).day}, {date.fromordinal(rate[t].through).year}" for t, n in (("wta", "women's"), ("atp", "men's")) if t in rate)
    note = f"<div class='t' style='margin:0 0 12px'>{E(' '.join(notes))}</div>" if notes else ""
    filt = "<div class='f'>" + "".join(f"<button data-k='{k}' aria-pressed='{'true' if k == 'all' else 'false'}'>{n}</button>" for k, n in (("all", "All"), ("wta", "Women"), ("atp", "Men"))) + "</div>"
    empty = "<div class='card' id='none'{}><p style='margin:0'>No upcoming main-tour matches for this filter. Matches appear here once they're listed, usually a day or two ahead.</p></div>"
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Tennis aces</title><style>{CSS}</style></head>"
            f"<body data-ts='{int(now.timestamp())}'><main>{nav.tabs('tennis')}<h1>Tennis aces</h1><p class='sub'>Updated {e:%a} {e:%-I:%M %p} ET. Results: {thr}.</p>{note}{filt}{leans if cards else ''}"
            + "".join(cards) + empty.format(" hidden" if cards else "") + board(log)
            + "<p class='note'>Fair price is the decimal price at which a bet breaks even if our chance is right, so a book has to offer more than that. Likely range covers about 8 matches in 10. "
              "Sportsbook lines come from PropLine. If a player retires hurt, the match isn't graded.</p>"
            f"</main><script>{JS}</script></body></html>")


def main(now=None, events=None, refreshed=None, odds=None, prices=None):
    now = now or datetime.now(timezone.utc)
    rate, recent, notes = refreshed or tm.refresh(now.date())
    if not rate:
        print("No ratings available; page left as it was.")
        return
    log = read(LOG)
    grade(log, recent, now)
    ev = events if events is not None else fetch(notes)
    M, why = pick(ev, rate, now, notes) if ev is not None else ([], Counter())
    M.sort(key=lambda m: (m["st"], m["tn"]))
    cards, by, t = [], {r["id"]: r for r in log}, now.date().toordinal()
    if ev is not None:                                          # a match moved to another day gets a fresh id: drop its old, not yet started row
        live = {(m["tour"], *sorted((m["a"], m["b"]))): m["id"] for m in M}
        moved = {(r["tour"], *sorted((r["ka"], r["kb"]))): r for r in log if r.get("t_side") and not r["result"] and when(r["start"]) > now}
        log = [r for r in log if r["result"] or when(r["start"]) <= now or live.get((r["tour"], *sorted((r["ka"], r["kb"]))), r["id"]) == r["id"]]
        by = {r["id"]: r for r in log}
    data = odds if odds is not None else fetch_aces(notes) if M else []
    found, stamp = ace_lines(data, M, rate), f"{now:%Y-%m-%dT%H:%M:%SZ}"
    locked = moved if ev is not None else {}
    wdata = prices if prices is not None else fetch_winners(notes) if M else []
    wfound = winner_prices(wdata, M, rate)
    J, LB = {}, {}
    for m in M:
        R = rate[m["tour"]]
        j = tm.project(R, m["a"], m["b"], m["surf"], m["ven"], m["bo"], t, seed=m["id"], last=m["last"])
        J[m["id"]], old, LL = j, by.get(m["id"], {}), {}
        for x in "ab":
            L = found.get((m["id"], x))
            if L:
                L["seen"] = stamp
            elif data is None and old.get("line_" + x):           # couldn't read the odds this time: keep the last line we saw
                L = {k: old.get(f"{k}_{x}") or "" for k in ("line", "over", "obook", "under", "ubook", "mkt", "seen")}
                L["line"] = fl(L["line"])
            if L:
                LL[x] = judge(j[x], L)
        LB[m["id"]] = LL
        cards.append(card(m, R, j, LL))
        ia, ib, q = R.info[m["a"]], R.info[m["b"]], tm.quant
        row = dict(id=m["id"], tour=m["tour"], start=f"{m['st']:%Y-%m-%dT%H:%M:%SZ}", tournament=m["tn"], surface=m["surf"], best_of=m["bo"], a=ia[0], b=ib[0], ka=m["a"], kb=m["b"],
                   pa=round(j["ma"], 2), pb=round(j["mb"], 2), pt=round(j["mt"], 2), avg_a=round(ia[3] / ia[2], 2) if ia[2] else "", avg_b=round(ib[3] / ib[2], 2) if ib[2] else "",
                   more_a=round(j["more"] / (1 - j["tie"]), 3), lo_a=q(j["a"], .1), hi_a=q(j["a"], .9), lo_b=q(j["b"], .1), hi_b=q(j["b"], .9), lo_t=q(j["tot"], .1), hi_t=q(j["tot"], .9),
                   n_a=ia[2], n_b=ib[2], made=f"{now:%Y-%m-%dT%H:%M:%SZ}", act_a="", act_b="", result="")
        row.update({f"{k}_{x}": LL.get(x, {}).get(k, "") for x in "ab" for k in ("line", "over", "obook", "under", "ubook", "mkt", "pover", "ppush", "lean", "seen")})
        W, P = j.get("win"), wfound.get(m["id"])
        if W:
            row.update(win=round(W["p"], 4), serve=round(W["serve"], 4), selo=round(W["selo"], 4), **{k: round(W[k]) for k in ("ea", "eb", "sa", "sb")})
        if P:
            row.update(P, wseen=stamp)
        elif wdata is not None:                                 # read fine but no price now: clear the old one. If it couldn't be read, the last prices stay.
            row.update({k: "" for k in ("wp_a", "wbook_a", "wp_b", "wbook_b", "wmkt", "wn", "wseen")})
        was = old if old.get("t_side") else locked.get((m["tour"], *sorted((m["a"], m["b"])))) or {}
        if not WIN_ON:
            row.update({k: "" for k in ("t_side", "t_p", "t_price", "t_book", "t_mkt", "t_seen")})
        elif was.get("t_side"):                                   # already a test bet: keep its first price, even if the match moved a day or the players are listed the other way round
            row.update({k: was[k] for k in ("t_p", "t_price", "t_book", "t_mkt", "t_seen")}, t_side=was["t_side"] if was["ka"] == m["a"] else "ab"[was["t_side"] == "a"])
        elif W and P and steady(m, rate):
            x = max("ab", key=lambda x: value(W["p"] if x == "a" else 1 - W["p"], P["wp_" + x]))
            p = W["p"] if x == "a" else 1 - W["p"]
            if value(p, P["wp_" + x]) >= WIN_EDGE and P["wp_" + x] <= WIN_MAX:
                row.update(t_side=x, t_p=round(p, 4), t_price=P["wp_" + x], t_book=P["wbook_" + x], t_mkt=round(P["wmkt"] if x == "a" else 1 - P["wmkt"], 4), t_seen=stamp)
        if m["id"] in by:
            by[m["id"]].update(row)
        else:
            log.append(row)
            by[m["id"]] = row
    with open(LOG, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, restval="")
        w.writeheader()
        w.writerows(sorted(log, key=lambda r: (r["start"], r["id"])))
    os.makedirs("docs", exist_ok=True)
    if ev is not None or not os.path.exists(OUT):               # without a match list, keep the last good page
        open(OUT, "w", encoding="utf-8").write(page(now, cards, log, rate, notes, lean_table(M, J, LB, rate)))
    S = [f"Tennis run {now.astimezone(ET):%Y-%m-%d %I:%M %p} ET", f"Matches listed: {len(ev) if ev is not None else 'not read'}. Projected: {len(M)}.",
         "Left out: " + ("; ".join(f"{k} {n}" for k, n in why.most_common()) or "none")]
    S += [f"Ace lines: {sum(map(len, LB.values()))} players, {sum(bool(L['lean']) for v in LB.values() for L in v.values())} leans"]
    T = winner_test(log)
    S += [f"Winner prices: {len(wfound)} of {len(M)} matches, " + (f"{sum(bool(r.get('t_side')) and not r['result'] for r in log)} winner test bets open, {T['w']}-{T['l']} graded" if WIN_ON else "winner test turned down")]
    S += [f"{k.upper()}: {len(r.info)} players, {r.count} matches, results through {date.fromordinal(r.through)}" for k, r in rate.items()]
    S += ["Graded so far: " + str(sum(r["result"] == "done" for r in log))] + [f"Note: {n}" for n in notes]
    open(STATUS, "w", encoding="utf-8").write("\n".join(S) + "\n")
    print("\n".join(S))


if __name__ == "__main__":
    main()
