"""Linemate-style trends from the full-season game log (season_games.csv, written by season.py).

Rules, fixed in advance (change them here only before looking at results):
  markets   win, half (led at halftime), cover (beat the spread), over, under
  contexts  all games (last 5 / 10 / 20), same venue as tonight (home or away; last 5 / 10),
            same role as tonight (favorite or underdog; last 5 / 10), this opponent (every game on file)
  team totals  implied from the closing spread and total: (total - team spread) / 2. 1H = 0.4696 x that (estimated; posted 1H lines are not in the history).
  shown     at least MIN_N games in the window (MIN_N_OPP against one opponent) and a hit rate of 80%+ ("hot"),
            or 20% or less for win and cover ("cold"). Over and under (game totals and team totals) mirror each other, so only 80%+ shows.
            For one market and context only the longest window that qualifies is shown.
Pushes and games with no line are left out of cover / over / under windows.
Each trend type also gets a history: over every past game, how the team did in that same market in its NEXT game
when the trend was on. Records only, no picks.
"""
import csv
import json
import os

MIN_N, MIN_N_OPP = 5, 3
HOT, COLD = 0.8, 0.2
MARKETS = ("win", "half", "cover", "over", "under", "ttover", "ttunder", "h1over", "h1under")
H1_SHARE = 0.4696   # estimated 1H share of a full-game total (measured on 3,976 games); history has no posted 1H team lines
CONTEXTS = (("all", (5, 10, 20)), ("venue", (5, 10)), ("role", (5, 10)), ("opp", (None,)))
STATS_PATH = os.path.join("docs", "trendstats.json")


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load(games_path="season_games.csv", teams_path="season_teams.csv"):
    """-> (hist, names): hist[team_id] = that team's finished games in order; names[team_id] = ESPN location."""
    names = {}
    if os.path.exists(teams_path):
        for r in csv.DictReader(open(teams_path, encoding="utf-8-sig")):
            names[r["id"]] = r["location"]
    rows = []
    if os.path.exists(games_path):
        rows = list(csv.DictReader(open(games_path, encoding="utf-8-sig")))
    rows.sort(key=lambda r: (r["date_et"], r["event_id"]))
    hist = {}
    for r in rows:
        sa, sh = fnum(r["away_score"]), fnum(r["home_score"])
        if sa is None or sh is None:
            continue
        sp, tot = fnum(r.get("spread_away")), fnum(r.get("total"))
        names.setdefault(r["away_id"], r["away"])
        names.setdefault(r["home_id"], r["home"])
        for me, opp, mine, theirs, home, spread in (
                (r["away_id"], r["home_id"], sa, sh, 0, sp),
                (r["home_id"], r["away_id"], sh, sa, 1, None if sp is None else -sp)):
            if r.get("neutral") == "1":
                home = None
            cover = None
            if spread is not None and mine - theirs + spread != 0:
                cover = 1 if mine - theirs + spread > 0 else 0
            h1a, h1h = fnum(r.get("away_h1")), fnum(r.get("home_h1"))
            half = None
            if h1a is not None and h1h is not None and h1a != h1h:
                half = 1 if ((h1a > h1h) == (me == r["away_id"])) else 0
            over = under = None
            if tot is not None and sa + sh != tot:
                over, under = (1, 0) if sa + sh > tot else (0, 1)
            role = None if spread in (None, 0) else ("fav" if spread < 0 else "dog")
            ttover = ttunder = h1over = h1under = None
            h1mine = h1a if me == r["away_id"] else h1h
            if spread is not None and tot is not None:
                imp = (tot - spread) / 2                      # this team's implied total from the spread and total
                if mine != imp:
                    ttover, ttunder = (1, 0) if mine > imp else (0, 1)
                if h1mine is not None and h1mine != imp * H1_SHARE:
                    h1over, h1under = (1, 0) if h1mine > imp * H1_SHARE else (0, 1)
            hist.setdefault(me, []).append({
                "date": r["date_et"], "season": r["season"], "opp": opp, "home": home, "role": role,
                "win": 1 if mine > theirs else 0, "half": half, "cover": cover, "over": over, "under": under,
                "h1f": h1mine,
                "h1a": (h1h if me == r["away_id"] else h1a),
                "h1imp": (imp * H1_SHARE if (spread is not None and tot is not None) else None),
                "h1oimp": ((tot + spread) / 2 * H1_SHARE if (spread is not None and tot is not None) else None),
                "ttover": ttover, "ttunder": ttunder, "h1over": h1over, "h1under": h1under})
    return hist, names


