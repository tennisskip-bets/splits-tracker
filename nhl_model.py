"""NHL game model: projected goals for each team -> moneyline, puck line and total probabilities.

Ratings come from regulation goals and MoneyPuck expected goals (nhl_1p_games.csv and nhl_1p_shots.csv, both kept up to
date by the NHL first-period job). Fitted on 2024-25, tested on 2025-26 (games the fit never saw; every game only uses
results from earlier dates), then frozen in nhl_model_params.json.

  team attack / defence = shrunk blend of regulation goals and xG (for / against), with optional carry-over of last season
  projected regulation goals: home = league home rate x home attack x away defence (x back-to-back factors), same for away
  score grid: two Poisson distributions, ties nudged up (rho), and a share of one-goal leads turned into two-goal wins
              (empty net, e)
  tied after regulation -> overtime / shootout: 60% "next goal wins" (by each side's scoring rate), 40% coin flip
  final total counts the overtime or shootout winner as one goal, as books grade it
"""
import json
import math
import os
from collections import deque
from datetime import date, datetime, timedelta

import nhl_1p as m

PARAMS = "nhl_model_params.json"
FIT_SEASON, TEST_SEASON = 2024, 2025
LEAGUE_PRIOR_GAMES = 100
MAXG = 12
GRID = {"k": [10, 20, 35, 50, 80], "wx": [0, 0.25, 0.5, 0.75, 1.0], "c": [0, 0.33, 0.67],
        "b2b_s": [0.92, 0.96, 1.0], "b2b_c": [1.0, 1.04, 1.08]}
# Goalie ratings tested 2026-12-25 (this season, multi-season, backup flag): no reliable gain on 2025-26 or 2026-27, so
# they stay out of the price. The plumbing stays so starters can be shown and re-tested later.
GOALIE_K = [None]
# Recent form, added 2026-12-29: each team's share of the expected goals in its last FORM_N games (last season's count early on).
# The home side's share minus the away side's moves the two scoring rates apart, total unchanged. Size fitted on 2024-25 and
# 2025-26, then checked on 2026-27. Also tried that day and left out, no reliable gain: missing skaters, rest, busy weeks, travel.
FORM_N, FORM_MIN, FORM_W = 10, 5, 1.0
SHAPE = {"rho": [0, 0.05, 0.1, 0.15, 0.2], "e": [0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3]}


def finals():
    rows = [r for r in m.finals(m.load_games()) if r.get("home_reg") not in (None, "")]
    return rows


def load_xg():
    out = {}
    for r in m.read_csv("nhl_1p_shots.csv"):
        try:
            out[r["game_id"]] = (float(r["h_xgf"]), float(r["a_xgf"]))
        except (KeyError, ValueError):
            continue
    return out


def load_goalies():
    """({game_id: [(goalie key, xg faced, goals allowed)]}, {game_id: (home starter, away starter)}) from the shot data."""
    gg, st = {}, {}
    for r in m.read_csv("nhl_1p_goalie_games.csv"):
        try:
            gg.setdefault(r["game_id"], []).append((m.norm_name(r["goalie"]), float(r["xg"]), int(float(r["ga"]))))
        except (KeyError, ValueError):
            continue
    for r in m.read_csv("nhl_1p_shots.csv"):
        st[r["game_id"]] = (m.norm_name(r.get("h_start", "")), m.norm_name(r.get("a_start", "")))
    return gg, st


def blank():
    return {"gp": 0, "gf": 0, "ga": 0, "xgp": 0, "xf": 0.0, "xa": 0.0}


