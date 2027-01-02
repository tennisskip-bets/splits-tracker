"""Tennis aces model, live version. Tested on past matches, each projected only from what was known before it.

Ace rate per serve point = tour and surface base x venue x how often this player serves aces x how often this opponent gets aced.
Since January 2027 the last 10 matches nudge the rate, and the spread around the average depends on the ace rate.
Our own Elo (overall and by surface, from the same match files) is mixed with each player's serve and return numbers for the chance to win.
It doesn't touch the ace numbers: on 2025 matches it didn't make them any better.
Match length comes from playing the match out point by point 1,500 times with each player's serve-point win rate.
Only ratings we work out ourselves are saved in this project (tennis_state.json). The raw match files are read and thrown
away, because their owners allow personal use but not reposting.
"""
import csv
import io
import json
import math
import os
import random
import re
import time
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timezone
from functools import lru_cache

STATE = "tennis_state.json"
CACHE = "tennis_cache"
FIRST = 2016
P = {"wta": dict(hl=250, K=2, Ks=60, Kr=10, Kv=150, hp=450, Kp=100, Kq=600, adj=1.0, scale={"3": 0.9246}, bw=.56, sp=(.1462, .035, -.759), form=.085, mix=(.415, .417)),
     "atp": dict(hl=250, K=4, Ks=60, Kr=20, Kv=150, hp=300, Kp=200, Kq=300, adj=1.016, scale={"3": 0.935, "5": 0.912}, bw=.635, sp=(.0863, .07, -.977), form=.151, mix=(.408, .387))}
BASE = {"wta": {"Hard": .040, "Clay": .026, "Grass": .050}, "atp": {"Hard": .095, "Clay": .065, "Grass": .115}}
SITE = "https://stats.tennismylife.org/data/"
WTA_OLD = "https://raw.githubusercontent.com/Aneeshers/tennis-sackmann-archive/main/wta/wta_matches_{}.csv"
ATP_OLD = "https://raw.githubusercontent.com/Tennismylife/TML-Database/master/{}.csv"
SURF = ("Hard", "Clay", "Grass")
ROUND = {"RR": 1, "R128": 1, "R64": 2, "R32": 3, "R16": 4, "QF": 5, "SF": 6, "BR": 6, "F": 7}


