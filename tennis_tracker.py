"""Tennis aces page: upcoming matches, projected aces, fair prices, and the record as results come in.

Match list: PropLine (free plan, one request per run, key from the PROPLINE_KEY secret). Results: TennisMyLife files.
A projection can change until the match starts, then it is locked and graded. No sportsbook ace lines are shown yet.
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
          "lo_a", "hi_a", "lo_b", "hi_b", "lo_t", "hi_t", "n_a", "n_b", "made", "act_a", "act_b", "result"]
SKIP = ("itf", "utr", "exhibition", "challenger", "125", "junior", "legends", "wheelchair")
SLAMS = {"australianopen": "Australian Open", "rolandgarros": "Roland Garros", "frenchopen": "Roland Garros", "wimbledon": "Wimbledon", "usopen": "US Open"}
ALIAS = {"asbclassic": "auckland", "frenchopen": "rolandgarros", "bnpparibasopen": "indianwells", "miamiopen": "miami", "internazionali": "rome", "italianopen": "rome",
         "mutuamadrid": "madrid", "nationalbank": "canada", "canadianopen": "canada", "westernsouthern": "cincinnati", "queensclub": "queensclub", "terrawortmann": "halle"}
THIN, MIN_CAREER, IDLE = 10, 5, 120
E = html.escape

CSS = """:root{--bg:#f6f6f4;--card:#fff;--text:#1c1c1a;--text2:#5d5d58;--muted:#6b6b66;--line:#e3e3df;--accent:#2f6fd6;--warn:#8a5a00;--warnbg:#fbf0d9}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1e;--text:#f5f5f2;--text2:#d8d8d3;--muted:#bcbcb7;--line:#4a4a47;--accent:#6aa0f0;--warn:#f0c56a;--warnbg:#3a2f14}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}main{max-width:680px;margin:0 auto;padding:14px}
h1{font-size:18px;font-weight:600;margin:0}h2{font-size:14px;margin:18px 0 8px;color:var(--text2)}.sub,.note{color:var(--muted);font-size:12px;margin:2px 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:0 0 12px}.card h3{font-size:16px;font-weight:600;margin:0}.card .m{color:var(--muted);font-size:12px;margin:1px 0 8px}
table{width:100%;border-collapse:collapse;font-size:13px;margin:6px 0;font-variant-numeric:tabular-nums}th,td{padding:5px 4px;text-align:right;border-top:1px solid var(--line)}th{font-weight:500;color:var(--muted);font-size:12px}
th:first-child,td:first-child{text-align:left}tr.big td{font-size:20px;font-weight:600;padding:3px 4px}tr.big td:first-child{font-size:13px;font-weight:400;color:var(--text2)}
.t{font-size:12px;background:var(--warnbg);color:var(--warn);padding:6px 10px;border-radius:8px;margin:8px 0 0}details{margin:8px 0 0}summary{font-size:13px;color:var(--accent);cursor:pointer;padding:4px 0}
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
def fetch(notes):
    key = (os.environ.get("PROPLINE_KEY") or "").strip()
    if not key:
        notes.append("No PropLine key found, so the match list was not refreshed.")
        return None
    import requests
    try:
        r = requests.get("https://api.prop-line.com/v1/sports/tennis/events", headers={"X-API-Key": key}, timeout=60)
        if r.status_code != 200:
            notes.append(f"PropLine answered with code {r.status_code}, so the match list was not refreshed.")
            return None
        j = r.json()
        return j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), [])
    except Exception as e:
        notes.append(f"PropLine could not be reached ({type(e).__name__}), so the match list was not refreshed.")
        return None


class Names:
    """Finds a player from the way a sportsbook spells the name: full name, any order, or first initial plus surname."""

    def __init__(self, info):
        self.full, self.sort, self.ini = {}, {}, {}
        for k, v in info.items():
            w = [x for x in re.split(r"[^a-z]+", tm.plain(v[0])) if x]
            self.full[k] = k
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
        out.append(dict(id=f"{st:%Y%m%d}-{t}-{k[1]}-{k[2]}", tour=t, st=st, tn=re.sub(r"\s*-\s*H2H$", "", e["tournament"]), a=a, b=b, ven=ven, surf=surf, guess=guess, bo=bo))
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
            r.update(act_a=int(x), act_b=int(y), result="unfinished" if m["bad"] else "done")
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


def card(m, R, j):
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
         f"<tr><td>Own average, last year</td><td>{avg(ia)}</td><td>{avg(ib)}</td><td>–</td></tr></table>"]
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
    else:
        o.append("<p class='note'>Nothing graded yet. Projections lock when a match starts and are graded once its stats are published.</p>")
    o.append("<details><summary>How it did in testing</summary><table><tr><th></th><th>Players graded</th><th>Our miss</th><th>Own avg miss</th></tr>"
             "<tr><td>Women, 2024 to May 2026</td><td>9,924</td><td>1.65</td><td>1.84</td></tr><tr><td>Men, 2024 to Jan 2026</td><td>9,446</td><td>2.76</td><td>3.38</td></tr></table>"
             "<p class='note'>These settings were chosen on matches through 2023. This was never tested against real sportsbook lines, so it shows good projections, not a proven betting edge.</p></details></div>")
    return "".join(o)


