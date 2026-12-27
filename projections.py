#!/usr/bin/env python3
"""Save pregame model projections (Barttorvik, WarrenNolan) next to our games.

Reads teams.csv (who is away/home per game) and tip_times.csv, fetches each
site's schedule page for today and tomorrow, matches games by team names, and
writes projections.csv. A game's projection is only updated before tip-off, so
numbers the sites change after a game can never leak in.

Usage:  python projections.py            (fetch and update)
        python projections.py --torvik torvik.html --warren warren.html --date 2026-11-28
                                         (read saved pages instead; for testing)
Never crashes the collector: every failure just prints and moves on.
"""
import argparse
import csv
import xml.etree.ElementTree as ET_XML
import difflib
import os
import re
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

import gamekey

ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}
OUT = "projections.csv"
FIELDS = ["slug", "source", "date", "away", "home", "proj_away", "proj_home", "proj_total",
          "spread_away", "winprob_away", "mkt_spread_away", "mkt_total", "saved_et"]
HASLAM_URL = "https://www.haslametrics.com/ratings.xml"
TORVIK_URL = "https://barttorvik.com/schedule.php?date={ymd}"
WARREN_URL = "https://www.warrennolan.com/mens-college-basketball/d1/2027/predict/winners/all/{iso}"

ALIASES = {  # normalized spelling on one site -> normalized spelling on another
    "uconn": "connecticut", "miami fl": "miami", "miami oh": "miami ohio", "ole miss": "mississippi",
    "umass": "massachusetts", "unlv": "nevada las vegas", "usc": "southern california",
    "uncw": "unc wilmington", "unc greensboro": "unc greensboro", "pitt": "pittsburgh",
    "lmu": "loyola marymount", "loyola marymount": "loyola marymount", "siu edwardsville": "siue",
    "mcneese state": "mcneese", "mcneese st": "mcneese", "fdu": "fairleigh dickinson",
    "uc san diego": "uc san diego", "ucsd": "uc san diego", "app state": "appalachian state",
    "cal baptist": "california baptist", "etsu": "east tennessee state", "csu": "colorado state",
    "nc state": "north carolina state", "southeast missouri": "southeast missouri state",
    "southeast missouri st": "southeast missouri state", "umkc": "kansas city", "utrgv": "ut rio grande valley",
    "tennessee martin": "tennessee martin", "ut martin": "tennessee martin",
    "fgcu": "florida gulf coast", "iu indianapolis": "iu indy", "texas a and m cc": "texas a and m corpus christi",
    "new orleans": "lsu new orleans", "boston u": "boston", "st joes": "st josephs", "long island": "liu",
    "fau": "florida atlantic", "fl atlantic": "florida atlantic", "fla atlantic": "florida atlantic",   # guesses for names the sites list differently
    "fiu": "florida international", "fl international": "florida international", "fla international": "florida international",
    "ulm": "louisiana monroe", "ul monroe": "louisiana monroe", "uri": "rhode island",
    "loyola md": "loyola maryland", "cent conn state": "central connecticut state",      # spellings seen in the Haslametrics closest-match list
    "ecu": "east carolina", "umes": "maryland eastern shore", "md eastern shore": "maryland eastern shore",   # guesses
    "nc central": "north carolina central", "n c central": "north carolina central",
    "texas arlington": "ut arlington", "uta": "ut arlington",
    # WarrenNolan's own spellings, taken from its NET team list (Dec 13)
    "central connecticut": "central connecticut state", "detroit": "detroit mercy", "presbyterian college": "presbyterian", "st marys college": "st marys", "sam houston state": "sam houston", "south carolina upstate": "usc upstate",
    # Haslametrics' own spellings, taken from its team list (Dec 13)
    "abil christian": "abilene christian", "ar pine bluff": "arkansas pine bluff", "csu bakersfield": "cal state bakersfield",
    "csu fullerton": "cal state fullerton", "csu northridge": "cal state northridge", "cent arkansas": "central arkansas",
    "cent michigan": "central michigan", "charleston so": "charleston southern", "coast carolina": "coastal carolina",
    "e illinois": "eastern illinois", "e kentucky": "eastern kentucky", "e michigan": "eastern michigan",
    "e washington": "eastern washington", "fair dickinson": "fairleigh dickinson", "g washington": "george washington",
    "ga southern": "georgia southern", "jmu": "james madison", "la tech": "louisiana tech",
    "mtsu": "middle tennessee", "miss valley state": "mississippi valley state", "mt state marys": "mount state marys",
    "unh": "new hampshire", "nicholls": "nicholls state", "nc a and t": "north carolina a and t",
    "n arizona": "northern arizona", "n colorado": "northern colorado", "n illinois": "northern illinois",
    "n kentucky": "northern kentucky", "pv a and m": "prairie view a and m", "fort wayne": "purdue fort wayne",
    "s carolina state": "south carolina state", "usf": "south florida", "se missouri state": "southeast missouri state",
    "se louisiana": "southeastern louisiana", "s illinois": "southern illinois", "s indiana": "southern indiana",
    "tarleton": "tarleton state", "tenn tech": "tennessee tech", "ucsb": "uc santa barbara",
    "uncg": "unc greensboro", "albany": "at albany", "ualbany": "at albany", "w carolina": "western carolina",
    "w illinois": "western illinois", "w kentucky": "western kentucky", "w michigan": "western michigan",
}


