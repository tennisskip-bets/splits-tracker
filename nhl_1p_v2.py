"""Model v2: adds first-period xG (from MoneyPuck shot data) and goalie history across seasons.

Fitted on 2024-25 and tested on 2025-26 like v1, using only results from earlier dates for every game. It goes live
only if it beats v1 on the test season (decided in fit(), stored as "live" in nhl_1p_params.json).

  team rating = shrunk blend of: 1P goals, 1P xG, full-game goals, full-game xG (blend weights fitted)
  goalie factor = (goals allowed + K x league rate) / (xG faced + K), this season plus last two seasons
                  weighted by gc and gc^2, relative to the league, capped at 0.85-1.15 (K and gc fitted)
"""
import math
from datetime import date, timedelta

import nhl_1p as m

SHOTS = "nhl_1p_shots.csv"
GOALIE_GAMES = "nhl_1p_goalie_games.csv"
TEAM_GRID = {"k": [20, 35, 50, 80, 120], "wf": [0, 0.25, 0.5, 0.75, 1.0], "wx1": [0, 0.5, 1.0], "wxf": [0, 0.5, 1.0]}
GOALIE_GRID = {"gK": [25, 50, 100, 200, 400], "gc": [0, 0.5, 1.0]}
CAP = m.GOALIE_CAP


def load():
    shots = {}
    for r in m.read_csv(SHOTS):
        try:
            shots[r["game_id"]] = {k: (float(r[k]) if k.endswith(("xg1", "xgf")) else r[k]) for k in r}
        except ValueError:
            continue
    by_game = {}
    for r in m.read_csv(GOALIE_GAMES):
        try:
            by_game.setdefault(r["game_id"], []).append((m.norm_name(r["goalie"]), float(r["xg"]), int(float(r["ga"]))))
        except ValueError:
            continue
    return shots, by_game


def empty_team():
    return {"gp": 0, "gf1": 0, "ga1": 0, "gff": 0, "gaf": 0, "xgp": 0, "x1f": 0.0, "x1a": 0.0, "xff": 0.0, "xfa": 0.0}


class SeasonState:
    """Running totals for one season, plus goalie history from earlier seasons."""

    def __init__(self, prior_rows, shots, prev_goalies):
        self.prior = m.prior_from_season(prior_rows)
        self.prior_x = self._prior_xg(prior_rows, shots)
        self.T, self.L = {}, {"n": 0, "h1": 0, "a1": 0, "full": 0, "nx": 0, "x1": 0.0, "xf": 0.0}
        self.G = {}                     # this season: name -> [xg, ga]
        self.prev = prev_goalies        # [season-1 dict, season-2 dict], name -> [xg, ga]
        self.last = {}

    @staticmethod
    def _prior_xg(rows, shots):
        n = x1 = xf = 0
        for r in rows:
            s = shots.get(r["game_id"])
            if s:
                n += 1
                x1 += s["h_xg1"] + s["a_xg1"]
                xf += s["h_xgf"] + s["a_xgf"]
        return (x1 / n / 2, xf / n / 2) if n else (None, None)

    def league_goalie_rate(self):
        xg = sum(v[0] for v in self.G.values()) + sum(v[0] for v in self.prev[0].values())
        ga = sum(v[1] for v in self.G.values()) + sum(v[1] for v in self.prev[0].values())
        return ga / xg if xg else 1.0

    def goalie_hist(self, name):
        n = m.norm_name(name)
        cur = self.G.get(n, [0.0, 0])
        p1 = self.prev[0].get(n, [0.0, 0])
        p2 = self.prev[1].get(n, [0.0, 0])
        return (cur[0], cur[1], p1[0], p1[1], p2[0], p2[1]) if n else None

    def snapshot(self, home, away, b2b_h, b2b_a, g_home, g_away):
        f = m.snapshot(self.T, self.L, self.prior, home, away, b2b_h, b2b_a)
        px1, pxf = self.prior_x
        mm = m.LEAGUE_PRIOR_GAMES
        nx = self.L["nx"]
        def blend(total, prior_val):
            if prior_val:
                return (total / 2 + mm * prior_val) / (nx + mm)
            return total / 2 / nx if nx else None
        f["Lx1"], f["Lxf"] = blend(self.L["x1"], px1), blend(self.L["xf"], pxf)
        for side, t in (("h", home), ("a", away)):
            f[side].update({k: v for k, v in self.T.get(t, empty_team()).items() if k.startswith("x")})
        f["gh"] = self.goalie_hist(g_home)
        f["ga_"] = self.goalie_hist(g_away)
        f["Lgr"] = self.league_goalie_rate()
        return f

    def add_day(self, rows, shots, goalie_by_game):
        T2, L2 = m.season_totals(rows)
        for t, s in T2.items():
            d = self.T.setdefault(t, empty_team())
            for k in s:
                d[k] += s[k]
        for k in ("n", "h1", "a1", "full"):
            self.L[k] += L2[k]
        for r in rows:
            s = shots.get(r["game_id"])
            if s:
                self.L["nx"] += 1
                self.L["x1"] += s["h_xg1"] + s["a_xg1"]
                self.L["xf"] += s["h_xgf"] + s["a_xgf"]
                for t, x1f, x1a, xff, xfa in ((r["home"], s["h_xg1"], s["a_xg1"], s["h_xgf"], s["a_xgf"]),
                                              (r["away"], s["a_xg1"], s["h_xg1"], s["a_xgf"], s["h_xgf"])):
                    d = self.T.setdefault(t, empty_team())
                    d["xgp"] += 1
                    d["x1f"] += x1f
                    d["x1a"] += x1a
                    d["xff"] += xff
                    d["xfa"] += xfa
            for name, xg, ga in goalie_by_game.get(r["game_id"], []):
                g = self.G.setdefault(name, [0.0, 0])
                g[0] += xg
                g[1] += ga
            self.last[r["home"]] = self.last[r["away"]] = r["date_et"]


