"""Our own NCAAB projection, saved next to WarrenNolan and Haslametrics in projections.csv (source "ours").

How the number is made (settings frozen 2026-12-24 in ncaab_model_base.json, chosen on the two previous seasons only):
  - points per possession on offense and defense, adjusted for opponent and home court, with 3-point luck pulled toward average
  - pace (possessions per 40 minutes), overtime taken out
  - starting point = last season's ending rating, adjusted for the players actually on the roster this season
  - rotation players who sat out the team's last game
  - a small share of the simple final-score model
Ratings for a game use only games from earlier days. Numbers update until tip-off, then freeze.

The first run also fills in past games ("replay"): the same formula, using only what was known before each game. Those are
kept apart from live numbers in ncaab_model_log.csv, because the model was built after those games were played.

Run by the collector after booklines.py. Reads season_games.csv, ncaab_team_box.csv, ncaab_box_<season>.csv,
teams.csv, tip_times.csv, booklines.csv, prices.csv, results.csv. Test clock: PROJ_NOW, as in projections.py.
"""
import csv
import json
import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import requests

import projections as pj

ET = ZoneInfo("America/New_York")
BASE, LOG, SOURCE = "ncaab_model_base.json", "ncaab_model_log.csv", "ours"
ALIAS = {"Grambling State": "Grambling", "Penn": "Pennsylvania", "Seattle": "Seattle U", "University at Albany": "UAlbany"}
SCOREBOARD = ("https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
              "?dates={ymd}&groups=50&limit=400")
LOGF = ["slug", "date", "kind", "spread", "total", "saved_et",
        "early_spread", "early_line", "early_spread_et", "early_total", "early_total_line", "early_total_et",
        "open_line", "open_total"]
UNRATED_DAYS = 1                       # project today's and tomorrow's games


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def day_no(s):
    return date.fromisoformat(s).toordinal()


