"""The line-and-gap chart for NBA and NHL cards, drawn to match the NCAAB cards.

Top: the line (or the moneyline price) over time. Bottom: money % minus bets % on the first-named side.
These trackers save a row only when something changed, so every value is held flat until the next change.
"""
import html
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
JUMP = 5                       # gap change that gets a blue ring, same as NCAAB
PRICE_STEP = 0.05              # smallest decimal price change marked as a move
HIST = 25
E = html.escape
CSS = """.sc{margin:10px 0 16px}.sc h4{margin:10px 0 0}.sc svg{display:block;width:100%;height:auto}.sc .cap{font-size:12px;color:var(--muted);margin:2px 0 4px}
.sc .ll{fill:none;stroke:var(--text);stroke-width:1.5}.sc .gl{fill:none;stroke:var(--accent);stroke-width:2}.sc .zl{stroke:var(--muted);stroke-dasharray:3 3}
.sc .mv{stroke:var(--warn);stroke-dasharray:2 3}.sc .dot{fill:var(--warn)}.sc .end{fill:var(--accent)}.sc .ring{fill:none;stroke:var(--accent);stroke-width:1.5}
.sc .tk{fill:var(--muted);font-size:11px}.sc .tx{fill:var(--text2);font-size:11px}.sc .nt{font-size:12.5px;color:var(--text2);background:var(--bg);border-radius:8px;padding:6px 10px;margin:6px 0 0}
.sc details{margin:6px 0 0}"""


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def dec(a):
    a = num(a)
    return None if not a else 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def stamp(t):
    return t.strftime("%a %-I:%M %p")


def fmt(kind, v):
    return f"{v:.2f}" if kind == "price" else f"{v:g}" if kind == "total" else "PK" if v == 0 else f"{v:+g}"


def ticks(t0, t1):
    hours = (t1 - t0).total_seconds() / 3600
    step = next((s for s in (1, 2, 3, 4, 6, 12, 24) if hours / s <= 5), 24)
    cur = t0.replace(minute=0, second=0, microsecond=0)
    while cur.hour % step or cur < t0:
        cur += timedelta(hours=1)
        if cur > t1:
            return []
    out = []
    while cur <= t1:
        lab = f"{cur.hour % 12 or 12}{'a' if cur.hour < 12 else 'p'}"
        if step >= 24:
            lab = cur.strftime("%a")
        elif t0.date() != t1.date() and (cur.hour == 0 or not out):
            lab = cur.strftime("%a ") + lab
        out.append((cur, lab))
        cur += timedelta(hours=step)
    return out


