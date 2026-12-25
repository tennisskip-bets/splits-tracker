"""One-time check: which MLB history can GitHub read for a model test? Writes mlb_probe.txt. Changes nothing else.

Each check stands alone, so one blocked site never hides the others. No retries around a block: a refusal is the answer.
"""
import csv
import io
import re
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

import nba_tracker as nb

SAO = "https://www.scoresandodds.com/"
STATS = "https://statsapi.mlb.com/api/"
SAVANT = "https://baseballsavant.mlb.com/"
ESPN = "https://sports.core.api.espn.com/v2/sports/baseball/leagues/mlb/events/"
OUT = []


def say(s=""):
    print(s)
    OUT.append(str(s))


def get(url, **p):
    time.sleep(1.5)
    r = requests.get(url, params=p or None, headers=nb.UA, timeout=60)
    r.raise_for_status()
    return r


def check(title, fn, *a):
    try:
        say(f"  {title}: {fn(*a)}")
    except Exception as e:
        say(f"  {title}: FAILED {type(e).__name__} {str(e)[:110]}")


def splits(sport, day):
    st = nb.module("splits_tracker.py", [("ncaab", sport)])
    r = get(SAO + sport + "/consensus-picks", date=day)
    shown = st.page_date(r.text)
    if shown != day:                                        # the site can quietly show today instead
        return f"NO, page is for {shown}, not the day asked"
    rows = st.parse(r.text)
    full = [x for x in rows if x["bets_a"] is not None]
    n = {m: sum(x["market"] == m for x in full) for m in ("moneyline", "spread", "total")}
    ex = next((x for x in full if x["market"] == "moneyline"), None)
    tail = f"; e.g. {ex['slug']}: {ex['side_a']} {ex['bets_a']}% bets, {ex['money_a']}% money" if ex else ""
    return f"{'YES' if full else 'NO'}, {len({x['slug'] for x in rows})} games, with percentages: {n}{tail}"


def odds_page(day):
    r = get(SAO + "mlb", date=day)
    s = BeautifulSoup(r.text, "html.parser")
    cards = s.find_all("div", class_="event-card", id=re.compile(r"^mlb\.\d+$"))
    if not cards:
        return "no game cards"
    fields = sorted({t["data-field"] for t in cards[0].select("[data-field]")})
    text = cards[0].get_text(" ", strip=True)
    days = sorted({datetime.fromtimestamp(int(c["data-time"]), nb.ET).strftime("%Y-%m-%d") for c in cards if str(c.get("data-time", "")).isdigit()})
    return f"{len(cards)} games, dates on cards {days}\n    fields: {', '.join(fields)}\n    first card: {text[:330]}"


def event_page(day):
    r = get(SAO + "mlb", date=day)
    st = nb.module("splits_tracker.py", [("ncaab", "mlb")])
    ev = st.parse_main_events(r.text)
    if not ev:
        return "no events found"
    eid, slug = next(iter(ev.items()))
    p = get(st.EVENT_URL.format(eid))
    rows = st.parse_details(p.text, slug)
    text = BeautifulSoup(p.text, "html.parser").get_text(" ", strip=True)
    five = [text[max(0, m.start() - 40):m.end() + 60] for m in re.finditer(r"(?:1st|first)\s*(?:5|five)|\bF5\b|5 innings", text, re.I)][:3]
    return f"{slug}: {len(rows)} split rows, first-five mentions: {five or 'none'}"


def statcast(day):
    t = time.time()
    r = get(SAVANT + "statcast_search/csv", all="true", type="details", player_type="pitcher", game_date_gt=day, game_date_lt=day,
            hfGT="R|", hfSea=day[:4] + "|", min_pitches="0", min_results="0", group_by="name", sort_col="pitches", sort_order="desc", min_pas="0")
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    if not rows or "game_pk" not in rows[0]:
        return f"NO usable rows ({len(rows)}); starts: {r.text[:80]!r}"
    want = ["estimated_woba_using_speedangle", "launch_speed", "pitcher", "batter", "p_throws", "stand", "inning", "events", "game_date"]
    days = sorted({x["game_date"] for x in rows})
    xw = sum(bool(x.get("estimated_woba_using_speedangle")) for x in rows)
    return (f"YES, {len(rows)} pitches, {len({x['game_pk'] for x in rows})} games, dates {days}, {len(rows[0])} columns, expected wOBA on {xw}, "
            f"missing: {[w for w in want if w not in rows[0]] or 'none'}, {len(r.content) / 1e6:.1f} MB in {time.time() - t:.0f}s"
            + (" (hit the 25,000-row cap)" if len(rows) >= 25000 else ""))


