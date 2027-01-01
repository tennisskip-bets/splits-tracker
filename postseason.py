"""March download, men and women: every Division I game from March 1 through the national title game, with its event name
("NCAA Men's Basketball Championship - South Region - 1st Round"), seeds, final score and closing line.

Writes postseason_games.csv (men), postseason_games_w.csv (women) and postseason_status.txt. The last five seasons are fetched once.
From March 1 to mid-April it also refreshes the current season, which grades the March tests. It never touches season_games.csv, so no record on the site changes.
Safe to run again: it only asks for what is still missing. Uses the same ESPN reader as season.py.

Env: POST_SEASONS, to ask for certain seasons again (the year the season ends).
"""
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import season as s

OUTS, STATUS = {"mens": "postseason_games.csv", "womens": "postseason_games_w.csv"}, "postseason_status.txt"
FIELDS = s.GAME_FIELDS + ["tip_et", "stage", "note", "seed_away", "seed_home"]
BUDGET = 900                                                       # seconds


def day_games(d):
    """(True, finished games that day), or (False, []) when ESPN didn't answer."""
    j = s.get(s.SB_URL.format(ymd=d.strftime("%Y%m%d")))
    if j is None:
        return False, []
    out = []
    for ev in j.get("events") or []:
        try:
            c = ev["competitions"][0]
            if not c["status"]["type"].get("completed"):
                continue
            t = {x["homeAway"]: x for x in c["competitors"]}
            a, h = t["away"], t["home"]
            sa, sh = s.score_of(a), s.score_of(h)
            if sa is None or sh is None:
                continue
            tip = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(s.ET)
            half = [next((s.fnum(x.get("value", x.get("displayValue"))) for x in y.get("linescores") or [] if x.get("period") == 1), None) for y in (a, h)]
            seed = [(y.get("curatedRank") or {}).get("current") for y in (a, h)]
            name = lambda y: y["team"].get("location") or y["team"].get("displayName", "")
            out.append({"event_id": str(ev["id"]), "season": str(d.year), "date_et": tip.strftime("%Y-%m-%d"), "tip_et": tip.strftime("%Y-%m-%d %H:%M"),
                        "away_id": str(a["team"]["id"]), "home_id": str(h["team"]["id"]), "away": name(a), "home": name(h),
                        "away_score": s.fmt(sa), "home_score": s.fmt(sh), "neutral": "1" if c.get("neutralSite") else "0",
                        "conf": "1" if c.get("conferenceCompetition") else "0", "away_h1": s.fmt(half[0]), "home_h1": s.fmt(half[1]),
                        "stage": str((ev.get("season") or {}).get("type") or ""), "note": " | ".join(n.get("headline") or "" for n in c.get("notes") or [] if n.get("headline")),
                        "seed_away": "" if seed[0] in (None, 99) else str(seed[0]), "seed_home": "" if seed[1] in (None, 99) else str(seed[1])})
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return True, out


def league(which, url, core):
    """Fetch what's missing for one league and return the lines for the status file."""
    t0, out, today = time.time(), OUTS[which], datetime.now(s.ET).date()
    s.SB_URL, s.CORE = (x.replace("mens-college", which + "-college") for x in (url, core))
    G = {r["event_id"]: r for r in s.read_csv(out)}
    have = Counter(r["season"] for r in G.values())
    ask = [x.strip() for x in os.environ.get("POST_SEASONS", "").split(",") if x.strip()] or [str(y) for y in range(2026, 2021, -1) if not have[str(y)]]
    if date(today.year, 3, 1) <= today <= date(today.year, 4, 20) and str(today.year) not in ask:
        ask.insert(0, str(today.year))
    days = [d for y in ask for i in range(41) for d in [date(int(y), 3, 1) + timedelta(days=i)] if d <= today]
    missed = []
    with ThreadPoolExecutor(4) as ex:
        for d, (ok, L) in zip(days, ex.map(day_games, days)):
            if not ok:
                missed.append(d.isoformat())
            for g in L:
                G[g["event_id"]] = {**G.get(g["event_id"], {}), **g}
    todo = [g for g in sorted(G.values(), key=lambda g: (g["stage"] != "3", -int(g["season"]), g["date_et"])) if g.get("odds_checked") != "1"]      # tournament games first

    def look(g):
        return g, None if time.time() - t0 > BUDGET else s.odds_for(g["event_id"])
    with ThreadPoolExecutor(6) as ex:
        for g, r in ex.map(look, todo):
            if r and r[0]:
                g.update(r[1], odds_checked="1")
    rows = sorted(G.values(), key=lambda g: (g["date_et"], g["event_id"]))
    if rows:
        s.write(out, FIELDS, rows)
    say = [f"{'Men' if which == 'mens' else 'Women'}: {len(rows)} games. Asked for: {', '.join(ask) or 'nothing new'}. Lines still to check: {sum(g.get('odds_checked') != '1' for g in rows)}. Days ESPN didn't answer: {', '.join(missed) or 'none'}"]
    n = lambda X: sum(g.get("spread_away") not in (None, "") for g in X)
    for y in sorted({g["season"] for g in rows}, reverse=True):
        L = [g for g in rows if g["season"] == y]
        N = [g for g in L if "basketball championship" in g["note"].lower() and g["stage"] == "3"]
        say.append(f"  {y}: {len(L)} games, {n(L)} with a spread, {sum(g.get('total') not in (None, '') for g in L)} with a total. NCAA tournament: {len(N)} games, {n(N)} with a spread. Line from: "
                   + ", ".join(f"{k or 'none'} {v}" for k, v in Counter(g.get("provider", "") for g in L).most_common(4)))
    notes = Counter(g["note"].split(" - ")[0].split(" | ")[0] for g in rows)
    return say + ["  Event names: " + "; ".join(f"{k or '(none)'} {v}" for k, v in notes.most_common(60))]


def main():
    say, url, core = [f"Postseason download {datetime.now(s.ET):%Y-%m-%d %I:%M %p} ET"], s.SB_URL, s.CORE
    for which in OUTS:
        try:
            say += league(which, url, core)
        except Exception as e:                                       # one league never stops the other
            say.append(f"{which}: stopped, {repr(e)[:200]}")
    open(STATUS, "w", encoding="utf-8").write("\n".join(say) + "\n")
    print("\n".join(say))


if __name__ == "__main__":
    main()
