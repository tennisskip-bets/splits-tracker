#!/usr/bin/env python3
"""Snapshot % of bets / % of money from ScoresAndOdds NCAAB splits over time.

Usage:
  pip install requests beautifulsoup4 matplotlib
  python splits_tracker.py once                  # one snapshot -> splits_log.csv
  python splits_tracker.py once --debug          # print raw HTML of the first split block
  python splits_tracker.py run --every 15        # loop, snapshot every 15 min
  Options: --markets spread,total   --games utsa,georgia   (defaults: all three markets, all games)
  python splits_tracker.py plot georgia          # chart a game (substring of matchup slug)

Each row stores the timestamp (ET), the line at that moment, and bets/money % for
both sides, so you can see whether the splits drift as the number moves.
Keep the interval polite (10+ min) and check the site's terms before running long.
"""
import argparse
import csv
import os
import re
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

import gamekey

URL = "https://www.scoresandodds.com/ncaab/consensus-picks"
LOG = "splits_log.csv"
ET = ZoneInfo("America/New_York")
FIELDS = ["ts_et", "slug", "market", "side_a", "side_b", "line_a", "line_b",
          "bets_a", "bets_b", "money_a", "money_b", "raw"]

# e.g. "CHAR (-8.5) % of Bets UNI (+8.5) 57% 43% 69% 31% % of Money Best away ..."
BLOCK_RE = re.compile(
    r"^(?P<a>.+?)\s*% of Bets\s*(?P<b>.+?)\s+(?P<nums>(?:\d{1,3}%\s*)*)% of Money",
    re.S,
)
LABEL_RE = re.compile(r"^(?P<name>.*?)\s*\((?P<line>[^)]+)\)\s*$")
SLUG_RE = re.compile(r"/ncaab/[^/]+-vs-[^/]+$")


def fetch(date=None):
    params = {"date": date} if date else None
    r = requests.get(
        URL, params=params, timeout=30,
        headers=UA,
    )
    r.raise_for_status()
    return r.text


def split_label(label):
    m = LABEL_RE.match(label.strip())
    return (m.group("name").strip(), m.group("line").strip()) if m else (label.strip(), "")


def parse(html, debug=False):
    soup = BeautifulSoup(html, "html.parser")
    lis = [li for li in soup.find_all("li") if "% of Bets" in li.get_text()]
    # keep innermost blocks only
    lis = [li for li in lis if not any(o is not li and o in li.descendants for o in lis)]
    if debug and lis:
        print(lis[0].prettify()[:3000])
    ts = datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for li in lis:
        text = li.get_text(" ", strip=True)
        m = BLOCK_RE.match(text)
        if not m:
            continue
        link = li.find_previous("a", href=SLUG_RE)
        slug = link["href"].rstrip("/").split("/")[-1] if link else "unknown"
        a_name, a_line = split_label(m.group("a"))
        b_name, b_line = split_label(m.group("b"))
        if a_name.lower().startswith("over"):
            market = "total"
        elif a_line:
            market = "spread"
        else:
            market = "moneyline"
        nums = [int(x) for x in re.findall(r"(\d{1,3})%", m.group("nums"))]
        # Order on the page: bets A, bets B, money A, money B.
        # If a side is under ~5% the page leaves it blank, so fewer than 4 numbers
        # is ambiguous; keep the raw text and leave the fields empty.
        vals = nums if len(nums) == 4 else [None] * 4
        rows.append({
            "ts_et": ts, "slug": slug, "market": market,
            "side_a": a_name, "side_b": b_name, "line_a": a_line, "line_b": b_line,
            "bets_a": vals[0], "bets_b": vals[1], "money_a": vals[2], "money_b": vals[3],
            "raw": text[:200] if None in vals else "",
        })
    return rows


def append(rows):
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerows(rows)


TIPS = "tip_times.csv"
MAIN_URL = "https://www.scoresandodds.com/ncaab"
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}
TIP_RE = re.compile(r"(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})\s*([AP]M)", re.I)