def table(path, **p):
    r = get(SAVANT + path, csv="true", **p)
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    if not rows or "<" in (list(rows[0])[0] or ""):
        return "NO, came back as a web page, not a table"
    return f"YES, {len(rows)} rows; columns: {', '.join(map(str, list(rows[0])[:14]))}"


def feed(day):
    j = get(STATS + "v1/schedule", sportId=1, date=day, gameType="R", hydrate="probablePitcher,lineups,linescore,team,venue,weather").json()
    G = [g for d in j.get("dates", []) for g in d["games"]]
    if not G:
        return "no games"
    pp = sum(bool(g["teams"]["home"].get("probablePitcher") and g["teams"]["away"].get("probablePitcher")) for g in G)
    lu = sum(len((g.get("lineups") or {}).get("homePlayers", [])) >= 9 for g in G)
    inn = sum(len((g.get("linescore") or {}).get("innings", [])) >= 5 for g in G)
    done = [g for g in G if g["status"]["abstractGameState"] == "Final"]
    out = f"{len(G)} games, both starters {pp}, lineups {lu}, runs by inning {inn}"
    if done:
        b = get(STATS + f"v1/game/{done[0]['gamePk']}/boxscore").json()
        t = b["teams"]["home"]
        relief = [(t["players"][f"ID{i}"]["person"]["fullName"], t["players"][f"ID{i}"]["stats"]["pitching"].get("numberOfPitches")) for i in t["pitchers"]]
        info = [f"{i.get('label')}: {i.get('value', '')[:60]}" for i in b.get("info", []) if i.get("label") in ("Weather", "Wind", "Umpires", "HP")]
        out += f"\n    {t['team']['name']} pitchers and pitch counts: {relief}\n    batting order saved: {len(t.get('battingOrder', []))}; {info}"
    return out


def espn_odds(day):
    j = get("https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard", dates=day.replace("-", "")).json()
    ev = j.get("events", [])
    if not ev:
        return "no games"
    o = get(ESPN + f"{ev[0]['id']}/competitions/{ev[0]['id']}/odds").json().get("items", [])
    if not o:
        return f"{len(ev)} games, no odds kept"
    x = o[0]
    h = x.get("homeTeamOdds", {})
    return (f"{len(ev)} games; {ev[0]['shortName']}: {x.get('provider', {}).get('name')}, home moneyline {h.get('moneyLine')}, total {x.get('overUnder')}, "
            f"open {bool(h.get('open'))}, close {bool(h.get('close'))}")


def main():
    say(f"MLB data check, {datetime.now(ZoneInfo('America/New_York')):%Y-%m-%d %I:%M %p} ET")
    say("\n1. ScoresAndOdds: bets % and money % for past days")
    for d in ("2026-07-10", "2025-07-11", "2024-07-12", "2023-07-14", "2022-07-15", "2021-07-16", "2020-08-14", "2019-07-12"):
        check(f"MLB {d}", splits, "mlb", d)
    say("\n   Same thing for the other sports (could backfill those trackers too)")
    for sp, ds in (("ncaab", ("2026-02-07", "2025-02-08", "2024-02-10")), ("nba", ("2026-02-06", "2025-02-07", "2024-02-09")),
                   ("nhl", ("2026-01-10", "2025-02-08", "2024-02-10"))):
        for d in ds:
            check(f"{sp.upper()} {d}", splits, sp, d)
    say("\n2. ScoresAndOdds: scores, odds and starters")
    for d in ("2026-07-10", "2025-09-12", "2022-07-15"):
        check(d, odds_page, d)
    check("One game's own page 2026-07-10", event_page, "2026-07-10")
    say("\n3. Baseball Savant: every pitch, one day at a time")
    for d in ("2026-07-10", "2023-07-14", "2021-07-16"):
        check(d, statcast, d)
    check("Pitcher expected stats 2026", lambda: table("leaderboard/expected_statistics", type="pitcher", year=2026, min=1))
    check("Batter expected stats 2026", lambda: table("leaderboard/expected_statistics", type="batter", year=2026, min=1))
    check("Park factors 2026", lambda: table("leaderboard/statcast-park-factors", type="year", year=2026, batSide="", stat="index_wOBA", condition="All", rolling=""))
    say("\n4. MLB's own feed: starters, lineups, bullpen pitch counts, weather")
    for d in ("2026-07-10", "2023-07-14", "2021-07-16"):
        check(d, feed, d)
    say("\n5. ESPN: past odds (backup for games after Aug 2025)")
    for d in ("2026-07-10", "2025-09-12"):
        check(d, espn_odds, d)
    open("mlb_probe.txt", "w", encoding="utf-8").write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    sys.exit(main())
