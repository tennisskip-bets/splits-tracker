"""Fair prices from our own number, and the same prices after pulling them toward the market.

Fair price: replay the game against every miss our model has made (each one in both directions), and count how often each
side wins or covers. That is the simulation idea without the random draws, so the answer doesn't wobble between runs.

Pull toward the market: trust = the share of our past disagreement with the closing line that the record has proved real,
meaning the low end of its 95% range, kept between 0% and 100%. 0% = the market's own price, 100% = our price.
Rules fixed 2026-12-25. A softer rule (best estimate, lightly shrunk) was tried first and dropped: NBA edges that stayed
above zero under it lost money in a replay. Trust is measured again on every run, so it rises or falls with the record.
"""
import csv
import html
import math
import os

MIN_GAMES = 100          # below this many graded games there is no simulation and no trust
LONG = 10.0              # moneylines with a side at this price or higher are left out: too few such games to price fairly
E = html.escape


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def proved(b, se):
    return min(1.0, max(0.0, b - 1.96 * se))


def trust_points(rows):
    """rows = [(our number, closing line, final)] in points."""
    n = len(rows)
    if n < MIN_GAMES:
        return 0.0
    x, y = [m - c for m, c, _ in rows], [f - c for _, c, f in rows]
    mx, my = sum(x) / n, sum(y) / n
    sx = sum((a - mx) ** 2 for a in x)
    if not sx:
        return 0.0
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / sx
    s2 = sum((c - my - b * (a - mx)) ** 2 for a, c in zip(x, y)) / (n - 2)
    return proved(b, math.sqrt(s2 / sx))


def trust_probs(rows):
    """rows = [(our chance, market chance, won 0/1)]."""
    if len(rows) < MIN_GAMES:
        return 0.0
    X = [(logit(m), logit(p) - logit(m), y) for p, m, y in rows]
    w = h = 0.0
    for _ in range(60):
        g = h = 0.0
        for o, d, y in X:
            q = 1 / (1 + math.exp(-(o + w * d)))
            g += (y - q) * d
            h += q * (1 - q) * d * d
        if not h:
            return 0.0
        w += max(-1.0, min(1.0, g / h))
    return proved(w, 1 / math.sqrt(h))


def pack(rows):
    """Everything a card needs for one market: past misses, trust and how many games they rest on."""
    rows = [r for r in rows if None not in r]
    miss = [f - m for m, _, f in rows]
    return {"n": len(rows), "miss": miss + [-x for x in miss], "w": trust_points(rows)}


def above(mine, line, pk):
    """Chance the final lands above the line, pushes left out. None when there is too little history."""
    if mine is None or line is None or not pk or pk["n"] < MIN_GAMES:
        return None
    hi = lo = 0
    for m in pk["miss"]:
        f = math.floor(mine + m + 0.5)
        hi += f > line
        lo += f < line
    return hi / (hi + lo) if hi + lo else None


def dec(a):
    v = fl(a)
    return None if v is None or abs(v) < 100 else 1 + (v / 100 if v > 0 else 100 / -v)


def market(da, db):
    """The market's own chance for side a, with the book's cut removed (power method, which takes more off long shots)."""
    a, b, lo, hi = 1 / da, 1 / db, 0.5, 3.0
    for _ in range(50):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if a ** k + b ** k > 1 else (lo, k)
    return a ** k


def pulled(p, da, db, w):
    """(chance side a, chance side b) after moving only `w` of the way from the market's no-cut chance to ours."""
    if not da or not db:
        return None
    m = market(da, db)
    q = 1 / (1 + math.exp(-(logit(m) + w * (logit(p) - logit(m)))))
    return q, 1 - q


def adj_text(e):
    if e is None:
        return "–"
    return f"<b style='color:var(--accent)'>{100 * e:+.1f}%</b>" if e > 0 else f"{100 * e:+.1f}%"