class Model:
    def __init__(self, base, games, team_box, player_box):
        self.b = base
        self.ids = [str(t) for t in base["teams"]]
        self.ix = {t: i for i, t in enumerate(self.ids)}
        self.n = n = len(self.ids)
        g3, gf = base["g3"], base["gf"]
        box = {(r["event_id"], r["team_id"]): r for r in team_box if r["team_id"]}
        rows = []
        for g in games:
            if int(g["season"]) != base["season"] or g["away_id"] not in self.ix or g["home_id"] not in self.ix:
                continue
            a_s, h_s = fl(g["away_score"]), fl(g["home_score"])
            if a_s is None or h_s is None:
                continue
            r = {"id": g["event_id"], "day": day_no(g["date_et"]), "a": self.ix[g["away_id"]], "h": self.ix[g["home_id"]],
                 "N": 0.0 if g["neutral"] == "1" else 1.0, "as": a_s, "hs": h_s, "ok": False,
                 "pace": 0.0, "ae1": 0.0, "he1": 0.0, "ae2": 0.0, "he2": 0.0}
            ba, bh = box.get((g["event_id"], g["away_id"])), box.get((g["event_id"], g["home_id"]))
            if ba and bh:
                poss = []
                for b in (ba, bh):
                    v = {k: fl(b.get(k)) or 0.0 for k in ("fga", "oreb", "to", "team_to", "fta")}
                    poss.append(v["fga"] - v["oreb"] + max(v["to"], v["team_to"]) + .475 * v["fta"])
                p = sum(poss) / 2
                per = min(max(fl(ba.get("periods")) or 2, 2), 6)
                if 45 <= p <= 120 and fl(ba["pts"]) == a_s and fl(bh["pts"]) == h_s:
                    r["ok"], r["pace"] = True, p * 40 / (40 + 5 * (per - 2))
                    for k, b, s in (("ae", ba, a_s), ("he", bh, h_s)):
                        three = 3 * (g3 * fl(b["tpa"]) - fl(b["tpm"]))
                        free = gf * fl(b["fta"]) - fl(b["ftm"])
                        r[k + "1"] = 100 * (s + .5 * three + .25 * free) / p       # used for the spread
                        r[k + "2"] = 100 * (s + .65 * three + .25 * free) / p      # used for the total
            rows.append(r)
        rows.sort(key=lambda r: (r["day"], int(r["id"])))
        self.rows = rows
        self.g = {k: np.array([r[k] for r in rows]) for k in ("day", "a", "h", "N", "as", "hs", "ok", "pace", "ae1", "he1", "ae2", "he2")}
        dayof = {r["id"]: r["day"] for r in rows}
        self.pl = defaultdict(list)                       # team -> its players' game lines, oldest first
        lines = []
        for r in player_box:
            m = fl(r["min"]) or 0
            if r["event_id"] not in dayof or m <= 0:
                continue
            f = {k: fl(r[k]) or 0.0 for k in ("pts", "fga", "fta", "ast", "oreb", "dreb", "stl", "blk", "to", "pf")}
            raw = (f["pts"] - 1.04 * (f["fga"] + .475 * f["fta"]) + .5 * f["ast"] + .7 * f["oreb"] + .25 * f["dreb"]
                   + 1.3 * f["stl"] + .8 * f["blk"] - f["to"] - .3 * f["pf"])
            x = (dayof[r["event_id"]], int(r["event_id"]), self.ix[r["team_id"]], r["pid"], m, raw)
            lines.append(x)
        for x in sorted(lines, key=lambda x: (x[0], x[1])):
            self.pl[x[2]].append(x)
        prev = base["players"]
        self.pday = np.array([x[0] for x in lines])
        self.pteam = np.array([x[2] for x in lines], dtype=int)
        self.pmin = np.array([x[4] for x in lines], dtype=float)
        self.pknown = np.array([x[3] in prev for x in lines], dtype=bool)
        self.pval = np.array([prev[x[3]][0] if x[3] in prev else 0.0 for x in lines], dtype=float)
        self.pstay = np.array([x[3] in prev and str(prev[x[3]][1]) == self.ids[x[2]] for x in lines], dtype=bool)
        self.cache = {}

    # ---- ratings
    def _simple(self, k, D, y, sg, lam, hl, prior, mu, muw=20.0):
        n, g = self.n, self.g
        w = .5 ** ((D - g["day"][:k]) / hl) if hl else np.ones(k)
        a, h = g["a"][:k], g["h"][:k]
        N = g["N"][:k] if sg < 0 else np.ones(k)
        A, b = np.zeros((n + 1, n + 1)), np.zeros(n + 1)
        np.add.at(A, (h, h), w); np.add.at(A, (a, a), w); np.add.at(A, (h, a), sg * w); np.add.at(A, (a, h), sg * w)
        np.add.at(A, (h, n), w * N); np.add.at(A, (a, n), sg * w * N)
        A[n, :n] = A[:n, n]
        A[n, n] = (w * N * N).sum() + muw
        np.add.at(b, h, w * y); np.add.at(b, a, sg * w * y)
        b[n] = (w * N * y).sum() + muw * mu
        r = np.arange(n)
        A[r, r] += lam
        b[:n] += lam * prior
        return np.linalg.solve(A, b)

    def _eff(self, k, D, v, lam, hl, pO, pD, mu):
        n, g = self.n, self.g
        q = g["ok"][:k].astype(bool)
        a, h, N = g["a"][:k][q], g["h"][:k][q], g["N"][:k][q]
        w = .5 ** ((D - g["day"][:k][q]) / hl) if hl else np.ones(len(a))
        M = 2 * n + 2
        A, b = np.zeros((M, M)), np.zeros(M)
        for o, d, e, s in ((h, a, g["he" + v][:k][q], 1), (a, h, g["ae" + v][:k][q], -1)):
            I = [o, d + n, np.full(len(o), 2 * n), np.full(len(o), 2 * n + 1)]
            X = [np.ones(len(o)), -np.ones(len(o)), np.ones(len(o)), s * N / 2]
            for i in range(4):
                np.add.at(b, I[i], w * X[i] * e)
                for j in range(4):
                    np.add.at(A, (I[i], I[j]), w * X[i] * X[j])
        r = np.arange(2 * n)
        A[r, r] += lam
        b[:n] += lam * pO
        b[n:2 * n] += lam * pD
        A[2 * n, 2 * n] += 60; b[2 * n] += 60 * mu
        A[2 * n + 1, 2 * n + 1] += 60; b[2 * n + 1] += 60 * 3.2
        return np.linalg.solve(A, b)

    def _pace(self, k, D, prior, mu, lam=3, hl=45):
        n, g = self.n, self.g
        q = g["ok"][:k].astype(bool)
        a, h, y = g["a"][:k][q], g["h"][:k][q], g["pace"][:k][q]
        w = .5 ** ((D - g["day"][:k][q]) / hl)
        A, b = np.zeros((n + 1, n + 1)), np.zeros(n + 1)
        for i in (a, h):
            np.add.at(b, i, w * y)
            np.add.at(A, (i, np.full(len(i), n)), w); np.add.at(A, (np.full(len(i), n), i), w)
            for j in (a, h):
                np.add.at(A, (i, j), w)
        r = np.arange(n)
        A[n, n] = w.sum() + 30
        b[n] = (w * y).sum() + 30 * mu
        A[r, r] += lam
        b[:n] += lam * prior
        return np.linalg.solve(A, b)

    def _roster(self, D):
        """Shift to each team's starting point from who has actually played this season, as of the morning of day D."""
        n, m, prev = self.n, self.b["margin"], np.array(self.b["margin"]["net"])
        q = self.pday < D
        w, t, kn = self.pmin[q], self.pteam[q], self.pknown[q]
        tot = np.bincount(t, w, n)
        T = np.maximum(tot, 1)
        known = 5 * np.bincount(t, w * self.pval[q], n) / T
        new = np.bincount(t, w * ~kn, n) / T
        stay = np.bincount(t, w * self.pstay[q], n) / T
        X = np.c_[np.ones(n), prev, known, new, new * prev, stay * prev]
        adj = np.where(tot > 0, tot / (tot + 200.) * (X @ np.array(self.b["roster_fit"]) - .8 * prev), 0)
        return adj - adj.mean()

    def _ratings(self, D):
        if D not in self.cache:
            g, b = self.g, self.b
            k = int(np.searchsorted(g["day"], D))
            m, t = g["hs"] - g["as"], g["hs"] + g["as"]
            mc = np.sign(m) * np.where(np.abs(m) > 25, 25 + (np.abs(m) - 25) * .5, np.abs(m))
            arr = lambda s, x: np.array(b[s][x])
            adj = self._roster(D)
            self.cache = {D: (                                    # keep one day only
                self._simple(k, D, mc[:k], -1., 2, None, arr("simple_margin", "prior"), b["simple_margin"]["mu"]),
                self._simple(k, D, t[:k], 1., 4, 45, .6 * arr("simple_total", "prior"), b["simple_total"]["mu"]),
                self._eff(k, D, "1", 2.5, None, .8 * arr("margin", "O") + adj / 2, .8 * arr("margin", "D") + adj / 2, b["margin"]["mu"]),
                self._pace(k, D, .6 * arr("margin", "T"), b["margin"]["pm"]),
                self._eff(k, D, "2", 3, 60, .8 * arr("total", "O"), .8 * arr("total", "D"), b["total"]["mu"]),
                self._pace(k, D, .6 * arr("total", "T"), b["total"]["pm"]))}
        return self.cache[D]

    def _absent(self, t, D):
        """Value of rotation players (3+ games, 15+ minutes) who sat out the team's last game."""
        y = [x for x in self.pl.get(t, []) if x[0] < D]
        games = []
        for x in y:
            if not games or games[-1] != x[1]:
                games.append(x[1])
        if len(set(games)) < 4:
            return 0.0
        p = {}
        for _, e, _, pid, m, raw in y:
            z = p.setdefault(pid, [0.0, 0.0, set(), e])
            z[0] += m; z[1] += raw; z[2].add(e); z[3] = e
        base = sum(z[1] for z in p.values()) / sum(z[0] for z in p.values())
        out = 0.0
        for m, raw, k, last in p.values():
            if last != games[-1] and len(k) >= 3 and m / len(k) >= 15:
                out += max(0.0, (raw / m - base) * 40 * (m / (m + 200)) * m / len(k) / 40)
        return out

    def project(self, away, home, day, neutral):
        """(home margin = away team's spread, total) for ESPN team ids on a date."""
        a, h, n, D = self.ix[away], self.ix[home], self.n, day_no(day)
        sm, st, e1, p1, e2, p2 = self._ratings(D)
        N = 0.0 if neutral else 1.0

        def poss(e, p):
            pc, hc = p[n] + p[a] + p[h], e[2 * n + 1] * N / 2
            return pc, e[2 * n] + hc + e[h] - e[n + a], e[2 * n] - hc + e[a] - e[n + h]
        pc, eh, ea = poss(e1, p1)
        m2 = pc * (eh - ea) / 100
        pc, eh, ea = poss(e2, p2)
        t2 = pc * (eh + ea) / 100 * 1.007
        bm, bt = self.b["blend_margin"], self.b["blend_total"]
        margin = bm[0] * (sm[n] * N + sm[h] - sm[a]) + bm[1] * m2 + bm[2] * (self._absent(a, D) - self._absent(h, D))
        total = 145 + bt[0] * (st[n] + st[h] + st[a] - 145) + bt[1] * (t2 - 145) + bt[2]
        return float(margin), float(total)