def season_goalies(rows, goalie_by_game):
    out = {}
    for r in rows:
        for name, xg, ga in goalie_by_game.get(r["game_id"], []):
            g = out.setdefault(name, [0.0, 0])
            g[0] += xg
            g[1] += ga
    return out


def goalie_factor(hist, Lgr, P):
    if hist is None or P.get("gK") is None:
        return 1.0
    c0x, c0g, p1x, p1g, p2x, p2g = hist
    gc = P["gc"]
    xg = c0x + gc * p1x + gc * gc * p2x
    ga = c0g + gc * p1g + gc * gc * p2g
    K = P["gK"]
    r = (ga + K * Lgr) / (xg + K) / Lgr
    return min(max(r, CAP[0]), CAP[1])


def lam(f, P, with_goalies=True):
    k, wf, wx1, wxf = P["k"], P["wf"], P["wx1"], P["wxf"]
    L1 = (f["Lh"] + f["La"]) / 2
    st = {}
    for side in ("h", "a"):
        s = f[side]
        a1 = m.ratio(s["gf1"], s["gp"], L1, k, 1, 0)
        d1 = m.ratio(s["ga1"], s["gp"], L1, k, 1, 0)
        af = m.ratio(s["gff"], s["gp"], f["Lf"], k, 1, 0)
        df = m.ratio(s["gaf"], s["gp"], f["Lf"], k, 1, 0)
        if f.get("Lx1") and f.get("Lxf"):
            xgp = s.get("xgp", 0)
            a1 = (1 - wx1) * a1 + wx1 * m.ratio(s.get("x1f", 0), xgp, f["Lx1"], k, 1, 0)
            d1 = (1 - wx1) * d1 + wx1 * m.ratio(s.get("x1a", 0), xgp, f["Lx1"], k, 1, 0)
            af = (1 - wxf) * af + wxf * m.ratio(s.get("xff", 0), xgp, f["Lxf"], k, 1, 0)
            df = (1 - wxf) * df + wxf * m.ratio(s.get("xfa", 0), xgp, f["Lxf"], k, 1, 0)
        st[side] = ((1 - wf) * a1 + wf * af, (1 - wf) * d1 + wf * df)
    lh = f["Lh"] * st["h"][0] * st["a"][1]
    la = f["La"] * st["a"][0] * st["h"][1]
    if f["b2b_h"]:
        lh *= P["b2b_score"]
        la *= P["b2b_concede"]
    if f["b2b_a"]:
        la *= P["b2b_score"]
        lh *= P["b2b_concede"]
    gfh = gfa = 1.0
    if with_goalies:
        gfh = goalie_factor(f.get("gh"), f["Lgr"], P)       # home goalie lowers away scoring
        gfa = goalie_factor(f.get("ga_"), f["Lgr"], P)
    return lh * gfa, la * gfh, gfh, gfa


def build_snapshots(rows, shots, goalie_by_game):
    by = {}
    for r in rows:
        by.setdefault(int(r["season"]), []).append(r)
    gseason = {y: season_goalies(by[y], goalie_by_game) for y in by}
    out = []
    for y in sorted(by):
        st = SeasonState(by.get(y - 1, []), shots, [gseason.get(y - 1, {}), gseason.get(y - 2, {})])
        sr = by[y]
        i = 0
        while i < len(sr):
            day = sr[i]["date_et"]
            todays = []
            while i < len(sr) and sr[i]["date_et"] == day:
                todays.append(sr[i])
                i += 1
            dprev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
            for r in todays:
                s = shots.get(r["game_id"], {})
                f = st.snapshot(r["home"], r["away"], st.last.get(r["home"]) == dprev, st.last.get(r["away"]) == dprev,
                                s.get("h_start", ""), s.get("a_start", ""))
                out.append((y, r, f, bool(s)))
            st.add_day(todays, shots, goalie_by_game)
    return out


