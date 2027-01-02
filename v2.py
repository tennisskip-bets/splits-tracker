"""The main site, at docs/v2/. It only reads what the trackers saved. The older pages in docs/ stay: they build the records it uses.

Every tab has its own page here.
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
import math
from datetime import datetime, timedelta

import fairprice
import nav
import nba_tracker as nba
import nhl_tracker as nhl

E, num, ET, dec = html.escape, nba.num, nba.ET, fairprice.dec
OUT, PICKS = "docs/v2", "v2_picks.csv"
PF = ["key", "seen", "sport", "game", "bet", "side", "pick", "line", "price", "need", "why", "tip", "ref", "result"]
MIN_N, CUSHION, FEW, ML_TRUST = 100, 1.0, 30, 0.5
CLASH, CLASH_N = ", conflict", 15               # a system pick is "weaker" when the same side also fits a losing system with this many games
AWAY, HOME = "#1d5fc4", "#c2540a"
ICON = {
    "home": "M4 11 L12 4 L20 11 M6 9.5 V20 H18 V9.5 M10 20 V14 H14 V20",
    "nba": "M12 3 a9 9 0 1 0 0.01 0 M3 12 H21 M12 3 V21 M5.6 5.6 C9 9 9 15 5.6 18.4 M18.4 5.6 C15 9 15 15 18.4 18.4",
    "ncaab": "M2 9 L12 4 L22 9 L12 14 Z M6 11.5 V16 C8 19 16 19 18 16 V11.5 M22 9 V15",
    "ncaaw": "M4 4 H20 V13 H16 M8 13 H4 V4 M8 11 H16 M8 11 L10 20 H14 L16 11 M9 15.5 H15",
    "nhl": "M3 9 C3 5.5 21 5.5 21 9 C21 12.5 3 12.5 3 9 Z M3 9 V15 C3 18.5 21 18.5 21 15 V9",
    "tennis": "M12 3 a9 9 0 1 0 0.01 0 M5.2 6.2 C10 9 10 15 5.2 17.8 M18.8 6.2 C14 9 14 15 18.8 17.8",
    "model": "M4 20 H20 M7 20 V13 M12 20 V8 M17 20 V4"}
TABS = (("home", "index.html", "Home"), ("nba", "nba.html", "NBA"), ("ncaab", "ncaab.html", "NCAAB"), ("ncaaw", "ncaaw.html", "NCAAW"),
        ("nhl", "nhl.html", "NHL"), ("tennis", "tennis.html", "Tennis"), ("model", "model.html", "Model"))
CSS = """:root{color-scheme:light;--line:#b9c4bd;--text:#12261f;--card:#fff}*{box-sizing:border-box}body{margin:0;background:#edf0ed;color:#14211b;font:15px/1.4 Inter,system-ui,sans-serif;-webkit-text-size-adjust:100%}
main{max-width:520px;margin:0 auto}h1,h2,h3{font-family:'Barlow Condensed',sans-serif;font-weight:700;margin:0;line-height:1.1}h1{font-size:38px}h2{font-size:26px}h3{font-size:25px}p{margin:0}a{color:#1a5a3e}button{font-family:inherit}
:focus-visible{outline:3px solid #2f8f63;outline-offset:2px}.bar{background:#12261f;position:sticky;top:0;z-index:20}.bar nav{max-width:520px;margin:0 auto;padding:8px 5px;display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:1px}
.bar a{height:58px;border-radius:12px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;color:#e6eee9;text-decoration:none;font-size:11.5px;font-weight:600}.bar a.on{background:#c9f26b;color:#12261f}
header{padding:22px 16px 16px}.sub{font-size:14px;color:#4a5750}.sec{padding:26px 16px 12px}.tiles{margin:0 16px;background:#12261f;border-radius:16px;padding:6px 0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
.tiles div{padding:14px 16px}.tiles b{display:block;font:700 42px/1 'Barlow Condensed',sans-serif;color:#c9f26b;margin-bottom:4px;white-space:nowrap}.tiles span{display:block;font-size:13px;line-height:1.35;color:#d5e0da}
.list{padding:0 16px;display:flex;flex-direction:column;gap:12px}.card{background:#fff;border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:14px;scroll-margin-top:84px}.hd{display:flex;justify-content:space-between;align-items:baseline;gap:12px}.hd span{font-size:14px;color:#4a5750;white-space:nowrap}.hd.two{flex-direction:column;gap:4px;align-items:flex-start}h3.tm{display:flex;flex-direction:column;gap:3px}h3.tm span{font-size:24px;line-height:1.15;color:#16241f;white-space:normal}h3.tm small{font-size:18px;font-weight:600;color:#5d6a63;white-space:nowrap;margin-left:6px}h3.tm small b{color:#16241f}h3.tm i{font-family:Inter,-apple-system,sans-serif;color:#4a5750;display:block;font-style:normal;font-size:14px;font-weight:500;margin:1px 0 5px;letter-spacing:0}
.mk{display:grid;gap:5px}.mk button{min-height:52px;border:1px solid #b9c4bd;border-radius:10px;background:#fff;color:#14211b;padding:4px;cursor:pointer;font-size:13px;line-height:1.3}.mk b{display:block;font-size:14px}.mk .y{background:#dcf59f}.mk button.on{background:#12261f;border-color:#12261f;color:#fff}.mk .y.on{color:#c9f26b}
.pn{display:flex;flex-direction:column;gap:14px}.pn[hidden]{display:none}.v{background:#e3e7e4;border-radius:10px;padding:11px 12px;font-size:14px;color:#2c3a33}.v b{display:block;font-size:16px;line-height:1.25;color:#14211b;margin-bottom:2px}.v.y{background:#dcf59f}.v.y b{font-size:20px}.v.s{background:#fff;box-shadow:inset 0 0 0 2px #8fc22e}.v.s b{font-size:18px}.mk .s{box-shadow:inset 0 0 0 1.5px #8fc22e;border-color:#8fc22e}.mk .s.on{color:#c9f26b;box-shadow:none}.v i{display:block;font-style:normal;font-weight:600;margin-top:4px}
.t{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr) minmax(0,1fr);gap:4px;align-items:center;text-align:center;font-size:14px;line-height:1.2}.t .l{white-space:pre-line;text-align:left;font-size:13px;line-height:1.3;color:#3f4c45}.t .l b{display:block;color:#14211b}.c{border-radius:8px;min-height:44px;font-size:16px;font-weight:700;display:flex;flex-direction:column;align-items:center;justify-content:center}.c small{font-size:12px;font-weight:500;color:#3f4c45}.bt{border:0;width:100%;cursor:pointer;color:inherit;font-family:inherit;padding:5px 2px}.bt i{font-style:normal;font-size:11px;font-weight:500;color:#1a5a3e;text-decoration:underline}.bt[aria-expanded=true],.now{box-shadow:inset 0 0 0 2px #2f8f63}.mx{grid-column:1/-1;text-align:left;background:#fff;border:1px solid #b9c4bd;border-radius:10px;padding:11px 12px;font-size:14px;line-height:1.4;color:#2c3a33}.mx[hidden]{display:none}.mx .t{margin-top:10px}.g{background:#edf0ed}.w{background:#dcf59f}
.ch{background:#edf0ed;border-radius:10px;padding:11px 12px;font-size:13px;color:#2c3a33}.ch svg{display:block;width:100%;font-family:Inter,sans-serif;margin-bottom:6px}.tg{display:flex;flex-wrap:wrap;gap:6px}.tg span{border:1px solid #b9c4bd;border-radius:8px;padding:5px 9px;font-size:13px}
details{font-size:14px;color:#2c3a33}summary{min-height:44px;border:1px solid #b9c4bd;border-radius:10px;color:#1a5a3e;font-weight:600;cursor:pointer;display:flex;align-items:center;justify-content:center;list-style:none}summary::-webkit-details-marker{display:none}details p{margin-top:8px}
.sy{display:grid;grid-template-columns:minmax(0,1fr) repeat(4,43px);gap:3px;align-items:center;font-size:13px;line-height:1.3}.sy .h{font-size:11px;color:#4a5750;text-align:center;line-height:1.2}.sy .n small{font-size:11px;font-weight:500;color:#3f4c45;line-height:1.1}.sy .n{border-radius:7px;min-height:38px;flex-direction:column;line-height:1.15;display:flex;align-items:center;justify-content:center;font-weight:700}
.sr{border-top:1px solid #d5dbd6}.sr summary{display:block;min-height:0;border:0;padding:5px 0;color:inherit;font-weight:400}.sr p{margin:0;padding:2px 0 9px;font-size:13px}.day>summary{margin:0 16px 12px;background:#fff}.day[open]>summary{margin-bottom:12px}.card.min .pn,.card.min .more{display:none}.bd{display:flex;flex-wrap:wrap;gap:5px;margin-top:-6px}.bd button{font-size:12px;font-weight:500;border:0;border-radius:8px;padding:0 9px;min-height:34px;background:#edf0ed;color:#14211b;cursor:pointer}.bd .k{background:#12261f;color:#c9f26b}.bd .gd{background:#dcf59f}.bd [aria-expanded=true]{box-shadow:0 0 0 2px #2f8f63}.bd .bx{flex-basis:100%;background:#edf0ed;border-radius:10px;padding:10px 12px;font-size:14px;color:#2c3a33}.bd .bx[hidden]{display:none}
.fl{padding:14px 16px 12px;display:flex;flex-direction:column;gap:8px}.fl input{width:100%;height:46px;border:1px solid #b9c4bd;border-radius:12px;padding:0 14px;font:16px Inter,sans-serif;background:#fff;color:#14211b}.fl div{display:flex;gap:6px;overflow-x:auto}.fl button{min-height:44px;flex:none;border:1px solid #b9c4bd;border-radius:22px;background:#fff;padding:0 14px;font-size:14px;color:#14211b}.fl button.on{background:#12261f;color:#c9f26b;border-color:#12261f}.none{padding:0 16px;color:#4a5750}
.more{display:flex;flex-direction:column;gap:14px}.trd summary{margin-top:10px}.ttr small,.mln{color:#4a5750;font-size:13px}.trd ul{padding-left:18px}.row{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 0;border-top:1px solid #d5dbd6;font-size:14px;color:inherit;text-decoration:none}.row:first-child{border-top:0;padding-top:0}.row:last-child{padding-bottom:0}.row span span{display:block;font-size:13px;color:#4a5750}.row em{font-style:normal;font-weight:700;text-align:right;white-space:nowrap}.mt{flex:none;border-radius:8px;background:#edf0ed;min-width:64px;padding:5px 8px;text-align:center!important}.mt.w{background:#dcf59f}.row .mt span{display:block;font-size:12px;font-weight:500;color:#3f4c45;line-height:1.2}.btn{min-height:44px;border-radius:10px;background:#12261f;color:#fff;font-size:14px;font-weight:600;text-decoration:none;display:flex;align-items:center;justify-content:center}.v.wn{background:#fff;box-shadow:inset 0 0 0 2px #c2540a}.v.wn b{color:#9a3f05;font-size:17px}.ag{display:flex;flex-direction:column;gap:8px}.ag h4{margin:0;font-size:15px}.t.two{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.t.two .c{min-height:56px;font-size:19px}.mv h4{margin:0 0 6px;font-size:15px}.m4{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,.8fr) minmax(0,.8fr) minmax(0,1.15fr);gap:4px;align-items:center;font-size:14px;line-height:1.25}.m4 i{font-style:normal;font-size:12px;color:#4a5750;text-align:center}.m4 small{display:block;font-size:12px;color:#4a5750}.m4 .n{border-radius:8px;min-height:40px;padding:3px;display:flex;align-items:center;justify-content:center;text-align:center;font-weight:700}.m4 .n:nth-child(4n){font-size:13px;overflow-wrap:anywhere}.m4 .sh{background:#12261f;color:#c9f26b}
.jt th,.jt td{padding-left:2px!important;padding-right:2px!important;font-size:12.5px!important}.jt td{white-space:nowrap}.jt td.px,.hs.jt td.px.mvd{font-weight:400}.jt td,.jt th{font-size:12px!important;padding-left:1px!important;padding-right:1px!important}.jt td:last-child b{font-size:11.5px}.jt td .nw{white-space:nowrap}.jt td small{white-space:normal;display:block;font-size:11px;font-weight:700;color:#1a5a3e}.hs table{width:100%;border-collapse:collapse;margin-top:8px;font-size:13px}.hs th,.hs td{padding:8px 3px;text-align:center;border-bottom:1px solid #d5dbd6}.hs th{font-size:12px;line-height:1.2;color:#14211b}.hs th:first-child,.hs td:first-child{text-align:left;padding-left:0}.hs td:first-child{white-space:nowrap;color:#4a5750}.hs .mvd{background:#dcf59f;font-weight:700}.hs p{font-size:13px}.gp{background:#fff;border-radius:12px}.gp .t,.gp p{margin:8px 14px 12px}.sy>span>small{display:block;color:#4a5750;font-size:12px;font-weight:400}.q4{grid-template-columns:minmax(0,1.7fr) repeat(3,minmax(0,1fr))}.rp{grid-template-columns:minmax(0,1fr) 50px 36px 50px 50px}.sy.rp .n small{font-size:10.5px;white-space:nowrap}.sth{padding:16px 0 0}.sth[hidden]{display:none}.lk{background:#eef7d2}.lk .row,.ov .row{padding:8px 0}.ans{border-radius:10px;padding:13px 14px;color:#16241f}.ans h3{font:700 20px/1.25 Inter,-apple-system,sans-serif;margin:0 0 4px}.ans .pb{height:10px;border-radius:5px;overflow:hidden}.ans .pb i{display:block;height:100%;background:#2f8f63}.ans p{margin:0;font-size:15px;line-height:1.45}.qa{display:flex;flex-direction:column;gap:10px}.qa>div{display:flex;gap:12px;align-items:center}.qa>div>b{min-width:92px;text-align:center;background:#edf0ee;border-radius:9px;padding:11px 4px;font-size:19px}.qa span{font-size:15px;line-height:1.4}.qa strong{display:block}.ts{display:flex;flex-direction:column;gap:8px}.tb{display:flex;align-items:center;gap:9px;width:100%;text-align:left;background:#fff;border:1.5px solid #2f8f63;border-radius:10px;padding:9px 11px;font:inherit;color:#16241f;cursor:pointer}.tb em{font-style:normal;font-size:11px;font-weight:700;background:#2a7f58;color:#fff;border-radius:5px;padding:3px 6px}.tb b{flex:1;min-width:0;font-size:14px;line-height:1.25}.tb span{font-size:13px;text-align:right;line-height:1.3;white-space:nowrap}.tb strong{display:block;font-size:15px}.tb[aria-expanded=true]{border-radius:10px 10px 0 0}.tx{border:1.5px solid #2f8f63;border-top:0;border-radius:0 0 10px 10px;margin-top:-8px;padding:12px}.tx[hidden]{display:none}.tb b{font-size:15px}.tb i{display:block;font-style:normal;font-weight:500;font-size:13px;color:#3f4c45;margin-bottom:1px}.tb u{display:table;text-decoration:none;font-size:12px;font-weight:600;border-radius:5px;padding:2px 7px;margin-top:5px}.tb .e,.tx .st.e{background:#fbefd9;color:#5f4207}.tb .w,.tx .st.w{background:#dcf59f;color:#1d3a12}.tb .l,.tx .st.l{background:#f6dcd2;color:#7a2a12}.tx .st{border-radius:8px;padding:9px 11px;margin:0}.tx p{font-size:14px;margin:8px 0 0;line-height:1.45}.g3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;margin-top:10px}.g3 div{background:#edf0ee;border-radius:8px;padding:8px 4px;text-align:center;font-size:12px;line-height:1.35;color:#3f4c45}.g3 b{display:block;font-size:16px;color:#16241f}.g3 .y{background:#dcf59f}.go{background:#eef7d2;border-radius:8px;padding:10px 11px;margin-top:10px;font-size:14px;line-height:1.45}.go b{display:block}.go strong{white-space:nowrap}.ov{background:#fff;border:1.5px solid #2f8f63}.foot{padding:16px 16px 90px;font-size:13px;color:#4a5750}"""
JS = """document.addEventListener('click',function(e){var b=e.target.closest('.tb');if(!b)return;var x=b.nextElementSibling;x.hidden=!x.hidden;b.setAttribute('aria-expanded',!x.hidden)});document.addEventListener('click',function(e){var b=e.target.closest('.bt');if(!b)return;var m=b.nextElementSibling;while(m&&!m.classList.contains('mx'))m=m.nextElementSibling;var o=m.hidden;m.hidden=!o;b.setAttribute('aria-expanded',o)});document.addEventListener('click',function(e){var b=e.target.closest('.bd button');if(!b)return;var o=b.getAttribute('aria-expanded')!=='true',x=b.parentNode.querySelector('.bx');b.parentNode.querySelectorAll('button').forEach(function(q){q.setAttribute('aria-expanded',o&&q===b)});x.hidden=!o;x.innerHTML=o?b.dataset.x:''});function flt(p){var q=p.querySelector('input').value.toLowerCase(),k=p.querySelector('[data-f].on').dataset.f,d=p.querySelector('[data-d].on').dataset.d,n=0;p.querySelectorAll('.games .card').forEach(function(c){var ok=c.dataset.n.indexOf(q)>=0&&(k==='all'||c.dataset.k.split(' ').indexOf(k)>=0)&&(d==='all'||c.dataset.day===d);c.hidden=!ok;c.style.display=ok?'':'none';n+=ok});p.querySelector('.none').hidden=n>0;p.querySelectorAll('.sth').forEach(function(h){h.hidden=![].some.call(p.querySelectorAll('.games .card'),function(c){return!c.hidden&&c.dataset.k.indexOf('started')>=0})})}
document.addEventListener('input',function(e){var p=e.target.closest('.fp');if(p)flt(p)});document.addEventListener('click',function(e){var b=e.target.closest('.fl button');if(!b)return;b.parentNode.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',x===b)});flt(b.closest('.fp'))});function op(){var c=location.hash&&document.getElementById(decodeURIComponent(location.hash.slice(1))),d=c&&c.closest('details');if(c){if(d)d.open=true;if(c.classList.contains('min'))c.querySelector('.mk button').click();c.scrollIntoView()}}addEventListener('hashchange',op);addEventListener('load',op);document.addEventListener('click',function(e){var b=e.target.closest('.mk button');if(!b)return;var c=b.closest('.card'),i=b.dataset.i;if(c.dataset.fold){if(!c.classList.contains('min')&&b.classList.contains('on')){c.classList.add('min');b.classList.remove('on');b.setAttribute('aria-pressed',false);return}c.classList.remove('min')}c.querySelectorAll('.mk button').forEach(function(x){var o=x===b;x.classList.toggle('on',o);x.setAttribute('aria-pressed',o)});c.querySelectorAll('.pn').forEach(function(p){p.hidden=p.dataset.i!==i})})"""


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
    return round(100 / (100 * w / (w + l) - CUSHION), 2)


# ---- pick log
FADES, FADE3 = {}, "Test: fade all three"                        # test bets live in the same file under their own name, so they never count as picks


def read_picks():
    L = nba.read(PICKS) if os.path.exists(PICKS) else []
    FADES.update({r["key"]: r for r in L if r["sport"] == FADE3})
    return {r["key"]: r for r in L if r["sport"] != FADE3}


# Fade all three: when our model, WarrenNolan and Haslametrics all like the same side of a men's spread, by any amount, bet the other side. Rules fixed on 2026-12-31.
#   New games from FADE_START, graded at the last line and price saved before tip. One decision at FADE_N bets, same pass rule as the other tests.
#   FADE_PAST: this season's games before that, at the last DraftKings line and 1.91: (record, units), all, then when the models liked the favorite and the underdog.
FADE_START, FADE_N = "2026-12-31", 200
FADE_PAST = {"all": (186, 133, 36.1), "fav": (71, 47), "dog": (115, 86)}


def fade_test():
    L = sorted((r for r in FADES.values() if r["result"] in ("won", "lost") and r["tip"] >= FADE_START), key=lambda r: (r["tip"], r["key"]))[:FADE_N]
    w, u = sum(r["result"] == "won" for r in L), [float(r["price"]) - 1 if r["result"] == "won" else -1 for r in L]
    out = {"n": len(L), "w": w, "u": sum(u)}
    if len(L) == FADE_N:
        m = sum(u) / FADE_N
        se = (sum((x - m) ** 2 for x in u) / (FADE_N - 1) / FADE_N) ** 0.5
        out["verdict"] = "Turned down" if m <= 0 else "Passed" if m >= TEST_Z * se else "Not proven"
    return out


# ---- men's neutral-site underdog: one rule, fixed on 2026-12-31 before any game counted. Don't change it while the test runs.
#   Neutral site, and the favorite's last game was 1 or 2 days earlier: take the underdog at the last line and price before tip, any size of spread. Graded from season_games.csv, like the past games.
NEUT_START, NEUT_N = "2027-01-01", 200
NEUT_RULE = "Neutral site, and the favorite also played 1 or 2 days ago. Take the underdog."
NEUT_PAST = {"all": (332, 258, 41.9), "2025": (137, 107, 17.7), "2026": (114, 95, 7.6), "2027": (81, 56, 16.6), "open": (311, 237)}
NEUT_BANDS = ((0, 2.75, "Up to 2.5", (117, 79)), (2.75, 4.75, "3 to 4.5", (78, 59)), (4.75, 7.25, "5 to 7", (54, 51)), (7.25, 9.75, "7.5 to 9.5", (49, 43)), (9.75, 14.75, "10 to 14.5", (28, 23)), (14.75, 999, "15 or more", (6, 3)))
NEUT_SIZE = ((0, 4.75, "4.5 or less", (195, 138)), (4.75, 999, "5 or more", (137, 120)))               # for information only


def neut_size(x):
    return next(b for b in NEUT_SIZE if b[0] < x < b[1])


def neut_test():
    """New games only: n, w, u, bar, verdict, plus the records by size of spread and at the opening line, which don't decide anything."""
    import ncaab_model as nm
    last, L, O = {}, [], []
    for r in sorted((r for r in nba.read("season_games.csv") if r["date_et"] >= "2026-11-01"), key=lambda r: (r["date_et"], r["event_id"])):
        a, h = num(r["away_score"]), num(r["home_score"])
        if None in (a, h):
            continue
        d = datetime.strptime(r["date_et"][:10], "%Y-%m-%d").date()
        rest = [(d - last[t]).days if t in last else None for t in (r["away_id"], r["home_id"])]
        last[r["away_id"]] = last[r["home_id"]] = d
        if r["date_et"] < NEUT_START or r["neutral"] != "1":
            continue
        for line, out in ((num(r["spread_away"]), L), (nm.openers(r, r["away_id"])[0], O)):
            if line and rest[0 if line < 0 else 1] in (1, 2) and a - h + line and len(out) < NEUT_N:
                side = "h" if line < 0 else "a"
                out.append(((a - h + line > 0) == (side == "a"), dec(r["spread_px_away" if side == "a" else "spread_px_home"]) or 1.91, abs(line)))
    wl = lambda X: (sum(x[0] for x in X), sum(not x[0] for x in X))
    n, w = len(L), wl(L)[0]
    nd = sum(need(p) for _, p, _ in L) / n if n else 52.4
    out = {"n": n, "w": w, "u": sum(p - 1 if x else -1 for x, p, _ in L), "bar": nd + TEST_Z * 50 / NEUT_N ** 0.5, "open": wl(O),
           "by": {b[2]: wl([x for x in L if b[0] < x[2] < b[1]]) for b in NEUT_SIZE + NEUT_BANDS}}
    if n == NEUT_N:
        out["verdict"] = "Turned down" if 100 * w / n <= nd else "Passed" if 100 * w / n >= out["bar"] else "Not proven"
    return out


# ---- men's January road underdog: one rule, fixed on 2027-01-01 before any game counted. Don't change it while the test runs.
#   Conference game in January, road team getting 9.5 to 12.5 at 1.77 to 1.99: take the points at the last line and price before tip. Graded from season_games.csv, like the past games.
#   One decision on JAN_DECIDE, after every January game is in: 60% or better passed, 53% up to 60% not proven, under 53% turned down.
JAN_START, JAN_END, JAN_DECIDE, JAN_LINE, JAN_PRICE = "2027-01-01", "2027-02-01", "2027-02-03", (9.5, 12.5), (1.765, 1.995)
JAN_RULE = "Conference road underdog, +9.5 to +12.5, in January. Take the points."
JAN_PAST = (("Both Januaries", "", (156, 102, 38.6)), ("January 2025", "", (72, 44, 20.8)), ("January 2026", "", (84, 58, 17.9)), ("All other months", "Same rule", (205, 219, -34.0)))


def jan_fits(away, home, line, price):
    import systems
    return bool(line) and JAN_LINE[0] <= line <= JAN_LINE[1] and systems.conf_same(away, home) is True and (price is None or JAN_PRICE[0] <= price <= JAN_PRICE[1])


def jan_test(now=None):
    """New games only: n, w, u, and the verdict once January is over."""
    L = []
    for r in nba.read("season_games.csv"):
        a, h, line = num(r["away_score"]), num(r["home_score"]), num(r["spread_away"])
        if None in (a, h, line) or not JAN_START <= r["date_et"] < JAN_END or a - h + line == 0:
            continue
        p = dec(r["spread_px_away"])
        if jan_fits(r["away"], r["home"], line, p):
            L.append((a - h + line > 0, p or 1.91))
    n, w = len(L), sum(x for x, _ in L)
    out = {"n": n, "w": w, "u": sum(p - 1 if x else -1 for x, p in L)}
    if n and (now or datetime.now(ET)).strftime("%Y-%m-%d") >= JAN_DECIDE:
        out["verdict"] = "Passed" if w / n >= 0.6 else "Not proven" if w / n >= 0.53 else "Turned down"
    return out


# ---- men's March tests: two rules, fixed on 2027-01-01 from postseason_games.csv (2022 to 2026). Don't change them while the tests run.
#   mund: conference tournament at a neutral site, or March Madness, total 135 to 144.5: take the under. mfav: conference tournament at a neutral site, favorite of 6 to 9.5: take it to win outright.
#   Graded from postseason_games.csv at the last line and price before tip. Each is decided once, on its own date. Nothing shows before MARCH_START.
MARCH_START, MARCH_END = "2027-03-01", "2027-04-10"
MARCH = {
    "mund": dict(name="March under", floor=1.87, decide="2027-04-08", rule="In conference tournaments and March Madness, take the under when the total is 135 to 144.5.",
                 skip="Skip it if the total leaves 135 to 144.5.", know="It had a winning record in all five years we checked. In the NIT and smaller tournaments it lost.",
                 past=(("Both together", "2022 to 2026", (367, 273, 57.2)), ("Conference tournaments", "", (301, 235, 35.7)), ("March Madness", "", (66, 38, 21.5)), ("NIT and others", "Not in the test", (36, 48, -15.7))),
                 foot="Needs about 53% to break even. Decided once, after the title game in April. Expect about 120 to 130 bets."),
    "mfav": dict(name="Conference tournament favorite", floor=1.25, decide="2027-03-17", rule="In conference tournaments, take a favorite of 6 to 9.5 points to win the game. It doesn't have to cover.",
                 skip="Skip it if the spread leaves 6 to 9.5.", know="The payouts are small, so one loss wipes out about 3 or 4 wins.",
                 past=(("All five years", "2022 to 2026", (231, 46, 21.3)), ("Favorites of 6 to 7.5", "", (145, 30, 18.1)), ("Favorites of 8 to 9.5", "", (86, 16, 3.2)), ("March Madness", "Not in the test", (56, 16, 0.5))),
                 foot="Needs about 78% to break even at an average price of 1.29. Decided once, after the conference tournaments. Expect about 55 to 70 bets.")}


# women's March tests, fixed on 2027-01-01 from postseason_games_w.csv (2022 to 2026, live lines left out). wund: any conference tournament game, take the under. wover: first round of the NCAA tournament, take the over.
MARCHW = {
    "wund": dict(name="Conference tournament under", floor=1.87, decide="2027-03-17", rule="In women's conference tournaments, take the under, whatever the total is.",
                 skip="Conference tournaments only. Skip the NCAA tournament and the WNIT.", know="It won in all five years we checked. Books may adjust, and women's totals often have low betting limits.",
                 past=(("All five years", "2022 to 2026", (579, 402, 116.2)), ("2026", "", (56, 37, 13.8)), ("2025", "", (111, 76, 21.1)), ("2024", "", (124, 82, 26.2)), ("2023", "", (158, 118, 25.8)), ("2022", "", (130, 89, 29.3))),
                 foot="Needs about 53% to break even. Decided once, after the conference tournaments. Expect about 90 to 270 bets, depending on how many games get a total."),
    "wover": dict(name="NCAA first-round over", floor=1.87, decide="2027-03-24", rule="In the first round of the women's NCAA tournament, take the over.",
                  skip="First round only. Skip the First Four and every later round.", know="Four winning years and one even one. It's only 32 games a year, and we found it after looking.",
                  past=(("All five years", "2022 to 2026", (94, 64, 20.2)), ("After the first round", "Not in the test", (71, 84, -20.4))),
                  foot="Needs about 53% to break even. Decided once, after the first round. Expect about 32 bets, so one year won't settle it.")}


def marchw_fits(note, conf):
    """'wund', 'wover' or None for a women's game, from ESPN's name for the event."""
    if re.search(r"NCAA Women's", note):
        return "wover" if re.search(r"1st Round|First Round", note) else None
    if not note or re.search(r"NIT|WBIT|WBI|Invitation|Classic", note):
        return None
    return "wund" if conf == "1" else None


def marchw_tests(now=None):
    L = {k: [] for k in MARCHW}
    for r in nba.read("postseason_games_w.csv") if os.path.exists("postseason_games_w.csv") else []:
        a, h, tot, k = num(r["away_score"]), num(r["home_score"]), num(r["total"]), marchw_fits(r["note"], r["conf"])
        if None in (a, h, tot) or not k or a + h == tot or not MARCH_START <= r["date_et"] < MARCH_END or re.search("live|accuscore", r["provider"], re.I):
            continue
        L[k].append(((a + h < tot) == (k == "wund"), dec(r["under_px" if k == "wund" else "over_px"]) or 1.91))
    return march_grade(MARCHW, L, now)


def march_stage(note, conf, neutral):
    """'ncaa', 'conf' or None, from ESPN's name for the event."""
    if re.search(r"Men's Basketball Championship", note) and re.search(r"Region|First Four|Final Four|National|^NCAA|^Men's", note):
        return "ncaa"
    if not note or re.search(r"NIT|CBI|CIT|Crown|Classic", note):
        return None
    return "conf" if conf == "1" and neutral == "1" else None


def march_under(stage, total):
    return bool(stage) and total is not None and 135 <= total <= 144.5


def march_fav(stage, line):
    return stage == "conf" and bool(line) and 6 <= abs(line) <= 9.5


def march_tests(now=None):
    """{test: n, w, u, and the verdict once its date has come}: this season's finished games only."""
    L = {k: [] for k in MARCH}
    for r in nba.read("postseason_games.csv") if os.path.exists("postseason_games.csv") else []:
        a, h, line, tot = num(r["away_score"]), num(r["home_score"]), num(r["spread_away"]), num(r["total"])
        if None in (a, h) or not MARCH_START <= r["date_et"] < MARCH_END:
            continue
        st = march_stage(r["note"], r["conf"], r["neutral"])
        if march_under(st, tot) and a + h != tot:
            L["mund"].append((a + h < tot, dec(r["under_px"]) or 1.91))
        if march_fav(st, line):
            p = dec(r["ml_away" if line < 0 else "ml_home"])
            if p:
                L["mfav"].append(((a > h) == (line < 0), p))
    return march_grade(MARCH, L, now)


def march_grade(T, L, now=None):
    """{test: n, w, u, and the verdict once its date has come}."""
    today = (now or datetime.now(ET)).strftime("%Y-%m-%d")
    out = {}
    for k, X in L.items():
        n, u = len(X), [p - 1 if x else -1 for x, p in X]
        out[k] = {"n": n, "w": sum(x for x, _ in X), "u": sum(u)}
        if n > 1 and today >= T[k]["decide"]:
            m = sum(u) / n
            se = (sum((x - m) ** 2 for x in u) / (n - 1) / n) ** 0.5
            out[k]["verdict"] = "Turned down" if m <= 0 else "Passed" if m >= TEST_Z * se else "Not proven"
    return out


def march_rows(T, r):
    row = lambda a, b, x, c: (f"<span class='l'><b>{a}</b>{b}</span>" + cell(f"{x[0]}-{x[1]}", f"{x[2] if abs(x[2]) >= 0.05 else 0:+.1f}u" if sum(x[:2]) else "", c)
                              + cell(f"{100 * x[0] / sum(x[:2]):.0f}%" if sum(x[:2]) else chr(8211), "", c))
    return ("<div class='t'><span></span><b>Record</b><b>Win %</b>" + "".join(row(a, b, x, "w" if i == 0 else "g") for i, (a, b, x) in enumerate(T["past"]))
            + row("This March", "", (r["w"], r["n"] - r["w"], r["u"]), "g") + "</div>")


def march_cards(T, R, L, now):
    """The March test boxes on a sport's page. L = [(test, card id, pick, teams, tip, price)] for the games that fit right now. Nothing shows before MARCH_START."""
    if not MARCH_START <= now.strftime("%Y-%m-%d") < "2027-04-15" or not R:
        return ""
    out = ""
    for k, t_ in T.items():
        t, X = R[k], [x for x in L if x[0] == k]
        rows = "".join(f"<a class='row' href='#{i}'><span><b>{E(pick)}</b><span>{E(teams)} \u00b7 {nba.t12(tip)}</span></span><em>{f'{p:.2f}' if p else ''}</em></a>" for _, i, pick, teams, tip, p in X)
        if len(X) > 5:
            rows = f"<details><summary>{len(X)} games right now</summary><div>{rows}</div></details>"
        end = f"<p><b>Test result: {t['verdict']}.</b></p>" if "verdict" in t else ""
        out += (f"<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>{t_['name']}</h2><p class='sub'>{t_['rule']} In testing, not picks.</p>"
                + (f"<div>{rows}</div>" if rows else "" if end else "<p>No game fits right now.</p>") + end + march_rows(t_, t) + f"<p class='sub'>{t_['foot']}</p></section></div>")
    return out


def jan_rows(r):
    """The record table, the same on the NCAAB page and the Model page."""
    row = lambda a, b, x, k: (f"<span class='l'><b>{a}</b>{b}</span>" + cell(f"{x[0]}-{x[1]}", f"{x[2] if abs(x[2]) >= 0.05 else 0:+.1f}u" if sum(x[:2]) else "", k)
                              + cell(f"{100 * x[0] / sum(x[:2]):.0f}%" if sum(x[:2]) else chr(8211), "", k))
    return ("<div class='t'><span></span><b>Record</b><b>Win %</b>" + "".join(row(a, b, x, "w" if i == 0 else "g") for i, (a, b, x) in enumerate(JAN_PAST))
            + row("This January", "From January 1", (r["w"], r["n"] - r["w"], r["u"]), "g") + "</div>")


def log_pick(P, now, **k):
    key = f"{k['ref']}|{k['bet']}"
    if key not in P:
        P[key] = {"key": key, "seen": now.strftime("%Y-%m-%d %H:%M"), "result": "", **k}


def grade(P, done, hockey):
    wbb = {r["event_id"]: r for r in nba.read("wbb_games.csv")} if os.path.exists("wbb_games.csv") else {}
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
        elif r["sport"] == "NHL":
            s = hockey.get(r["ref"]) or {}
            a, h = num(s.get("away_final")), num(s.get("home_final"))
        elif r["sport"] == "NCAAW":
            s = wbb.get(r["ref"]) or {}
            a, h = num(s.get("away_score")), num(s.get("home_score"))
        else:
            s = col.get(r["ref"])
            a, h = (num(s["away_score"]), num(s["home_score"])) if s else (None, None)
        if a is None or h is None:
            continue
        line = float(r["line"])                                              # 0 for a bet on the winner
        x = (a - h + line if r["side"] == "a" else h - a + line) if r["bet"] != "Total" else (a + h - line) * (1 if r["side"] == "a" else -1)
        r["result"] = "push" if x == 0 else "won" if x > 0 else "lost"


def tally(P, sport=None):
    L = [r for r in P.values() if r["result"] in ("won", "lost") and sport in (None, r["sport"])]
    w = sum(r["result"] == "won" for r in L)
    u = sum(float(r["price"]) - 1 if r["result"] == "won" else -1 for r in L)
    return w, len(L) - w, u


# ---- chart: line on top, money % minus bets % below (blue = away or over, orange = home or under)
# ---- juice: which side of a spread or total has the lower price, and when it changed
JUICE, JF, JU = "juice_log.csv", ["ts", "sport", "ref", "tip", "market", "line", "a", "b"], {}          # a = away or over, b = home or under, prices as the book posts them


def juice_ok(a, b):
    """Both prices are there and belong together (some pages mix two books, which gives odd pairs)."""
    a, b = dec(a), dec(b)
    return bool(a and b) and 0.97 <= 1 / a + 1 / b <= 1.12


def juice_load(now):
    """Add every changed price for upcoming games to juice_log.csv, then fill JU[(sport, ref, market)] = [(time, line, a, b)]. NHL prices are already saved in nhl_log.csv."""
    JU.clear()
    log = nba.read(JUICE) if os.path.exists(JUICE) else []
    last = {(r["sport"], r["ref"], r["market"]): r for r in log}
    new, stamp, soon = [], now.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M")

    def add(sport, ref, tip, seen, mk, line, a, b):
        if num(line) is None or not juice_ok(a, b) or not tip or tip <= soon:
            return
        row = dict(zip(JF, ((seen + ":00" if len(seen or "") == 16 else seen) or stamp, sport, ref, tip, mk, f"{num(line):g}", str(a), str(b))))
        old = last.get((sport, ref, mk))
        if not old or [old[k] for k in ("line", "a", "b")] != [row[k] for k in ("line", "a", "b")] or old["tip"][:10] != row["tip"][:10]:
            new.append(row)
            last[sport, ref, mk] = row

    for f, go in (("nba_games.csv", lambda r: [("NBA", r["game"], r["tip_et"], r["last_seen"], "spread", r["spread"], r["spread_apx"], r["spread_hpx"]), ("NBA", r["game"], r["tip_et"], r["last_seen"], "total", r["total"], r["over_px"], r["under_px"])]),
                  ("prices.csv", lambda r: [("NCAAB", r["slug"], tips.get(r["slug"], ""), r["last_seen_et"], "spread", r["spread_away"], r["spread_away_price"], r["spread_home_price"]), ("NCAAB", r["slug"], tips.get(r["slug"], ""), r["last_seen_et"], "total", r["total"], r["over_price"], r["under_price"])]),
                  ("wbb_games.csv", lambda r: [("NCAAW", r["event_id"], et(r["tip"]), r["seen"], "spread", r["spread"], r["px_away"], r["px_home"]), ("NCAAW", r["event_id"], et(r["tip"]), r["seen"], "total", r["total"], r["px_over"], r["px_under"])])):
        try:
            tips = {r["slug"]: r["tip_et"][:16] for r in nba.read("tip_times.csv")}
            et = lambda x: datetime.fromisoformat(x).astimezone(ET).strftime("%Y-%m-%d %H:%M") if x else ""
            for r in nba.read(f):
                for x in go(r):
                    add(*x)
        except Exception as e:                                                                     # one sport's file never stops the others
            print("juice skipped:", f, repr(e)[:120])
    if new or not os.path.exists(JUICE):
        with open(JUICE, "w", newline="", encoding="utf-8") as f:
            W = csv.DictWriter(f, JF)
            W.writeheader()
            W.writerows(log + new)
    for r in log + new:
        if r["tip"] == last[r["sport"], r["ref"], r["market"]]["tip"] or r["tip"][:10] == last[r["sport"], r["ref"], r["market"]]["tip"][:10]:      # teams that meet twice keep their games apart
            JU.setdefault((r["sport"], r["ref"], r["market"]), []).append((nba.when(r["ts"]), num(r["line"]), dec(r["a"]), dec(r["b"])))
    for r in nba.read(nhl.LOG):
        if num(r["total"]) is not None and juice_ok(r["over_px"], r["under_px"]):
            x, L = (num(r["total"]), dec(r["over_px"]), dec(r["under_px"])), JU.setdefault(("NHL", r["game"], "total"), [])
            if not L or L[-1][1:] != x:
                L.append((nba.when(r["ts"]), *x))


def juiced(a, b):
    """('a', 'b' or '' when the prices are about even, the lower price, points of win chance the price leans toward side a)."""
    d = 100 * ((1 / a) / (1 / a + 1 / b) - 0.5)
    return ("" if abs(d) < 1 else "a" if d > 0 else "b"), min(a, b), d


def juice_text(kind, up, dn, line, a, b):
    k, p, _ = juiced(a, b)
    if not k:
        return f"Even {p:.2f}"
    who = {"a": "Over", "b": "Under"}[k] if kind == "total" else nba.sgn(line if k == "a" else -line) if line else (up if k == "a" else dn)
    return f"{who} {p:.2f}"


def juice_flips(J):
    """Times when the juice switched sides while the number stayed the same."""
    out, at, side = set(), None, ""
    for t, line, a, b in J:
        k = juiced(a, b)[0]
        if line != at:
            at, side = line, k
        elif k:
            if side and k != side:
                out.add(t)
            side = k
    return out


def juice_row(sport, ref, mk, line, A, H):
    """What the line movement table needs: the first and latest prices at the number that's up now."""
    J, L = JU.get((sport, ref, mk)) or [], []
    for x in reversed(J):
        if x[1] != line:
            break
        L.insert(0, x)
    return (mk, line, L[0][2:], L[-1][2:], A, H) if L else None


def chart(rows, col, b, m, up, dn, kind, last_seen, note="No bets or money posted yet", juice=None):
    L = []
    for r in rows:
        v = dec(r[col]) if kind == "price" else num(r[col])
        if v is None:
            continue
        x, y = num(r.get(b)), num(r.get(m))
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
    alt, words, yx, H = f"{name} went from {f(vs[0])} to {f(vs[-1])}.", note, 74, 78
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
        r = next(r for r in reversed(rows) if num(r.get(b)) is not None and num(r.get(m)) is not None)
        words = f"{E(up)}: {num(r[b]):.0f}% of bets, {num(r[m]):.0f}% of money"
        alt += f" Money minus bets: {who}."
    s += f'<text x="0" y="{yx}" font-size="11" fill="#4a5750">{nba.t12(t0)}</text><text x="318" y="{yx}" font-size="11" fill="#4a5750" text-anchor="end">{nba.t12(end)}</text>'
    return f'<div class="ch"><svg viewBox="0 0 320 {H}" role="img" aria-label="{E(alt)}" fill="#14211b">{s}</svg>{words}</div>' + changes(rows, col, b, m, up, kind, f, juice, dn)


HIST_MAX = 30


def juice_changes(rows, col, b, m, up, dn, kind, f, J):
    """The same table with a juice column: a new row whenever the number, its prices, the bets or the money changed."""
    S, seen = [], None
    for r in rows:
        v, x, y = num(r[col]), num(r.get(b)), num(r.get(m))
        if v is not None:
            now = (v, None, None) if x is None or y is None else (v, round(x), round(y))
            if now != seen:
                S.append((nba.when(r["ts"]), now))
                seen = now
    # the number and its prices are saved seconds apart: put prices on the row they belong to
    times = [t for t, _ in S]
    J = [(next((t for t in times if x[0] != t and abs((x[0] - t).total_seconds()) <= 120), x[0]), *x[1:]) for x in J]
    J = list({x[0]: x for x in J}.values())
    flips, L, s, j = juice_flips(J), [], None, None
    ev = sorted({t for t, _ in S} | {x[0] for x in J})
    S, Q = dict(S), {x[0]: x[1:] for x in J}
    for t in ev:
        s, j = S.get(t, s), Q.get(t, j)
        line = Q[t][0] if t in Q and t not in S else s[0] if s else j[0]
        row = (line, s[1] if s else None, s[2] if s else None, j if j and j[0] == line else None)
        if not L or row != L[-1][1]:
            L.append((t, row, t in flips))
    if len(L) < 2:
        return ""
    money = any(x[1] is not None for _, x, _ in L)
    body, one, two = "", *(("Over", "Under") if kind == "total" else (up, dn))
    for i in range(len(L) - 1, max(-1, len(L) - 1 - HIST_MAX), -1):
        t, (v, x, y, q), fl = L[i]
        p = L[i - 1][1] if i else None
        k = juiced(q[1], q[2])[0] if q else ""
        jt = "\u2013" if not q else f"{f'<b>{q[1]:.2f}</b>' if k == 'a' else f'{q[1]:.2f}'} / {f'<b>{q[2]:.2f}</b>' if k == 'b' else f'{q[2]:.2f}'}"
        d = 0 if p is None else (v - p[0]) * (1 if kind == "total" else -1)
        way = "" if not d else f"<small{' class=nw' if kind == 'total' else ''} style='color:{AWAY if d > 0 else '#b04a06'}'>{('\u2191 ' if v > p[0] else '\u2193 ') + (one if d > 0 else two) if kind == 'total' else 'to ' + E(one if d > 0 else two)}</small>"
        g = None if x is None else y - x
        gap = "" if g is None else "0" if not g else f"<b style='color:{AWAY if g > 0 else '#b04a06'}'>{(one if g > 0 else two) + ' ' if kind == 'total' else ''}+{abs(g)}</b>"
        body += (f"<tr><td>{nba.t12(t)}</td><td{' class=mvd' if d else ''}>{f(v)}{way}</td><td class='px{' mvd' if q and p and p[3] and q != p[3] else ''}'>{jt}{'<small>Flipped</small>' if fl else ''}</td>"
                 + ("" if not money else "<td>\u2013</td><td>\u2013</td><td>\u2013</td>" if x is None else f"<td>{x}%</td><td>{y}%</td><td>{gap}</td>") + "</tr>")
    G = [(t, x[2] - x[1]) for t, x, _ in L if x[1] is not None]
    big = max(zip(G, G[1:]), key=lambda z: abs(z[1][1] - z[0][1]), default=None)
    note = f"<p>Biggest gap move: {big[0][1]:+d} to {big[1][1]:+d} at {nba.t12(big[1][0])}.</p>" if big and abs(big[1][1] - big[0][1]) >= 10 else ""
    note += f"<p>Latest {HIST_MAX} of {len(L)} changes.</p>" if len(L) > HIST_MAX else ""
    dot = lambda c, n: f"<span style='color:{c};font-weight:700'>\u25a0 {E(n)}</span>"
    say = ("Gap is money % minus bets %. It shows which side has the bigger bets. " if money and kind == "total" else f"Gap is money % minus bets %, in the color of the team with the bigger bets. The line, bets and money are {E(up)}'s. " if money else "" if kind == "total" else f"The line is {E(up)}'s. ")
    say += "The bold price is the juiced side. No bold means about even. Green means it changed."
    g2 = "style='padding:0 2px 2px!important;border:0'"
    top = f"<tr><th {g2} colspan='3'></th><th {g2} colspan='2'><span style='display:block;border-bottom:2px solid {AWAY};color:{AWAY};padding-bottom:2px'>{'Over' if kind == 'total' else E(up)}</span></th><th {g2}></th></tr>" if money else ""
    head = ("Time", "Total" if kind == "total" else "Line", "Over / under" if kind == "total" else "Prices") + (("Bets", "Money", "Gap") if money else ())
    legend = "" if kind == "total" else f"<p>{dot(AWAY, up)} &nbsp; {dot('#b04a06', dn)}. Prices are in that order.</p>"
    return f"<details class='hs jt'><summary>History (changes only)</summary>{note}{legend}<table>{top}<tr>{''.join(f'<th>{h}</th>' for h in head)}</tr>{body}</table><p>{say}</p></details>"


def changes(rows, col, b, m, up, kind, f, juice=None, dn=""):
    """Tap-to-open table of every time the line, bets or money changed, newest first."""
    if juice:
        try:
            return juice_changes(rows, col, b, m, up, dn, kind, f, juice)
        except Exception as e:                                                                     # fall back to the plain table
            print("juice table skipped:", repr(e)[:120])
    L = []
    for r in rows:
        v = dec(r[col]) if kind == "price" else num(r[col])
        if v is None:
            continue
        x, y = num(r.get(b)), num(r.get(m))
        now = (f(v), None, None) if x is None or y is None else (f(v), round(x), round(y))
        if not L or now != L[-1][1:]:
            L.append((nba.when(r["ts"]), *now))
    if len(L) < 2:
        return ""
    money = any(x[2] is not None for x in L)
    side = "Over" if kind == "total" else up
    head = ("Time", {"total": "Total", "price": "Price"}.get(kind, "Line")) + (("Bets", "Money", "Gap") if money else ())
    body = ""
    for i in range(len(L) - 1, max(-1, len(L) - 1 - HIST_MAX), -1):
        t, v, x, y = L[i]
        g = None if x is None else y - x
        body += (f"<tr><td>{nba.t12(t)}</td><td{' class=mvd' if i and v != L[i - 1][1] else ''}>{v}</td>"
                 + ("" if not money else "<td>\u2013</td><td>\u2013</td><td>\u2013</td>" if x is None else f"<td>{x}%</td><td>{y}%</td><td><b>{f'{g:+d}' if g else 0}</b></td>") + "</tr>")
    G = [(t, y - x) for t, _, x, y in L if x is not None]
    big = max(zip(G, G[1:]), key=lambda z: abs(z[1][1] - z[0][1]), default=None)
    note = f"<p>Biggest gap move: {big[0][1]:+d} to {big[1][1]:+d} at {nba.t12(big[1][0])}.</p>" if big and abs(big[1][1] - big[0][1]) >= 10 else ""
    note += f"<p>Latest {HIST_MAX} of {len(L)} changes.</p>" if len(L) > HIST_MAX else ""
    who = "" if kind == "total" and not money else f"Every number is for {'the over' if kind == 'total' else E(up)}. "
    gap = f"<p>{who}{'Gap is money % minus bets %. ' if money else ''}Green means the {'price' if kind == 'price' else 'line'} moved.</p>"
    return f"<details class='hs'><summary>History (changes only)</summary>{note}<table><tr>{''.join(f'<th>{h}</th>' for h in head)}</tr>{body}</table>{gap}</details>"


def moves(A, H, sp=None, to=None, ml=None, pl=None, ju=()):
    """Line movement table for the whole game. sp, to = (start, now, 'Open' or 'First seen'); ml = (away then, home then, away now, home now, label); pl = the same five for the puck line.
    Which way a price moved is judged with the book's margin taken out, so the two sides always agree."""
    out = ""

    def row(n, sub, a, b, mv, big):
        return f"<span><b>{E(n)}</b>{f'<small>{E(sub)}</small>' if sub else ''}</span><span class='n g'>{a}</span><span class='n g'>{b}</span><span class='n {'sh' if big else 'g'}'>{E(mv)}</span>"

    def price(n1, n2, a0, h0, a1, h1):
        d = 100 * ((1 / a1) / (1 / a1 + 1 / h1) - (1 / a0) / (1 / a0 + 1 / h0))           # points of win chance toward the away side
        mv, big = "Steady" if abs(d) < 1 else f"To {A if d > 0 else H}", abs(d) >= 3
        return row(n1, "First seen", f"{a0:.2f}", f"{a1:.2f}", mv, big) + row(n2, "First seen", f"{h0:.2f}", f"{h1:.2f}", mv, big)

    if sp and None not in sp[:2]:
        d = sp[1] - sp[0]
        out += row("Spread", A + (", first seen" if sp[2] != "Open" else ""), nba.sgn(sp[0]), nba.sgn(sp[1]), "None" if not d else f"{abs(d):g} to {H if d > 0 else A}", abs(d) >= 0.5)
    if to and None not in to[:2]:
        d = to[1] - to[0]
        out += row("Total", "First seen" if to[2] != "Open" else "", f"{to[0]:g}", f"{to[1]:g}", "None" if not d else f"{'Up' if d > 0 else 'Down'} {abs(d):g}", abs(d) >= 0.5)
    for mk, line, p0, p1, up, dn in (x for x in ju if x):
        (s0, _, d0), (s1, _, d1) = juiced(*p0), juiced(*p1)
        d, name = d1 - d0, {"a": "Over", "b": "Under"} if mk == "total" else {"a": up, "b": dn}
        flip = s0 and s1 and s0 != s1
        a, b = (juice_text(mk, up, dn, line, *p) for p in (p0, p1))
        cut = lambda x: "<br>".join(E(y) for y in x.rsplit(" ", 1))
        out += row(f"{'Total' if mk == 'total' else 'Spread'} juice", f"First seen at {line:g}" if mk == "total" else f"First seen at {up} {nba.sgn(line)}", cut(a), cut(b),
                   f"Flipped to {name[s1]}" if flip else "Steady" if abs(d) < 1 or not (s0 or s1) else f"To {name['a' if d > 0 else 'b']}", bool(flip))
    if pl and all(pl[:4]):
        out += price(f"{A} {nba.sgn(pl[4])}", f"{H} {nba.sgn(-pl[4])}", *pl[:4])
    if ml and all(ml[:4]):
        out += price(f"{A} to win", f"{H} to win", *ml[:4])
    return f"<div class='mv'><h4>Line movement</h4><div class='m4'><span></span><i>Open</i><i>Now</i><i>Move</i>{out}</div></div>" if out else ""


def firsts(rows, *cols):
    """The first saved value of each column."""
    return [next((r[c] for r in rows if r.get(c) not in (None, "")), None) for c in cols]


MEAN = {"reverse": "The line moved toward this side even though the other side had 60%+ of the money.",
        "gap": "This side has a bigger share of the money than of the bets, by 10+ points. Its bets are larger on average.",
        "fast": "The line jumped toward this side within an hour, by 1.5+ points on a spread or 2+ on a total.",
        "flip": "This team went from underdog to favorite.",
        "swing": "This side's share of the money jumped 20+ points while the line barely moved.",
        "crowd": "The line moved toward this side, which also had 60%+ of the money.",
        "big": "The line moved 4.5+ points on a spread or 6+ on a total. Check injury news first."}


def chip(name, w, l, title, text, dark=False, parts="", kind_=""):
    """A small tag at the top of a card: its name and win %. Tapping it explains it."""
    n = w + l
    v = f"{100 * w / n:.0f}%" if n >= FEW else f"{w}-{l}" if n else "new"
    good = n >= FEW and 100 * w / n >= 52.4
    info = f"<b>{E(title)}</b><br>{E(text)}<br><b>{'Our record' if parts else f'Past record with this tag{kind_}:'} {w}-{l}" + (f" ({100 * w / n:.0f}%)" if n else "") + f"</b><br>{parts}A price of 1.91 needs 52.4%." + (" Too few games to trust yet." if n < FEW else "")
    return f"<button type='button' class='{'k' if dark else 'gd' if good else ''}' aria-expanded='false' data-x=\"{html.escape(info, quote=True)}\">{E(name)} <b>{v}</b></button>"


def fast_kind(first, x0, x1, now):
    """A jump that took the number past its open, one that only won back ground, or one that didn't last."""
    d, net = x1 - x0, now - first
    return "Fast move" if net * d > 0 else "Bounced back" if (x0 - first) * d < 0 else "Fast move faded"


def fast_words(total, side_a, first, x0, x1, now, at, who, is_open):
    """What happened, in plain words. The numbers are the away team's spread or the total; a spread is said from the side's own view."""
    k, z = fast_kind(first, x0, x1, now), 1 if total or side_a else -1
    f = (lambda x: f"{x:g}") if total else (lambda x: nba.sgn(z * x))
    far, was = abs(now - first), "opened at" if is_open else "was first seen at"
    base = "open" if is_open else "first number we saw"
    out = f"{'The total' if total else E(who)} {'went' if not total else 'jumped' if x1 > x0 else 'fell'} from {f(x0)} to {f(x1)} at {at}"
    side = "the over" if x1 > x0 else "the under"
    if k == "Fast move":
        return k, out + f". {'It' if total else 'The line'} {was} {f(first)} and it's {f(now)} now, " + (f"so it's {far:g} {'above' if now > first else 'below'} the {base}." if total else f"so the line has moved {far:g} toward them.")
    if total:
        spot = ("back at " if not far else f"{far:g} {'above' if now > first else 'below'} ") + (f"the {f(first)} open" if is_open else f"{f(first)}, the {base}")
        mid = f", but it had already {'dropped' if x1 > x0 else 'gone up'} {abs(x0 - first):g}. " if k == "Bounced back" else ", but it didn't last. "
        return k, out + mid + f"It's now {spot}, so this isn't a fresh push to {side}."
    mid = f", but the line had already moved {abs(x0 - first):g} the other way. " if k == "Bounced back" else ", but it didn't last. "
    return k, out + mid + f"{'It' if total else 'The line'} {was} {f(first)} and it's {f(now)} now, so this isn't a fresh push to them."


def tag(words, r, code=""):
    """One tag: what is happening, what it means, then how that has done before. r = (wins, losses) or None."""
    if code in MEAN:
        w, l = r or (0, 0)
        return f"<span><b>{E(words)}</b><br>{MEAN[code]}<br><b>{f'Past record {w}-{l} ({100 * w / (w + l):.0f}%)' if w + l else 'No past record yet'}</b></span>"
    w, l = r or (0, 0)
    return f"<span><b>{E(words)}</b><br>Past record {w}-{l} ({100 * w / (w + l):.0f}%)</span>" if w + l else f"<span><b>{E(words)}</b><br>No past record yet</span>"


def tappable(x):
    """Turns a model's box into a button that opens its full record."""
    return x.replace("<span class='c ", "<button type='button' aria-expanded='false' class='c bt ", 1)[:-7] + "<i>Tap for more</i></button>"


def kind_of(mk, side, line):
    """What kind of side it is: underdog or favorite on a spread, over or under on a total. Side 'a' is away or over."""
    return ("dog" if (line > 0) == (side == "a") else "fav") if mk == "spread" else ("over" if side == "a" else "under")


def by_distance(mk, L, bands, near=lambda g: g):
    """{(band, kind): [won, lost]} from past games given as (model's number, closing line, what happened)."""
    out = {}
    for mine, line, final in L:
        if None in (mine, line, final) or mine == line or final == line or (mk == "spread" and line == 0):
            continue
        b = next((n for n, lo, hi in bands if lo <= near(abs(mine - line)) < hi), None)
        side = ("h" if mine > line else "a") if mk == "spread" else ("a" if mine > line else "h")
        out.setdefault((b, kind_of(mk, side, line)), [0, 0])[0 if (mine > line) == (final > line) else 1] += 1
    return out


def full_record(mk, nm, side, line, who, bands, b0, get):
    """Opens under a model's box: its record by distance, split by the kind of side it liked. Today's spot is outlined."""
    kinds = (("dog", "Underdogs"), ("fav", "Favorites")) if mk == "spread" else (("over", "Overs"), ("under", "Unders"))
    now_, rows, tot = kind_of(mk, side, line), "", {x: [0, 0] for x, _ in kinds}
    say = lambda b: b.replace("\u2013", "-").replace("-", " to ")

    def box(w, l, here=False):
        n = w + l
        good = n >= FEW and 100 * w / n >= 52.4
        return f"<span class='c {'w' if good else 'g'}{' now' if here else ''}'>{f'{100 * w / n:.0f}%' if n else chr(8211)}<small>{f'{w}-{l}' if n else 'none'}{', few' if 0 < n < FEW else ''}</small></span>"
    for b in bands:
        rows += f"<span class='l'><b>{say(b)} off</b></span>"
        for x, _ in kinds:
            w, l = get(b, x)
            tot[x][0] += w
            tot[x][1] += l
            rows += box(w, l, b == b0 and x == now_)
    rows += "<span class='l'><b>All distances</b></span>" + "".join(box(*tot[x]) for x, _ in kinds)
    w, l = get(b0, now_)
    return (f"<div class='mx' hidden><p><b>{E(nm)} on {E(who)}</b><br>The outlined box is the closest match to this game: {say(b0)} points off, on {dict(kinds)[now_].lower()}, {w}-{l}"
            + (f" ({100 * w / (w + l):.0f}%)" if w + l else "") + f". The number above counts both {kinds[0][1].lower()} and {kinds[1][1].lower()} at that distance.</p><div class='t'><span></span><b>{kinds[0][1]}</b><b>{kinds[1][1]}</b>{rows}</div></div>")


# ---- one bet type on a card
def cell(big="", small="", cls=""):
    return f"<span class='c {cls}'>{big}{f'<small>{small}</small>' if small else ''}</span>"


def kind(m):
    return " y" if m["yes"] else " s" if m.get("match") else ""


def btn(m):
    """'Total 145.5' or 'Spread 12.5', so the number shows without a tap."""
    x = re.search(r"([\d.]+)$", m.get("h") or "") if m["name"] in ("Spread", "Total") else None
    return f"{m['name']} {x[1]}" if x else m["name"]


def panel(i, on, m, ch):
    rows = ""
    if m["pa"] and m["ph"]:
        rows = "<span class='l'><b>Price</b></span>" + "".join(cell(f"{p:.2f}", f"needs {need(p):.0f}%") for p in (m["pa"], m["ph"]))
    rows += "".join(f"<span class='l'><b>{E(n)}</b>{E(sub)}</span>{a}{b}{''.join(x)}" for n, sub, a, b, *x in m["rows"])
    t = f"<div class='t'><span class='l'>{m['hd']}</span><b>{E(m['a'])}</b><b>{E(m['h'])}</b>{rows}</div>" if rows else ""
    till = f"<i>{E(m['till'])}</i>" if m.get("till") else ""
    return (f"<div class='pn' data-i='{i}'{'' if on else ' hidden'}><div class='v{kind(m)}'><b>{E(m['pick'])}</b>{E(m['why'])}{till}</div>{m.get('extra', '')}{t}{ch}{m.get('mv', '')}{m.get('tags', '')}</div>")


FROZEN = [None]                  # today's logged picks while started games are being drawn, otherwise None


def day_of(t):
    """The betting day: a game that runs past midnight still belongs to the night before."""
    return (t - timedelta(hours=5)).date()


def began(L, now, tip):
    """Games from today that have already started."""
    return sorted((x for x in L if tip(x) and tip(x) <= now and day_of(tip(x)) == day_of(now)), key=tip)


def started(x, P, sport, pick):
    """Cards for today's started games, drawn from what was saved before tip. Nothing here is logged or counted. pick gets the html out of cards()."""
    keep = {k: getattr(x, k) for k in ("up", "nfit", "reads") if hasattr(x, k)}
    log = {k: dict(v) for k, v in P.items()}
    FROZEN[0] = {k: v for k, v in log.items() if v["sport"] == sport} or {"": {"game": None}}
    try:
        x.up = x.began
        if "reads" in keep:
            x.reads = {}
        return pick(x.cards(log) if sport != "Tennis" else x.cards())
    except Exception as e:
        print(sport, "started games skipped:", repr(e)[:200])
        return []
    finally:
        FROZEN[0] = None
        for k, v in keep.items():
            setattr(x, k, v)


def started_html(L, inside=False):
    if not L:
        return ""
    head = "<h2>Started today</h2><p class='sub'>Frozen at the last update before start, so these are not live prices. Tap a bet box to open one.</p>"
    return f"<div class='sth'>{head}</div>{''.join(L)}" if inside else f"<div class='sec'>{head}</div><div class='list'>{''.join(L)}</div>"


TEST_MIN = 10                                       # finished bets before a TEST button says more than "too early"


def test_state(w, l, bar):
    """(short answer, sentence, css class) for a test's record on new games. bar = the win % its lowest price needs."""
    n = w + l
    if n < TEST_MIN:
        return "Too early to tell", f"{'No new game has' if not n else 'Only 1 new game has' if n == 1 else f'Only {n} new games have'} finished. We want at least {TEST_MIN} before reading anything into it.", "e"
    pct = 100 * w / n
    if pct >= bar:
        return "Winning so far", f"{w}-{l} on new games, better than the {bar:.0f}% it needs. {'Still a small sample.' if n < 50 else 'Still a test.'}", "w"
    if 2 * w >= n and bar < 60:
        return "About even so far", f"{w}-{l} on new games, short of the {bar:.0f}% it needs. I'd wait.", "e"
    return "Losing so far, skip it", f"{w}-{l} on new games, and it needs {bar:.0f}%. I'd skip it for now, whatever the past record says.", "l"


def test_tag(name, pick, price, past, new, rule, skip, know, floor=1.87):
    """One bet being tested, as a green TEST button at the very top of a card. It shows the bet and both records; tapping it says how to bet it. past = (won, lost), new = (won, lost)."""
    w, l = past[:2]
    pct, rec = f"{100 * w / max(w + l, 1):.0f}%", f"{new[0]}-{new[1]}"
    if price:
        third = f"<b>{need(price):.0f}%</b>needed<br>at {price:.2f}"
    else:
        third = f"<b>{need(floor):.0f}%</b>needed<br>at {floor:.2f}"
    low = f"<br>It's {price:.2f} now, which is too low. Wait for a better price or shop around." if price and round(price, 2) < floor else ""
    short, long_, c = test_state(*new, need(floor))
    return (f"<button type='button' class='tb' aria-expanded='false'><em>TEST</em><b><i>{E(name)}</i>{E(pick)}<u class='{c}'>{short}</u></b><span><strong>{pct} past</strong>{rec} so far</span></button>"
            f"<div class='tx' hidden><p class='st {c}'><b>{short}.</b> {long_}</p><p>{E(rule)}</p><div class='g3'><div class='y'><b>{pct}</b>{w}-{l}<br>past games</div><div><b>{rec}</b>test<br>so far</div><div>{third}</div></div>"
            f"<div class='go'><b>If you want to bet it</b>Take {E(pick)} at <strong>{floor:.2f} or better</strong>.<br>{E(skip)}{low}</div><p><b>Worth knowing:</b> {E(know)}</p></div>")


def join_tests(L):
    """[(bet type, pick, button)] as one block, with a plain note when two tests are the same bet or point to opposite sides."""
    by = {}
    for mk, pick, _ in L:
        by.setdefault(mk, []).append(pick)
    note = ""
    bad = [{"s": "spread", "t": "total", "m": "money line"}.get(k, k) for k, x in by.items() if len(set(x)) > 1]
    if bad:
        note = f"<p class='sub'><b>The {' and '.join(bad)} tests disagree.</b> They take opposite sides, so skip {'that bet' if len(bad) == 1 else 'those bets'}.</p>"
    elif any(len(x) > 1 for x in by.values()):
        note = "<p class='sub'><b>Same bet more than once.</b> Count it as one bet, not two.</p>"
    odd = {k for k, x in by.items() if len(set(x)) > 1}
    return "".join(re.sub(r"<u class='.'>[^<]*</u>", "<u class='l'>Tests disagree, skip it</u>", h, count=1) if mk in odd else h for mk, _, h in L) + note


# ---- rank, record and recent form on every card. FORM: {card id: (road team's summary, home team's, neutral floor, sport)}. Context only: it never makes a pick.
FORM = {}
FORM_FOOT = {"NHL": "# is place in the whole league, by share of points won. Records are wins, losses and overtime losses.", "NBA": "# is place in the whole league, by win %.",
             "NCAAB": "# is our model's rank among all Division I teams.", "NCAAW": "# is our model's rank among all Division I teams. Covered and Over count only games that had a sportsbook line."}


def form_line(s):
    """'#8 \u00b7 21-10-9 \u00b7 last 10 6-3-1' for the title, or nothing."""
    return f" <small>{f'<b>#{s[chr(114)]}</b> \u00b7 ' if s.get('r') else ''}{s['w']}</small>{f'<i>Last 10: {s[chr(108) + chr(49) + chr(48)]}</i>' if s.get('l10') else ''}" if s else ""


def form_title(gid, title):
    """The two teams on their own lines with rank and record, or the plain title when we have neither."""
    f, m = FORM.get(gid), re.match(r"(.+?) (@|vs) (.+)$", title)
    if not f or not m or not (f[0] or f[1]):
        return f"<h3>{E(title)}</h3>"
    return f"<h3 class='tm'><span>{E(m[1])}{form_line(f[0])}</span><span>{m[2]} {E(m[3])}{form_line(f[1])}</span></h3>"


def form_box(gid, title):
    f, m = FORM.get(gid), re.match(r"(.+?) (@|vs) (.+)$", title)
    if not f or not m or not (f[0] and f[1]):
        return ""
    a, h, neutral, sport = f
    c = lambda x, sub="": cell(x or chr(8211), sub if x else "", "g")
    rows = [("Last 5", c(a["l5"]), c(h["l5"])), ("Last 10", c(a["l10"]), c(h["l10"]))]
    if not neutral:
        rows.append(("Where they play this game", c(a["a"], "on the road"), c(h["h"], "at home")))
    for k, n in (("c", "Covered, last 10"), ("o", "Over, last 10")):
        if a.get(k) or h.get(k):
            rows.append((n, c(a.get(k)), c(h.get(k))))
    return (f"<details><summary>Recent form</summary><div class='t' style='margin-top:10px'><span></span><b>{E(m[1])}</b><b>{E(m[3])}</b>" + "".join(f"<span class='l'><b>{n}</b></span>{x}{y}" for n, x, y in rows)
            + f"</div><p class='sub' style='margin-top:8px'>{FORM_FOOT[sport]} For context only{'.' if sport == 'NCAAW' else ': in past games, hot and cold streaks didn&#39;t help pick winners.'}</p></details>")


def form_find(sport, x):
    """{card id: teams} for one sport's games, upcoming and started. Started games use what was known that morning. x = that sport's page object."""
    try:
        import teamform as tf
        now = x.now
        today, out = now.strftime("%Y-%m-%d"), {}
        up, began_ = list(x.up), list(getattr(x, "began", []))
        if sport == "NHL":
            A, B = tf.nhl(), tf.nhl(today) if began_ else {}
            for L, S in ((up, A), (began_, B)):
                out.update({g["game"]: (S.get(g["away_code"]), S.get(g["home_code"]), False, sport) for g in L})
        elif sport == "NBA":
            T = nba.read("nba_season_teams.csv")
            ids = lambda n: next((t["id"] for t in T if t["name"].endswith(" " + n)), None)
            A, B = tf.nba(), tf.nba(today) if began_ else {}
            for L, S in ((up, A), (began_, B)):
                out.update({g["game"]: (S.get(ids(g["away"])), S.get(ids(g["home"])), False, sport) for g in L})
        elif sport == "NCAAB":
            import ncaab_model as nm
            N = nm.Names(nba.read("season_teams.csv"))
            A = tf.men(today)
            B = {t: dict(s, r=A.get(t, {}).get("r")) for t, s in tf.summary(tf.season_rows("season_games.csv"), today).items()} if began_ else {}
            for L, S in ((up, A), (began_, B)):
                for slug, _ in L:
                    a, h = x.teams[slug]
                    out[x.sy.gid(f"{a} @ {h}")] = (S.get(N.id(a)), S.get(N.id(h)), (x.books.get(slug) or {}).get("neutral") == "1", sport)
        else:
            F = __import__("json").load(open("wbb_state.json")).get("form") or {}
            A = F.get("now") or {}
            B = {**A, **(F.get("before") or {})}
            for L, S in ((up, A), (began_, B)):
                out.update({f"g{r['event_id']}": (S.get(r["away_id"]), S.get(r["home_id"]), r["neutral"] == "1", sport) for r in L})
        return out
    except Exception as e:                                                     # never stops the page
        print(sport, "rank and form skipped:", repr(e)[:160])
        return {}


def form_short(gid):
    """[[rank, record, last 10], the same for the home team] for the private page."""
    f = FORM.get(gid)
    return [[s.get("r"), s["w"], s["l10"]] if s else None for s in f[:2]] if f and (f[0] or f[1]) else None


def card(gid, title, when, M, after="", marks="", keys=None, day="", cols=0, tests=""):
    """M = [(market, chart html)]. Opens on the first pick, or on the first bet type. With keys (long college lists), a card with no pick starts folded."""
    if FROZEN[0]:                                             # a game that has started: folded, out of the picks filters, and worded in the past
        keys, day, when = ["all", "started"], 0, "Started " + when.split(" ", 1)[1]
        M = [({**m, "pick": re.sub("^Take ", "Our pick: ", m["pick"]), "st": {"Take": "Pick", "Take, weaker": "Weaker pick"}.get(m["st"], m["st"])}, c) for m, c in M]
        L = [p for p in FROZEN[0].values() if p["game"] == title]
        marks += "".join(f"<p class='sub' style='margin-top:-6px'><b>Logged pick:</b> {E(p['pick'])} at {E(p['price'])}</p>" for p in L)
    if tests and not FROZEN[0]:
        marks = f"<div class='ts'>{tests}</div>" + marks
    after = form_box(gid, title) + after
    fold = keys is not None and (bool(FROZEN[0]) or not any(m["yes"] for m, _ in M))
    data = "" if keys is None else f" data-n='{E(title.lower())}' data-k='{' '.join(keys)}' data-day='{day}'" + (" data-fold='1'" if fold else "")
    on = next((i for i, (m, _) in enumerate(M) if m["yes"]), next((i for i, (m, _) in enumerate(M) if m.get("match")), 0))
    b = "".join(f"<button type='button' data-i='{i}' class='{kind(m).strip()}{' on' if i == on and not fold else ''}' aria-pressed='{'true' if i == on and not fold else 'false'}'{" style='grid-column:1/-1'" if m.get("wide") else ""}><b>{btn(m)}</b>{m['st']}</button>" for i, (m, _) in enumerate(M))
    return (f"<article class='card{' min' if fold else ''}' id='{E(gid)}'{data}><div class='hd{' two' if gid in FORM else ''}'>{form_title(gid, title)}<span>{when}</span></div>{marks}<div class='mk' style='grid-template-columns:repeat({cols or len(M)},minmax(0,1fr))'>{b}</div>"
            + "".join(panel(i, i == on, m, ch) for i, (m, ch) in enumerate(M)) + (f"<div class='more'>{after}</div>" if fold else after) + "</article>")


def no_splits(M):
    """Where a chart would go: say that bets and money aren't posted, and which tabs do have them."""
    T = ("Spread", "Total", "Money line")
    have = [t for t, (_, ch) in zip(T, M) if "% of money" in ch]
    out = []
    for t, (m, ch) in zip(T, M):
        if not ch:
            ch = (f"<div class='ch'><b style='display:block;font-size:15px'>No {t.lower()} bets or money</b>ScoresAndOdds {'didn' if FROZEN[0] else 'hasn'}\u2019t post{'' if FROZEN[0] else 'ed'} "
                  + (f"{t.lower()} bets or money for this game. See the {' and '.join(have)} tab{'s' if len(have) > 1 else ''}.</div>" if have else f"any bets or money for this game{'' if FROZEN[0] else ' yet'}.</div>"))
        out.append((m, ch))
    return out


def with_moves(M, html_):
    """Put the line movement table under the graph of every bet type that shows a number."""
    return [({**m, "mv": html_} if m.get("name") != "1st period" else m, ch) for m, ch in M]


# ---- NBA
# NBA win chance: 10% our number, 90% the money line with the book's cut taken out. Set 2026-12-31 on 1,012 past games, each one scored with only earlier games:
# log loss .578 for ours alone, .562 for the mix and .562 for the line alone. Fitted weights ran from 0 to 12% once 400 games were in.
NBA_MIX = 0.10


class Nba:
    def __init__(self, now):
        self.now, S = now, nba.all_rows()
        self.games = nba.read(nba.GAMES)
        self.done = {s["id"]: s for s in S}
        back = {r["event_id"]: r for r in nba.read(nba.BACK)}
        games = self.games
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
        bpi = [(num(g["bpi_hm"]), num(g.get("bpi_tot")), self.done[g["event_id"]]) for g in games if g.get("event_id") in self.done and num(g.get("bpi_hm")) is not None]
        self.dist = {(k, "spread"): by_distance("spread", [(h, s["cs"], s["hs"] - s["as"]) for h, _, s in L if s["cs"] is not None and s["ct"] is not None], nba.BANDS) for k, L in (("our", past), ("bpi", bpi))}
        self.dist.update({(k, "total"): by_distance("total", [(t, s["ct"], s["hs"] + s["as"]) for _, t, s in L if s["cs"] is not None and s["ct"] is not None], nba.BANDS) for k, L in (("our", past), ("bpi", bpi))})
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
        self.began = began(games, now, lambda g: nba.parse_time(g.get("tip_et")))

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

    def early(self):
        """Early totals: what qualifies now, how the totals have moved, and the record."""
        B, now, name = nba_early_bets(self.games, self.done), self.now, lambda s, x: f"{'Over' if s == 'a' else 'Under'} {x:g}"
        left, rows = lambda g: (nba.parse_time(g["tip_et"]) - now).total_seconds(), ""
        live = [(g, x) for g in self.up if left(g) > nba.EARLY_HOURS * 3600 for x in [nba.early_total(g)] if x]
        for g, (side, line, p, mine) in sorted(live, key=lambda z: -abs(z[1][3] - z[1][1])):
            worst = f"up to {math.floor((mine - nba.EARLY_GAP) * 2) / 2:g}" if side == "a" else f"down to {math.ceil((mine + nba.EARLY_GAP) * 2) / 2:g}"
            rows += (f"<a class='row' href='#{E(g['game'])}'><span><b>{name(side, line)}</b><span>{E(g['away'])} @ {E(g['home'])} \u00b7 {nba.t12(nba.parse_time(g['tip_et']))}</span><span>We say {mine:.1f}</span></span>"
                     f"<em>{p:.2f}<span style='display:block;font-weight:400;font-size:13px'>take {worst}</span></em></a>")
        o = ("<section class='card' style='gap:10px'><h2>Early totals</h2><p class='sub'>More than 12 hours before tip, and our number is 4+ points off the total. In testing, not picks.</p>"
             + (f"<div>{rows}</div>" if rows else "<p>Nothing qualifies right now. Totals usually post the evening before.</p>"))
        say, rows = {1: ("ok", "Our way"), -1: ("no", "Against us"), 0: ("", "Same")}, ""
        for b in (b for b in B if b["g"] in self.up and b["cur"] is not None):
            rows += f"<div class='row lg'><span><b>{name(b['side'], b['line'])}</b><span>{E(b['g']['away'])} @ {E(b['g']['home'])}</span><span>{b['line']:g} \u2192 {b['cur']:g}</span></span><em class='{say[b['move']][0]}'>{say[b['move']][1]}</em></div>"
        if rows:
            o += f"<details><summary>Did the total move our way?</summary><p class='sub' style='margin:10px 0'>The first total that qualified, and the total now.</p><div>{rows}</div></details>"
        a = early_stat(B)
        if a["n"]:
            o += (f"<div class='t q4'><span class='l'>Since December 30</span><b>Our way / against</b><b>Record</b><b>Units</b><span class='l'><b>Early totals</b></span>{cell(f'{a["for"]}-{a["against"]}', '', 'g')}{cell(f'{a["w"]}-{a["n"] - a["w"]}', '', 'g')}"
                  f"{cell(f'{a["u"] if abs(a["u"]) >= 0.05 else 0:+.1f}', '', 'g')}</div>")
        return f"<style>{RESULTS_CSS}</style><div class='list' style='margin-top:12px'>{o}<p class='sub'>At past opening totals this went 236-190 (55%), which could still be luck. The total moved our way 244 times and against us 135.</p></section></div>"

    def early_note(self, g):
        b = next(iter(nba_early_bets([g], {})), None)
        if FROZEN[0] or not b or b["move"] <= 0:
            return ""
        return f"<div class='v ov'><b>Early total is gone</b>We liked {'Over' if b['side'] == 'a' else 'Under'} {b['line']:g} when the total was fresh. It's {b['cur']:g} now, and our total hasn't beaten late numbers.</div>"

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
            sub += likes(label(side), mine - line)
            w, l = split(rc[0]) if rc else (0, 0)
            ok = clears(w, l, pa if side == "a" else ph)
            x = cell(f"{100 * w / (w + l):.0f}%", rc[0], "w" if ok else "g") if w + l >= FEW else cell(rc[0] if rc else "This side", "too few" if rc else "no record", "g")
            x, D = tappable(x), self.dist[(k, mk)]
            b0 = next(n for n, lo, hi in nba.BANDS if lo <= round(abs(mine - line), 1) < hi)
            rows.append((nm, sub, x if side == "a" else cell(), x if side == "h" else cell(), full_record(mk, nm, side, line, label(side), [n for n, _, _ in nba.BANDS], b0, lambda b, y: D.get((b, y), (0, 0)))))
            S[k] = (side, w, l, mine)
        m = {"name": name, "a": label("a"), "h": label("h"), "pa": pa, "ph": ph, "rows": rows, "hd": "Side it likes, and its past win %" if line is not None else "Projections", "yes": False}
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
        ours, fair = (100 * (1 - x), 100 * x), [100 * v for v in fairprice.pulled(1 - x, pa, ph, NBA_MIX)]
        up = (fair[0] - need(pa), fair[1] - need(ph))
        m["rows"] = [("Fair chance", "90% line, 10% our model", *(cell(f"{v:.0f}%", f"fair price {100 / v:.2f}", "w" if d >= CUSHION else "g") for v, d in zip(fair, up))),
                     ("Our model alone", "Not used for bets", *(cell(f"<span style='font-weight:400;color:#4a5750'>{v:.0f}%</span>", "", "g") for v in ours))]
        gap = abs(ours[0] - 100 * fairprice.market(pa, ph))
        say = "Neither price beats the fair chance." if max(up) < CUSHION else f"{A if up[0] >= up[1] else H} is {max(up):.0f} points better than the price needs, but this number hasn't earned a pick."
        if gap >= 10:
            say += " Our model alone is far from the line here. In 237 past games like that, the line was much closer."
        return {**m, "why": say}

    def moved(self, g):
        rows = self.by.get(g["game"], [])
        s0, t0, a0, h0 = firsts(rows, "spread", "total", "ml_a", "ml_h")
        pick = lambda o, f: (num(g.get(o)), "Open") if num(g.get(o)) is not None else (num(f), "First seen")
        (s, sl), (t, tl) = pick("open_spread", s0), pick("open_total", t0)
        return moves(g["away"], g["home"], (s, num(g.get("spread")), sl), (t, num(g.get("total")), tl), (dec(a0), dec(h0), dec(g.get("ml_a")), dec(g.get("ml_h"))),
                     ju=[juice_row("NBA", g["game"], k, num(g.get(k)), g["away"], g["home"]) for k in ("spread", "total")])

    def fast_box(self, g, rows, mk, side, rec):
        T = [(nba.when(r["ts"]), num(r[mk])) for r in rows if num(r[mk]) is not None]
        (t1, a), (t2, b) = max((((x, y) for i, x in enumerate(T) for y in T[i + 1:] if y[0] - x[0] <= timedelta(minutes=60))), key=lambda z: abs(z[1][1] - z[0][1]))
        op = num(g.get("open_" + mk))
        who = nba.tag_side(g, mk, side)
        k, say = fast_words(mk == "total", side == "a", op if op is not None else T[0][1], a, b, T[-1][1], nba.t12(t2), who, op is not None)
        w, l = rec
        return f"<span><b>{k}: {E(who)}</b><br>{say}<br><b>{f'Record of all fast moves {w}-{l} ({100 * w / (w + l):.0f}%)' if w + l else 'No past record yet'}</b>{'. Too few games to split it.' if w + l else ''}</span>"

    def markets(self, g, P):
        rows, A, H, ls = self.by.get(g["game"], []), g["away"], g["home"], g.get("last_seen")
        T = {"spread": "", "total": ""}
        for mk, code, side in nba.tags_for(g, rows):
            x = self.tags.get((mk, code))
            v = num(g.get(mk))
            if code == "fast":
                try:
                    T[mk] += self.fast_box(g, rows, mk, side, split(x[0]) if x else (0, 0))
                    continue
                except Exception as e:                                                             # the plain tag shows instead
                    print("fast move words skipped:", repr(e)[:120])
            who = nba.tag_side(g, mk, side) + ("" if v is None else f" {v:g}" if mk == "total" else f" {nba.sgn(v if side == 'a' else -v)}")
            T[mk] += tag(f"{nba.TAGS[code][1]}: {who}", split(x[0]) if x else None, code)
        T = {k: f"<div class='tg'>{v}</div>" if v else "" for k, v in T.items()}
        return [({**self.lines(g, "spread", P), "tags": T["spread"]}, chart(rows, "spread", "sb", "sm", A, H, "spread", ls, juice=JU.get(("NBA", g["game"], "spread")))), ({**(m := self.lines(g, "total", P)), "tags": T["total"], "extra": m.get("extra", "") + self.early_note(g)}, chart(rows, "total", "tb", "tm", "Over", "Under", "total", ls, juice=JU.get(("NBA", g["game"], "total")))),
                (self.money(g), chart(rows, "ml_a", "mb", "mm", A, H, "price", ls))]

    def after(self, g):
        d = ""
        for nm, k, c in ((g["away"], "inj_a", "inj_sa"), (g["home"], "inj_h", "inj_sh")):
            src = "" if (g.get(c) or "").startswith("NBA") else " NBA report not filed yet."
            d += f"<p><b>{E(nm)}:</b> {E(g.get(k) or 'no one listed')}.{src}</p>"
        for ts, x in ((x["ts"], x) for x in nba.game_news(g, self.injlog, self.ppg)[-4:]):
            d += f"<p><b>{nba.t12(nba.when(ts))}:</b> {E(nba.news_text(x, self.ppg))}</p>"
        return f"<details><summary>Injuries and details</summary>{d}<p><a href='../nba.html#{E(g['game'])}'>Full card on the old page</a></p></details>"

    def cards(self, P):
        """[(game, has a pick, html)] for games with a spread or total, and the games still without one."""
        full, wait = [], []
        for g in self.up:
            if num(g.get("spread")) is None and num(g.get("total")) is None:
                wait.append(g)
                continue
            M = self.markets(g, P)
            full.append((g, sum(m["yes"] for m, _ in M), card(g["game"], f"{g['away']} @ {g['home']}", nba.t12(nba.parse_time(g["tip_et"])), with_moves(M, self.moved(g)), self.after(g))))
        return full, wait


# ---- NHL
# Past records of the six systems, Oct 2025 to Dec 25 2026, at prices saved before puck drop: DraftKings (github.com/justinjjlee/NHL-Analytics, MIT),
# with Polymarket closes filling in for the winner. Games we graded live are left out here and added separately.
# (name, last season, this season, win % its prices needed, units, rule, {puck line: (won, lost, needed)})
NHL_SYS = {
    "S1": ("Carolina to 2.00", (47, 24), (27, 8), 65, 7.3, "Carolina to win, home or road, at 1.01 to 2.00.", None),
    "S2": ("Carolina road -1.5", (13, 17), (3, 7), 40, -0.1, "Carolina favored on the road, puck line -1.5.", {-1.5: (16, 24, 40)}),
    "S3": ("Montreal 2.00+", (18, 8), (6, 5), 44, 18.8, "Montreal to win, home or road, at 2.00 or higher.", None),
    "S4": ("Buffalo road \u00b11.5", (23, 13), (4, 5), 54, 7.7, "Buffalo on the road, main puck line. At +1.5 it is 17-10 and down 1.5 units, at -1.5 it is 10-8 and up 9.2.", {1.5: (17, 10, 66), -1.5: (10, 8, 36)}),
    "S5": ("Edmonton road \u00b11.5", (20, 18), (5, 2), 46, 9.7, "Edmonton on the road, main puck line. At +1.5 it is 11-2 and up 3.1 units, at -1.5 it is 14-18 and up 6.6.", {1.5: (11, 2, 69), -1.5: (14, 18, 37)}),
    "S6": ("Against Vancouver", (32, 8), (15, 3), 61, 20.4, "The road team to win at Vancouver, any price.", None)}


GAPS = (("Under 2 points", 238, 297, -55.9), ("2 to 5 points", 206, 234, -5.1), ("5 to 10 points", 123, 150, 4.0), ("10+ points", 17, 27, -6.1))


def pc(w, l):
    return f"{100 * w / (w + l):.0f}%<small>{w}-{l}</small>" if w + l else "\u2013"


NHL_TAGS = {
    "flip": ("Favorite flip", "This team went from underdog to favorite since we first saw a price."),
    "reverse": ("Reverse move", "The price moved toward this side even though the other side had 60%+ of the money."),
    "crowd": ("Moved with the crowd", "The price moved toward this side, which also had 60%+ of the money."),
    "gap": ("Money outweighs bets", "This side has a bigger share of the money than of the bets, by 10+ points. Its bets are larger on average."),
    "fast": ("Fast move", "The price jumped toward this side within an hour, by 3+ points of win chance or half a goal on the total."),
    "swing": ("Money swing, price flat", "This side's share of the money jumped 20+ points while the price barely moved.")}
NHL_COLS = {"ml": ("ml_a", "ml_h", "mb", "mm"), "to": ("over_px", "under_px", "tb", "tm"), "pl": ("spread_apx", "spread_hpx", "sb", "sm")}


# First period over 0.5: the scoring formula runs a little high for high-scoring games, so its chance is pulled back.
#   Fitted 2026-12-31 on 1,457 games, each season scored by numbers fitted on the other one. "Take" price: breaks even with CUSHION points to spare.
P05_A, P05_B, P05_START = 0.3768, 0.7543, "2026-12-31"


def one_goal(lam):
    """Chance of at least one first period goal, from the goals we expect."""
    p = 1 - math.exp(-lam)
    return 1 / (1 + math.exp(-(P05_A + P05_B * math.log(p / (1 - p)))))


def take_at(p):
    return math.ceil(100 / (p - CUSHION / 100) - 1e-9) / 100


def nhl_tags(g, rows, mk):
    """[(tag, side, what happened)] for one bet type. A move is 2+ points of win chance with the sportsbook's cut taken out, or half a goal on the total."""
    pa, ph, cb, cm = NHL_COLS[mk]
    if mk == "pl":                                             # one puck line only, so prices compare
        rows = [r for r in rows if num(r.get("spread")) == num(g.get("spread"))]
    P = []
    for r in rows:
        a, h = dec(r.get(pa)), dec(r.get(ph))
        if a and h and (mk != "to" or num(r.get("total")) is not None):
            P.append((datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET), 100 * h / (a + h), num(r.get("total")), a, h))
    if not P:
        return []
    f, l, out = P[0], P[-1], []

    def shift(x, y):
        """How far it went toward side a, in points of win chance. Half a goal counts as 5."""
        return (y[2] - x[2]) * 10 if mk == "to" and x[2] != y[2] else y[1] - x[1]
    d = shift(f, l)
    up = d > 0
    words = f"{f[2]:g} to {l[2]:g}" if mk == "to" and f[2] != l[2] else f"{(f[3] if up else f[4]):.2f} to {(l[3] if up else l[4]):.2f}"
    last = nhl.last_pcts(rows)
    b, m = last[cb], last[cm]
    if mk == "ml" and (f[1] - 50) * (l[1] - 50) < 0:
        out.append(("flip", "a" if l[1] > 50 else "b", words))
    if abs(d) >= 2 and m is not None:
        mine = m if up else 100 - m
        if 100 - mine >= 60 or mine >= 60:
            out.append(("crowd" if mine >= 60 else "reverse", "a" if up else "b", f"{words}, {mine:.0f}% of money"))
    if b is not None and m is not None and abs(m - b) >= 10:
        a = m > b
        out.append(("gap", "a" if a else "b", f"{m if a else 100 - m:.0f}% of money, {b if a else 100 - b:.0f}% of bets"))
    J = [(shift(x, y), y[0], x, y) for x, y in zip(P, P[1:]) if (y[0] - x[0]).total_seconds() <= 4000]
    j = max(J, key=lambda x: abs(x[0]), default=(0, None))
    if abs(j[0]) >= 3:
        x, y, i = j[2], j[3], 3 if j[0] > 0 else 4                         # i: the price of the side it jumped toward
        k = fast_kind(0, shift(f, x), shift(f, x) + j[0], d)
        num_, px = lambda u, v: mk == "to" and u[2] != v[2], lambda u: f"{u[i]:.2f}"
        say = (f"The total {'jumped' if y[2] > x[2] else 'fell'} from {x[2]:g} to {y[2]:g}" if num_(x, y) else f"This side's price went from {px(x)} to {px(y)}") + f" at {nba.t12(j[1])}. "
        say += f"The total was first seen at {f[2]:g} and it's {l[2]:g} now" if num_(f, l) else (f"This side was first seen at {px(f)} and it's {px(l)} now" + (f", both at {l[2]:g}" if num_(x, y) else ""))
        say += "." if k == "Fast move" else ", so this isn't a fresh push to this side."
        out.append(("fast", "a" if j[0] > 0 else "b", (k, say)))
    M = [num(r[cm]) for r in rows if r.get(cm) not in (None, "")]
    if len(M) > 1 and abs(M[-1] - M[0]) >= 20 and abs(d) < 2:
        a = M[-1] > M[0]
        out.append(("swing", "a" if a else "b", f"{M[0] if a else 100 - M[0]:.0f}% to {M[-1] if a else 100 - M[-1]:.0f}% of money"))
    return out


# Regulation test: NHL Daily Analytics' gate-cleared team to win in regulation, at the real price saved before the start. Rules fixed on 2026-12-30, before any game counted.
#   Counts games from GATE_START with a real regulation price, the first GATE_N finished, one decision. Passed: win % above what the prices needed by at least TEST_Z standard errors.
#   Turned down: at or below what they needed. Between is "Not proven". Past games: Oct 1 to Dec 28, 2026. 55 of the 124 had a real price, the rest were estimated from the money line.
GATE_START, GATE_N, GATE_PAST = "2026-12-30", 100, (81, 43)
# "Both models like the same winner" by 1+ point: won, lost, units through Dec 28, 2026 at DraftKings money lines. New games are added from our own file.
BOTH_PAST, BOTH_FROM = (71, 124, -30.9), "2026-12-29"


def gate_test(games):
    L = []
    for g in sorted(games.values(), key=lambda g: g.get("tip_et", "")):
        if g["date"] >= GATE_START and g.get("nda_gate") == "1" and g.get("nda_pick") in ("a", "b"):
            x, p = nhl.reg_result(g, g["nda_pick"]), dec(g.get("reg_pa" if g["nda_pick"] == "a" else "reg_ph"))
            if x is not None and p:
                L.append((x, p))
    L = L[:GATE_N]
    n, w = len(L), sum(x for x, _ in L)
    out = {"n": n, "w": w, "u": sum(p - 1 if x else -1 for x, p in L), "need": sum(need(p) for _, p in L) / n if n else 55.0}
    if n == GATE_N:
        q, up = w / n, 100 * w / n - out["need"]
        out["verdict"] = "Turned down" if up <= 0 else "Passed" if up >= TEST_Z * 100 * (q * (1 - q) / n) ** 0.5 else "Not proven"
    return out


# Over 6.5 when it's juiced: the total is 6.5 and the over has the lower price (1+ point past even, margin taken out), bet the over. Rules fixed on 2026-12-31.
#   New games from OVER_START at the last total and price saved before the start, one decision at OVER_N bets. OVER_PAST: (record, units) on 1,457 games from October 2025 to December 2026.
OVER_START, OVER_N, OVER_PAST = "2027-01-01", 150, {"all": (108, 65, 20.8), "2025": (70, 40, 15.9), "2026": (38, 25, 4.9)}
STRONG, STRONG_N, STRONG_PAST = 61, 100, (48, 4)             # "Strong over 1.5": our chance of 2+ first period goals, rounded, and how over 0.5 did in past games like that


def over_fit(g):
    """The over's price when this game fits the test, otherwise None."""
    o, u = dec(g.get("over_px")), dec(g.get("under_px"))
    return o if num(g.get("total")) == 6.5 and o and u and g["date"] >= OVER_START and juiced(o, u)[0] == "a" else None


def over_test(games):
    L = []
    for g in sorted(games.values(), key=lambda g: (g.get("tip_et", ""), g["game"])):
        a, h, o = num(g.get("away_final")), num(g.get("home_final")), over_fit(g)
        if o and a is not None and h is not None:
            L.append(o - 1 if a + h > 6.5 else -1)
    L = L[:OVER_N]
    out = {"n": len(L), "w": sum(x > 0 for x in L), "u": sum(L)}
    if len(L) == OVER_N:
        m = sum(L) / OVER_N
        se = (sum((x - m) ** 2 for x in L) / (OVER_N - 1) / OVER_N) ** 0.5
        out["verdict"] = "Turned down" if m <= 0 else "Passed" if m >= TEST_Z * se else "Not proven"
    return out


def both_record(games, P):
    """How it has gone when both models beat the winner price on the same team by our usual margin."""
    w, l, u = BOTH_PAST
    for g in games.values():
        t, v, a, h = num(g.get("nda_ph")), nhl.model_view(g, P), dec(g.get("ml_a")), dec(g.get("ml_h"))
        if g["date"] < BOTH_FROM or t is None or not v or not a or not h or nhl.outcome(g, "ml", "a") is None:
            continue
        for side, ours, theirs, p in (("a", v["ml"][0], 1 - t, a), ("b", v["ml"][1], t, h)):
            if min(ours, theirs) * 100 - need(p) >= CUSHION:
                x = nhl.outcome(g, "ml", side)
                w, l, u = w + x, l + 1 - x, u + (p - 1 if x else -1)
    return w, l, u


# Early lines test. nhl_tracker.py saves each bet the first time it qualifies. The first EARLY_N finished bets, graded at the early price, one decision:
#   Passed: units per bet at least TEST_Z standard errors above zero. Turned down: no profit. Between is "Not proven". Line moves are shown but don't decide it.
EARLY_TOP = 3                                       # the list shows gaps this big first. Chosen Jan 1, 2027 after looking at two past seasons, so the site tracks it from here; the test still counts every bet
EARLY_LOOK, EARLY_MOVE = 50, 0.6                    # the card says small bets are OK at 50 finished bets if it's up money and 6 in 10 price moves went our way. Set Jan 1, 2027
EARLY_N, NHL_BETS = 300, (("ml", "Winner"), ("to", "Total"), ("pl", "Puck line"))


def early_bets(games):
    """Every saved early bet, oldest first, with the last price before the start and the result."""
    out = []
    for g in games.values():
        for mk, _ in NHL_BETS:
            v = (g.get(f"e_{mk}") or "").split("|")
            if len(v) != 5:
                continue
            side, line, p, me, at = v
            then = {**g, **({"total": line} if mk == "to" else {"spread": line} if mk == "pl" else {})}
            c, cur, move = nhl.price_of(g, mk, side), {"to": g.get("total"), "pl": g.get("spread")}.get(mk, ""), 0
            if mk != "ml" and None not in (num(line), num(cur)) and num(line) != num(cur):
                d = num(cur) - num(line)                                                    # over wants the total to rise; the road team wants its spread to fall
                move = 1 if (d > 0) == ((side == "a") == (mk == "to")) else -1
            elif c:
                d = 1 / c - 1 / num(p)
                move = 1 if d >= 0.005 else -1 if d <= -0.005 else 0
            out.append({"g": g, "mk": mk, "side": side, "line": line, "p": num(p), "me": num(me), "at": at, "now": c, "cur": cur, "move": move, "won": nhl.outcome(then, mk, side)})
    return sorted(out, key=lambda b: (b["at"], b["g"]["tip_et"], b["g"]["game"], b["mk"]))


def early_stat(L):
    L = [b for b in L if b["won"] is not None]
    w, u = sum(b["won"] for b in L), [b["p"] - 1 if b["won"] else -1 for b in L]
    return {"n": len(L), "w": int(w), "u": sum(u), "units": u, "for": sum(b["move"] > 0 for b in L), "against": sum(b["move"] < 0 for b in L)}


def early_answer(r):
    """(color, answer, why) for 'Should I bet these?', from the early lines record. An early go-ahead at EARLY_LOOK finished bets; the real decision comes at EARLY_N."""
    n, moved = r["n"], r["for"] + r["against"]
    if "verdict" in r:
        return {"Passed": ("#dcf59f", "Yes, the test passed.", f"All {n} bets are in, and it made more than luck would likely explain."),
                "Not proven": ("#fbefd9", "Only small ones.", f"All {n} bets are in. It made a little, but that could be luck."),
                "Turned down": ("#f6dcd2", "No, the test failed.", f"All {n} bets are in, and it lost money.")}[r["verdict"]]
    if n < EARLY_LOOK:
        return "#fbefd9", "Not yet.", f"{'None have' if not n else 'Only 1 has' if n == 1 else f'Only {n} have'} finished. We want {EARLY_LOOK} before small bets make sense."
    good = moved and r["for"] >= EARLY_MOVE * moved
    if r["u"] > 0 and good:
        return "#dcf59f", "Small bets are OK.", f"It's making money and the market agrees with us. The final answer comes at {EARLY_N} bets."
    return "#f6dcd2", "No.", ("It's losing money and the market isn't agreeing with us." if r["u"] <= 0 and not good else "The market agrees with us, but it's losing money so far." if good else "It's making money, but the market isn't agreeing with us, so that could be luck.")


def early_test(games):
    r = early_stat([b for b in early_bets(games) if b["won"] is not None][:EARLY_N])
    if r["n"] == EARLY_N:
        m = r["u"] / EARLY_N
        se = (sum((x - m) ** 2 for x in r["units"]) / (EARLY_N - 1) / EARLY_N) ** 0.5
        r["verdict"] = "Turned down" if m <= 0 else "Passed" if m >= TEST_Z * se else "Not proven"
    return r


# NBA early totals test. nba_tracker.py saves each bet the first time it qualifies. The first ETOT_N finished bets, graded at that total and price, one decision, same pass rule as the NHL test.
ETOT_N = 200


def nba_early_bets(games, done):
    """Every saved early total, oldest first, with the total now (or at tip) and the result."""
    out = []
    for g in games:
        v = (g.get("e_to") or "").split("|")
        if len(v) != 5:
            continue
        line, cur, s = num(v[1]), num(g.get("total")), done.get(g.get("event_id"))
        d = 0 if cur is None else (cur - line) * (1 if v[0] == "a" else -1)
        x = None if not s else (s["as"] + s["hs"] - line) * (1 if v[0] == "a" else -1)
        out.append({"g": g, "side": v[0], "line": line, "p": num(v[2]), "me": num(v[3]), "at": v[4], "cur": cur, "move": (d > 0) - (d < 0), "won": None if not x else int(x > 0)})
    return sorted(out, key=lambda b: (b["at"], b["g"]["tip_et"], b["g"]["game"]))


def decide_early(L, N):
    """The first N finished bets. Passed: units per bet at least TEST_Z standard errors above zero. Turned down: no profit."""
    r = early_stat([b for b in L if b["won"] is not None][:N])
    if r["n"] == N:
        m = r["u"] / N
        se = (sum((x - m) ** 2 for x in r["units"]) / (N - 1) / N) ** 0.5
        r["verdict"] = "Turned down" if m <= 0 else "Passed" if m >= TEST_Z * se else "Not proven"
    return r


def early_gate(G):
    """{game: 'a' or 'b'}: the same kind of gate from our own model, for one day's games. The day's biggest gaps between the teams, home ice taken out:
    within 70% of the biggest, at least 0.387, and at most 40% of the games. It agreed with theirs on 73 of its 127 games this season."""
    import math
    X = []
    for g in G:
        p = num(g.get("m_ph"))
        if p is not None and 0 < p < 1:
            z = math.log(p / (1 - p))
            X.append((abs(z - 0.147), g["game"], "b" if z > 0 else "a"))
    X.sort(reverse=True)
    return {k: s for d, k, s in X[:max(1, int(len(G) * 0.4))] if d >= max(0.7 * X[0][0], 0.387)}


class Nhl:
    def __init__(self, now):
        self.now, self.games, self.by = now, {g["game"]: g for g in nba.read(nhl.GAMES)}, {}
        for r in nba.read(nhl.LOG):
            self.by.setdefault(r["game"], []).append(r)
        self.P = nhl.nm.params()
        self.G = nhl.grade(self.games, self.by, self.P)
        self.inj, self.pl = nba.read(nhl.INJ), {r["key"]: r for r in nba.read(nhl.PLAYERS)}
        try:
            fp = nba.read("nhl_1p_preds.csv")
        except OSError:
            fp = []
        self.fp = {(r["date_et"], r["away"], r["home"]): r for r in fp if num(r["p_o15"]) is not None}
        self.fp_done = [(num(r["p_o15"]), num(r["total_1p"]) > 1.5) for r in fp if num(r["p_o15"]) is not None and num(r["total_1p"]) is not None]
        self.up = sorted((g for g in self.games.values() if nba.parse_time(g.get("tip_et")) and nba.parse_time(g["tip_et"]) > now), key=lambda g: g["tip_et"])
        self.began = began(self.games.values(), now, lambda g: nba.parse_time(g.get("tip_et")))

    def tag_records(self):
        """{(bet type, tag): [won, lost, units, win % the prices needed, added up]} from finished games, at the last price before puck drop."""
        if not hasattr(self, "_tr"):
            self._tr = {}
            for g in self.games.values():
                for mk in NHL_COLS:
                    for code, side, _ in nhl_tags(g, self.by.get(g["game"], []), mk) if g.get("away_final") not in (None, "") else []:
                        x, p = nhl.outcome(g, mk, side), nhl.price_of(g, mk, side)
                        if x is None or not p:
                            continue
                        t = self._tr.setdefault((mk, code), [0, 0, 0.0, 0.0])
                        t[0 if x else 1] += 1
                        t[2] += p - 1 if x else -1
                        t[3] += need(p)
        return self._tr

    def lab(self, g, mk, side):
        A, H, sp, to, a = g["away"], g["home"], num(g.get("spread")), num(g.get("total")), side == "a"
        return (A if a else H) if mk == "ml" else f"{'Over' if a else 'Under'} {to:g}" if mk == "to" else f"{A if a else H} {nba.sgn(sp if a else -sp)}"

    def rec(self, mk, code):
        w, l, u, nd = self.tag_records().get((mk, code), (0, 0, 0.0, 0.0))
        n = w + l
        return w, l, u, nd / n if n else 0

    def tag_table(self):
        n = sum(g.get("away_final") not in (None, "") for g in self.games.values())
        o = ""
        for code, (nm, _) in NHL_TAGS.items():
            o += f"<span class='l'><b>{nm}</b></span>"
            for mk in NHL_COLS:
                w, l, u, nd = self.rec(mk, code)
                good = w + l >= FEW and 100 * w / (w + l) >= nd + CUSHION
                o += f"<span class='c {'w' if good else 'g'}'>{w}-{l}<small>{u if abs(u) >= 0.05 else 0:+.1f}u</small></span>" if w + l else "<span class='c g'>\u2013</span>"
        return (f"<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>How the tags have done</h2><p class='sub'>{n} finished games since Dec 25, at the last price before puck drop. Green beat the win % its prices needed, over 30+ games. Tags never make a pick.</p>"
                f"<div class='t' style='grid-template-columns:1.5fr 1fr 1fr 1fr'><span></span><b>Winner</b><b>Total</b><b>Puck line</b>{o}</div></section></div>")

    def tag_boxes(self, g, mk):
        """What each tag on this bet type saw, what it means, and how it has done."""
        t = ""
        for code, side, what in nhl_tags(g, self.by.get(g["game"], []), mk):
            (nm, mean), (w, l, u, nd) = NHL_TAGS[code], self.rec(mk, code)
            past = f"Past record {w}-{l} ({100 * w / (w + l):.0f}%), {u if abs(u) >= 0.05 else 0:+.1f} units" if w + l else "No past record yet"
            if code == "fast":
                past = past.replace("Past record", "Record of all fast moves")
                t += f"<span><b>{what[0]}: {E(self.lab(g, mk, side))}</b><br>{E(what[1])}<br><b>{past}</b>{'. Too few games to split it.' if w + l else ''}</span>"
                continue
            t += f"<span><b>{E(nm)}: {E(self.lab(g, mk, side))}</b><br>{E(what[0].upper() + what[1:])}. {E(mean)}<br><b>{past}</b></span>"
        return f"<div class='tg'>{t}</div>" if t else ""

    def system(self, c, line=None):
        """(won, lost, win % needed): our test plus every game since. For puck lines, at this number only."""
        _, a, b, nd, _, _, by = NHL_SYS[c]
        if not by:
            live = self.G["systems"][c]
            return a[0] + b[0] + live.w, a[1] + b[1] + live.l, nd
        w, l, nd = by.get(line, (0, 0, None))
        for g in self.games.values():
            for x, mk, side in nhl.systems_for(g):
                if x == c and num(g.get("spread")) is not None and (num(g["spread"]) if side == "a" else -num(g["spread"])) == line:
                    r = nhl.outcome(g, mk, side)
                    w, l = w + (r == 1), l + (r == 0)
        return w, l, nd

    def model_record(self, mk):
        """(wins, losses, units) of every past pick our model made in this market."""
        r, p = self.G["model_all"][mk], nhl.PAST_ALL if mk == "ml" else (0, 0, 0.0)
        return r.w + p[0], r.l + p[1], r.units + p[2]

    def market(self, g, mk, P):
        A, H, sp, to = g["away"], g["home"], num(g.get("spread")), num(g.get("total"))
        name = {"ml": "Winner", "to": "Total", "pl": "Puck line"}[mk]
        pa, ph = nhl.price_of(g, mk, "a"), nhl.price_of(g, mk, "b")
        lab = {"ml": (A, H), "to": (f"Over {to:g}", f"Under {to:g}") if to is not None else ("", ""), "pl": (f"{A} {nba.sgn(sp)}", f"{H} {nba.sgn(-sp)}") if sp is not None else ("", "")}[mk]
        m = {"name": name, "a": lab[0], "h": lab[1], "pa": pa, "ph": ph, "rows": [], "hd": "Chance to win", "yes": False, "pick": "No bet", "st": "No bet"}
        if not pa or not ph or not lab[0]:
            return {**m, "pick": "Waiting on a price", "st": "Waiting", "why": "No sportsbook price has been saved for this yet.", "pa": None, "ph": None, "hd": ""}
        N, v = (need(pa), need(ph)), nhl.model_view(g, self.P)
        both = lambda p: [100 * p, 100 - 100 * p]
        ours = [100 * x for x in v[mk]] if v and mk in v else None
        q = num(g.get("nda_ph"))
        theirs = both(1 - q) if q is not None and mk == "ml" else None
        show = lambda c: [cell(f"{x:.0f}%", "", "w" if x - n >= CUSHION else "g") for x, n in zip(c, N)]
        sub = {"ml": "", "to": f"Says {v['tot']:.1f} goals" if v else "", "pl": f"{A} {v['la']:.1f}, {H} {v['lh']:.1f}" if v else ""}[mk]
        m["rows"].append(("Our model", sub, *(show(ours) if ours else [cell("\u2013", "", "g")] * 2)))
        m["rows"].append(("NHL Daily Analytics", "" if theirs else "Not posted yet" if mk == "ml" else "Picks winners only", *(show(theirs) if theirs else [cell(), cell()])))
        lines = {"ml": (0, 0), "to": (to, to), "pl": (sp, None if sp is None else -sp)}[mk]

        def take(i, why, w, l, src):
            log_pick(P, self.now, sport="NHL", game=f"{A} @ {H}", bet=name, side="ah"[i], pick=lab[i] + (" to win" if mk == "ml" else ""), line=f"{lines[i]:g}", price=f"{(pa, ph)[i]:.2f}", need=f"{N[i]:.1f}", why=src, tip=g["tip_et"], ref=g["game"])
            return {**m, "yes": True, "st": "Take", "pick": f"Take {lab[i]}{' to win' if mk == 'ml' else ''} at {(pa, ph)[i]:.2f}", "why": why}
        # systems first. Only the ones that beat their past prices can match.
        fits = [(c, "ab".index(side)) for c, k, side in nhl.systems_for(g) if k == mk]
        extra = ""
        for c, i in fits:
            w, l, nd = self.system(c, lines[i] if mk == "pl" else None)
            price, p = (pa, ph)[i], 100 * w / max(w + l, 1)
            other = " Our model likes the other side of this price." if ours and ours[1 - i] - N[1 - i] >= CUSHION else " Our model doesn't see an edge here." if ours and ours[i] - N[i] < CUSHION else " Our model likes it too." if ours else ""
            if nd and clears(w, l, price):
                return take(i, f"System {c} wins {p:.0f}% ({w}-{l}). This price needs {N[i]:.0f}%.{other}", w, l, f"{c} {w}-{l}")
            if nd and w + l >= FEW and p >= N[i] + CUSHION:
                return {**m, "match": True, "st": f"{c} match", "pick": f"{c} match: {lab[i]} at {price:.2f}", "why": f"This system wins {p:.0f}% ({w}-{l}), at prices that needed {nd}% on average. This one needs {N[i]:.0f}%.{other}",
                        "till": f"Not a pick yet: it has {w + l} of the {MIN_N} games our rule asks for."}
            m["st"] = f"Fits {c}"                                                              # the button only: the verdict stays No bet
            extra = (f"It fits {c}, but it has no past games at this number." if not w + l else f"It fits {c}, but that is only {w + l} games{' at this number' if mk == 'pl' else ''} ({w}-{l})." if w + l < FEW else f"It fits {c}, which wins {p:.0f}% ({w}-{l}), but {price:.2f} needs {N[i]:.0f}%.")
        # then the models
        w, l, u = self.model_record(mk)
        up = [a - b for a, b in zip(ours, N)] if ours else [-99, -99]
        i = 0 if up[0] >= up[1] else 1
        good = up[i] >= CUSHION
        if good and w + l >= MIN_N and u / (w + l) >= CUSHION / 100:
            return take(i, f"We have it {up[i]:.0f} points better than the price, and our past {name.lower()} picks are {w}-{l}, {u:+.1f} units.", w, l, f"our model {w}-{l}")
        tu = [a - b for a, b in zip(theirs, N)] if theirs else [-99, -99]
        j = 0 if tu[0] >= tu[1] else 1
        yes2 = tu[j] >= CUSHION
        past = f"our past winner picks are {w}-{l}, {u:+.0f} units" if mk == "ml" else f"our {name.lower()} picks have only {w + l} graded games ({w}-{l})"
        if not ours:
            why = "Our model has no number for this yet."
        elif good and yes2 and i == j:
            b = self.both()
            why = f"Both models like {lab[i]} at this price, but that's {b[0]}-{b[1]} this season, {b[2]:+.0f} units." if mk == "ml" else f"Both models beat the price on {lab[i]}, but {past}."
        elif good and yes2:
            why = "The models beat the price on opposite teams, so skip it."
        elif good:
            why = f"We have {lab[i]} {up[i]:.0f} point{'' if round(up[i]) == 1 else 's'} better than the price, but {past}."
        elif yes2:
            why = f"NHL Daily Analytics is past the price on {lab[j]}, but we aren't. One model alone isn't enough."
        else:
            why = "Neither model beats the price on either team." if theirs else "Our chance doesn't beat what either price needs."
        old = P.get(f"{g['game']}|{name}")
        if old:
            m.update(pick="No bet now", st=m["st"] if m["st"].startswith("Fits") else "No bet now")
            extra = f"{old['pick']} at {old['price']} was a pick at {nba.t12(datetime.strptime(old['seen'], '%Y-%m-%d %H:%M'))}. {extra}"
        return {**m, "why": f"{extra} {why}".strip()}

    def both(self):
        if not hasattr(self, "_both"):
            self._both = both_record(self.games, self.P)
        return self._both

    def early_name(self, g, mk, side, line):
        x, team = num(line), g["away"] if side == "a" else g["home"]
        return f"{team} to win" if mk == "ml" else f"{'Over' if side == 'a' else 'Under'} {x:g}" if mk == "to" else f"{team} {nba.sgn(x if side == 'a' else -x)}"

    def early_note(self, g, mk):
        """On a game card: we liked this at the first price, and that price has gone."""
        b = next((b for b in early_bets({"": g}) if b["mk"] == mk), None)
        if not b or b["move"] <= 0 or not b["now"]:
            return ""
        now = f"It's {b['now']:.2f} now." if mk == "ml" or num(b["line"]) == num(b["cur"]) else f"The line is {self.early_name(g, mk, b['side'], b['cur'])} now."
        return (f"<div class='v ov'><b>Early price is gone</b>We liked {E(self.early_name(g, mk, b['side'], b['line']))} at {b['p']:.2f} when the line was fresh. {E(now)} Close to puck drop, our edge has usually been used up.</div>")

    def early(self):
        """Early lines: whether they're worth betting yet, in plain words, then the bets being tracked."""
        B, now, live = early_bets(self.games), self.now, []
        for g in self.up:
            tip = nba.parse_time(g["tip_et"])
            if (tip - now).total_seconds() > nhl.EARLY_HOURS * 3600:
                live += [(g, mk, x) for mk, _ in NHL_BETS for x in [nhl.early_edge(g, self.P, mk)] if x]
        live.sort(key=lambda z: -(z[2][3] - need(z[2][2])))
        def ten(g, mk):                                                       # both teams' last 10: the record, or goals a game for a total
            f = FORM.get(g["game"])
            if not f or not (f[0] and f[1]):
                return ""
            k = "avg" if mk == "to" else "l10"
            return f"<span>{'Goals a game, last 10' if mk == 'to' else 'Last 10'}: {E(g['away'])} {f[0][k]}, {E(g['home'])} {f[1][k]}</span>"
        r = early_test(self.games)
        color, answer, why = early_answer(r)
        ok = color == "#dcf59f"
        first = {(b["g"]["game"], b["mk"], b["side"]): b["p"] for b in B}

        def row(g, mk, x):
            p0 = first.get((g["game"], mk, x[0]))
            seen = "" if not p0 else f"<span>First seen at {p0:.2f}" + (f", now {x[2]:.2f}" if round(p0, 2) != round(x[2], 2) else "") + "</span>"
            low = f"<span style='display:block;font-weight:400;font-size:13px'>take {math.ceil(10000 / (x[3] - nhl.EARLY_EDGE) - 1e-6) / 100:.2f}+</span>" if ok else ""        # a price to take only when the answer is yes
            return (f"<a class='row' href='#{E(g['game'])}'><span><b>{E(self.early_name(g, mk, x[0], x[1]))}</b><span>{E(g['away'])} @ {E(g['home'])} \u00b7 {nba.t12(nba.parse_time(g['tip_et']))}</span>{ten(g, mk)}{seen}</span><em>{x[2]:.2f}{low}</em></a>")
        top, rest = [], []
        for z in live:                                                        # live is sorted, so the first one from a game is its biggest gap
            (top if z[2][3] - need(z[2][2]) >= EARLY_TOP and z[0] not in [t[0] for t in top] else rest).append(z)
        rows = "".join(row(*z) for z in top)
        n, moved = r["n"], r["for"] + r["against"]
        cash = round(10 * r["u"])
        o = (f"<section class='card' style='gap:13px'><h2>Early lines</h2><p class='sub'>Prices our model likes, caught more than 12 hours before puck drop.</p>"
             f"<div class='ans' style='background:{color}'><h3>Should I bet these? {answer}</h3><p>{why}</p>"
             + (f"<div class='pb' role='img' aria-label='{n} of {EARLY_LOOK} bets finished' style='margin-top:10px;background:#fff'><i style='width:{100 * n / EARLY_LOOK:g}%'></i></div>" if n < EARLY_LOOK else "") + "</div>")
        if n:
            share = r["for"] / moved if moved else 0
            say = "Better than 6 in 10, which is what we want." if share > EARLY_MOVE else "Right at the 6 in 10 we want." if share == EARLY_MOVE else "About a coin flip. We want 6 in 10 or better." if share >= 0.45 else "Worse than a coin flip. We want 6 in 10 or better."
            o += (f"<div class='qa'><div><b>{r['w']} of {n}</b><span><strong>Did they win?</strong>$10 on each would be {f'up ${cash}' if cash > 0 else f'down ${-cash}' if cash < 0 else 'about even'}.</span></div>"
                  + (f"<div><b>{r['for']} of {moved}</b><span><strong>Did the price move our way?</strong>{say}</span></div>" if moved else "") + "</div>")
        if top:
            o += f"<details><summary>See the {f'{len(top)} bets' if len(top) > 1 else 'bet'} we're tracking</summary><div style='margin-top:6px'>{rows}</div>" + (f"<p class='sub'>We're also tracking {len(rest)} with a smaller edge or from the same games.</p>" if rest else "") + "</details>"
        elif rest:
            o += f"<p class='sub'>Nothing big right now. We're tracking {len(rest)} with a smaller edge.</p>"
        o += ("<details><summary>How this works</summary><div style='display:flex;flex-direction:column;gap:8px;margin-top:10px'><p>We save a price the first time our model says it's too good. Then we check whether the bet won, and whether the market moved toward our side before the game.</p>"
              "<p><b>Why the price matters:</b> if other bettors keep agreeing with us after we spot it, our number is probably right. That shows up faster than wins and losses. Prices that barely moved aren't counted.</p>"
              f"<p>The final decision comes at {EARLY_N} bets.</p></div></details>")
        return "<div class='list' style='margin-top:12px'>" + o + "</section></div>"

    def gate_list(self):
        """Near the top of the page: which teams cleared the gate, or may."""
        rows, may = "", ""
        for g in self.up:
            x = self.gate_box(g)
            if not x:
                continue
            sure = g.get("nda_gate") == "1"
            one = (g["nda_pick"] if sure else self._early[g["game"]]) == "a"
            p, team = dec(g.get("reg_pa" if one else "reg_ph")), g["away"] if one else g["home"]
            sub = f"<span>{E(g['away'])} @ {E(g['home'])} \u00b7 {nba.t12(nba.parse_time(g['tip_et']))}</span>"
            if sure:
                rows += f"<a class='row' href='#{E(g['game'])}'><span><b>{E(team)} in regulation</b>{sub}<span>{f'Needs {need(p):.0f}%' if p else 'No price yet'}</span></span><em>{f'{p:.2f}' if p else ''}</em></a>"
            else:
                may += f"<a class='row' href='#{E(g['game'])}'><span><b>{E(team)}</b>{sub}</span><em style='font-size:14px;font-weight:500'>May clear</em></a>"
        r, (w, l) = gate_test(self.games), GATE_PAST
        return ("<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>Cleared the gate</h2><p class='sub'>NHL Daily Analytics' biggest rating gaps, bet to win in regulation. In testing, not picks.</p>"
                + (f"<div>{rows}{may}</div>" if rows or may else "<p>No upcoming game has cleared yet. It updates around 10 AM ET on game day.</p>")
                + f"<p class='sub'>Past teams went {w}-{l} ({100 * w / (w + l):.0f}%). New games: {r['w']}-{r['n'] - r['w']}, {r['u'] if abs(r['u']) >= 0.05 else 0:+.1f} units, {r['n']} of {GATE_N}.</p></section></div>")

    def gate_box(self, g):
        """The regulation test on one card: the gate-cleared team and price, or our own early guess before their update."""
        if not hasattr(self, "_early"):
            days, self._early = {}, {}
            for x in self.games.values():
                days.setdefault(x["date"], []).append(x)
            self._waiting = {d for d, L in days.items() if not any(x.get("nda_gate") for x in L)}
            for d in self._waiting:
                self._early.update(early_gate(days[d]))
        box = lambda team, sub, price, note: (f"<div class='v ov'><b>In testing, not a pick</b><div><div class='row'><span><b>{E(team)} to win in regulation</b><span>{sub}</span></span><em>{price}</em></div></div>{note}</div>")
        if g.get("nda_gate") == "1" and g.get("nda_pick") in ("a", "b"):
            one = g["nda_pick"] == "a"
            p = dec(g.get("reg_pa" if one else "reg_ph"))
            w, l = GATE_PAST
            return box(g["away"] if one else g["home"], f"DraftKings price, needs {need(p):.0f}%" if p else "No regulation price yet", f"{p:.2f}" if p else "",
                       f"Gate cleared: one of NHL Daily Analytics' biggest rating gaps today. These went {w}-{l} ({100 * w / (w + l):.0f}%) in regulation from October 1 to December 28. A tie after three periods loses.")
        if g["date"] in self._waiting and g["game"] in self._early and g["date"] >= GATE_START:
            return (f"<div class='v ov'><b>May clear the gate: {E(g['away'] if self._early[g['game']] == 'a' else g['home'])}</b>This is one of our own model's biggest gaps that day. About 57% of ours also clear NHL Daily Analytics' gate, "
                    "which usually updates around 10 AM ET on game day. Nothing to bet yet.</div>")
        return ""

    def period(self, g):
        """First period chances from the sportsbook's own total and money line. A price check: we have no first period prices to grade bets with."""
        o, a, h = (num(g.get(k)) for k in ("p1_o15", "p1_a", "p1_h"))
        m = {"name": "1st period", "a": "Yes / over", "h": "No / under", "pa": None, "ph": None, "rows": [], "hd": "1st period", "yes": False}
        if None in (o, a, h):
            return {**m, "pick": "No number yet", "st": "Waiting", "why": "This needs the sportsbook's total and money line, and one of them isn't posted yet.", "hd": "", "a": "", "h": ""}
        two = lambda n, sub, c: (n, sub, cell(f"{c:.0f}%", f"fair {100 / c:.2f}", "g"), cell(f"{100 - c:.0f}%", f"fair {100 / (100 - c):.2f}", "g"))
        A, H, pa, ph, t = g["away"], g["home"], dec(g.get("ml_a")), dec(g.get("ml_h")), num(g.get("total"))
        src = f" ({t:g}) and money line ({A if pa < ph else H} {min(pa, ph):.2f})" if None not in (pa, ph, t) else " and money line"
        one = one_goal(num(g["p1_lam"]))
        m["rows"] = [two("Over 1.5 goals", f"Expects {num(g['p1_lam']):.1f}", 100 * o), two(f"{A} score", "1 or more", 100 * a), two(f"{H} score", "1 or more", 100 * h),
                     two("Over 0.5 goals", f"Take at {take_at(one):.2f} or better", 100 * one)]
        return {**m, "st": f"{100 * o:.0f}% over", "pick": "Price check, not a pick", "why": f"Built from the sportsbook's own total{src}. A better price than the fair one means the first period is out of line with the rest of the game."}

    def period_live(self):
        """(games, overs, our number's expected overs, the old number's) for finished games with both numbers saved before the start."""
        L = []
        for g in self.games.values():
            x, o = self.fp.get((g["date"], g.get("away_code"), g.get("home_code"))), num(g.get("p1_o15"))
            if x and o is not None and num(x.get("total_1p")) is not None:
                L.append((num(x["total_1p"]) > 1.5, o, num(x["p_o15"])))
        return len(L), *(sum(v[i] for v in L) for i in range(3))

    def bars(self):
        """What the private page needs to price the same systems, gates and tests somewhere else: each upcoming game with our chances, the sportsbook's prices and what fits."""
        MK, out = (("ml", "ml"), ("to", "total"), ("pl", "spread")), []
        new = lambda w, n: f", new {w}-{n - w}" if n else ", new 0-0"
        gt, ot, (gw, gl) = gate_test(self.games), over_test(self.games), GATE_PAST
        for g in self.up:
            v, name = nhl.model_view(g, self.P), dict(MK)
            px = {k: [nhl.price_of(g, mk, s) for s in "ab"] for mk, k in MK}
            fits = []
            if self.gate_box(g):
                sure = g.get("nda_gate") == "1"
                side = g["nda_pick"] if sure else self._early[g["game"]]
                fits.append(dict(code="gate" if sure else "may", mk="ml", side=1 if side == "a" else 2, why="Cleared today" if sure else "May clear, waiting on today's ratings",
                                 past=f"Past {wp((gw, gl))}{new(gt['w'], gt['n'])}, both to win in regulation"))
            for c, mk, side in nhl.systems_for(g):
                x = None if mk != "pl" else num(g["spread"]) * (1 if side == "a" else -1)
                w, l, nd = self.system(c, x)
                fits.append(dict(code=c, mk=name[mk], side=1 if side == "a" else 2, why=NHL_SYS[c][0], past=(f"At {x:+g}: " if x is not None else "") + wp((w, l)) + (f", needed {nd}%" if nd else "")))
            if over_fit(g):
                fits.append(dict(code="over65", mk="total", side=1, why="The over is juiced at the sportsbook", past=f"Past {wp(OVER_PAST['all'][:2])}{new(ot['w'], ot['n'])}"))
            if (nba.parse_time(g["tip_et"]) - self.now).total_seconds() > nhl.EARLY_HOURS * 3600:
                for mk, k in MK:
                    x = nhl.early_edge(g, self.P, mk)
                    if x:
                        fits.append(dict(code="early", mk=k, side=1 if x[0] == "a" else 2, why=f"We say {x[3]:.0f}%, the sportsbook needs {need(x[2]):.0f}%", past="", up=round(x[3] - need(x[2]), 2)))
            pc_ = nhl.last_pcts(self.by.get(g["game"], []))                                        # side 1's share of sportsbook bets and money
            out.append(dict(form=form_short(g["game"]), pct={k: [pc_[x + "b"], pc_[x + "m"]] for k, x in (("ml", "m"), ("total", "t"), ("spread", "s")) if None not in (pc_[x + "b"], pc_[x + "m"])}, id=g["game"], tip=g["tip_et"], ac=g["away_code"], hc=g["home_code"], a=g["away"], h=g["home"], spread=num(g.get("spread")), total=num(g.get("total")), px=px,
                            ch={k: [round(100 * y, 1) for y in v[mk]] for mk, k in MK if v and mk in v}, fits=fits))
        tr = {f"{dict(MK)[mk]}|{t}": [x[0], x[1], round(x[2], 2)] for (mk, t), x in self.tag_records().items() if mk in dict(MK)}
        return "<!--bars " + __import__("json").dumps({"games": out, "tags": tr}).replace("--", "- -") + "-->"

    def tests_on(self, g):
        """The regulation test, once the gate has cleared, and the over 6.5 test, as TEST buttons for the top of the card."""
        if FROZEN[0]:
            return ""
        out, rec = "", lambda t: (t["w"], t["n"] - t["w"])
        know = "We found it by checking a lot of splits, so some of the past record is probably luck."
        if g.get("nda_gate") == "1" and g.get("nda_pick") in ("a", "b"):
            one = g["nda_pick"] == "a"
            out += test_tag("Cleared the gate", f"{g['away'] if one else g['home']} to win in regulation", dec(g.get("reg_pa" if one else "reg_ph")), GATE_PAST, rec(gate_test(self.games)),
                            "One of NHL Daily Analytics' biggest rating gaps today. Take that team to win in regulation.", "Use the regulation line, not the regular money line. A tie after three periods loses.",
                            "The past record is from October 1 to December 28 only.", 1.65)
        p = over_fit(g)
        if p:
            out += test_tag("Juiced over 6.5", "Over 6.5", p, OVER_PAST["all"], rec(over_test(self.games)), "The total is 6.5 and the over has the lower price. Take the over.",
                            "Skip it if the total moves or the under gets the lower price.", know, 1.75)
        return out

    def over_list(self):
        try:
            rows = "".join(f"<a class='row' href='#{E(g['game'])}'><span><b>Over 6.5</b><span>{E(g['away'])} @ {E(g['home'])} \u00b7 {nba.t12(nba.parse_time(g['tip_et']))}</span></span><em>{over_fit(g):.2f}</em></a>" for g in self.up if over_fit(g))
            t, (w, l, u) = over_test(self.games), OVER_PAST["all"]
            new = f"{wp((t['w'], t['n'] - t['w']))}, {t['u'] if abs(t['u']) >= 0.05 else 0:+.1f} units" if t["n"] else "none finished yet"
            end = f"Test result: {t['verdict']}." if "verdict" in t else f"{t['n']} of {OVER_N}."
            return ("<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>Over 6.5 when it's juiced</h2><p class='sub'>The total is 6.5 and the over has the lower price. In testing, not picks.</p>"
                    + (f"<div>{rows}</div>" if rows else "<p>No game fits right now.</p>") + f"<p class='sub'>Past games: {wp((w, l))}, {u:+.1f} units. New games: {new}, {end}</p></section></div>")
        except Exception as e:                                                                     # the test never stops the page
            print("over 6.5 test skipped:", repr(e)[:120])
            return ""

    def goals(self):
        try:
            return self.goal_list()
        except Exception as e:                                                                     # the price check never stops the page
            print("over 0.5 skipped:", repr(e)[:120])
            return ""

    def goal_list(self):
        """Over 0.5 in the first period: the lowest price worth taking on each game, and how the number is doing."""
        L = sorted((g for g in self.up if num(g.get("p1_lam"))), key=lambda g: (g["date"], -num(g["p1_lam"])))
        if not L:
            return ""

        def row(g):
            p = one_goal(num(g["p1_lam"]))
            two = round(100 * (num(g.get("p1_o15")) or 0))
            mark = "<span style='color:#1a5a3e;font-weight:700'>Strong over 1.5</span>" if two >= STRONG else ""
            return (f"<a class='row' href='#{E(g['game'])}'><span><b>{E(g['away'])} @ {E(g['home'])}</b><span>{nba.t12(nba.parse_time(g['tip_et']))} \u00b7 total {num(g['total']):g}</span>{mark}</span>"
                    f"<em>{take_at(p):.2f} or better<span style='display:block;font-weight:400;font-size:13px'>1+ goal {100 * p:.0f}% \u00b7 2+ {two}%</span></em></a>")
        a, b = "".join(row(g) for g in L if g["date"] == L[0]["date"]), [g for g in L if g["date"] != L[0]["date"]]
        o = f"<div>{a}</div>" + (f"<details><summary>Show {len(b)} later game{'' if len(b) == 1 else 's'}</summary><div>{''.join(row(g) for g in b)}</div></details>" if b else "")
        o += "<div style='display:grid;grid-template-columns:repeat(4,1fr);gap:6px'>" + "".join(f"<span style='background:#edf0ed;border-radius:8px;padding:8px 2px;text-align:center;font-weight:700'>{p:.2f}<span style='display:block;font-weight:400;font-size:12px'>needs {need(p):.0f}%</span></span>" for p in (1.14, 1.16, 1.18, 1.20)) + "</div>"
        D = [(num(x["total_1p"]) > 0, one_goal(num(g["p1_lam"])), round(100 * (num(g.get("p1_o15")) or 0)) >= STRONG) for g in self.games.values() if g["date"] >= P05_START and num(g.get("p1_lam"))
             for x in [self.fp.get((g["date"], g.get("away_code"), g.get("home_code")))] if x and num(x.get("total_1p")) is not None]
        n, hit = len(D), sum(x[0] for x in D)
        T, (sw, sl) = [x[0] for x in D if x[2]][:STRONG_N], STRONG_PAST
        live = (f"a goal came in {hit} of {n} game{'' if n == 1 else 's'} ({100 * hit / n:.0f}%). This number expected {sum(x[1] for x in D):.1f}.{' Too early to read.' if n < FEW else ''}" if n else "no games finished yet.")
        return (f"<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>First period, over 0.5</h2><p class='sub'>The lowest price worth taking for a goal in the first period. A price check, not picks.</p>{o}"
                f"<p class='sub'>What a price needs to break even. About 83% of all games since 2023 had a first-period goal.</p><p><b>Since December 31:</b> {live}</p>"
                f"<p><b>Strong over 1.5</b> means {STRONG}% or higher for 2+ goals. Over 0.5 went {wp((sw, sl))} in past games like that. That's too few to trust, so it doesn't change the price yet. "
                f"New games: {f'{sum(T)}-{len(T) - sum(T)}, ' if T else ''}{len(T)} of {STRONG_N}.</p></section></div>")

    def period_list(self):
        L = sorted((g for g in self.up if num(g.get("p1_o15")) is not None), key=lambda g: (g["date"], -num(g["p1_o15"])))
        if not L:
            return ""
        o, first = "", L[0]["date"]
        row = lambda g: (f"<a class='row' href='#{E(g['game'])}'><span><b>{E(g['away'])} @ {E(g['home'])}</b><span>{nba.t12(nba.parse_time(g['tip_et']))} \u00b7 total {num(g['total']):g}</span></span>"
                         f"<em>{100 * num(g['p1_o15']):.0f}% over<span style='display:block;font-weight:400;font-size:13px'>fair {1 / num(g['p1_o15']):.2f} / {1 / (1 - num(g['p1_o15'])):.2f}</span></em></a>")
        a, b = "".join(row(g) for g in L if g["date"] == first), [g for g in L if g["date"] != first]
        o = f"<div>{a}</div>" + (f"<details><summary>Show {len(b)} later game{'' if len(b) == 1 else 's'}</summary><div>{''.join(row(g) for g in b)}</div></details>" if b else "")
        n, hit, new, old = self.period_live()
        live = f"<p><b>Since December 30:</b> over 1.5 hit in {hit} of {n} games. This number expected {new:.1f}, and our old one expected {old:.1f}.{' Too early to read.' if n < FEW else ''}</p>" if n else ""
        return (f"<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>First period, over 1.5</h2><p class='sub'>Fair prices for the over and the under. A price check, not picks. In past games, the highest fifth went over 62% of the time and the lowest fifth 50%.</p>"
                f"{o}{live}<a class='btn' href='../nhl1p.html'>Old number and backtest</a></section></div>")

    def tags(self, g, mk):
        """The systems that fit this bet type, then its tags."""
        S, o = [c for c, k, _ in nhl.systems_for(g) if k == mk], ""
        if S:
            o = f"<div class='sy'><span class='l'>Fits {len(S)} system{'' if len(S) == 1 else 's'}</span>{HEAD}" + "".join(f"<span><b>{c}</b> {E(NHL_SYS[c][0])}</span>{self.cells(c)}" for c in S) + "</div>"
        return o + self.tag_boxes(g, mk)

    def after(self, g):
        A, H, t = g["away"], g["home"], ""
        d, wait = "", []
        for s, k, nm in (("away", "away_code", A), ("home", "home_code", H)):
            who, st = g.get(f"g_{s}"), g.get(f"g_{s}_st") or ""
            if not st.lower().startswith("confirm"):
                wait.append(nm)
            L = [x for x in self.inj if x["team"] == g.get(k)]
            key = [f"{x['player']} ({'injured list' if nhl.is_ir(x['status']) else x['status']})" for x in L if nhl.pinfo(self.pl, x["player"])[1]]
            d += f"<p><b>{E(nm)}:</b> goalie {E(f'{who} ({st.lower()})' if who else 'not posted')}. {len(L)} on the injury list{', key players: ' + E(', '.join(key)) if key else ', no key players'}.</p>"
        if wait:
            t += f"<span><b>Goalie not confirmed</b> {E(' and '.join(wait))}</span>"
        return (f"<div class='tg'>{t}</div>" if t else "") + (f"<details><summary>Goalies, injuries and details</summary>{d}<p>Our number doesn't adjust for goalies or injuries.</p>"
                f"<p><a href='../nhl.html#{E(g['game'])}'>Full card on the old page</a></p></details>")

    def cells(self, c):
        _, a, b, nd, _, _, _ = NHL_SYS[c]
        live = self.G["systems"][c]
        bar = nd or 52.4
        out = "".join(f"<span class='n {'w' if nd and w + l >= FEW and 100 * w / (w + l) >= bar else 'g'}'>{pc(w, l)}</span>" for w, l in (a, b))
        return out + f"<span class='n g'>{f'{nd}%' if nd else chr(8211)}</span><span class='n g'>{pc(live.w, live.l) if live.n() else chr(8211)}</span>"

    def table(self):
        nxt = {}
        for g in self.up:
            for c, _, _ in nhl.systems_for(g):
                nxt.setdefault(c, []).append(f"{g['away_code']} @ {g['home_code']}")
        o = ""
        for c in sorted(NHL_SYS, key=lambda c: (c not in nxt, c)):
            n, a, b, nd, u, rule, _ = NHL_SYS[c]
            k, live = len(nxt.get(c, [])), self.G["systems"][c]
            txt = f"{rule} Our test {a[0] + b[0]}-{a[1] + b[1]}" + (f", {u:+.1f} units." if u is not None else ", with no past prices to check it against.")
            txt += (f" Since added {live.w}-{live.l}, {live.units:+.1f} units." if live.n() else " No games since added.") + (f" Next: {', '.join(nxt[c])}." if k else "")
            o += (f"<details class='sr'><summary><div class='sy'><span><b>{c}</b> <b style='color:{'#1a5a3e' if k else '#66736c'}'>{f'{k} game' + ('' if k == 1 else 's') if k else 'no games'}</b><br>{E(n)}</span>{self.cells(c)}</div></summary><p>{E(txt)}</p></details>")
        return (f"<div class='list' style='margin-top:14px'><section class='card' style='gap:8px'><h2>Systems</h2><p class='sub'>Green beat the win % its prices needed, over 30+ games. Tap a row for the rule and record.</p><div class='sy'><span></span>{HEAD}</div><div>{o}</div></section></div>")

    def moved(self, g, rows, same):
        A, H, sp = g["away"], g["home"], num(g.get("spread"))
        t0, a0, h0 = firsts(rows, "total", "ml_a", "ml_h")
        p0, q0 = firsts([x for x in same if x.get("spread_apx") and x.get("spread_hpx")], "spread_apx", "spread_hpx")
        t, tl = (num(g["open_total"]), "Open") if num(g.get("open_total")) is not None else (num(t0), "First seen")
        return moves(A, H, None, (t, num(g.get("total")), tl), (dec(a0), dec(h0), dec(g.get("ml_a")), dec(g.get("ml_h"))),
                     (dec(p0), dec(q0), dec(g.get("spread_apx")), dec(g.get("spread_hpx")), sp) if sp is not None else None, ju=[juice_row("NHL", g["game"], "total", num(g.get("total")), A, H)])

    def cards(self, P):
        """[(game, picks, system matches, html)]"""
        out = []
        for g in self.up:
            rows, A, H, ls, sp = self.by.get(g["game"], []), g["away"], g["home"], g.get("last_seen"), num(g.get("spread"))
            same = [r if num(r.get("spread")) == sp else {**r, "spread_apx": ""} for r in rows]                 # one puck line only, so prices compare
            M = [(self.market(g, "ml", P), chart(rows, "ml_a", "mb", "mm", A, H, "price", ls)), (self.market(g, "to", P), chart(rows, "total", "tb", "tm", "Over", "Under", "total", ls, juice=JU.get(("NHL", g["game"], "total")))),
                 (self.market(g, "pl", P), chart(same, "spread_apx", "sb", "sm", A, H, "price", ls))]
            M = [({**m, "tags": self.tags(g, mk)}, c) for (m, c), mk in zip(M, ("ml", "to", "pl"))] + [(self.period(g), "")]
            try:
                tests = self.tests_on(g)
            except Exception as e:                                                                 # the tests never stop the page
                print("NHL test buttons skipped:", repr(e)[:160])
                tests = ""
            try:
                M[0][0]["extra"] = M[0][0].get("extra", "") + ("" if "TEST" in tests and g.get("nda_gate") == "1" else self.gate_box(g))
                if not FROZEN[0]:
                    for (m, _), mk in zip(M, ("ml", "to", "pl")):
                        m["extra"] = m.get("extra", "") + self.early_note(g, mk)
            except Exception as e:                                                                 # the test never stops the page
                print("regulation test skipped:", repr(e)[:120])
            hits = [m for m, _ in M if m.get("match")]
            out.append((g, sum(m["yes"] for m, _ in M), hits, card(g["game"], f"{A} @ {H}", nba.t12(nba.parse_time(g["tip_et"])), with_moves(M, self.moved(g, rows, same)), self.after(g), tests=tests)))
        return out

    def page(self, P, C, sub, run):
        w, l, u = self.model_record("ml")
        top, rest = [x for x in C if x[1] or x[2]], [x for x in C if not (x[1] or x[2])]
        npk, nm = sum(x[1] for x in C), sum(len(x[2]) for x in C)
        body = tiles((len(C), "Games ahead"), (npk, "Pick right now" if npk == 1 else "Picks right now"), (nm, "System match, not a pick yet" if nm == 1 else "System matches, not picks yet"), (f"{u:+.0f}", f"Units if you'd bet every money line our model liked, {w}-{l}. That's why it makes no picks"))
        try:
            open(f"{OUT}/nhl_report.html", "w", encoding="utf-8").write(shell("nhl", "NHL report", "NHL report", "Our model, NHL Daily Analytics, the tags, and which kinds of bets have paid.", nhl_report(self, P), run))
        except Exception as e:                                                                     # a report problem never stops the page
            print("NHL report skipped:", repr(e)[:200])
        if os.path.exists(f"{OUT}/nhl_report.html"):
            body += "<div class='list' style='margin-top:12px'><a class='btn' href='nhl_report.html'>Results report</a></div>"
        try:
            body += self.gate_list()
        except Exception as e:
            print("gate list skipped:", repr(e)[:160])
        try:
            body += f"<style>{RESULTS_CSS}</style>" + self.early()
        except Exception as e:                                                                     # the test never stops the page
            print("early lines skipped:", repr(e)[:160])
        body += ("<div class='list' style='margin-top:12px'><details class='gp'><summary>Does a bigger gap win more?</summary><div class='t'><span class='l'>Our chance above what the price needs</span><b>Record</b><b>Units</b>"
                 + "".join(f"<span class='l'><b>{n}</b></span><span class='c g'>{a}-{b}</span><span class='c g'>{x:+.0f}</span>" for n, a, b, x in GAPS)
                 + "</div><p>Past money line bets on every side our model liked, 1,855 games. With a real edge, the units would climb as the gap grows.</p></details></div>")
        body += self.table() + self.tag_table() + self.over_list() + self.goals() + self.period_list()
        if top:
            body += sec("Picks and system matches", "A match fits a winning system that still has fewer than 100 games.") + "<div class='list'>" + "".join(x[3] for x in sorted(top, key=lambda x: (not x[1], x[0]["tip_et"]))) + "</div>"
        days = {}
        for x in rest:
            days.setdefault(x[0]["date"], []).append(x[3])
        for i, (d, L) in enumerate(sorted(days.items())):
            t = f"{datetime.strptime(d, '%Y-%m-%d'):%A, %B %-d}"
            cards = f"<div class='list'>{''.join(L)}</div>"
            body += sec(t, "No bets here. Tap a bet type to see what each model says.") + cards if i == 0 else sec(t) + f"<details class='day'><summary>Show {len(L)} game{'' if len(L) == 1 else 's'} with no bet</summary>{cards}</details>"
        if not C:
            body += "<div class='list' style='margin-top:14px'><div class='card'>No games posted right now.</div></div>"
        body += started_html(started(self, P, "NHL", lambda C: [x[3] for x in C]))
        try:
            body += self.bars()
        except Exception as e:                                                                     # this never stops the page
            print("private page numbers skipped:", repr(e)[:160])
        body += history(P, "NHL") + f"<p class='foot'>{RULE} Shot-quality data from <a href='https://moneypuck.com'>MoneyPuck.com</a>. Second model: <a href='{nhl.NDA_PAGE}'>NHL Daily Analytics</a>. <a href='../nhl.html'>Old NHL page</a> \u00b7 <a href='../nhl1p.html'>First period</a></p>"
        open(f"{OUT}/nhl.html", "w", encoding="utf-8").write(shell("nhl", "NHL", "NHL games", sub, body, run))


HEAD = "<span class='h'>Last<br>season</span><span class='h'>This<br>season</span><span class='h'>Need</span><span class='h'>Since<br>added</span>"


# ---- college pages: a search box and filters, then one card per game
KALSHI_W, KALSHI_M = "https://github.com/tennisskip-bets/kalshi-tracker/blob/main/README.md", "https://github.com/tennisskip-bets/kalshi-tracker/blob/main/MENS.md"


def finder(kinds, now, cards, find="Search a team", days=True, late=()):
    kinds, cards = kinds + ((("started", "Started"),) if late else ()), cards + started_html(late, True)
    f = "".join(f"<button type='button' data-f='{k}' class='{'on' if k == 'all' else ''}' aria-pressed='{'true' if k == 'all' else 'false'}'>{n}</button>" for k, n in kinds)
    d = "".join(f"<button type='button' data-d='{k}' class='{'on' if k == 'all' else ''}' aria-pressed='{'true' if k == 'all' else 'false'}'>{n}</button>" for k, n in ((("all", "Any day"), ("0", "Today"), ("1", "Tomorrow")) if days else (("all", "Any day"),)))
    return (f"<div class='fp'><div class='fl'><input type='search' placeholder='{find}' aria-label='{find}'><div>{f}</div><div{'' if days else ' hidden style=display:none'}>{d}</div></div>"
            f"<div class='list games'>{cards}</div><p class='none' hidden>No games match that.</p></div>")


def likes(side, d):
    """'Virginia by 7' alone doesn't say which side of the spread that is, so say it."""
    return f"\nLikes {side} by {abs(d):.1f}"


def past_cell(w, l, price, overall=None):
    """overall = the model's record at every distance. When given, it is shown too, and green needs both records to clear the price."""
    if w + l < FEW:
        return cell(f"{w}-{l}" if w + l else "This side", "too few" if w + l else "no record", "g")
    ok, more = clears(w, l, price), ""
    if overall and sum(overall) >= FEW:
        ok, more = ok and clears(*overall, price), f"</small><small>{100 * overall[0] / sum(overall):.0f}% overall"
    return cell(f"{100 * w / (w + l):.0f}%", f"{w}-{l}{more}", "w" if ok else "g")


def fold_waiting(m):
    return {**m, "pick": "Waiting on a line", "why": "No sportsbook line has been saved for this yet.", "st": "Waiting", "pa": None, "ph": None}


def money_line(A, H, pa, ph, x):
    """x = our chance for the home team. Shown for comparison only: these numbers have not earned a pick."""
    m = {"name": "Money line", "a": A, "h": H, "pa": pa, "ph": ph, "rows": [], "hd": "Chance to win", "yes": False, "pick": "No bet", "st": "No bet"}
    if not pa or not ph:
        return {**m, "pick": "Waiting on a price", "st": "Waiting", "why": "No money line price has been saved for this yet.", "pa": None, "ph": None, "hd": ""}
    if x is None or max(pa, ph) >= fairprice.LONG:
        return {**m, "why": "The favorite is too big for a fair comparison."}
    c = (100 * (1 - x), 100 * x)
    up = (c[0] - need(pa), c[1] - need(ph))
    m["rows"] = [("Our model", "", *(cell(f"{v:.0f}%", "", "w" if d >= CUSHION else "g") for v, d in zip(c, up)))]
    if max(up) < CUSHION:
        return {**m, "why": "Our chance doesn't beat what either price needs."}
    return {**m, "why": f"We have {A if up[0] >= up[1] else H} {max(up):.0f} points better than the price, but our money line numbers aren't reliable enough to bet on their own."}


GROUPS = ((1.0, 1.3, "under 1.30"), (1.3, 1.6, "1.30 to 1.59"), (1.6, 2.0, "1.60 to 1.99"), (2.0, 2.5, "2.00 to 2.49"), (2.5, 3.5, "2.50 to 3.49"), (3.5, 1e9, "3.50 or more"))


def price_group(st, price):
    """(range, games, won, win % needed) for past teams at about this price. Wide ranges, because the narrow ones swung on luck."""
    import ml_report
    lo, hi, name = next(g for g in GROUPS if round(price, 2) < g[1])
    n = w = b = 0
    at = 1.0
    for band, up in ml_report.PRICE_BANDS:
        if lo - 1e-9 <= at and (up or 1e9) <= hi:
            x = st.get(f"price|{band}|all", [0, 0, 0, 0])
            n, w, b = n + x[0], w + x[1], b + x[0] * x[3]
        at = up
    return name, n, w, b / n if n else 0


# Weaker picks test: S1 games (every pick system's games sit inside S1's) that also fit S2 or S6. Rules fixed on 2026-12-30, after the first 24 games, so games from WEAK_NEW on have to agree too.
#   Changed 2027-01-01, at 30 games: no decision before WEAK_DECIDE, on every game before WEAK_END (at least WEAK_N), because S2 and S6 did best in past Januaries.
#   One decision: down units at 1.91 overall and in the new games = "No bet". Up in both = "Cleared", the label goes. Otherwise "Split", the label stays.
WEAK_END, WEAK_DECIDE = "2027-02-01", "2027-02-02"
WEAK_N, WEAK_NEW, WEAK_MAIN, WEAK_BAD = 50, "2026-12-31", "ats_dog_9_15", {"low_vig_road_dog", "ats_road_dog_7_155"}


def weak_test(st, now=None):
    by = {}
    for i, L in (st.get("log") or {}).items():
        for tip, cv, team, _, _, game in L:
            by.setdefault((tip, game, team), {})[i] = cv
    main = sorted((k, v[WEAK_MAIN], bool(WEAK_BAD & set(v))) for k, v in by.items() if WEAK_MAIN in v)
    rec = lambda L: (sum(cv for _, cv, _ in L), sum(1 - cv for _, cv, _ in L))
    u = lambda x: 0.91 * x[0] - x[1]
    W = [x for x in main if x[2] and x[0][0] < WEAK_END]
    out = {"n": len(W), "weak": rec(W), "rest": rec([x for x in main if not x[2]]), "new": rec([x for x in W if x[0][0] >= WEAK_NEW])}
    out["u"] = {k: u(out[k]) for k in ("weak", "rest", "new")}
    if len(W) >= WEAK_N and (now or datetime.now(ET)).strftime("%Y-%m-%d") >= WEAK_DECIDE:
        a, b = out["u"]["weak"], out["u"]["new"]
        out["verdict"] = "No bet" if a < 0 and b < 0 else "Cleared" if a > 0 and b > 0 else "Split"
    return out


def wp(x):
    """A record with its win %: 9-15 (38%)."""
    return f"{x[0]}-{x[1]}" + (f" ({100 * x[0] / sum(x):.0f}%)" if sum(x) else "")


class Men:
    MODELS = (("ours", "Our model"), ("warren", "WarrenNolan"), ("haslam", "Haslametrics"))

    def __init__(self, now):
        import build_page as bp
        import model_calib
        import prices
        import systems
        import tags
        if not systems.read_stats() or not model_calib.read_stats():
            subprocess.run([sys.executable, "build_report.py"], capture_output=True, timeout=300)
        self.now, self.bp, self.sy, self.tg, self.mc = now, bp, systems, tags, model_calib
        self.st, self.calib, self.tstats = systems.read_stats(), model_calib.read_stats(), bp.read_tagstats()
        self.weak = weak_test(self.st)
        self.teams, self.books, self.px, self.proj = bp.read_teams(), bp.read_booklines(), prices.read_prices(), bp.read_projections()
        self.up = sorted(((s, t) for s, t in bp.read_tips().items() if t and t > now and s in self.teams), key=lambda x: x[1])
        self.began = began([(s, t) for s, t in bp.read_tips().items() if s in self.teams], now, lambda x: x[1])
        want, self.by = {s: t for s, t in self.up + self.began}, {}
        self.fk, self.frec, tips, old = {}, {}, bp.read_tips(), {}
        final = {r["slug"]: num(r["away_score"]) - num(r["home_score"]) for r in nba.read("results.csv") if num(r["away_score"]) is not None and num(r["home_score"]) is not None}
        points = {r["slug"]: num(r["away_score"]) + num(r["home_score"]) for r in nba.read("results.csv") if r["slug"] in final}
        for r in bp.read_rows():
            if r["slug"] in final and tips.get(r["slug"]) and r["market"] in ("spread", "total") and bp.num(r["line_a"]) is not None:
                t = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
                if t < tips[r["slug"]]:
                    old.setdefault((r["slug"], r["market"]), []).append((t, bp.num(r["line_a"])))
            if r["slug"] in want:
                r["t"] = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
                if r["t"] > want[r["slug"]] + timedelta(minutes=2):                          # nothing saved after tip
                    continue
                for k in ("bets_a", "bets_b", "money_a", "money_b"):
                    r[k] = bp.pct(r[k])
                self.by.setdefault(r["slug"], {}).setdefault(r["market"], []).append(r)
        self.fair, self.reads, self.hist, self.ml = fairprice.ncaab_packs(), {}, None, {}
        for (slug, mk), L in old.items():                                                         # each finished game's fast move, by kind, graded at the last line before tip
            j = self.jump(slug, mk, sorted(L))
            if j:
                first, x0, x1, now_, _, _ = j
                res = points[slug] - now_ if mk == "total" else -(final[slug] + now_)               # plus: the over, or the home side
                if res:
                    q = self.frec.setdefault(self.fast_group(mk, *j[:4]), [0, 0])
                    q[(res > 0) != (x1 > x0)] += 1

    def jump(self, slug, mk, L):
        """(open, from, to, now, time, open is real) for the latest big jump inside an hour, or None. L = [(time, number)] before tip."""
        big = self.tg.FAST_PTS[mk]
        J = [(x, y) for x, y in zip(L, L[1:]) if (y[0] - x[0]).total_seconds() / 60 <= self.tg.FAST_MIN and abs(y[1] - x[1]) >= big]
        if not J:
            return None
        op = num((self.px.get(slug) or {}).get("open_spread_away" if mk == "spread" else "open_total"))
        return (L[0][1] if op is None else op), J[-1][0][1], J[-1][1][1], L[-1][1], J[-1][1][0], op is not None

    def fast_group(self, mk, first, x0, x1, now):
        """Which record a jump belongs to: its direction when it's past the open, one group for the rest."""
        if fast_kind(first, x0, x1, now) != "Fast move":
            return mk, "not past the open"
        return mk, self.tg.side_dir(mk, (x1 > x0) if mk == "total" else (x1 < x0), now)

    def fast_tag(self, slug, mk, snaps, tip, x, A, H, name):
        """(box, chip, record) for the fast move tag."""
        j = self.jump(slug, mk, [(s["t"], s["line"]) for s in snaps if s["line"] is not None and s["t"] < tip])
        first, x0, x1, now_, at, real = j
        who = x["dir"] if mk == "total" else A if x["side_a"] else H
        k, say = fast_words(mk == "total", x["side_a"], first, x0, x1, now_, nba.t12(at), who, real)
        grp = self.fast_group(mk, *j[:4])
        w, l = self.frec.get(grp, (0, 0))
        self.fk[slug, mk] = (k, w, l)
        what = {"Over": "fast moves to the over", "Under": "fast moves to the under", "Favorite": "fast moves to favorites", "Underdog": "fast moves to underdogs"}.get(grp[1], f"{'totals' if mk == 'total' else 'spreads'} that bounced back or faded")
        few = " Too few games to trust yet." if w + l < FEW else ""
        box = f"<span><b>{k}: {E(who)}</b><br>{say}<br><b>{f'Past record of {what} {w}-{l} ({100 * w / (w + l):.0f}%).' if w + l else 'No past record yet.'}</b>{few}</span>"
        return box, (w / max(w + l, 1), chip(f"{k}, {name.lower()}", w, l, f"{k}: {who}", html.unescape(say), kind_=f". {what[0].upper() + what[1:]}"))

    def rec(self, i):
        r = self.st["records"][i]
        return r["back"][0] + r["fwd"][0], r["back"][1] + r["fwd"][1]

    def past_games(self):
        """Every finished game that fit a system: {system: covered} plus whether our model was on the system's side (None = no number)."""
        if self.hist is None:
            slug = {(t.isoformat(), f"{self.teams[s][0]} @ {self.teams[s][1]}"): s for s, t in self.bp.read_tips().items() if t and s in self.teams}
            by = {}
            for i, L in (self.st.get("log") or {}).items():
                for tip, cv, team, line, _, game in L:
                    g = by.setdefault((tip, game, team), {"cv": {}, "agree": None})
                    g["cv"][i] = cv
                    v = num(((self.proj.get(slug.get((tip, game))) or {}).get("ours") or {}).get("spread_away"))
                    away = line if game.startswith(team + " @ ") else -line                          # the line from the away team's side
                    if v is not None and round(v - away, 1):
                        g["agree"] = (v < away) == game.startswith(team + " @ ")
            self.hist = list(by.values())
        return self.hist

    def conflict(self, s, side, fits, ours):
        """What a pick from system s has against it: (losing systems on the same side, html for the card)."""
        G = [g for g in self.past_games() if s["id"] in g["cv"]]
        wl = lambda L: (sum(g["cv"][s["id"]] for g in L), sum(1 - g["cv"][s["id"]] for g in L))
        me, out = self.sy.tag(s), ""
        bad = [x for x in fits if x[0]["id"] != s["id"] and x[3] == side and x[1] + x[2] >= CLASH_N and x[1] < x[2]]
        T, tested = self.weak, {x[0]["id"] for x in bad} & WEAK_BAD
        if tested and T.get("verdict") == "Cleared":                                        # the test cleared these, so they no longer count against a pick
            bad = [x for x in bad if x[0]["id"] not in WEAK_BAD]
        if bad:
            ids = {x[0]["id"] for x in bad}
            a, b = wl([g for g in G if ids & set(g["cv"])]), wl([g for g in G if not ids & set(g["cv"])])
            names = [f"{self.sy.tag(x[0])} {wp((x[1], x[2]))}" for x in bad]
            names = ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1]
            who = "a losing system" if len(bad) == 1 else "losing systems"
            if tested and T["n"] and T.get("verdict") != "Cleared":
                more = "The test came out split, so the label stays." if "verdict" in T else f"{T['n']} games so far. If they're still losing after January 31, these become No bet."
                tail = " " + more
                out += f"<div class='v wn'><b>Weaker pick: the systems conflict</b>This side also fits {who}: {names}. Picks like this are {wp(T['weak'])}. System picks without them are {wp(T['rest'])}.{tail}</div>"
            else:
              out += (f"<div class='v wn'><b>Weaker pick: the systems conflict</b>This side also fits {who}: {names}. "
                    + (f"When {me} fits along with {'it' if len(bad) == 1 else 'any of them'}, it is {wp(a)}. In its other games it is {wp(b)}." if sum(a) else f"{me} hasn't fit along with {'it' if len(bad) == 1 else 'them'} in a finished game yet.") + "</div>")
        y, n = wl([g for g in G if g["agree"] is True]), wl([g for g in G if g["agree"] is False])
        if sum(y) + sum(n):
            now = None if ours is None else ours == side
            box = lambda r, t, on: f"<span class='c g{' now' if on else ''}'>{f'{100 * r[0] / sum(r):.0f}%' if sum(r) >= FEW else 'Too few'}<small>{r[0]}-{r[1]}, model {t}</small></span>"
            out += (f"<div class='ag'><h4>{me} when our model agrees or not</h4><div class='t two'>{box(y, 'agrees', now is True)}{box(n, 'disagrees', now is False)}</div>"
                    + (f"<p class='sub'>Outlined: this game. Our model {'agrees with' if now else 'is on the other side from'} {me}.</p>" if now is not None else "") + "</div>")
        return [self.sy.tag(x[0]) for x in bad], out

    def split_record(self, s):
        """Where a system's record comes from: our back test, the games since we added it, and what its source reports."""
        r = self.st["records"][s["id"]]
        one = lambda x: f"{x[0]}-{x[1]} ({100 * x[0] / sum(x):.0f}%)" if sum(x) else "none yet"
        src = re.findall(r"([\d.]+)%", self.sy.SRC_WIN.get(s["id"], ""))[:2]
        return (f"Back test {one(r['back'])}, since added {one(r['fwd'])}<br>"
                + (f"Source, not counted: {float(src[0]):.0f}% last year, {float(src[1]):.0f}% this year<br>" if len(src) == 2 else ""))

    def cells(self, s):
        r = self.st["records"][s["id"]]
        src = re.findall(r"([\d.]+)%", self.sy.SRC_WIN.get(s["id"], ""))[:2]
        C = [(f"{float(v):.0f}%", float(v) >= 52.4) for v in src] + [("\u2013", False)] * (2 - len(src))
        for a, b in (r["back"], r["fwd"]):
            C.append((pc(a, b) if a + b else "\u2013", a + b >= FEW and 100 * a / (a + b) >= 52.4))
        return "".join(f"<span class='n {'w' if ok else 'g'}'>{v}</span>" for v, ok in C)

    HEAD = "<span class='h'>Source<br>last yr</span><span class='h'>Source<br>this yr</span><span class='h'>Our<br>test</span><span class='h'>Since<br>added</span>"

    def lines(self, slug, tip, mk, P):
        A, H = self.teams[slug]
        sp, i = mk == "spread", 1 if mk == "spread" else 2
        snaps, p, bk = self.bp.prep(self.by.get(slug, {}).get(mk, [])), self.px.get(slug) or {}, self.books.get(slug) or {}
        line = num(p.get("spread_away" if sp else "total"))                                             # the priced line comes first, so price and line always match
        for v in (self.bp.ends(snaps)[1], num(bk.get("line_away" if sp else "total"))):
            line = v if line is None else line
        same = line is not None and num(p.get("spread_away" if sp else "total")) == line               # only use prices that belong to this line
        pa, ph = (dec(p.get(k)) if same else None for k in (("spread_away_price", "spread_home_price") if sp else ("over_price", "under_price")))
        lab = lambda s: "" if line is None else (f"{A} {nba.sgn(line)}" if s == "a" else f"{H} {nba.sgn(-line)}") if sp else f"{'Over' if s == 'a' else 'Under'} {line:g}"
        rows, S, name = [], {}, "Spread" if sp else "Total"
        for k, nm in self.MODELS:
            v = num(((self.proj.get(slug) or {}).get(k) or {}).get("spread_away" if sp else "proj_total"))
            if v is None:
                rows.append((nm, "No number yet", cell(), cell()))
                continue
            sub = (nba.by_text(A, H, v)[0].upper() + nba.by_text(A, H, v)[1:]) if sp else f"Says {v:.1f}"
            d = None if line is None else round(v - line, 1)
            if not d:
                rows.append((nm, sub, cell(), cell()))
                continue
            side = ("h" if d > 0 else "a") if sp else ("a" if d > 0 else "h")
            sub += likes(lab(side), d)
            w, l = (self.calib.get(f"{mk}|{k}|{self.mc._band(abs(d), self.mc.BANDS[mk])}") or [0, 0])[:2]
            whole = (self.calib.get(f"{mk}|{k}|all") or [0, 0])[:2]
            x = past_cell(w, l, (pa if side == "a" else ph) or 1.91, whole)
            tap = tappable(x)
            rows.append((nm, sub, tap if side == "a" else cell(), tap if side == "h" else cell(), self.detail(mk, k, nm, side, line, abs(d), lab(side))))
            S[k] = (side, w, l, whole)
        m = {"name": name, "a": lab("a"), "h": lab("h"), "pa": pa, "ph": ph, "rows": rows, "hd": "Side it likes, and its past win %" if line is not None else "Projections", "yes": False, "pick": "No bet", "st": "No bet", "tags": "", "fits": [], "codes": [], "chips": [], "num": line}
        # tags for this bet type, with how each has done
        c = self.tg.classify(mk, snaps, tip, self.proj.get(slug)) if snaps else None
        t = ""
        for x in (c or {}).get("tags", []):
            if x["code"] in ("mours", "mwarren", "mhaslam") or not x["card"]:                            # the model rows already show these
                continue
            if x["code"] == "fast":
                try:
                    box, small = self.fast_tag(slug, mk, snaps, tip, x, A, H, name)
                    t += box
                    m["codes"].append("fast")
                    m["chips"].append(small)
                    continue
                except Exception as e:                                                             # the plain tag shows instead
                    print("fast move words skipped:", repr(e)[:120])
            who = f"{x['dir']}" if not sp else lab("a" if x["side_a"] else "h")
            w, l = (self.tstats.get(x["key"]) or [0, 0])[:2]
            t += tag(f"{self.tg.TAGS[x['code']][2]}: {who}" + (f" ({x['detail']})" if x.get("detail") else ""), (w, l), x["code"])
            m["codes"].append(x["code"])
            nm = self.tg.TAGS[x["code"]][2]
            m["chips"].append((w / max(w + l, 1), chip(f"{nm}, {name.lower()}", w, l, f"{nm}: {who}", MEAN[x["code"]], kind_={"Favorite": " on favorites", "Underdog": " on underdogs", "Over": " on overs", "Under": " on unders"}.get(x["dir"], ""))))
        sysrow, best, F, FS = "", None, [], []
        if sp and line is not None:
            for s in self.sy.SYSTEMS:
                e = self.sy.evaluate(s, line, A, H, self.sy._conf(bk.get("conf")), self.sy._last(self.st), p)
                if e["state"] != "fit":
                    continue
                w, l = self.rec(s["id"])
                price = self.sy._dec(e["price"])
                F.append((self.sy.tag(s), w, l))
                FS.append((s, w, l, "a" if e["side"] == "away" else "h"))
                m["chips"].append((2, chip(self.sy.tag(s), w, l, f"{self.sy.tag(s)}: {e['team']} {nba.sgn(e['line'])}", s["name"] + ".", True, self.split_record(s))))
                sysrow += f"<span><b>{self.sy.tag(s)}</b> {E(s['short'])}</span>{self.cells(s)}"
                if clears(w, l, price) and (best is None or w / (w + l) > best[1] / (best[1] + best[2])):
                    best = (s, w, l, e, price)
        m["fits"] = [x[0] for x in F]
        m["tags"] = (f"<div class='sy'><span class='l'>Fits {len(F)} system{'' if len(F) == 1 else 's'}</span>{self.HEAD}{sysrow}</div>" if F else "") + (f"<div class='tg'>{t}</div>" if t else "")
        ch = chart([{"ts": s["t"].strftime("%Y-%m-%d %H:%M:%S"), "v": s["line"], "b": s["bets"], "m": s["money"]} for s in snaps] + ([{"ts": p["last_seen_et"], "v": line, "b": snaps[-1]["bets"], "m": snaps[-1]["money"]}] if same and p.get("last_seen_et") else []), "v", "b", "m", *((A, H) if sp else ("Over", "Under")), mk, None, "ScoresAndOdds hasn't posted bets or money yet", juice=JU.get(("NCAAB", slug, mk))) if snaps else ""
        if line is None:
            return fold_waiting(m), ch
        if best and self.weak.get("verdict") == "No bet" and any(x[0]["id"] in WEAK_BAD and x[3] == ("a" if best[3]["side"] == "away" else "h") for x in FS):
            stop, best = f"Fits {self.sy.tag(best[0])}, but also a losing system. Those picks went {wp(self.weak['weak'])} through January, so we pass on them.", None
        else:
            stop = ""
        if best:
            s, w, l, e, price = best
            side = "a" if e["side"] == "away" else "h"
            pick = f"{e['team']} {nba.sgn(e['line'])}"
            bad, extra = self.conflict(s, side, FS, S["ours"][0] if "ours" in S else None)
            log_pick(P, self.now, sport="NCAAB", game=f"{A} @ {H}", bet="Spread", side=side, pick=pick, line=f"{e['line']:g}", price=f"{price:.2f}", need=f"{need(price):.1f}", why=f"{self.sy.tag(s)} {w}-{l}", tip=tip.strftime("%Y-%m-%d %H:%M"), ref=slug)
            row = P[f"{slug}|Spread"]
            if bad and CLASH not in row["why"] and row["side"] == side:                                 # marked once, before tip, so weaker picks keep their own record
                row["why"] += f"{CLASH} {' '.join(bad)}"
            n = sum(x[0] == side for x in S.values())
            why = f"System {self.sy.tag(s)} wins {100 * w / (w + l):.0f}% in our records ({w}-{l}, back test plus games since we added it). This price needs {need(price):.0f}%." + (f" {n} of {len(S)} models lean the same way." if S else "")
            return {**m, "yes": True, "st": "Take, weaker" if bad else "Take", "extra": extra, "pick": f"Take {pick} at {price:.2f}", "why": why, "till": f"Good from {nba.sgn(max(s['lo'], 0.5))} to {nba.sgn(s['hi'])}, down to a price of {worst_price(w, l):.2f}."}, ch
        good = [f"{nm} ({S[k][1]}-{S[k][2]})" for k, nm in self.MODELS if k in S and all(clears(*x, (pa if S[k][0] == "a" else ph) or 1.91) for x in (S[k][1:3], S[k][3]))]
        if stop:
            why = stop
        elif F:
            b = max(F, key=lambda x: (x[1] + x[2] >= MIN_N, x[1] / max(x[1] + x[2], 1)))
            why = f"Fits {b[0]}, but its {b[1]}-{b[2]} record " + ("has fewer than 100 games." if b[1] + b[2] < MIN_N else "doesn't clear this price.")
        elif good:
            why = f"{' and '.join(good)} {'has' if len(good) == 1 else 'have'} won enough at this distance, but men's model records haven't held up in our tests, so they don't make picks."
        else:
            why = "No system fits, and no model has won enough at this distance." if sp else "No model has won enough at this distance."
        old = P.get(f"{slug}|{name}")
        if old:
            why = f"{old['pick']} at {old['price']} was a pick at {nba.t12(datetime.strptime(old['seen'], '%Y-%m-%d %H:%M'))}. " + why
        return {**m, "why": why, "pick": "No bet now" if old else "No bet", "st": "No bet now" if old else "No bet"}, ch

    def money(self, slug):
        A, H = self.teams[slug]
        mk = self.by.get(slug, {})
        L = [x for x in self.bp.prep(mk.get("moneyline", [])) if x["line"] is not None and x["line_b"] is not None]
        sp = self.bp.prep(mk.get("spread", []))
        flip = bool(L and sp and L[-1]["a"] != sp[-1]["a"] and L[-1]["b"] == sp[-1]["a"])                 # some money line blocks list the home team first
        bk = self.books.get(slug) or {}
        pa, ph = (L[-1]["line"], L[-1]["line_b"]) if L else (bk.get("ml_away"), bk.get("ml_home"))
        if flip:
            pa, ph = ph, pa
        rows = [{"ts": x["t"].strftime("%Y-%m-%d %H:%M:%S"), "v": x["line_b"] if flip else x["line"], "b": None if x["bets"] is None else 100 - x["bets"] if flip else x["bets"], "m": None if x["money"] is None else 100 - x["money"] if flip else x["money"]} for x in L]
        z = (L[0]["line"], L[0]["line_b"]) if L else (bk.get("first_ml_away"), bk.get("first_ml_home"))
        self.ml[slug] = (*(dec(x) for x in (z[::-1] if flip else z)), dec(pa), dec(ph))
        mine = num(((self.proj.get(slug) or {}).get("ours") or {}).get("spread_away"))
        return money_line(A, H, dec(pa), dec(ph), fairprice.above(mine, 0, self.fair["spread"])), chart(rows, "v", "b", "m", A, H, "price", None, "ScoresAndOdds hasn't posted bets or money yet") if rows else ""

    def top_reads(self, slug, tip, M):
        import glance
        import ml_report
        import model_pair
        hits, mk = [], self.by.get(slug, {})
        try:
            glance.build({m: self.bp.prep(mk[m]) for m in mk}, tip, self.proj.get(slug), self.teams[slug], self.tstats, model_pair.read_stats(), ml_report.read_stats(), self.calib, hits)
        except Exception as e:
            print("top reads skipped:", repr(e)[:100])
        for h in hits:
            if h["be"] is not None:                                                                    # money line price groups: too small to stand out, see price_group
                continue
            lab = re.sub(r"<[^>]+>", "", re.sub(r"\s\d+(?:\.\d+)?(?: off)?(?=\s\(|$)", "", h["label"]))
            lab = re.sub(r"[^\w\s()+\-.,%/'&:]", "", lab).strip()
            kind, who = h["ctx"].split()[0], html.unescape(re.sub("<[^>]+>", "", str(h["side"]))).strip()
            fk = self.fk.get((slug, kind.lower())) if lab.startswith("Fast move") else None
            if fk:                                                                                     # its record is split now: only a jump past the open can stand out
                k, w, l = fk
                if k != "Fast move" or w + l < FEW or 100 * w / (w + l) < 52.4:
                    continue
                h = {**h, "w": w, "l": l, "pct": 100 * w / (w + l)}
            m = M[{"Spread": 0, "Total": 1}.get(kind, 2)][0]                                            # say the number and price, not only the side
            for side, p in (("a", m["pa"]), ("h", m["ph"])):
                if m[side] and m[side].lower().startswith(who.lower()):
                    who = m[side] + (f" at {p:.2f}" if p else "")
                    break
            self.reads.setdefault((kind, lab, h["w"], h["l"]), []).append((h, slug, tip, who))

    def detail(self, mk, k, nm, side, line, d, who):
        B = self.mc.BANDS[mk]
        return full_record(mk, nm, side, line, who, [b for b, _ in B], self.mc._band(d, B), lambda b, x: (self.calib.get(f"{mk}|{k}|{b}|{x}") or [0, 0])[:2])

    def model_tags(self, slug, tip, M):
        """The deeper tags from the current page: models far from the line, models agreeing, and past games at this price.
        The numbers come from the same code as the current page (glance.py), read at the line shown on the card."""
        import glance
        import ml_report
        import model_pair
        mk, bk, (A, H), got = self.by.get(slug, {}), self.books.get(slug) or {}, self.teams[slug], []
        by = {m: self.bp.prep(mk[m]) for m in mk}
        for i, (name, k0, k1) in enumerate((("spread", "first_line_away", "line_away"), ("total", "first_total", "total"))):
            m = M[i][0]
            if name not in by and bk:
                by[name] = self.bp._bsnaps(bk, k0, k1, A, H) or []
            if by.get(name) and m.get("num") is not None and by[name][-1]["line"] != m["num"]:
                by[name] = by[name] + [{**by[name][-1], "line": m["num"]}]
        real = glance._tr
        try:
            glance._tr = lambda label, side, w, l, note="": got.append((glance._CTX.split()[0], label, html.unescape(side), w, l)) or ""
            glance.build({m: x for m, x in by.items() if x and m != "moneyline"}, tip, self.proj.get(slug), (A, H), self.tstats, model_pair.read_stats(), {}, self.calib, [])
        except Exception as e:
            print("model tags skipped:", repr(e)[:100])
        finally:
            glance._tr = real
        for i, market in enumerate(("Spread", "Total")):
            m, rows = M[i][0], ""
            for mkt, label, who, w, l in got:
                if mkt != market or label[0] not in "\U0001F91D\U0001F3AF":                    # split tags and single-model distances are already on the card
                    continue
                side = next((x for x in ("a", "h") if m[x].lower().startswith(who.lower())), "")
                fav = m.get("num") and (m["num"] < 0) == (side == "a")
                kind_ = f"on {who.lower()}s" if i else "on favorites" if fav else "on underdogs"
                if label[0] == "\U0001F4CA":
                    nm = f"{re.sub(r' [0-9.]+$', '', label[2:])} {4 if i else 3}+ points off"
                    text = f"This model is {4 if i else 3}+ points from the line, toward this side."
                elif label[0] == "\U0001F3AF":
                    nm, text = "All 3 models agree", "Our model, WarrenNolan and Haslametrics are all on this side of the line."
                else:
                    gap = re.search(r"closer one (.+) off", label)
                    nm = "WarrenNolan and Haslametrics agree" + (f", closer one {gap[1]} off" if gap else "")
                    text = "Both models are on this side of the line." + (" The distance is for whichever one is closer to it." if gap else "")
                n = w + l
                good = n >= FEW and 100 * w / n >= 52.4
                rows += (f"<div class='row'><span><b>{E(nm)}</b><span>{E(m[side] if side else who)}, record {kind_}</span></span><em class='mt{' w' if good else ''}'>{f'{100 * w / n:.0f}%' if n else 'New'}"
                         f"<span>{f'{w}-{l}' if n else 'no games'}{', few' if 0 < n < FEW else ''}</span></em></div>")
            if rows:
                m["tags"] += f"<div><b style='font-size:14px'>When models agree</b><p class='sub' style='margin-bottom:8px'>How this side has done in past games like this. Green is 52.4% or better, over 30+ games.</p>{rows}</div>"
        # money line: every past side at about this price
        rows = ""
        try:
            st = ml_report.read_stats()
            for x in ml_report.side_records(by["moneyline"], tip, {"a": 1, "h": 0}) if by.get("moneyline") else ():
                band, n, w, be = price_group(st, x["close"])
                if n:
                    good = n >= MIN_N and 100 * w / n - be >= max(CUSHION, TEST_Z * 100 * (w / n * (1 - w / n) / n) ** 0.5)
                    rows += f"<div class='row'><span><b>{E(A if x['away'] else H)} at {x['close']:.2f}</b><span>Teams priced {band}, needed {be:.0f}%</span></span><em class='mt{' w' if good else ''}'>{100 * w / n:.0f}%<span>{w}-{n - w}</span></em></div>"
        except Exception as e:
            print("price tags skipped:", repr(e)[:100])
        if rows:
            M[2][0]["tags"] = f"<div><b style='font-size:14px'>Past games at this price</b><p class='sub' style='margin-bottom:8px'>How often teams at about this price won. Green needs 100+ games and more wins than luck would likely explain.</p>{rows}</div>"

    def fade_update(self):
        """Save, change or drop each upcoming game's fade bet at the current line, then grade the finished ones."""
        for slug, tip in self.up:
            bk, p, key = self.books.get(slug) or {}, self.px.get(slug) or {}, f"{slug}|Fade3"
            at = num(p.get("spread_away"))
            line = at if at is not None else num(bk.get("line_away"))
            says = [num(((self.proj.get(slug) or {}).get(k) or {}).get("spread_away")) for k, _ in self.MODELS]
            if line is None or None in says or len(says) != 3:
                continue
            d = [round(line - x, 1) for x in says]                                        # plus: the model likes the away side
            if not (min(d) > 0 or max(d) < 0):
                FADES.pop(key, None)
                continue
            A, H = self.teams[slug]
            side = "h" if d[0] > 0 else "a"
            price = (dec(p.get("spread_home_price" if side == "h" else "spread_away_price")) if at is not None else None) or 1.909
            mine = -line if side == "h" else line
            FADES[key] = {"key": key, "seen": self.now.strftime("%Y-%m-%d %H:%M"), "sport": FADE3, "game": f"{A} @ {H}", "bet": "Spread", "side": side, "pick": f"{H if side == 'h' else A} {nba.sgn(mine)}", "line": f"{mine:g}",
                          "price": f"{price:.3f}", "need": f"{need(price):.1f}", "why": "all three liked the other side", "tip": tip.strftime("%Y-%m-%d %H:%M"), "ref": slug, "result": ""}
        grade(FADES, {}, {})

    def tests_on(self, slug):
        """Every test this game fits, as TEST buttons for the top of its card."""
        if FROZEN[0]:
            return ""
        A, H = self.teams[slug]
        rec = lambda t: (t["w"], t["n"] - t["w"])
        out = []
        x = self.jan_fit(slug)
        if x:
            out.append(("s", x[0], test_tag("January road underdog", x[0], x[1], JAN_PAST[0][2], rec(self.jan()), "In January, take the road team in a conference game when it gets 9.5 to 12.5 points.",
                            "Skip it below +9.5 or above +12.5.", "It won in both past Januaries, but lost in the other months.")))
        r = FADES.get(f"{slug}|Fade3")
        if r and not r["result"]:
            out.append(("s", r["pick"], test_tag("Fade all three", r["pick"], float(r["price"]), FADE_PAST["all"], rec(fade_test()), f"All three models like {A if r['side'] == 'h' else H}, so this takes the other side.",
                            "Skip it if the models stop agreeing. This button goes away when they do.", "Almost all of the past record is from December. A rough check of past Januaries came out about even.")))
        x = self.neut_fit(slug)
        if x and self.neut()[1]:
            out.append(("s", x[0], test_tag("Neutral-site underdog", x[0], x[1], NEUT_PAST["all"], rec(self.neut()[1]), f"{x[3]} is favored at a neutral site and played {'the day before' if x[4] == 1 else '2 days earlier'}. This takes the underdog.",
                            "Skip it if the favorite changes.", "In conference tournaments from 2022 to 2024, this went 108-115, so the past record may be too good.")))
        for k, pick, price in self.march_fit(slug):
            T = MARCH[k]
            out.append(("t" if k == "mund" else "m", pick, test_tag(T["name"], pick, price, T["past"][0][2], rec(self.march()[k]), T["rule"], T["skip"], T["know"], T["floor"])))
        return join_tests(out)

    def neut(self):
        """({upcoming neutral-site game: (road team's days since its last game, home team's)}, the test so far), or empty ones if anything goes wrong."""
        if hasattr(self, "_neut"):
            return self._neut
        self._neut = {}, None
        try:
            import ncaab_model as nm
            G = [s for s, t in self.up if (self.books.get(s) or {}).get("neutral") == "1" and t.strftime("%Y-%m-%d") >= NEUT_START]
            out = {}
            if G:
                ids, days = nm.Names(nba.read("season_teams.csv")), {}
                for r in nba.read("season_games.csv"):
                    if r["date_et"] >= "2026-11-01":
                        for t in (r["away_id"], r["home_id"]):
                            days.setdefault(t, set()).add(r["date_et"][:10])
                for s, t in self.bp.read_tips().items():                                            # games the season log doesn't have yet, like tonight's
                    if t and s in self.teams and self.now - timedelta(days=4) < t:
                        for x in self.teams[s]:
                            days.setdefault(ids.id(x), set()).add(t.strftime("%Y-%m-%d"))
                tip = dict(self.up)
                for s in G:
                    day, f = tip[s].strftime("%Y-%m-%d"), []
                    for x in self.teams[s]:
                        prev = max((d for d in days.get(ids.id(x), ()) if d < day), default=None) if ids.id(x) else None
                        f.append((datetime.strptime(day, "%Y-%m-%d") - datetime.strptime(prev, "%Y-%m-%d")).days if prev else None)
                    out[s] = tuple(f)
            self._neut = out, neut_test()
        except Exception as e:                                                                     # the test never stops the page
            print("neutral-site test skipped:", repr(e)[:160])
        return self._neut

    def neut_fit(self, slug):
        """(pick, price, size of spread, favorite, days since its last game) when this game fits, else None."""
        f = None if FROZEN[0] else self.neut()[0].get(slug)
        if not f:
            return None
        bk, p = self.books.get(slug) or {}, self.px.get(slug) or {}
        at = num(p.get("spread_away"))
        line = at if at is not None else num(bk.get("line_away"))
        if not line or f[0 if line < 0 else 1] not in (1, 2):
            return None
        A, H = self.teams[slug]
        price = dec(p.get("spread_home_price" if line < 0 else "spread_away_price")) if at is not None else None
        return f"{H if line < 0 else A} {nba.sgn(abs(line))}", price, abs(line), A if line < 0 else H, f[0 if line < 0 else 1]

    def jan(self):
        if not hasattr(self, "_jan"):
            try:
                self._jan = jan_test(self.now)
            except Exception as e:                                                                 # the test never stops the page
                print("January test skipped:", repr(e)[:160])
                self._jan = None
        return self._jan

    def jan_games(self):
        """Every January conference game ahead, for the private page to check at its own numbers."""
        import systems
        return [s for s, t in self.up if JAN_START <= t.strftime("%Y-%m-%d") < JAN_END and systems.conf_same(*self.teams[s]) is True] if self.jan() else []

    def jan_fit(self, slug):
        """(pick, price or None) when this game fits, else None."""
        tip = dict(self.up).get(slug)
        if FROZEN[0] or not self.jan() or not tip or not JAN_START <= tip.strftime("%Y-%m-%d") < JAN_END:
            return None
        bk, p = self.books.get(slug) or {}, self.px.get(slug) or {}
        at = num(p.get("spread_away"))
        line, price = (at, dec(p.get("spread_away_price"))) if at is not None else (num(bk.get("line_away")), None)
        A, H = self.teams[slug]
        return (f"{A} {nba.sgn(line)}", price) if jan_fits(A, H, line, price) else None

    def march(self):
        if not hasattr(self, "_march"):
            try:
                self._march = march_tests(self.now)
            except Exception as e:                                                                 # the tests never stop the page
                print("March tests skipped:", repr(e)[:160])
                self._march = {}
        return self._march

    def march_fit(self, slug):
        """[(test, pick, price or None)] for the two March tests."""
        tip, bk, p = dict(self.up).get(slug), self.books.get(slug) or {}, self.px.get(slug) or {}
        if FROZEN[0] or not tip or not MARCH_START <= tip.strftime("%Y-%m-%d") < MARCH_END or not self.march():
            return []
        st = march_stage(bk.get("note") or "", bk.get("conf"), bk.get("neutral"))
        A, H = self.teams[slug]
        tot = num(p.get("total")) if num(p.get("total")) is not None else num(bk.get("total"))
        at = num(p.get("spread_away")) if num(p.get("spread_away")) is not None else num(bk.get("line_away"))
        out = []
        if march_under(st, tot):
            out.append(("mund", f"Under {tot:g}", dec(p.get("under_price")) if num(p.get("total")) is not None else None))
        if march_fav(st, at):
            z = self.ml.get(slug) or (None,) * 4
            out.append(("mfav", f"{A if at < 0 else H} to win", z[2 if at < 0 else 3]))
        return out

    def march_games(self):
        """{game: 'conf' or 'ncaa'} for the March games ahead, for the private page to check at its own numbers."""
        out = {}
        for s, t in self.up:
            bk = self.books.get(s) or {}
            st = march_stage(bk.get("note") or "", bk.get("conf"), bk.get("neutral"))
            if st and MARCH_START <= t.strftime("%Y-%m-%d") < MARCH_END:
                out[s] = st
        return out

    def march_list(self):
        L = [(k, self.sy.gid(" @ ".join(self.teams[s])), pick, " @ ".join(self.teams[s]), when, p) for s, when in self.up for k, pick, p in self.march_fit(s)]
        return march_cards(MARCH, self.march(), L, self.now)

    def jan_list(self):
        t = self.jan()
        if not t or self.now.strftime("%Y-%m-%d") >= "2027-02-08":
            return ""
        L = [(s, when, x) for s, when in self.up for x in [self.jan_fit(s)] if x]
        rows = "".join(f"<a class='row' href='#{self.sy.gid(' @ '.join(self.teams[s]))}'><span><b>{E(x[0])}</b><span>{E(' @ '.join(self.teams[s]))} \u00b7 {nba.t12(when)}</span></span><em>{f'{x[1]:.2f}' if x[1] else ''}</em></a>" for s, when, x in L)
        if len(L) > 5:
            rows = f"<details><summary>{len(L)} games right now</summary><div>{rows}</div></details>"
        over = self.now.strftime("%Y-%m-%d") >= JAN_END
        return ("<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>January road underdog</h2><p class='sub'>" + JAN_RULE + " In testing, not picks.</p>"
                + (f"<div>{rows}</div>" if rows else "" if over else "<p>No game fits right now.</p>")
                + (f"<p><b>Test result: {t['verdict']}.</b></p>" if "verdict" in t else "" if over else "<p class='sub'>More games show up here as their lines are posted.</p>") + jan_rows(t) + "</section></div>")

    def neut_bars(self):
        """What the private page needs to check the same rule at its own prices."""
        F, t = self.neut()
        if not t:
            return ""
        return "<!--bars " + __import__("json").dumps({"tests": {"price": OV_PRICE, "neut": NEUT_PAST["all"][:2], "jan": JAN_PAST[0][2][:2], **{k: T["past"][0][2][:2] for k, T in MARCH.items()}}, "march": self.march_games(), "sizes": [[*b[:3], *b[3]] for b in NEUT_SIZE], "form": {s: form_short(self.sy.gid(" @ ".join(self.teams[s]))) for s, _ in self.up if form_short(self.sy.gid(" @ ".join(self.teams[s])))}, "jan": {"line": JAN_LINE, "games": self.jan_games()}, "neut": {"start": NEUT_START, "games": {s: f for s, f in F.items() if {1, 2} & set(f)}}}) + "-->"

    def neut_list(self):
        t = self.neut()[1]
        if not t:
            return ""
        L = [(s, when, x) for s, when in self.up for x in [self.neut_fit(s)] if x]
        rows = "".join(f"<a class='row' href='#{self.sy.gid(' @ '.join(self.teams[s]))}'><span><b>{E(x[0])}</b><span>{E(' @ '.join(self.teams[s]))} \u00b7 {nba.t12(when)}</span></span><em>{f'{x[1]:.2f}' if x[1] else ''}</em></a>" for s, when, x in L)
        if len(L) > 5:
            rows = f"<details><summary>{len(L)} games right now</summary><div>{rows}</div></details>"
        end = f"Test result: {t['verdict']}." if "verdict" in t else f"{t['n']} of {NEUT_N}."
        size = "".join(f"<span class='l'><b>{'Getting ' + b[2]}</b></span>{cell(f'{100 * b[3][0] / sum(b[3]):.0f}%', f'{b[3][0]}-{b[3][1]}', 'g')}{cell(f'{100 * v[0] / sum(v):.0f}%' if sum(v) else chr(8211), f'{v[0]}-{v[1]}', 'g')}" for b in NEUT_SIZE for v in [t["by"][b[2]]])
        return ("<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>Neutral-site underdog</h2><p class='sub'>" + NEUT_RULE + " In testing, not picks.</p>"
                + (f"<div>{rows}</div>" if rows else "<p>No game fits right now. Most come in March and November.</p>") + f"<div class='t'><span></span><b>Past games</b><b>New games</b>{size}</div>"
                + f"<p class='sub'>Past games: {wp(NEUT_PAST['all'][:2])}. New games: {wp((t['w'], t['n'] - t['w'])) + f", {t['u'] if abs(t['u']) >= 0.05 else 0:+.1f} units" if t['n'] else 'none finished yet'}, {end} Every size counts in the test.</p></section></div>")

    def fade_list(self):
        L = [FADES[f"{s}|Fade3"] for s, _ in self.up if f"{s}|Fade3" in FADES]
        rows = "".join(f"<a class='row' href='#{self.sy.gid(r['game'])}'><span><b>{E(r['pick'])}</b><span>{E(r['game'])} \u00b7 {nba.t12(datetime.strptime(r['tip'], '%Y-%m-%d %H:%M'))}</span></span><em>{float(r['price']):.2f}</em></a>" for r in L)
        if len(L) > 5:
            rows = f"<details><summary>{len(L)} games right now</summary><div>{rows}</div></details>"
        t = fade_test()
        end = f"Test result: {t['verdict']}." if "verdict" in t else f"{t['n']} of {FADE_N}."
        return ("<div class='list' style='margin-top:12px'><section class='card' style='gap:10px'><h2>Fade all three</h2><p class='sub'>Our model, WarrenNolan and Haslametrics all like one side of the spread. This is the other side. In testing, not picks.</p>"
                + (f"<div>{rows}</div>" if rows else "<p>No game fits right now.</p>") + f"<p class='sub'>Past games: {wp(FADE_PAST['all'][:2])}. New games: {wp((t['w'], t['n'] - t['w'])) + f", {t['u'] if abs(t['u']) >= 0.05 else 0:+.1f} units" if t['n'] else 'none finished yet'}, {end}</p></section></div>")

    def cards(self, P):
        """[(tip, has a pick, html)]"""
        out = []
        self.nfit = 0
        if not FROZEN[0]:
            try:
                self.fade_update()
            except Exception as e:                                                                 # the test never stops the page
                print("fade test skipped:", repr(e)[:160])
        for slug, tip in self.up:
            A, H = self.teams[slug]
            M = [self.lines(slug, tip, "spread", P), self.lines(slug, tip, "total", P), self.money(slug)]
            if M[0][0]["st"] == M[1][0]["st"] == "Waiting":
                continue
            self.top_reads(slug, tip, M)
            self.model_tags(slug, tip, M)
            M = no_splits(M)
            try:
                tests = self.tests_on(slug)
            except Exception as e:                                                                 # the tests never stop the page
                print("test buttons skipped:", repr(e)[:160])
                tests = ""
            fits, codes = M[0][0]["fits"], set(M[0][0]["codes"] + M[1][0]["codes"])
            self.nfit += bool(fits)
            yes = any(m["yes"] for m, _ in M)
            keys = ["all"] + ["pick"] * yes + ["sys"] * bool(fits) + ["rev"] * ("reverse" in codes) + ["tag"] * bool(codes) + ["test"] * bool(tests)
            marks = "".join(x[1] for x in sorted(M[0][0]["chips"] + M[1][0]["chips"], key=lambda x: -x[0]))
            name = f"{A} @ {H}"
            mk = self.by.get(slug, {})
            args = (slug, mk, tip, self.proj.get(slug), self.teams, self.books)
            more = (self.bp.tt_block(*args) + self.bp.h1_block(slug, tip, self.teams, self.books) + self.bp.trend_block(*args)).replace("\U0001F552 ", "").replace("\U0001F4C8 ", "")
            out.append((tip, yes, card(self.sy.gid(name), name, nba.t12(tip), with_moves(M, self.moved(slug, M)), f"<a class='btn' href='{KALSHI_M}#{self.sy.gid(name)}'>Kalshi money (private)</a><details><summary>Team totals, first half and trends</summary>{more or '<p>Nothing saved for this game yet.</p>'}</details>",
                                       f"<div class='bd'>{marks}<p class='bx' hidden></p></div>" if marks else "", keys, (tip.date() - self.now.date()).days, tests=tests)))
        return out

    def moved(self, slug, M):
        A, H = self.teams[slug]
        p, bk = self.px.get(slug) or {}, self.books.get(slug) or {}

        def start(o, f, mk):
            if num(p.get(o)) is not None:
                return num(p[o]), "Open"
            L = self.bp.prep(self.by.get(slug, {}).get(mk, []))
            v = next((x["line"] for x in L if x["line"] is not None), None)
            return (v if v is not None else num(bk.get(f))), "First seen"
        (s, sl), (t, tl) = start("open_spread_away", "first_line_away", "spread"), start("open_total", "first_total", "total")
        return moves(A, H, (s, M[0][0].get("num"), sl), (t, M[1][0].get("num"), tl), self.ml.get(slug),
                     ju=[juice_row("NCAAB", slug, k, M[i][0].get("num"), A, H) for i, k in enumerate(("spread", "total"))])

    def table(self):
        n = {}
        for slug, tip in self.up:
            bk, p = self.books.get(slug) or {}, self.px.get(slug) or {}
            raw = num(p.get("spread_away")) if num(p.get("spread_away")) is not None else num(bk.get("line_away"))
            for s in self.sy.SYSTEMS if raw is not None else ():
                if self.sy.evaluate(s, raw, *self.teams[slug], self.sy._conf(bk.get("conf")), self.sy._last(self.st), p)["state"] == "fit":
                    n[s["id"]] = n.get(s["id"], 0) + 1
        o = ""
        for s in self.sy.SYSTEMS:
            k, (w, l) = n.get(s["id"], 0), self.rec(s["id"])
            o += (f"<details class='sr'><summary><div class='sy'><span><b>{self.sy.tag(s)}</b> <b style='color:{'#1a5a3e' if k else '#66736c'}'>{f'{k} game' + ('' if k == 1 else 's') if k else 'no games'}</b><br>{E(s['short'])}</span>{self.cells(s)}</div></summary>"
                  f"<p>{E(s['name'])}. {self.split_record(s)}Together {w}-{l}. {E(s['src'])}</p></details>")
        return f"<div class='list' style='margin-top:14px'><section class='card' style='gap:8px'><h2>Systems</h2><p class='sub'>Green is 52.4% or better. Our own boxes also need 30 games. Tap a row for the rule and its history.</p><div class='sy'><span></span>{self.HEAD}</div><div>{o}</div></section></div>"

    def reads_card(self):
        o = ""
        for (kind, lab, w, l), v in sorted(self.reads.items(), key=lambda x: -x[1][0][0]["pct"])[:8]:
            L = "".join(f"<a class='row' href='#{self.sy.gid(' @ '.join(self.teams[s]))}'><span><b>{E(' @ '.join(self.teams[s]))}</b><span>{nba.t12(t)}</span></span><em>{E(who)}</em></a>" for h, s, t, who in v)
            o += f"<details class='sr'><summary><div class='row' style='border:0;padding:6px 0'><span><b>{E(kind)}: {E(lab)}</b><span>{len(v)} game{'' if len(v) == 1 else 's'}, needs {v[0][0]['be'] or 52.4:.0f}%</span></span><em>{w}-{l} ({v[0][0]['pct']:.0f}%)</em></div></summary>{L}</details>"
        return (f"<div class='list' style='margin-top:12px'><section class='card' style='gap:8px'><h2>Top reads</h2><p class='sub'>Tag records that stand out, 30+ games. They aren't picks: with this many checked, some look good by luck.</p>"
                f"<div>{o or '<p>Nothing stands out right now.</p>'}</div></section></div>")

    def body(self, P, C, late=()):
        n = sum(y for _, y, _ in C)
        w, l, u = tally(P, "NCAAB")
        L = sorted(C, key=lambda x: (not x[1], x[0]))
        return (tiles((len(C), "Games with a line"), (n, "Pick right now" if n == 1 else "Picks right now"), record_tile(P, "NCAAB"), (self.nfit, "Games that fit a system")) + f"<div class='list' style='margin-top:12px'><a class='btn' href='{KALSHI_M}'>Kalshi tracker (private)</a></div>" + self.table() + self.march_list() + self.jan_list() + self.fade_list() + self.neut_list() + self.neut_bars() + self.reads_card()
                + sec("Games", "Picks first, then by start time. Tap a tag to see what it means. Tap a bet type to open a game, and again to close it.")
                + finder((("all", "All"), ("pick", "Picks"), ("sys", "Fits a system"), ("test", "In testing"), ("rev", "Reverse move"), ("tag", "Has a tag")), self.now, "".join(h for _, _, h in L), late=late))


class Women:
    def __init__(self, now):
        import wbb_tracker as wt
        self.now, self.wt, self.rows = now, wt, wt.read(wt.GAMES)
        self.L = wt.past(self.rows)
        try:
            self.log = __import__("json").load(open(wt.STATE)).get("lines", {})
        except Exception:
            self.log = {}
        self.fair = fairprice.pack([(r["m"], r["close"], r["mar"]) for r in self.L])
        self.up = sorted((r for r in self.rows if datetime.fromisoformat(r["tip"]) > now), key=lambda r: r["tip"])
        self.began = began(self.rows, now, lambda r: datetime.fromisoformat(r["tip"]).astimezone(ET))

    def dist(self, mk, k):
        a, b = {"spread": ("m" if k == "our" else "wm", "close"), "total": ("t" if k == "our" else "wt", "ctot")}[mk]
        return by_distance(mk, [(r.get(a), r.get(b), r["mar" if mk == "spread" else "tot"]) for r in self.L], self.wt.BANDS, lambda g: round(g, 1))

    def band(self, mk, k, g):
        lo, hi = next((x, y) for _, x, y in self.wt.BANDS if x <= round(g, 1) < y)
        a, b = {"spread": ("m" if k == "our" else "wm", "close"), "total": ("t" if k == "our" else "wt", "ctot")}[mk]
        return self.wt.wl(self.L, a, b, "mar" if mk == "spread" else "tot", lo, hi)

    def lines(self, r, mk, P):
        A, H, sp = r["away"], r["home"], mk == "spread"
        line, pa, ph = num(r[mk]), *(dec(r[k]) for k in (("px_away", "px_home") if sp else ("px_over", "px_under")))
        lab = lambda s, x=line: "" if x is None else (f"{A} {nba.sgn(x)}" if s == "a" else f"{H} {nba.sgn(-x)}") if sp else f"{'Over' if s == 'a' else 'Under'} {x:g}"
        rows, S, name = [], {}, "Spread" if sp else "Total"
        for k, nm in (("our", "Our model"), ("wn", "WarrenNolan")):
            v = num(r[f"{k}_{mk}"])
            if v is None:
                rows.append((nm, "No number yet", cell(), cell()))
                continue
            sub = (nba.by_text(A, H, v)[0].upper() + nba.by_text(A, H, v)[1:]) if sp else f"Says {v:.1f}"
            d = None if line is None else round(v - line, 1)
            if not d:
                rows.append((nm, sub, cell(), cell()))
                continue
            side = ("h" if d > 0 else "a") if sp else ("a" if d > 0 else "h")
            sub += likes(lab(side), d)
            w, l = self.band(mk, k, abs(d))
            x = past_cell(w, l, pa if side == "a" else ph)
            x, D = tappable(x), self.dist(mk, k)
            b0 = next(n for n, lo, hi in self.wt.BANDS if lo <= abs(d) < hi)
            rows.append((nm, sub, x if side == "a" else cell(), x if side == "h" else cell(), full_record(mk, nm, side, line, lab(side), [n for n, _, _ in self.wt.BANDS], b0, lambda b, y, D=D: D.get((b, y), (0, 0)))))
            S[k] = (side, w, l, v)
        m = {"name": name, "a": lab("a"), "h": lab("h"), "pa": pa, "ph": ph, "rows": rows, "hd": "Side it likes, and its past win %" if line is not None else "Projections", "yes": False, "pick": "No bet", "st": "No bet"}
        o = num(r["open_" + mk]) if num(r["open_" + mk]) is not None else num(r["first_" + mk])
        f = nba.sgn if sp else (lambda x: f"{x:g}")
        note = "No sportsbook shares bets or money for women's games, so that part is on your Kalshi page."
        T = [{"ts": x[0], "v": x[1 if sp else 2]} for x in self.log.get(r["event_id"], []) if x[1 if sp else 2] is not None]
        ch = ""
        if line is not None:
            opened = f"opened {f(o)}, now {f(line)}" if o is not None else f"now {f(line)}"
            ch = (chart(T, "v", "b", "m", *((A, H) if sp else ("Over", "Under")), mk, r["seen"] + ":00" if len(r["seen"]) == 16 else None, note, juice=JU.get(("NCAAW", r["event_id"], mk))) if len({x["v"] for x in T}) > 1 else
                  f"<div class='ch'><div style='display:flex;justify-content:space-between;gap:8px;font-weight:600;color:#14211b'><span>{E('Spread, ' + A) if sp else 'Total'}</span><span style='text-align:right'>{opened}</span></div><p style='margin-top:4px'>{note}</p></div>"
                  + (changes([], "v", "b", "m", *((A, "spread") if sp else ("Over", "total")), nba.sgn if sp else (lambda x: f"{x:g}"), JU[k], H if sp else "Under") if (k := ("NCAAW", r["event_id"], mk)) in JU else ""))
        if line is None or not pa or not ph:
            return fold_waiting(m), ch
        side, w, l, v = S.get("our", ("", 0, 0, None))
        price = pa if side == "a" else ph
        if side and clears(w, l, price):
            best, step = line, -0.5 if side == ("a" if sp else "h") else 0.5
            x = line + step
            while abs(x - line) <= 6 and (v > x) == (v > line) and v != x and clears(*self.band(mk, "our", abs(v - x)), price):
                best, x = x, x + step
            wn = S.get("wn", ("",))[0]
            why = f"Our model's leans this size win {100 * w / (w + l):.0f}% ({w}-{l}). This price needs {need(price):.0f}%." + (" WarrenNolan leans the same way." if wn == side else " WarrenNolan leans the other way." if wn else "")
            ln = (line if side == "a" else -line) if sp else line
            log_pick(P, self.now, sport="NCAAW", game=f"{A} @ {H}", bet=name, side=side, pick=lab(side), line=f"{ln:g}", price=f"{price:.2f}", need=f"{need(price):.1f}", why=f"our model {w}-{l}", tip=r["tip"][:16].replace("T", " "), ref=r["event_id"])
            return {**m, "yes": True, "st": "Take", "pick": f"Take {lab(side)} at {price:.2f}", "why": why, "till": f"Holds to {lab(side, best)}, or a price of {worst_price(w, l):.2f}." if best != line else f"Only at this number, and down to a price of {worst_price(w, l):.2f}."}, ch
        if not side:
            why = "Our model matches the line."
        elif w + l < MIN_N:
            why = f"Our model likes {lab(side)}, but leans this size have only {w + l} past games ({w}-{l})."
        else:
            why = f"Our model likes {lab(side)}, but leans this size win {100 * w / (w + l):.0f}% and {price:.2f} needs {need(price):.0f}%."
        return {**m, "why": why}, ch

    SKIP = {"overs": "Skip it if the total leaves 125 to 134.5.", "way": "Skip it if the line moves back.", "move": "Skip it if the move grows to 3 points or more.", "hdog": "Skip it if they become the favorite.",
            "w1": "Skip it outside +20 to +29.5.", "w2": "Skip it if they become the underdog.", "w3": "Skip it outside +2.5 to +8.5.", "w4": "Skip it outside +10 to +14.5."}

    def tests_on(self, r):
        """Every test and system this game fits, as TEST buttons for the top of its card."""
        if FROZEN[0]:
            return ""
        if not hasattr(self, "_pt"):
            self._pt, self._st = past_tests(), slice_tests()
        rec = lambda t: (t["w"], t["n"] - t["w"])
        know = "We found it by checking a lot of splits, so some of the past record is probably luck."
        g, out = {"os": num(r["open_spread"]), "cs": num(r["spread"]), "ct": num(r["total"]), "us": num(r["our_spread"])}, []
        for code, side in fits_tests(g):
            mk = WTESTS[code][1]
            p = dec(r[{"sa": "px_away", "sh": "px_home", "ta": "px_over", "th": "px_under"}[mk + side]])
            what = f"Over {g['ct']:g}" if mk == "t" else self.side_price(r, side)[0]
            out.append((mk, what, test_tag(WTESTS[code][0].split(",")[0] if code == "overs" else WTESTS[code][0], what, p, self._pt[code], rec(self._st[code]), WTESTS[code][4].split(", so it can")[0].rstrip(".") + ".", self.SKIP[code], know, OV_PRICE)))
        for k, side in self.fits(r):
            pick, p = self.side_price(r, side)
            t = self.systems()[1][k]
            out.append(("s", pick, test_tag(f"{k.upper()}: {WSYS[k][1]}", pick, p, w_all(t), rec(t), WSYS[k][2] + " Take " + ("the favorite" if k == "w2" else "the points") + ".", self.SKIP[k], know, OV_PRICE)))
        x = self.march_fit(r)
        if x:
            T = MARCHW[x[0]]
            out.append(("t", x[1], test_tag(T["name"], x[1], x[2], T["past"][0][2], rec(self.march()[x[0]]), T["rule"], T["skip"], T["know"], T["floor"])))
        return join_tests(out)

    def march(self):
        if not hasattr(self, "_march"):
            try:
                self._march = marchw_tests(self.now)
            except Exception as e:                                                                 # the tests never stop the page
                print("women's March tests skipped:", repr(e)[:160])
                self._march = {}
        return self._march

    def march_fit(self, r):
        """(test, pick, price or None) for the women's March tests, or None."""
        tot = num(r["total"])
        if FROZEN[0] or tot is None or not MARCH_START <= r["date"] < MARCH_END or not self.march():
            return None
        k = marchw_fits(r.get("note") or "", r.get("conf"))
        return (k, f"{'Under' if k == 'wund' else 'Over'} {tot:g}", dec(r["px_under" if k == "wund" else "px_over"])) if k else None

    def systems(self):
        """(facts per game, record per system) for W1 to W4, or empty ones if anything goes wrong: these tests never stop the page."""
        if not hasattr(self, "_ws"):
            try:
                self._ws = w_facts(self.rows, self.now), w_tests(self.now)
            except Exception as e:
                print("women's systems skipped:", repr(e)[:120])
                self._ws = {}, {}
        return self._ws

    def fits(self, r):
        return w_fits(num(r["spread"]), self.systems()[0].get(r["event_id"])) if r["date"] >= WS_START else []

    def side_price(self, r, side):
        line = num(r["spread"])
        return f"{r['away']} {nba.sgn(line)}" if side == "a" else f"{r['home']} {nba.sgn(-line)}", dec(r["px_away" if side == "a" else "px_home"])

    def might_fit(self, r):
        """[(system, team and numbers, why)] for a game with no line yet, going by our own spread."""
        f, v, A, H = self.systems()[0].get(r["event_id"]), num(r["our_spread"]), r["away"], r["home"]
        if not f or not v or r["date"] < WS_START:
            return []
        out, d = [], f[0 if v < 0 else 1]
        if 17 <= -v <= 32.5:                                                                        # our spread is usually within about 3 points of the line
            out.append(("w1", f"{H} +20 to +29.5", f"We have {nba.by_text(A, H, v)}"))
        if 7 <= -v <= 17.5:
            out.append(("w4", f"{H} +10 to +14.5", f"We have {nba.by_text(A, H, v)}"))
        if d in (1, 2):
            out.append(("w2", f"{A if v < 0 else H} as the favorite", f"Last played {'yesterday' if d == 1 and r['date'] == self.now.strftime('%Y-%m-%d') else '1 day before' if d == 1 else '2 days before'}. We have {nba.by_text(A, H, v)}"))
        if f[2] and -0.5 <= v <= 11.5:
            out.append(("w3", f"{A} +2.5 to +8.5", f"{H} didn't cover its last game"))
        return out

    def system_list(self, W):
        """The Systems card: each rule, the games that fit now, the ones waiting on a line, and both records."""
        R = self.systems()[1]
        if not R:
            return ""
        b = "<div class='list' style='margin-top:12px'><section class='card' style='gap:8px'><h2>Systems</h2><p class='sub'>Four rules being tested on women's games. Not picks.</p>"
        when = lambda r: nba.t12(datetime.fromisoformat(r["tip"]).astimezone(ET))
        for i, (k, (code, name, rule, size)) in enumerate(WSYS.items()):
            t, L = R[k], [(r, side) for r in self.up for x, side in self.fits(r) if x == k]
            rows = ""
            for r, side in L:
                pick, p = self.side_price(r, side)
                rows += f"<a class='row' href='#g{r['event_id']}'><span><b>{E(pick)}</b><span>{E(r['away'])} @ {E(r['home'])} \u00b7 {when(r)}</span></span><em>{f'{p:.2f}' if p else ''}</em></a>"
            if len(L) > 5:
                rows = f"<details><summary>{len(L)} games right now</summary><div>{rows}</div></details>"
            elif L:
                rows = f"<div>{rows}</div>"
            wait = [(r, why) for r in W for x, _, why in self.might_fit(r) if x == k]
            if wait:
                rows = (rows or "<p>No game fits right now.</p>") + f"<details style='margin-top:8px'><summary>{len(wait)} game{'s' if len(wait) > 1 else ''} waiting on a line</summary><div>" + "".join(
                    f"<a class='row lg' href='#g{r['event_id']}'><span><b>{E(r['away'])} @ {E(r['home'])}</b><span>{when(r)}</span><span>{E(why)}</span></span></a>" for r, why in wait) + "</div></details>"
            end = f"Test result: {t['verdict']}." if "verdict" in t else f"{t['n']} of {size}."
            b += (f"<div style='{'border-top:1px solid #d5d9d5;padding-top:14px;margin-top:6px' if i else ''}'><h3 style='font-size:18px;line-height:1.3'><span style='background:#16241f;color:#cdf27a;border-radius:6px;padding:2px 7px;font-size:13px;margin-right:6px'>{code}</span>{E(name)}</h3>"
                  f"<p class='sub' style='margin:4px 0 6px'>{E(rule)}</p>{rows or '<p>No game fits right now.</p>'}"
                  f"<p class='sub' style='margin-top:8px'>Past games: {wp(w_all(t))}. New games: {wp((t['w'], t['n'] - t['w'])) + f", {t['u'] if abs(t['u']) >= 0.05 else 0:+.1f} units" if t['n'] else 'none finished yet'}, {end}</p></div>")
        return b + "</section></div>"

    def cards(self, P):
        out, wait = [], []
        for r in self.up:
            if num(r["spread"]) is None and num(r["total"]) is None:
                if num(r["our_spread"]) is not None:
                    wait.append(r)
                continue
            A, H, tip = r["away"], r["home"], datetime.fromisoformat(r["tip"])
            M = [self.lines(r, "spread", P), self.lines(r, "total", P), (money_line(A, H, dec(r["ml_away"]), dec(r["ml_home"]), fairprice.above(num(r["our_spread"]), 0, self.fair)), "")]
            try:
                tests = self.tests_on(r)
            except Exception as e:                                                                 # the tests never stop the page
                print("women's test buttons skipped:", repr(e)[:160])
                tests = ""
            miss = "".join(f"<p><b>{E(n)}:</b> we took {num(v):.1f} points off because a regular missed the last game. If she's back, our number is too low on them.</p>" for n, v in ((A, r["out_away"]), (H, r["out_home"])) if (num(v) or 0) >= 1)
            out.append((tip, any(m["yes"] for m, _ in M), card(f"g{r['event_id']}", f"{A} {'vs' if r['neutral'] == '1' else '@'} {H}", nba.t12(tip.replace(tzinfo=ET)), with_moves(M, moves(A, H, *((num(r[f"{'open' if num(r['open_' + k]) is not None else 'first'}_{k}"]), num(r[k]), "Open" if num(r["open_" + k]) is not None else "First seen") for k in ("spread", "total")), ju=[juice_row("NCAAW", r["event_id"], k, num(r[k]), A, H) for k in ("spread", "total")])),
                        f"<a class='btn' href='{KALSHI_W}#g{r['event_id']}'>Kalshi money (private)</a><details><summary>Lineup notes</summary>{miss or '<p>No regular missed either team&#39;s last game.</p>'}<p>There is no women's injury report, so check the news before betting.</p></details>", "", ["all", "line"] + ["pick"] * any(m["yes"] for m, _ in M) + ["test"] * bool(tests), (tip.astimezone(ET).date() - self.now.date()).days, tests=tests)))
        return out, wait

    def look(self, r):
        """[(label, lowest price)]: the numbers that would make this game a pick, from the lean sizes that clear our rule at 1.91."""
        A, H, out = r["away"], r["home"], []
        for mk in ("spread", "total"):
            v = num(r["our_" + mk])
            if v is None:
                continue
            for side in ("a", "h"):
                run, px = [], 0
                for i in range(-16, 17):
                    x = round(v * 2) / 2 + i / 2
                    d = round(v - x, 1)
                    if not d or side != ((("h" if d > 0 else "a") if mk == "spread" else ("a" if d > 0 else "h"))):
                        continue
                    w, l = self.band(mk, "our", abs(d))
                    if clears(w, l, 1.91):
                        run.append(x)
                        px = max(px, worst_price(w, l))
                if run:
                    lo, hi = min(run), max(run)
                    lab = f"{'Over' if side == 'a' else 'Under'} {lo:g} to {hi:g}" if mk == "total" else f"{A} {nba.sgn(lo)} to {nba.sgn(hi)}" if side == "a" else f"{H} {nba.sgn(-hi)} to {nba.sgn(-lo)}"
                    out.append((lab, px))
        return out

    def waiting(self, r, late=False):
        """A card for a game no sportsbook has priced yet: what the models say and which numbers to look for."""
        A, H, t = r["away"], r["home"], datetime.fromisoformat(r["tip"]).astimezone(ET)
        name = f"{A} {'vs' if r['neutral'] == '1' else '@'} {H}"
        says = lambda k: cell(E(nba.by_text(A, H, num(r[k + "_spread"])))) if num(r[k + "_spread"]) is not None else cell("Not posted")
        rows = "".join(f"<span class='l'><b>{n}</b></span>{says(k)}{cell(f'{num(r[k + "_total"]):.0f}' if num(r[k + '_total']) is not None else '\u2013', '', 'g')}" for k, n in (("our", "Our model"), ("wn", "WarrenNolan")))
        L = [] if late else self.look(r)
        if late:
            top = "<div class='v'><b>No line before tip</b>We never had a sportsbook number, so it wasn't a pick.</div>"
        elif L:
            top = ("<div class='v lk'><b>No line yet. Take it if you see:</b><div>" + "".join(f"<div class='row'><span><b>{E(a)}</b></span><em>{p:.2f}+</em></div>" for a, p in L)
                   + "</div>Works with any book or exchange, using the price after fees. Outside these numbers, it's no bet.</div>")
        else:
            top = "<div class='v'><b>No line yet</b>No number would make this a pick right now.</div>"
        t_, v_, box = num(r["our_total"]), num(r["our_spread"]), ""
        if t_ is not None and OVERS[0] - 3 <= t_ < OVERS[1] + 3:                                     # our total is about 3 points from the line on average
            box += f"<div class='row'><span><b>Over {OVERS[0]} to {OVERS[1] - 0.5:g}</b><span>We expect a total near {t_:.0f}</span></span><em>{OV_PRICE:.2f}+</em></div>"
        if v_ is not None and v_ < 0:
            box += f"<div class='row'><span><b>{E(H)} plus any points</b><span>Home underdog. We have {E(nba.by_text(A, H, v_))}</span></span><em>{OV_PRICE:.2f}+</em></div>"
        if not late:
            box += "".join(f"<div class='row'><span><b>{E(a)}</b><span>{WSYS[k_][0]}. {E(why)}</span></span><em>{OV_PRICE:.2f}+</em></div>" for k_, a, why in self.might_fit(r))
        if box and not late:
            top += f"<div class='v ov'><b>In testing, not a pick</b><div>{box}</div>The line move tests need a line, so check the Kalshi page for those.</div>"
        k = "all started" if late else "all wait" + " test" * bool(box)
        return (f"<article class='card' id='g{r['event_id']}' data-n='{E(name.lower())}' data-k='{k}' data-day='{0 if late else (t.date() - self.now.date()).days}'><div class='hd{' two' if 'g' + r['event_id'] in FORM else ''}'>{form_title('g' + r['event_id'], name)}<span>{f'Started {t:%-I:%M %p}' if late else nba.t12(t)}</span></div>"
                f"{top}<div class='t'><span></span><b>Winner</b><b>Total</b>{rows}</div>{form_box('g' + r['event_id'], name)}<a class='btn' href='{KALSHI_W}#g{r['event_id']}'>Kalshi line and money (private)</a></article>")

    def body(self, P, C, W, late=()):
        n = sum(y for _, y, _ in C)
        live = self.wt.wl([r for r in self.L if r["kind"] == "live"], "m", "close", "mar")
        b = tiles((len(C), "Games with a line"), (n, "Pick right now" if n == 1 else "Picks right now"), record_tile(P, "NCAAW"), (f"{live[0]}-{live[1]}", "Our spread sides since live tracking began")) + f"<div class='list' style='margin-top:12px'><a class='btn' href='{KALSHI_W}'>Kalshi tracker (private)</a></div>"
        # how our side has done, by distance from the line
        rows = ""
        for nm, lo, hi in self.wt.BANDS:
            c = ""
            for a, x, f in (("m", "close", "mar"), ("t", "ctot", "tot")):
                w, l = self.wt.wl(self.L, a, x, f, lo, hi)
                c += cell(f"{100 * w / (w + l):.0f}%" if w + l else "\u2013", f"{w}-{l}", "w" if clears(w, l, 1.91) else "g")
            rows += f"<span class='l'><b>{nm} points off</b></span>{c}"
        b += f"<div class='list' style='margin-top:14px'><section class='card'><div><h2>How our model has done</h2><p class='sub'>By how far we were from the closing line. Mostly from replaying past games, so the live record matters more.</p></div><div class='t'><span></span><b>Spread</b><b>Total</b>{rows}</div></section></div>"
        b += "<div class='list' style='margin-top:12px'><a class='btn' href='ncaaw_report.html'>Results report</a></div>"
        near = sorted({r["date"] for r in W})[:3]
        b += march_cards(MARCHW, self.march(), [(x[0], f"g{r['event_id']}", x[1], f"{r['away']} {'vs' if r['neutral'] == '1' else '@'} {r['home']}", datetime.fromisoformat(r["tip"]).astimezone(ET), x[2]) for r in self.up for x in [self.march_fit(r)] if x], self.now)
        b += self.system_list([r for r in W if r["date"] in near])
        L = [h for _, _, h in sorted(C, key=lambda x: (not x[1], x[0]))]
        L += [self.waiting(r) for r in W if r["date"] in near]
        b += sec("Games", "Picks first, then games with a line, then games still waiting on one, by start time.")
        b += finder((("all", "All"), ("pick", "Picks"), ("line", "Has a line"), ("wait", "No line yet"), ("test", "In testing")), self.now, "".join(L) or "<div class='card' data-n='' data-k='all' data-day=''>No games posted right now.</div>", late=late)
        # the private page checks the same rule at its own prices
        rule = {"min": MIN_N, "cushion": CUSHION, **{mk: [[lo, hi, *self.band(mk, "our", lo + 0.05)] for _, lo, hi in self.wt.BANDS] for mk in ("spread", "total")}}
        try:
            pt = past_tests()
            rule["overs"] = [*OVERS, *pt["overs"], OV_PRICE]                                         # an older Kalshi script reads this one
            rule["tests"] = {"price": OV_PRICE, "range": OVERS, **pt, **{k: T["past"][0][2][:2] for k, T in MARCHW.items()}}
            rule["march"] = {r["event_id"]: k for r in self.up for k in [marchw_fits(r.get("note") or "", r.get("conf"))] if k and MARCH_START <= r["date"] < MARCH_END}
            F, R_ = self.systems()
            if R_:                                                                                  # W1 to W4: past records, and per game the days of rest and the home team's last cover
                rule["tests"].update({k: w_all(t) for k, t in R_.items()})
                rule["wsys"] = {"start": WS_START, "games": {r["event_id"]: [*F[r["event_id"]][:2], int(F[r["event_id"]][2])] for r in self.up if r["event_id"] in F}}
        except Exception as e:
            print("women's tests skipped:", repr(e)[:120])
        rule["form"] = {r["event_id"]: form_short(f"g{r['event_id']}") for r in self.up if form_short(f"g{r['event_id']}")}
        b += f"<!--bars {__import__('json').dumps(rule)}-->"
        return b


# ---- tennis aces. The projections and every fair price come from the page and log that tennis_tracker.py saves.
class Tennis:
    def __init__(self, now):
        import tennis_tracker as tt
        self.now, self.tt, self.log = now, tt, nba.read(tt.LOG)
        self.began = began([(datetime.fromisoformat(r["start"].replace("Z", "+00:00")).astimezone(ET), r) for r in self.log], now, lambda x: x[0])
        self.up = [(datetime.fromisoformat(r["start"].replace("Z", "+00:00")).astimezone(ET), r) for r in self.log if not r["result"]]
        self.up = sorted((x for x in self.up if x[0] > now), key=lambda x: x[0])
        self.fair, self.note = {}, {}
        old = open("docs/tennis.html", encoding="utf-8").read()
        for c in re.split(r"(?=<div class='card' data-tour=)", old)[1:]:
            i = re.search(r" id='([^']+)'", c)[1]
            D = self.fair.setdefault(i, {})
            for who, line, a, b in re.findall(r"<tr><td>([^<]+?) ([\d.]+)</td><td>([^<]+)</td><td>([^<]+)</td></tr>", c):
                D.setdefault(html.unescape(who), {})[float(line)] = (a, b)
            self.note[i] = [html.unescape(re.sub(r"<[^>]+>", "", x)).replace("\u26A0\uFE0F ", "") for x in re.findall(r"<p class='note' style='margin:6px 0 0'>(.*?)</p>|$", c) + re.findall(r"<div class='t'>(.*?)</div>", c) if x]
        L = [z for r in self.log for x in "ab" for z in [tt.settle(r, x)] if z]
        self.leans = (sum(z[0] > 0 for z in L), sum(z[0] < 0 for z in L), sum(z[0] for z in L))
        self.wt = tt.winner_test(self.log)

    def wins(self, r):
        """Who wins: our chance against the sportsbook's. Returns (bet type, details, TEST button or '')."""
        tt, n = self.tt, lambda k: num(r.get(k) or "")
        A, B, p = tt.last(r["a"]), tt.last(r["b"]), n("win")
        m = {"name": "Who wins", "wide": True, "a": A, "h": B, "pa": None, "ph": None, "hd": "", "yes": False}
        if p is None:
            return None
        f = lambda v: cell(f"{100 * v:.0f}%", f"fair {1 / v:.2f}", "g")
        fav, top = (A, p) if p >= .5 else (B, 1 - p)
        rows = [("Our chance", "Fair price below", f(p), f(1 - p))]
        pa, pb, q, s = n("wp_a"), n("wp_b"), n("wmkt"), r.get("t_side") or ""
        m.update(st=f"{100 * top:.0f}% {fav}", pick=f"{fav} is more likely to win", why="No sportsbook price is posted yet. Anything above the fair price would be in our favor.")
        if pa and pb and q is not None:
            ga, hit = round(100 * p) - round(100 * q), {"a": "w", "b": "w"}.get(s, "")
            rows += [("Sportsbook's chance", "Best price below", cell(f"{100 * q:.0f}%", f"{pa:.2f}", "g"), cell(f"{100 - round(100 * q)}%", f"{pb:.2f}", "g")),
                     ("Gap", "Ours minus theirs", cell(f"{ga:+d}" if ga else "0", "points", "w" if s == "a" else "g"), cell(f"{-ga:+d}" if ga else "0", "points", "w" if s == "b" else "g"))]
            best = max(tt.value(p, pa), tt.value(1 - p, pb))
            m.update(pick="No value on either side", why=f"Neither price pays enough for the chance we give. We want at least {tt.WIN_EDGE:g} points to spare.")
            if best >= tt.WIN_EDGE:
                m.update(pick="We see a gap, but it's not a test bet", why="One player has too few recent matches for us to trust it, or the price is above 5.00.")
            if {tt.book(r.get("wbook_a") or ""), tt.book(r.get("wbook_b") or "")} != {""}:
                m["why"] += f" Best prices: {A} at {tt.book(r['wbook_a'])}, {B} at {tt.book(r['wbook_b'])}."
        tag = ""
        if s:
            who, mine, got, now_ = (A, p, n("t_price"), pa) if s == "a" else (B, 1 - p, n("t_price"), pb)
            floor = math.ceil(100 / max(mine - tt.WIN_EDGE / 100, .02)) / 100
            m.update(st=f"Test: {who} {got:.2f}", pick=f"Test bet: {who} to win at {got:.2f}", why=f"We give {who} {100 * mine:.0f}%. That price only needs {need(got):.0f}%. We track it at {got:.2f}, the first price that qualified, from {tt.book(r['t_book'])}.")
            w, l = self.wt["w"], self.wt["l"]
            bar = self.wt["need"] or need(got)
            short, long_, c = test_state(w, l, bar)
            long_ = long_.replace("new games", "new matches").replace("new game has", "new match has").replace(", whatever the past record says", "")
            far = f" We're {100 * (n('t_p') - n('t_mkt')):.0f} points from the sportsbooks here, so check for injury news first." if n("t_p") - n("t_mkt") >= .12 else ""
            cheap = now_ and now_ < floor
            go = (f"The best price is {now_:.2f} now, which is too low. Wait for {floor:.2f} or skip it." if cheap else f"Take {E(who)} to win at <strong>{floor:.2f} or better</strong>.{f' The best price now is {now_:.2f} at {E(tt.book(r[chr(119) + "book_" + s]))}.' if now_ else ''}<br>Skip it below that.")
            tag = (f"<button type='button' class='tb' aria-expanded='false'><em>TEST</em><b><i>Winner value</i>{E(who)} to win<u class='{'l' if cheap else c}'>{'Price too low now' if cheap else short}</u></b><span><strong>{100 * mine:.0f}% chance</strong>{w}-{l} so far</span></button>"
                   f"<div class='tx' hidden><p class='st {c}'><b>{short}.</b> {long_}</p><p>We back a player when our chance is at least {tt.WIN_EDGE:g} points above what the price needs.</p>"
                   f"<div class='g3'><div class='y'><b>{100 * mine:.0f}%</b>our<br>chance</div><div><b>{need(now_ or got):.0f}%</b>needed<br>at {now_ or got:.2f}</div><div><b>{w}-{l}</b>test<br>so far</div></div><div class='go'><b>If you want to bet it</b>{go}</div>"
                   f"<p><b>Worth knowing:</b> We have no past record against real prices for this one.{far or ' A big gap can mean we are missing something, like an injury.'}</p></div>")
        g = lambda v: cell(f"{100 * v:.0f}%", "", "g")
        how = (f"<details style='margin-top:12px'><summary>How we got our chance</summary><div class='t' style='margin-top:10px'><span class='l'>Chance to win</span><b>{E(A)}</b><b>{E(B)}</b>"
               f"<span class='l'><b>Serve and return</b>From our ace model</span>{g(n('serve'))}{g(1 - n('serve'))}<span class='l'><b>{E(r['surface'])} court Elo</b>{n('sa'):.0f} vs {n('sb'):.0f}</span>{g(n('selo'))}{g(1 - n('selo'))}</div>"
               f"<p class='sub' style='margin-top:8px'>We mix the two about evenly. Elo rates players by who they beat. Court Elo is half this surface and half overall, which is {n('ea'):.0f} vs {n('eb'):.0f}. These are our own ratings from main-tour matches.</p></details>")
        return {**m, "rows": rows}, how, tag

    def sub(self):
        made = max((r["made"] for r in self.log if r["made"]), default="")
        t = datetime.fromisoformat(made.replace("Z", "+00:00")).astimezone(ET) if made else self.now
        return f"{t:%A, %B %-d}. Updated {t:%-I:%M %p} ET, about every 3 hours."

    def aces(self, r, x):
        """One bet type: x is 'a' or 'b' for a player's aces, 't' for the whole match."""
        who = "Match" if x == "t" else self.tt.last(r[x])
        mid, lo, hi = (num(r[k + x]) for k in ("p", "lo_", "hi_"))
        T = self.fair.get(r["id"], {}).get(who, {})
        split_ = lambda v: (v.split(" \u00b7 ") + [""])[:2]
        rows = [(f"{n:g} aces", "", *(cell(split_(v)[0], f"fair {split_(v)[1]}" if split_(v)[1] else "", "g") for v in T[n])) for n in sorted(T)]
        m = {"name": who if x != "t" else "Match", "st": f"{mid:.1f} aces", "a": "Over", "h": "Under", "pa": None, "ph": None, "hd": "Our chance", "rows": rows, "yes": False, "pick": f"We project {mid:.1f} aces"}
        own = num(r.get("avg_" + x)) if x != "t" else None
        why = f"Most likely between {lo:.0f} and {hi:.0f}." + (f" The average over the last year is {own:.1f}." if own is not None else "")
        line, ov, un = (num(r.get(k + x)) if x != "t" else None for k in ("line_", "over_", "under_"))
        if line is None:
            return {**m, "why": why + " No sportsbook line is posted yet."}
        if not ov or not un:
            return {**m, "st": f"Line {line:g}, no price", "why": why + f" {self.tt.book(r['obook_' + x])} has {line:g}, but it's a pick'em app with no real price."}
        p, push = num(r["pover_" + x]), num(r["ppush_" + x]) or 0
        c = (100 * p, 100 * (1 - p - push))
        m.update(pa=ov, ph=un, a=f"Over {line:g}", h=f"Under {line:g}", rows=[("At this line", "", *(cell(f"{v:.0f}%", "", "w" if v - need(d) >= CUSHION else "g") for v, d in zip(c, (ov, un))))] + rows)
        side = r.get("lean_" + x)
        if not side:
            return {**m, "st": f"Line {line:g}, no bet", "pick": f"No bet at {line:g}", "why": f"{why} Neither price is far enough from ours."}
        d, bk = (ov, r["obook_" + x]) if side == "over" else (un, r["ubook_" + x])
        w, l, _ = self.leans
        return {**m, "match": True, "st": f"Lean {side} {line:g}", "pick": f"Lean: {side} {line:g} at {d:.2f}", "why": f"{why} Best price is at {self.tt.book(bk)}.", "till": f"Not a pick yet: our ace leans have {w + l} graded results of the {MIN_N} our rule asks for."}

    def cards(self):
        out = []
        for tip, r in self.up:
            A, B = self.tt.last(r["a"]), self.tt.last(r["b"])
            p = num(r["more_a"])
            f = lambda v: cell(f"{100 * v:.0f}%", f"fair {1 / v:.2f}" if v > 0 else "", "g")
            more = {"name": "More aces", "st": f"{100 * max(p, 1 - p):.0f}% {A if p >= .5 else B}", "a": A, "h": B, "pa": None, "ph": None, "hd": "Our chance", "yes": False,
                    "rows": [("Hits more aces", "Ties left out", f(p), f(1 - p))], "pick": f"{A if p >= .5 else B} is more likely to hit more aces", "why": "Compare this with a head-to-head aces price if your book has one."}
            M = [(self.aces(r, "a"), ""), (self.aces(r, "b"), ""), (self.aces(r, "t"), ""), (more, "")]
            W = self.wins(r)
            if W:
                M = [W[:2]] + M
            tour = "Women" if r["tour"] == "wta" else "Men"
            marks = f"<p class='sub' style='margin-top:-8px'>{E(r['tournament'])}, {tour.lower()}, {r['surface'].lower()}{', best of 5' if r['best_of'] == '5' else ''}</p>"
            notes = "".join(f"<p>{E(x)}</p>" for x in self.note.get(r["id"], []))
            lean = any(m.get("match") for m, _ in M)
            out.append((lean, card(r["id"], f"{r['a']} vs {r['b']}", nba.t12(tip), M, f"<details><summary>Notes on this match</summary>{notes}</details>" if notes else "", marks, ["all", r["tour"]] + ["lean"] * lean + ["line"] * any(num(r["line_" + x]) is not None for x in "ab") + ["val"] * bool(W and W[2]), (tip.date() - self.now.date()).days, 2, W[2] if W else "")))
        return out

    def body(self, C, late=()):
        rec, (w, l, u) = self.tt.record(self.log), self.leans
        done = sum(v["m"] for v in rec.values())
        b = tiles((len(C), "Matches projected"), (sum(x[0] for x in C), f"Ace leans against a sportsbook line. Record {w}-{l}"), (done, "Ace matches graded so far"), (f"{self.wt['w']}-{self.wt['l']}", f"Winner test, {self.wt['u']:+.1f} units" if self.wt["n"] else "Winner test, none graded yet"))
        rows = "".join(f"<span class='l'><b>{n}</b>{rec[t]['m']} matches</span>{cell(f'{rec[t]['miss']:.2f}', '', 'g')}{cell(f'{rec[t]['own']:.2f}', '', 'g')}" for t, n in (("wta", "Women"), ("atp", "Men")) if t in rec)
        rows = rows or f"<span class='l'><b>Women</b>Past test</span>{cell('1.65', '', 'g')}{cell('1.84', '', 'g')}<span class='l'><b>Men</b>Past test</span>{cell('2.76', '', 'g')}{cell('3.38', '', 'g')}"
        b += (f"<div class='list' style='margin-top:14px'><section class='card'><div><h2>How close we get</h2><p class='sub'>Average aces off per player, lower is better. {'Live results.' if rec else 'From our past test, until live matches are graded.'} It hasn't been tested against sportsbook lines.</p></div>"
              f"<div class='t'><span></span><b>Our number</b><b>Own average</b>{rows}</div></section></div>")
        if self.wt["L"]:
            b += "<div class='list' style='margin-top:14px'><details><summary>Winner test results</summary><div class='card' style='gap:0'>" + "".join(
                f"<div class='row'><span><b>{E(self.tt.last(r[r['t_side']]))} to win</b> at {num(r['t_price']):.2f}<span>{E(r['a'])} vs {E(r['b'])}</span></span><em>{'Won' if r['won'] == r['t_side'] else 'Lost'}</em></div>" for r in self.wt["L"][::-1][:25]) + "</div></details></div>"
        b += sec("Matches", "Tap Who wins for our chance and the price, or a player for aces.")
        return b + finder((("all", "All"), ("wta", "Women"), ("atp", "Men"), ("val", "Winner test"), ("line", "Has an ace line"), ("lean", "Has an ace lean")), self.now, "".join(h for _, h in sorted(C, key=lambda x: not x[0])) or "<div class='card'>No main-tour matches listed right now.</div>", "Search a player", False, late)


def winner_card():
    """The tennis winner test for the Model page."""
    import tennis_tracker as tt
    r = tt.winner_test(nba.read(tt.LOG))
    n, N, v = r["n"], tt.WIN_N, r.get("verdict")
    say = {"Passed": "Passed on its first 100 bets.", "Turned down": "Turned down. It lost money on its first 100 bets.", "Not proven": "Not proven. It was ahead after 100 bets, but that could be luck."}.get(v, "Decided once, at 100 finished bets.")
    return (f"<div class='card'><div class='hd'><h3>Winner test</h3><span>{min(n, N)} of {N} bets</span></div><div class='v'><b>Betting a player when our chance beats the price</b>At least {tt.WIN_EDGE:g} points above what the best price needs, at {tt.WIN_MAX:.2f} or less, when both players have 10 or more main-tour matches in the last year. {say}</div>"
            f"<div class='pb' role='img' aria-label='{min(n, N)} of {N} bets'><i style='width:{100 * min(n, N) / N:g}%'></i></div>" + (f"<p class='sub'>{r['w']}-{r['l']}, {r['u']:+.1f} units at the first price that qualified.</p>" if n else "") + "</div>")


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
    G = [r for r in P.values() if r["sport"] == "NCAAB" and r["result"] in ("won", "lost")] if sport == "NCAAB" else []
    wk = [r for r in G if CLASH in r["why"]]
    rec = lambda X: f"{sum(r['result'] == 'won' for r in X)}-{sum(r['result'] == 'lost' for r in X)}"
    note = f" Regular picks {rec([r for r in G if r not in wk])}, weaker picks {rec(wk)}." if G else ""
    return sec("Past picks", "Graded at the number shown when each pick first appeared." + note) + "<div class='list'><div class='card' style='gap:0'>" + "".join(
        f"<div class='row'><span><b>{E(r['pick'])}</b> at {r['price']}<span>{E(r['game'])}{', weaker pick' if CLASH in r['why'] else ''}</span></span><em>{r['result'].capitalize()}</em></div>" for r in L) + "<a class='btn' style='margin-top:12px' href='results.html'>All results</a></div></div>"


RULE = f"A pick needs at least {MIN_N} past games and a win % at least {CUSHION:g} point above what the price needs. Past results don't promise future ones."


def ahead(file, tip, done=lambda r: False, parse=nba.parse_time, now=None):
    try:
        T = [parse(r[tip]) for r in nba.read(file) if r.get(tip) and not done(r)]
        return sorted(t for t in T if t and t > now)
    except Exception as e:
        print(file, "skipped:", repr(e)[:120])
        return []


# ---- Results page: every pick, then how often our projected winner won
RESULTS_CSS = ".lg em{font-size:12.5px;border-radius:8px;padding:5px 9px;background:#e3e7e4}.lg em.ok{background:#dcf59f}.lg em.no{background:#fff;box-shadow:inset 0 0 0 1px #b9c4bd}.lg{align-items:flex-start}"
# NHL winners from Oct through Dec 22, 2026, replayed with our current model: season, games, ours right, favorite right, times we picked against the favorite, right on those.
NHL_BASE = (2026, 592, 358, 362, 96, 46)


def winners(now, done, hockey):
    """[(sport, games, ours right, favorite right, against, right against)] this season, from our spread or win chance against the last line before the start."""
    y = now.year if now.month >= 8 else now.year - 1
    this, out = f"{y}-08-01", []

    def add(sport, L, base=(0, 0, 0, 0, 0)):
        """L: (we like the road team, the line likes the road team, the road team won)."""
        X = [len(L), sum(o == w for o, f, w in L), sum(f == w for o, f, w in L), sum(o != f for o, f, w in L), sum(o != f and o == w for o, f, w in L)]
        X = [a + b for a, b in zip(X, base)]
        if X[0]:
            out.append((sport, *X))
    away = lambda a, b, m: (a < 0, b < 0, m > 0) if None not in (a, b, m) and a and b and m else None      # both as the road team's spread, m = road margin

    def nba_():
        s = [(num(r["hm"]), done.get(r["event_id"])) for r in nba.read(nba.BACK) if r["date"] >= this]
        add("NBA", [x for x in (away(h, g.get("cs"), g["as"] - g["hs"]) for h, g in s if g) if x])

    def men_():
        res, bk = ({r["slug"]: r for r in nba.read(f)} for f in ("results.csv", "booklines.csv"))
        L = []
        for r in nba.read("ncaab_model_log.csv"):
            g = res.get(r["slug"])
            if g and r["date"] >= this and None not in (num(g["away_score"]), num(g["home_score"])):
                L.append(away(num(r["spread"]), num((bk.get(r["slug"]) or {}).get("line_away")), num(g["away_score"]) - num(g["home_score"])))
        add("NCAAB", [x for x in L if x])

    def nhl_():
        P, L = nhl.nm.params(), []
        for g in hockey.values():
            v, a, h = nhl.model_view(g, P), dec(g.get("ml_a")), dec(g.get("ml_h"))
            x = nhl.outcome(g, "ml", "a")
            if v and a and h and a != h and x is not None and g["date"] >= this:
                L.append((v["ml"][0] > 0.5, a < h, x == 1))
        add("NHL", L, NHL_BASE[1:] if NHL_BASE[0] == y else (0, 0, 0, 0, 0))
    for name, f in (("NBA", nba_), ("NCAAB", men_), ("NCAAW", lambda: add("NCAAW", [x for x in (away(g["us"], g["cs"], g["m"]) for g in wbb_past() if g["d"] >= this) if x])), ("NHL", nhl_)):
        try:
            f()
        except Exception as e:
            print("winners,", name, "skipped:", repr(e)[:120])
    return out


def results_page(P, now, done, hockey):
    wbb, col = ({r[k]: r for r in nba.read(f)} for f, k in (("wbb_games.csv", "event_id"), ("results.csv", "slug")))

    def final(r):
        """'Virginia 74, Clemson 65', or just the game if the score isn't saved."""
        g = r["game"].split(" @ ")
        if r["sport"] == "NBA":
            x = done.get(r["ref"].split("/")[-1])
            v = (x["as"], x["hs"]) if x else (None, None)
        else:
            x = {"NHL": hockey, "NCAAW": wbb}.get(r["sport"], col).get(r["ref"]) or {}
            v = tuple(num(x.get(k)) for k in (("away_final", "home_final") if r["sport"] == "NHL" else ("away_score", "home_score")))
        return f"{g[0]} {v[0]:g}, {g[1]} {v[1]:g}" if len(g) == 2 and None not in v else r["game"]

    def stat(X):
        X = [r for r in X if r["result"] in ("won", "lost")]
        w = sum(r["result"] == "won" for r in X)
        return w, len(X) - w, sum(float(r["price"]) - 1 if r["result"] == "won" else -1 for r in X), sum(need(float(r["price"])) for r in X) / max(len(X), 1)

    def edge(r):
        """How far the past win % behind this pick was above what its price needed."""
        m = re.search(r"(\d+)-(\d+)", r["why"])
        return 100 * int(m[1]) / (int(m[1]) + int(m[2])) - need(float(r["price"])) if m and int(m[1]) + int(m[2]) else None
    z = lambda u: f"{u if abs(u) >= 0.05 else 0:+.1f}"

    def table(rows, first=""):
        o = ""
        for name, X in rows:
            w, l, u, nd = stat(X)
            o += f"<span class='l'><b>{E(name)}</b></span>" + (cell(f"{w}-{l}", "", "g") + cell(f"{100 * w / (w + l):.0f}%", f"need {nd:.0f}%", "g") + cell(z(u), "", "g") if w + l else "<span class='c g'>\u2013</span>" * 3)
        return f"<div class='t q4'><span class='l'>{first}</span><b>Record</b><b>Win %</b><b>Units</b>{o}</div>"
    L = sorted((r for r in P.values() if r["result"]), key=lambda r: r["tip"], reverse=True)
    open_ = len(P) - len(L)
    w, l, u, nd = stat(L)
    n = w + l
    S = winners(now, done, hockey)
    g, ours, fav, ag, ok = (sum(x[i] for x in S) for i in range(1, 6))
    b = tiles((f"{w}-{l}", "Picks graded since December 28" + (f", {open_} still open" if open_ else "")), (f"{z(u)}", "Units, betting 1 on every pick"),
              (f"{100 * w / n:.0f}%" if n else "\u2013", f"Picks won. Their prices needed {nd:.0f}%" if n else "Picks won"),
              (f"{100 * ours / g:.0f}%" if g else "\u2013", f"Games where our projected winner won, {ours:,} of {g:,} this season"))
    if n:
        up, luck = 100 * w / n - nd, 165 * (0.25 / n) ** 0.5
        lead = "Ahead of the prices" if up > 0 else "Behind the prices" if up < 0 else "Even with the prices"
        say = (f"<b>{lead} so far, but it's too early to trust.</b> {n} graded picks is mostly luck. Look again at {MIN_N}." if n < MIN_N else
               f"<b>{lead} by {abs(up):.0f} point{'' if round(abs(up)) == 1 else 's'} over {n:,} picks.</b> " + ("That's more than luck would likely explain." if abs(up) >= luck else "That could still be luck."))
        b += f"<div class='list' style='margin-top:12px'><div class='card'><p>{say}</p></div></div>"
    days = {}
    for r in L:
        days.setdefault(r["tip"][:10], []).append(r)
    b += "<div class='list' style='margin-top:12px'>"
    for i, (d, X) in enumerate(list(days.items())[:14]):
        a = stat(X)
        rows = "".join(f"<div class='row lg'><span><b>{E(r['pick'])}</b> at {r['price']}<span>{E(final(r))} \u00b7 {r['sport']}</span></span><em class='{ {'won': 'ok', 'lost': 'no'}.get(r['result'], '')}'>{r['result'].capitalize()}</em></div>" for r in X)
        rows = f"<div>{rows}</div>" if i == 0 else f"<details><summary>Show {len(X)} pick{'' if len(X) == 1 else 's'}</summary><div>{rows}</div></details>"
        b += f"<section class='card' style='gap:6px'><div class='hd'><h2>{datetime.strptime(d, '%Y-%m-%d'):%A, %B %-d}</h2><span>{a[0]}-{a[1]}, {z(a[2])} units</span></div>{rows}</section>"
    b += f"<section class='card'><h2>By sport</h2>{table([(s_, [r for r in L if r['sport'] == s_]) for s_ in ('NBA', 'NCAAB', 'NCAAW', 'NHL')])}</section>"
    G = [(r, edge(r)) for r in L]
    b += (f"<section class='card'><div><h2>By strength</h2><p class='sub'>How far the past win % was above what the price needed, when the pick was made.</p></div>"
          + table([(t, [r for r, x in G if x is not None and lo <= x < hi]) for t, lo, hi in (("3+ points", 3, 999), ("2 to 2.9 points", 2, 3), ("Under 2 points", -999, 2))], "Above the price") + "</section>")
    if g:
        rows = "".join(f"<span class='l'><b>{s_}</b>{k:,} games</span>" + cell(f"{100 * o / k:.0f}%", "", "w" if o > f else "g") + cell(f"{100 * f / k:.0f}%", "", "w" if f > o else "g") for s_, k, o, f, _, _ in S)
        b += (f"<section class='card'><div><h2>Who wins the game</h2><p class='sub'>How often our projected winner won this season, next to the betting favorite. Winning more games doesn't mean the bets paid.</p></div>"
              f"<div class='t'><span></span><b>Our model</b><b>Favorite</b>{rows}</div>" + (f"<p>We picked against the favorite {ag:,} times and were right {ok:,} times ({100 * ok / ag:.0f}%).</p>" if ag else "") + "</section>")
    return b + "</div><p class='foot'>Every pick is graded at the number and price shown when it first appeared. Tennis has no picks yet. Our model's winners include replayed past games. NCAAB counts from November 27, 2026. <a href='index.html'>Back to Home</a></p>"


# ---- women's results report: every kind of bet, graded at the closing number
OVERS = (125, 135)             # the total range being tested: 125 to 134.5
OV_PRICE = 1.87                # lowest price worth taking while a slice is being tested, after any fee
# Four slices from the report are being tested on new games. Names, rules and sizes were fixed on 2026-12-29, before any game counted. Don't change them while a test runs.
#   {code: (name, bet type, games until the one decision, slice name in the report, what it means)}. Each uses the last sportsbook line and price before tip.
#   Passed: win % above what the prices needed by at least TEST_Z standard errors. Turned down: at or below what they needed. Between is "Not proven".
OV_START = "2026-12-30"
WTESTS = {"overs": ("Overs, total 125 to 134.5", "t", 200, "125 to 134.5", "Bet the over when the total is 125 to 134.5."),
          "way": ("We like it, line moved our way", "s", 100, "Line moved our way", "Our number is 2+ points off the spread, and the spread has moved toward the side we like."),
          "move": ("Spread moved 1.5 to 2.5", "s", 100, "Moved 1.5 to 2.5", "Bet the side the spread moved toward. Moves of 3 to 4.5 lost money, so it can stop fitting before tip."),
          "hdog": ("Home underdogs", "s", 300, "Home underdogs", "Bet the home team when it's getting points.")}


# ---- women's systems W1 to W4: rules tested on new games, fixed on 2026-12-31 (W4 on 2027-01-01) before any game counted. Don't change them while a test runs.
#   Each uses the last sportsbook line and price before tip, and is decided once: win % above what the prices needed by at least TEST_Z standard errors.
WS_START = "2027-01-01"
WSYS = {"w1": ("W1", "Big home underdog", "Home team getting 20 to 29.5 points.", 50),
        "w2": ("W2", "Favorite on a quick turnaround", "The favorite also played 1 or 2 days ago.", 100),
        "w3": ("W3", "Road dog, home team off a non-cover", "Same conference, road team +2.5 to +8.5, and the home team didn't cover its last game.", 50),
        "w4": ("W4", "Home underdog of 10 to 14.5", "Home team getting 10 to 14.5 points.", 50)}                     # added 2027-01-01 before any game counted
# won, lost, units at the closing price: last season, then this season through December 26. Games from December 27 to 31 are added from wbb_games.csv.
WS_PAST = {"w1": ((19, 11, 6.316), (11, 2, 8.061)), "w2": ((54, 43, 5.913), (37, 20, 13.745)), "w3": ((34, 20, 10.930), (0, 0, 0.0)), "w4": ((29, 21, 5.467), (11, 7, 3.056))}
# ESPN's women's names that conferences.csv spells another way
W_NAMES = {"American University": "American", "App State": "Appalachian State", "Central Connecticut": "Central Connecticut State", "Grambling": "Grambling State", "Long Island University": "LIU", "Maryland Eastern Shore": "Maryland-Eastern Shore", "Massachusetts": "UMass", "Miami": "Miami (FL)", "Nicholls": "Nicholls State", "Pennsylvania": "Penn", "SE Louisiana": "Southeastern Louisiana", "San José State": "San Jose State", "Seattle U": "Seattle", "South Carolina Upstate": "USC Upstate", "Southern": "Southern University", "UAlbany": "University at Albany", "UL Monroe": "Louisiana-Monroe", "UT Martin": "Tennessee-Martin", "IU Indianapolis": "IU Indy", "Fairleigh Dickinson": "FDU"}
W_CONF = {"LSU New Orleans": "Southland"}
# each team's last game before wbb_games.csv begins on December 27: ESPN id, month and day, then y or n for covering (blank = no line)
W_LAST = ("2:1221 5:1222 6:1219 8:1219 9:1221y 12:1219 13:1219 16:1220 21:1221 23:1221 24:1220y 25:1222y 26:1220n 27:1220 28:1220 30:1220n 36:1223n 38:1220 41:1223n 43:1219 44:1221 45:1221 46:1223y 47:"
          "1220 48:1221 50:1222n 52:1220n 55:1220 56:1221 57:1222y 58:1221 59:1221 61:1221 62:1222 66:1219n 68:1222 70:1221 71:1222 77:1221 79:1222 82:1222 84:1220y 85:1220 87:1220n 88:1222 91:1221 93:"
          "1220 94:1222 96:1220n 97:1220y 98:1219 99:1220y 103:1222n 104:1219 107:1221 108:1220 111:1222 113:1221 116:1221 119:1221 120:1218n 127:1219n 130:1221n 135:1220y 139:1221 140:1222 142:1220y 1"
          "45:1221n 147:1221 149:1219 150:1220y 151:1221 152:1220y 153:1221y 154:1222y 155:1215 156:1222n 158:1220y 159:1218 160:1219 161:1220 163:1213 164:1220 166:1219 167:1221 171:1216 172:1220 179:"
          "1221 183:1218 189:1221 193:1219 194:1220n 195:1222 197:1220 198:1219 201:1221n 202:1221 204:1219 213:1220 218:1221 221:1220 222:1223y 225:1221 227:1220 228:1220n 231:1222n 232:1220 233:1222 "
          "235:1220 236:1220 238:1221y 239:1221n 242:1220 245:1222y 248:1221y 249:1222 250:1219 251:1220y 252:1219 253:1222n 254:1221n 256:1222 257:1222 258:1222n 259:1221y 261:1219 264:1220y 265:1221 "
          "269:1222 270:1220 275:1220 276:1222 277:1220n 278:1222 279:1222 282:1220 284:1220 288:1219 290:1222 292:1219 294:1217 295:1222n 299:1221 300:1218 301:1221 302:1220 304:1219 305:1220 309:1219"
          " 311:1221 314:1221 315:1221 322:1220 324:1221 325:1220 326:1220 331:1220 333:1221 338:1219 339:1220 344:1220 349:1210 350:1222 356:1222y 357:1222 399:1221 510:1110 526:1221 2000:1221 2005:12"
          "20 2006:1220 2010:1222 2011:1221 2016:1218 2026:1222 2029:1220 2031:1221 2032:1222 2040:1130 2046:1222 2050:1219 2057:1222 2065:1221 2066:1221 2069:1102 2083:1221 2084:1221 2086:1222y 2097:1"
          "222 2099:1221 2110:1221 2115:1220 2116:1220y 2117:1220 2127:1220 2129:1217 2130:1219 2132:1220y 2142:1219 2154:1222 2166:1222 2168:1222 2169:1221 2172:1222 2174:1221y 2176:1102 2181:1220 218"
          "2:1221 2184:1220 2193:1220 2197:1221 2198:1221 2199:1220 2210:1220 2217:1221 2226:1220 2229:1219 2230:1220 2239:1220 2241:1222 2244:1220 2247:1219 2250:1219y 2252:1123 2253:1219 2261:1219 22"
          "72:1223n 2275:1221 2277:1219 2287:1220 2294:1220n 2296:1219 2305:1220 2306:1219y 2309:1220 2320:1221 2325:1220 2329:1219 2330:1221 2335:1221 2344:1221 2347:1113 2348:1221 2349:1222 2350:1223"
          "y 2351:1222 2352:1220 2363:1219 2368:1221 2377:1219 2378:1221 2379:1220 2382:1219 2385:1220 2390:1222y 2393:1221 2400:1216 2405:1220 2413:1221n 2415:1220n 2426:1220n 2427:1219 2428:1222 2429"
          ":1220 2430:1220 2433:1221y 2437:1220 2439:1220 2440:1222 2441:1222n 2443:1219 2447:1219 2448:1219 2449:1221 2450:1223y 2453:1221 2454:1220 2458:1222 2459:1220y 2460:1222 2463:1219 2464:1221 "
          "2466:1221 2473:1222 2483:1219 2492:1220 2501:1221 2502:1220n 2504:1222n 2506:1220 2507:1223n 2509:1222n 2511:1222 2514:1221 2515:1221n 2520:1221 2523:1220 2529:1221 2534:1220 2535:1220 2539:"
          "1219 2540:1219 2541:1221 2545:1219 2546:1221 2547:1221 2550:1223n 2561:1221 2565:1222 2567:1223n 2568:1218 2569:1219 2571:1221y 2572:1221 2579:1220y 2582:1220 2598:1221 2599:1222y 2603:1221 "
          "2608:1222 2612:1221 2617:1219 2619:1222y 2623:1222 2627:1218 2628:1220n 2630:1222 2633:1221y 2634:1221n 2635:1220 2636:1220y 2638:1219 2640:1219 2641:1220 2649:1222 2653:1219 2655:1220 2670:"
          "1221 2674:1222 2681:1219 2692:1219 2697:1221 2698:1221 2710:1218n 2711:1222y 2717:1221 2724:1220 2729:1220 2737:1221 2739:1222 2747:1219 2750:1220y 2751:1222 2752:1223y 2754:1220 2755:1220n "
          "2758:1102 2771:1221 2803:1221 2815:1222 2837:1219 2856:1218 2870:1221 2885:1213 2892:1201 2900:1222 2908:1219 2916:1223y 2934:1219 3084:1219 3101:1221 5793:1220 109716:1212 112358:1221 12354"
          "6:1214 126864:1207")


def w_facts(rows, now):
    """{event_id: (road team's days since its last game, home team's, True when it's a conference game and the home team didn't cover its last game)}."""
    conf = __import__("systems").conf_table()
    c_ = lambda t: W_CONF.get(t) or conf.get(W_NAMES.get(t, t))
    last = {k: (datetime.strptime("2026" + v[:4], "%Y%m%d").date(), v[4:]) for k, _, v in (x.partition(":") for x in W_LAST.split())}
    out = {}
    for r in sorted(rows, key=lambda r: r["tip"]):
        d, A, H = datetime.strptime(r["date"], "%Y-%m-%d").date(), r["away_id"], r["home_id"]
        rest = lambda t: (d - last[t][0]).days if t in last else None
        out[r["event_id"]] = (rest(A), rest(H), c_(r["away"]) is not None and c_(r["away"]) == c_(r["home"]) and H in last and last[H][1] == "n")
        a, h, line = num(r["away_score"]), num(r["home_score"]), num(r["spread"])
        if None in (a, h) and datetime.fromisoformat(r["tip"]) < now - timedelta(hours=12):           # never played
            continue
        x = None if None in (a, h, line) else a - h + line
        last[A], last[H] = (d, "" if not x else "y" if x > 0 else "n"), (d, "" if not x else "y" if x < 0 else "n")
    return out


def w_fits(line, f):
    """[(system, side)] for one game. line = the road team's spread, f = its w_facts."""
    if not line or not f:
        return []
    out, fav = [], "a" if line < 0 else "h"
    if 20 <= -line <= 29.5:
        out.append(("w1", "h"))
    if 10 <= -line <= 14.5:
        out.append(("w4", "h"))
    if f[0 if fav == "a" else 1] in (1, 2):
        out.append(("w2", fav))
    if f[2] and 2.5 <= line <= 8.5:
        out.append(("w3", "a"))
    return out


def w_tests(now):
    """{system: n, w, u, need, bar, verdict, past: (last season, this season before January 1)}."""
    rows, L, P = nba.read("wbb_games.csv"), {k: [] for k in WSYS}, {k: [list(x) for x in v] for k, v in WS_PAST.items()}
    F, out = w_facts(rows, now), {}
    for r in sorted(rows, key=lambda r: r["tip"]):
        a, h, line = num(r["away_score"]), num(r["home_score"]), num(r["spread"])
        if None in (a, h, line) or not a - h + line:
            continue
        for k, side in w_fits(line, F[r["event_id"]]):
            won, p = (a - h + line > 0) == (side == "a"), dec(r["px_away" if side == "a" else "px_home"]) or 1.91
            if r["date"] < WS_START:
                P[k][1][0 if won else 1] += 1
                P[k][1][2] += p - 1 if won else -1
            elif len(L[k]) < WSYS[k][3]:
                L[k].append((won, p))
    for k, (_, _, _, size) in WSYS.items():
        n, w = len(L[k]), sum(a for a, _ in L[k])
        nd = sum(need(p) for _, p in L[k]) / n if n else 52.4
        r = out[k] = {"n": n, "w": w, "u": sum(p - 1 if a else -1 for a, p in L[k]), "need": nd, "bar": nd + TEST_Z * 50 / size ** 0.5, "past": P[k]}
        if n == size:
            r["verdict"] = "Turned down" if 100 * w / n <= nd else "Passed" if 100 * w / n >= r["bar"] else "Not proven"
    return out


def w_all(t):
    """A system's record before January 1, both seasons together."""
    return tuple(sum(x[i] for x in t["past"]) for i in (0, 1))


def fits_tests(g):
    """[(code, side)] of the tests one game fits. g: os and cs = opening and current spread (road team), ct = total, us = our spread."""
    out, cs, ct = [], g["cs"], g["ct"]
    if ct is not None and OVERS[0] <= ct < OVERS[1]:
        out.append(("overs", "a"))
    if cs is None:
        return out
    d = 0 if g["os"] is None else g["os"] - cs                                                       # plus = the spread moved toward the road team
    to = "a" if d > 0 else "h" if d < 0 else None
    if to and g["us"] is not None and abs(g["us"] - cs) >= 2 and to == ("a" if cs > g["us"] else "h"):
        out.append(("way", to))
    if 1.5 <= round(abs(d), 1) < 3:
        out.append(("move", to))
    if cs < 0:
        out.append(("hdog", "h"))
    return out


def past_tests():
    """{code: (won, lost)} over every past game, from the same slices the report shows."""
    X = {x.name: x for _, _, L in wbb_slices(wbb_past(), "2026-08-01") for x in L}
    return {k: (X[v[3]].w, X[v[3]].l) for k, v in WTESTS.items()}


def wbb_past():
    """Every finished women's game with a closing spread: the replayed history plus the live tracker."""
    out, seen = [], set()
    for file, cs, ct, pa, ph in (("wbb_history.csv", "close_spread", "close_total", "px_close_away", "px_close_home"), ("wbb_games.csv", "spread", "total", "px_away", "px_home")):
        for r in nba.read(file):
            a, h, line = num(r["away_score"]), num(r["home_score"]), num(r[cs])
            if None in (a, h, line) or r["event_id"] in seen:
                continue
            seen.add(r["event_id"])
            out.append({"d": r["date"], "tip": r.get("tip") or r["date"], "os": num(r["open_spread"]), "cs": line, "ot": num(r["open_total"]), "ct": num(r[ct]), "us": num(r["our_spread"]), "ut": num(r["our_total"]),
                        "pa": dec(r[pa]), "ph": dec(r[ph]), "po": dec(r.get("px_over")), "pu": dec(r.get("px_under")), "m": a - h, "t": a + h})
    return out


class Slice:
    """One kind of bet. side(g) gives 'a' (road team or over), 'h' (home team or under) or None."""
    def __init__(self, name, G, mk, side, this):
        self.name, self.u, self.need, self.y = name, 0.0, 0.0, {0: [0, 0], 1: [0, 0]}
        for g in G:
            s, line = side(g), g["cs" if mk == "s" else "ct"]
            if not s or line is None:
                continue
            x = g["m"] + line if mk == "s" else g["t"] - line
            if not x:
                continue
            p = (g["pa" if s == "a" else "ph"] if mk == "s" else g["po" if s == "a" else "pu"]) or 1.91
            won = (x > 0) == (s == "a")
            self.y[int(g["d"] >= this)][0 if won else 1] += 1
            self.u += p - 1 if won else -1
            self.need += need(p)
        self.w, self.l = (self.y[0][i] + self.y[1][i] for i in (0, 1))
        self.need /= max(self.w + self.l, 1)

    def green(self, y=None):
        """100+ games, 1+ point above what the prices needed, and above it in both seasons."""
        y = y or self.y
        w, l = (y[0][i] + y[1][i] for i in (0, 1))
        return w + l >= MIN_N and 100 * w / (w + l) >= self.need + CUSHION and all(sum(v) and 100 * v[0] / sum(v) >= self.need for v in y.values())


W_DOGS = (("Under 5", 0, 5), ("5 to 9.5", 5, 10), ("10 to 14.5", 10, 15), ("15 to 19.5", 15, 20), ("20 to 29.5", 20, 30), ("30+", 30, 999))
W_OVERS = (("Under 125", 0, 125), ("125 to 134.5", *OVERS), ("135 to 144.5", 135, 145), ("145 to 154.5", 145, 155), ("155+", 155, 999))
N_DOGS = (("Under 3", 0, 3), ("3 to 5.5", 3, 6), ("6 to 8.5", 6, 9), ("9 to 11.5", 9, 12), ("12+", 12, 999))                    # NBA sizes, set on 2026-12-30 before looking at any result
N_OVERS = (("Under 215", 0, 215), ("215 to 224.5", 215, 225), ("225 to 234.5", 225, 235), ("235+", 235, 999))


def wbb_slices(G, this, dogs=W_DOGS, overs=W_OVERS, near=1):
    S, T = (lambda n, f: Slice(n, G, "s", f, this)), (lambda n, f: Slice(n, G, "t", f, this))
    off = lambda x: {"a": "h", "h": "a"}.get(x)
    dog = lambda g: None if not g["cs"] else "a" if g["cs"] > 0 else "h"
    mv = lambda g: 0 if g["os"] is None else g["os"] - g["cs"]                                      # plus = toward the road team
    mt = lambda g: 0 if None in (g["ot"], g["ct"]) else g["ct"] - g["ot"]
    way = lambda x: "a" if x > 0 else "h" if x < 0 else None
    ours = lambda g: None if g["us"] is None else way(g["cs"] - g["us"])
    tot = lambda g: None if None in (g["ut"], g["ct"]) else way(g["ut"] - g["ct"])
    inb = lambda x, a, b: a <= round(abs(x), near) < b
    far = lambda g: g["us"] is not None and abs(g["us"] - g["cs"]) >= 2
    D = (("Under 2 points off", 0, 2), ("2 to 3.9 points off", 2, 4), ("4 to 5.9 points off", 4, 6), ("6+ points off", 6, 999))
    return [
        ("Favorites and underdogs", "Against the closing spread.", [S("Underdogs", dog), S("Favorites", lambda g: off(dog(g))), S("Road teams", lambda g: "a"), S("Home teams", lambda g: "h"),
            S("Road underdogs", lambda g: "a" if g["cs"] > 0 else None), S("Home underdogs", lambda g: "h" if g["cs"] < 0 else None), S("Road favorites", lambda g: "a" if g["cs"] < 0 else None), S("Home favorites", lambda g: "h" if g["cs"] > 0 else None)]),
        ("Underdogs, by size of spread", "Betting every underdog at the closing number.", [S(n, lambda g, a=a, b=b: dog(g) if inb(g["cs"], a, b) else None) for n, a, b in dogs]),
        ("Spread moves", "Betting the side the spread moved toward, open to close, at the closing number.", [S(n, lambda g, a=a, b=b: way(mv(g)) if inb(mv(g), a, b) else None) for n, a, b in
            (("Moved 0.5 to 1", .5, 1.5), ("Moved 1.5 to 2.5", 1.5, 3), ("Moved 3 to 4.5", 3, 5), ("Moved 5+", 5, 999))] + [
            S("Moved to the favorite", lambda g: way(mv(g)) if way(mv(g)) != dog(g) else None), S("Moved to the underdog", lambda g: way(mv(g)) if way(mv(g)) == dog(g) else None)]),
        ("Overs, by size of total", "Betting every over at the closing number.", [T("All overs", lambda g: "a")] + [T(n, lambda g, a=a, b=b: "a" if g["ct"] is not None and a <= g["ct"] < b else None) for n, a, b in overs]),
        ("Total moves", "Betting the side the total moved toward.", [T(n, lambda g, a=a, b=b: way(mt(g)) if inb(mt(g), a, b) else None) for n, a, b in (("Moved 0.5 to 1.5", .5, 2), ("Moved 2 to 3.5", 2, 4), ("Moved 4+", 4, 999))] + [
            T("Went up, bet the over", lambda g: "a" if mt(g) > 0 else None), T("Went down, bet the under", lambda g: "h" if mt(g) < 0 else None)]),
        ("Our model, spread", "The side our model liked, by how far it was from the line.", [S(n, lambda g, a=a, b=b: ours(g) if ours(g) and inb(g["us"] - g["cs"], a, b) else None) for n, a, b in D]),
        ("Our model with the line move", "Only games where we were 2+ points off.", [S(n, lambda g, c=c: ours(g) if far(g) and c(g) else None) for n, c in
            (("We like the underdog", lambda g: ours(g) == dog(g)), ("We like the favorite", lambda g: ours(g) != dog(g)), ("Line moved our way", lambda g: way(mv(g)) == ours(g)), ("Line moved against us", lambda g: way(mv(g)) == off(ours(g))), ("Line didn't move", lambda g: g["os"] is not None and not mv(g)))]),
        ("Our model, total", "The over or under our model liked, by how far it was from the total.", [T(n, lambda g, a=a, b=b: tot(g) if tot(g) and inb(g["ut"] - g["ct"], a, b) else None) for n, a, b in D])]


def by_luck(L, runs=150):
    """How many of these would turn green if every bet were a coin flip."""
    import random
    R, c = random.Random(1), 0
    for _ in range(runs):
        for x in L:
            y = {}
            for k, v in x.y.items():
                w = R.getrandbits(sum(v)).bit_count() if sum(v) else 0
                y[k] = [w, sum(v) - w]
            c += x.green(y)
    return c / runs


SAY = {"Overs, by size of total": ("Overs, total {}", ""), "Underdogs, by size of spread": ("Underdogs, {} points", "Spread"), "Favorites and underdogs": ("{}", "Spread"), "Spread moves": ("Spread {}", "Bet the side it moved to"),
       "Total moves": ("Total {}", "Bet the side it moved to"), "Our model, spread": ("Our side, {}", "Spread"), "Our model with the line move": ("{}", "We were 2+ points off the spread"), "Our model, total": ("Our side, {}", "Total")}


def wbb_report(now):
    G = wbb_past()
    this = f"{now.year if now.month >= 8 else now.year - 1}-08-01"
    A = wbb_slices(G, this)
    L = [x for _, _, X in A for x in X if x.w + x.l]
    top = sorted(((h, x) for h, _, X in A for x in X if x.green()), key=lambda x: -x[1].u)
    head = "<div class='sy'><span></span><span class='h'>All</span><span class='h'>Units</span><span class='h'>Past<br>seasons</span><span class='h'>This<br>season</span>"

    def box(v, ok=False):
        n = sum(v)
        return f"<span class='n {'w' if ok else 'g'}'>{100 * v[0] / n:.0f}%<small>{v[0]}-{v[1]}</small></span>" if n else "<span class='n g'>\u2013</span>"

    def row(x, name=None, sub=""):
        return f"<span><b>{E(name or x.name)}</b>{f'<small>{E(sub)}</small>' if sub else ''}</span>{box((x.w, x.l), x.green())}<span class='n g'>{x.u if abs(x.u) >= 0.5 else 0:+.0f}</span>{box(x.y[0])}{box(x.y[1])}"

    def say(h, x):
        a, b = SAY[h]
        low = x.name if h in ("Favorites and underdogs", "Our model with the line move") else x.name[0].lower() + x.name[1:]
        return row(x, a.format(low), b)
    b = tiles((f"{len(G):,}", f"Games with a closing spread, since {datetime.strptime(min(g['d'] for g in G), '%Y-%m-%d'):%b %-d, %Y}"),
              (f"{len(top)} of {len(L)}", f"Slices that beat the price in past seasons and this one. Luck alone would give about {by_luck(L):.0f}"))
    b += sec("Held up both times", "Most units first. These are leads to watch, not picks.")
    b += f"<div class='list'><section class='card'>{head}{''.join(say(h, x) for h, x in top)}</div></section></div>" if top else "<div class='list'><div class='card'>Nothing right now.</div></div>"
    ours = next(x for h, _, X in A if h == "Our model, spread" for x in X if x.name.startswith("2 to"))
    (w0, l0), (w1, l1) = ours.y[0], ours.y[1]
    b += (f"<div class='list' style='margin-top:12px'><section class='card' style='gap:8px'><h2>Our picks, checked</h2><p>Leans of 2 to 3.9 points are {w0}-{l0} in past seasons and {w1}-{l1} this season."
          + (" This season is below what the price needs, so watch this one." if w1 + l1 and 100 * w1 / (w1 + l1) < ours.need else " This season is above what the price needs.") + "</p></section></div>")
    b += "<div class='list' style='margin-top:12px'>" + slice_card(slice_tests(), "report").replace("<h3>", "<h2>").replace("</h3>", "</h2>") + "</div>"
    b += sec("Every slice", "Tap a group to open it. Percentages are wins at the closing number.") + "<div class='list'>"
    for h, t, X in A:
        c = sum(x.green() for x in X)
        b += f"<section class='card'><details class='gp'><summary>{E(h)}{f' \u00b7 {c} green' if c else ''}</summary><p class='sub' style='margin:10px 0'>{E(t)}</p>{head}{''.join(row(x) for x in X)}</div></details></section>"
    b += (f"</div><p class='foot'>Green needs {MIN_N}+ games, a win % at least {CUSHION:g} point above what the prices needed (about 52.4%), and a win % above that in past seasons and this one. Units are 1 per bet at the closing price. "
          "Totals before Dec 27, 2026 use 1.91, because their closing prices weren't saved. Our model's numbers before then come from replaying past games. You only know the full line move right before tip. <a href='ncaaw.html'>Back to NCAAW</a></p>")
    return b.replace("<div class='sy'>", "<div class='sy rp'>")


def nba_past():
    """Every finished NBA game with a closing spread, last season and this one. Our numbers use only what was known before each game."""
    our, out = {r["event_id"]: r for r in nba.read(nba.BACK)}, []
    for f in (nba.HIST, nba.SEASON):
        for r in nba.read(f):
            a, h, line, o = num(r["away_score"]), num(r["home_score"]), num(r["spread_away"]), our.get(r["event_id"]) or {}
            if None not in (a, h, line, num(r["total"])):
                out.append({"d": r["date_et"], "tip": r["date_et"], "os": num(r["open_spread_away"]), "cs": line, "ot": num(r["open_total"]), "ct": num(r["total"]), "us": num(o.get("hm")), "ut": num(o.get("tot")),
                            "pa": dec(r["spread_px_away"]), "ph": dec(r["spread_px_home"]), "po": dec(r["over_px"]), "pu": dec(r["under_px"]), "m": a - h, "t": a + h})
    return out


def against_bpi(N, P):
    """Our model and ESPN BPI on the same finished games: records, misses, and what happened when they agreed or split."""
    out = {"n": 0}
    for mk in ("spread", "total"):
        R = {k: [] for k in ("our", "bpi", "same", "split")}
        miss = {k: [] for k in ("our", "bpi", "line")}
        for g in nba.read(nba.GAMES):
            s = N.done.get(g.get("event_id"))
            o, b = (num(g.get(k + ("_hm" if mk == "spread" else "_tot"))) for k in ("our", "bpi"))
            line = s and s["cs" if mk == "spread" else "ct"]
            if None in (s, o, b, line):
                continue
            real = s["hs"] - s["as"] if mk == "spread" else s["hs"] + s["as"]
            for k, v in (("our", o), ("bpi", b), ("line", line)):
                miss[k].append(abs(v - real))
            x, y = nba.lean_of(mk, o, line), nba.lean_of(mk, b, line)
            for k, side in (("our", x), ("bpi", y), ("same", x if x == y else ""), ("split", x if x and y and x != y else "")):
                if side:
                    R[k].append(nba.result(mk, side, s))
        out["n"] = max(out["n"], len(miss["our"]))
        out[mk] = {**{k: (v.count(1), v.count(0)) for k, v in R.items()}, "miss": {k: sum(v) / max(len(v), 1) for k, v in miss.items()}}
    games, out["picks"] = {g["game"]: g for g in nba.read(nba.GAMES)}, {"yes": [], "no": [], "none": []}
    for r in P.values():
        g = games.get(r["ref"]) or games.get(r["ref"].split("/")[0])
        if r["sport"] != "NBA" or r["result"] not in ("won", "lost") or not g or num(g.get("bpi_hm")) is None:
            continue
        mk, line = r["bet"].lower(), num(r["line"])
        if mk not in ("spread", "total"):
            continue
        side = nba.lean_of(mk, num(g["bpi_hm" if mk == "spread" else "bpi_tot"]), -line if mk == "spread" and r["side"] == "h" else line)
        mine = {"a": "a", "h": "b"}[r["side"]] if mk == "spread" else {"a": "b", "h": "a"}[r["side"]]
        out["picks"]["none" if not side else "yes" if side == mine else "no"].append(r["result"] == "won")
    return out


def nba_report(now, N, P):
    G = nba_past()
    this = f"{now.year if now.month >= 8 else now.year - 1}-08-01"
    A = wbb_slices(G, this, N_DOGS, N_OVERS, 6)
    L = [x for _, _, X in A for x in X if x.w + x.l]
    top = sorted(((h, x) for h, _, X in A for x in X if x.green()), key=lambda x: -x[1].u)
    head = "<div class='sy'><span></span><span class='h'>All</span><span class='h'>Units</span><span class='h'>Past<br>seasons</span><span class='h'>This<br>season</span>"

    def box(v, ok=False):
        n = sum(v)
        return f"<span class='n {'w' if ok else 'g'}'>{100 * v[0] / n:.0f}%<small>{v[0]}-{v[1]}</small></span>" if n else "<span class='n g'>\u2013</span>"

    def row(x, name=None, sub=""):
        return f"<span><b>{E(name or x.name)}</b>{f'<small>{E(sub)}</small>' if sub else ''}</span>{box((x.w, x.l), x.green())}<span class='n g'>{x.u if abs(x.u) >= 0.5 else 0:+.0f}</span>{box(x.y[0])}{box(x.y[1])}"

    def say(h, x):
        a, b = SAY[h]
        low = x.name if h in ("Favorites and underdogs", "Our model with the line move") else x.name[0].lower() + x.name[1:]
        return row(x, a.format(low), b)
    V, wl = against_bpi(N, P), lambda v: f"{v[0]}-{v[1]}"
    pc = lambda v: cell(wl(v), f"{100 * v[0] / sum(v):.0f}%" if sum(v) >= FEW else "few games", "g") if sum(v) else cell("\u2013", "", "g")
    w, l, u = tally(P, "NBA")
    b = tiles((f"{w}-{l}", f"Our picks since version 2 started, {u:+.1f} units"), (f"{V['n']}", "Finished games with both our number and BPI's, since December 24"))
    b += sec("Our model against ESPN BPI", "Same games, graded at the closing line.") + "<div class='list'>"
    t = "".join(f"<span class='l'><b>{n}</b>{x}</span>{pc(V[k]['our'])}{pc(V[k]['bpi'])}" for k, n, x in (("spread", "Spread", "1+ point off the line"), ("total", "Total", "2+ points off the line")))
    b += f"<section class='card'><h2>Who wins more bets</h2><div class='t'><span></span><b>Our model</b><b>ESPN BPI</b>{t}</div><p class='sub'>Every time a model leaned, not only our picks. Breaking even takes about 52%.</p></section>"
    t = "".join(f"<span class='l'><b>{n}</b></span>" + "".join(cell(f"{V[k]['miss'][m]:.1f}", "", "w" if V[k]['miss'][m] == min(V[k]['miss'].values()) else "g") for m in ("our", "bpi", "line")) for k, n in (("spread", "Spread"), ("total", "Total")))
    b += f"<section class='card'><h2>Who is closer</h2><div class='t q4'><span></span><b>Ours</b><b>BPI</b><b>Line</b>{t}</div><p class='sub'>Average points off the final result. Lower is better, and green is closest.</p></section>"
    t = "".join(f"<span class='l'><b>{n}</b>{x}</span>{pc(V['spread'][k])}{pc(V['total'][k])}" for k, n, x in (("same", "They agree", "Both like this side"), ("split", "They split", "Our side's record")))
    b += f"<section class='card'><h2>When they agree or split</h2><div class='t'><span></span><b>Spread</b><b>Total</b>{t}</div></section>"
    t = "".join(f"<div class='row'><span><b>{n}</b></span><em>{sum(V['picks'][k])}-{len(V['picks'][k]) - sum(V['picks'][k])}</em></div>" for k, n in (("yes", "BPI liked our side"), ("no", "BPI liked the other side"), ("none", "BPI had no lean")))
    b += f"<section class='card'><h2>Our picks, and what BPI said</h2><div>{t}</div></section></div>"
    b += sec("Bets, money and line shifts", "The ScoresAndOdds tags, graded at the closing line since December 24.")
    t = "".join(f"<span class='l'><b>{nba.TAGS[c][1]}</b>{x}</span>" + "".join(pc(split(N.tags[(mk, c)][0]) if (mk, c) in N.tags else (0, 0)) for mk in ("spread", "total"))
                for c, x in (("reverse", "Line went against 60%+ of the money"), ("crowd", "Line went with 60%+ of the money"), ("gap", "Money % is 10+ above bets %"), ("fast", "Jumped within an hour"), ("big", "4.5+ spread or 6+ total")))
    b += f"<div class='list'><section class='card'><div class='t'><span></span><b>Spread</b><b>Total</b>{t}</div><p class='sub'>Betting the side each tag points to. All under {MIN_N} games, so luck can explain any of this.</p></section></div>"
    b += sec("Held up both seasons", f"{len(G):,} games since October 2025, most units first. These are leads to watch, not picks.")
    b += f"<div class='list'><section class='card'>{head}{''.join(say(h, x) for h, x in top)}</div><p class='sub'>{len(top)} of {len(L)} slices. Luck alone would give about {by_luck(L):.0f}.</p></section></div>" if top else f"<div class='list'><div class='card'>None of the {len(L)} slices beat the price in both seasons. Luck alone would give about {by_luck(L):.0f}.</div></div>"
    b += sec("Every slice", "Tap a group to open it. Percentages are wins at the closing number.") + "<div class='list'>"
    for h, t, X in A:
        c = sum(x.green() for x in X)
        b += f"<section class='card'><details class='gp'><summary>{E(h)}{f' \u00b7 {c} green' if c else ''}</summary><p class='sub' style='margin:10px 0'>{E(t)}</p>{head}{''.join(row(x) for x in X)}</div></details></section>"
    b += (f"</div><p class='foot'>Green needs {MIN_N}+ games, a win % at least {CUSHION:g} point above what the prices needed, and a win % above that in both seasons. Units are 1 per bet at the closing price. "
          "Our model's numbers for most of these games come from replaying them. BPI has no replay, so its record starts December 24. You only know the full line move right before tip. <a href='nba.html'>Back to NBA</a></p>")
    return b.replace("<div class='sy'>", "<div class='sy rp'>")


# Two past seasons, 2,624 games from October 2024 to April 2026. Only our own results are kept here: (won, lost, units, needs summed) for 2024-25, then 2025-26.
NHL_PAST = {"Winner, by team|Favorites": (790, 498, -30.6, 80909.9, 708, 569, -108.1, 77291.6),
            "Winner, by team|Underdogs": (498, 790, -82.4, 53032.7, 569, 708, 24.3, 55820.8),
            "Winner, by team|Road favorites": (279, 213, -35, 30099.5, 249, 209, -33, 26895.4),
            "Winner, by team|Home favorites": (511, 285, 4.5, 50810.4, 459, 360, -75.1, 50396.2),
            "Winner, by team|Road underdogs": (285, 511, -91.3, 31976, 360, 459, 21.7, 34955.7),
            "Winner, by team|Home underdogs": (213, 279, 8.9, 21056.7, 209, 249, 2.6, 20865.2),
            "Winner, by price|1.01 to 1.49": (221, 86, -2.3, 22257.9, 115, 55, -9.9, 12186.6),
            "Winner, by price|1.50 to 1.74": (419, 283, -21.6, 43284.4, 375, 301, -64.1, 41438.7),
            "Winner, by price|1.75 to 1.99": (154, 149, -21.5, 16543, 239, 227, -26.6, 25367.1),
            "Winner, by price|2.00 to 2.24": (160, 195, -19.9, 16940.1, 248, 285, -10.5, 25248.4),
            "Winner, by price|2.25 to 2.74": (224, 342, -19.9, 23296.9, 206, 248, 46.4, 18613.6),
            "Winner, by price|2.75 or more": (85, 219, -36.2, 9568.9, 46, 104, -6.3, 4785.8),
            "Winner price moves|Moved 0.5 to 1.9 points": (285, 224, 7.9, 27854.8, 258, 207, 24.3, 24818.9),
            "Winner price moves|Moved 2 to 3.9 points": (208, 170, -14.3, 21802.1, 233, 191, 11.6, 22944.3),
            "Winner price moves|Moved 4+ points": (144, 110, -6.8, 14814.9, 127, 135, -35.5, 14603.4),
            "Winner price moves|Moved to the favorite": (455, 270, -12.6, 46280.9, 377, 274, -35.8, 39805.9),
            "Winner price moves|Moved to the underdog": (172, 224, 0.3, 17143.1, 224, 247, 32.8, 21041.5),
            "Totals|All overs": (630, 682, -105.5, 68537.4, 666, 642, -39.8, 68737.9),
            "Totals|All unders": (682, 630, -4.1, 68457.1, 642, 666, -69.7, 67832.8),
            "Totals|Over 5.5": (359, 341, -35.2, 37883.3, 293, 268, -26.4, 30793.6),
            "Totals|Over 6.5": (271, 341, -70.3, 30654.1, 373, 373, -12.4, 37902.7),
            "Totals|Under 5.5": (341, 359, -21.2, 35222.4, 268, 293, -18.1, 27766.6),
            "Totals|Under 6.5": (341, 271, 17.1, 33234.7, 373, 373, -52.2, 40003.8),
            "Total moves|Went up, bet the over": (73, 79, -1.8, 7357.9, 111, 96, 19.8, 10112.9),
            "Total moves|Went down, bet the under": (36, 43, -4.1, 3778, 71, 71, 5.3, 6862.4),
            "Total moves|Same number, bet the price move": (447, 422, -19.1, 45844.8, 400, 384, -31.9, 41612.1),
            "Puck line|Favorites -1.5": (514, 798, -32.4, 53102.6, 426, 882, -200.5, 49858.7),
            "Puck line|Underdogs +1.5": (798, 514, -71.4, 84783.3, 882, 426, 17.7, 86812.5),
            "Puck line|Road favorites -1.5": (179, 322, -38.4, 19566.7, 147, 316, -58.6, 16824.6),
            "Puck line|Home favorites -1.5": (335, 476, 6, 33535.8, 279, 566, -141.8, 33034),
            "Puck line|Road underdogs +1.5": (476, 335, -60.1, 51636.3, 566, 279, 17.8, 55226),
            "Puck line|Home underdogs +1.5": (322, 179, -11.3, 33147.1, 316, 147, -0.1, 31586.5),
            "Our model, winner|1 to 1.9 points better": (55, 83, -19.8, 6305.3, 70, 77, 6.5, 6837.6),
            "Our model, winner|2 to 4.9 points better": (153, 209, -0.2, 15389.4, 155, 186, 8.6, 15106.8),
            "Our model, winner|5+ points better": (146, 263, -23.7, 15299.7, 99, 144, 6.5, 9602.7),
            "Our model, total|1 to 1.9 points better": (83, 85, -12, 8936.9, 79, 83, -14.2, 8633.4),
            "Our model, total|2 to 4.9 points better": (139, 133, -9.4, 14446.4, 147, 152, -21.8, 15716.3),
            "Our model, total|5+ points better": (47, 42, 5, 4494.8, 30, 41, -11, 3533.2),
            "Our model, puck line|1 to 1.9 points better": (67, 72, -24.1, 8057, 81, 68, -7.3, 8171.8),
            "Our model, puck line|2 to 4.9 points better": (152, 123, -17.6, 15971.1, 135, 117, -10.2, 13935.3),
            "Our model, puck line|5+ points better": (122, 92, 4.2, 11969.8, 75, 61, -3.7, 7324.5),
            "Our model with the price move|Price moved our way": (92, 123, -0, 9242.9, 99, 104, 23.5, 8889.4),
            "Our model with the price move|Price moved against us": (219, 369, -47.8, 23576.3, 189, 250, -0.5, 18828.6),
            "Our model with the price move|Price didn't move": (43, 63, 4.1, 4175.1, 36, 53, -1.4, 3829.1)}


# ---- NHL results report: every kind of bet, graded at the last price before puck drop
def nhl_slices(G):
    """[(group, what it means, [(slice, wins, losses, units, needs summed)])]. Kinds and sizes were fixed on 2026-12-30, before any result was looked at.
    G: games as {open, close: {ml: (road, home), to: (over, under, total), pl: (road, home, road's puck line)}, me: our chances, res: {ml, to, pl: did side 0 win, None = push}}."""
    dog = lambda c: None if c[0] == c[1] else int(c[1] > c[0])                                    # 0 = road team, 1 = home team

    def moved(g, mk):
        """(side the price moved to, points of win chance). A total that changed counts by its number."""
        o, c = g["open"].get(mk), g["close"].get(mk)
        if not o or not c:
            return None, None
        if mk == "to" and o[2] != c[2]:
            return int(c[2] < o[2]), 9.0
        d = 100 * (1 / c[0] / (1 / c[0] + 1 / c[1]) - 1 / o[0] / (1 / o[0] + 1 / o[1]))
        return (None, 0.0) if abs(d) < 0.5 else (int(d < 0), abs(d))

    def likes(g, mk):
        c, m = g["close"].get(mk), g["me"].get(mk)
        if not c or not m:
            return None, 0
        e = [100 * m[i] - need(c[i]) for i in (0, 1)]
        i = int(e[1] > e[0])
        return (i, e[i]) if e[i] >= CUSHION else (None, 0)

    def S(name, mk, side):
        w = l = 0
        u = n = 0.0
        for g in G:
            c, r = g["close"].get(mk), g["res"].get(mk)
            if not c or r is None:
                continue
            i = side(g, c)
            if i is None:
                continue
            won = r == (i == 0)
            w, l, u, n = w + won, l + (not won), u + (c[i] - 1 if won else -1), n + need(c[i])
        return name, w, l, u, n
    inb = lambda x, a, b: x is not None and a <= x < b
    fav = lambda c: None if dog(c) is None else 1 - dog(c)
    only = lambda i, ok: i if ok else None
    band = lambda a, b: lambda g, c: next((i for i in (0, 1) if a <= round(c[i], 2) < b), None)
    B = (("1.01 to 1.49", 1, 1.5), ("1.50 to 1.74", 1.5, 1.75), ("1.75 to 1.99", 1.75, 2), ("2.00 to 2.24", 2, 2.25), ("2.25 to 2.74", 2.25, 2.75), ("2.75 or more", 2.75, 99))
    E3 = (("1 to 1.9 points better", 1, 2), ("2 to 4.9 points better", 2, 5), ("5+ points better", 5, 99))
    ours = lambda mk, a, b: lambda g, c: (lambda x: x[0] if x[0] is not None and a <= x[1] < b else None)(likes(g, mk))
    withit = lambda f: lambda g, c: (lambda x, m: x[0] if x[0] is not None and m[1] is not None and f(x[0], m[0]) else None)(likes(g, "ml"), moved(g, "ml"))
    return [
        ("Winner, by team", "Betting every team of this kind to win.", [S("Favorites", "ml", lambda g, c: fav(c)), S("Underdogs", "ml", lambda g, c: dog(c)), S("Road favorites", "ml", lambda g, c: only(0, fav(c) == 0)), S("Home favorites", "ml", lambda g, c: only(1, fav(c) == 1)),
            S("Road underdogs", "ml", lambda g, c: only(0, dog(c) == 0)), S("Home underdogs", "ml", lambda g, c: only(1, dog(c) == 1))]),
        ("Winner, by price", "Betting every team at this price to win.", [S(n, "ml", band(a, b)) for n, a, b in B]),
        ("Winner price moves", "Betting the team the price moved toward, first price to last.", [S(n, "ml", lambda g, c, a=a, b=b: moved(g, "ml")[0] if inb(moved(g, "ml")[1], a, b) else None) for n, a, b in
            (("Moved 0.5 to 1.9 points", .5, 2), ("Moved 2 to 3.9 points", 2, 4), ("Moved 4+ points", 4, 99))] + [S("Moved to the favorite", "ml", lambda g, c: (lambda m: m if m is not None and m == fav(c) else None)(moved(g, "ml")[0])),
            S("Moved to the underdog", "ml", lambda g, c: (lambda m: m if m is not None and m == dog(c) else None)(moved(g, "ml")[0]))]),
        ("Totals", "Betting the over, unless it says under.", [S("All overs", "to", lambda g, c: 0), S("All unders", "to", lambda g, c: 1)] + [S(f"Over {n}", "to", lambda g, c, a=a, b=b: only(0, a <= c[2] < b)) for n, a, b in (("5.5", 5.5, 6), ("6.5", 6.5, 7))]
            + [S(f"Under {n}", "to", lambda g, c, a=a, b=b: only(1, a <= c[2] < b)) for n, a, b in (("5.5", 5.5, 6), ("6.5", 6.5, 7))]),
        ("Total moves", "First number to last number.", [S("Went up, bet the over", "to", lambda g, c: only(0, bool(g["open"].get("to")) and c[2] > g["open"]["to"][2])), S("Went down, bet the under", "to", lambda g, c: only(1, bool(g["open"].get("to")) and c[2] < g["open"]["to"][2])),
            S("Same number, bet the price move", "to", lambda g, c: moved(g, "to")[0] if g["open"].get("to") and c[2] == g["open"]["to"][2] else None)]),
        ("Puck line", "At the main 1.5.", [S("Favorites -1.5", "pl", lambda g, c: int(c[2] > 0)), S("Underdogs +1.5", "pl", lambda g, c: int(c[2] < 0)), S("Road favorites -1.5", "pl", lambda g, c: only(0, c[2] < 0)), S("Home favorites -1.5", "pl", lambda g, c: only(1, c[2] > 0)),
            S("Road underdogs +1.5", "pl", lambda g, c: only(0, c[2] > 0)), S("Home underdogs +1.5", "pl", lambda g, c: only(1, c[2] < 0))]),
        *[(f"Our model, {nm}", "The side our model liked, by how far its chance was above what the price needed.", [S(n, mk, ours(mk, a, b)) for n, a, b in E3]) for mk, nm in (("ml", "winner"), ("to", "total"), ("pl", "puck line"))],
        ("Our model with the price move", "Winner bets our model liked at the last price.", [S("Price moved our way", "ml", withit(lambda i, m: m == i)), S("Price moved against us", "ml", withit(lambda i, m: m is not None and m != i)), S("Price didn't move", "ml", withit(lambda i, m: m is None))])]


def nhl_now(N):
    """This season's finished games in the shape nhl_slices reads: first saved price, last price before puck drop, our chances, results."""
    out = []
    for g in N.games.values():
        if nhl.outcome(g, "ml", "a") is None or not N.by.get(g["game"]):
            continue
        first, o, c = N.by[g["game"]], {}, {}
        for mk, cols in (("ml", ("ml_a", "ml_h")), ("to", ("over_px", "under_px", "total")), ("pl", ("spread_apx", "spread_hpx", "spread"))):
            for box, rows in ((o, first), (c, [g])):
                x = next((x for x in rows if all(num(x.get(k)) is not None for k in cols)), None)
                if x:
                    box[mk] = (dec(x[cols[0]]), dec(x[cols[1]]), *(num(x[k]) for k in cols[2:]))
        v = nhl.model_view(g, N.P) or {}
        res = {mk: (lambda x: None if x is None else x == 1)(nhl.outcome(g, mk, "a")) for mk in ("ml", "to", "pl")}
        out.append({"open": o, "close": c, "me": {k: v[k] for k in ("ml", "to", "pl") if v.get(k)}, "res": res})
    return out


class Kind(Slice):
    """One slice: two past seasons plus this one. Green needs the usual 100+ games and margin, and both past seasons above the price."""
    def __init__(self, name, a, live):
        _, w, l, u, n = live
        self.name, self.y, self.now = name, {0: list(a[:2]), 1: list(a[4:6])}, (w, l)
        self.w, self.l, self.u = a[0] + a[4] + w, a[1] + a[5] + l, a[2] + a[6] + u
        self.need = (a[3] + a[7] + n) / max(self.w + self.l, 1)

    def green(self, y=None):
        return (y is not None or self.u > 0) and super().green(y)


def nhl_luck(L, runs=400):
    """How many slices would turn green if the prices were fair, before the sportsbook's cut."""
    import random
    R, c = random.Random(1), 0
    for _ in range(runs):
        for x in L:
            q = x.need / 100 * 0.957
            c += x.green({k: (lambda w, n: [w, n - w])(min(max(round(R.gauss(sum(v) * q, (sum(v) * q * (1 - q)) ** 0.5)), 0), sum(v)), sum(v)) for k, v in x.y.items()})
    return c / runs


def nhl_vs(N):
    """Our model and NHL Daily Analytics on the same finished games, winner bets only."""
    R = {k: [0, 0, 0.0] for k in ("our", "nda", "split")}
    ok, n = {"our": 0, "nda": 0, "fav": 0}, 0
    for g in N.games.values():
        t, v, a, h, x = num(g.get("nda_ph")), nhl.model_view(g, N.P), dec(g.get("ml_a")), dec(g.get("ml_h")), nhl.outcome(g, "ml", "b")
        if None in (t, a, h, x) or not v:
            continue
        n += 1
        pick = {}
        for k, c in (("our", v["ml"][1]), ("nda", t)):
            ok[k] += (c > 0.5) == (x == 1)
            for i, chance, price, won in ((0, 1 - c, a, 1 - x), (1, c, h, x)):
                if 100 * chance - need(price) >= CUSHION:
                    pick[k] = i
                    R[k][0 if won else 1] += 1
                    R[k][2] += price - 1 if won else -1
        if len(pick) == 2 and pick["our"] != pick["nda"]:
            won = (x == 1) == (pick["our"] == 1)
            R["split"][0 if won else 1] += 1
            R["split"][2] += (h if pick["our"] else a) - 1 if won else -1
        ok["fav"] += (h < a) == (x == 1)
    return n, R, ok


def nhl_report(N, P):
    n, R, ok = nhl_vs(N)
    u_ = lambda x: f"{x if abs(x) >= 0.05 else 0:+.1f}u"
    c3 = lambda v: cell(f"{v[0]}-{v[1]}", u_(v[2]), "g") if v[0] + v[1] else cell("\u2013", "", "g")
    w, l, u = tally(P, "NHL")
    T = test_games()
    b = tiles((f"{w}-{l}", f"Our picks since version 2 started, {u:+.1f} units"), (f"{n}", "Finished games with both our number and NHL Daily Analytics'"))
    b += sec("Our model against NHL Daily Analytics", "Same games, winner bets only. They don't publish a total or puck line.") + "<div class='list'>"
    b += (f"<section class='card'><h2>Who does better</h2><div class='t q4'><span></span><b>Ours</b><b>Theirs</b><b>Favorite</b><span class='l'><b>Bets</b>1+ point above the price</span>{c3(R['our'])}{c3(R['nda'])}{cell(chr(8211), '', 'g')}"
          f"<span class='l'><b>Picked the winner</b></span>" + "".join(cell(f"{ok[k]}", f"of {n}", "g") for k in ("our", "nda", "fav")) + "</div><p class='sub'>Few games so far. Over 617 replayed games this season, the two models were about equally accurate, and the betting line beat both.</p></section>")
    bw, bl, bu = N.both()
    b += f"<section class='card'><h2>When they agree or split</h2><div><div class='row'><span><b>Both like a team at the price</b><span>All season</span></span><em>{bw}-{bl}, {bu:+.0f}u</em></div><div class='row'><span><b>They like opposite teams</b><span>Our side's record</span></span><em>{R['split'][0]}-{R['split'][1]}{', ' + u_(R['split'][2]) if sum(R['split'][:2]) else ''}</em></div></div></section>"
    G = N.G["model_all"]
    b += "<section class='card'><h2>Our model by bet type</h2><div class='t'><span></span><b>Record</b><b>Units</b>" + "".join(f"<span class='l'><b>{nm}</b></span>{cell(f'{G[mk].w}-{G[mk].l}', '', 'g')}{cell(u_(G[mk].units), '', 'g')}" for mk, nm in NHL_BETS) + "</div><p class='sub'>Every time our chance beat what the last price needed, by any amount, since December 25. These aren't picks.</p></section></div>"
    b += sec("Being tested now", "New games only, from December 30.") + "<div class='list'><section class='card'><div>"
    for nm, x, top in (("Cleared the gate, win in regulation", T["gate"], GATE_N), ("Early lines", T["early"], EARLY_N)):
        b += f"<div class='row'><span><b>{nm}</b><span>{x['n']} of {top}{' bets' if top == EARLY_N else ' games'}</span></span><em>{x['w']}-{x['n'] - x['w']}, {u_(x['u'])}</em></div>"
    b += "</div></section></div>" + sec("Bets, money and price shifts", "The ScoresAndOdds tags.") + N.tag_table().replace("<div class='list' style='margin-top:12px'>", "<div class='list'>")
    live = {f"{h}|{x[0]}": x for h, _, X in nhl_slices(nhl_now(N)) for x in X}
    A = [(h, t, [Kind(x[0], NHL_PAST[f"{h}|{x[0]}"], live[f"{h}|{x[0]}"]) for x in X]) for h, t, X in nhl_slices([])]
    L = [x for _, _, X in A for x in X]
    top = sorted(((h, x) for h, _, X in A for x in X if x.green()), key=lambda x: -x[1].u)
    head = "<div class='sy rp' style='grid-template-columns:minmax(0,1fr) 57px 36px 57px 42px'><span></span><span class='h'>All</span><span class='h'>Units</span><span class='h'>Past<br>seasons</span><span class='h'>This<br>season</span>"

    def box(v, good=False):
        k = sum(v)
        return f"<span class='n {'w' if good else 'g'}'>{100 * v[0] / k:.0f}%<small>{v[0]}-{v[1]}</small></span>" if k else "<span class='n g'>\u2013</span>"
    row = lambda x, sub="": f"<span><b>{E(x.name)}</b><small>{E(sub + ', ' if sub else '')}needs {x.need:.0f}%</small></span>{box((x.w, x.l), x.green())}<span class='n g'>{x.u if abs(x.u) >= 0.5 else 0:+.0f}</span>{box([x.y[0][i] + x.y[1][i] for i in (0, 1)])}{box(x.now)}"
    b += sec("Held up both past seasons", "2,624 games from the last two seasons, plus this season since December 25. Leads to watch, not picks.")
    luck = f"{len(top)} of {len(L)} slices. Luck alone would give about {nhl_luck(L):.0f}."
    b += f"<div class='list'><section class='card'>{head}{''.join(row(x, h) for h, x in top)}</div><p class='sub'>{luck}</p></section></div>" if top else f"<div class='list'><div class='card'>None right now. {luck}</div></div>"
    b += sec("Every slice", "Tap a group to open it. NHL prices vary a lot, so compare the win % with what each one needs.") + "<div class='list'>"
    for h, t, X in A:
        c = sum(x.green() for x in X)
        b += f"<section class='card'><details class='gp'><summary>{E(h)}{f' \u00b7 {c} green' if c else ''}</summary><p class='sub' style='margin:10px 0'>{E(t)}</p>{head}{''.join(row(x) for x in X)}</div></details></section>"
    return b + (f"</div><p class='foot'>Green needs {MIN_N}+ games, a win % at least {CUSHION:g} point above what the prices needed, and both past seasons above it. Units are 1 per bet at the last price before puck drop. Past seasons come from replaying our model, without recent form. "
                "A price move is measured in points of win chance, and you only know the full move right before puck drop. <a href='nhl.html'>Back to NHL</a></p>")


# ---- Model book: every model, what goes in it, and how it scored. A checkup, not a live page: the numbers were worked out on BOOK_DAY.
# Update them (and the day) whenever a model changes. Spreads and totals use a normal curve, the NHL a score grid, aces a negative binomial.
BOOK_DAY = "December 30, 2026"


def model_book():
    def score(rows,line="The line"):
        h=f"<div class='t q4'><span class='l'>Log loss, Brier under it</span><b>Ours</b><b>{line}</b><b>Verdict</b>"
        for n,k,a,ab,b,bb,v in rows:
            g=a is not None and b is not None
            h+=f"<span class='l'><b>{n}</b>{k}</span>"+cell(f"{a:.3f}",f"{ab:.3f}","w" if a<b else "g")+cell(f"{b:.3f}",f"{bb:.3f}","w" if b<a else "g")+cell(v,"","g").replace("class='c g'","class='c g' style='font-size:12.5px;font-weight:600;line-height:1.2;padding:4px'")
        return h+"</div>"
    T={"k":("In use, proven","ok"),"n":("In use, no proof",""),"d":("Duplicate",""),"o":("Left out","no"),"m":("Helps a little","")}
    def vars_(L): return "<div>"+"".join(f"<div class='row lg'><span><b>{n}</b><span>{s}</span></span><em class='{T[t][1]}'>{T[t][0]}</em></div>" for n,s,t in L)+"</div>"
    def sport(k,h,how,tab,note,V,vn,nx):
        return (f"<div class='sp' data-s='{k}'>"+sec(h,how)+"<div class='list'><section class='card'><h2>How good are the chances?</h2>"+tab+f"<p class='sub'>{note}</p></section>"
          f"<section class='card'><h2>What goes in</h2>"+V+(f"<p class='sub'>{vn}</p>" if vn else "")+"</section>"
          f"<section class='card'><h2>What to change</h2><p>{nx}</p></section></div></div>")
    P="p under 0.001"
    B=sport("nba","NBA","Team ratings from a weighted regression on points, turned into chances with a normal curve.",
     score([("Winner","1,406 games",.590,.202,.582,.200,"No edge"),("Spread","1,402 games",.699,.252,.693,.250,"Not proven"),("Total","1,402 games",.709,.258,.693,.250,"No edge")]),
     "October 2025 to now. On the spread, our number may add something to the line (p 0.06). On the total it adds nothing (p 0.76). ESPN BPI has only 38 games, too few to score.",
     vars_([("Team offense",P,"k"),("Team defense",P,"k"),("Home court",P,"k"),("Players missing, spread",P,"k"),("Players missing, total","p 0.16","n"),("Back-to-back games","p 0.28, and removing it changes almost nothing","n"),("Extra days of rest","p 0.98","o")]),
     "Players missing looks a bit better than it would live, because past games use who really played. Shooting luck and overtime are taken out inside the ratings, and were checked when those were built.",
     "Pull our chances toward the line, which fixes the overconfidence. Drop the back-to-back points unless new games support them.")
    B+=sport("ncaab","NCAAB","Points per possession, pace and last season's roster, blended with a simple score rating. A normal curve turns it into chances.",
     score([("Winner","744 games",.472,.159,.461,.154,"No edge"),("Spread","973 games",.711,.259,.693,.250,"No edge"),("Total","973 games",.709,.258,.693,.250,"No edge")]),
     "This season only, and no settings were chosen on these games. The line is better on all three (p 0.02 or lower). WarrenNolan (0.727 spread, 0.735 total) and Haslametrics (0.724, 0.725) are farther off than ours.",
     vars_([("Team efficiency",P,"k"),("Home court",P,"k"),("Players who sat out","p 0.01","k"),("Simple score rating, spread","p 0.47. It says the same thing as efficiency","d"),("Pace, total",P,"k"),("Efficiency, total","p 0.004","k"),("Simple score rating, total","p 0.004","k")]),"",
     "Test the spread without the simple score rating. Keep making picks from your systems, not from this model.")
    B+=sport("ncaaw","NCAAW","Same method as the men's, with its own settings chosen on two earlier seasons.",
     score([("Winner","1,196 games",.329,.108,.334,.110,"Not proven"),("Spread","1,195 games",.697,.251,.693,.250,"Adds to the line"),("Total","1,179 games",.698,.252,.693,.250,"No edge")]),
     "Our spread alone doesn't beat the line, but mixing it in helps (p 0.004, or 0.04 after allowing for the 11 checks here). This season alone isn't proof yet (p 0.40). Winner is compared with chances worked out from the closing spread, because few prices were saved.",
     vars_([("Team efficiency",P,"k"),("Home court",P,"k"),("Players who sat out","p 0.005","k"),("Simple score rating, spread","p 0.03, mostly the same as efficiency","m"),("Pace, total",P,"k"),("Efficiency, total","p 0.005","k"),("Simple score rating, total",P,"k")]),"",
     "Best sign of an edge we have. Keep the mixing test running, at about 40% ours and 60% the line.")
    B+=sport("nhl","NHL","Expected goals for each team, then a Poisson score grid for every bet type.",
     score([("Winner","1,557 games",.681,.244,.675,.241,"No edge"),("Total","1,534 games",.701,.252,.689,.248,"No edge"),("Puck line","1,554 games",.632,.220,.629,.219,"No edge"),("1st period","Over 1.5",.685,.246,.693,.250,"Beats average")]),
     "October 2025 to now, against DraftKings. The first period has no saved prices, so it's compared with the league average (p 0.07). NHL Daily Analytics scores 0.664 to our 0.663 on 617 games this season.",
     vars_([("Back-to-back games",P,"k"),("Last 10 games, shot quality","p 0.001","k"),("Expected goals, winner","p 0.02","k"),("Expected goals, total",P,"k"),("Actual goals, winner","p 0.16. Most of it is already in expected goals","m"),("Actual goals, total","p 0.85","n"),("Starting goalie","p 1.0 winner, 0.07 total","o"),("Sportsbook total, 1st period",P,"k"),("Size of the favorite, 1st period","p 0.32","n")]),"",
     "Test a total that uses more expected goals and fewer actual goals. First tries gained very little.")
    B+=sport("tennis","Tennis aces","Ace rate per serve point, times how long the match should last. A negative binomial gives the chances.",
     score([("Women","2,030 lines",.625,.218,.679,.243,"Beats average"),("Men","2,232 lines",.597,.206,.680,.243,"Beats average")],"Own average"),
     "2025 on. The line here is each player's own average, not a sportsbook number, so this doesn't show a betting edge.",
     vars_([("Server's ace rate",P,"k"),("Opponent's return",P,"k"),("Venue and surface",P,"k")]),"All three also come out close to the size they should be, which is what a well-built model looks like.",
     "Score it against real ace lines once play starts in January.")
    sw="<div class='sw' role='group' aria-label='Sport'>"+"".join(f"<button data-s='{k}' aria-pressed='false'>{n}</button>" for k,n in(("nba","NBA"),("ncaab","NCAAB"),("ncaaw","NCAAW"),("nhl","NHL"),("tennis","Tennis")))+"</div>"
    js="<script>(function(){function go(k){document.querySelectorAll('.sw button').forEach(function(b){var o=b.dataset.s===k;b.classList.toggle('on',o);b.setAttribute('aria-pressed',o)});document.querySelectorAll('.sp').forEach(function(p){p.hidden=p.dataset.s!==k})}document.querySelector('.sw').addEventListener('click',function(e){var b=e.target.closest('button');if(b)go(b.dataset.s)});go('nba')})()</script>"
    rd=("<div class='list' style='margin-top:12px'><section class='card'><h2>How to read this</h2><div><div class='row'><span><b>Log loss and Brier</b><span>How far off our chances were. Lower is better. A coin flip scores 0.693 and 0.250. Compare across a row, not between bet types.</span></span></div>"
     "<div class='row'><span><b>p</b><span>How often luck alone would look this strong. Under 0.05 counts as significant.</span></span></div></div></section></div>")
    rules=sec("Rules for changing a model")+"<div class='list'><section class='card'><div>"+"".join(f"<div class='row'><span><b>{a}</b><span>{b}</span></span></div>" for a,b in(("1. Reason first","Say why it should matter before testing."),("2. It has to be significant","p under 0.05, in the same direction every season, and not a copy of something already in."),("3. It has to help on games it hasn't seen","Lower log loss on a season that wasn't used to build it."),("4. To make picks, it has to add to the line","Being accurate isn't enough. It has to know something the price doesn't."),("5. Allow for how many things we try","The more ideas we test, the stronger the proof has to be.")))+"</div></section></div>"
    top=tiles(("1 of 11","Bet types tested against prices where we add something to the line: women's spread"),("5","Sports, each bet type scored the same way"))
    return f"<style>{RESULTS_CSS}{MODEL_CSS}.sw{{margin-top:14px}}</style>" + top + rd + sw + B + rules + js + f"<p class='foot'>Worked out on {BOOK_DAY}. These numbers stay put until the next checkup, or until a model changes. <a href='model.html'>Back to Our models</a></p>"


# ---- Model page: what works, what is being tested, what was turned down
# Rules for the tests, fixed on 2026-12-29 before any game counted. Don't change them while a test is running.
#   Change tested: 25% our spread and 75% the line. The model and the picks stay as they are while it runs.
#   Games counted: tip dates from TEST_START, our number and the line as saved before tip, first TEST_N finished games, one decision.
#   Passed: closer than the line by at least TEST_Z standard errors (squared miss), and closer than our number alone.
#   Turned down: farther from the result than the line. Anything between is "Not proven".
# 200 games was the first idea. Replaying past games showed it would catch a real edge this size only 2 or 3 times in 10.
TEST_START, TEST_N, TEST_Z, TEST_W = "2026-12-29", 500, 1.65, 0.25
MODEL_CSS = """.q{grid-template-columns:minmax(0,1.5fr) repeat(3,minmax(0,1fr))}.t .c0{text-align:center}.t .c0:first-child{text-align:left}.pb{height:10px;border-radius:5px;background:#e3e7e4;overflow:hidden}.pb i{display:block;height:100%;background:#2f8f63}.lg em{font-size:12.5px;border-radius:8px;padding:5px 9px;background:#e3e7e4}.lg em.ok{background:#dcf59f}.lg em.no{background:#fff;box-shadow:inset 0 0 0 1px #b9c4bd}.lg{align-items:flex-start}.sw{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:5px;padding:16px 16px 12px}.sw button{min-height:46px;border:1px solid #b9c4bd;border-radius:10px;background:#fff;color:#14211b;font-size:13px;font-weight:600;padding:0;cursor:pointer}.sw button.on{background:#12261f;color:#c9f26b;border-color:#12261f}.sp .v.y b,.sp .v b{font-size:19px}.how{padding:0 16px}.how details{background:#fff;border-radius:12px;padding:0}.how summary{background:#fff}.how ol{margin:0;padding:4px 18px 14px 36px}.how li{margin-top:6px}.sp[hidden]{display:none}"""
MISS = "Average points off the final result. Lower is better. Mix is 25% our number and 75% the line. Games through December 28."


def run_test(L):
    """L: (tip, our spread, line, final home margin). Only the first TEST_N games count."""
    L = sorted(x for x in L if None not in x)[:TEST_N]
    n = len(L)
    if not n:
        return {"n": 0}
    f = {"ours": lambda o, c: o, "line": lambda o, c: c, "mix": lambda o, c: TEST_W * o + (1 - TEST_W) * c}
    out = {"n": n, **{k: sum(abs(g(o, c) - m) for _, o, c, m in L) / n for k, g in f.items()}}
    if n == TEST_N:
        sq = lambda g: [(g(o, c) - m) ** 2 for _, o, c, m in L]
        a, b, x = sq(f["ours"]), sq(f["line"]), sq(f["mix"])
        d = [i - j for i, j in zip(b, x)]
        avg = sum(d) / n
        se = (sum((i - avg) ** 2 for i in d) / (n - 1) / n) ** 0.5
        out["verdict"] = "Turned down" if avg < 0 else "Passed" if avg >= TEST_Z * se and sum(x) < sum(a) else "Not proven"
    return out


def slice_tests():
    """New games only, from OV_START: {code: n, w, u, need, bar, verdict}."""
    G, out = [g for g in sorted(wbb_past(), key=lambda g: g["tip"]) if g["d"] >= OV_START], {}
    for code, (_, mk, size, _, _) in WTESTS.items():
        L = []
        for g in G:
            side = dict(fits_tests(g)).get(code)
            x = (g["m"] + g["cs"] if mk == "s" else g["t"] - g["ct"]) if side else 0
            if x and len(L) < size:
                L.append(((x > 0) == (side == "a"), (g[{"sa": "pa", "sh": "ph", "ta": "po", "th": "pu"}[mk + side]]) or 1.91))
        n, w = len(L), sum(a for a, _ in L)
        nd = sum(need(p) for _, p in L) / n if n else 52.4
        r = out[code] = {"n": n, "w": w, "u": sum(p - 1 if a else -1 for a, p in L), "need": nd, "bar": nd + TEST_Z * 50 / size ** 0.5}
        if n == size:
            r["verdict"] = "Turned down" if 100 * w / n <= nd else "Passed" if 100 * w / n >= r["bar"] else "Not proven"
    return out


def slice_card(R, page):
    """One card for the four tests, on the Model page and on the report."""
    P, rows = past_tests(), ""
    for code, (name, _, size, _, _) in WTESTS.items():
        r, (w, l) = R[code], P[code]
        new = f"{r['w']}-{r['n'] - r['w']}" if r["n"] else "0-0"
        rows += (f"<span class='l'><b>{E(name)}</b>{r.get('verdict') or f'needs about {r['bar']:.0f}%'}</span>" + cell(new, f"{r['u'] if abs(r['u']) >= 0.05 else 0:+.1f}u", "w" if r.get("verdict") == "Passed" else "g")
                 + cell(f"{r['n']}", f"of {size}", "g") + cell(f"{100 * w / max(w + l, 1):.0f}%", f"{w}-{l}", "g"))
    done = sum("verdict" in r for r in R.values())
    return ("<div class='card'><div class='hd'><h3>Four bets being tested</h3><span>New games only</span></div><div class='v'><b>Do the best slices hold up?</b>These did well in past games. Now each one has to do it again in games from December 30 on.</div>"
            f"<div class='t q4'><span></span><b>New</b><b>Games</b><b>All games</b>{rows}</div>"
            f"<p class='sub'>{f'{done} of {len(WTESTS)} decided. ' if done else ''}Each is decided once, when it reaches its number of games. They were the best of 44 slices, so some of the past record is probably luck. No picks come from these while they're being tested."
            + (" <a href='ncaaw_report.html'>See the full report</a>" if page == "model" else "") + "</p></div>")


def test_games():
    """The new games in each running test, from numbers saved before tip."""
    done = {s["id"]: s for s in nba.all_rows()}
    N = [(g["tip_et"], num(g["our_hm"]), num(g["spread"]), done[g["event_id"]]["hs"] - done[g["event_id"]]["as"]) for g in nba.read(nba.GAMES) if g["date"] >= TEST_START and g["event_id"] in done]
    W = []
    for r in nba.read("wbb_games.csv"):
        a, h = num(r["away_score"]), num(r["home_score"])
        if r["date"] >= TEST_START and None not in (a, h):
            W.append((r["tip"], num(r["our_spread"]), num(r["spread"]), h - a))
    H = {g["game"]: g for g in nba.read(nhl.GAMES)}
    return {"nba": run_test(N), "ncaaw": run_test(W), "slices": slice_tests(), "wsys": w_tests(datetime.now(ET)), "gate": gate_test(H), "both": both_record(H, nhl.nm.params()), "early": early_test(H), "weak": weak_test(__import__("systems").read_stats()), "fade": fade_test(), "neut": neut_test(), "jan": jan_test(), "over": over_test(H),
            "etot": decide_early(nba_early_bets(nba.read(nba.GAMES), {s["id"]: s for s in nba.season_rows()}), ETOT_N)}


def model_body():
    R = test_games()
    _card = lambda h, r, b: f"<div class='card'><div class='hd'><h3>{h}</h3><span>{r}</span></div>{b}</div>"
    _bar = lambda n: f"<div class='pb' role='img' aria-label='{n} of {TEST_N} games'><i style='width:{100 * n / TEST_N:g}%'></i></div>"
    _log = lambda L: "".join(f"<div class='row lg'><span><b>{a}</b><span>{b}</span></span><em class='{ {'In use': 'ok', 'Turned down': 'no'}.get(c, 'wt')}'>{c}</em></div>" for a, b, c in L)
    _page = lambda k, v, good, txt, b: f"<section class='sp' data-s='{k}' hidden><div class='list'><div class='v {'y' if good else ''}'><b>{v}</b>{txt}</div>{b}</div></section>"

    def _miss(L):
        h = "<div class='t q'><span></span><span class='l c0'>Ours</span><span class='l c0'>Line</span><span class='l c0'>Mix</span>"
        for n, s, a in L:
            b = min(map(float, a))
            h += f"<span class='l'><b>{n}</b>{s}</span>" + "".join(f"<span class='c {'w' if float(x) == b else 'g'}'>{x}</span>" for x in a)
        return h + "</div>"

    def live(r):
        n, v = r["n"], r.get("verdict")
        b = "<div class='v'><b>Mix our spread with the line</b>25% ours, 75% the line. It keeps the same side but gives a more honest size for each lean.</div>" + _bar(n)
        if n:
            b += _miss([("New games", "points off", tuple(f"{r[k]:.2f}" for k in ("ours", "line", "mix")))])
        if v:
            b += f"<p><b>Result: {v}.</b> " + {"Passed": "The mix beat the line by more than luck would likely explain.", "Not proven": "The mix was a little closer than the line, but it could be luck.", "Turned down": "The line did better without us."}[v] + "</p>"
        else:
            b += f"<p><b>To pass:</b> after {TEST_N} new games, the mix has to be closer than our number alone, and beat the line by more than luck would likely explain.</p><p class='sub'>{'Too early to read. ' if n else ''}We decide once, at {TEST_N}. Only games from December 29 on count, and picks don't change while it runs.</p>"
        return _card("Test finished" if v else "Being tested now", f"{n} of {TEST_N} games", b)

    def gate(r):
        n, v, (w, l) = r["n"], r.get("verdict"), GATE_PAST
        b = (f"<div class='v'><b>Gate-cleared picks, in regulation</b>Bet NHL Daily Analytics' gate-cleared team to win in regulation, at the real price. They went {w}-{l} ({100 * w / (w + l):.0f}%) from October 1 to December 28, and the prices needed about 55%.</div>"
             f"<div class='pb' role='img' aria-label='{n} of {GATE_N} games'><i style='width:{100 * n / GATE_N:g}%'></i></div>")
        if n:
            b += f"<p><b>New games: {r['w']}-{n - r['w']}</b> ({100 * r['w'] / n:.0f}%), {r['u']:+.1f} units. The prices needed {r['need']:.0f}%.</p>"
        if v:
            b += f"<p><b>Result: {v}.</b> " + {"Passed": "They beat the price by more than luck would likely explain.", "Not proven": "They did a little better than the price needed, but it could be luck.", "Turned down": "It didn't hold up in new games."}[v] + "</p>"
        else:
            b += f"<p><b>To pass:</b> about 63% or better after {GATE_N} new games.</p><p class='sub'>We decide once, at {GATE_N}. More than half of the past regulation prices were estimated, and their model changed on December 29, so only new games with a real price count. It makes no picks while it runs.</p>"
        return _card("Test finished" if v else "Being tested now", f"{n} of {GATE_N} games", b)

    def over(r):
        n, v = r["n"], r.get("verdict")
        rows = "".join(f"<span class='l'><b>{a}</b>{b}</span>{cell(f'{x[0]}-{x[1]}', f'{x[2]:+.1f}u' if sum(x[:2]) else '', 'g')}{cell(f'{100 * x[0] / sum(x[:2]):.0f}%' if sum(x[:2]) else chr(8211), '', 'g')}"
                       for a, b, x in (("Past games", "Before January 1", OVER_PAST["all"]), ("2025\u201326", "", OVER_PAST["2025"]), ("2026\u201327", "Before January 1", OVER_PAST["2026"]), ("New games", "From January 1", (r["w"], n - r["w"], r["u"]))))
        b = ("<div class='v'><b>Over 6.5 when it's juiced</b>When the total is 6.5 and the over has the lower price, bet the over.</div>" + f"<div class='pb' role='img' aria-label='{n} of {OVER_N} bets'><i style='width:{100 * n / OVER_N:g}%'></i></div>"
             f"<div class='t'><span></span><b>Record</b><b>Win %</b>{rows}</div>")
        b += (f"<p><b>Result: {v}.</b> " + {"Passed": "It made more than luck would likely explain.", "Not proven": "It made a little, but that could be luck.", "Turned down": "It didn't make money on new games."}[v] + "</p>" if v else
              "<p><b>To pass:</b> the new games have to make money by more than luck would likely explain. That's roughly 63% or better.</p>")
        return _card("Test finished" if v else "Being tested now", f"{n} of {OVER_N} bets", b + f"<p class='sub'>Decided once, at {OVER_N} new bets, at the last total and price before the start. We found this while looking at something else, and the same idea at 5.5 lost 16.6 units, so some of the past record is probably luck.</p>")

    def wsys(k, r):
        (code, name, rule, size), n, v, (y0, y1) = WSYS[k], r["n"], r.get("verdict"), r["past"]
        both = [a + b for a, b in zip(y0, y1)]
        rows = "".join(f"<span class='l'><b>{a}</b>{b}</span>{cell(f'{x[0]}-{x[1]}', f'{x[2]:+.1f}u' if sum(x[:2]) else '', 'g')}{cell(f'{100 * x[0] / sum(x[:2]):.0f}%' if sum(x[:2]) else chr(8211), '', 'g')}"
                       for a, b, x in (("Past games", "Before January 1", both), ("2025\u201326", "", y0), ("2026\u201327", "Before January 1", y1), ("New games", "From January 1", (r["w"], n - r["w"], r["u"]))))
        b = (f"<div class='v'><b>{code}, {E(name[0].lower() + name[1:])}</b>{E(rule)}</div><div class='pb' role='img' aria-label='{n} of {size} bets'><i style='width:{100 * n / size:g}%'></i></div>"
             f"<div class='t'><span></span><b>Record</b><b>Win %</b>{rows}</div>")
        b += (f"<p><b>Result: {v}.</b> " + {"Passed": "It won more than luck would likely explain.", "Not proven": "It won a little more than it needed, but that could be luck.", "Turned down": "It didn't win enough on new games."}[v] + "</p>" if v else
              f"<p><b>To pass:</b> about {r['bar']:.0f}% or better on the new games.</p>")
        why = ("This started as men's system S3 with one part taken out. The men's version is about even, so we trust this one least." if k == "w3" else "We picked this range after looking at road favorites of every size, so some of the past record is probably luck." if k == "w4" else "This was one of the best of about 1,600 ideas we checked, so some of the past record is probably luck.")
        if k in ("w1", "w4"):
            why += " Every game here also counts in the home underdogs test."
        return _card("Test finished" if v else "Being tested now", f"{n} of {size} bets", b + f"<p class='sub'>Decided once, at {size} new bets, at the last line and price before tip. {why}</p>")

    def fade(r):
        n, v = r["n"], r.get("verdict")
        pct = lambda x: cell(f"{100 * x[0] / sum(x[:2]):.0f}%", "", "g")
        rows = "".join(f"<span class='l'><b>{a}</b>{b}</span>{cell(f'{x[0]}-{x[1]}', f'{x[2]:+.1f}u' if len(x) > 2 else '', 'g')}{pct(x) if sum(x[:2]) else cell(chr(8211), '', 'g')}"
                       for a, b, x in (("Past games", "Before December 31", FADE_PAST["all"]), ("They liked the favorite", "", FADE_PAST["fav"]), ("They liked the underdog", "", FADE_PAST["dog"]), ("New games", "From December 31", (r["w"], n - r["w"], r["u"]) if n else (0, 0))))
        b = ("<div class='v'><b>Fade all three</b>When all three models like the same side of the spread, bet the other side.</div>" + f"<div class='pb' role='img' aria-label='{n} of {FADE_N} bets'><i style='width:{100 * n / FADE_N:g}%'></i></div>"
             f"<div class='t'><span></span><b>Record</b><b>Win %</b>{rows}</div>")
        b += (f"<p><b>Result: {v}.</b> " + {"Passed": "It made more than luck would likely explain.", "Not proven": "It made a little, but that could be luck.", "Turned down": "It didn't make money on new games."}[v] + "</p>" if v else
              "<p><b>To pass:</b> the new games have to make money by more than luck would likely explain. That's roughly 58% or better.</p>")
        return _card("Test finished" if v else "Being tested now", f"{n} of {FADE_N} bets", b + f"<p class='sub'>Decided once, at {FADE_N} new bets, at the last line and price before tip. This was the best of about 20 fades we checked, so some of the past record is probably luck.</p>")

    def neut(r):
        n, v = r["n"], r.get("verdict")
        c2 = lambda x: cell(f"{100 * x[0] / sum(x[:2]):.0f}%", f"{x[0]}-{x[1]}", "g") if sum(x[:2]) else cell(chr(8211), "0-0", "g")
        rows = "".join(f"<span class='l'><b>{a}</b>{b}</span>{cell(f'{x[0]}-{x[1]}', f'{x[2]:+.1f}u' if sum(x[:2]) else '', 'g')}{cell(f'{100 * x[0] / sum(x[:2]):.0f}%' if sum(x[:2]) else chr(8211), '', 'g')}"
                       for a, b, x in (("Past games", "Before January 1", NEUT_PAST["all"]), ("2024\u201325", "", NEUT_PAST["2025"]), ("2025\u201326", "", NEUT_PAST["2026"]), ("2026\u201327", "Before January 1", NEUT_PAST["2027"]), ("New games", "From January 1", (r["w"], n - r["w"], r["u"]))))
        line = lambda nm_, past, new: f"<span class='l'><b>{nm_}</b></span>{c2(past)}{c2(new)}"
        head = "<span></span><b>Past games</b><b>New games</b>"
        b = ("<div class='v'><b>Neutral-site underdog</b>" + NEUT_RULE + f"</div><div class='pb' role='img' aria-label='{n} of {NEUT_N} bets'><i style='width:{100 * n / NEUT_N:g}%'></i></div><div class='t'><span></span><b>Record</b><b>Win %</b>{rows}</div>")
        b += (f"<p><b>Result: {v}.</b> " + {"Passed": "It won more than luck would likely explain.", "Not proven": "It won a little more than it needed, but that could be luck.", "Turned down": "It didn't win enough on new games."}[v] + "</p>" if v else
              f"<p><b>To pass:</b> about {r['bar']:.0f}% or better on the new games.</p>")
        b += ("<p style='margin-top:6px'><b>By size of spread</b></p><p class='sub'>For information only. Every size counts in the test.</p><div class='t'>" + head + "".join(line("Getting " + x[2], x[3], r["by"][x[2]]) for x in NEUT_SIZE) + "</div>"
              "<details><summary>Every size</summary><div class='t' style='margin-top:10px'>" + head + "".join(line(x[2], x[3], r["by"][x[2]]) for x in NEUT_BANDS) + "</div></details>"
              "<p style='margin-top:6px'><b>At the opening line</b></p><p class='sub'>Also for information. It can count a different set of games, because the favorite or the line can change.</p><div class='t'>" + head + line("Opening line", NEUT_PAST["open"], r["open"]) + "</div>")
        return _card("Test finished" if v else "Being tested now", f"{n} of {NEUT_N} bets", b + f"<p class='sub'>Decided once, at {NEUT_N} new bets, at the last line and price before tip. We found this after trying a few dozen splits, so some of the past record is probably luck. Most games like this come in November and March.</p>")

    def jan(r):
        n, v = r["n"], r.get("verdict")
        b = f"<div class='v'><b>January road underdog</b>{JAN_RULE}</div>" + jan_rows(r)
        if v:
            b += f"<p><b>Result: {v}.</b> " + {"Passed": "It held up for a third January.", "Not proven": "It could still be luck. Test it again next January.", "Turned down": "It didn't win enough on new games."}[v] + "</p>"
        else:
            b += "<p><b>After January 31:</b></p><div>" + "".join(f"<div class='row'><span><b>{x}</b><span>{y}</span></span></div>" for x, y in (
                ("60% or better", "Passes. It could become a pick next January"), ("53% up to 60%", "Not proven. Test it again next January"), ("Under 53%", "Turned down"))) + "</div>"
        return _card("Test finished" if v else "Being tested now", f"{n} bet{'s' if n != 1 else ''}" if v else f"{n} so far, ends January 31",
                     b + "<p class='sub'>Decided once, after the last January game, at the last line and price before tip. Prices from 1.77 to 1.99. Expect about 115 to 140 bets. We found this after checking many month and tag combinations, so some of the past record is probably luck.</p>")

    def weak(r):
        n, v = r["n"], r.get("verdict")
        say = {"No bet": "They lost overall and in the new games, so they're now No bet.", "Cleared": "They won overall and in the new games, so the weaker label is gone.", "Split": "The new games and the full record disagreed, so they stay marked as weaker."}
        rows = "".join(f"<span class='l'><b>{a}</b>{b}</span>" + (cell(f"{r[k][0]}-{r[k][1]}", f"{r['u'][k]:+.1f}u", "w" if r["u"][k] > 0 else "g") + cell(f"{100 * r[k][0] / sum(r[k]):.0f}%", "", "w" if r["u"][k] > 0 else "g") if sum(r[k]) else cell("0-0", "", "g") + cell("\u2013", "", "g"))
                       for k, a, b in (("weak", "Also fits S2 or S6", ""), ("rest", "Doesn't fit them", ""), ("new", "Also fits, new games", "From December 31")))
        b = ("<div class='v'><b>Pass on weaker picks?</b>System picks that also fit S2 or S6, two losing systems.</div>"
             f"<div class='t'><span></span><b>Record</b><b>Win %</b>{rows}</div>")
        if v:
            b += f"<p><b>Result: {'Passing on them' if v == 'No bet' else v}.</b> {say[v]}</p>"
        else:
            b += "<div>" + "".join(f"<div class='row'><span><b>{x}</b><span>{y}</span></span></div>" for x, y in (("Losing overall and in the new games", "They become No bet"), ("Winning overall and in the new games", "The weaker label goes away"), ("Split between the two", "They stay marked as weaker"))) + "</div>"
        return _card("Test finished" if v else "Being tested now", f"{n} games", b + "<p class='sub'>Decided once, after January 31, on every game through then. We moved this from 50 games on January 1, because S2 and S6 did best in past Januaries. Losing means down units at 1.91.</p>")

    def etot(r):
        n, v = r["n"], r.get("verdict")
        b = ("<div class='v'><b>Early totals</b>Bet the total the first time our number is 4+ points off it, more than 12 hours before tip. At past opening totals this went 236-190.</div>"
             f"<div class='pb' role='img' aria-label='{n} of {ETOT_N} bets'><i style='width:{100 * n / ETOT_N:g}%'></i></div>")
        if n:
            b += f"<p><b>New bets: {r['w']}-{n - r['w']}</b>, {r['u'] if abs(r['u']) >= 0.05 else 0:+.1f} units. Totals moved our way {r['for']} times and against us {r['against']}.</p>"
        if v:
            b += f"<p><b>Result: {v}.</b> " + {"Passed": "Betting early made more than luck would likely explain.", "Not proven": "It made a little, but that could be luck.", "Turned down": "It didn't make money at the early total."}[v] + "</p>"
        else:
            b += f"<p><b>To pass:</b> it has to make money at the early total, by more than luck would likely explain.</p><p class='sub'>We decide once, at {ETOT_N} bets. It makes no picks while it runs.</p>"
        return _card("Test finished" if v else "Being tested now", f"{n} of {ETOT_N} bets", b)

    def early(r):
        n, v = r["n"], r.get("verdict")
        b = ("<div class='v'><b>Early lines</b>Bet the winner, total or puck line the first time our chance is 1+ point above the price, more than 12 hours before puck drop. Past openers came out about even over two seasons.</div>"
             f"<div class='pb' role='img' aria-label='{n} of {EARLY_N} bets'><i style='width:{100 * n / EARLY_N:g}%'></i></div>")
        if n:
            b += f"<p><b>New bets: {r['w']}-{n - r['w']}</b>, {r['u'] if abs(r['u']) >= 0.05 else 0:+.1f} units. Lines moved our way {r['for']} times and against us {r['against']}.</p>"
        if v:
            b += f"<p><b>Result: {v}.</b> " + {"Passed": "Betting early made more than luck would likely explain.", "Not proven": "It made a little, but that could be luck.", "Turned down": "It didn't make money at the early price."}[v] + "</p>"
        else:
            b += f"<p><b>To pass:</b> it has to make money at the early price, by more than luck would likely explain.</p><p class='sub'>We decide once, at {EARLY_N} bets. Lines moving our way is a good sign but isn't enough. It makes no picks while it runs.</p>"
        return _card("Test finished" if v else "Being tested now", f"{n} of {EARLY_N} bets", b)

    waiting = lambda what, why, note: _card("Up next", "Not started", f"<div class='v'><b>{what}</b>{why}</div><p class='sub'>{note}</p>")
    P=_page("nba","Spread: small sign of an edge",1,"Mixing in our spread came slightly closer than the line alone. Our total did not.",
     _card("How close we get","1,398 past games",_miss([("Spread","points off",("11.00","10.93","10.91")),("Total","points off",("14.83","14.48","14.50"))])+f"<p class='sub'>{MISS}</p>")
     +live(R["nba"]) + etot(R["etot"])
     +_card("Making our total better","1,410 games","<div class='t q4'><span class='l'>Average miss</span><b>Ours</b><b>Opening</b><b>Closing</b><span class='l'><b>Total</b>points off</span><span class='c g'>14.9</span><span class='c g'>14.8</span><span class='c w'>14.5</span></div><p class='sub'>One idea at a time. It has to lower our miss on past seasons first, then on new games.</p>"
       +_log([("Referees","Some crews call more fouls","Next"),("Expected minutes","Who will really play, and how long","Waiting"),("Late scratches","How far the total should move for each player","Waiting"),("More or less weight on recent games","Five versions, no real gain","Turned down"),("Pulling teams closer to average","Three versions, no real gain","Turned down"),("League-wide scoring changes","Three versions, no real gain","Turned down"),("Pace apart from efficiency","Three versions, no real gain","Turned down")]))
     +_card("Changes we've tried","",_log([("Back-to-back games","Takes 1.5 points off a team that played last night","In use"),("Who is out","Adjusts for injured players","In use"),("Our total against the line","Missed by more than the line, even when mixed","Turned down")])))
    P+=_page("ncaab","No edge over the line yet",0,"None of the three models beat the line on the spread or the total. Picks here come only from your systems.",
     _card("How close we get","Spread",_miss([("Our model","989 games",("9.24","9.02","9.04")),("Warren Nolan","900 games",("9.54","9.10","9.11")),("Haslametrics","881 games",("9.57","9.15","9.17"))])+f"<p class='sub'>{MISS} Games differ by model, so compare across each row.</p>")
     +_card("How close we get","Total",_miss([("Our model","1,056 games",("13.53","13.25","13.28")),("Warren Nolan","949 games",("14.13","13.24","13.29")),("Haslametrics","926 games",("13.86","13.25","13.29"))]))
     +fade(R["fade"]) + jan(R["jan"]) + neut(R["neut"]) + weak(R["weak"])
     +waiting("Give recent games more weight","Checks whether a team's current form tells us something its season rating misses.","Tested on past seasons first. It only moves on to new games if it helps there.")
     +_card("Changes we've tried","",_log([("Last season as a starting point","Adjusted for the players still on the roster","In use"),("Players who sat out","Uses who missed the team's last game","In use"),("Mixing each model with the line","No clear gain for any of the three","Turned down"),("Betting when all three agree","119-158 in past games","Turned down")])))
    P+=_page("ncaaw","Spread: our best sign of an edge",1,"Mixing in our spread came closer than the line alone, by the clearest margin of any sport. The total is not proven.",
     _card("How close we get","Past games",_miss([("Spread","1,187 games",("9.99","9.94","9.89")),("Total","1,170 games",("12.59","12.50","12.49"))])+f"<p class='sub'>{MISS}</p>")
     +live(R["ncaaw"])
     +slice_card(R["slices"], "model")
     +"".join(wsys(k, r) for k, r in R["wsys"].items())
     +_card("Changes we've tried","",_log([("Our own women's settings","Chosen on two past seasons, with no betting lines used","In use"),("Mixing our total with the line","The gain was too small to rule out luck","Not proven")])))
    cal = [("30 to 40%", 466, 36.4, 34.8), ("40 to 45%", 564, 42.8, 46.1), ("45 to 50%", 749, 47.5, 50.5), ("50 to 55%", 749, 52.5, 49.5), ("55 to 60%", 564, 57.2, 53.9), ("60 to 70%", 466, 63.6, 65.2)]
    err = [("Our old model", "0.6676", ""), ("Ours with recent form", "0.6604", "w"), ("The market", "0.6544", "")]
    P += _page("nhl", "Closer, but no edge over the line", 0, "Adding recent form closed about half the gap to the market this season. The market is still more accurate, so our model doesn't make NHL picks.",
               _card("How close we get", "This season", "<div class='t two'>" + "".join(f"<span class='l'><b>{n}</b></span><span class='c {c or 'g'}'>{x}</span>" for n, x, c in err)
                     + "</div><p class='sub'>Miss score on our win chances. Lower is better, and a coin flip is 0.6931. Games through December 25. Last season form made little difference.</p>")
               + _card("When we say 55%, do they win 55%?", "", "<div class='t'><span class='l c0'>Our win chance</span><span class='l c0'>We said</span><span class='l c0'>They won</span>"
                       + "".join(f"<span class='l'><b>{n}</b>{k} teams</span><span class='c g'>{x}%</span><span class='c g'>{y}%</span>" for n, k, x, y in cal) + "</div><p class='sub'>From 1,855 past games. Close numbers mean the percentages can be trusted. They don't mean a bet is profitable.</p>")
               + gate(R["gate"]) + over(R["over"]) + early(R["early"])
               + _card("Changes we've tried", "", _log([("Recent form", "Shot quality over the last 10 games. Added December 29", "In use"), ("First period from the total and money line", "Beat our old first-period number on over 1.5 in both seasons", "In use"), ("Back-to-back games", "Lowers scoring for the tired team, raises it for the opponent", "In use"), ("Expected goals", "Half goals, half shot quality", "In use"),
                                                        ("Missing skaters", "Tested with who actually dressed, no reliable gain", "Turned down"), ("Rest, busy weeks and travel", "No reliable gain from any of the three", "Turned down"), ("Starting goalies", "Three versions, no reliable gain", "Turned down"),
                                                        ("Mixing our win chance with the market", "The market did better alone", "Turned down"), ("Betting every money line we liked", "584-708, down 63 units", "Turned down"),
                                                        ("Both models like the same winner", f"{R['both'][0]}-{R['both'][1]} this season, {R['both'][2]:+.0f} units. Agreeing isn't an edge", "Turned down"),
                                                        ("Averaging our number with NHL Daily Analytics", "Slightly closer in 617 games, but it could be luck. The market is still closer", "Not proven"),
                                                        ("Our own gate, in regulation", "147-125 over two seasons, down 9 units", "Turned down")])))
    P+=_page("tennis","Not tested against sportsbooks yet",0,"It beats using a player's own average, but we don't know if it beats a sportsbook's ace line.",
     _card("How close we get","Past matches",f"<div class='t'><span></span><span class='l c0'>Ours</span><span class='l c0'>Own average</span><span class='l'><b>Women</b>aces off</span><span class='c w'>1.65</span><span class='c g'>1.84</span><span class='l'><b>Men</b>aces off</span><span class='c w'>2.76</span><span class='c g'>3.38</span></div><p class='sub'>Average aces off per player. Lower is better.</p>")
     +"<div class='card'><div class='hd'><h3>Up next</h3><span>0 of 100 picks</span></div><div class='v'><b>Our ace numbers against real lines</b>This tells us if the model can make money, so it matters more than any change below.</div><div class='pb' role='img' aria-label='0 of 100 picks'><i style='width:0%'></i></div></div>"
     +winner_card()
     +_card("When we say 65%, do they win 65%?","","<div class='t'><span class='l c0'>Our chance for the favorite</span><span class='l c0'>Men won</span><span class='l c0'>Women won</span>"+"".join(f"<span class='l'><b>We said {a}%</b></span>{cell(f'{x}%','','g')}{cell(f'{y}%','','g')}" for a,x,y in((55,52,53),(65,63,64),(75,74,75),(86,88,86)))+"</div><p class='sub'>Who wins, on 11,400 matches from 2023 to 2025, set on earlier years only. Close numbers mean the chances can be trusted. They don't mean a bet is profitable.</p>")
     +_card("Changes we've tried","",_log([("Our own Elo, for who wins","Mixed with serve and return. The chances got closer to what happened for men and women, though the favorite is the same player about as often","In use"),("Our own Elo, for aces","Looked like a small gain for men, then showed none in the finished model","Turned down"),("Elo from this year only, for who wins","No steady gain on top of our Elo, early or late in the season","Turned down"),("First serves in and won, last 10 matches","No steady gain","Turned down"),("Surface, venue and opponent","How often this opponent gets aced, and where","In use"),
      ("How much aces swing","Big servers are steadier for their size, so their chances are tighter. Helped men and women in every year from 2023 to 2025","In use"),("Last 10 matches","A small nudge when a player has been hitting more or fewer aces than expected","In use"),("10-point tiebreak at majors","The real rule. Adds about 0.2% more aces","In use"),
      ("Time on court in the last match","Long matches do seem to cut aces at majors, but the size changed too much by year","Not proven"),("Age","Older players hit slightly fewer, but it added little once the last 10 matches were in","Not proven"),
      ("Long matches","Lower ace rates in three sets for women, but it hurt some higher lines","Not proven"),("Head to head","Past meetings didn't improve the next projection","Turned down"),("Left-handers","No gain serving or returning","Turned down"),("Indoor or outdoor","Men only. The venue already covers it","Turned down")])))
    S = [("nba", "NBA"), ("ncaab", "NCAAB"), ("ncaaw", "NCAAW"), ("nhl", "NHL"), ("tennis", "Tennis")]
    how = (f"<div class='how'><details><summary>How a change gets into a model</summary><ol><li>One change per sport at a time.</li><li>We set what it takes to pass before the test starts.</li><li>It runs quietly on {TEST_N} new games. Picks don't change.</li>"
           "<li>It passes only if it beats the line and our current model.</li><li>Pass or fail, it goes on the list.</li></ol></details></div>")
    sw = "<div class='sw' role='group' aria-label='Sport'>" + "".join(f"<button data-s='{k}' aria-pressed='false'>{n}</button>" for k, n in S) + "</div>"
    js = ("<script>(function(){function go(k){document.querySelectorAll('.sw button').forEach(function(b){var o=b.dataset.s===k;b.classList.toggle('on',o);b.setAttribute('aria-pressed',o)});"
          "document.querySelectorAll('.sp').forEach(function(p){p.hidden=p.dataset.s!==k})}document.querySelector('.sw').addEventListener('click',function(e){var b=e.target.closest('button');if(b)go(b.dataset.s)});go('nba')})()</script>")
    run = sum("verdict" not in r for r in [R["nba"], R["ncaaw"], *R["slices"].values(), R["gate"], R["early"], R["etot"], R["weak"], R["fade"], R["over"], R["neut"], R["jan"], *R["wsys"].values()])
    return (f"<style>{MODEL_CSS}</style>" + tiles((2, "Models with a sign of an edge: NBA and women's spread"), (run, "Tests running now, on new games only")) + "<div class='list' style='margin-top:12px'><a class='btn' href='model_book.html'>Model book: log loss, Brier and what goes in</a></div>" + sw + P
            + "<div style='height:14px'></div>" + how + "<p class='foot'>Past-game numbers come from our saved games. Past results don't promise future ones.</p>" + js)


def build(now):
    P = read_picks()
    try:
        juice_load(now)
    except Exception as e:                                                                         # the pages still build without it
        print("juice skipped:", repr(e)[:200])
    N = Nba(now)
    FORM.update(form_find("NBA", N))
    try:
        K = Nhl(now)
        FORM.update(form_find("NHL", K))
    except Exception as e:
        print("NHL skipped:", repr(e)[:200])
        K = None
    grade(P, N.done, K.games if K else {})
    full, wait = N.cards(P)
    ice = K.cards(P) if K else []
    men, MC, cn, women, WC, WW = None, [], None, None, [], []
    try:
        men = Men(now)
        FORM.update(form_find("NCAAB", men))
        MC = men.cards(P)
        cn = len(MC)
    except Exception as e:
        print("men's college skipped:", repr(e)[:200])
        men = None
    try:
        women = Women(now)
        FORM.update(form_find("NCAAW", women))
        WC, WW = women.cards(P)
    except Exception as e:
        print("women's college skipped:", repr(e)[:200])
        women = None
    ten, TC = None, []
    try:
        ten = Tennis(now)
        TC = ten.cards()
    except Exception as e:
        print("tennis skipped:", repr(e)[:200])
        ten = None
    col, wom = [(t, h) for t, y, h in MC if y], [(t, h) for t, y, h in WC if y]
    run = nba.parse_time((__import__("json").load(open(nba.STATE)) or {}).get("run")) or now
    sub = f"{now:%A, %B %-d}. Updated {nba.t12(run, '%-I:%M %p')} ET, about every 15 min."
    npk = sum(k for _, k, _ in full)
    # NBA page: games with a pick first, then by start time
    order = sorted(full, key=lambda x: (not x[1], x[0]["tip_et"]))
    b = N.G["our"]["bands"] if N.G["our"] else []
    best = max((r[1][0] for r in b if sum(split(r[1][0])) >= MIN_N), key=lambda r: split(r)[0] / sum(split(r)), default="0-0")
    w, l = split(best)
    body = tiles((len(full), "Games with a line"), (npk, "Picks right now"), record_tile(P, "NBA"), (f"{100 * w / max(w + l, 1):.0f}%", f"Our best spread record by lean size, {best}"))
    os.makedirs(OUT, exist_ok=True)
    try:
        open(f"{OUT}/nba_report.html", "w", encoding="utf-8").write(shell("nba", "NBA report", "NBA report", "Our model against ESPN BPI, and which kinds of bets have paid.", nba_report(now, N, P), run))
    except Exception as e:                                                                         # a report problem never stops the other pages
        print("NBA report skipped:", repr(e)[:200])
    if os.path.exists(f"{OUT}/nba_report.html"):
        body += "<div class='list' style='margin-top:12px'><a class='btn' href='nba_report.html'>Results report</a></div>"
    try:
        body += N.early()
    except Exception as e:                                                                         # the test never stops the page
        print("early totals skipped:", repr(e)[:160])
    body += sec("Picks first, then no bet", "Our model and ESPN BPI, side by side. Tap a bet type to switch the card.") + "<div class='list'>" + ("".join(h for _, _, h in order) or "<div class='card'>No games with a line right now.</div>") + "</div>"
    if wait:
        r = ""
        for g in wait:
            h, t = num(g.get("our_hm")), num(g.get("our_tot"))
            r += f"<div class='row'><span><b>{E(g['away'])} @ {E(g['home'])}</b><span>{nba.t12(nba.parse_time(g['tip_et']))}</span></span><em>{E(nba.by_text(g['away'], g['home'], h)) if h is not None else ''}{f'<br>total {t:.1f}' if t is not None else ''}</em></div>"
        body += sec("Waiting on a line", "Our model's number for each game until a sportsbook line is saved.") + f"<div class='list'><div class='card' style='gap:0'>{r}</div></div>"
    body += started_html(started(N, P, "NBA", lambda C: [h for _, _, h in C[0]]))
    body += history(P, "NBA") + f"<p class='foot'>{RULE} <a href='../nba.html'>Old NBA page</a></p>"
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/nba.html", "w", encoding="utf-8").write(shell("nba", "NBA", "NBA games", sub, body, run))
    if K:
        K.page(P, ice, sub, run)
    foot = lambda u, x: f"<p class='foot'>{RULE} <a href='../{u}'>Old {x} page</a>{' &middot; <a href="../report.html">Full results report</a>' if x == 'NCAAB' else ''}</p>"
    if men:
        open(f"{OUT}/ncaab.html", "w", encoding="utf-8").write(shell("ncaab", "NCAAB", "Men's college", sub, men.body(P, MC, started(men, P, "NCAAB", lambda C: [h for _, _, h in C])) + history(P, "NCAAB") + foot("ncaab.html", "NCAAB"), run))
    if women:
        open(f"{OUT}/ncaaw.html", "w", encoding="utf-8").write(shell("ncaaw", "NCAAW", "Women's college", sub, women.body(P, WC, WW, started(women, P, "NCAAW", lambda C: [h for _, h in sorted([(t, h) for t, _, h in C[0]] + [(datetime.fromisoformat(r["tip"]), women.waiting(r, True)) for r in C[1]])])) + history(P, "NCAAW") + foot("ncaaw.html", "NCAAW"), run))
    if ten:
        open(f"{OUT}/tennis.html", "w", encoding="utf-8").write(shell("tennis", "Tennis", "Tennis", ten.sub(), ten.body(TC, started(ten, P, "Tennis", lambda C: [h for _, h in C])) + foot("tennis.html", "Tennis"), run))
    try:
        try:
            open(f"{OUT}/ncaaw_report.html", "w", encoding="utf-8").write(shell("ncaaw", "Women's report", "Women's report", "Which kinds of bets have paid, by slice.", wbb_report(now), run))
        except Exception as e:                                                                     # a report problem never stops the other pages
            print("women's report skipped:", repr(e)[:200])
        open(f"{OUT}/model_book.html", "w", encoding="utf-8").write(shell("model", "Model book", "Model book", "Every model we run, what goes in it, and how well it holds up.", model_book(), run))
        open(f"{OUT}/model.html", "w", encoding="utf-8").write(shell("model", "Our models", "Our models", "What works, what we're testing, and what we turned down.", model_body(), run))
    except Exception as e:
        print("model page skipped:", repr(e)[:200])
    # Home: only the picks, then every sport
    cards = sorted([(nba.parse_time(g["tip_et"]), h) for g, k, h in full if k] + [(nba.parse_time(g["tip_et"]), h) for g, k, _, h in ice if k] + col + wom, key=lambda x: x[0])
    nice, hits = sum(x[1] for x in ice), [(x[0], m) for x in ice for m in x[2]]
    total = npk + nice + len(col) + len(wom)
    when = lambda T: f"Next {nba.t12(T[0])}" if T else "None posted yet"
    R = [("nba.html", "NBA", when([nba.parse_time(g["tip_et"]) for g in N.up]), f"{npk} pick{'' if npk == 1 else 's'}"),
         ("ncaab.html", "NCAAB", "Couldn't load this time" if cn is None else f"{cn} games with a line, {men.nfit} fit a system", f"{len(col)} pick{'' if len(col) == 1 else 's'}"),
         ("ncaaw.html", "NCAAW", f"{len(WC)} game{'' if len(WC) == 1 else 's'} with a line, {len(WW)} waiting", f"{len(wom)} pick{'' if len(wom) == 1 else 's'}"), ("nhl.html", "NHL", when([nba.parse_time(x[0]["tip_et"]) for x in ice]), f"{nice} pick{'' if nice == 1 else 's'}" + (f", {len(hits)} match{'' if len(hits) == 1 else 'es'}" if hits else "")), ("tennis.html", "Tennis", when([x[0] for x in ten.up]) if ten else "Couldn't load this time", f"{len(TC)} match{'' if len(TC) == 1 else 'es'}")]
    body = tiles((total, "Pick right now" if total == 1 else "Picks right now"), (len(N.up) + (cn or 0) + len(WC) + len(ice), "Games ahead, tennis not counted"), record_tile(P), (nba.t12(cards[0][0], "%-I:%M %p") if cards else "\u2013", f"First pick starts, {cards[0][0]:%A}" if cards else "No pick to start"))
    body += "<div class='list' style='margin-top:12px'><a class='btn' href='results.html'>Results</a></div>"
    body += sec("Soonest first", "Only bets that clear our bar, today and tomorrow. Tennis leans stay on the Tennis page until they have a record.") + "<div class='list'>" + ("".join(h for _, h in cards) or "<div class='card'>Nothing clears the bar right now. That's normal, and it means no bet.</div>") + "</div>"
    if hits:
        body += sec("System matches", "These fit a winning system that still has fewer than 100 games, so they aren't picks yet.") + "<div class='list'><div class='card' style='gap:0'>" + "".join(
            f"<a class='row' href='nhl.html#{E(g['game'])}'><span><b>{E(m['pick'].split(': ', 1)[1])}</b><span>{E(g['away'])} @ {E(g['home'])}, {nba.t12(nba.parse_time(g['tip_et']))}</span></span><em>{E(m['st'])}</em></a>" for g, m in hits) + "</div></div>"
    body += sec("Every sport") + "<div class='list'><div class='card' style='gap:0'>" + "".join(f"<a class='row' href='{u}'><span><b>{n}</b><span>{s}</span></span><em>{x}</em></a>" for u, n, s, x in R) + "</div></div>"
    body += history(P) + f"<p class='foot'>{RULE}</p>"
    open(f"{OUT}/index.html", "w", encoding="utf-8").write(shell("home", "Picks", "Picks right now", sub, body, run))
    try:
        page = f"<style>{RESULTS_CSS}</style>" + results_page(P, now, N.done, {g["game"]: g for g in nba.read(nhl.GAMES)})
        open(f"{OUT}/results.html", "w", encoding="utf-8").write(shell("home", "Results", "Results", "Every pick, every sport, in one place.", page, run))
    except Exception as e:                                                                         # a problem here never stops the other pages
        print("results page skipped:", repr(e)[:200])
    with open(PICKS, "w", newline="", encoding="utf-8") as f:
        W = csv.DictWriter(f, PF)
        W.writeheader()
        W.writerows([*P.values(), *FADES.values()])
    print(f"v2: {npk} NBA picks, {nice} NHL picks, {len(hits)} NHL matches, {len(col)} NCAAB picks of {len(MC)}, {len(wom)} NCAAW picks of {len(WC)}, {len(full)} NBA cards, {len(wait)} waiting, {len(P)} logged")


if __name__ == "__main__":
    build(datetime.now(ET))