class Names:
    """ScoresAndOdds team name -> ESPN team id, with the same matcher the other models use."""
    def __init__(self, teams):
        self.t = [(r["id"], r["location"]) for r in teams]
        self.seen = {}

    def id(self, name):
        if name not in self.seen:
            s, i = max((pj.sim(ALIAS.get(name, name), loc), i) for i, loc in self.t)
            self.seen[name] = i if s >= 0.88 else None
        return self.seen[name]


def sites(now):
    """{(date, {team id, team id}): (home id, neutral)} from ESPN's schedule for today and tomorrow; {} if ESPN does not answer."""
    out = {}
    for i in range(UNRATED_DAYS + 1):
        d = (now + timedelta(days=i))
        try:
            j = requests.get(SCOREBOARD.format(ymd=d.strftime("%Y%m%d")), headers=pj.BROWSER, timeout=25).json()
            for ev in j.get("events") or []:
                c = ev["competitions"][0]
                t = {x["homeAway"]: str(x["team"]["id"]) for x in c["competitors"]}
                out[(d.strftime("%Y-%m-%d"), frozenset(t.values()))] = (t["home"], bool(c.get("neutralSite")))
        except Exception as e:
            print(f"our model: ESPN schedule for {d:%b %d} not read ({str(e)[:80]}); using the saved neutral-site flags")
    return out


