"""Prices (juice) and true opening lines from the ScoresAndOdds main page, saved to prices.csv.

The main page shows, for each game: an Open column (opening spread on one team's row, opening total on the other's, each
with its price), the current spread with a price for each team, and the current total with an over and an under price.
Prices are kept as ScoresAndOdds prints them (American); the cards convert them to decimal for display.
One row per game. Open values are copied from the page; first_* values are the first current values this tracker saw.
"""
import csv
import os
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

PRICES = "prices.csv"
ET = ZoneInfo("America/New_York")
SLUG_RE = re.compile(r"/ncaab/[^/]+-vs-[^/]+$")
FIELDS = ["slug", "first_seen_et", "last_seen_et",
          "open_spread_away", "open_spread_price", "open_spread_side", "open_total", "open_total_price", "open_total_side",
          "spread_away", "spread_away_price", "spread_home_price", "total", "over_price", "under_price",
          "first_spread_away", "first_spread_away_price", "first_spread_home_price",
          "first_total", "first_over_price", "first_under_price"]
NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _num(s):
    m = NUM.search(s or "")
    return float(m.group()) if m else None


def _cell(tr, sel):
    td = tr.select_one(sel)
    if not td:
        return None, None
    v, o = td.select_one(".data-value"), td.select_one(".data-odds")
    return (v.get_text(strip=True) if v else None), (o.get_text(strip=True) if o else None)


def _price(s):
    m = re.match(r"^[+-]\d{2,5}$", (s or "").strip())
    return m.group() if m else ""


def parse_prices(html_text):
    """{slug: {field: value}} for every game card on the main page that has at least a spread or total price."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = {}
    for card in soup.find_all("div", class_="event-card", id=re.compile(r"^ncaab\.\d+$")):
        a = card.find("a", href=SLUG_RE)
        if not a:
            continue
        slug = a["href"].split("?")[0].rstrip("/").split("/")[-1]
        d = {}
        for tr in card.select("tr.event-card-row"):
            side = tr.get("data-side")
            if side not in ("away", "home"):
                continue
            ov, op = _cell(tr, "td.event-card-open")
            if ov:
                n = _num(ov)
                if ov[:1] in ("o", "u") and n is not None:                 # opening total, over or under
                    d["open_total"], d["open_total_price"] = n, _price(op)
                    d["open_total_side"] = "over" if ov[:1] == "o" else "under"
                elif n is not None:                                         # opening spread for this team's row
                    d["open_spread_away"] = n if side == "away" else -n
                    d["open_spread_price"] = _price(op)
                    d["open_spread_side"] = side
            sv, sp = _cell(tr, '[data-field="current-spread"]')
            if sv and _num(sv) is not None:
                if side == "away":
                    d["spread_away"], d["spread_away_price"] = _num(sv), _price(sp)
                else:
                    d["spread_home_price"] = _price(sp)
                    d.setdefault("spread_away", -_num(sv))
            tv, tp = _cell(tr, '[data-field="current-total"]')
            if tv and _num(tv) is not None:
                d["total"] = _num(tv)
                d["over_price" if tv[:1] == "o" else "under_price"] = _price(tp)
        if d.get("spread_away") is not None or d.get("total") is not None:
            out[slug] = d
    return out


def update_prices(html_text, path=PRICES, now=None):
    """Merge the page's prices into prices.csv (opens refreshed, current values updated, first_* kept). Returns games seen."""
    try:
        found = parse_prices(html_text)
        if not found:
            return 0
        now = (now or datetime.now(ET)).strftime("%Y-%m-%d %H:%M:%S")
        old = {}
        if os.path.exists(path):
            old = {r["slug"]: r for r in csv.DictReader(open(path, encoding="utf-8-sig"))}
        for slug, d in found.items():
            r = old.setdefault(slug, {"slug": slug, "first_seen_et": now})
            r["last_seen_et"] = now
            for k, v in d.items():
                if v not in (None, ""):
                    r[k] = v
            for cur, first in (("spread_away", "first_spread_away"), ("spread_away_price", "first_spread_away_price"),
                               ("spread_home_price", "first_spread_home_price"), ("total", "first_total"),
                               ("over_price", "first_over_price"), ("under_price", "first_under_price")):
                if not r.get(first) and r.get(cur) not in (None, ""):
                    r[first] = r[cur]
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows({k: r.get(k, "") for k in FIELDS} for r in old.values())
        print(f"prices: {len(found)} games -> {path}")
        return len(found)
    except Exception as e:
        print("prices skipped:", e, file=sys.stderr)
        return 0


def read_prices(path=PRICES):
    out = {}
    if os.path.exists(path):
        for r in csv.DictReader(open(path, encoding="utf-8-sig")):
            out[r["slug"]] = r
    return out


def decimal(american):
    """'-116' -> 1.86, '+111' -> 2.11, '' -> None."""
    try:
        a = float(american)
    except (TypeError, ValueError):
        return None
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


if __name__ == "__main__":
    html_text = open(sys.argv[1], encoding="utf-8", errors="ignore").read()
    update_prices(html_text, sys.argv[2] if len(sys.argv) > 2 else PRICES)