class Season:
    def __init__(self, prev_rows, xg, goalies=None):
        self.xg = xg
        self.gg = (goalies or ({}, {}))[0]
        self.T, self.L = {}, {"n": 0, "h": 0, "a": 0, "nx": 0, "x": 0.0}
        self.G = {}                  # goalie key -> [xg faced, goals allowed, starts] this season
        self.team_starts = {}        # team -> {goalie key: starts}
        self.starters = (goalies or ({}, {}))[1]
        self.last = {}
        self.form = {}              # team -> last FORM_N (xG for, xG against)
        self.prior = None
        self.Lg = 1.0                # league goals allowed per xG faced, last season
        if prev_rows:
            P = Season(None, xg, goalies)
            P.add(prev_rows)
            gx = sum(v[0] for v in P.G.values())
            if gx:
                self.Lg = sum(v[1] for v in P.G.values()) / gx
            self.form = {t: deque(q, maxlen=FORM_N) for t, q in P.form.items()}
            n = P.L["n"]
            Lh, La = P.L["h"] / n, P.L["a"] / n
            L1, Lx = (Lh + La) / 2, (P.L["x"] / P.L["nx"] / 2 if P.L["nx"] else None)
            teams = {}
            for t, s in P.T.items():
                d = {"a": s["gf"] / s["gp"] / L1, "d": s["ga"] / s["gp"] / L1}
                if Lx and s["xgp"]:
                    d.update(xa=s["xf"] / s["xgp"] / Lx, xd=s["xa"] / s["xgp"] / Lx)
                teams[t] = d
            self.prior = {"Lh": Lh, "La": La, "Lx": Lx, "teams": teams}

    def add(self, rows):
        for r in rows:
            h, a = int(r["home_reg"]), int(r["away_reg"])
            x = self.xg.get(r["game_id"])
            for t, gf, ga, xf, xa in ((r["home"], h, a, x and x[0], x and x[1]), (r["away"], a, h, x and x[1], x and x[0])):
                s = self.T.setdefault(t, blank())
                s["gp"] += 1
                s["gf"] += gf
                s["ga"] += ga
                if x:
                    s["xgp"] += 1
                    s["xf"] += xf
                    s["xa"] += xa
                    self.form.setdefault(t, deque(maxlen=FORM_N)).append((xf, xa))
            self.L["n"] += 1
            self.L["h"] += h
            self.L["a"] += a
            if x:
                self.L["nx"] += 1
                self.L["x"] += x[0] + x[1]
            self.last[r["home"]] = self.last[r["away"]] = r["date_et"]
            for gk, x, ga in self.gg.get(r["game_id"], []):
                v = self.G.setdefault(gk, [0.0, 0, 0])
                v[0] += x
                v[1] += ga
            hs, as_ = self.starters.get(r["game_id"], ("", ""))
            for t, gk in ((r["home"], hs), (r["away"], as_)):
                if gk:
                    self.G.setdefault(gk, [0.0, 0, 0])[2] += 1
                    d = self.team_starts.setdefault(t, {})
                    d[gk] = d.get(gk, 0) + 1

    def usual_starter(self, team):
        d = self.team_starts.get(team) or {}
        return max(d, key=d.get) if d else ""

    def share(self, t):
        q = self.form.get(t) or ()
        x = sum(a + b for a, b in q)
        return sum(a for a, _ in q) / x if len(q) >= FORM_MIN and x else None

    def snap(self, home, away, b2b_h, b2b_a, g_home=None, g_away=None):
        p = self.prior or {"Lh": 1.55, "La": 1.4, "Lx": 1.5, "teams": {}}
        mm, n = LEAGUE_PRIOR_GAMES, self.L["n"]
        f = {"Lh": (self.L["h"] + mm * p["Lh"]) / (n + mm), "La": (self.L["a"] + mm * p["La"]) / (n + mm),
             "b2b_h": b2b_h, "b2b_a": b2b_a}
        nx = self.L["nx"]
        f["Lx"] = ((self.L["x"] / 2 + mm * p["Lx"]) / (nx + mm)) if p.get("Lx") else (self.L["x"] / 2 / nx if nx else None)
        for side, t in (("h", home), ("a", away)):
            f[side] = dict(self.T.get(t, blank()), pr=p["teams"].get(t, {}))
        h, a = self.share(home), self.share(away)
        f["form"] = 0.0 if None in (h, a) else h - a
        f["Lg"] = self.Lg
        for side, gk in (("gh", g_home), ("ga", g_away)):
            v = self.G.get(gk or "")
            f[side] = (v[0], v[1]) if v else (0.0, 0)
        return f


def ratio(x, gp, base, k, prior, c):
    pr = 1 + c * ((prior if prior is not None else 1) - 1)
    return (x + k * base * pr) / (gp + k) / base


