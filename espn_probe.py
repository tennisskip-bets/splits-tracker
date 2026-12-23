"""One-off check: does ESPN keep closing lines and full team schedules for past college basketball games?
Writes espn_probe.txt. Nothing else in the tracker uses this file."""
import json
import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d}&groups=50&limit=400"
SCH = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams/{t}/schedule?season=2027"
CORE = ("https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball/events/{e}/competitions/{e}/odds")
out = []


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    out.append(s)


def get(url):
    try:
        r = requests.get(url, headers=UA, timeout=30)
        p("GET", url[:110], "->", r.status_code, len(r.content), "bytes")
        return r.json() if r.status_code == 200 else None
    except Exception as e:
        p("GET failed", url[:110], repr(e)[:150])
        return None


first_ev = first_team = None
for d in ("20261110", "20261201", "20261215", "20261221"):  # first completed game is used for the schedule and core-odds tests
    j = get(SB.format(d=d))
    if not j:
        continue
    evs = j.get("events", [])
    done = [e for e in evs if e["competitions"][0]["status"]["type"].get("completed")]
    with_odds = [e for e in done if e["competitions"][0].get("odds")]
    p(d, "events", len(evs), "completed", len(done), "completed with odds", len(with_odds))
    if done and first_ev is None:
        e = done[0]
        first_ev = e["id"]
        comp = e["competitions"][0]
        first_team = comp["competitors"][0]["team"]["id"]
        p("sample", e.get("shortName"), e["id"], "odds key present:", "odds" in comp)

if first_team:
    j = get(SCH.format(t=first_team))
    if j:
        evs = j.get("events", [])
        p("schedule events", len(evs))
        for e in evs[:3]:
            comp = e["competitions"][0]
            p(" ", e.get("shortName"), e.get("date"), comp["status"]["type"].get("completed"), "odds" in comp, json.dumps(comp.get("odds"))[:300])

if first_ev:
    j = get(CORE.format(e=first_ev))
    if j:
        p("core odds items", j.get("count"))
        for it in (j.get("items") or [])[:3]:
            p(" ", json.dumps(it)[:1800])

open("espn_probe.txt", "w").write("\n".join(out) + "\n")