def table(markets):
    """markets = [(title, name a, name b, chance a, price a, price b, trust)] -> card table."""
    if not markets:
        return ""
    c = "padding:4px 5px;text-align:right;border-top:1px solid var(--line)"
    h = c + ";font-weight:500;color:var(--muted);font-size:12px"
    L = ";text-align:left"
    out = ""
    for title, a, b, p, da, db, w in markets:
        q = pulled(p, da, db, w)
        out += f"<tr><td colspan='5' style='{c}{L}'><b>{E(title)}</b> <span style='color:var(--muted);font-size:12px'>trust {100 * w:.0f}%</span></td></tr>"
        for nm, pr, d, k in ((a, p, da, 0), (b, 1 - p, db, 1)):
            edge = None if not d else pr * d - 1
            out += (f"<tr><td style='{c}{L}'>{E(nm)}</td><td style='{c}'>{1 / max(pr, 1e-4):.2f}</td><td style='{c}'>{f'{d:.2f}' if d else '–'}</td>"
                    f"<td style='{c}'>{f'{100 * edge:+.1f}%' if edge is not None else '–'}</td><td style='{c}'>{adj_text(q[k] * d - 1 if q else None)}</td></tr>")
    return (f"<table class='fp' style='width:100%;border-collapse:collapse;font-size:13px;margin:8px 0 4px'><tr><th style='{h}{L}'>Our price</th><th style='{h}'>Fair</th>"
            f"<th style='{h}'>Book</th><th style='{h}'>Edge</th><th style='{h}'>Adj. edge</th></tr>{out}</table>")


def note(n, extra=""):
    return (f"<p class='note' style='margin:2px 0 8px'>Fair price: this game replayed against our misses in {n:,} past games. "
            "Adj. edge: what is left after pulling our number toward the market. Trust is how much of our past disagreement the record has proved real; it starts at 0% and has to be earned. "
            f"Blue means still above zero, before any news we're missing.{extra}</p>")


# ---------------------------------------------------------------- NCAAB history, read straight from the tracker's files
def ncaab_packs():
    rd = lambda p: list(csv.DictReader(open(p, encoding="utf-8-sig", newline=""))) if os.path.exists(p) else []
    ours = {r["slug"]: r for r in rd("projections.csv") if r["source"] == "ours"}
    line = {r["slug"]: r for r in rd("booklines.csv")}
    sp, to = [], []
    for r in rd("results.csv"):
        p, b, h, a = ours.get(r["slug"]), line.get(r["slug"]), fl(r["home_score"]), fl(r["away_score"])
        if p and b and None not in (h, a):
            sp.append((fl(p["spread_away"]), fl(b["line_away"]), h - a))
            to.append((fl(p["proj_total"]), fl(b["total"]), h + a))
    return {"spread": pack(sp), "total": pack(to)}


# ---------------------------------------------------------------- NHL: moneyline trust from past market prices plus our own record
def nhl_trust(games):
    """{'ml': (trust, games), 'to': (trust, games)}. Puck lines use the moneyline's trust: no past prices exist for them."""
    ml, seen = [], set()
    try:
        import nhl_market_test as t
        have = {r["game_id"]: r for r in csv.DictReader(open(t.PRICES, encoding="utf-8", newline=""))}
        for g, pa in t.replay():
            q = have.get(g["game_id"])
            a, b = (fl(q["close_away"]), fl(q["close_home"])) if q else (None, None)
            if a and b and fl(q["close_min"]) <= t.CLOSE_MAX and -0.02 <= a + b - 1 <= t.MAX_COST:
                ml.append((pa, a / (a + b), int(int(g["away_final"]) > int(g["home_final"]))))
                seen.add(g["game_id"])
    except Exception as e:
        print("past NHL prices skipped:", repr(e)[:160])
    for g in games:
        af, hf, p, da, db = fl(g.get("away_final")), fl(g.get("home_final")), fl(g.get("m_pa")), dec(g.get("ml_a")), dec(g.get("ml_h"))
        if None not in (af, hf, p, da, db) and g.get("game_id") not in seen:
            ml.append((p, market(da, db), int(af > hf)))
    return {"ml": (trust_probs(ml), len(ml))}