def page(now, cards, log, rate, notes):
    e = now.astimezone(ET)
    thr = " and ".join(f"{n} through {date.fromordinal(rate[t].through):%b} {date.fromordinal(rate[t].through).day}, {date.fromordinal(rate[t].through).year}" for t, n in (("wta", "women's"), ("atp", "men's")) if t in rate)
    note = f"<div class='t' style='margin:0 0 12px'>{E(' '.join(notes))}</div>" if notes else ""
    filt = "<div class='f'>" + "".join(f"<button data-k='{k}' aria-pressed='{'true' if k == 'all' else 'false'}'>{n}</button>" for k, n in (("all", "All"), ("wta", "Women"), ("atp", "Men"))) + "</div>"
    empty = "<div class='card' id='none'{}><p style='margin:0'>No upcoming main-tour matches for this filter. Matches appear here once they're listed, usually a day or two ahead.</p></div>"
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Tennis aces</title><style>{CSS}</style></head>"
            f"<body data-ts='{int(now.timestamp())}'><main>{nav.tabs('tennis')}<h1>Tennis aces</h1><p class='sub'>Updated {e:%a} {e:%-I:%M %p} ET. Results: {thr}.</p>{note}{filt}"
            + "".join(cards) + empty.format(" hidden" if cards else "") + board(log)
            + "<p class='note'>Fair price is the decimal price at which a bet breaks even if our chance is right, so a book has to offer more than that. Likely range covers about 8 matches in 10. "
              "Sportsbook ace lines aren't connected yet. If a player retires hurt, the match isn't graded.</p>"
            f"</main><script>{JS}</script></body></html>")


def main(now=None, events=None, refreshed=None):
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
        live = {(m["tour"], m["a"], m["b"]): m["id"] for m in M}
        log = [r for r in log if r["result"] or when(r["start"]) <= now or live.get((r["tour"], r["ka"], r["kb"]), r["id"]) == r["id"]]
        by = {r["id"]: r for r in log}
    for m in M:
        R = rate[m["tour"]]
        j = tm.project(R, m["a"], m["b"], m["surf"], m["ven"], m["bo"], t, seed=m["id"])
        cards.append(card(m, R, j))
        ia, ib, q = R.info[m["a"]], R.info[m["b"]], tm.quant
        row = dict(id=m["id"], tour=m["tour"], start=f"{m['st']:%Y-%m-%dT%H:%M:%SZ}", tournament=m["tn"], surface=m["surf"], best_of=m["bo"], a=ia[0], b=ib[0], ka=m["a"], kb=m["b"],
                   pa=round(j["ma"], 2), pb=round(j["mb"], 2), pt=round(j["mt"], 2), avg_a=round(ia[3] / ia[2], 2) if ia[2] else "", avg_b=round(ib[3] / ib[2], 2) if ib[2] else "",
                   more_a=round(j["more"] / (1 - j["tie"]), 3), lo_a=q(j["a"], .1), hi_a=q(j["a"], .9), lo_b=q(j["b"], .1), hi_b=q(j["b"], .9), lo_t=q(j["tot"], .1), hi_t=q(j["tot"], .9),
                   n_a=ia[2], n_b=ib[2], made=f"{now:%Y-%m-%dT%H:%M:%SZ}", act_a="", act_b="", result="")
        if m["id"] in by:
            by[m["id"]].update(row)
        else:
            log.append(row)
            by[m["id"]] = row
    with open(LOG, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(sorted(log, key=lambda r: (r["start"], r["id"])))
    os.makedirs("docs", exist_ok=True)
    if ev is not None or not os.path.exists(OUT):               # without a match list, keep the last good page
        open(OUT, "w", encoding="utf-8").write(page(now, cards, log, rate, notes))
    S = [f"Tennis run {now.astimezone(ET):%Y-%m-%d %I:%M %p} ET", f"Matches listed: {len(ev) if ev is not None else 'not read'}. Projected: {len(M)}.",
         "Left out: " + ("; ".join(f"{k} {n}" for k, n in why.most_common()) or "none")]
    S += [f"{k.upper()}: {len(r.info)} players, {r.count} matches, results through {date.fromordinal(r.through)}" for k, r in rate.items()]
    S += ["Graded so far: " + str(sum(r["result"] == "done" for r in log))] + [f"Note: {n}" for n in notes]
    open(STATUS, "w", encoding="utf-8").write("\n".join(S) + "\n")
    print("\n".join(S))


if __name__ == "__main__":
    main()