def _pool(past, ctx, tonight):
    if ctx == "all":
        return past
    if ctx == "venue":
        return [g for g in past if tonight["home"] is not None and g["home"] == tonight["home"]]
    if ctx == "role":
        return [g for g in past if tonight["role"] and g["role"] == tonight["role"]]
    return [g for g in past if g["opp"] == tonight["opp"]]          # opp: every season on file


def compute(past, tonight):
    """past: this team's earlier games (oldest first). tonight: {'home','role','opp','season'}.
    -> trends [{market, ctx, window, hits, n, kind, key}]"""
    out = []
    same_season = [g for g in past if g["season"] == tonight["season"]]
    for ctx, windows in CONTEXTS:
        pool = _pool(past if ctx == "opp" else same_season, ctx, tonight)
        for mk in MARKETS:
            games = [g for g in pool if g[mk] is not None]
            best = {}
            for w in windows:
                if w is None:
                    take, need = games, MIN_N_OPP
                else:
                    take, need = games[-w:], max(MIN_N, w)
                n = len(take)
                if n < need:
                    continue
                h = sum(g[mk] for g in take)
                rate = h / n
                kind = "hot" if rate >= HOT else "cold" if (rate <= COLD and mk in ("win", "half", "cover")) else None
                if kind:
                    best[kind] = {"market": mk, "ctx": ctx, "window": w, "hits": h, "n": n, "kind": kind,
                                  "key": f"{mk}|{ctx}|{w or 'all'}|{kind}"}
            out += list(best.values())
    return out


ADJ_N, ADJ_MIN = 10, 6
ADJ_BUCKETS = (("le-3", "-3 or lower", -99, -3), ("-3..-1", "-3 to -1", -3, -1), ("-1..1", "-1 to +1", -1, 1),
               ("1..3", "+1 to +3", 1, 3), ("ge3", "+3 or higher", 3, 99))


def h1_adj(me_past, opp_past):
    """Matchup gap for a team's 1H points: (its own 1H points minus its estimated 1H line, last 10 games)
    + (the opponent's 1H points allowed minus what the lines expected it to allow, last 10 games).
    -> (offense, defense, combined) or None with fewer than ADJ_MIN games on either side."""
    off = [g["h1f"] - g["h1imp"] for g in me_past if g.get("h1imp") is not None and g["h1f"] is not None][-ADJ_N:]
    de = [g["h1a"] - g["h1oimp"] for g in opp_past if g.get("h1oimp") is not None and g["h1a"] is not None][-ADJ_N:]
    if len(off) < ADJ_MIN or len(de) < ADJ_MIN:
        return None
    o, d = sum(off) / len(off), sum(de) / len(de)
    return o, d, o + d


def adj_bucket(x):
    for key, label, lo, hi in ADJ_BUCKETS:
        if lo <= x < hi:
            return key, label
    return ADJ_BUCKETS[-1][0], ADJ_BUCKETS[-1][1]


def backtest_h1_adj(hist):
    """bucket key -> [games the team's 1H went over its estimated 1H line, games]. Walk-forward: only games played before each game are used."""
    out = {}
    for tid, games in hist.items():
        for i, g in enumerate(games):
            if g["h1f"] is None or g["h1imp"] is None or g["h1f"] == g["h1imp"]:
                continue
            me_past = [x for x in games[:i] if x["season"] == g["season"]]
            opp_past = [x for x in hist.get(g["opp"], []) if x["season"] == g["season"] and x["date"] < g["date"]]
            a = h1_adj(me_past, opp_past)
            if not a:
                continue
            k = "h1adj|" + adj_bucket(a[2])[0]
            s = out.setdefault(k, [0, 0])
            s[0] += 1 if g["h1f"] > g["h1imp"] else 0
            s[1] += 1
    return out