def lambdas(f, P):
    k, wx, c = P["k"], P["wx"], P["c"]
    L1 = (f["Lh"] + f["La"]) / 2
    st = {}
    for side in ("h", "a"):
        s, pr = f[side], f[side]["pr"]
        at = ratio(s["gf"], s["gp"], L1, k, pr.get("a"), c)
        de = ratio(s["ga"], s["gp"], L1, k, pr.get("d"), c)
        if f.get("Lx") and wx:
            at = (1 - wx) * at + wx * ratio(s["xf"], s["xgp"], f["Lx"], k, pr.get("xa"), c)
            de = (1 - wx) * de + wx * ratio(s["xa"], s["xgp"], f["Lx"], k, pr.get("xd"), c)
        st[side] = (at, de)
    lh = f["Lh"] * st["h"][0] * st["a"][1]
    la = f["La"] * st["a"][0] * st["h"][1]
    if f["b2b_h"]:
        lh *= P["b2b_s"]
        la *= P["b2b_c"]
    if f["b2b_a"]:
        la *= P["b2b_s"]
        lh *= P["b2b_c"]
    w = P.get("form", FORM_W) * f.get("form", 0.0) / 2
    lh, la = lh * math.exp(w), la * math.exp(-w)
    if P.get("gK") and "gh" in f:
        lh *= goalie_factor(f["ga"], f["Lg"], P["gK"])         # the away goalie faces the home team
        la *= goalie_factor(f["gh"], f["Lg"], P["gK"])
    return lh, la


GOALIE_CAP = (0.7, 1.3)


def goalie_factor(hist, Lg, K):
    """Goals allowed per expected goal this season, shrunk toward the league rate by K expected goals, relative to it."""
    xg, ga = hist
    r = (ga + K * Lg) / (xg + K) / Lg
    return min(max(r, GOALIE_CAP[0]), GOALIE_CAP[1])


def _pois(lam):
    out, t = [], math.exp(-lam)
    for i in range(MAXG + 1):
        out.append(t)
        t *= lam / (i + 1)
    return out


def grid(lh, la, rho, e):
    """Probability of each regulation score (home, away) after the tie and empty-net adjustments."""
    ph, pa = _pois(lh), _pois(la)
    M = [[ph[i] * pa[j] * (1 + rho if i == j else 1) for j in range(MAXG + 1)] for i in range(MAXG + 1)]
    tot = sum(map(sum, M))
    M = [[v / tot for v in row] for row in M]
    if e:
        N = [row[:] for row in M]
        for i in range(MAXG):
            for j in range(MAXG):
                if i - j == 1:
                    N[i][j] -= e * M[i][j]
                    N[i + 1][j] += e * M[i][j]
                elif j - i == 1:
                    N[i][j] -= e * M[i][j]
                    N[i][j + 1] += e * M[i][j]
        M = N
    return M


