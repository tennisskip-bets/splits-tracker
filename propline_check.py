"""Does PropLine have tennis ace lines, for which tours, and from which books? And does it have women's college basketball lines?

Runs twice a day on GitHub and uses about 5 of the 1,000 free requests. The key comes from the PROPLINE_KEY secret and is
sent as a header, so it never appears in a web address or a log. This project is public and PropLine's terms don't allow
republishing its data in bulk, so only counts are saved here, never the lines.
"""
import csv
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

BASE = "https://api.prop-line.com/v1"
ET = ZoneInfo("America/New_York")
PROPS = ["player_aces", "total_aces", "player_double_faults", "player_games_won"]
US = {"draftkings", "fanduel", "betmgm", "fanatics", "betrivers", "bovada", "betonline", "hardrock", "hard_rock", "hardrockbet",
      "thescorebet", "thescore", "espnbet", "caesars", "fliff", "prizepicks", "underdog", "sleeper", "dabble", "parlayplay"}
LOG, REPORT = "propline_check_log.csv", "propline_check.txt"
FIELDS = ["time_et", "matches", "wta_matches", "atp_matches", "aces_matches", "aces_wta", "aces_atp", "aces_books", "aces_us_books"]
KEY = (os.environ.get("PROPLINE_KEY") or "").strip()
OUT = []


def say(s=""):
    print(s)
    OUT.append(str(s))


class Refused(Exception):
    pass


def get(path, **params):
    for attempt in range(3):
        time.sleep(0.6)
        r = requests.get(BASE + path, params=params, headers={"X-API-Key": KEY}, timeout=60)
        if r.status_code not in (429, 503) or attempt == 2:
            break
        time.sleep(15)
    if r.status_code != 200:
        why = {401: "PropLine did not accept the key. Check that PROPLINE_KEY holds only the key, with no spaces.",
               402: "This needs a paid plan.", 403: "This needs a paid plan or is not allowed for this key.",
               429: "Too many requests for now."}.get(r.status_code, f"Answer code {r.status_code}.")
        raise Refused(why)
    get.left = r.headers.get("X-Daily-Remaining", "?")
    j = r.json()
    return j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), [])


def tour(e):
    """WTA / ATP main tour, or the lower level's own name. Unknown stays unknown."""
    t, lv = str(e.get("tour") or "").strip(), str(e.get("tier") or "").strip()
    if e.get("doubles"):
        return "doubles"
    return (f"{t} {lv}" if lv and lv.lower() != t.lower() else t) or "not labelled"


def is_tour(e, name):
    return name in str(e.get("tour") or "").lower() and not e.get("doubles")


def women(now):
    """Women's college basketball: is it covered, from which books, and for how many games? Counts only."""
    say(f"Women's college basketball check, {now:%Y-%m-%d %I:%M %p} ET")
    try:
        sports = get("/sports")
        L = [s for s in sports if "basketball" in str(s.get("key", "")).lower() or "basketball" in str(s.get("title", "")).lower() or "ncaa" in str(s).lower()]
        say("  basketball and college sports listed: " + ("; ".join(f"{s.get('key')} ({s.get('title') or s.get('name')})" for s in L) or "none"))
        keys = [str(s["key"]) for s in L if s.get("key") and any(w in f"{s.get('key')} {s.get('title') or s.get('name')}".lower() for w in ("wncaa", "ncaaw", "women"))]
    except Exception as e:
        say(f"  could not list sports: {e if isinstance(e, Refused) else type(e).__name__}")
        keys = []
    for key in list(dict.fromkeys(keys + ["basketball_wncaab"]))[:4]:
        try:
            data = get(f"/sports/{key}/odds", markets="h2h,spreads,totals")
        except Exception as e:
            say(f"  {key}: {e if isinstance(e, Refused) else type(e).__name__}")
            continue
        n, days, shape = defaultdict(Counter), Counter(), None
        for g in data:
            try:
                day = f"{datetime.fromisoformat(str(g.get('commence_time')).replace('Z', '+00:00')).astimezone(ET):%b %d}"
            except ValueError:
                day = "?"
            days[day] += 1
            for b in g.get("bookmakers") or []:
                for m in b.get("markets") or []:
                    if m.get("outcomes"):
                        n[str(b.get("key"))][str(m.get("key"))] += 1
                        shape = shape or sorted(m["outcomes"][0])
        say(f"  {key}: {len(data)} games; by day " + (", ".join(f"{d} {c}" for d, c in days.items()) or "none"))
        for b, c in sorted(n.items(), key=lambda x: -sum(x[1].values())):
            say(f"    {b}: " + ", ".join(f"{k} {v}" for k, v in c.most_common(6)))
        if data:
            say("    names look like: " + "; ".join(f"{g.get('away_team')} @ {g.get('home_team')}" for g in data[:3]))
        if shape:
            say(f"    fields on each price: {', '.join(shape)}")
    say()


