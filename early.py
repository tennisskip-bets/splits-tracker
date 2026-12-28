"""Men's college games two days out that already have a DraftKings line.

ScoresAndOdds is only read for today and tomorrow, so these cards have no bets or money percentages. The line comes from
ESPN's scoreboard, the same feed booklines.py uses. Nothing is saved: once the game is a day away it gets its normal card.
Called by build_page.py. Any failure just leaves these cards out.
"""
import html
import json
from datetime import datetime, timedelta

import requests

import ncaab_model as nm
import projections as pj
import systems
import wbb_tracker

DAYS = 2


def games(now, payload=None):
    """[{away, home, ids, tip, neutral, odds}] for games two days out with a spread or a total."""
    d = now + timedelta(days=DAYS)
    j = payload or requests.get(nm.SCOREBOARD.format(ymd=d.strftime("%Y%m%d")), headers=pj.BROWSER, timeout=20).json()
    out = []
    for ev in j.get("events") or []:
        try:
            c = ev["competitions"][0]
            t = {x["homeAway"]: x["team"] for x in c["competitors"]}
            o = wbb_tracker.odds_of(c)
            if o["spread"] is None and o["total"] is None:
                continue
            n = lambda s: t[s].get("location") or t[s].get("displayName") or ""
            out.append(dict(away=n("away"), home=n("home"), a=str(t["away"]["id"]), h=str(t["home"]["id"]), neutral=bool(c.get("neutralSite")), o=o,
                            tip=datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(nm.ET)))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            print("early lines: one game skipped", repr(e)[:80])
    return out


def numbers(G, now):
    """Our model, WarrenNolan and Haslametrics for each game, in the shape the normal cards use."""
    P = [{} for _ in G]
    day = (now + timedelta(days=DAYS)).strftime("%Y-%m-%d")
    try:
        base = json.load(open(nm.BASE, encoding="utf-8"))
        tb = [r for r in nm.read("ncaab_team_box.csv") if r["season"] == str(base["season"])]
        M = nm.Model(base, nm.read("season_games.csv"), tb, nm.read(f"ncaab_box_{base['season']}.csv"))
        for g, p in zip(G, P):
            if g["a"] in M.ix and g["h"] in M.ix:
                m, t = M.project(g["a"], g["h"], day, g["neutral"])
                p["ours"] = dict(spread_away=f"{m:.1f}", proj_total=f"{t:.1f}")
    except Exception as e:
        print("early lines: our model skipped", repr(e)[:120])
    for src, url, parse, turn in (("warren", pj.WARREN_URL.format(iso=day), pj.parse_warren, pj.warren_row), ("haslam", pj.HASLAM_URL, pj.parse_haslam, pj.haslam_row)):
        try:
            L = parse(pj.fetch(url))
            if src == "haslam":
                L = [g for g in L if g["date"] == f"{int(day[5:7])}/{int(day[8:10])}/{day[:4]}"]
            for g, p in zip(G, P):
                x, flip = pj.find(g["away"], g["home"], L)
                if x:
                    r = turn(x, flip)
                    p[src] = dict(spread_away=r["spread_away"], proj_total=r["proj_total"])
        except Exception as e:
            print(f"early lines: {src} skipped", repr(e)[:120])
    return P


def cards(now, taken, block, dec, stats, payload=None):
    """Page entries like the normal ones. taken: ids already on the page; block: build_page.models_block; dec: American to decimal."""
    G = [g for g in games(now, payload) if systems.gid(f"{g['away']} @ {g['home']}") not in taken]
    out = []
    for g, p in zip(G, numbers(G, now) if G else []):
        o, name = g["o"], f"{g['away']} @ {g['home']}"
        mv = []
        for k, a, b, f in (("Spread", o["open_spread"], o["spread"], "{:+g}"), ("Total", o["open_total"], o["total"], "{:g}")):
            if None not in (a, b):
                mv.append(f"{k} opened {f.format(a)}, " + ("no move" if a == b else f"now {f.format(b)}"))
        if None not in (o["ml_away"], o["ml_home"]):
            mv.append(f"Money line: {g['away']} {dec(o['ml_away'])}, {g['home']} {dec(o['ml_home'])}")
        out.append({"tip": g["tip"], "name": name, "html":
                    f'<div class="card" id="{systems.gid(name)}" data-n="{html.escape(name.lower())}" data-tip="{int(g["tip"].timestamp())}" data-flags="0" data-rev="0" data-sys="0" data-day="{DAYS}">'
                    f'<div class="top"><h2>{html.escape(name)}</h2><div class="bd"><span class="badge">Early line</span></div></div>'
                    f'<p class="sub">Tip {g["tip"]:%a} {g["tip"]:%-I:%M %p} ET \u00b7 DraftKings line</p>{block(p, g["away"], g["home"], o["spread"], o["total"], stats)}'
                    f'<p class="sub">{html.escape(". ".join(mv))}{"." if mv else ""} Bets and money percentages start the day before the game.</p></div>'})
    print(f"early lines: {len(out)} games two days out")
    return out
