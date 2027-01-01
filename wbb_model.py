"""Our women's college basketball model. Same method as the men's (ncaab_model.py), with its own settings.

Settings were chosen on 2023-24 and 2024-25 only (no betting lines were used), frozen 2025-style on 2026-12-25, then graded
against DraftKings lines on 1,180 games from 2025-26 and 2026-27. Those games are in wbb_history.csv.
Box scores: the sportsdataverse archive of ESPN data, downloaded each run and not saved here.
"""
import io
import json
import os

import numpy as np
import requests

from ncaab_model import Model, day_no

BASE = "wbb_base.json"
SRC = ("https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
       "espn_womens_college_basketball_{0}/{1}_{2}.parquet")
UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}


class Women(Model):
    def _ratings(self, D):
        if D not in self.cache:
            g, b, s = self.g, self.b, self.b["settings"]
            k = int(np.searchsorted(g["day"], D))
            m, t = g["hs"] - g["as"], g["hs"] + g["as"]
            mc = np.sign(m) * np.where(abs(m) > s["cap"], s["cap"] + (abs(m) - s["cap"]) * s["tail"], abs(m))
            arr, adj = (lambda a, x: np.array(b[a][x])), self._roster(D)
            self.cache = {D: (
                self._simple(k, D, mc[:k], -1., s["ls"], None, s["ps"] * arr("sm", "prior") + adj, b["sm"]["mu"]),
                self._simple(k, D, t[:k], 1., s["lt"], s["hlt"], s["pt"] * arr("st", "prior"), b["st"]["mu"]),
                self._eff(k, D, "1", s["le"], None, s["pe"] * arr("margin", "O") + adj / 2, s["pe"] * arr("margin", "D") + adj / 2, b["margin"]["mu"]),
                self._pace(k, D, .6 * arr("margin", "T"), b["margin"]["pm"], s["lp"]),
                self._eff(k, D, "2", s["le2"], s["hle2"], s["pe2"] * arr("total", "O"), s["pe2"] * arr("total", "D"), b["total"]["mu"]))}
        return self.cache[D]

    def _roster(self, D):
        n, prev = self.n, np.array(self.b["margin"]["net"])
        q = self.pday < D
        w, t, kn = self.pmin[q], self.pteam[q], self.pknown[q]
        tot = np.bincount(t, w, n)
        T = np.maximum(tot, 1)
        known = 5 * np.bincount(t, w * self.pval[q], n) / T
        new, stay = np.bincount(t, w * ~kn, n) / T, np.bincount(t, w * self.pstay[q], n) / T
        X = np.c_[np.ones(n), prev, known, new, new * prev, stay * prev]
        adj = np.where(tot > 0, tot / (tot + 200.) * (X @ np.array(self.b["roster_fit"]) - self.b["settings"]["pe"] * prev), 0)
        return adj - adj.mean()

    def project(self, away, home, day, neutral):
        """(home margin = away team's spread, total, points we took off for players who sat out the last game: away, home)"""
        a, h, n, D, N = self.ix[away], self.ix[home], self.n, day_no(day), 0.0 if neutral else 1.0
        sm, st, e1, p1, e2 = self._ratings(D)

        def poss(e, p):
            pc, hc = p[n] + p[a] + p[h], e[2 * n + 1] * N / 2
            return pc, e[2 * n] + hc + e[h] - e[n + a], e[2 * n] - hc + e[a] - e[n + h]
        pc, eh, ea = poss(e1, p1)
        m2 = pc * (eh - ea) / 100
        pc, eh, ea = poss(e2, p1)
        xa, xh = self._absent(a, D), self._absent(h, D)
        F, Q, c = self.b["blend_margin"], self.b["blend_total"], self.b["center"]
        margin = F[0] * (sm[n] * N + sm[h] - sm[a]) + F[1] * m2 + F[2] * (xa - xh)
        total = c + Q[0] * (st[n] + st[h] + st[a] - c) + Q[1] * (pc * (eh + ea) / 100 - c) + Q[2]
        return float(margin), float(total), F[2] * xa, F[2] * xh


def table(kind, name, season):
    import pandas as pd
    r = requests.get(SRC.format(kind, name, season), headers=UA, timeout=120)
    r.raise_for_status()
    return pd.read_parquet(io.BytesIO(r.content)).drop_duplicates()


def load(base, extra=()):
    """The season so far. extra: finished games from ESPN's scoreboard that the archive doesn't have yet (score only)."""
    y = base["season"]
    s, t, p = table("schedules", "wbb_schedule", y), table("team_boxscores", "team_box", y), table("player_boxscores", "player_box", y)
    z = lambda v: 0.0 if v is None or v != v else float(v)
    G, per = [], {}
    for r in s[s.status_type_completed == True].drop_duplicates("game_id").to_dict("records"):      # noqa: E712
        a, h = z(r["away_score"]), z(r["home_score"])
        if a + h < 50:
            continue
        e = str(int(r["game_id"]))
        per[e] = max(2, int(r["status_period"] or 4) - 2)
        G.append(dict(event_id=e, season=str(y), date_et=str(r["game_date"])[:10], away_id=str(int(r["away_id"])), home_id=str(int(r["home_id"])),
                      away_score=a, home_score=h, neutral="1" if r["neutral_site"] else "0"))
    late = [dict(g, season=str(y)) for g in extra if g["event_id"] not in per]
    T, B = [], []
    for r in t.to_dict("records"):
        e = str(int(r["game_id"]))
        if e in per:
            T.append(dict(event_id=e, team_id=str(int(r["team_id"])), periods=per[e], pts=z(r["team_score"]), fga=z(r["field_goals_attempted"]),
                          tpm=z(r["three_point_field_goals_made"]), tpa=z(r["three_point_field_goals_attempted"]), ftm=z(r["free_throws_made"]),
                          fta=z(r["free_throws_attempted"]), oreb=z(r["offensive_rebounds"]), to=z(r["turnovers"]), team_to=z(r["total_turnovers"])))
    have = set(base["teams"])
    for r in p.to_dict("records"):
        e, m = str(int(r["game_id"])), z(r["minutes"])
        if e in per and m > 0 and r["athlete_id"] == r["athlete_id"] and str(int(r["team_id"])) in have:
            B.append(dict(event_id=e, team_id=str(int(r["team_id"])), pid=str(int(r["athlete_id"])), min=m, pts=z(r["points"]), fga=z(r["field_goals_attempted"]),
                          fta=z(r["free_throws_attempted"]), ast=z(r["assists"]), oreb=z(r["offensive_rebounds"]), dreb=z(r["defensive_rebounds"]),
                          stl=z(r["steals"]), blk=z(r["blocks"]), to=z(r["turnovers"]), pf=z(r["fouls"])))
    M = Women(base, G + late, T, B)
    M.played = G + late                                          # every finished game, for records and recent form
    return M, len(G), len(late), max(g["date_et"] for g in G)


def settings():
    return json.load(open(BASE, encoding="utf-8")) if os.path.exists(BASE) else None
