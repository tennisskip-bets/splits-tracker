"""Build docs/index.html: the landing page. One tile per tracker, then leans and track records across sports.

It only reads what the trackers saved. If the page code for NCAAB changed (or docs/ncaab.html is missing) it also rebuilds
that page, because the NCAAB job itself only rebuilds when new college splits arrive.
"""
import csv
import hashlib
import html
import json
import os
import subprocess
import sys
from datetime import datetime

import gapcheck
import nav
import nba_tracker as nba

E, num, ET = html.escape, nba.num, nba.ET
OUT, STATE = "docs/index.html", "home_state.json"
MOVED = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Picks</title>"
         "<script>location.replace('v2/')</script><meta http-equiv='refresh' content='0;url=v2/'></head><body><p><a href='v2/'>Open the site</a></p></body></html>")
MIN_GAP, TOP = 5, 15                      # smallest money-minus-bets gap listed, and how many bars at most
BREAK_EVEN = 52.4
CHECK = "\u26A0\uFE0F Check first, big gap \u00b7 "
CSS = nba.CSS + """
.tiles{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin:0 0 14px}.tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 12px;text-decoration:none;color:inherit;display:block}
.tile b{display:block;font-size:14px}.tile .n{color:var(--text);font-size:22px;font-weight:600;line-height:1.25}.tile span{display:block;font-size:12px;color:var(--text2);line-height:1.35}@media(max-width:360px){.tiles{grid-template-columns:1fr}}
.seg{display:flex;gap:6px;margin:8px 0;flex-wrap:wrap}.seg button{font:inherit;font-size:13px;padding:6px 12px;border-radius:9px;border:1px solid var(--line);background:none;color:var(--text2)}.seg button.on{background:var(--text);color:var(--card);border-color:var(--text)}
.view{display:none}.view.on{display:block}.ln{display:block;text-decoration:none;color:inherit;padding:8px 0;border-top:1px solid var(--line)}.ln .h{display:flex;justify-content:space-between;gap:8px;font-size:14px}.ln .h em{font-style:normal;font-weight:600;white-space:nowrap}
.ln .m{font-size:12px;color:var(--muted)}.track{position:relative;height:10px;margin:4px 0 3px}.track i{display:block;height:100%;background:var(--accent);border-radius:0 4px 4px 0;min-width:2px}
.track u{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--text);box-shadow:0 0 0 1.5px var(--card)}.sp.md{color:var(--text);font-weight:600}.sp.us{background:var(--accent);border-color:var(--accent);color:var(--card);font-weight:600}.ln[hidden]{display:none}.sp{font-size:11px;color:var(--text2);border:1px solid var(--line);border-radius:6px;padding:0 5px;margin-right:6px}"""
JS = """const S={v:'money',s:'all',b:'all'};function go(){document.querySelectorAll('.view').forEach(v=>{v.classList.toggle('on',v.dataset.v==S.v);let n=0;v.querySelectorAll('.ln').forEach(l=>{const ok=(S.s=='all'||l.dataset.s==S.s)&&(S.b=='all'||l.dataset.b==S.b);l.hidden=!ok;n+=ok});const e=v.querySelector('.none');if(e)e.hidden=n>0})}
document.querySelectorAll('.seg').forEach(g=>g.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;S[g.dataset.k]=b.dataset.x;g.querySelectorAll('button').forEach(x=>{x.classList.toggle('on',x==b);x.setAttribute('aria-pressed',x==b)});go()}));go()"""


