"""One-off check: can the GitHub runner read Barttorvik's team ratings, and what efficiency/tempo fields does Haslametrics' ratings.xml carry?
Writes torvik_probe.txt. Nothing else uses this file."""
import gzip
import json
import xml.etree.ElementTree as ET

import requests

H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9",
     "Accept-Encoding": "gzip, deflate"}
out = []


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    out.append(s)


for url in ("https://barttorvik.com/2027_team_results.csv",
            "https://barttorvik.com/trank.php?year=2027&json=1",
            "https://barttorvik.com/2027_team_results.json",
            "https://www.barttorvik.com/2027_team_results.csv"):
    try:
        r = requests.get(url, headers=H, timeout=40)
        body = r.text
        p("TORVIK", url, "->", r.status_code, r.headers.get("content-type"), len(r.content), "bytes")
        p("   first 400 chars:", body[:400].replace("\n", " | "))
    except Exception as e:
        p("TORVIK", url, "failed:", repr(e)[:150])

try:
    r = requests.get("https://www.haslametrics.com/ratings.xml", headers=H, timeout=40)
    p("HASLAM ratings.xml ->", r.status_code, len(r.content), "bytes")
    root = ET.fromstring(r.content)
    mr = next(root.iter("mr"))
    p("   mr attributes:", json.dumps(dict(mr.attrib))[:900])
    p("   av attributes:", json.dumps(dict(root.find("av").attrib))[:600])
except Exception as e:
    p("HASLAM failed:", repr(e)[:200])
open("torvik_probe.txt", "w").write("\n".join(out) + "\n")
