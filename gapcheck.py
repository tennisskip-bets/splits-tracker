"""The "Check first" box: shown on a game card when our own model is unusually far from the market.

A big gap usually means the market knows something our number doesn't, so the box lists what may be missing. It is a prompt
to look, never a pick. Cut-offs were fixed on 2026-12-25, before any game was graded with the box showing.
"""
import html

NBA_MIN = {"spread": 6, "total": 6}         # points from the line; the last row of the NBA model table
NCAAB_MIN = {"spread": 5, "total": 6}       # points from the line; matches bands in the model-distance table
NHL_EDGE = 0.10                             # 10% or more over the book's price
E = html.escape


def far(gap, cut):
    """Uses the rounded gap, so the box always agrees with the number printed on the card."""
    return gap is not None and round(gap, 1) >= cut


def moved(mine, line, opened, name="line"):
    """Did the market move away from our number since it opened? '' when it did not, or there is no opener."""
    if None in (mine, line, opened) or line == opened:
        return ""
    if abs(mine - line) - abs(mine - opened) >= 1:
        return f"The {name} has moved away from our number since it opened ({opened:g} to {line:g})."
    return ""


def record(w, l, where):
    if w + l == 0:
        return "No past record at this distance yet."
    small = ", a small sample" if w + l < 30 else ""
    return f"Past record {where}: {w}-{l} ({100 * w / (w + l):.0f}%{small})."


def box(heads, checks):
    """heads: what is far off, one line each. checks: what our number may be missing."""
    if not heads:
        return ""
    st = "font-size:13px;line-height:1.45;background:var(--warnbg);color:var(--warn);padding:8px 11px;border-radius:8px;margin:8px 0"
    li = "".join(f"<li>{E(c)}</li>" for c in checks if c)
    return (f"<div class='chk' style='{st}'><b>\u26A0\uFE0F Check first: big gap from the market</b>"
            + "".join(f"<div>{E(h)}</div>" for h in heads)
            + (f"<div style='margin-top:5px'><b>What our number may be missing</b></div><ul style='margin:2px 0 0;padding-left:18px'>{li}</ul>" if li else "")
            + "</div>")