def norm(name):
    s = name.lower().replace("&", " and ").replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = [t for t in s.split() if t not in ("the", "university", "of")]
    out = []
    for i, t in enumerate(toks):
        if t in ("st", "saint"):
            t = "st" if i == 0 else "state"
        out.append(t)
    s = " ".join(out)
    return ALIASES.get(s, s)


def sim(a, b):
    a, b = norm(a), norm(b)
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- parsers
def parse_torvik(html_text):
    """One dict per scheduled game from barttorvik.com/schedule.php."""
    soup = BeautifulSoup(html_text, "html.parser")
    table = soup.find("table", id="tblData")
    out = []
    if not table:
        return out
    for tr in table.find_all("tr")[1:]:
        tds = tr.find_all("td")
        if len(tds) < 3:
            continue
        links = [a.get_text(strip=True) for a in tds[1].find_all("a") if "team.php" in a.get("href", "")]
        if len(links) != 2:
            continue
        line = tds[2].get_text(" ", strip=True)
        m = re.match(r"(.+?)\s+(-?\d+(?:\.\d+)?)\s*,\s*(\d+)-(\d+)\s*\((\d+)%\)", line)
        if not m:
            continue
        fav, sp, s_fav, s_oth, wp = m[1].strip(), float(m[2]), int(m[3]), int(m[4]), int(m[5])
        tip = tds[0].get("title", "")
        mk = re.match(r"(.+?)\s+(-?\d+(?:\.\d+)?)\s+o/u\s+(\d+(?:\.\d+)?)", tip)
        out.append({"t1": links[0], "t2": links[1], "fav": fav, "spread": sp, "s_fav": s_fav,
                    "s_oth": s_oth, "wp_fav": wp,
                    "mkt_fav": mk[1].strip() if mk else None,
                    "mkt_spread": float(mk[2]) if mk else None,
                    "mkt_total": float(mk[3]) if mk else None})
    return out


def _warren_clean(s):
    """'Duke 15 Duke (7-5, Home 3-2)' -> 'Duke': no rank, no record, no doubled name."""
    s = re.sub(r"\s+", " ", s or "").strip()
    s = re.sub(r"\s*\(\s*\d+-\d+.*$", "", s).strip()                 # the record; "(FL)" stays
    m = re.fullmatch(r"(.+?) (?:#?\d{1,2} )?\1", s)
    return m[1] if m else re.sub(r"^#?\d{1,2} | #?\d{1,2}$|^#?\d{1,2}$", "", s).strip()


