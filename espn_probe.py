"""One-off check #3: does ESPN carry first-half scores and team-total or first-half lines? Writes espn_probe.txt."""
import json
import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
B = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball"
SB = B + "/scoreboard?dates=20261201&groups=50&limit=400"
SCH = B + "/teams/52/schedule?season=2027"
SUM = B + "/summary?event={e}"
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball/events/{e}/competitions/{e}/odds"
out = []


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    out.append(s)


def get(url):
    try:
        r = requests.get(url, headers=UA, timeout=30)
        p("GET", url[:100], "->", r.status_code, len(r.content), "bytes")
        return r.json() if r.status_code == 200 else None
    except Exception as e:
        p("GET failed", url[:100], repr(e)[:120])
        return None


def paths(o, pre="", depth=0, acc=None):
    acc = [] if acc is None else acc
    if depth > 4:
        return acc
    if isinstance(o, dict):
        for k, v in o.items():
            acc.append(pre + k)
            paths(v, pre + k + ".", depth + 1, acc)
    elif isinstance(o, list) and o:
        paths(o[0], pre + "[].", depth + 1, acc)
    return acc


j = get(SB)
ev = None
if j:
    for e in j["events"]:
        if e["competitions"][0]["status"]["type"].get("completed"):
            ev = e
            break
if ev:
    c = ev["competitions"][0]["competitors"][0]
    p("scoreboard", ev["shortName"], ev["id"], "competitor keys:", sorted(c.keys()))
    p("scoreboard linescores:", json.dumps(c.get("linescores"))[:300])
    j2 = get(SCH)
    if j2:
        c2 = j2["events"][0]["competitions"][0]["competitors"][0]
        p("schedule competitor keys:", sorted(c2.keys()), "linescores:", json.dumps(c2.get("linescores"))[:200])
    j3 = get(SUM.format(e=ev["id"]))
    if j3:
        p("summary top keys:", sorted(j3.keys()))
        for t in (j3.get("header", {}).get("competitions") or [{}])[0].get("competitors", [])[:2]:
            p("summary linescores:", json.dumps(t.get("linescores"))[:200])
        p("summary pickcenter:", json.dumps(j3.get("pickcenter"))[:900])
    j4 = get(CORE.format(e=ev["id"]))
    if j4:
        p("core odds providers:", [(i.get("provider") or {}).get("name") for i in j4.get("items", [])])
        for i in j4.get("items", [])[:2]:
            p("odds item field paths:", sorted(set(paths(i)))[:140])
open("espn_probe.txt", "w").write("\n".join(out) + "\n")