def backtest(hist):
    """key -> [next-game hits, next-game games]."""
    stats = {}
    for tid, games in hist.items():
        for i, g in enumerate(games):
            if i < MIN_N_OPP:
                continue
            tonight = {"home": g["home"], "role": g["role"], "opp": g["opp"], "season": g["season"]}
            for t in compute(games[:i], tonight):
                res = g[t["market"]]
                if res is None:
                    continue
                s = stats.setdefault(t["key"], [0, 0])
                s[0] += res
                s[1] += 1
    stats.update(backtest_h1_adj(hist))
    return stats


def save_stats(stats, path=STATS_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump({"stats": stats, "min_n": MIN_N, "min_n_opp": MIN_N_OPP, "hot": HOT, "cold": COLD},
              open(path, "w"), separators=(",", ":"))


def load_stats(path=STATS_PATH):
    try:
        return json.load(open(path))["stats"]
    except Exception:
        return {}


# ------------------------------------------------------------------ live use
_NOUN = {"all": "games", "venue": None, "role": None, "opp": None}
_VERB = {("win", "hot"): "Won", ("win", "cold"): "Lost", ("half", "hot"): "Led at the half in",
         ("half", "cold"): "Trailed at the half in", ("cover", "hot"): "Covered in",
         ("cover", "cold"): "Failed to cover in", ("over", "hot"): "Went over in", ("under", "hot"): "Went under in",
         ("ttover", "hot"): "Scored over their implied team total in", ("ttunder", "hot"): "Scored under their implied team total in",
         ("h1over", "hot"): "Scored over their est. 1H team total in", ("h1under", "hot"): "Scored under their est. 1H team total in"}
_NEXT = {"win": "won", "half": "led at the half", "cover": "covered", "over": "went over", "under": "went under",
         "ttover": "scored over their implied team total", "ttunder": "scored under their implied team total",
         "h1over": "scored over their est. 1H team total", "h1under": "scored under their est. 1H team total"}


def text(t, tonight, opp_name):
    k = t["n"] - t["hits"] if t["kind"] == "cold" else t["hits"]
    ctx = t["ctx"]
    if ctx == "opp":
        tail = f"their {t['n']} games vs {opp_name}"
    else:
        noun = {"all": "games", "venue": "home games" if tonight["home"] == 1 else "away games",
                "role": "games as the favorite" if tonight["role"] == "fav" else "games as the underdog"}[ctx]
        tail = f"their last {t['n']} {noun}"
    return f"{_VERB[(t['market'], t['kind'])]} {k} of {tail}"


def team_id(name, names, sim):
    best, bs = None, 0.0
    for tid, nm in names.items():
        s = sim(name, nm)
        if s > bs:
            best, bs = tid, s
    return best if bs >= 0.88 else None


def for_game(hist, names, stats, away, home, date_et, spread_away, neutral=False, sim=None):
    """Trends for tonight's game -> [{side:'away'|'home', team, text, key, past, kind}] (empty when names don't match)."""
    if sim is None:
        import projections as pj
        sim = pj.sim
    ta, th = team_id(away, names, sim), team_id(home, names, sim)
    if not ta or not th:
        return []
    season = None
    for tid in (ta, th):
        for g in reversed(hist.get(tid, [])):
            season = g["season"]
            break
        if season:
            break
    out = []
    for side, me, opp, home_flag, sp in (("away", ta, th, 0, spread_away),
                                         ("home", th, ta, 1, None if spread_away is None else -spread_away)):
        past = [g for g in hist.get(me, []) if g["date"] < date_et]
        tonight = {"home": None if neutral else home_flag, "opp": opp,
                   "role": None if sp in (None, 0) else ("fav" if sp < 0 else "dog"),
                   "season": past[-1]["season"] if past else season}
        team_name = away if side == "away" else home
        opp_name = home if side == "away" else away
        for t in compute(past, tonight):
            s = stats.get(t["key"])
            out.append({"side": side, "team": team_name, "text": text(t, tonight, opp_name), "key": t["key"],
                        "market": t["market"], "kind": t["kind"], "hits": t["hits"], "n": t["n"],
                        "past": (s[0], s[1]) if s else None})
    return out


def past_text(tr):
    if not tr["past"] or tr["past"][1] == 0:
        return "no history yet"
    h, n = tr["past"]
    return f"after this kind of trend the next game {_NEXT[tr['market']]} {100 * h / n:.0f}% ({n} games)"


if __name__ == "__main__":
    hist, names = load()
    stats = backtest(hist)
    save_stats(stats)
    print(f"{sum(len(v) for v in hist.values()) // 2} games, {len(hist)} teams, {len(stats)} trend types")
    for k in sorted(stats, key=lambda k: -stats[k][1])[:12]:
        h, n = stats[k]
        print(f"  {k:32s} {h}-{n - h}  {100 * h / n:.0f}%  ({n})")


def h1_context(hist, names, away, home, date_et, neutral=False, sim=None, stats=None):
    """First-half scoring profile for tonight's two teams, current season only.
    -> {'league': avg team 1H points, 'league_n': games, 'away': {...}, 'home': {...}} or None when names don't match.
    Each side: n, scored, allowed (all games), vn, vscored, vallowed (same venue as tonight), gn, gap (avg of 1H points minus the
    estimated 1H line over games that had one), over (games above that line), form (last 5 1H points scored at that venue)."""
    if sim is None:
        import projections as pj
        sim = pj.sim
    ta, th = team_id(away, names, sim), team_id(home, names, sim)
    if not ta or not th:
        return None
    season = None
    for tid in (ta, th):
        for g in reversed(hist.get(tid, [])):
            season = g["season"]
            break
        if season:
            break
    tot = n = 0
    for tid, games in hist.items():
        for g in games:
            if g["season"] == season and g["h1f"] is not None and g["h1a"] is not None and g["date"] < date_et:
                tot += g["h1f"] + g["h1a"]
                n += 1
    league = tot / n if n else None          # every game is counted once per team, so tot/n is the points per team-game x 2
    out = {"league": (tot / n / 2) if n else None, "league_n": n // 2}
    for side, tid, flag in (("away", ta, 0), ("home", th, 1)):
        past = [g for g in hist.get(tid, []) if g["season"] == season and g["date"] < date_et and g["h1f"] is not None and g["h1a"] is not None]
        v = [g for g in past if (not neutral) and g["home"] == flag]
        q = [g for g in past if g["h1imp"] is not None]
        avg = lambda xs: sum(xs) / len(xs) if xs else None
        out[side] = {"n": len(past), "scored": avg([g["h1f"] for g in past]), "allowed": avg([g["h1a"] for g in past]),
                     "vn": len(v), "vscored": avg([g["h1f"] for g in v]), "vallowed": avg([g["h1a"] for g in v]),
                     "gn": len(q), "gap": avg([g["h1f"] - g["h1imp"] for g in q]),
                     "over": sum(1 for g in q if g["h1f"] > g["h1imp"]),
                     "form": [g["h1f"] for g in v[-5:]]}
    for side, me, opp in (("away", ta, th), ("home", th, ta)):
        mp = [g for g in hist.get(me, []) if g["season"] == season and g["date"] < date_et]
        op = [g for g in hist.get(opp, []) if g["season"] == season and g["date"] < date_et]
        a = h1_adj(mp, op)
        out[side]["adj"] = a
        if a and stats:
            key, label = adj_bucket(a[2])
            out[side]["adj_label"] = label
            out[side]["adj_hist"] = stats.get("h1adj|" + key)
    return out