def load(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def fingerprint():
    h = hashlib.sha1()
    for f in ("build_page.py", "build_report.py", "nav.py", "gapcheck.py", "fairprice.py"):
        h.update(open(f, "rb").read())
    return h.hexdigest()[:12]


def ensure_ncaab(state):
    fp = fingerprint()
    if os.path.exists("docs/ncaab.html") and state.get("ncaab_build") == fp:
        return
    for f in ("build_report.py", "build_page.py"):
        r = subprocess.run([sys.executable, f], capture_output=True, text=True, timeout=600)
        print(f, "exit", r.returncode, (r.stderr or r.stdout)[-200:])
    if os.path.exists("docs/ncaab.html"):
        state["ncaab_build"] = fp


# ---- leans: {sport, bet, pick, game, tip, link, size, note}
def nba_leans(now, games, by, grades, injlog, ppg, inj):
    money, model = [], []
    for g in games:
        A, H = g["away"], g["home"]
        base = {"sport": "NBA", "game": f"{A} @ {H}", "tip": nba.parse_time(g["tip_et"]), "link": "nba.html#" + g["game"]}
        rows = by.get(g["game"], [])
        sp, to = num(g.get("spread")), num(g.get("total"))
        for bet, b, m in (("Spread", "sb", "sm"), ("Total", "tb", "tm"), ("Moneyline", "mb", "mm")):
            r = next((r for r in reversed(rows) if num(r[m]) is not None and num(r[b]) is not None), None)
            if r:
                x, y, up = num(r[b]), num(r[m]), num(r[m]) >= num(r[b])
                pick = pick_name(bet, up, A, H, sp, to, nba.dec(g.get("ml_a" if up else "ml_h")))
                money.append({**base, "bet": bet, "pick": pick, "size": abs(y - x), "note": f"{x if up else 100 - x:.0f}% of bets, {y if up else 100 - y:.0f}% of money"})
        blind, stars, und = nba.rating_blind(g, injlog, ppg), nba.star_news(g, injlog, ppg), nba.undecided(g, inj, ppg)
        wait = f" · waiting on {nba.last_name(und[0][0])}" if und else ""
        for x in money:
            if x["link"] == base["link"] and wait not in x["note"]:
                x["note"] += wait
        for nm, k in (("Our ratings", "our"), ("ESPN BPI", "bpi")):
            if blind and k == "our":                       # a star's status changed, so our number is out of date
                continue
            h, t = num(g.get(k + "_hm")), num(g.get(k + "_tot"))
            for bet, line, v, i in (("Spread", sp, h, 1), ("Total", to, t, 2)):
                if line is None or v is None or round(abs(v - line), 1) == 0:
                    continue
                d = abs(v - line)
                rc = nba.band_record(grades.get(k), d, i)
                a_side = (h < line) if bet == "Spread" else (t > line)
                model.append({**base, "bet": bet, "pick": pick_name(bet, a_side, A, H, sp, to, ""), "size": d,
                              "src": nm, "stale": bool(stars and k == "bpi"), "note": (CHECK if k == "our" and gapcheck.far(d, gapcheck.NBA_MIN[bet.lower()]) else "") + (f"{rc[1]} ({rc[0]}) at this gap" if rc else "no record yet") + (" · may not include " + " or ".join(map(nba.last_name, stars)) if stars and k == "bpi" else "") + wait})
    return money, model


def pick_name(bet, away_or_over, A, H, sp, to, price):
    if bet == "Total":
        return f"{'Over' if away_or_over else 'Under'} {to:g}" if to is not None else ("Over" if away_or_over else "Under")
    who = A if away_or_over else H
    if bet == "Moneyline":
        return f"{who} to win" + (f" at {price}" if price else "")
    return who if sp is None else f"{who} {nba.sgn(sp if away_or_over else -sp)}"


def ncaab_leans(now, stats):
    """Uses the NCAAB page's own readers, so both pages always agree."""
    import build_page as bp
    import systems
    tips, teams, projs = bp.read_tips(), bp.read_teams(), bp.read_projections()
    up = {s: t for s, t in tips.items() if t > now}
    if not up:
        return [], [], up
    by = {}
    for r in bp.read_rows():
        if r["slug"] in up:
            r = {**r, "t": datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET),
                 **{k: bp.pct(r[k]) for k in ("bets_a", "bets_b", "money_a", "money_b")}}
            by.setdefault(r["slug"], {}).setdefault(r["market"], []).append(r)
    money, model = [], []
    for slug, mk in by.items():
        P = {m: [x for x in bp.prep(mk[m]) if x["t"] < up[slug]] for m in mk}
        P = {m: L for m, L in P.items() if L}
        ab = P["spread"][-1]["a"] if "spread" in P else None
        A, H = teams.get(slug) or ((ab, P["spread"][-1]["b"]) if ab else (None, None))
        if not A:
            continue
        ln = {m: next((x["line"] for x in reversed(P.get(m, [])) if x["line"] is not None), None) for m in ("spread", "total")}
        base = {"sport": "NCAAB", "game": f"{A} @ {H}", "tip": up[slug], "link": "ncaab.html#" + systems.gid(bp.game_title(slug, teams))}
        for m, bet in (("spread", "Spread"), ("total", "Total"), ("moneyline", "Moneyline")):
            r = next((x for x in reversed(P.get(m, [])) if x["bets"] is not None and x["money"] is not None), None)
            if not r:
                continue
            x, y = r["bets"], r["money"]
            if m == "moneyline" and ab and r["a"] != ab:                       # some moneyline blocks list the home team first
                x, y = 100 - x, 100 - y
            up_ = y >= x
            money.append({**base, "bet": bet, "pick": pick_name(bet, up_, A, H, ln["spread"], ln["total"], ""), "size": abs(y - x),
                          "note": f"{x if up_ else 100 - x:.0f}% of bets, {y if up_ else 100 - y:.0f}% of money"})
        for src, nm, code in (("warren", "WarrenNolan", "mwarren"), ("haslam", "Haslametrics", "mhaslam"), ("ours", "Our model", "mours")):
            p = (projs.get(slug) or {}).get(src)
            for m, bet, col, lim in (("spread", "Spread", "spread_away", 3), ("total", "Total", "proj_total", 4)):
                v = num(p.get(col)) if p else None
                if v is None or ln[m] is None or round(abs(v - ln[m]), 1) == 0:
                    continue
                d, rc = abs(v - ln[m]), pooled(stats, m, "model", code)
                a_side = v < ln[m] if m == "spread" else v > ln[m]
                model.append({**base, "bet": bet, "pick": pick_name(bet, a_side, A, H, ln["spread"], ln["total"], ""), "size": d,
                              "src": nm, "note": (CHECK if src == "ours" and gapcheck.far(d, gapcheck.NCAAB_MIN[m]) else "") + (f"{rc[1]} ({rc[0]}) at gaps of {lim}+" if rc and d >= lim else "no record at this gap")})
    return money, model, up