def parse_tips(html_text, now=None):
    """Read each game's tip-off time (ET) from the main NCAAB page.

    Returns ({slug: 'YYYY-MM-DD HH:MM'}, number of games seen). Sources, in order:
    1) the page's schema.org event data (startDate with a UTC offset),
    2) each game card's data-time (unix seconds).
    A game with no time is skipped, never guessed.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    games = {a["href"].split("?")[0].rstrip("/").split("/")[-1]
             for a in soup.find_all("a", href=SLUG_RE)}
    tips = {}
    for m in re.finditer(r'"url":"https://www\.scoresandodds\.com/ncaab/([^"/]+-vs-[^"/]+)"'
                         r'[^}]*\},"startDate":"([^"]+)"', html_text):
        try:
            t = datetime.fromisoformat(m[2]).astimezone(ET)
        except ValueError:
            continue
        tips[m[1]] = t.strftime("%Y-%m-%d %H:%M")
    for card in soup.find_all("div", class_="event-card", attrs={"data-time": True}):
        a = card.find("a", href=SLUG_RE)
        if not a:
            continue
        slug = a["href"].split("?")[0].rstrip("/").split("/")[-1]
        if slug in tips:
            continue
        try:
            tips[slug] = datetime.fromtimestamp(int(card["data-time"]), ET).strftime("%Y-%m-%d %H:%M")
        except (ValueError, OSError):
            continue
    games |= set(tips)
    return tips, len(games)


_REG = None


def main_page(date=None):
    """The main page for a day, with rematches already carrying their own name (see gamekey.py)."""
    global _REG
    r = requests.get(MAIN_URL, params={"date": date} if date else None, timeout=30, headers=UA)
    r.raise_for_status()
    if _REG is None:
        _REG = gamekey.Registry()
    return _REG.tag_main(r.text, date or datetime.now(ET).strftime("%Y-%m-%d"))


def rename(rows, date):
    """Give splits rows the same names as the main page of that day."""
    global _REG
    if _REG is None:
        _REG = gamekey.Registry()
    for r in rows:
        r["slug"] = _REG.name(r["slug"], date)
    return rows


def save_tips(old):
    """Every game's tip time is kept for good: the report cannot grade a game without it."""
    with open(TIPS, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=gamekey.TIP_FIELDS)
        w.writeheader()
        w.writerows({k: v.get(k) or "" for k in gamekey.TIP_FIELDS} for v in sorted(old.values(), key=lambda v: (v["tip_et"], v["slug"])))


def update_tips(date=None):
    """Save tip times to tip_times.csv. Never raises: collecting splits comes first."""
    try:
        text = main_page(date)
        tips, n = parse_tips(text)
        ids = {slug: eid for eid, slug in parse_main_events(text).items()}
        old = gamekey.read_tips()
        stamp = datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S")
        for slug, tip in tips.items():
            old[slug] = {"slug": slug, "tip_et": tip, "seen_et": stamp,
                         "event_id": ids.get(slug) or (old.get(slug) or {}).get("event_id") or ""}
        save_tips(old)
        print(f"tip times: read {len(tips)} of {n} games on the main page -> {TIPS}")
        update_teams(text)
    except Exception as e:
        print("tip times skipped:", e, file=sys.stderr)


TEAMS = "teams.csv"


def parse_teams(html_text):
    """{slug: (away name, home name)} from the main page cards."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = {}
    for card in soup.find_all("div", class_="event-card", id=re.compile(r"^ncaab\.\d+$")):
        a = card.find("a", href=SLUG_RE)
        if not a:
            continue
        names = {}
        for tr in card.select("tr.event-card-row"):
            nm = tr.select_one(".team-name a")
            if nm and tr.get("data-side") in ("away", "home"):
                names[tr["data-side"]] = re.sub(r"\s*\(\d+\)$", "", nm.get_text(strip=True))
        if len(names) == 2:
            out[a["href"].split("?")[0].rstrip("/").split("/")[-1]] = (names["away"], names["home"])
    return out


def update_teams(html_text):
    """Remember who is away and home for each game (needed to line up model projections)."""
    try:
        found = parse_teams(html_text)
        old = {}
        if os.path.exists(TEAMS):
            old = {x["slug"]: x for x in csv.DictReader(open(TEAMS, encoding="utf-8-sig"))}
        for slug, (away, home) in found.items():
            old[slug] = {"slug": slug, "away": away, "home": home}
        with open(TEAMS, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["slug", "away", "home"])
            w.writeheader()
            w.writerows(old.values())
        print(f"teams: {len(found)} games -> {TEAMS}")
    except Exception as e:
        print("teams skipped:", e, file=sys.stderr)


ODDS_RE = re.compile(r"^([+-]\d{2,5})\b")


def parse_ml_odds(html_text):
    """{slug: (away odds, home odds)} pregame moneylines from the main page cards, e.g. ('+750', '-1200').

    Only the pregame cell (data-field="current-moneyline") is read; in-play odds are ignored.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    out = {}
    for card in soup.find_all("div", class_="event-card", id=re.compile(r"^ncaab\.\d+$")):
        a = card.find("a", href=SLUG_RE)
        if not a:
            continue
        odds = {}
        for tr in card.select("tr.event-card-row"):
            td = tr.select_one('[data-field="current-moneyline"]')
            m = ODDS_RE.match(td.get_text(" ", strip=True)) if td else None
            if m and tr.get("data-side") in ("away", "home"):
                odds[tr["data-side"]] = m[1]
        if len(odds) == 2:
            out[a["href"].split("?")[0].rstrip("/").split("/")[-1]] = (odds["away"], odds["home"])
    return out