def plain(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def nrm(s):
    return re.sub("[^a-z]", "", plain(s))


# ---------------------------------------------------------------- match files
def grab(url, keep=None):
    """Text of a file, or None. `keep` names a finished season's file, which is only downloaded once."""
    path = os.path.join(CACHE, keep) if keep else None
    if path and os.path.exists(path):
        return open(path, encoding="utf-8").read()
    import requests
    r = None
    for wait in (0.5, 5, 15, 40) if keep else (0.5, 5):          # finished seasons matter most: keep trying
        time.sleep(wait)
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (personal research script)"}, timeout=60)
            if r.status_code in (200, 404):
                break
            print("try again:", url, r.status_code)
        except requests.RequestException as e:
            print("could not reach", url, type(e).__name__)
    if r is None:
        return None
    if r.status_code != 200 or "winner_name" not in r.content[:3000].decode("utf-8", "ignore"):
        print("not available:", url, r.status_code)
        return None
    t = r.content.decode("utf-8-sig", "replace")
    if path:
        os.makedirs(CACHE, exist_ok=True)
        open(path, "w", encoding="utf-8").write(t)
    return t


def sources(tour, today):
    """[(label, text)], oldest first."""
    out, y1 = [], today.year
    for y in range(FIRST, 2026):
        u = (WTA_OLD if tour == "wta" else ATP_OLD).format(y)
        out.append((str(y), grab(u, f"{tour}_{y}.csv")))
    lost = [y for y, x in out if not x]
    if lost:
        raise RuntimeError(f"seasons missing: {', '.join(lost)}")
    end = "_wta.csv" if tour == "wta" else ".csv"
    for y in range(2026, y1 + 1):
        t = grab(SITE + f"{y}{end}")
        if t is None and y == 2026:
            t = grab((WTA_OLD if tour == "wta" else ATP_OLD).format(y))
        out.append((str(y), t))
    out.append(("ongoing", grab(SITE + ("wta_ongoing_tourneys.csv" if tour == "wta" else "ongoing_tourneys.csv"))))
    return [(a, b) for a, b in out if b]


def parse(text):
    R = []
    for r in csv.DictReader(io.StringIO(text)):
        try:
            g = lambda k: float(r[k])
            d = r["tourney_date"]
            D = date(int(d[:4]), int(d[4:6]), int(d[6:8])).toordinal()
            if not r["surface"] or g("w_svpt") < 20 or g("l_svpt") < 20:
                continue
            w = [g("w_ace"), g("w_svpt"), g("w_1stWon") + g("w_2ndWon")]
            l = [g("l_ace"), g("l_svpt"), g("l_1stWon") + g("l_2ndWon")]
        except (ValueError, KeyError, TypeError):
            continue
        s = r["surface"].strip().capitalize()
        s = "Hard" if s == "Carpet" else s
        if s not in SURF:
            continue
        a, b = r["winner_name"], r["loser_name"]
        won = nrm(a)
        if nrm(a) > nrm(b):
            a, b, w, l = b, a, l, w
        big = r["tourney_level"] == "G" or int(float(r["draw_size"] or 32)) >= 96
        R.append(dict(D=D, end=D + (14 if big else 7), surf=s, ven=nrm(re.sub(r"\d", "", r["tourney_name"])), tn=r["tourney_name"], a=nrm(a), b=nrm(b),
                      an=a, bn=b, A=w, B=l, win=won, ro=ROUND.get((r.get("round") or "").strip(), 0), score=re.sub(r"\s", "", r["score"] or ""), bad=bool(re.search("RET|W/O|DEF|ABN|Def|ret", r["score"] or ""))))
    return R


def load(tour, today):
    seen, R = set(), []
    for _, t in sources(tour, today):
        for r in parse(t):
            k = (r["a"], r["b"], r["score"], r["ven"], r["D"] // 45)
            if k not in seen:
                seen.add(k)
                R.append(r)
    R.sort(key=lambda r: r["D"])
    return R


# ---------------------------------------------------------------- ratings
class Dec:
    __slots__ = ("n", "d", "t")

    def __init__(self, n=0.0, d=0.0, t=0):
        self.n, self.d, self.t = n, d, t

    def get(self, t, hl):
        f = .5 ** ((t - self.t) / hl) if self.t else 1
        return self.n * f, self.d * f

    def add(self, t, hl, n, d):
        self.n, self.d = self.get(t, hl)
        self.t = t
        self.n += n
        self.d += d


class Ratings:
    PARTS = ("S", "SS", "T", "V", "B", "W", "Q", "BW")

    def __init__(self, tour):
        self.tour, self.p = tour, P[tour]
        for k in self.PARTS:
            setattr(self, k, defaultdict(Dec))
        self.F = defaultdict(list)                                       # each match: (aces hit, aces expected from the rating going in)
        self.E, self.EN = defaultdict(lambda: 1500.0), defaultdict(int)  # Elo, and matches behind it: key is the player, or player|surface
        self.N, self.names, self.vens, self.through, self.count = defaultdict(list), {}, {}, 0, 0

    def base(self, s, t):
        n, d = self.B[s].get(t, 1500)
        return (n + BASE[self.tour][s] * 20000) / (d + 20000)

    def bw(self, s, t):
        n, d = self.BW[s].get(t, 1500)
        return (n + self.p["bw"] * 20000) / (d + 20000)

    def sv(self, x, s, t):
        p = self.p
        n, d = self.S[x].get(t, p["hl"])
        o = (n + p["K"]) / (d + p["K"])
        n, d = self.SS[x + "|" + s].get(t, p["hl"])
        return (n + p["Ks"] * o) / (d + p["Ks"])

    def rt(self, x, t):
        n, d = self.T[x].get(t, self.p["hl"] * 1.5)
        return (n + self.p["Kr"]) / (d + self.p["Kr"])

    def vn(self, v, s, t):
        n, d = self.V[v + "|" + s].get(t, 1100)
        return (n + self.p["Kv"]) / (d + self.p["Kv"])

    def pw(self, x, t):
        n, d = self.W[x].get(t, self.p["hp"])
        return n / (d + self.p["Kp"])

    def pr(self, x, t):
        n, d = self.Q[x].get(t, self.p["hp"])
        return n / (d + self.p["Kq"])

    def learn(self, r, u):
        s, v, p = r["surf"], r["ven"], self.p
        b0, w0, vv, up = self.base(s, u), self.bw(s, u), self.vn(v, s, u), []
        for x, o, k in ((r["a"], r["b"], r["A"]), (r["b"], r["a"], r["B"])):
            up.append((x, o, k, k[1] * b0 * vv, self.sv(x, s, u), self.rt(o, u), self.pw(x, u), self.pr(o, u)))
        for x, o, k, ex, so, ro, wo, qo in up:
            self.S[x].add(u, p["hl"], k[0], ex * ro)
            if not r["bad"]:
                self.F[x] = (self.F[x] + [(k[0], ex * so * ro)])[-10:]
            self.SS[x + "|" + s].add(u, p["hl"], k[0], ex * ro)
            self.T[o].add(u, p["hl"] * 1.5, k[0], ex * so)
            self.V[v + "|" + s].add(u, 1100, k[0], k[1] * b0 * so * ro)
            self.B[s].add(u, 1500, k[0], k[1])
            self.BW[s].add(u, 1500, k[2], k[1])
            e = k[2] - k[1] * w0
            self.W[x].add(u, p["hp"], e + k[1] * qo, k[1])
            self.Q[o].add(u, p["hp"], k[1] * wo - e, k[1])
            if not r["bad"]:
                self.N[x].append((r["D"], k[0]))
        self.names[r["a"]], self.names[r["b"]] = r["an"], r["bn"]
        self.vens[v] = [r["tn"], s, r["D"]]
        self.through, self.count = max(self.through, r["D"]), self.count + 1

    def build(self, R, today):
        """Each match is learned about once its event is over (or today), as in the test."""
        for r in sorted(R, key=lambda r: min(r["end"], today)):
            self.learn(r, min(r["end"], today))
        for r in sorted(R, key=lambda r: (min(r["end"], today), r["D"], r["ro"])):
            self.elo_learn(r)
        return self

    # ---- our own Elo, overall and by surface, worked out from the same match files
    def elo_learn(self, r):
        w, l = r["win"], r["b"] if r["win"] == r["a"] else r["a"]
        for x, y in ((w, l), (w + "|" + r["surf"], l + "|" + r["surf"])):
            p = elo_win(self.E[x], self.E[y])
            kx, ky = (250 / (self.EN[k] + 5) ** .4 for k in (x, y))
            self.E[x] += kx * (1 - p)
            self.E[y] -= ky * (1 - p)
            self.EN[x] += 1
            self.EN[y] += 1

    def elos(self, x, s):
        """(overall, surface blend: half overall, half this surface only)"""
        e = self.E[x] if x in self.E else 1500.0
        return e, (e + (self.E[x + "|" + s] if x + "|" + s in self.E else 1500.0)) / 2

    def winner(self, a, b, surf, bo, pa, pb):
        """Chance a beats b: serve and return numbers mixed with court Elo (which is half overall Elo). None if the saved state has no Elo yet."""
        if not self.E:
            return None
        (ea, sa), (eb, sb) = self.elos(a, surf), self.elos(b, surf)
        sv, eo, es = match_win(round(pa, 3), round(pb, 3), bo), five(elo_win(ea, eb), bo), five(elo_win(sa, sb), bo)
        lg = lambda p: math.log(min(.995, max(.005, p)) / (1 - min(.995, max(.005, p))))
        z = sum(w * lg(p) for w, p in zip(self.p["mix"], (sv, es)))
        return dict(p=1 / (1 + math.exp(-z)), serve=sv, elo=eo, selo=es, ea=ea, eb=eb, sa=sa, sb=sb)

    def recent(self, x):
        """Multiplier for the last 10 matches: aces hit against aces expected, held back toward 1. Tested on 2018-2025 (January 2027)."""
        v = self.info.get(x) or []
        return ((v[5] + 8) / (v[6] + 8)) ** self.p["form"] if len(v) > 6 else 1.0

    def spread(self, rate):
        """How much a player's aces swing around the average. It shrinks as the ace rate goes up, in both tours."""
        al, mid, power = self.p["sp"]
        return min(.6, max(.03, al * (max(rate, 1e-4) / mid) ** power))

    # ---- saved form: our own ratings only, active players only
    def dump(self, today):
        live = {x for x, h in self.N.items() if h and h[-1][0] > today - 800}
        f = lambda D, ok: {k: [round(v.n, 3), round(v.d, 3), v.t] for k, v in D.items() if ok(k)}
        out = {k: f(getattr(self, k), (lambda _: True) if k in ("V", "B", "BW") else (lambda x: x.split("|")[0] in live)) for k in self.PARTS}
        out["info"] = {x: [self.names[x], len(self.N[x]), sum(u > today - 365 for u, _ in self.N[x]),
                           round(sum(a for u, a in self.N[x] if u > today - 365), 1), self.N[x][-1][0],
                           round(sum(a for a, _ in self.F[x]), 1), round(sum(e for _, e in self.F[x]), 2)] for x in live}
        out["E"] = {k: [round(v, 1), self.EN[k]] for k, v in self.E.items() if k.split("|")[0] in live}
        out.update(vens={k: v for k, v in self.vens.items() if v[2] > today - 1500}, through=self.through, count=self.count)
        return out

    @classmethod
    def restore(cls, tour, j):
        self = cls(tour)
        for k in cls.PARTS:
            getattr(self, k).update({a: Dec(*b) for a, b in j[k].items()})
        for k, (v, n) in (j.get("E") or {}).items():
            self.E[k], self.EN[k] = v, n
        self.info, self.vens, self.through, self.count = j["info"], j["vens"], j["through"], j["count"]
        return self


def refresh(today=None):
    """Rebuild both tours from the match files. A tour that can't be read keeps its last saved ratings. -> (ratings, recent matches, notes)"""
    today = today or datetime.now(timezone.utc).date()
    t = today.toordinal()
    old = json.load(open(STATE, encoding="utf-8")) if os.path.exists(STATE) else {}
    new, recent, notes = {}, {}, []
    for tour in ("wta", "atp"):
        try:
            R = load(tour, today)
        except Exception as e:
            print(tour, "load failed", repr(e)[:200])
            R = []
        was = old.get(tour)
        last = max((r["D"] for r in R), default=0)
        if len(R) > 15000 and last >= (was or {}).get("through", 0):
            new[tour] = Ratings(tour).build(R, t).dump(t)
            recent[tour] = [r for r in R if r["D"] > t - 60]
        elif was:
            new[tour], recent[tour] = was, [r for r in R if r["D"] > t - 60]
            notes.append(f"{tour.upper()} results could not be refreshed, so its ratings are the last saved ones.")
    json.dump(new, open(STATE, "w", encoding="utf-8"), separators=(",", ":"))
    return {k: Ratings.restore(k, v) for k, v in new.items()}, recent, notes


# ---------------------------------------------------------------- who wins
def elo_win(a, b):
    return 1 / (1 + 10 ** ((b - a) / 400))


def five(p, bo):
    """Elo's chance is for best of three. In best of five the better player wins more often."""
    if bo != 5:
        return p
    lo, hi = 0.0, 1.0
    for _ in range(30):                             # the chance to win one set that gives this best-of-three chance
        s = (lo + hi) / 2
        lo, hi = (s, hi) if s * s * (3 - 2 * s) < p else (lo, s)
    return s ** 3 * (10 - 15 * s + 6 * s * s)


def hold(p):
    q = 1 - p
    return p ** 4 * (1 + 4 * q + 10 * q * q) + 20 * (p * q) ** 3 * p * p / (p * p + q * q)


@lru_cache(None)
def set_win(p, r):
    """Chance the first server wins a set. p and r: each player's chance to win a point on serve."""
    T, G = {}, {}
    hp, hr = hold(p), hold(r)

    def tb(i, j):
        if i >= 7 and i - j >= 2:
            return 1.0
        if j >= 7 and j - i >= 2:
            return 0.0
        if i == j and i >= 12:
            w, l = p * (1 - r), (1 - p) * r
            return w / (w + l)
        if (i, j) not in T:
            x = p if ((i + j + 1) // 2) % 2 == 0 else 1 - r
            T[i, j] = x * tb(i + 1, j) + (1 - x) * tb(i, j + 1)
        return T[i, j]

    def g(i, j):
        if i >= 6 and i - j >= 2:
            return 1.0
        if j >= 6 and j - i >= 2:
            return 0.0
        if i == j == 6:
            return tb(0, 0)
        if (i, j) not in G:
            x = hp if (i + j) % 2 == 0 else 1 - hr
            G[i, j] = x * g(i + 1, j) + (1 - x) * g(i, j + 1)
        return G[i, j]
    return g(0, 0)


def match_win(pa, pb, bo):
    s = (set_win(pa, pb) + 1 - set_win(pb, pa)) / 2
    return s * s * (3 - 2 * s) if bo == 3 else s ** 3 * (10 - 15 * s + 6 * s * s)


# ---------------------------------------------------------------- one match
def play(pa, pb, bo, n=1500, seed="", last=7):
    """Serve points for each player in n played-out matches. last = points needed in a deciding-set tiebreak (10 at the majors)."""
    rnd, need, out = random.Random(seed), bo // 2 + 1, []
    R = rnd.random
    p = (pa, pb)
    for _ in range(n):
        sp, sets, srv = [0, 0], [0, 0], R() < .5
        srv = int(srv)
        while max(sets) < need:
            g = [0, 0]
            while True:
                if g == [6, 6]:
                    a, k, first, to = [0, 0], 0, srv, last if sets[0] == sets[1] == need - 1 else 7
                    while not (max(a) >= to and abs(a[0] - a[1]) > 1):
                        x = 1 - first if ((k + 1) // 2) % 2 else first
                        sp[x] += 1
                        a[x if R() < p[x] else 1 - x] += 1
                        k += 1
                    sets[0 if a[0] > a[1] else 1] += 1
                    srv = 1 - first
                    break
                a = b = 0
                q = p[srv]
                while not ((a >= 4 or b >= 4) and abs(a - b) > 1):
                    if R() < q:
                        a += 1
                    else:
                        b += 1
                sp[srv] += a + b
                g[srv if a > b else 1 - srv] += 1
                srv = 1 - srv
                h = 0 if g[0] > g[1] else 1
                if g[h] >= 6 and g[h] - g[1 - h] >= 2:
                    sets[h] += 1
                    break
        out.append(sp)
    return out


KMAX = 70


def nb(mu, al):
    """Chance of 0, 1, 2... aces around an average of mu."""
    r = 1 / al
    q = mu / (r + mu)
    out = [(r / (r + mu)) ** r]
    for k in range(1, KMAX):
        out.append(out[-1] * q * (k - 1 + r) / k)
    return out


def project(R, a, b, surf, ven, bo, t, seed="", last=7):
    """Ace distributions for players a and b (name keys): {'a','b','tot': chances of 0,1,2..., 'more': chance a hits more}."""
    p, k = R.p, R.p["scale"].get(str(bo), R.p["scale"]["3"]) * R.p["adj"]
    b0, w0, vv = R.base(surf, t), R.bw(surf, t), R.vn(ven, surf, t)
    ra, rb = b0 * vv * R.sv(a, surf, t) * R.rt(b, t), b0 * vv * R.sv(b, surf, t) * R.rt(a, t)
    ala, alb = R.spread(ra), R.spread(rb)
    ra, rb = ra * R.recent(a), rb * R.recent(b)
    clip = lambda x: min(.82, max(.38, x))
    pa, pb = clip(w0 + R.pw(a, t) - R.pr(b, t)), clip(w0 + R.pw(b, t) - R.pr(a, t))
    win = R.winner(a, b, surf, bo, pa, pb)
    cells = defaultdict(lambda: [0, 0, 0])
    S = play(pa, pb, bo, seed=seed, last=last)
    for x, y in S:
        c = cells[x // 10, y // 10]
        c[0] += 1
        c[1] += x
        c[2] += y
    A, B, T, more, tie = [0.0] * KMAX, [0.0] * KMAX, [0.0] * (2 * KMAX), 0.0, 0.0
    for n, x, y in cells.values():
        w = n / len(S)
        fa, fb = nb(max(ra * k * x / n, 1e-6), ala), nb(max(rb * k * y / n, 1e-6), alb)
        ca = cb = 0.0
        for i in range(KMAX):
            A[i] += w * fa[i]
            B[i] += w * fb[i]
            more += w * fa[i] * cb
            tie += w * fa[i] * fb[i]
            cb += fb[i]
            if fa[i] > 1e-7:
                u = w * fa[i]
                for j in range(KMAX):
                    if fb[j] < 1e-8 and j > 5:
                        break
                    T[i + j] += u * fb[j]
    mean = lambda f: sum(i * x for i, x in enumerate(f))
    return {"a": A, "b": B, "tot": T, "ma": mean(A), "mb": mean(B), "mt": mean(T), "more": more, "tie": tie, "pa": pa, "pb": pb, "win": win}


def over(f, line):
    return sum(f[int(math.floor(line)) + 1:]) / sum(f)


def quant(f, q):
    c, s = 0.0, sum(f)
    for i, x in enumerate(f):
        c += x / s
        if c >= q:
            return i
    return len(f) - 1