def pooled(stats, market, group, code):
    """Both sides of a tag added together, from the NCAAB report's own records."""
    w = l = 0
    for side in (("Favorite", "Underdog") if market == "spread" else ("Over", "Under")):
        v = stats.get(f"{market}|{group}|{code}|{side}")
        if v:
            w, l = w + v[0], l + v[1]
    return (f"{w}-{l}", f"{100 * w / (w + l):.0f}%", w, l) if w + l else None


# ---- page pieces
def bar(x, top, unit, ref=None):
    w = 100 * x["size"] / top
    tip = f"{nba.t12(x['tip'])} ET · " if x.get("tip") else ""
    val = f"{x['size']:.0f}%" if unit == "%" else f"+{x['size']:.0f}" if unit == "p" else f"{x['size']:.1f} pts"
    r = f"<u style='left:{ref:.1f}%'></u>" if ref else ""
    tag = "a" if x.get("link") else "div"
    src = f"<span class='sp{' us' if x['src'] in ('Our ratings', 'Our model') else ' md'}'>{E(x['src'])}</span>" if x.get("src") else ""
    href = f" href='{E(x['link'])}'" if x.get("link") else ""
    return (f"<{tag} class='ln'{href} data-s='{x['sport']}' data-b='{x['bet']}'><span class='h'><span><span class='sp'>{x['sport']}</span>{src}{E(x['pick'])}</span><em>{val}</em></span>"
            f"<span class='track' style='display:block'><i style='width:{w:.1f}%'></i>{r}</span><span class='m'>{E(x['game'])}{' · ' if x['game'] else ''}{tip}{E(x['note'])}</span></{tag}>")


def view(key, on, intro, L, top, unit, empty, ref=None):
    body = "".join(bar(x, top, unit, ref) for x in L)
    return f"<div class='view{' on' if on else ''}' data-v='{key}'><p class='note'>{intro}</p>{body}<p class='none note'{' hidden' if L else ''}>{empty}</p></div>"