def _warren_name(row):
    """Team name from anywhere in a team's table row. The link address (.../schedule/Fresno-State) says which team it is;
    the wording closest to it is used, because the row can also hold empty cells, ranks and short names."""
    links = row.find_all("a", href=re.compile(r"/schedule/"))
    slug = links[0]["href"].split("?")[0].rstrip("/").split("/")[-1].replace("-", " ") if links else ""
    found = [_warren_clean(a.get_text(" ", strip=True)) for a in links]
    found += [_warren_clean(x) for a in links for x in a.find_all(string=True)]
    found += [_warren_clean(i.get("alt") or i.get("title")) for i in row.find_all("img")]
    if not slug:
        found += [_warren_clean(c.get_text(" ", strip=True)) for c in row.find_all(["td", "th"])[:-2]]
    found = [x for x in found if re.search(r"[A-Za-z]", x)]
    if not slug:
        return max(found, key=len, default="")
    best = max(found, key=lambda x: sim(x, slug), default="")
    return best if best and sim(best, slug) >= .75 else slug


def parse_warren_new(soup):
    """The page as redesigned in late December 2026: a score table (last column PRED) per game, then win %, spread and O/U.
    Reads the words on the page rather than its style names, so a restyle is less likely to break it."""
    out = []
    for t in soup.find_all("table"):
        trs = [tr for tr in t.find_all("tr") if tr.find(["td", "th"])]
        rows = [tr.find_all(["td", "th"]) for tr in trs]
        if len(rows) < 3 or not rows[0] or rows[0][-1].get_text(strip=True).upper() != "PRED":
            continue
        r1, r2 = rows[1], rows[2]
        if len(r1) < 3 or len(r2) < 3:
            continue
        p1, p2 = num(r1[-1].get_text(strip=True)), num(r2[-1].get_text(strip=True))
        words = []
        for x in t.find_all_next(string=True):                          # everything between this table and the next one
            up = x.find_parent("table")
            if up is t:
                continue
            if up is not None:
                break
            if x.parent.name not in ("script", "style") and x.strip():
                words.append(x.strip())
        txt = re.sub(r"\s+", " ", " ".join(words))
        wp = re.search(r"(\S+) (\d+(?:\.\d+)?) ?%.*?(\d+(?:\.\d+)?) ?% (\S+)", txt)
        ou = re.search(r"O/U: ?(\d+(?:\.\d+)?)", txt)
        if None in (p1, p2) or not wp:
            continue
        sp2 = p1 - p2                                                   # team 2's line, from the predicted score
        sp = re.search(r"Spread: ?(\S+) ([-+]?\d+(?:\.\d+)?)", txt)
        if sp and sp[1] in (wp[1], wp[4]) and wp[1] != wp[4]:
            sp2 = float(sp[2]) if sp[1] == wp[4] else -float(sp[2])
        out.append({"t1": _warren_name(trs[1]), "t2": _warren_name(trs[2]), "raw": str(trs[1]), "status": "", "p1": p1, "p2": p2,
                    "ou": float(ou[1]) if ou else None, "spread_t2": sp2, "wp1": float(wp[2])})
    return out