def fill_ml_odds(rows, main_html):
    """Put the pregame moneyline prices into moneyline rows that have none. Returns how many were filled."""
    odds, n = parse_ml_odds(main_html), 0
    for r in rows:
        if r["market"] == "moneyline" and not r.get("line_a") and r["slug"] in odds:
            r["line_a"], r["line_b"] = odds[r["slug"]]
            n += 1
    return n


EVENT_URL = "https://www.scoresandodds.com/ncaab/events/{}/details"


def parse_main_events(html_text):
    """{event id: matchup slug} for each game card on the main page."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = {}
    for card in soup.find_all("div", class_="event-card", id=re.compile(r"^ncaab\.\d+$")):
        a = card.find("a", href=SLUG_RE)
        if a:
            out[card["id"].split(".")[1]] = a["href"].split("?")[0].rstrip("/").split("/")[-1]
    return out


def _width(span):
    m = re.search(r"width:\s*(\d+(?:\.\d+)?)%", span.get("style", "")) if span else None
    return round(float(m[1])) if m else None


def parse_details(html_text, slug):
    """Rows (same shape as parse()) from one game's Game Details page.

    The bars carry their percentage in the CSS width even when the label is
    blank, so a side under ~5% is still captured here.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    ts = datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for li in soup.select("ul.trend-graphs > li"):
        bars = li.select("span.trend-graph-percentage")
        strongs = li.select("span.trend-graph-sides strong")
        if len(bars) < 2 or len(strongs) < 2:
            continue
        labels = []
        for st in strongs[:2]:
            t = st.get_text(" ", strip=True)
            t = re.sub(r"\(\s+", "(", t)
            labels.append(re.sub(r"\s+\)", ")", t))
        vals = []
        for bar in bars[:2]:
            vals += [_width(bar.select_one("span.percentage-a")), _width(bar.select_one("span.percentage-b"))]
        if None in vals:
            continue
        a_name, a_line = split_label(labels[0])
        b_name, b_line = split_label(labels[1])
        if a_name.lower().startswith("over"):
            market = "total"
        elif a_line:
            market = "spread"
        else:
            market = "moneyline"
        rows.append({"ts_et": ts, "slug": slug, "market": market, "side_a": a_name, "side_b": b_name,
                     "line_a": a_line, "line_b": b_line, "bets_a": vals[0], "bets_b": vals[1],
                     "money_a": vals[2], "money_b": vals[3], "raw": ""})
    return rows


MARKETS = ("spread", "total", "moneyline")


def details_rows(main_html, have, limit=80):
    """Game Details rows for markets the consensus page didn't give us.

    `have` is a set of (slug, market) that already have usable percentages. A game
    missing any market, or one with blank percentages, is looked up, and only its
    missing markets are returned.
    """
    out, n = [], 0
    for eid, slug in parse_main_events(main_html).items():
        if all((slug, m) in have for m in MARKETS):
            continue
        if n >= limit:
            break
        n += 1
        try:
            r = requests.get(EVENT_URL.format(eid), timeout=20, headers=UA)
            r.raise_for_status()
            out += [x for x in parse_details(r.text, slug) if (slug, x["market"]) not in have]
        except Exception as e:
            print(f"details {slug}: skipped ({e})", file=sys.stderr)
        time.sleep(0.4)
    return out


RESULTS = "results.csv"
RES_FIELDS = ["slug", "event_id", "away", "home", "away_score", "home_score",
              "spread_cls_away", "total_cls_over", "ml_cls_away", "seen_et"]