def track_rows(grades, tagrec, stats):
    out = []

    def add(sport, bet, name, w, l, note):
        if w + l:
            out.append({"sport": sport, "bet": bet, "pick": name, "game": "", "size": 100 * w / (w + l), "note": f"{bet} · {w}-{l}{note}", "n": w + l})
    for nm, k in (("Our ratings", "our"), ("ESPN BPI", "bpi")):
        for bet, i in (("Spread", 1), ("Total", 2)):
            v = [b[i][0].split("-") for b in (grades.get(k) or {}).get("bands", [])]
            add("NBA", bet, nm, sum(int(a) for a, _ in v), sum(int(b) for _, b in v), ", every gap")
    for bet, m in (("Spread", "spread"), ("Total", "total")):
        v = [x for x in tagrec.get((m, "gap"), []) if x is not None]
        add("NBA", bet, "Money outweighs bets (10+)", sum(v), len(v) - sum(v), "")
        for nm, grp, code in (("Money outweighs bets (10+)", "gap", "gap"), ("WarrenNolan", "model", "mwarren"), ("Haslametrics", "model", "mhaslam"), ("Our model", "model", "mours")):
            r = pooled(stats, m, grp, code)
            if r:
                add("NCAAB", bet, nm, r[2], r[3], ", tagged gaps only" if grp == "model" else "")
    return sorted(out, key=lambda x: -x["size"])


def tile(href, name, big, *lines):
    return f"<a class='tile' href='{href}'><b>{name}</b><span class='n'>{big}</span>{''.join(f'<span>{E(x)}</span>' for x in lines if x)}</a>"


def seg(k, items):
    return f"<div class='seg' data-k='{k}'>" + "".join(f"<button type='button' data-x='{x}'{' class=on' if i == 0 else ''} aria-pressed='{'true' if i == 0 else 'false'}'>{n}</button>" for i, (x, n) in enumerate(items)) + "</div>"


