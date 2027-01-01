"""Team rank, record and recent form for the game cards. Used by v2.py (men's, NBA, NHL) and wbb_tracker.py (women's).

Rank: NHL = share of points won, NBA = win %, both across the whole league. College = our own model's rating of every Division I team.
A team's summary is a dict: r rank, w record, l5, l10, a (on the road), h (at home), c (covered, last 10), o (over, last 10). Form is shown for context and never makes a pick.
"""
import csv
import json
import os


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig", newline=""))) if os.path.exists(p) else []


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def sides(date, away, home, a, h, neutral=False, spread=None, total=None, extra=False):
    """One finished game as two rows: (team, date, won, place, covered, over, lost after regulation). spread = the road team's."""
    m, c, t = a - h, None if spread is None or not a - h + spread else a - h + spread > 0, None if total is None or a + h == total else a + h > total
    return ((away, date, m > 0, "n" if neutral else "a", c, t, extra and m < 0, a + h), (home, date, m < 0, "n" if neutral else "h", None if c is None else not c, t, extra and m > 0, a + h))


def record(L, hockey=False):
    w, x = sum(g[2] for g in L), sum(g[6] for g in L)
    return f"{w}-{len(L) - w - x}-{x}" if hockey else f"{w}-{len(L) - w}"


def yes_no(L, i, least):
    """How many of these games covered (i = 4) or went over (i = 5), or "" when too few of them had a line."""
    y = [g[i] for g in L if g[i] is not None]
    return f"{sum(y)}-{len(y) - sum(y)}" if len(y) >= least else ""


def summary(rows, before=None, hockey=False, least=5):
    """{team: summary without a rank}. before: only games earlier than this date."""
    by, out = {}, {}
    for g in rows:
        if before is None or g[1] < before:
            by.setdefault(g[0], []).append(g)
    for t, L in by.items():
        L.sort(key=lambda g: g[1])
        ten = L[-10:]
        out[t] = dict(avg=round(sum(g[7] for g in ten) / len(ten), 1) if ten else None, w=record(L, hockey), l5=record(L[-5:], hockey), l10=record(ten, hockey), a=record([g for g in L if g[3] == "a"], hockey), h=record([g for g in L if g[3] == "h"], hockey),
                      c=yes_no(ten, 4, least), o=yes_no(ten, 5, least), n=len(L))
    return out


def standings(S, hockey=False):
    """Adds the league place. NHL: share of points won, 2 for a win and 1 for a loss after regulation. NBA: win %."""
    def key(t):
        p = [int(x) for x in S[t]["w"].split("-")]
        return (-(2 * p[0] + (p[2] if hockey else 0)) / (2 * sum(p)), -p[0], str(t))
    for i, t in enumerate(sorted(S, key=key), 1):
        S[t]["r"] = i
    return S


def power(M, day):
    """{ESPN team id: rank} by our college model's own rating: how far it expects each team to beat an average one on a neutral floor."""
    import numpy as np
    from ncaab_model import day_no
    n, r = M.n, M._ratings(day_no(day))
    sm, e, p, b = np.array(r[0]), np.array(r[2]), np.array(r[3]), M.b["blend_margin"]
    x = b[0] * sm[:n] + b[1] * (p[n] + p[:n]) * (e[:n] + e[n:2 * n]) / 100
    name = {i: t for t, i in M.ix.items()}
    return {name[int(i)]: k for k, i in enumerate(np.argsort(-x), 1)}


def nhl(before=None):
    """By team code. Puck line and over records need 10 games with a saved line, so they start during January."""
    L = {r.get("game_id"): r for r in read("nhl_games.csv")}
    G = [r for r in read("nhl_1p_games.csv") if str(r["game_id"])[4:6] == "02" and num(r["away_final"]) is not None and num(r["home_final"]) is not None]
    y = max((r["season"] for r in G), default="")
    rows = []
    for r in G:
        if r["season"] == y and num(r["away_final"]) != num(r["home_final"]):
            x = L.get(r["game_id"], {})
            rows += sides(r["date_et"], r["away"], r["home"], num(r["away_final"]), num(r["home_final"]), False, num(x.get("spread")), num(x.get("total")), r["last_period"] in ("OT", "SO"))
    return standings(summary(rows, before, True, 10), True)


def season_rows(path):
    G = [r for r in read(path) if num(r["away_score"]) is not None and num(r["home_score"]) is not None and num(r["away_score"]) != num(r["home_score"])]
    y = max((int(r["season"]) for r in G), default=0)
    return [s for r in G if int(r["season"]) == y for s in sides(r["date_et"][:10], r["away_id"], r["home_id"], num(r["away_score"]), num(r["home_score"]), r["neutral"] == "1", num(r["spread_away"]), num(r["total"]))]


def nba(before=None):
    """By ESPN team id."""
    return standings(summary(season_rows("nba_season_games.csv"), before))


def men(day, before=None):
    """By ESPN team id, ranked by our model as of day."""
    import ncaab_model as nm
    S = summary(season_rows("season_games.csv"), before)
    b = json.load(open(nm.BASE, encoding="utf-8"))
    M = nm.Model(b, nm.read("season_games.csv"), [r for r in nm.read("ncaab_team_box.csv") if r["season"] == str(b["season"])], nm.read(f"ncaab_box_{b['season']}.csv"))
    R = power(M, day)
    for t, s in S.items():
        s["r"] = R.get(t)
    return S


def women(M, games, lines, today):
    """{"now": {team id: summary}, "before": the same for teams that already played today, without today's game}. lines: {event id: (road spread, total)}."""
    rows, seen = [], set()
    for g in games:
        if g["event_id"] not in seen and g["away_score"] != g["home_score"]:
            seen.add(g["event_id"])
            s, t = lines.get(g["event_id"], (None, None))
            rows += sides(g["date_et"][:10], g["away_id"], g["home_id"], float(g["away_score"]), float(g["home_score"]), str(g["neutral"]) == "1", s, t)
    R, out = power(M, today), {}
    now, was = summary(rows), summary(rows, today)
    for k, S in (("now", now), ("before", {t: was[t] for t in {g[0] for g in rows if g[1] >= today} if t in was})):
        out[k] = {t: dict(s, r=R[t]) for t, s in S.items() if t in R}
    return out