def parse_results(html_text):
    """Final scores from the main page: {slug: row} for games marked FINAL.

    The win/loss classes on the page are saved as-is for cross-checking only;
    the report grades results itself from the scores and our own logged lines.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    stamp = datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S")
    out = {}
    for card in soup.find_all("div", class_="event-card", id=re.compile(r"^ncaab\.\d+$")):
        a = card.find("a", href=SLUG_RE)
        st = card.select_one('thead [data-field="state"]')
        if not a or not st or not st.get_text(strip=True).upper().startswith("FINAL"):
            continue
        sides = {}
        for tr in card.select("tr.event-card-row"):
            side = tr.get("data-side")
            sc = tr.select_one(".event-card-score")
            nm = tr.select_one(".team-name a")
            try:
                score = int(sc.get_text(strip=True))
            except (AttributeError, ValueError):
                continue
            def cls(field):
                td = tr.select_one(f'[data-field="{field}"]')
                return next((c for c in (td.get("class") or []) if c in ("win", "loss", "push")), "") if td else ""
            sides[side] = {
                "score": score, "name": re.sub(r"\s*\(\d+\)$", "", nm.get_text(strip=True)) if nm else "",
                "spread": cls("live-spread"), "total": cls("live-total"), "ml": cls("live-moneyline"),
            }
        if "away" not in sides or "home" not in sides:
            continue
        slug = a["href"].split("?")[0].rstrip("/").split("/")[-1]
        out[slug] = {
            "slug": slug, "event_id": card["id"].split(".")[1],
            "away": sides["away"]["name"], "home": sides["home"]["name"],
            "away_score": sides["away"]["score"], "home_score": sides["home"]["score"],
            "spread_cls_away": sides["away"]["spread"], "total_cls_over": sides["away"]["total"],
            "ml_cls_away": sides["away"]["ml"], "seen_et": stamp,
        }
    return out


def update_results(date=None):
    """Save final scores to results.csv. Never raises: collecting splits comes first."""
    try:
        found = parse_results(main_page(date))
        old = {}
        if os.path.exists(RESULTS):
            old = {x["slug"]: x for x in csv.DictReader(open(RESULTS, encoding="utf-8-sig"))}
        new = 0
        for slug, row in found.items():
            if slug not in old:
                new += 1
            old[slug] = row
        with open(RESULTS, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=RES_FIELDS)
            w.writeheader()
            w.writerows(old.values())
        print(f"results: {len(found)} final games on the {date or 'current'} page, {new} new -> {RESULTS}")
    except Exception as e:
        print("results skipped:", e, file=sys.stderr)


MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], 1)}


def page_date(html_text):
    """The day a consensus page says it is for ('YYYY-MM-DD'), from its title, else None."""
    m = re.search(r"<title>[^<]*?(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?,\s*(\d{4})",
                  html_text)
    return f"{m[3]}-{MONTHS[m[1]]:02d}-{int(m[2]):02d}" if m else None


def snapshot(date=None, debug=False, markets=("spread", "total", "moneyline"), games=()):
    """One snapshot. With no date: today and tomorrow (plus yesterday just after midnight).

    A day's page is only saved if the page itself says it is for that day, so a
    date the site ignores is skipped (and said so) instead of saving a duplicate.
    """
    now = datetime.now(ET)
    if os.path.exists(gamekey.HISTORY):               # put back tip times that an older version deleted
        save_tips(gamekey.read_tips())
    gamekey.repair_tables()
    if date:
        todo = [(date, False)]
    else:
        days = [now - timedelta(days=1)] if now.hour < 5 else []
        days += [now, now + timedelta(days=1)]
        todo = [(d.strftime("%Y-%m-%d"), True) for d in days]
    if not date:
        for d in {(now - timedelta(days=1)).strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d")}:
            update_results(d)
    all_rows, seen = [], set()
    for d, check in todo:
        try:
            html_text = fetch(d)
            if check and page_date(html_text) != d:
                print(f"{d}: page says {page_date(html_text)}, skipped")
                continue
            rows = parse(html_text, debug=debug)
        except Exception as e:
            if d == todo[0][0] and not date and d == now.strftime("%Y-%m-%d"):
                raise
            print(f"{d}: skipped ({e})", file=sys.stderr)
            continue
        update_tips(d)
        try:
            main = main_page(d)
        except Exception as e:
            main = None
            print(f"{d}: main page skipped ({e})", file=sys.stderr)
        rename(rows, d)
        try:
            if main is None:
                raise RuntimeError("no main page")
            have = {(r["slug"], r["market"]) for r in rows if r["bets_a"] is not None}
            have |= {(x, m) for x in seen for m in MARKETS}
            extra = details_rows(main, have)
            if extra:
                print(f"{d}: {len(extra)} market rows ({len({r['slug'] for r in extra})} games) from Game Details")
                fixed = {(r["slug"], r["market"]) for r in extra}
                rows = [r for r in rows if (r["slug"], r["market"]) not in fixed] + extra
            k = fill_ml_odds(rows, main)
            if k:
                print(f"{d}: moneyline odds added to {k} rows")
            try:
                import prices
                prices.update_prices(main)
            except Exception as e:
                print(f"{d}: prices skipped ({e})", file=sys.stderr)
        except Exception as e:
            print(f"{d}: Game Details skipped ({e})", file=sys.stderr)
        rows = [r for r in rows if r["market"] in markets and r["slug"] not in seen]
        seen |= {r["slug"] for r in rows}
        print(f"{d}: {len({r['slug'] for r in rows})} games")
        all_rows += rows
    if games:
        all_rows = [r for r in all_rows if any(g in r["slug"].lower() for g in games)]
    if not all_rows:
        print("No split blocks found. The page may be JS-rendered or its markup changed; "
              "re-run with --debug (or switch to Playwright).", file=sys.stderr)
        return 0
    append(all_rows)
    print(f"{all_rows[0]['ts_et']}  saved {len(all_rows)} rows -> {LOG}")
    return len(all_rows)


def plot(query):
    import matplotlib.pyplot as plt
    from datetime import datetime as dt

    rows = [r for r in csv.DictReader(open(LOG, encoding="utf-8-sig"))
            if query.lower() in r["slug"].lower() and r["market"] == "spread" and r["bets_a"]]
    if not rows:
        sys.exit(f"No spread rows with usable splits for '{query}' in {LOG}")
    x = [dt.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S") for r in rows]
    bets = [int(r["bets_a"]) for r in rows]
    money = [int(r["money_a"]) for r in rows]

    def num(s):
        try:
            return float(s)
        except ValueError:
            return None
    line = [num(r["line_a"]) for r in rows]
    a, b = rows[0]["side_a"], rows[0]["side_b"]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(x, bets, marker="o", label=f"% bets {a}")
    ax.plot(x, money, marker="s", label=f"% money {a}")
    ax.set_ylabel(f"% on {a}")
    ax.set_ylim(0, 100)
    ax2 = ax.twinx()
    ax2.step(x, line, where="post", color="gray", linestyle="--", label=f"{a} line")
    ax2.set_ylabel(f"{a} spread")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="best")
    ax.set_title(f"{rows[0]['slug']}  ({a} vs {b})")
    fig.autofmt_xdate()
    out = f"splits_{rows[0]['slug']}.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    print("saved", out)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("once", "run"):
        s = sub.add_parser(name)
        s.add_argument("--date", help="YYYY-MM-DD (default: site's current day)")
        s.add_argument("--debug", action="store_true")
        s.add_argument("--markets", default="spread,total,moneyline",
                       help="comma list of spread,total,moneyline (default all three)")
        s.add_argument("--games", default="",
                       help="comma list of words to match in the matchup, e.g. utsa,georgia (default: all)")
        if name == "run":
            s.add_argument("--every", type=float, default=15, help="minutes between snapshots")
    sp = sub.add_parser("plot")
    sp.add_argument("query", help="substring of the matchup slug, e.g. georgia")
    a = p.parse_args()

    if a.cmd in ("once", "run"):
        markets = tuple(m.strip() for m in a.markets.split(",") if m.strip())
        games = tuple(g.strip().lower() for g in a.games.split(",") if g.strip())
    if a.cmd == "once":
        snapshot(a.date, a.debug, markets, games)
    elif a.cmd == "run":
        while True:
            try:
                snapshot(a.date, a.debug, markets, games)
            except Exception as e:  # keep looping through transient errors
                print("error:", e, file=sys.stderr)
            time.sleep(a.every * 60)
    else:
        plot(a.query)


if __name__ == "__main__":
    main()