def snaps(rows, col, b, m, kind, seen):
    """[{t, line, bets, money, gap}], carrying each value forward over blanks, ending at the latest check."""
    out, line = [], None
    for r in rows:
        v = dec(r.get(col)) if kind == "price" else num(r.get(col))
        line = v if v is not None else line
        x, y = num(r.get(b)), num(r.get(m))
        out.append({"t": datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S"), "line": line, "bets": x, "money": y, "gap": y - x if x is not None and y is not None else None})
    try:
        end = datetime.strptime(seen or "", "%Y-%m-%d %H:%M:%S")
        if out and end > out[-1]["t"]:
            out.append({**out[-1], "t": end})
    except ValueError:
        pass
    return out


def moved(kind, a, b):
    return a is not None and b is not None and abs(a - b) >= (PRICE_STEP if kind == "price" else 0.01)


KEY = ("<p class='note'>Top line: the number or price. Blue line: money % minus bets %. Yellow dot: the line moved (or a price moved 0.05+). "
       "Blue ring: the gap jumped 5+ points.</p>")


def svg(S, kind, a_name):
    if len(S) == 1:
        S = S + [{**S[0], "t": S[0]["t"] + timedelta(minutes=10)}]
    W, X0, X1, top1 = 340, 30, 332, 16
    t0, t1 = S[0]["t"], max(S[-1]["t"], S[0]["t"] + timedelta(minutes=10))
    span = (t1 - t0).total_seconds()
    sx = lambda t: X0 + (t - t0).total_seconds() / span * (X1 - X0)
    L, G = [s for s in S if s["line"] is not None], [s for s in S if s["gap"] is not None]
    H1, H2 = 50 if L else 0, 84 if G else 0            # no lower panel until percentages are posted
    top2 = top1 + (H1 + 14 if L else 0)
    bottom = top2 + H2
    gmax = max([20] + [int(-(-abs(s["gap"]) // 10) * 10) for s in G])
    y2 = lambda v: top2 + (gmax - v) / (2 * gmax) * H2
    p = [f'<svg viewBox="0 0 {W} {bottom + 22}" role="img" aria-label="Line and money minus bets for {E(a_name)}">']
    if L:
        V = [s["line"] for s in L]
        pad = 0.1 if kind == "price" else 1
        lo, hi = min(V) - pad, max(V) + pad
        y1 = lambda v: top1 + (hi - v) / (hi - lo) * H1
        d = f"M{sx(L[0]['t']):.1f} {y1(V[0]):.1f}" + "".join(f"H{sx(s['t']):.1f}V{y1(s['line']):.1f}" for s in L[1:])
        p.append(f'<path class="ll" d="{d}"/><text class="tx" x="{X0}" y="11">first {fmt(kind, V[0])}</text>'
                 f'<text class="tx" x="{X1}" y="11" text-anchor="end">now {fmt(kind, V[-1])}</text>')
    if G:
        p.append(f'<line class="zl" x1="{X0}" x2="{X1}" y1="{y2(0):.1f}" y2="{y2(0):.1f}"/>')
    p += [f'<text class="tk" x="0" y="{y2(v) + 4:.1f}">{lab}</text>' for v, lab in ((gmax, f"+{gmax}"), (0, "0"), (-gmax, f"-{gmax}")) if G]
    marks, d, prev = [], "", None
    for s in S:
        x = sx(s["t"])
        if prev is not None and moved(kind, prev["line"], s["line"]):
            p.append(f'<line class="mv" x1="{x:.1f}" x2="{x:.1f}" y1="{top1}" y2="{bottom}"/>')
            if s["gap"] is not None:
                marks.append(f'<circle class="dot" cx="{x:.1f}" cy="{y2(s["gap"]):.1f}" r="3.5"/>')
        if s["gap"] is not None:
            if prev is None or prev["gap"] is None:
                d += f"M{x:.1f} {y2(s['gap']):.1f}"
            else:
                d += f"H{x:.1f}V{y2(s['gap']):.1f}"
                if abs(s["gap"] - prev["gap"]) >= JUMP:
                    marks.append(f'<circle class="ring" cx="{x:.1f}" cy="{y2(s["gap"]):.1f}" r="6"/>')
        prev = s
    p.append(f'<path class="gl" d="{d}"/>' + "".join(marks))
    if G and G[-1]["t"] == S[-1]["t"]:
        p.append(f'<circle class="end" cx="{sx(G[-1]["t"]):.1f}" cy="{y2(G[-1]["gap"]):.1f}" r="3"/>')
    p += [f'<text class="tk" x="{min(max(sx(t), 24), X1 - 8):.1f}" y="{bottom + 18}" text-anchor="middle">{lab}</text>' for t, lab in ticks(t0, t1)]
    return "".join(p) + "</svg>"


def block(title, rows, col, b, m, a_name, b_name, kind, seen=None):
    """One market: heading, chart, the two plain-English notes, and the table of changes. kind = spread, total or price."""
    S = snaps(rows, col, b, m, kind, seen)
    G = [s for s in S if s["gap"] is not None]
    head = f"<div class='sc'><h4>{E(title)}</h4>"
    if not S or (not G and not any(s["line"] is not None for s in S)):
        return head + "<p class='cap'>Nothing posted yet.</p></div>"
    g = G[-1]["gap"] if G else None
    say = ("Percentages not posted yet." if g is None else "Money and bets are level right now." if g == 0
           else f"Money is {abs(g):.0f} point{'' if abs(g) == 1 else 's'} above bets on {a_name if g > 0 else b_name}.")
    o = head + f"<p class='cap'>{E(say)}{f' Above 0 = {E(a_name)}, below 0 = {E(b_name)}.' if G else ''}</p>" + svg(S, kind, a_name)
    best = max(((abs(y["gap"] - x["gap"]), x, y) for x, y in zip(G, G[1:])), key=lambda z: z[0], default=None)
    if best and best[0] >= JUMP:
        o += f"<p class='nt'>Biggest gap move: {best[1]['gap']:+.0f} to {best[2]['gap']:+.0f} at {stamp(best[2]['t'])}</p>"
    mv = [f"{fmt(kind, x['line'])} to {fmt(kind, y['line'])} at {stamp(y['t'])}" for x, y in zip(S, S[1:]) if moved(kind, x["line"], y["line"])]
    if mv:
        o += f"<p class='nt'>{'Price' if kind == 'price' else 'Line'} moves: {E('; '.join(mv[-3:]))}</p>"
    H, last = [], None
    for s in S:
        k = (s["line"], s["bets"], s["money"])
        if k != last:
            H.append(s)
            last = k
    pc = lambda v: "-" if v is None else f"{v:.0f}"
    body = "".join(f"<tr><td class='l'>{stamp(s['t'])}</td><td>{'-' if s['line'] is None else fmt(kind, s['line'])}</td><td>{pc(s['bets'])}</td><td>{pc(s['money'])}</td>"
                   f"<td>{'-' if s['gap'] is None else format(s['gap'], '+.0f')}</td></tr>" for s in H[-HIST:][::-1])
    return o + (f"<details><summary>History (changes only)</summary><table><tr><th class='l'>Time</th><th>{E(a_name) + ' ' if kind == 'price' else ''}{'price' if kind == 'price' else 'Line'}</th>"
                f"<th>{E(a_name)} bets %</th><th>{E(a_name)} money %</th><th>Gap</th></tr>{body}</table></details></div>")