def _combos(grid):
    keys = list(grid)

    def rec(i, cur):
        if i == len(keys):
            yield dict(cur)
            return
        for v in grid[keys[i]]:
            cur[keys[i]] = v
            yield from rec(i + 1, cur)
    yield from rec(0, {})


def fit(rows, P1):
    """Fit v2 and compare with v1 on the test season. Returns a dict for nhl_1p_params.json, or None."""
    shots, gbg = load()
    if not shots:
        return None
    snaps = build_snapshots(rows, shots, gbg)
    fit_s = [(r, f) for y, r, f, ok in snaps if y == m.FIT_SEASON and ok]
    test_all = [(r, f) for y, r, f, ok in snaps if y == m.TEST_SEASON]
    test_s = [(r, f, ok) for y, r, f, ok in snaps if y == m.TEST_SEASON]
    cover_fit = len(fit_s) / max(1, sum(1 for y, *_ in snaps if y == m.FIT_SEASON))
    cover_test = sum(1 for *_, ok in test_s if ok) / max(1, len(test_s))
    if len(fit_s) < 300 or cover_test < 0.9:
        print(f"v2: not enough shot data (fit games {len(fit_s)}, test coverage {cover_test:.0%})")
        return {"status": "not enough shot data", "fit_games": len(fit_s), "test_coverage": cover_test}

    def act(r):
        return int(r["away_1p"]) + int(r["home_1p"])

    base = {"b2b_score": P1["b2b_score"], "b2b_concede": P1["b2b_concede"], "gK": None, "gc": 0}
    best = None
    for c in _combos(TEAM_GRID):
        P = dict(base, **c)
        nll = sum(m.poisson_nll(max(sum(lam(f, P, False)[:2]), .05), act(r)) for r, f in fit_s)
        if best is None or nll < best[0]:
            best = (nll, P)
    Pt = best[1]
    bestg = (best[0], dict(Pt))
    for c in _combos(GOALIE_GRID):
        P = dict(Pt, **c)
        nll = sum(m.poisson_nll(max(sum(lam(f, P)[:2]), .05), act(r)) for r, f in fit_s)
        if nll < bestg[0]:
            bestg = (nll, P)
    P2 = bestg[1]

    def ev(fn):
        return m.metrics([(fn(f), act(r)) for r, f in test_all])

    res = {"status": "fitted", "params": P2, "fit_coverage": cover_fit, "test_coverage": cover_test,
           "test": {"v2": ev(lambda f: sum(lam(f, P2)[:2])),
                    "v2_team_only": ev(lambda f: sum(lam(f, dict(P2, gK=None))[:2])),
                    "v1": ev(lambda f: sum(m.team_lambda(f, P1))),
                    "baseline": ev(m.baseline_lam)},
           "fit": {"v2": m.metrics([(sum(lam(f, P2)[:2]), act(r)) for r, f in fit_s]),
                   "v1": m.metrics([(sum(m.team_lambda(f, P1)), act(r)) for r, f in fit_s])}}
    res["test_calibration"] = m.calibration([(m.pois_over(sum(lam(f, P2)[:2]))[1], 1 if act(r) >= 2 else 0)
                                             for r, f in test_all])
    v1l, v2l, v2t = (res["test"][k]["logloss"] for k in ("v1", "v2", "v2_team_only"))
    if min(v2l, v2t) < v1l:
        res["live"] = "v2"
        if v2t < v2l and P2.get("gK") is not None:        # goalie history hurt on the test season: switch it off
            res["goalies_dropped"] = True
            res["params"] = dict(P2, gK=None)
    else:
        res["live"] = "v1"
    print(f"v2 params {res['params']}; test logloss v2 {v2l:.5f} / team-only {v2t:.5f} vs v1 {v1l:.5f} "
          f"-> live: {res['live']}")
    return res


class Live:
    """Current-season state for pricing today's games with v2."""

    def __init__(self, games, today, season):
        shots, gbg = load()
        self.ok = bool(shots)
        rows = m.finals(games)
        by = {}
        for r in rows:
            by.setdefault(int(r["season"]), []).append(r)
        prev = [season_goalies(by.get(season - 1, []), gbg), season_goalies(by.get(season - 2, []), gbg)]
        self.st = SeasonState(by.get(season - 1, []), shots, prev)
        cur = [r for r in by.get(season, []) if r["date_et"] < today.isoformat()]
        self.st.add_day(cur, shots, gbg)
        self.shot_games = sum(1 for r in cur if r["game_id"] in shots)
        self.cur_games = len(cur)

    def price(self, home, away, b2b_h, b2b_a, g_home, g_away, P):
        f = self.st.snapshot(home, away, b2b_h, b2b_a, g_home, g_away)
        lh, la, gfh, gfa = lam(f, P)
        known = {"home": f["gh"] is not None and sum(f["gh"][::2]) > 0,
                 "away": f["ga_"] is not None and sum(f["ga_"][::2]) > 0}
        return lh + la, {"home": gfh, "away": gfa}, known
