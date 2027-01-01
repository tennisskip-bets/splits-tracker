"""One-time download: every men's Division I game from March 1 through the national title game, last five seasons, with its event name
("NCAA Men's Basketball Championship - South Region - 1st Round"), seeds, final score and closing line.

Writes postseason_games.csv and postseason_status.txt. It never touches season_games.csv, so no record on the site changes.
Safe to run again: it only asks for what is still missing. Uses the same ESPN reader as season.py.

Env: POST_SEASONS (default "2026,2025,2024,2023,2022": the year the season ends).
"""
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import season as s

OUT, STATUS = "postseason_games.csv", "postseason_status.txt"
FIELDS = s.GAME_FIELDS + ["tip_et", "stage", "note", "seed_away", "seed_home"]
BUDGET = 1200                                                       # seconds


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


def main():
    t0 = time.time()
    seasons = [x.strip() for x in os.environ.get("POST_SEASONS", "2026,2025,2024,2023,2022").split(",") if x.strip()]
    G = {r["event_id"]: r for r in s.read_csv(OUT)}
    days = [date(int(y), 3, 1) + timedelta(days=i) for y in seasons for i in range(41)]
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
        s.write(OUT, FIELDS, rows)
    say = [f"Postseason download {datetime.now(s.ET):%Y-%m-%d %I:%M %p} ET", f"Games: {len(rows)}. Lines still to check: {sum(g.get('odds_checked') != '1' for g in rows)}. Days ESPN didn't answer: {', '.join(missed) or 'none'}"]
    for y in seasons:
        L = [g for g in rows if g["season"] == y]
        N = [g for g in L if "ncaa" in g["note"].lower()]
        n = lambda X: sum(g.get("spread_away") not in (None, "") for g in X)
        say.append(f"{y}: {len(L)} games, {n(L)} with a spread, {sum(g.get('total') not in (None, '') for g in L)} with a total. NCAA tournament: {len(N)} games, {n(N)} with a spread. Line from: "
                   + ", ".join(f"{k or 'none'} {v}" for k, v in Counter(g.get("provider", "") for g in L).most_common(4)))
    notes = Counter(g["note"].split(" - ")[0].split(" | ")[0] for g in rows)
    say.append("Event names: " + "; ".join(f"{k or '(none)'} {v}" for k, v in notes.most_common(60)))
    open(STATUS, "w", encoding="utf-8").write("\n".join(say) + "\n")
    print("\n".join(say))


if __name__ == "__main__":
    main()
