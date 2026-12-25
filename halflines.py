"""First-half and second-half lines (spread, total, moneyline) from the ScoresAndOdds "1H/2H Lines" page -> halflines.csv.

The page only shows today's games, so history starts the day this first runs. One row per game, matched to our slugs by
team names. It keeps the FIRST line it saw and the LATEST, and stops updating at tip-off. Lines come from one book
(DraftKings, else the first book that has the line). Prices are kept as printed (American); the cards convert them.
Run by the collector after booklines.py. If the page changes or is unreachable, it prints why and keeps what it has.
"""
import csv
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

import gamekey
import projections as pj

ET = ZoneInfo("America/New_York")
URL = "https://www.scoresandodds.com/ncaab/more-lines"
OUT = "halflines.csv"
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}
PREFER = ("draftkings", "fanduel", "caesars", "betmgm", "hardrock", "fanatics", "bet365", "kalshi")
LINE_FIELDS = []
for per in ("h1", "h2"):
    LINE_FIELDS += [f"{per}_spread_away", f"{per}_spread_away_price", f"{per}_spread_home_price",
                    f"{per}_total", f"{per}_over_price", f"{per}_under_price", f"{per}_ml_away", f"{per}_ml_home"]
FIRST_FIELDS = [f"first_{x}" for x in ("h1_spread_away", "h1_total", "h2_spread_away", "h2_total")]
FIELDS = ["slug", "away", "home", "sao_event", "book", "first_seen_et", "last_seen_et"] + LINE_FIELDS + FIRST_FIELDS
NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")
EV = re.compile(r'data-event="([^"]+)"\s+data-market="(\w+)"\s+data-period="\[(\d)\]"')


def num(s):
    m = NUM.search(s or "")
    return float(m.group()) if m else None


def fmt(x):
    return "" if x is None else f"{x:g}"


def parse(html):
    """-> [{'event','away','home','h1':{market:(rowA, rowB)}, 'h2':{...}, 'books':[...]}]; a row is a list of (value, price) per book."""
    soup = BeautifulSoup(html, "html.parser")
    books = [(th.find("img") or {}).get("alt", "") for th in soup.select("thead th.book-logo")]
    games = {}
    order = []
    for tb in soup.select("tbody"):
        for tr in tb.select("tr"):
            tds = tr.select("td")
            if len(tds) < 2:
                continue
            m = EV.search(str(tds[0]))
            nm = tds[0].select_one("span.team-name a")
            if not m or not nm:
                continue
            event, market, period = m.groups()
            cells = []
            for td in tds[1:]:
                v, o = td.select_one(".data-value"), td.select_one(".data-odds")
                cells.append(((v.get_text(strip=True) if v else ""), (o.get_text(strip=True) if o else "")))
            g = games.get(event)
            if g is None:
                g = games[event] = {"event": event, "books": books, "h1": {}, "h2": {}}
                order.append(event)
            g[f"h{period}"].setdefault(market, []).append((nm.get_text(strip=True), cells))
    out = []
    for e in order:
        g = games[e]
        sp = (g["h1"].get("spread") or g["h2"].get("spread") or [])
        if len(sp) < 2:
            continue
        g["away"], g["home"] = sp[0][0], sp[1][0]
        out.append(g)
    return out


def pick(cells_a, cells_b, books):
    """Index of the book to use: first in PREFER that has a value on both rows, else any book with one."""
    ok = lambda i: i < len(cells_a) and i < len(cells_b) and cells_a[i][0] and cells_b[i][0]
    for name in PREFER:
        if name in books and ok(books.index(name)):
            return books.index(name), name
    for i in range(min(len(cells_a), len(cells_b))):
        if ok(i):
            return i, (books[i] if i < len(books) else "")
    return None, ""


def extract(g):
    """Flat dict of line fields for one parsed game, plus the book the spread came from."""
    d, used = {}, ""
    books = g["books"]
    for per in ("h1", "h2"):
        sp = g[per].get("spread")
        if sp and len(sp) >= 2:
            i, b = pick(sp[0][1], sp[1][1], books)
            if i is not None:
                used = used or b
                d[f"{per}_spread_away"] = fmt(num(sp[0][1][i][0]))
                d[f"{per}_spread_away_price"] = fmt(num(sp[0][1][i][1]))
                d[f"{per}_spread_home_price"] = fmt(num(sp[1][1][i][1]))
        tt = g[per].get("total")
        if tt and len(tt) >= 2:
            i, b = pick(tt[0][1], tt[1][1], books)
            if i is not None:
                rows = {r[1][i][0][:1].lower(): r[1][i] for r in tt}      # 'o60.5' / 'u60.5'
                if "o" in rows and "u" in rows:
                    d[f"{per}_total"] = fmt(num(rows["o"][0]))
                    d[f"{per}_over_price"] = fmt(num(rows["o"][1]))
                    d[f"{per}_under_price"] = fmt(num(rows["u"][1]))
        ml = g[per].get("moneyline")
        if ml and len(ml) >= 2:
            i, b = pick(ml[0][1], ml[1][1], books)
            if i is not None:
                d[f"{per}_ml_away"] = fmt(num(ml[0][1][i][0]))
                d[f"{per}_ml_home"] = fmt(num(ml[1][1][i][0]))
    return d, used


def read_csv(path):
    if not os.path.exists(path):
        return []
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


def main(now=None, html=None):
    now = now or datetime.now(ET)
    done = gamekey.finished()                                      # a rematch must never touch the first meeting
    teams = {r["slug"]: (r["away"], r["home"]) for r in read_csv("teams.csv") if r["slug"] not in done}
    tips = {r["slug"]: r["tip_et"] for r in read_csv("tip_times.csv")}
    old = {r["slug"]: r for r in read_csv(OUT)}
    if not teams:
        print("halflines: no teams.csv yet, skipped")
        return
    try:
        if html is None:
            resp = requests.get(URL, headers=UA, timeout=30)
            resp.raise_for_status()
            html = resp.text
        games = parse(html)
    except Exception as e:
        print(f"halflines: skipped ({str(e)[:120]})")
        return
    cands = [{"t1": g["away"], "t2": g["home"], "g": g} for g in games]
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    saved = 0
    for slug, (away, home) in teams.items():
        tip = tips.get(slug)
        if tip:
            try:
                if datetime.strptime(tip, "%Y-%m-%d %H:%M").replace(tzinfo=ET) <= now:
                    continue                                       # frozen after tip-off
            except ValueError:
                pass
        c, flip = pj.find(away, home, cands)
        if not c or flip:
            continue
        d, book = extract(c["g"])
        if not d:
            continue
        prev = old.get(slug, {})
        row = {"slug": slug, "away": away, "home": home, "sao_event": c["g"]["event"], "book": book,
               "first_seen_et": prev.get("first_seen_et") or stamp, "last_seen_et": stamp}
        for k in LINE_FIELDS:
            row[k] = d.get(k) or prev.get(k, "")
        for src, dst in (("h1_spread_away", "first_h1_spread_away"), ("h1_total", "first_h1_total"),
                         ("h2_spread_away", "first_h2_spread_away"), ("h2_total", "first_h2_total")):
            row[dst] = prev.get(dst) or row[src]
        old[slug] = row
        saved += 1
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in old.values())
    print(f"halflines: {len(games)} games on the page, saved {saved} of {len(teams)} tracked games")


if __name__ == "__main__":
    main()
