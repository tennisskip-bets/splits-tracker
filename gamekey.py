"""One name per game, so a rematch never mixes with the first meeting.

ScoresAndOdds names a game only by its two teams ("duke-vs-north-carolina"), and uses the same name when they meet again.
The first meeting keeps that name, so nothing already saved changes. Any later meeting gets its date added:
"duke-vs-north-carolina--2027-02-06". A postponed game keeps its name, because its ScoresAndOdds game number stays the same.

How a game on a page is matched to a saved name: 1) same game number, 2) same teams on the same day (within a day when the
saved game has no number yet), 3) otherwise it is a new meeting. The page's links are rewritten to the matched name before
anything else reads them, so every other script just sees a different name.
"""
import csv
import os
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

ET = ZoneInfo("America/New_York")
TIPS, RESULTS, HISTORY = "tip_times.csv", "results.csv", "tip_history.csv"
TIP_FIELDS = ["slug", "tip_et", "seen_et", "event_id"]
CARD = re.compile(r"^ncaab\.\d+$")
SLUG_RE = re.compile(r"/ncaab/[^/]+-vs-[^/]+$")
SUFFIX = re.compile(r"--\d{4}-\d{2}-\d{2}$")


def base(key):
    """The two-team name without a rematch date."""
    return SUFFIX.sub("", key)


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_tips():
    """{name: row} from tip_times.csv, plus any older game listed only in tip_history.csv."""
    out = {r["slug"]: r for r in _read(HISTORY)}
    out.update({r["slug"]: r for r in _read(TIPS)})
    return out


def finished():
    """Names of games that already have a final score. Nothing may update their saved lines or projections."""
    return {r["slug"] for r in _read(RESULTS)}


def _day(s):
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


class Registry:
    """Every game saved so far: name, day and ScoresAndOdds game number."""

    def __init__(self):
        self.games, self.by_id, self.page = {}, {}, {}
        for r in _read(RESULTS):
            self.add(r["slug"], _day(r.get("seen_et")), r.get("event_id") or "")
        for k, r in read_tips().items():
            self.add(k, _day(r["tip_et"]), r.get("event_id") or "")

    def add(self, key, day, eid=""):
        g = self.games.setdefault(base(key), {}).setdefault(key, {"day": None, "id": ""})
        g["day"] = day or g["day"]
        if eid:
            g["id"] = eid
            self.by_id[eid] = key

    def resolve(self, slug, day, eid=""):
        slug = base(slug)
        if eid and self.by_id.get(eid) and base(self.by_id[eid]) == slug:
            key = self.by_id[eid]
        else:
            known = self.games.get(slug, {})
            key = None
            for k, g in known.items():
                if g["day"] is None or day is None:
                    continue
                far = abs((g["day"] - day).days)
                if far == 0 or (far == 1 and not (eid and g["id"])):
                    key = k
            if key is None:
                key = slug if not known else f"{slug}--{day.isoformat()}" if day else slug
        self.add(key, day, eid)
        return key

    def tag_main(self, html_text, page_day):
        """The main page with each game's links changed to its saved name. page_day: 'YYYY-MM-DD'."""
        names, today = {}, _day(page_day)
        for card in BeautifulSoup(html_text, "html.parser").find_all("div", class_="event-card", id=CARD):
            a = card.find("a", href=SLUG_RE)
            if not a:
                continue
            slug = a["href"].split("?")[0].rstrip("/").split("/")[-1]
            day = today
            try:
                day = datetime.fromtimestamp(int(card["data-time"]), ET).date()
            except (KeyError, ValueError, OSError):
                pass
            key = self.resolve(slug, day, card["id"].split(".")[1])
            names[slug] = key
        self.page.setdefault(page_day, {}).update(names)
        for slug, key in names.items():
            if key != slug:
                html_text = re.sub(r"(/ncaab/)" + re.escape(slug) + r"(?=[\"'?/#&\\])", lambda m: m[1] + key, html_text)
        return html_text

    def name(self, slug, page_day):
        """Saved name for a game listed on the splits page of a day."""
        got = self.page.get(page_day, {}).get(slug)
        return got or (slug if slug == "unknown" else self.resolve(slug, _day(page_day)))


# ---- one-time repair of the eight pairs that had already met twice before names carried dates (rematch_repair.json)
REPAIR = "rematch_repair.json"


def _repairs():
    if not os.path.exists(REPAIR):
        return []
    import json
    with open(REPAIR, encoding="utf-8") as f:
        return json.load(f)


def _add(path, rows, same):
    """Append rows that are not in the file yet. same(row) -> what makes a row unique."""
    old = _read(path)
    if not old:
        return 0
    have = {same(r) for r in old}
    new = [r for r in rows if same(r) not in have]
    if new:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(old[0]), extrasaction="ignore", restval="")
            w.writeheader()
            w.writerows(old + new)
    return len(new)


def repair_tables():
    """Give each first meeting back its own result, tip time, teams and projections. Does nothing once done."""
    R = _repairs()
    if not R or not _read(TIPS):
        return
    name = lambda r: r["slug"]
    n = _add(RESULTS, [{**e["result"], "slug": e["key"]} for e in R], name)
    _add(TIPS, [{**e["tip"], "slug": e["key"], "event_id": e["result"]["event_id"]} for e in R], name)
    _add("teams.csv", [{"slug": e["key"], "away": e["result"]["away"], "home": e["result"]["home"]} for e in R], name)
    _add("projections.csv", [{**p, "slug": e["key"]} for e in R for p in e["proj"]], lambda r: (r["slug"], r["source"]))
    if n:
        print(f"rematches: {n} first meetings separated from their rematch")


def repair_rows(rows, slug_col, ts_col):
    """Rename first-meeting splits rows in place (rows are lists). Returns how many changed."""
    cut = {e["slug"]: (e["cut"], e["key"]) for e in _repairs()}
    n = 0
    for r in rows:
        c = cut.get(r[slug_col]) if len(r) > max(slug_col, ts_col) else None
        if c and r[ts_col] < c[0]:
            r[slug_col] = c[1]
            n += 1
    return n
