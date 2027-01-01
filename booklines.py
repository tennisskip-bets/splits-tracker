"""Book lines (spread and total) from ESPN's public scoreboard feed.

Why: ScoresAndOdds can show a game's total and moneyline hours before it shows the spread. ESPN's feed
carries a sportsbook line for most games much earlier, so this fills the gap. It does not track movement.
It keeps the FIRST line it saw and the LATEST line, and stops updating at tip-off.
Run by the collector after projections.py. If ESPN is unreachable or changes its format, it just prints why.
"""
import csv
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

import gamekey
import projections as pj

ET = ZoneInfo("America/New_York")
OUT = "booklines.csv"
HIST_OUT = "ml_history.csv"
URL = ("https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
       "?dates={ymd}&groups=50&limit=400")
FIELDS = ["slug", "away", "home", "provider", "first_line_away", "first_total", "first_seen_et",
          "line_away", "total", "last_seen_et", "conf", "neutral",
          "ml_away", "ml_home", "first_ml_away", "first_ml_home", "note"]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"}


def read_csv(path):
    if not os.path.exists(path):
        return []
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


def to_num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _ml(odds, side):
    """American moneyline for 'away' or 'home' from ESPN's odds block, trying the layouts ESPN uses, else None."""
    cands = []
    blk = odds.get("moneyline")
    if isinstance(blk, dict) and isinstance(blk.get(side), dict):
        for k in ("close", "open"):
            cands.append((blk[side].get(k) or {}).get("odds"))
    t = odds.get(f"{side}TeamOdds")
    if isinstance(t, dict):
        cands += [t.get("moneyLine"), t.get("moneyline")]
    for c in cands:
        if c is None:
            continue
        c = str(c).strip().upper().replace("EVEN", "+100")
        try:
            v = float(c)
        except ValueError:
            continue
        if abs(v) >= 100:
            return v
    return None


def parse_event(ev):
    """One ESPN event -> {'away','home','provider','line_away','total'} or None when no usable odds."""
    try:
        comp = ev["competitions"][0]
        teams = {c["homeAway"]: c["team"] for c in comp["competitors"]}
        away_t, home_t = teams["away"], teams["home"]
    except (KeyError, IndexError, TypeError):
        return None
    odds = (comp.get("odds") or [None])[0]
    if not odds:
        return None

    def names(t):
        return t.get("location") or t.get("shortDisplayName") or t.get("displayName") or ""

    line_away = None
    details = (odds.get("details") or "").strip()
    if details.upper() in ("EVEN", "PK", "PICK", "PICKEM"):
        line_away = 0.0
    else:
        m = re.match(r"^(.+?)\s+([+-]?\d+(?:\.\d+)?)$", details)
        if m:
            abbr, x = m.group(1).strip().lower(), float(m.group(2))
            fav_is_away = abbr in (str(away_t.get("abbreviation", "")).lower(), names(away_t).lower())
            fav_is_home = abbr in (str(home_t.get("abbreviation", "")).lower(), names(home_t).lower())
            if fav_is_away != fav_is_home:                       # exactly one team matched
                x = -abs(x)                                       # the favorite carries the minus sign
                line_away = x if fav_is_away else -x
    total = to_num(odds.get("overUnder"))
    ml_a, ml_h = _ml(odds, "away"), _ml(odds, "home")
    if ml_a is None or ml_h is None:
        ml_a = ml_h = None
    if line_away is None and total is None and ml_a is None:
        return None
    return {"away": names(away_t), "home": names(home_t), "t1": names(away_t), "t2": names(home_t),
            "provider": (odds.get("provider") or {}).get("name", ""), "line_away": line_away, "total": total,
            "ml_away": ml_a, "ml_home": ml_h,
            "conf": "1" if comp.get("conferenceCompetition") else "0", "neutral": "1" if comp.get("neutralSite") else "0",
            "note": " | ".join(n.get("headline") or "" for n in comp.get("notes") or [] if n.get("headline"))}