def probs(lh, la, rho, e):
    M = grid(lh, la, rho, e)
    hw = sum(M[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i > j)
    tie = sum(M[i][i] for i in range(MAXG + 1))
    p_ot = 0.6 * lh / (lh + la) + 0.4 * 0.5
    out = {"lh": lh, "la": la, "p_home": hw + tie * p_ot, "p_tie": tie,
           "p_home_m15": sum(M[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if i - j >= 2),
           "p_away_m15": sum(M[i][j] for i in range(MAXG + 1) for j in range(MAXG + 1) if j - i >= 2),
           "exp_total": sum(M[i][j] * (i + j + (1 if i == j else 0)) for i in range(MAXG + 1) for j in range(MAXG + 1))}
    out["p_away"] = 1 - out["p_home"]
    out["_M"] = M
    return out


def p_over(pr, line):
    """(P over, P under), pushes removed, for a full-game total line."""
    M = pr["_M"]
    over = under = 0.0
    for i in range(MAXG + 1):
        for j in range(MAXG + 1):
            t = i + j + (1 if i == j else 0)
            if t > line:
                over += M[i][j]
            elif t < line:
                under += M[i][j]
    s = over + under
    return (over / s, under / s) if s else (0.5, 0.5)


# ---------------------------------------------------------------- fitting
def snapshots(rows, xg, goalies=None):
    goalies = goalies or load_goalies()
    by = {}
    for r in rows:
        by.setdefault(int(r["season"]), []).append(r)
    out = []
    for y in sorted(by):
        S = Season(by.get(y - 1), xg, goalies)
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
                hs, as_ = goalies[1].get(r["game_id"], ("", ""))
                out.append((y, r, S.snap(r["home"], r["away"], S.last.get(r["home"]) == dprev, S.last.get(r["away"]) == dprev, hs, as_)))
            S.add(todays)
    return out


def _combos(g):
    keys = list(g)

    def rec(i, cur):
        if i == len(keys):
            yield dict(cur)
            return
        for v in g[keys[i]]:
            cur[keys[i]] = v
            yield from rec(i + 1, cur)
    yield from rec(0, {})


def _ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def outcomes(r):
    hf, af, hr, ar = int(r["home_final"]), int(r["away_final"]), int(r["home_reg"]), int(r["away_reg"])
    return {"home_win": int(hf > af), "home_m15": int(hf - af >= 2), "away_m15": int(af - hf >= 2), "total": hf + af,
            "tie": int(hr == ar)}


def evaluate(S, fn):
    """Log loss and Brier on the outcomes books price, plus calibration for the moneyline."""
    acc = {k: [0.0, 0.0, 0] for k in ("ml", "pl_home", "pl_away", "o55", "o65", "tie")}
    cal = []
    for r, f in S:
        o = outcomes(r)
        pr = fn(f)
        for key, p, y in (("ml", pr["p_home"], o["home_win"]), ("pl_home", pr["p_home_m15"], o["home_m15"]),
                          ("pl_away", pr["p_away_m15"], o["away_m15"]), ("o55", p_over(pr, 5.5)[0], int(o["total"] > 5.5)),
                          ("o65", p_over(pr, 6.5)[0], int(o["total"] > 6.5)), ("tie", pr["p_tie"], o["tie"])):
            a = acc[key]
            a[0] += _ll(p, y)
            a[1] += (p - y) ** 2
            a[2] += 1
        cal.append((pr["p_home"], o["home_win"]))
    res = {k: {"logloss": v[0] / v[2], "brier": v[1] / v[2], "n": v[2]} for k, v in acc.items() if v[2]}
    edges = [0, .35, .45, .55, .65, 1.01]
    res["ml_calibration"] = [{"lo": lo, "hi": min(hi, 1), "n": len(s), "pred": sum(p for p, _ in s) / len(s),
                              "obs": sum(y for _, y in s) / len(s)}
                             for lo, hi in zip(edges, edges[1:]) for s in [[(p, y) for p, y in cal if lo <= p < hi]] if s]
    return res


def baseline(f):
    return probs(f["Lh"], f["La"], 0, 0)


def fit(verbose=True):
    rows = finals()
    xg = load_xg()
    snaps = snapshots(rows, xg)
    fs = [(r, f) for y, r, f in snaps if y == FIT_SEASON]
    ts = [(r, f) for y, r, f in snaps if y == TEST_SEASON]
    if len(fs) < 500 or len(ts) < 500:
        print(f"nhl_model: not enough history yet ({len(fs)} fit / {len(ts)} test games with regulation scores)")
        return None
    goals = [(int(r["home_reg"]), int(r["away_reg"])) for r, _ in fs]
    best = None
    for c in _combos(GRID):
        nll = 0.0
        for (r, f), (h, a) in zip(fs, goals):
            lh, la = lambdas(f, c)
            nll += m.poisson_nll(max(lh, .05), h) + m.poisson_nll(max(la, .05), a)
        if best is None or nll < best[0]:
            best = (nll, c)
    P = best[1]
    bg = None
    for K in GOALIE_K:
        c = dict(P, gK=K)
        nll = 0.0
        for (r, f), (h, a) in zip(fs, goals):
            lh, la = lambdas(f, c)
            nll += m.poisson_nll(max(lh, .05), h) + m.poisson_nll(max(la, .05), a)
        if bg is None or nll < bg[0]:
            bg = (nll, K)
    P["gK"] = bg[1]
    lam_fit = [lambdas(f, P) for _, f in fs]
    bs = None
    for c in _combos(SHAPE):
        tot = 0.0
        for (r, f), (lh, la) in zip(fs, lam_fit):
            o = outcomes(r)
            pr = probs(lh, la, c["rho"], c["e"])
            tot += _ll(pr["p_home_m15"], o["home_m15"]) + _ll(pr["p_away_m15"], o["away_m15"]) + _ll(pr["p_tie"], o["tie"])
        if bs is None or tot < bs[0]:
            bs = (tot, c)
    P.update(bs[1])
    P["form"] = FORM_W
    return report(P, fs, ts, verbose=verbose)


def report(P, fs, ts, old=None, verbose=True):
    """Score settings P on the fit and test seasons and save them."""
    fn = lambda f: probs(*lambdas(f, P), P["rho"], P["e"])
    res = {"params": P, "fitted_on": f"{FIT_SEASON}-{str(FIT_SEASON + 1)[2:]}", "tested_on": f"{TEST_SEASON}-{str(TEST_SEASON + 1)[2:]}",
           "fitted_at": (old or {}).get("fitted_at") or m.fmt_et(datetime.now(m.ET)), "games": {"fit": len(fs), "test": len(ts)},
           "test": {"model": evaluate(ts, fn), "baseline": evaluate(ts, baseline),
                    "model_no_goalies": evaluate(ts, lambda f: probs(*lambdas(f, dict(P, gK=None)), P["rho"], P["e"]))},
           "fit": {"model": evaluate(fs, fn), "baseline": evaluate(fs, baseline)}}
    # how often things happen, for the page
    tr = [outcomes(r) for r, _ in ts]
    res["test_rates"] = {"home_win": sum(o["home_win"] for o in tr) / len(tr), "tie": sum(o["tie"] for o in tr) / len(tr),
                         "home_m15": sum(o["home_m15"] for o in tr) / len(tr), "away_m15": sum(o["away_m15"] for o in tr) / len(tr),
                         "avg_total": sum(o["total"] for o in tr) / len(tr)}
    with open(PARAMS, "w") as fh:
        json.dump(res, fh, indent=1)
    if verbose:
        tm, tb = res["test"]["model"], res["test"]["baseline"]
        print("nhl_model params", P)
        for k in ("ml", "pl_home", "pl_away", "o55", "o65"):
            print(f"  test {k}: logloss {tm[k]['logloss']:.4f} vs baseline {tb[k]['logloss']:.4f}")
    return res


def params():
    if os.path.exists(PARAMS):
        try:
            P = json.load(open(PARAMS))
            if "params" in P and P["params"].get("form") == FORM_W:
                return P
            if "params" in P:                                 # same settings with recent form added: only the scores need redoing
                S = snapshots(finals(), load_xg())
                fs, ts = ([(r, f) for y, r, f in S if y == z] for z in (FIT_SEASON, TEST_SEASON))
                return report(dict(P["params"], form=FORM_W), fs, ts, P) if fs and ts else P
        except ValueError:
            pass
    return fit()


class Live:
    """This season's ratings as of today, for pricing games that have not started."""

    def __init__(self, today, season=None):
        season = season or m.current_season(today)
        rows = finals()
        self.xg = load_xg()
        prev = [r for r in rows if int(r["season"]) == season - 1]
        cur = [r for r in rows if int(r["season"]) == season and r["date_et"] < today.isoformat()]
        self.S = Season(prev, self.xg, load_goalies())
        self.S.add(cur)
        self.games = len(cur)
        self.names = {}                                       # goalie key -> name as MoneyPuck writes it
        for r in m.read_csv("nhl_1p_goalie_games.csv"):
            self.names[m.norm_name(r["goalie"])] = r["goalie"]

    def goalie(self, team, name):
        """(goalie key, how we know): the named starter if we have his numbers, else the team's usual starter."""
        k = m.norm_name(name or "")
        if k and k in self.S.G:
            return k, "named"
        if k:                                                 # same last name on this team's list
            last = k.split()[-1]
            hit = [g for g in (self.S.team_starts.get(team) or {}) if g.split() and g.split()[-1] == last]
            if len(hit) == 1:
                return hit[0], "named"
        u = self.S.usual_starter(team)
        return u, ("usual" if not k else "new")

    def price(self, home, away, b2b_h, b2b_a, P, g_home=None, g_away=None):
        """Probabilities, plus each side's goalie (key, how known, factor)."""
        kh, hh = self.goalie(home, g_home)
        ka, ha = self.goalie(away, g_away)
        if hh == "new":
            kh = ""                                           # a goalie with no NHL starts this season counts as average
        if ha == "new":
            ka = ""
        f = self.S.snap(home, away, b2b_h, b2b_a, kh, ka)
        pr = probs(*lambdas(f, P), P["rho"], P["e"])
        K = P.get("gK")
        pr["goalies"] = {"home": (self.names.get(kh, g_home or ""), hh, goalie_factor(f["gh"], f["Lg"], K) if K else 1.0),
                         "away": (self.names.get(ka, g_away or ""), ha, goalie_factor(f["ga"], f["Lg"], K) if K else 1.0)}
        return pr


if __name__ == "__main__":
    fit()