def tip_dt(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=ET)
    except (TypeError, ValueError):
        return None


def openers(g, away_id):
    """ESPN's opening spread (from our away team's side) and total for a finished game; obvious typos dropped."""
    op, cl, ot, ct = fl(g["open_spread_away"]), fl(g["spread_away"]), fl(g["open_total"]), fl(g["total"])
    if op is not None and cl is not None and ((abs(cl - op) >= 6 and abs(cl + op) < 3) or abs(cl - op) > 12):
        op = None
    if ot is not None and ct is not None and abs(ct - ot) > 14:
        ot = None
    return (-op if op is not None and g["away_id"] != away_id else op), ot


def row(slug, day, away, home, m, t, saved):
    return {"slug": slug, "source": SOURCE, "date": day, "away": away, "home": home,
            "proj_away": f"{(t - m) / 2:.1f}", "proj_home": f"{(t + m) / 2:.1f}", "proj_total": f"{t:.1f}", "spread_away": f"{m:.1f}",
            "winprob_away": "", "mkt_spread_away": "", "mkt_total": "", "saved_et": saved}


def main():
    now = datetime.fromisoformat(os.environ["PROJ_NOW"]).replace(tzinfo=ET) if os.environ.get("PROJ_NOW") else datetime.now(ET)
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    base = json.load(open(BASE, encoding="utf-8"))
    games = read("season_games.csv")
    if not any(int(g["season"]) == base["season"] for g in games) or now.year * 12 + now.month > base["season"] * 12 + 5:
        print(f"our model: settings are for the {base['season'] - 1}-{base['season'] % 100} season, nothing to do")
        return
    tb = [r for r in read("ncaab_team_box.csv") if r["season"] == str(base["season"])]
    M = Model(base, games, tb, read(f"ncaab_box_{base['season']}.csv"))
    names = Names(read("season_teams.csv"))
    teams = {r["slug"]: (r["away"], r["home"]) for r in read("teams.csv")}
    tips = {r["slug"]: tip_dt(r["tip_et"]) for r in read("tip_times.csv")}
    book = {r["slug"]: r for r in read("booklines.csv")}
    price = {r["slug"]: r for r in read("prices.csv")}
    proj = {(r["slug"], r["source"]): r for r in read(pj.OUT)}
    log = {(r["slug"], r["date"]): r for r in read(LOG)}

    # ---- live numbers: today and tomorrow, until tip-off
    live, missing = 0, set()
    where = sites(now) if any(t and t > now for t in tips.values()) else {}
    for slug, tip in sorted(tips.items(), key=lambda x: (x[1] is None, x[1] or now)):
        if tip is None or tip <= now or slug not in teams:
            continue
        day = (tip - timedelta(hours=4)).strftime("%Y-%m-%d")       # a tip after midnight belongs to the evening before
        if (date.fromisoformat(day) - now.date()).days > UNRATED_DAYS:
            continue
        away, home = teams[slug]
        ia, ih = names.id(away), names.id(home)
        if not ia or not ih or ia == ih or ia not in M.ix or ih not in M.ix:
            missing.add(slug)                                        # usually a team outside Division I
            continue
        bl = book.get(slug, {})
        host, neutral = where.get((day, frozenset((ia, ih))), (ih, bl.get("neutral") == "1"))
        if host == ia and not neutral:                               # ESPN has the other team at home
            m, t = M.project(ih, ia, day, False)
            m = -m
        else:
            m, t = M.project(ia, ih, day, neutral)
        proj[(slug, SOURCE)] = row(slug, day, away, home, m, t, stamp)
        r = log.setdefault((slug, day), {"slug": slug, "date": day})
        r.update(kind="live", spread=f"{m:.1f}", total=f"{t:.1f}", saved_et=stamp)
        # our number and the book's at the first moment both existed: a line that could really have been bet
        pr = price.get(slug, {})
        if (pr.get("last_seen_et") or "9")[:10] < (now - timedelta(days=2)).strftime("%Y-%m-%d"):
            pr = {}                                                  # left over from an earlier meeting of the same teams
        if (bl.get("last_seen_et") or "9")[:10] < (now - timedelta(days=2)).strftime("%Y-%m-%d"):
            bl = {}
        for ours, line, at, val, mine in (("early_spread", "early_line", "early_spread_et", (pr.get("spread_away"), bl.get("line_away")), m),
                                          ("early_total", "early_total_line", "early_total_et", (pr.get("total"), bl.get("total")), t)):
            v = next((fl(x) for x in val if fl(x) is not None), None)
            if v is not None and not r.get(line):
                r[ours], r[line], r[at] = f"{mine:.1f}", f"{v:g}", stamp
        for k, col in (("open_line", "open_spread_away"), ("open_total", "open_total")):
            if fl(pr.get(col)) is not None:
                r[k] = f"{fl(pr[col]):g}"
        live += 1

    # ---- replay: finished games we have no number for
    byscore = defaultdict(list)
    for g in games:
        if int(g["season"]) == base["season"]:
            byscore[frozenset(((g["away_id"], fl(g["away_score"])), (g["home_id"], fl(g["home_score"]))))].append(g)
    todo = []
    for r in read("results.csv"):
        slug = r["slug"]
        if (slug, SOURCE) in proj or slug not in teams:
            continue
        away, home = teams[slug]
        ia, ih = names.id(away), names.id(home)
        for g in byscore.get(frozenset(((ia, fl(r["away_score"])), (ih, fl(r["home_score"])))), [])[-1:]:
            if ia in M.ix and ih in M.ix:
                todo.append((g["date_et"], slug, away, home, ia, ih, g))
    for day, slug, away, home, ia, ih, g in sorted(todo, key=lambda x: (x[0], x[1])):
        if g["home_id"] == ia and g["neutral"] != "1":
            m, t = M.project(ih, ia, day, False)
            m = -m
        else:
            m, t = M.project(ia, ih, day, g["neutral"] == "1")
        proj[(slug, SOURCE)] = row(slug, day, away, home, m, t, "")
        op, ot = openers(g, ia)
        log[(slug, day)] = {"slug": slug, "date": day, "kind": "replay", "spread": f"{m:.1f}", "total": f"{t:.1f}", "saved_et": "",
                            "open_line": "" if op is None else f"{op:g}", "open_total": "" if ot is None else f"{ot:g}"}

    with open(pj.OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=pj.FIELDS)
        w.writeheader()
        w.writerows(sorted(proj.values(), key=lambda x: (x["date"], x["slug"], x["source"])))
    with open(LOG, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOGF)
        w.writeheader()
        w.writerows(sorted(log.values(), key=lambda x: (x["date"], x["slug"])))
    print(f"our model: {live} upcoming games projected, {len(todo)} past games replayed, "
          f"{len(missing)} skipped (a team outside Division I or a name that did not match){': ' + ', '.join(sorted(missing)[:8]) if missing else ''}; "
          f"{int(M.g['ok'].sum())} of {len(M.rows)} season games have box scores")


if __name__ == "__main__":
    main()