def parse_warren(html_text):
    """One dict per game box from warrennolan.com/.../predict-winners."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = []
    for t in soup.find_all("table"):
        r1, r2 = t.select_one("tr.pbox__info-team1-row"), t.select_one("tr.pbox__info-team2-row")
        if not r1 or not r2:
            continue
        head = t.select_one("th.time-clock")
        status = head.get_text(" ", strip=True) if head else ""

        def row(r):
            name = r.select_one(".name-subcontainer a")
            sc = [c.get_text(strip=True) for c in r.select("td.score")]
            val = [c.get_text(strip=True) for c in r.select("td.value")]
            return (name.get_text(strip=True) if name else "", sc, val)
        n1, sc1, v1 = row(r1)
        n2, sc2, v2 = row(r2)
        if len(sc1) < 2 or len(sc2) < 2 or len(v1) < 2 or len(v2) < 2:
            continue
        p1, p2 = num(sc1[1]), num(sc2[1])
        ou, sp2 = num(v1[0]), num(v2[0])
        wp1 = num(v1[1].replace("%", ""))
        if None in (p1, p2, sp2, wp1):
            continue
        out.append({"t1": n1, "t2": n2, "status": status, "p1": p1, "p2": p2, "ou": ou,
                    "spread_t2": sp2, "wp1": wp1})
    return out or parse_warren_new(soup)


def parse_haslam(xml_text):
    """Haslametrics publishes ratings, not projections: their page computes each score in the
    browser. This ports that page's formula (possessions times points per possession from
    three-point, two-point and free-throw rates, with half the home edge per side) and returns
    {"t1","t2"(names),"p1","p2"} dicts for the games listed for the current day(s).
    """
    root = ET_XML.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    mr = {e.get("t"): e.attrib for e in root.iter("mr")}
    av, ha = root.find("av").attrib, root.find("ha").attrib
    f = lambda d, k: float(d[k])

    def points(o, d, home):
        """Points for the team with ratings `o` against defense `d`; home=+1/-1/0."""
        sgn = {1: 1, -1: -1, 0: 0}[home]
        upc = f(av, "u") + (f(o, "ou") - f(av, "u")) + (f(d, "du") - f(av, "u")) + sgn * f(ha, "u") / 2

        def mix(keys_o, keys_d, kinds):
            t = 0.0
            for kind in kinds:
                for suf in ("b", "sc", "sd"):
                    k = kind + suf
                    t += f(av, k) + (f(o, keys_o[kind] + suf) - f(av, k)) + (f(d, keys_d[kind] + suf) - f(av, k))
                    t += sgn * f(ha, k) / 2
            return max(t, 0.0)
        ko = {"tpmr": "otpmr", "npmr": "onpmr", "fpmr": "ofpmr", "ftar": "oftar"}
        kd = {"tpmr": "dtpmr", "npmr": "dnpmr", "fpmr": "dfpmr", "ftar": "dftar"}
        pts = 3 * (upc * mix(ko, kd, ["tpmr"]) / 100)
        pts += 2 * (upc * mix(ko, kd, ["npmr", "fpmr"]) / 100)
        pts += (f(o, "ftpct") / 100) * (upc * mix(ko, kd, ["ftar"]) / 100)
        return pts

    out = []
    for g in root.iter("tg"):
        t, o = g.get("t"), g.get("o")
        if t not in mr or o not in mr:
            continue
        site = 1 if g.get("s") == "A" else 0   # on an 'A' game, `o` is the home team
        home, away = mr[o], mr[t]
        ph = points(home, away, 1 if site else 0)
        pa = points(away, home, -1 if site else 0)
        out.append({"t1": t, "t2": o, "p1": pa, "p2": ph, "date": g.get("d"), "tt": g.get("tt"),
                    "home_is_t2": bool(site)})
    return out


# ---------------------------------------------------------------- matching
def find(away, home, cands, k1="t1", k2="t2"):
    """Best candidate whose two teams match away and home (either order)."""
    best, best_s, flip = None, 0.0, False
    for c in cands:
        a = sim(away, c[k1]) + sim(home, c[k2])
        b = sim(away, c[k2]) + sim(home, c[k1])
        s, f = (a, False) if a >= b else (b, True)
        if s > best_s:
            best, best_s, flip = c, s, f
    if best is not None and best_s >= 1.7:  # both names must be very close
        return best, flip
    return None, False


def torvik_row(g, away, home, flip):
    """Orient a Barttorvik game to away/home."""
    fav_is_away = sim(g["fav"], away) >= sim(g["fav"], home)
    s_away = g["s_fav"] if fav_is_away else g["s_oth"]
    s_home = g["s_oth"] if fav_is_away else g["s_fav"]
    spread_away = g["spread"] if fav_is_away else -g["spread"]
    wp_away = g["wp_fav"] if fav_is_away else 100 - g["wp_fav"]
    mkt = None
    if g["mkt_spread"] is not None and g["mkt_fav"]:
        mkt = g["mkt_spread"] if sim(g["mkt_fav"], away) >= sim(g["mkt_fav"], home) else -g["mkt_spread"]
    return {"proj_away": s_away, "proj_home": s_home, "proj_total": s_away + s_home,
            "spread_away": spread_away, "winprob_away": wp_away,
            "mkt_spread_away": mkt, "mkt_total": g["mkt_total"]}


def haslam_row(g, flip):
    """Orient a Haslametrics game to away/home (`flip` means our away team is its t2)."""
    pa, ph = (g["p2"], g["p1"]) if flip else (g["p1"], g["p2"])
    return {"proj_away": round(pa, 1), "proj_home": round(ph, 1), "proj_total": round(pa + ph, 1),
            "spread_away": round(ph - pa, 1), "winprob_away": "", "mkt_spread_away": None, "mkt_total": None}


def warren_row(g, flip):
    """Orient a WarrenNolan game to away/home (`flip` means its team1 is our home team)."""
    p1, p2, sp2, wp1 = g["p1"], g["p2"], g["spread_t2"], g["wp1"]
    if not flip:  # team1 = away
        pa, ph, sa, wa = p1, p2, -sp2, wp1
    else:         # team1 = home
        pa, ph, sa, wa = p2, p1, sp2, 100 - wp1
    return {"proj_away": pa, "proj_home": ph, "proj_total": g["ou"] if g["ou"] is not None else pa + ph,
            "spread_away": sa, "winprob_away": wa, "mkt_spread_away": None, "mkt_total": None}


# ---------------------------------------------------------------- update
def read_csv(path):
    if not os.path.exists(path):
        return []
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


def started(tip, now):
    try:
        return datetime.strptime(tip, "%Y-%m-%d %H:%M").replace(tzinfo=ET) <= now
    except (TypeError, ValueError):
        return False


def _late_night_of(tip, date):
    """A tip from 12:00-3:59 AM ET (a West Coast or Hawai'i evening game) is also on the previous day's model page."""
    try:
        d = datetime.strptime(tip, "%Y-%m-%d %H:%M")
        return d.hour < 4 and (d - timedelta(days=1)).strftime("%Y-%m-%d") == date
    except (TypeError, ValueError):
        return False


def apply(source, games, teams, tips, now, old, date, orient):
    n = 0
    for slug, (away, home) in teams.items():
        tip = tips.get(slug)
        if tip and not (tip.startswith(date) or _late_night_of(tip, date)):
            continue  # game isn't on this page's day
        if started(tip, now):
            continue  # frozen: never overwrite after tip-off
        g, flip = find(away, home, games)
        if not g:
            continue
        r = orient(g, away, home, flip)
        old[(slug, source)] = {"slug": slug, "source": source, "date": date, "away": away, "home": home,
                               "saved_et": now.strftime("%Y-%m-%d %H:%M:%S"), **r}
        n += 1
    return n


BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/124.0 Safari/537.36",
           "Accept": "application/xml,text/xml,text/html;q=0.9,*/*;q=0.8",
           "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"}


def fetch(url):
    xml = "ratings.xml" in url
    r = requests.get(url, timeout=30, headers=dict(BROWSER, Referer=url.split("/", 3)[0] + "//" + url.split("/")[2] + "/"))
    r.raise_for_status()
    if xml:
        raw = r.content
        if raw[:1] != b"<" and raw[:3] != b"\xef\xbb\xbf":
            try:
                import brotli
                raw = brotli.decompress(raw)
            except Exception:
                pass
        for enc in ("gzip", "zlib"):
            if raw[:1] not in (b"<", b"\xef") and raw[:2] in (b"\x1f\x8b", b"x\x9c", b"x\x01", b"x\xda"):
                import gzip, zlib
                try:
                    raw = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else zlib.decompress(raw)
                except Exception:
                    pass
        text = raw.decode("utf-8", "replace").lstrip("\ufeff \r\n\t")
        if not text.startswith("<"):
            print(f"haslam: unexpected reply (status {r.status_code}, type {r.headers.get('content-type')}, "
                  f"{len(raw)} bytes): {raw[:100]!r}")
        return text
    return r.text


UNMATCHED = "unmatched_models.csv"


def write_unmatched(teams, tips, old, seen_names, now, days):
    """For upcoming games with no row from a model site, list the 3 closest names that site uses for each team.
    Read this file to add the right ALIASES. Only teams whose best match is not near-exact are listed."""
    rows = []
    for slug, (away, home) in teams.items():
        tip = tips.get(slug, "")
        if not any(tip.startswith(d) for d in days):
            continue
        try:
            if datetime.strptime(tip, "%Y-%m-%d %H:%M").replace(tzinfo=ET) <= now:
                continue
        except ValueError:
            continue
        for source, names in seen_names.items():
            if not names or (slug, source) in old:
                continue
            for team in (away, home):
                best = sorted(((sim(team, n), n) for n in names), reverse=True)[:3]
                if best and best[0][0] < 0.97:
                    rows.append({"slug": slug, "source": source, "our_name": team,
                                 "closest_names": " | ".join(f"{n} ({sc:.2f})" for sc, n in best)})
    with open(UNMATCHED, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["slug", "source", "our_name", "closest_names"])
        w.writeheader()
        w.writerows(rows)
    print(f"projections: {len(rows)} unmatched team names -> {UNMATCHED}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--torvik")
    ap.add_argument("--warren")
    ap.add_argument("--haslam")
    ap.add_argument("--date", help="YYYY-MM-DD for saved pages")
    a = ap.parse_args()
    now = datetime.fromisoformat(os.environ["PROJ_NOW"]).replace(tzinfo=ET) if os.environ.get("PROJ_NOW") else datetime.now(ET)
    done = gamekey.finished()                                  # a rematch must never touch the first meeting
    teams = {x["slug"]: (x["away"], x["home"]) for x in read_csv("teams.csv") if x["slug"] not in done}
    tips = {x["slug"]: x["tip_et"] for x in read_csv("tip_times.csv")}
    old = {(x["slug"], x["source"]): x for x in read_csv(OUT)}
    if not teams:
        print("projections: no teams.csv yet (it appears after the first collector run), skipped")
        return
    seen_names = {"warren": set(), "haslam": set()}
    days = [a.date] if a.date else [(now + timedelta(days=i)).strftime("%Y-%m-%d") for i in (0, 1)]
    for d in days:
        for source, path, url, parse, orient in (
            ("warren", a.warren, WARREN_URL.format(iso=d), parse_warren, "w"),
            ("haslam", a.haslam, HASLAM_URL, parse_haslam, "h"),
        ):
            try:
                text = open(path, encoding="utf-8", errors="replace").read() if path else fetch(url)
                title = re.search(r"<title>([^<]*)", text)
                if source == "torvik" and d.replace("-", "") not in (title.group(1) if title else ""):
                    print(f"projections torvik {d}: page is for another day, skipped (title: {(title.group(1) if title else 'none')[:90]!r})")
                    continue
                games = parse(text)
                if source in seen_names:
                    seen_names[source] |= {g[k] for g in games for k in ("t1", "t2") if g.get(k)}
                if source == "haslam":
                    mdy = f"{int(d[5:7])}/{int(d[8:10])}/{d[:4]}"
                    games = [g for g in games if g["date"] == mdy]
                if orient == "t":
                    n = apply(source, games, teams, tips, now, old, d, torvik_row)
                elif orient == "h":
                    n = apply(source, games, teams, tips, now, old, d, lambda g, aw, hm, fl: haslam_row(g, fl))
                else:
                    def wr(g, away, home, flip):
                        return warren_row(g, flip)
                    n = apply(source, games, teams, tips, now, old, d, wr)
                todays = [s for s, t in tips.items() if t.startswith(d)]
                print(f"projections {source} {d}: read {len(games)} games, matched {n} of {len(todays)} on our slate")
            except Exception as e:
                print(f"projections {source} {d} skipped: {e}", file=sys.stderr)
    try:
        write_unmatched(teams, tips, old, seen_names, now, days)
    except Exception as e:
        print(f"projections: unmatched list skipped: {e}", file=sys.stderr)
    keep = sorted(old.values(), key=lambda x: (x["date"], x["slug"], x["source"]))
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(keep)
    print(f"projections: {len(keep)} rows -> {OUT}")


if __name__ == "__main__":
    main()