def build(now):
    S = nba.all_rows()
    done, back = {s["id"]: s for s in S}, {r["event_id"]: r for r in nba.read(nba.BACK)}
    allg, log = nba.read(nba.GAMES), nba.read(nba.LOG)
    by, tagrec = {}, {}
    for r in log:
        by.setdefault(r["game"], []).append(r)
    for g in allg:
        s = done.get(g.get("event_id"))
        if s:
            for mk, code, side in nba.tags_for(g, by.get(g["game"], [])):
                tagrec.setdefault((mk, code), []).append(nba.result(mk, side, s))
    grades = {"our": nba.grade_model([(num(b["hm"]), num(b["tot"]), done[i]) for i, b in back.items() if i in done and num(b["hm"]) is not None]),
              "bpi": nba.grade_model([(num(g["bpi_hm"]), num(g.get("bpi_tot")), done[g["event_id"]]) for g in allg if g.get("event_id") in done and num(g.get("bpi_hm")) is not None])}
    up = sorted((g for g in allg if nba.parse_time(g.get("tip_et")) and nba.parse_time(g["tip_et"]) > now), key=lambda g: g["tip_et"])
    stats = load("docs/tagstats.json").get("stats", {})
    injlog, ppg, inj = nba.read(nba.INJLOG), nba.ppg_map(), nba.read(nba.INJ)
    m1, d1 = nba_leans(now, up, by, grades, injlog, ppg, inj)
    ev = nba.feed(up, by, injlog, ppg)
    news = "".join(f"<a class='fd' href='nba.html#{E(g['game'])}'>{E(tx)}<small>{nba.t12(nba.when(ts))} · {E(g['away'])} @ {E(g['home'])}</small></a>" for ts, g, tx in ev)
    news = f"<div class='card'><h3>Latest news and moves</h3>{news}</div>" if news else ""
    hid = [f"{g['away']} @ {g['home']}" for g in up if nba.rating_blind(g, injlog, ppg)]
    hid = f" Our ratings are left out for {E(', '.join(hid))} because a star's status changed." if hid else ""
    bad = ""
    try:
        m2, d2, cup = ncaab_leans(now, stats)
    except Exception as e:
        print("NCAAB leans skipped:", repr(e)[:200])
        m2, d2, cup, bad = [], [], {}, "<p class='note'>College leans couldn't load this time.</p>"
    money = sorted((x for x in m1 + m2 if x["size"] >= MIN_GAP), key=lambda x: -x["size"])
    model = sorted(d1 + d2, key=lambda x: (bool(x.get("stale")), -x["size"]))        # numbers that may miss a star's news go last
    cut = lambda L: [x for i, x in enumerate(L) if i < TOP or sum(y["sport"] == x["sport"] and y["bet"] == x["bet"] for y in L[:i]) < 5]   # filters still have rows
    money, model, track = cut(money), cut(model), track_rows(grades, tagrec, stats)
    # tiles
    nx = nba.parse_time(up[0]["tip_et"]) if up else None
    t1 = tile("nba.html", "NBA", len(up), "games ahead" if up else "No games posted", f"Next {nba.t12(nx)}" if nx else "")
    c = min(cup.values()) if cup else None
    t2 = tile("ncaab.html", "NCAAB", len(cup), "games ahead" if cup else "None posted yet", f"Next {nba.t12(c)}" if c else "Last slate and records")
    nh = [g for g in nba.read("nhl_games.csv") if not g.get("away_final") and nba.parse_time(g.get("tip_et")) and nba.parse_time(g["tip_et"]) > now]
    nn = nba.parse_time(min(g["tip_et"] for g in nh)) if nh else None
    t3 = tile("nhl.html", "NHL", len(nh), "games ahead" if nh else "None posted yet", f"Next {nba.t12(nn)}" if nn else "Records and 1st period")
    wb = [g["tip"] for g in nba.read("wbb_games.csv") if g["spread"] and datetime.fromisoformat(g["tip"]) > now]
    t5 = tile("ncaaw.html", "NCAAW", len(wb), "games with a line" if wb else "No lines posted", f"Next {nba.t12(datetime.fromisoformat(min(wb)))}" if wb else "Projections and record")
    tn = [r["start"] for r in nba.read("tennis_log.csv") if not r["result"] and datetime.fromisoformat(r["start"].replace("Z", "+00:00")) > now]
    tx = datetime.fromisoformat(min(tn).replace("Z", "+00:00")).astimezone(nba.ET) if tn else None
    t4 = tile("tennis.html", "Tennis aces", len(tn), "matches ahead" if tn else "None posted yet", f"Next {nba.t12(tx)}" if tx else "Projections and record")
    a, b = pooled(stats, "spread", "gap", "gap"), pooled(stats, "total", "gap", "gap")
    hist = f" In NCAAB, sides with a gap of 10+ are {a[0]} on spreads and {b[0]} on totals, so a big bar isn't a proven edge." if a and b else ""
    upd = max([x for x in (nba.parse_time(load("nba_state.json").get("run")), nba.parse_time(load("nhl_1p_status.json").get("run_et", "")[:16]), nba.parse_time(load("nhl_state.json").get("run"))) if x] or [now])
    top = max([20] + [x["size"] for x in money])
    page = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Trackers</title><style>{CSS}</style></head><body data-ts='{int(upd.timestamp())}'><main>"
            + nav.tabs("home") + f"<h1>Today's board</h1><p class='sub'>Updated {nba.t12(upd)} ET</p>{bad}<div class='tiles'>{t1}{t2}{t5}{t3}{t4}</div>{news}<div class='card'>"
            + seg("v", (("money", "Money leans"), ("model", "Model leans"), ("track", "Track record")))
            + seg("s", (("all", "All sports"), ("NBA", "NBA"), ("NCAAB", "NCAAB"))) + seg("b", (("all", "All bets"), ("Spread", "Spread"), ("Total", "Total"), ("Moneyline", "Moneyline")))
            + view("money", True, "How many points the money % is above the bets % on that side. Longer means bigger bets on fewer tickets." + hist, money, top, "p", "No gaps of 5+ points for this filter right now.")
            + view("model", False, "How far each model's number is from the current line, and the side it favors. The tag shows whose model it is. A longer bar isn't a better bet, and numbers that may miss a star's injury news are listed last. Our NBA ratings are adjusted for who's out." + hid, model,
                   max([6] + [x["size"] for x in model]), "", "No projections for this filter right now.")
            + view("track", False, f"Win % against the closing line, on finished games. The vertical mark is {BREAK_EVEN}%, what you need to break even at a price of 1.91. Under a few hundred games, treat these as rough.",
                   track, 100, "%", "Nothing graded for this filter yet.", BREAK_EVEN)
            + f"</div><p class='note'>Leans are prompts to look closer, not picks. Tap a bar to open its game.</p></main><script>{JS}</script></body></html>")
    os.makedirs("docs", exist_ok=True)
    # Version 2 is the main site since 2026-12-29, so the main address sends people there. To go back, write `page` here instead.
    open(OUT, "w", encoding="utf-8").write(MOVED)
    print(f"home: {len(money)} money leans, {len(model)} model leans, {len(track)} records")


def main():
    state = load(STATE)
    ensure_ncaab(state)
    build(datetime.now(ET))
    json.dump(state, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    main()