def fmt(x):
    return "" if x is None else f"{x:g}"


def main(now=None, payloads=None):
    now = now or datetime.now(ET)
    done = gamekey.finished()                                      # a rematch must never touch the first meeting
    teams = {r["slug"]: (r["away"], r["home"]) for r in read_csv("teams.csv") if r["slug"] not in done}
    tips = {r["slug"]: r["tip_et"] for r in read_csv("tip_times.csv")}
    old = {r["slug"]: r for r in read_csv(OUT)}
    if not teams:
        print("booklines: no teams.csv yet, skipped")
        return
    events = []
    for i in (0, 1):
        ymd = (now + timedelta(days=i)).strftime("%Y%m%d")
        try:
            if payloads is not None:
                data = payloads[i]
            else:
                resp = requests.get(URL.format(ymd=ymd), headers=UA, timeout=25)
                resp.raise_for_status()
                data = resp.json()
        except Exception as e:                                    # unreachable, blocked, bad JSON
            print(f"booklines {ymd}: skipped ({str(e)[:120]})")
            continue
        evs = data.get("events") or []
        parsed = [p for p in (parse_event(e) for e in evs) if p]
        print(f"booklines {ymd}: {len(evs)} events, {len(parsed)} with odds")
        events += parsed
    saved = matched = 0
    hist = []
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    for slug, (away, home) in teams.items():
        tip = tips.get(slug)
        if tip:
            try:
                if datetime.strptime(tip, "%Y-%m-%d %H:%M").replace(tzinfo=ET) <= now:
                    continue                                       # frozen after tip-off
            except ValueError:
                pass
        g, flip = pj.find(away, home, events)
        if not g or flip:                                          # both names close, and same home/away order
            continue
        matched += 1
        prev = old.get(slug, {})
        row = {"slug": slug, "away": away, "home": home, "provider": g["provider"],
               "first_line_away": prev.get("first_line_away", ""), "first_total": prev.get("first_total", ""),
               "first_seen_et": prev.get("first_seen_et", ""),
               "line_away": fmt(g["line_away"]) or prev.get("line_away", ""),
               "total": fmt(g["total"]) or prev.get("total", ""), "last_seen_et": stamp,
               "ml_away": fmt(g.get("ml_away")) or prev.get("ml_away", ""),
               "ml_home": fmt(g.get("ml_home")) or prev.get("ml_home", ""),
               "first_ml_away": prev.get("first_ml_away", ""), "first_ml_home": prev.get("first_ml_home", ""),
               "conf": g.get("conf", prev.get("conf", "")), "neutral": g.get("neutral", prev.get("neutral", "")), "note": g.get("note", prev.get("note", ""))}
        if not row["first_line_away"] and row["line_away"]:
            row["first_line_away"], row["first_seen_et"] = row["line_away"], prev.get("first_seen_et") or stamp
        if not row["first_total"] and row["total"]:
            row["first_total"] = row["total"]
            row["first_seen_et"] = row["first_seen_et"] or stamp
        if not row["first_ml_away"] and row["ml_away"] and row["ml_home"]:
            row["first_ml_away"], row["first_ml_home"] = row["ml_away"], row["ml_home"]
        if row["ml_away"] and row["ml_home"] and (row["ml_away"], row["ml_home"]) != (prev.get("ml_away"), prev.get("ml_home")):
            hist.append({"ts_et": stamp, "slug": slug, "ml_away": row["ml_away"], "ml_home": row["ml_home"]})
        old[slug] = row
        saved += 1
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: v for k, v in r.items() if k in FIELDS} for r in old.values())
    if hist:                                                           # moneyline price history: one row each time the price changes
        new = not os.path.exists(HIST_OUT)
        with open(HIST_OUT, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["ts_et", "slug", "ml_away", "ml_home"])
            if new:
                w.writeheader()
            w.writerows(hist)
    print(f"booklines: matched {matched} of {len(teams)} tracked games, saved {saved}")


if __name__ == "__main__":
    main()