def main():
    now = datetime.now(ET)
    if KEY:
        try:
            women(now)
        except Exception as e:                    # never let this stop the tennis check
            say(f"Women's check stopped: {type(e).__name__}")
    say(f"PropLine tennis check, {now:%Y-%m-%d %I:%M %p} ET")
    if not KEY:
        say("No key found. The GitHub secret must be named PROPLINE_KEY.")
        return save(None)
    try:
        ev = get("/sports/tennis/events")
    except Exception as e:
        say(f"Could not list matches: {e if isinstance(e, Refused) else type(e).__name__}")
        return save(None)
    ev = [e for e in ev if not e.get("is_outright")]
    by = {str(e.get("id")): e for e in ev}
    say(f"The key works. Requests left today: {get.left}")
    say(f"\nMatches listed: {len(ev)}")
    for k, n in Counter(tour(e) for e in ev).most_common(20):
        say(f"  {k}: {n}")
    names = Counter((str(e.get("tournament") or "?"), tour(e)) for e in ev)
    say("Tournaments: " + "; ".join(f"{a} [{b}] {n}" for (a, b), n in names.most_common(12)))
    row = {"time_et": f"{now:%Y-%m-%d %H:%M}", "matches": len(ev), "wta_matches": sum(is_tour(e, "wta") for e in ev),
           "atp_matches": sum(is_tour(e, "atp") for e in ev)}
    got = False
    for mk in PROPS:
        try:
            try:
                data = get("/sports/tennis/odds", markets=mk, bookmakers="all")
            except Refused as e:
                if "code 4" not in str(e):
                    raise
                data = get("/sports/tennis/odds", markets=mk)          # 'all' not accepted here: use their default books
        except Exception as e:
            say(f"\n{mk}: could not read ({e if isinstance(e, Refused) else type(e).__name__})")
            continue
        games, books, tours, sides, shape = set(), defaultdict(set), Counter(), defaultdict(set), None
        for g in data:
            gid = str(g.get("id"))
            for b in g.get("bookmakers") or []:
                for m in b.get("markets") or []:
                    if m.get("key") == mk and m.get("outcomes"):
                        games.add(gid)
                        books[b.get("key")].add(gid)
                        for o in m["outcomes"]:
                            sides[b.get("key")].add(str(o.get("name")))
                            shape = shape or sorted(o)
        ref = {str(g.get("id")): by.get(str(g.get("id")), g) for g in data}
        for gid in games:
            tours[tour(ref[gid])] += 1
        say(f"\n{mk}: posted on {len(games)} matches")
        if games:
            say("  tours: " + "; ".join(f"{k} {n}" for k, n in tours.most_common(10)))
            for b, s in sorted(books.items(), key=lambda x: -len(x[1])):
                say(f"  {b}{' (US)' if b in US else ''}: {len(s)} matches, women's tour {sum(is_tour(ref[x], 'wta') for x in s)}, sides {', '.join(sorted(sides[b])[:3])}")
            say(f"  fields on each price: {', '.join(shape)}")
        if mk == "player_aces":
            got = True
            row.update(aces_matches=len(games), aces_wta=sum(is_tour(ref[x], "wta") for x in games), aces_atp=sum(is_tour(ref[x], "atp") for x in games),
                       aces_books=" ".join(sorted(map(str, books))), aces_us_books=" ".join(sorted(b for b in books if b in US)))
    say(f"\nRequests left today: {get.left}")
    save(row if got else None)


def save(row):
    text = "\n".join(OUT) + "\n"
    if KEY:
        text = text.replace(KEY, "[key hidden]")
    open(REPORT, "w", encoding="utf-8").write(text)
    if not row:
        return
    old = list(csv.DictReader(open(LOG, encoding="utf-8", newline=""))) if os.path.exists(LOG) else []
    with open(LOG, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, restval="")
        w.writeheader()
        w.writerows(old + [row])


if __name__ == "__main__":
    main()
