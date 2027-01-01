#!/usr/bin/env python3
"""Build docs/ncaab.html (a phone-friendly page) from splits_log.csv.

One card per game from the latest snapshot. Each market (spread, total,
moneyline) gets a chart of the gap between money % and bets % for the first
listed side, with the line drawn as a step chart above it. Orange marks a line
move, a blue ring marks a jump of 5+ points in the gap, and gray shows missing
data or time after tip-off. Cards sort by tip-off time when tip_times.csv has it.
All times are Eastern, 12-hour. Information only, not betting advice.
"""
import tags as tg
import systems
import csv
import glob
import html
import io
import math
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

LOG = "splits_log.csv"
TIPS = "tip_times.csv"
OUT = "docs/ncaab.html"
ET = ZoneInfo("America/New_York")
MARKETS = [("spread", "Spread"), ("total", "Total"), ("moneyline", "Moneyline")]
MOVE_MIN = {"spread": 1.0, "total": 1.5}  # line move (points) needed for a reverse-move flag
LEAN_MIN = 60       # other side must hold at least this % of bets or money
JUMP_MIN = 5        # gap change between snapshots that gets a ring
FLIP_MIN = 20       # a majority flip must also swing this many points
DATA_GAP_MIN = 40   # minutes between snapshots that counts as missing data
FAST_MIN = 60       # a big move inside this many minutes is a fast move
FAST_PTS = {"spread": 1.5, "total": 2.0}
GAP_FLAGS = {"spread": 20, "total": 20, "moneyline": 30}
HIST_ROWS = 25
MAX_POINTS = 240


def now_et():
    s = os.environ.get("SPLITS_NOW")
    return datetime.fromisoformat(s).replace(tzinfo=ET) if s else datetime.now(ET)


NOW = now_et()


def read_rows():
    """Every saved reading this season: the finished months' files (splits_log_2026-11.csv, ...) and then the current one."""
    out = []
    for path in sorted(glob.glob("splits_log_[0-9][0-9][0-9][0-9]-[0-9][0-9].csv")) + [LOG]:
        raw = open(path, "rb").read()
        try:
            txt = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            txt = raw.decode("cp1252")
        out += csv.DictReader(io.StringIO(txt))
    return out


def read_tips():
    out = {}
    if not os.path.exists(TIPS):
        return out
    for r in csv.DictReader(open(TIPS, encoding="utf-8-sig")):
        try:
            out[r["slug"]] = datetime.strptime(r["tip_et"], "%Y-%m-%d %H:%M").replace(tzinfo=ET)
        except (KeyError, ValueError):
            pass
    return out


PROJ = "projections.csv"
BOOK = "booklines.csv"


def read_booklines():
    """{slug: row} from booklines.csv (ESPN feed: first and latest book line, used when the spread isn't posted yet)."""
    out = {}
    if not os.path.exists(BOOK):
        return out
    for r in csv.DictReader(open(BOOK, encoding="utf-8-sig")):
        out[r["slug"]] = r
    return out


def _calib_early(market, snaps, tip, proj):
    """The distance-from-the-line chip for book-line-only blocks (no splits yet)."""
    try:
        import model_calib
        return calib_notes(market, snaps, tip, proj, model_calib.read_stats())
    except Exception:
        return ""


def book_block(bl, away, proj, home="", tip=None, tstats=None):
    """Spread block for a game whose spread isn't on ScoresAndOdds yet: book line, first seen, models. No splits."""
    la, fa = num(bl.get("line_away")), num(bl.get("first_line_away"))
    if la is None:
        return ""
    a = html.escape(away)
    try:
        seen = stamp(datetime.strptime(bl["first_seen_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET))
    except (KeyError, ValueError):
        seen = "earlier"
    who = html.escape(bl.get("provider") or "a sportsbook")
    now_txt = f"{a} pick'em" if la == 0 else f"{a} {fmt_line('spread', la)}"
    first_txt = "" if fa is None or fa == la else f" · first seen {fmt_line('spread', fa)} ({seen})"
    chips = ""
    try:
        def at(key):
            return datetime.strptime(bl[key], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
        mk_ = lambda t, ln: {"t": t, "line": ln, "line_b": None, "bets": None, "money": None, "gap": None,
                             "a": away, "b": home or "Home"}
        snaps = [mk_(at("first_seen_et"), fa if fa is not None else la)]
        if fa is not None and fa != la:
            snaps.append(mk_(at("last_seen_et"), la))
        chips = tag_chips("spread", snaps, tip, tstats, proj)
        if 'class="tgd"' not in chips:
            chips = ""
        if chips:
            chips += ('<p class="sides">Model gap chips use the book number above and ESPN\'s own line history. The records '
                      'under them were graded against ScoresAndOdds closing lines, and there are no betting splits yet, so '
                      'the money slices are not available.</p>')
        chips += _calib_early("spread", snaps, tip, proj)
    except Exception:
        chips = ""
    try:
        import systems
        import prices
        chips += systems.card_note(systems.read_stats(), la, away, home, bl.get("conf"), prices.read_prices().get(bl.get("slug")))
    except Exception:
        pass
    return ('<div class="mk"><p class="h">Spread<span class="lnx">' + now_txt + '</span></p>'
            f'<p class="now">Book line from {('ESPN (' + who + ')') if who != 'ScoresAndOdds' else who}: {now_txt}{first_txt}.</p>'
            '<p class="sides">ScoresAndOdds has not posted this spread yet, so there is no bets or money split and '
            'no line-move tracking. This is the book\'s number, shown so you can compare it with the models.</p>'
            + models_line("spread", [la], a, proj) + chips + '</div>')
def _bsnaps(bl, first_key, now_key, away, home, scale=None):
    """Two snapshots (first seen, latest) from a booklines row for a market, or []."""
    try:
        t0 = datetime.strptime(bl["first_seen_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
        t1 = datetime.strptime(bl["last_seen_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
    except (KeyError, ValueError):
        return []
    f, n = num(bl.get(first_key)), num(bl.get(now_key))
    if n is None:
        return []
    mk_ = lambda t, ln: {"t": t, "line": ln, "line_b": None, "bets": None, "money": None, "gap": None,
                         "a": away, "b": home or "Home"}
    out = [mk_(t0, f if f is not None else n)]
    if f is not None and f != n:
        out.append(mk_(t1, n))
    return out


def total_book_block(bl, away, home, proj, tip, tstats, pstats):
    nt, ft = num(bl.get("total")), num(bl.get("first_total"))
    if nt is None:
        return ""
    who = html.escape(bl.get("provider") or "a sportsbook")
    first_txt = "" if ft is None or ft == nt else f" · first seen {ft:g}"
    chips = ""
    try:
        snaps = _bsnaps(bl, "first_total", "total", away, home)
        chips = tag_chips("total", snaps, tip, tstats, proj)
        if 'class="tgd"' not in chips:
            chips = ""
        chips = (f'<div class="tgs">{chips}</div>' if chips else "") + (pair_notes("total", snaps, tip, proj, pstats) if snaps else "")
        chips += _calib_early("total", snaps, tip, proj) if snaps else ""
    except Exception:
        chips = ""
    return ('<div class="mk"><p class="h">Total<span class="lnx">' + f"{nt:g}" + '</span></p>'
            f'<p class="now">Book line from {('ESPN (' + who + ')') if who != 'ScoresAndOdds' else who}: {nt:g}{first_txt}.</p>'
            + models_line("total", [nt], html.escape(away), proj) + chips + '</div>')


def ml_book_block(bl, away, home, tip, mlstats):
    ma, mh = num(bl.get("ml_away")), num(bl.get("ml_home"))
    if not ma or not mh:
        return ""
    da, dh = decimal_odds(ma), decimal_odds(mh)
    pa, ph = 1 / float(da), 1 / float(dh)
    tot = pa + ph
    who = html.escape(bl.get("provider") or "a sportsbook")
    fa, fh = num(bl.get("first_ml_away")), num(bl.get("first_ml_home"))
    first_txt = ""
    if fa and fh and (fa, fh) != (ma, mh):
        first_txt = f" · first seen {decimal_odds(fa)} / {decimal_odds(fh)}"
    chips = ""
    try:
        import ml_report
        mk_ = lambda t, a_, b_: {"t": t, "line": a_, "line_b": b_, "bets": None, "money": None, "gap": None, "a": away, "b": home}
        t0 = datetime.strptime(bl["first_seen_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
        t1 = datetime.strptime(bl["last_seen_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
        snaps = [mk_(t0, fa or ma, fh or mh)]
        if fa and fh and (fa, fh) != (ma, mh):
            snaps.append(mk_(t1, ma, mh))
        c = ml_report.game_chips(snaps, tip, away, home, mlstats)
        chips = f'<div class="tgs">{c}</div>' if c else ""
    except Exception:
        chips = ""
    return ('<div class="mk"><p class="h">Moneyline<span class="lnx">' + f"{da} / {dh}" + '</span></p>'
            f'<p class="now">Book prices from ESPN ({who}): {html.escape(away)} {da} ({100 * pa / tot:.0f}% win chance), '
            f'{html.escape(home)} {dh} ({100 * ph / tot:.0f}% win chance){first_txt}.</p>'
            '<p class="sides">Win chance is the price turned into a percent with the book\'s margin removed. '
            'Prices are decimal. No bets or money split yet.</p>' + chips + '</div>')


def check_first(sp, to, sp0, to0, proj, away, home, stats):
    """Warning box when our own model is far from the line (spread 5+, total 6+): what it may be missing."""
    try:
        import gapcheck as gc
        p = (proj or {}).get("ours") or {}
        heads, checks = [], []
        for mk, col, line, op, bands in (("spread", "spread_away", sp, sp0, ("5-7.9", "8+")), ("total", "proj_total", to, to0, ("6-9.9", "10+"))):
            mine = num(p.get(col))
            if mine is None or line is None or not gc.far(abs(mine - line), gc.NCAAB_MIN[mk]):
                continue
            side = (home if mine > line else away) if mk == "spread" else ("the over" if mine > line else "the under")
            R = [(stats or {}).get(f"{mk}|ours|{b}", [0, 0]) for b in bands]
            heads.append(f"{mk.capitalize()}: our model is {abs(mine - line):.1f} points toward {side}. "
                         + gc.record(sum(r[0] for r in R), sum(r[1] for r in R), f"at {gc.NCAAB_MIN[mk]}+ points"))
            checks.append(gc.moved(mine, line, op, f"{away} spread" if mk == "spread" else "total"))
        if not heads:
            return ""
        checks.append("New injury or lineup news. Our model only knows who sat out each team's last game.")
        others = [nm for k, nm in (("warren", "WarrenNolan"), ("haslam", "Haslametrics")) if not (proj or {}).get(k)]
        if others:
            checks.append(f"No {' or '.join(others)} number to compare with.")
        return gc.box(heads, [c for c in checks if c])
    except Exception:
        return ""


_FAIR = None


def fair_block(proj, away, home, sp, to, px, ml):
    """Our fair prices, and each edge after the pull toward the market. px: saved prices row; ml: (away, home) decimal."""
    global _FAIR
    try:
        import fairprice as fp
        if _FAIR is None:
            _FAIR = fp.ncaab_packs()
        p = (proj or {}).get("ours") or {}
        mine, tot, S, T, M = num(p.get("spread_away")), num(p.get("proj_total")), _FAIR["spread"], _FAIR["total"], []
        near = lambda k, line: line is not None and num(px.get(k)) == line          # only use a price that belongs to this line
        x = fp.above(mine, sp, S)
        if x is not None:
            d = (fp.dec(px.get("spread_away_price")), fp.dec(px.get("spread_home_price"))) if near("spread_away", sp) else (None, None)
            M.append(("Spread", f"{away} {fmt_line('spread', sp)}", f"{home} {fmt_line('spread', -sp)}", 1 - x, *d, S["w"]))
        x = fp.above(tot, to, T)
        if x is not None:
            d = (fp.dec(px.get("over_price")), fp.dec(px.get("under_price"))) if near("total", to) else (None, None)
            M.append((f"Total {to:g}", "Over", "Under", x, *d, T["w"]))
        x = fp.above(mine, 0, S)
        if x is not None and ml[0] and ml[1] and max(ml) < fp.LONG:
            M.append(("Moneyline", away, home, 1 - x, *ml, S["w"]))
        return fp.table(M) + fp.note(S["n"], " Most of those college games were filled in after they were played.") if M else ""
    except Exception as e:
        print("fair prices skipped:", repr(e)[:160])
        return ""


def models_block(proj, away, home, sp, to, stats=None):
    """The line, what each model says, the side that leans to, and how that model's side has done when it was about this far from the line."""
    import model_calib
    stats = _calib_stats() if stats is None else stats
    rows, sides, good = "", {"s": [], "t": []}, []
    line_ = "border-bottom:1px solid color-mix(in srgb,currentColor 14%,transparent)"
    td, L = f"padding:7px 6px;text-align:right;vertical-align:top;{line_};", "text-align:left;"
    small = lambda t, w='': f"<div style='font-size:12px;opacity:.65{w}'>{html.escape(t)}</div>"
    def lean(v, line, lo, hi, k, src, nm):
        if None in (v, line):
            return ""
        d = round(v - line, 1)
        sides[k].append("" if abs(d) < (1 if k == "s" else 2) else hi if d > 0 else lo)      # the NBA page's cutoffs for a lean
        if d == 0:
            return small("same as the line")
        mk, to_ = "spread" if k == "s" else "total", hi if d > 0 else lo
        bet = f"{to_} {fmt_line('spread', line if to_ == lo else -line or 0)}" if k == "s" else f"{to_.capitalize()} {line:g}"      # the side and number it likes
        band = model_calib._band(abs(d), model_calib.BANDS[mk])
        w, l = (stats.get(f"{mk}|{src}|{band}") or [0, 0])[:2]
        n = w + l
        if n < 30:
            past = f"<span style='opacity:.65'>{w}-{l}, too few</span>" if n else "<span style='opacity:.65'>no record</span>"
        else:
            ok = 100 * w / n >= 52.4
            past = f"<b>{100 * w / n:.0f}%{' \u2713' if ok else ''}</b> <span style='opacity:.65'>({w}-{l})</span>"
            if ok:
                good.append(f"{nm} on {bet}")
        return f"<div style='font-size:13px{';white-space:nowrap' if k == 't' else ''}'>{html.escape(bet)}</div><div style='font-size:13px;white-space:nowrap'>{past}</div>"
    for src, nm in (("ours", "Our model"), ("warren", "WarrenNolan"), ("haslam", "Haslametrics")):
        x = (proj or {}).get(src) or {}
        a, t = num(x.get("spread_away")), num(x.get("proj_total"))
        if a is None and t is None:
            rows += f"<tr><td style='{td}{L}'>{nm}</td><td style='{td}opacity:.65' colspan='2'>no number yet</td></tr>"
            continue
        rows += (f"<tr><td style='{td}{L}'>{nm}</td><td style='{td}'>{'–' if a is None else f'{a:+.1f}'}{lean(a, sp, away, home, 's', src, nm)}</td>"
                 f"<td style='{td}'>{'–' if t is None else f'{t:.1f}'}{lean(t, to, 'under', 'over', 't', src, nm)}</td></tr>")
    if not sides["s"] and not sides["t"] and "no number yet" in rows and rows.count("no number yet") == 3:
        return ""
    end = ""
    if sides["s"] or sides["t"]:
        end = ("Past the 52.4% needed at 1.91: " + ", ".join(good) + "." if good else "None of these has won the 52.4% needed at 1.91.")
    th = f"padding:6px;text-align:right;font-weight:400;opacity:.65;{line_}"
    return (f"<table style='width:100%;border-collapse:collapse;font-size:14px;margin:8px 0 4px'><tr><th style='{th}'></th><th style='{th}'>{html.escape(away)} spread</th><th style='{th}'>Total</th></tr>"
            f"<tr><td style='{td}{L}'><b>The line</b></td><td style='{td}'><b>{'–' if sp is None else fmt_line('spread', sp)}</b></td><td style='{td}'><b>{'–' if to is None else f'{to:g}'}</b></td></tr>{rows}</table>"
            + (f"<p class='sub' style='margin:4px 0 10px'>{html.escape(end)}</p><p class='sub' style='margin:-4px 0 10px;opacity:.8'>Win % = how often that model's side covered the closing line in past games when it was about this far off. \u2713 means past 52.4%, which can still be luck.</p>" if end else ""))


def ends(snaps):
    """(first line, latest line) for a market's snapshots."""
    L = [s["line"] for s in snaps if s.get("line") is not None]
    return (L[0], L[-1]) if L else (None, None)


def presplit_card(slug, bl, teams, tip, projs, tstats, mlstats, spreadstats, pairstats):
    away, home = teams
    blocks = []
    if bl:
        blocks.append(book_block(bl, away, projs, home, tip, tstats))
        blocks.append(total_book_block(bl, away, home, projs, tip, tstats, pairstats))
        blocks.append(ml_book_block(bl, away, home, tip, mlstats))
    blocks = [x for x in blocks if x]
    if not blocks:
        return None
    name = f"{away} @ {home}"
    _sb = system_badges(slug, {}, tip, projs.get(slug), {slug: (away, home)}, {slug: bl})
    return {"tip": tip, "name": name, "html": (
        f'<div class="card" id="{systems.gid(name)}" data-n="{html.escape(name.lower())}" data-tip="{int(tip.timestamp())}" data-flags="0" '
        f'data-rev="0" data-sys="{1 if _sb else 0}" data-day="{(tip.date() - NOW.date()).days}">'
        f'<div class="top"><h2>{html.escape(name)}</h2><div class="bd">{_sb}<span class="badge">Early read</span></div></div>'
        f'<p class="sub">Tip {day_word(tip)} {clock(tip)} ET · ScoresAndOdds has not posted splits yet, '
        'so this is the sportsbook\'s early line only</p>'
        + (models_block(projs.get(slug), away, home, num(bl.get("line_away")), num(bl.get("total"))) + check_first(num(bl.get("line_away")), num(bl.get("total")), num(bl.get("first_line_away")), num(bl.get("first_total")), projs.get(slug), away, home, _calib_stats()) if bl else "")
        + tt_block(slug, {}, tip, projs.get(slug), {slug: (away, home)}, {slug: bl}) + h1_block(slug, tip, {slug: (away, home)}, {slug: bl}) + trend_block(slug, {}, tip, projs.get(slug), {slug: (away, home)}, {slug: bl}) + "".join(blocks) + '</div>')}


SRC_NAMES = {"torvik": "Torvik", "warren": "WarrenNolan", "haslam": "Haslametrics", "ours": "Ours"}


def read_projections():
    """{slug: {source: row}} from projections.csv (numbers are saved before tip-off)."""
    out = {}
    if not os.path.exists(PROJ):
        return out
    for r in csv.DictReader(open(PROJ, encoding="utf-8-sig")):
        out.setdefault(r["slug"], {})[r["source"]] = r
    return out


def models_line(market, ls, a, proj):
    """'Models: Torvik 150 (+4.5) · WarrenNolan 145 (-0.5)' versus the market number."""
    if not proj or not ls or market == "moneyline":
        return ""
    now, parts = ls[-1], []
    for src in ("torvik", "warren", "haslam", "ours"):
        r = proj.get(src)
        if not r:
            continue
        key = "proj_total" if market == "total" else "spread_away"
        v = num(r.get(key))
        if v is None:
            continue
        d = v - now
        shown = f"{v:g}" if market == "total" else f"{v:+g}"
        parts.append(f"{SRC_NAMES[src]} {shown} ({d:+.1f})")
    if not parts:
        return ""
    who = f" for {a}" if market == "spread" else ""
    return (f'<p class="mdl">Models{who}: ' + " · ".join(parts) +
            ' <span class="mn">(+/- = model minus current line)</span></p>')


def num(s):
    m = re.search(r"[-+]?\d+(?:\.\d+)?", s or "")
    return float(m.group()) if m else None


def pct(s):
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


def clock(dt):
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def stamp(dt):
    return f"{dt.strftime('%a')} {clock(dt)}"


def day_word(dt):
    d = (dt.date() - NOW.date()).days
    if d == 0:
        return "Today"
    if d == 1:
        return "Tomorrow"
    return dt.strftime("%a")


ACRONYMS = {"lsu", "smu", "tcu", "usc", "ucf", "ucla", "unlv", "byu", "vcu", "utsa", "unc", "uconn",
            "njit", "uab", "fiu", "fgcu", "siu", "uic", "etsu", "liu", "umbc", "uncw", "utep"}


def pretty(slug):
    def team(p):
        return " ".join(w.upper() if w in ACRONYMS else w.title() for w in p.split("-"))
    return " vs ".join(team(p) for p in re.sub(r"--\d{4}-\d{2}-\d{2}$", "", slug).split("-vs-"))


def read_teams():
    """{slug: (away, home)} from teams.csv (saved from the main page)."""
    try:
        return {r["slug"]: (r["away"], r["home"])
                for r in csv.DictReader(open("teams.csv", encoding="utf-8-sig"))}
    except Exception:
        return {}


def game_title(slug, teams):
    """'Away @ Home' when we know who is home, else the slug-based name."""
    if slug in teams:
        return f"{teams[slug][0]} @ {teams[slug][1]}"
    return pretty(slug)


def fmt_line(market, x):
    if x is None:
        return ""
    if market == "moneyline":
        return decimal_odds(x)
    return f"{x:+g}" if market == "spread" else f"{x:g}"


def decimal_odds(x):
    """American moneyline (+750, -1200) as decimal odds (8.50, 1.08). Saved data stays American."""
    if x is None or x == 0:
        return ""
    return f"{1 + x / 100:.2f}" if x > 0 else f"{1 + 100 / abs(x):.2f}"


def prep(rows):
    out = []
    for r in sorted(rows, key=lambda r: r["t"]):
        b, m = r["bets_a"], r["money_a"]
        out.append({
            "t": r["t"], "a": r["side_a"], "b": r["side_b"], "line": num(r["line_a"]), "line_b": num(r.get("line_b")), "slug": r.get("slug"),
            "bets": b, "money": m,
            "gap": (m - b) if b is not None and m is not None else None,
        })
    return out


def mins(p, c):
    return (c["t"] - p["t"]).total_seconds() / 60


def analyze(market, snaps, tip):
    """Return (flags, notes). Flags use pregame snapshots only."""
    a, b = snaps[-1]["a"], snaps[-1]["b"]
    pre = [s for s in snaps if tip is None or s["t"] < tip]
    pp = [s for s in pre if s["gap"] is not None]
    ls = [s for s in pre if s["line"] is not None]
    flags, notes = [], []

    if market in MOVE_MIN and len(ls) >= 2 and pp:
        delta = ls[-1]["line"] - ls[0]["line"]
        if abs(delta) >= MOVE_MIN[market]:
            toward = a if ((delta < 0) if market == "spread" else (delta > 0)) else b
            other = b if toward == a else a
            lp = pp[-1]
            ob = lp["bets"] if other == a else 100 - lp["bets"]
            om = lp["money"] if other == a else 100 - lp["money"]
            parts = []
            if om >= LEAN_MIN:
                parts.append(f"{om}% of money")
            if parts:
                n = abs(delta)
                flags.append(f"Reverse move: line moved {n:g} pt{'s' if n != 1 else ''} toward "
                             f"{toward}, but {' and '.join(parts)} are on {other}")

    if market in MOVE_MIN:
        fast = None
        for p, c in zip(ls, ls[1:]):
            if mins(p, c) <= FAST_MIN and abs(c["line"] - p["line"]) >= FAST_PTS[market]:
                fast = (p, c)
        if fast:
            p, c = fast
            flags.append(f"Fast move: line went {fmt_line(market, p['line'])} to "
                         f"{fmt_line(market, c['line'])} between {clock(p['t'])} and {clock(c['t'])}")

    if len(pp) >= 2:
        for key, word in (("money", "Money"), ("bets", "Bets")):
            f0, f1 = pp[0][key], pp[-1][key]
            if (f0 - 50) * (f1 - 50) < 0 and abs(f1 - f0) >= FLIP_MIN:
                side = a if f1 > 50 else b
                was = f0 if side == a else 100 - f0
                now = f1 if side == a else 100 - f1
                notes.append(f"{word} flipped to {side}: {was}% to {now}%")

    if pp:
        g = pp[-1]["gap"]
        if abs(g) >= GAP_FLAGS[market]:
            side = a if g > 0 else b
            m = pp[-1]["money"] if side == a else 100 - pp[-1]["money"]
            bt = pp[-1]["bets"] if side == a else 100 - pp[-1]["bets"]
            flags.append(f"Money is {abs(g)} pts ahead of bets on {side}: {m}% of money on {bt}% of bets")

    gs = [s for s in snaps if s["gap"] is not None]
    best = None
    for p, c in zip(gs, gs[1:]):
        d = abs(c["gap"] - p["gap"])
        if d >= JUMP_MIN and (best is None or d > best[0]):
            best = (d, p, c)
    if best:
        _, p, c = best
        notes.append(f"Biggest gap move: {p['gap']:+d} to {c['gap']:+d} "
                     f"{'by' if mins(p, c) > DATA_GAP_MIN else 'at'} {stamp(c['t'])}")

    if market in MOVE_MIN:
        moves = []
        ls_all = [s for s in snaps if s["line"] is not None]
        for p, c in zip(ls_all, ls_all[1:]):
            if c["line"] != p["line"]:
                moves.append(f"{fmt_line(market, p['line'])} to {fmt_line(market, c['line'])} "
                             f"{'by' if mins(p, c) > DATA_GAP_MIN else 'at'} {clock(c['t'])}")
        if moves:
            notes.append("Line moves: " + "; ".join(moves[-3:]))
    return flags, notes


def thin(snaps):
    if len(snaps) <= MAX_POINTS:
        return snaps
    step = math.ceil(len(snaps) / MAX_POINTS)
    keep = []
    for i, s in enumerate(snaps):
        if i % step == 0 or i == len(snaps) - 1 or (i > 0 and s["line"] != snaps[i - 1]["line"]):
            keep.append(s)
    return keep


def ticks(t0, t1):
    dt0, dt1 = datetime.fromtimestamp(t0, ET), datetime.fromtimestamp(t1, ET)
    hours = (t1 - t0) / 3600
    step = next((s for s in (1, 2, 3, 4, 6, 12, 24) if hours / s <= 5), 24)
    cur = dt0.replace(minute=0, second=0, microsecond=0)
    while cur.hour % step != 0 or cur.timestamp() < t0:
        cur += timedelta(hours=1)
        if cur > dt1:
            return []
    out, multi = [], dt0.date() != dt1.date()
    while cur <= dt1:
        h = cur.hour
        lab = f"{h % 12 or 12}{'a' if h < 12 else 'p'}"
        if step >= 24:
            lab = cur.strftime("%a")
        elif multi and (h == 0 or not out):
            lab = cur.strftime("%a") + " " + lab
        out.append((cur.timestamp(), lab))
        cur += timedelta(hours=step)
    return out


def chart(snaps, tip, market, side):
    sn = thin(snaps)
    gs = [s for s in sn if s["gap"] is not None]
    if len(gs) < 2:
        return '<p class="sub">Not enough data for a chart yet.</p>'
    W, X0, X1 = 340, 30, 332
    t0, t1 = sn[0]["t"].timestamp(), sn[-1]["t"].timestamp()
    if t1 - t0 < 600:
        t1 = t0 + 600
    span = t1 - t0

    def sx(t):
        return X0 + (t - t0) / span * (X1 - X0)

    lines = [s for s in sn if s["line"] is not None]
    has_line = market != "moneyline" and len(lines) >= 1
    top1, H1 = 16, (50 if has_line else 0)
    top2 = top1 + (H1 + 14 if has_line else 0)
    H2 = 84
    H = top2 + H2 + 22
    bottom = top2 + H2
    gmax = max(20, math.ceil(max(abs(s["gap"]) for s in gs) / 10) * 10)

    def y2(v):
        return top2 + (gmax - v) / (2 * gmax) * H2

    p = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-label="Line and money minus bets gap for {html.escape(side)}">']

    for a, c in zip(sn, sn[1:]):
        if mins(a, c) > DATA_GAP_MIN:
            xa, xb = sx(a["t"].timestamp()), sx(c["t"].timestamp())
            p.append(f'<rect class="nd" x="{xa:.1f}" y="{top1}" width="{xb - xa:.1f}" height="{bottom - top1}"/>')
            if xb - xa > 46:
                p.append(f'<text class="tk" x="{(xa + xb) / 2:.1f}" y="{bottom - 4}" text-anchor="middle">no data</text>')

    if tip is not None and tip.timestamp() < t1:
        xt = max(X0, sx(tip.timestamp()))
        p.append(f'<rect class="nd" x="{xt:.1f}" y="{top1}" width="{X1 - xt:.1f}" height="{bottom - top1}"/>')
        p.append(f'<line class="tipl" x1="{xt:.1f}" x2="{xt:.1f}" y1="{top1}" y2="{bottom}"/>')
        if X1 - xt > 56:
            p.append(f'<text class="tk" x="{xt + 4:.1f}" y="{top1 + 11}">after tip</text>')

    if has_line:
        vals = [s["line"] for s in lines]
        lo, hi = min(vals) - 1, max(vals) + 1

        def y1(v):
            return top1 + (hi - v) / (hi - lo) * H1
        d = ""
        for i, s in enumerate(lines):
            x, y = sx(s["t"].timestamp()), y1(s["line"])
            d += f"M{x:.1f} {y:.1f}" if i == 0 else f"H{x:.1f}V{y:.1f}"
        p.append(f'<path class="ll" d="{d}"/>')
        p.append(f'<text class="tx" x="{X0}" y="11">first {fmt_line(market, vals[0])}</text>')
        p.append(f'<text class="tx" x="{X1}" y="11" text-anchor="end">now {fmt_line(market, vals[-1])}</text>')

    p.append(f'<line class="zl" x1="{X0}" x2="{X1}" y1="{y2(0):.1f}" y2="{y2(0):.1f}"/>')
    for v, lab in ((gmax, f"+{gmax}"), (0, "0"), (-gmax, f"-{gmax}")):
        p.append(f'<text class="tk" x="0" y="{y2(v) + 4:.1f}">{lab}</text>')

    d, prev = "", None
    for s in sn:
        if s["gap"] is None:
            prev = None
            continue
        brk = prev is None or mins(prev, s) > DATA_GAP_MIN
        d += f"{'M' if brk else 'L'}{sx(s['t'].timestamp()):.1f} {y2(s['gap']):.1f}"
        prev = s
    p.append(f'<path class="gl" d="{d}"/>')

    prev = None
    for s in sn:
        if prev is not None:
            x = sx(s["t"].timestamp())
            if has_line and s["line"] is not None and prev["line"] is not None and s["line"] != prev["line"]:
                p.append(f'<line class="mv" x1="{x:.1f}" x2="{x:.1f}" y1="{top1}" y2="{bottom}"/>')
                if s["gap"] is not None:
                    p.append(f'<circle class="dot" cx="{x:.1f}" cy="{y2(s["gap"]):.1f}" r="3.5"/>')
            if s["gap"] is not None and prev["gap"] is not None and abs(s["gap"] - prev["gap"]) >= JUMP_MIN:
                p.append(f'<circle class="ring" cx="{x:.1f}" cy="{y2(s["gap"]):.1f}" r="6"/>')
        prev = s

    for t, lab in ticks(t0, t1):
        p.append(f'<text class="tk" x="{sx(t):.1f}" y="{H - 4}" text-anchor="middle">{lab}</text>')
    p.append("</svg>")
    return "".join(p)


def ml_cell(s, side):
    """'IONA +750 / BRY -1200' for a moneyline snapshot, or '-' when no odds were saved."""
    if s["line"] is None:
        return "-"
    out = f"{side} {fmt_line('moneyline', s['line'])}"
    if s.get("line_b") is not None:
        out += f" / {html.escape(str(s['b']))} {fmt_line('moneyline', s['line_b'])}"
    return out


def history(market, snaps, side=""):
    side = html.escape(side)
    pre = {"total": "O/U ", "spread": f"{side} "}.get(market, "")
    rows, last_key = [], None
    for s in snaps:
        key = (s["line"], s["bets"], s["money"])
        if key != last_key:
            rows.append(s)
            last_key = key
    rows = rows[-HIST_ROWS:][::-1]
    body = "".join(
        f"<tr><td>{stamp(s['t'])}</td><td>{ml_cell(s, side) if market == 'moneyline' else ((pre + fmt_line(market, s['line'])) if s['line'] is not None else '-')}</td>"
        f"<td>{s['bets'] if s['bets'] is not None else '-'}</td>"
        f"<td>{s['money'] if s['money'] is not None else '-'}</td>"
        f"<td>{'%+d' % s['gap'] if s['gap'] is not None else '-'}</td></tr>" for s in rows)
    return ('<details><summary>History (changes only)</summary><table><tr><th>Time</th><th>Line</th>'
            f'<th>{side} bets %</th><th>{side} money %</th><th>Gap</th></tr>{body}</table></details>')


def read_tagstats():
    try:
        import json
        return json.load(open("docs/tagstats.json", encoding="utf-8")).get("stats", {})
    except Exception:
        return {}


def opp_gapmid_chip(c, t, st):
    """Spread only: the other side of 'money outweighs bets by 10-19' (the money side has covered under half the time).
    Counts only, the same games seen from the other team. Returns '' when there are no graded games."""
    import glance as _g
    mw = ml_ = fw = fl = 0
    per = []
    for d in tg.DIRS["spread"]:
        w, l, _ = st.get(f"spread|gap|gapmid|{d}", [0, 0, 0])
        f1, f2, _ = st.get(f"spread|gap|gapmid|{d}|F", [0, 0, 0])
        mw, ml_, fw, fl = mw + w, ml_ + l, fw + f1, fl + f2
        if w + l:
            per.append(f"when the money side was the {d.lower()}: the other side {l}-{w} ({100 * l / (w + l):.0f}%)")
    n = mw + ml_
    if not n:
        return ""
    opp = c["b"] if t["side_a"] else c["a"]
    odir = "underdog" if t["dir"] == "Favorite" else ("favorite" if t["dir"] == "Underdog" else "pick'em")
    lo, hi = _g.wilson(ml_, mw)
    hist = f"vs close {ml_}-{mw} \u00b7 {100 * ml_ / n:.0f}%"
    if fw + fl:
        hist += f" \u00b7 vs first {fl}-{fw} \u00b7 {100 * fl / (fw + fl):.0f}%"
    if n < 30:
        hist += " \u00b7 small sample"
    body = (f"{html.escape(str(t['team']))} holds the money lead here (money 10-19 points above bets). In past spread games with that "
            f"gap, that money side covered {mw}-{ml_}, so the other side covered {ml_}-{mw} ({100 * ml_ / n:.0f}%, 95% range "
            f"{lo:.0f}-{hi:.0f}%). Break-even at -110 is 52.4%. " + " \u00b7 ".join(per) + ". "
            "This group was picked from the report because its record stood out, among many groups checked, so part of the gap "
            "may be luck. It is the same games seen from the other team, not a separate test.")
    return (f'<details class="tgd"><summary class="tg">\U0001F501 Other side of money 10-19 above bets \u2192 {html.escape(str(opp))} ({odir})'
            f'<small> {hist}</small></summary><div class="tgx">{body}</div></details>')


def tag_chips(market, snaps, tip, tstats, proj=None):
    """Icon chips for the card tags on this game-market. Tap a chip to see its record by what the line did."""
    c = tg.classify(market, snaps, tip, proj)
    if not c:
        return ""
    st = tstats or {}
    out = ""
    for t in c["tags"]:
        if t["code"] == "gapmid" and market == "spread":
            try:
                out += opp_gapmid_chip(c, t, st)
            except Exception:
                pass
            continue
        if not t["card"]:
            continue
        code = t["code"]
        _, icon, short, meaning = tg.TAGS[code][:4]
        w, l, p = st.get(t["key"], [0, 0, 0])
        n = w + l
        if n:
            hist = f"vs close {w}-{l}" + (f"-{p}" if p else "") + f" · {100 * w / n:.0f}%"
            bw, bl, _ = st.get(f"{market}|base|-|{t['dir']}", [0, 0, 0])
            if bw + bl:
                hist += f" · base {100 * bw / (bw + bl):.0f}%"
            fw, fl, fp = st.get(t["key"] + "|F", [0, 0, 0])
            if fw + fl:
                hist += f" · vs first {fw}-{fl} · {100 * fw / (fw + fl):.0f}%"
            if n < 30:
                hist += " · small sample"
        else:
            hist = "no graded games yet"
        parts = []
        if market == "total":
            up = t["dir"] == "Over"
            rtexts = (("toward", f"total moved {'up' if up else 'down'} (toward the {t['dir']})"),
                      ("away", f"total moved {'down' if up else 'up'} (away from the {t['dir']})"),
                      ("flat", "total didn't move enough"))
        else:
            rtexts = (("toward", f"line moved toward {t['team']}"), ("away", f"line moved away from {t['team']}"),
                      ("flat", "line didn't move enough"))
        for rel, text in rtexts:
            rw, rl, _ = st.get(f"{t['key']}|{rel}", [0, 0, 0])
            fw2, fl2, _ = st.get(f"{t['key']}|{rel}|F", [0, 0, 0])
            if not (rw + rl) and code in ("reverse", "crowd", "fast"):
                continue                                   # these tags always follow a move, so the other rows are always empty
            seg = f"{text}: {rw}-{rl}" if rw + rl else f"{text}: none yet"
            if rw + rl:
                seg += f"{_pc(rw, rl)} (vs first {fw2}-{fl2}{_pc(fw2, fl2)})"
            parts.append(f"<b>{seg}</b>" if rel == t["rel"] else seg)
        # fixed slices of this tag, with the slice this game falls in shown in bold
        for dim, labels in tg.seg_dims(code, market):
            cur = t.get("seg", {}).get(dim)
            if cur is None:
                continue
            bits = []
            for lab in labels:
                sw, sl, _ = st.get(f"{t['key']}|s|{dim}|{lab}", [0, 0, 0])
                fw3, fl3, _ = st.get(f"{t['key']}|s|{dim}|{lab}|F", [0, 0, 0])
                txt = f"{html.escape(tg.lab_text(lab))}: {sw}-{sl}" if sw + sl else f"{html.escape(tg.lab_text(lab))}: none yet"
                if sw + sl:
                    txt += f"{_pc(sw, sl)} (vs first {fw3}-{fl3}{_pc(fw3, fl3)})"
                bits.append(f"<b>{txt}</b>" if lab == cur else txt)
            parts.append(f"<span class='sg'><i>{html.escape(tg.dim_text(dim))}</i> " + " · ".join(bits) + "</span>")
        opp_line = ""
        try:
            if n:
                if market == "total":
                    opp_name = "Under" if t["dir"] == "Over" else "Over"
                else:
                    opp_name = str(c["b"] if t["side_a"] else c["a"])
                ow, ol = l, w
                opp_line = (f"<b>Same games, other side ({html.escape(opp_name)}):</b> covered {ow}-{ol} \u00b7 {100 * ow / n:.0f}%"
                            + (f" (vs first {fl}-{fw} \u00b7 {100 * fl / (fw + fl):.0f}%)" if fw + fl else "")
                            + (" \u00b7 small sample" if n < 30 else "") + "<br>")
        except Exception:
            opp_line = ""
        who = "" if market == "total" else f" → {html.escape(str(t['team']))}"
        det = f" ({html.escape(t['detail'])})" if t["detail"] else ""
        cls = "tg rv" if code == "reverse" else "tg"
        out += (f'<details class="tgd"><summary class="{cls}" title="{html.escape(meaning)}">{icon} {html.escape(short)} · '
                f'{html.escape(t["dir"])}{who}{det}<small> {hist}</small></summary>'
                f'<div class="tgx">{opp_line}{html.escape(t["why"]) + "<br>" if t["why"] else ""}{" · ".join(parts[:3])}'
                f'{"".join("<br>" + x for x in parts[3:])}</div></details>')
    return f'<div class="tgs">{out}</div>'


def _pc(w, l):
    return f" \u00b7 {100 * w / (w + l):.0f}%" if w + l else ""


def _calib_stats():
    try:
        import model_calib
        return model_calib.read_stats()
    except Exception:
        return {}


def add_note(blk, note):
    """Insert a small note just before the closing </div> of a market block."""
    if not note or "</div>" not in blk:
        return blk
    head, _, tail = blk.rpartition("</div>")
    return head + note + "</div>" + tail


def book_check(market, snaps, bl, away):
    """Flag a 1+ point gap between ESPN's sportsbook line and ScoresAndOdds (a rough stale-line check)."""
    cur = next((s for s in reversed(snaps) if s["line"] is not None), None)
    if not cur or not bl:
        return ""
    other = num(bl.get("line_away")) if market == "spread" else num(bl.get("total"))
    if other is None or abs(other - cur["line"]) < 1:
        return ""
    who = html.escape(bl.get("provider") or "a sportsbook")
    if market == "spread":
        a = html.escape(away)
        here, there = f"{a} {fmt_line('spread', cur['line'])}", f"{a} {fmt_line('spread', other)}"
    else:
        here, there = fmt_line("total", cur["line"]), fmt_line("total", other)
    return (f'<p class="sides">Line check: ESPN ({who}) shows {there}, ScoresAndOdds shows {here} '
            f'({abs(other - cur["line"]):g} apart). Different books move at different times.</p>')


def ml_notes(snaps, tip, names, stats):
    try:
        import ml_report
        chips = ml_report.game_chips(snaps, tip, names[0], names[1], stats)
    except Exception:
        return ""
    if not chips:
        return ""
    return ('<p class="sides"><b>Moneyline records</b> (tap a team to open; <a href="report.html#moneyline">full report</a>)</p>'
            f'<div class="tgs">{chips}</div>')


def price_note(market, slug, teams, tip):
    """Decimal prices from prices.csv: current price on each side and the opening line with its price. Counts nothing, just shows them."""
    try:
        import prices
        r = prices.read_prices().get(slug)
        tm = teams.get(slug)
        if not r or not tm:
            return ""
        dec = lambda p: (lambda v: f"{v:.2f}" if v else "?")(prices.decimal(p))
        f = lambda x: "" if x in (None, "") else float(x)
        if market == "spread":
            a = f(r.get("spread_away"))
            if a == "":
                return ""
            sg = lambda x: f"{x:+g}"
            s = (f"Prices (decimal): {html.escape(tm[0])} {sg(a)} at {dec(r.get('spread_away_price'))} \u00b7 "
                 f"{html.escape(tm[1])} {sg(-a)} at {dec(r.get('spread_home_price'))}")
            o = f(r.get("open_spread_away"))
            if o != "" and r.get("open_spread_side"):
                side_home = r["open_spread_side"] == "home"
                nm, ln = (tm[1], -o) if side_home else (tm[0], o)
                s += f" \u00b7 opened {html.escape(nm)} {sg(ln)} at {dec(r.get('open_spread_price'))}"
        else:
            t = f(r.get("total"))
            if t == "":
                return ""
            s = f"Prices (decimal): Over {t:g} at {dec(r.get('over_price'))} \u00b7 Under {t:g} at {dec(r.get('under_price'))}"
            o = f(r.get("open_total"))
            if o != "" and r.get("open_total_side"):
                s += f" \u00b7 opened {r['open_total_side'].title()} {o:g} at {dec(r.get('open_total_price'))}"
        return f"<p class='sides'>{s}</p>"
    except Exception:
        return ""


def system_badges(slug, mk, tip, proj, teams, booklines):
    """Top-right badges for systems this game fits (or may fit). Spread close from the splits rows, else the ESPN book line."""
    try:
        import systems, prices
        tm = teams.get(slug)
        if not tm:
            return ""
        close = None
        if "spread" in mk:
            c = tg.classify("spread", prep(mk["spread"]), tip, proj)
            close = c["close"] if c else None
        bl = booklines.get(slug) or {}
        if close is None and bl.get("line_away") not in (None, ""):
            close = float(bl["line_away"])
        fit, part = [], []
        for short, st, miss in systems.badges(systems.read_stats(), close, tm[0], tm[1], bl.get("conf"), prices.read_prices().get(slug)):
            (fit if st == "fit" else part).append((short, miss))
        out = ""
        if fit:
            out += '<span class="badge sys">\U0001F4CB ' + " ".join(s for s, _ in fit) + '</span>'
        if part:
            out += '<span class="badge syp">\U0001F4CB ' + " ".join(s + "?" for s, _ in part) + '</span>'
        return out
    except Exception:
        return ""


def system_line(slug, mk, tip, proj, teams, booklines):
    """One line under the game header: the systems this game fits, each with the source win % and our forward record."""
    try:
        import systems, prices
        tm = teams.get(slug)
        if not tm:
            return ""
        close = None
        if "spread" in mk:
            c = tg.classify("spread", prep(mk["spread"]), tip, proj)
            close = c["close"] if c else None
        bl = booklines.get(slug) or {}
        if close is None and bl.get("line_away") not in (None, ""):
            close = float(bl["line_away"])
        stats = systems.read_stats()
        bd = systems.badges(stats, close, tm[0], tm[1], bl.get("conf"), prices.read_prices().get(slug))
        if not bd:
            return ""
        parts = [f"<b>{s}</b>{'' if st == 'fit' else '?'} <small>{systems.pc_text(stats, s)}</small>" for s, st, _ in bd]
        nfit = sum(1 for _, st, _ in bd if st == "fit")
        return ('<p class="sysl">\U0001F4CB ' + " ".join(parts)
                + (f' \u00b7 fits {nfit} systems' if nfit > 1 else "") + "</p>")
    except Exception:
        return ""


_TR = {}


def _trend_ctx():
    """Season log and the next-game history of every trend type, built once. None when season_games.csv does not exist yet."""
    if "v" not in _TR:
        _TR["v"] = None
        try:
            import trends
            hist, names = trends.load()
            if hist:
                stats = trends.backtest(hist)
                trends.save_stats(stats)
                _TR["v"] = (trends, hist, names, stats)
        except Exception as e:
            print("trends skipped:", repr(e)[:150])
    return _TR["v"]


_HL = {}


def _halflines():
    if "v" not in _HL:
        _HL["v"] = {}
        try:
            for r in csv.DictReader(open("halflines.csv", encoding="utf-8-sig")):
                _HL["v"][r["slug"]] = r
        except Exception:
            pass
    return _HL["v"]


def tt_block(slug, mk, tip, proj, teams, booklines):
    """One line: implied team totals for the game and the first half, worked out from the spread and total (not posted prices)."""
    try:
        tm = teams.get(slug)
        if not tm:
            return ""
        bl = booklines.get(slug) or {}
        sp = tot = None
        if mk and "spread" in mk:
            c = tg.classify("spread", prep(mk["spread"]), tip, proj)
            sp = c["close"] if c else None
        if mk and "total" in mk:
            c = tg.classify("total", prep(mk["total"]), tip, proj)
            tot = c["close"] if c else None
        if sp is None and bl.get("line_away") not in (None, ""):
            sp = float(bl["line_away"])
        if tot is None and bl.get("total") not in (None, ""):
            tot = float(bl["total"])
        if sp is None or tot is None:
            return ""
        a, h = (tot - sp) / 2, (tot + sp) / 2
        txt = f'{html.escape(tm[0])} {a:.1f} \u00b7 {html.escape(tm[1])} {h:.1f}'
        hl = _halflines().get(slug) or {}
        h1s, h1t = num(hl.get("h1_spread_away")), num(hl.get("h1_total"))
        if h1s is not None and h1t is not None:
            h1 = (f'1st half (posted 1H line, spread {h1s:+g}, total {h1t:g}): '
                  f'{html.escape(tm[0])} {(h1t - h1s) / 2:.1f} \u00b7 {html.escape(tm[1])} {(h1t + h1s) / 2:.1f}')
        else:
            h1 = f'1st half (estimated, 47% of the game): {html.escape(tm[0])} {a * 0.4696:.1f} \u00b7 {html.escape(tm[1])} {h * 0.4696:.1f}'
        return (f'<p class="ttr"><b>Implied team totals</b> <small>(worked out from the spread and total, not a posted price)</small><br>'
                f'Game (spread {sp:+g}, total {tot:g}): {txt}<br>{h1}</p>')
    except Exception:
        return ""


def h1_block(slug, tip, teams, booklines):
    """First-half context: each team's 1H points scored and allowed, same-venue split, and the gap to its own estimated 1H lines."""
    try:
        ctx = _trend_ctx()
        tm = teams.get(slug)
        if not ctx or not tm or not tip:
            return ""
        trends, hist, names, stats = ctx
        bl = booklines.get(slug) or {}
        c = trends.h1_context(hist, names, tm[0], tm[1], tip.strftime("%Y-%m-%d"), neutral=bl.get("neutral") == "1", stats=stats)
        if not c or not c["league"]:
            return ""
        rows = []
        for side, team, venue in (("away", tm[0], "away"), ("home", tm[1], "home")):
            d = c[side]
            if d["n"] == 0:
                continue
            small = lambda k: " (small sample)" if k < 10 else ""
            line = f'{html.escape(team)}: {d["scored"]:.1f} scored, {d["allowed"]:.1f} allowed in {d["n"]} games{small(d["n"])}'
            if d["vn"]:
                line += f'; {venue}: {d["vscored"]:.1f} scored, {d["vallowed"]:.1f} allowed in {d["vn"]}{small(d["vn"])}'
                if d["form"]:
                    line += f' (last {len(d["form"])}: ' + ", ".join(f"{x:g}" for x in d["form"]) + ")"
            if d["gn"]:
                line += f'; vs its own est. 1H lines: {d["gap"]:+.1f} on average, over in {d["over"]} of {d["gn"]}{small(d["gn"])}'
            a = d.get("adj")
            if a:
                line += (f'<br><b>Matchup vs the 1H line:</b> {html.escape(team)} scoring {a[0]:+.1f} vs its own lines, '
                         f'the opponent allowing {a[1]:+.1f} vs its lines, together <b>{a[2]:+.1f}</b>')
                hh = d.get("adj_hist")
                if hh and hh[1]:
                    line += (f' \u00b7 history: when the combined gap was {d["adj_label"]}, the team went over its est. 1H line '
                             f'{100 * hh[0] / hh[1]:.0f}% ({hh[1]} games)')
            else:
                line += "<br><b>Matchup vs the 1H line:</b> fewer than 6 games with lines for one of the teams"
            rows.append(f"<li>{line}</li>")
        if not rows:
            return ""
        return (f'<details class="trd"><summary>\U0001F552 1st-half context (league average {c["league"]:.1f} per team)</summary><ul>'
                + "".join(rows) + "</ul>"
                + '<p class="mln">1H points this season, each team\'s games only, from final half scores. '
                  'The estimated 1H line is 47% of each game\'s implied team total (the posted 1H lines were not saved for past games). '
                  'Matchup gap = the team\'s average 1H points above or below its own estimated 1H lines (last 10) plus how far above or below its lines the opponent\'s 1H defense has run (last 10); positive means more points than the lines expected. It is measured against each game\'s own line, so strong and weak schedules are already priced in. Records only.</p></details>')
    except Exception:
        return ""


def trend_block(slug, mk, tip, proj, teams, booklines):
    """Collapsed 'Trends' list for a game: each team's streaks (80%+ over 5+ games) with what such streaks did next, historically."""
    try:
        ctx = _trend_ctx()
        tm = teams.get(slug)
        if not ctx or not tm or not tip:
            return ""
        trends, hist, names, stats = ctx
        bl = booklines.get(slug) or {}
        close = None
        if mk and "spread" in mk:
            c = tg.classify("spread", prep(mk["spread"]), tip, proj)
            close = c["close"] if c else None
        if close is None and bl.get("line_away") not in (None, ""):
            close = float(bl["line_away"])
        res = trends.for_game(hist, names, stats, tm[0], tm[1], tip.strftime("%Y-%m-%d"), close, neutral=bl.get("neutral") == "1")
        if not res:
            return ""
        na = sum(1 for r in res if r["side"] == "away")
        parts = []
        for side, team in (("away", tm[0]), ("home", tm[1])):
            rows = [r for r in res if r["side"] == side]
            if rows:
                parts.append(f'<p class="trh">{html.escape(team)}</p><ul>' + "".join(
                    f'<li>{html.escape(r["text"])} <small>({100 * ((r["n"] - r["hits"]) if r["kind"] == "cold" else r["hits"]) // r["n"]}%) \u00b7 history: {html.escape(trends.past_text(r))}</small></li>'
                    for r in rows) + "</ul>")
        return (f'<details class="trd"><summary>\U0001F4C8 Trends: {html.escape(tm[0])} {na} \u00b7 {html.escape(tm[1])} {len(res) - na}</summary>'
                + "".join(parts)
                + '<p class="mln">Streaks of 80%+ (or 20% or less for wins and covers) over 5+ games, 3+ against this opponent. '
                  'History = over every past game, how a team did in that same market in its next game when that kind of streak was on. '
                  'Team-total streaks use implied totals (1H is an estimate). Records only. Many streak types are checked every day, so some will show by chance.</p></details>')
    except Exception:
        return ""



def signal_strip(glance_html):
    """Chips built from the 'at a glance' tables: each view that fired for this game, with its past win %."""
    try:
        out = ""
        for gm in re.finditer(r"<p class='gm'><b>(Spread|Total|Moneyline)[^<]*</b>.*?(?=<p class='gm'>|<p class=\"mln\">|$)", glance_html, re.S):
            mkt = gm.group(1)
            for r in re.finditer(r"<tr><td class='l'>(.*?)</td><td class='l'>(.*?)</td><td>(.*?)</td><td><b>(.*?)</b></td></tr>", gm.group(0), re.S):
                label, side, rec, pc = (re.sub(r"<[^>]+>", "", x).strip() for x in r.groups())
                n = re.search(r"\((\d+) games", rec)
                nn = f" ({n.group(1)})" if n else ""
                out += f'<span class="tg" title="{html.escape(rec)}">{mkt[:3]} \u00b7 {label} \u2192 {side} <b>{pc}</b>{nn}</span>'
        return f'<div class="tgs sig">{out}</div>' if out else ""
    except Exception:
        return ""


def system_notes(slug, snaps, tip, proj, teams, booklines):
    try:
        import systems
        c = tg.classify("spread", snaps, tip, proj)
        if not c:
            return ""
        tm = teams[slug]
        import prices
        return systems.card_note(systems.read_stats(), c["close"], tm[0], tm[1], (booklines.get(slug) or {}).get("conf"),
                                 prices.read_prices().get(slug))
    except Exception:
        return ""


def pair_notes(market, snaps, tip, proj, stats):
    try:
        import model_pair
        c = tg.classify(market, snaps, tip, proj)
        ch = model_pair.chip(market, c, proj, stats, (snaps[-1].get('a'), snaps[-1].get('b')))
        return f'<div class="tgs">{ch}</div>' if ch else ""
    except Exception:
        return ""


def calib_notes(market, snaps, tip, proj, stats):
    try:
        import model_calib
        c = tg.classify(market, snaps, tip, proj)
        ch = model_calib.chip(market, c, proj, stats, (snaps[-1].get('a'), snaps[-1].get('b')))
        return f'<div class="tgs">{ch}</div>' if ch else ""
    except Exception:
        return ""


def spread_notes(snaps, tip, proj, stats):
    try:
        import spread_report
        cs = tg.classify("spread", snaps, tip, proj)
        ch = spread_report.game_chip(cs, stats)
    except Exception:
        return ""
    if not ch:
        return ""
    return f'<div class="tgs">{ch}</div>'


def market_block(market, label, snaps, tip, proj=None, tstats=None):
    flags, notes = analyze(market, snaps, tip)
    last = snaps[-1]
    a, b = html.escape(last["a"]), html.escape(last["b"])
    ls = [s["line"] for s in snaps if s["line"] is not None]
    line_txt = ""
    if market == "moneyline" and ls:
        first, now = ls[0], ls[-1]
        line_txt = (f"{a} {fmt_line(market, first)} to {fmt_line(market, now)}" if first != now
                    else f"{a} {fmt_line(market, now)}")
    if market != "moneyline" and ls:
        first, now = ls[0], ls[-1]
        if market == "spread":
            line_txt = f"{a} {fmt_line(market, first)} to {fmt_line(market, now)}" if first != now \
                else f"{a} {fmt_line(market, now)}"
        else:
            line_txt = f"{fmt_line(market, first)} to {fmt_line(market, now)}" if first != now \
                else f"{fmt_line(market, now)}"
    cur = next((s for s in reversed(snaps) if s["gap"] is not None), None)
    now_row = ""
    if cur:
        now_row = (f'<p class="now">Now on {a}: bets {cur["bets"]}% · money {cur["money"]}% · '
                   f'gap {cur["gap"]:+d}</p>')
    else:
        now_row = '<p class="now">Percentages not shown for the latest snapshot (a side is under about 5%).</p>'
    if market == "moneyline" and last.get("line") is not None:
        lb = f' · {b} {fmt_line(market, last["line_b"])}' if last.get("line_b") is not None else ""
        now_row += f'<p class="now">Odds now: {a} {fmt_line(market, last["line"])}{lb} (price shown on ScoresAndOdds)</p>'
    now_row += models_line(market, ls, a, proj)
    now_row += tag_chips(market, snaps, tip, tstats, proj)
    chips = "".join(f'<p class="flag">{html.escape(x)}</p>' for x in flags)
    chips += "".join(f'<p class="chip">{html.escape(x)}</p>' for x in notes)
    return len(flags), any(x.startswith("Reverse") for x in flags), (
        f'<div class="mk"><p class="h">{label}<span class="lnx">{line_txt}</span></p>'
        f'<p class="sides">Gap = money % minus bets % for {a} (vs {b})</p>{now_row}'
        f'{chart(snaps, tip, market, last["a"])}{chips}{history(market, snaps, last["a"])}</div>')


CSS = """
:root{--bg:#f6f6f4;--card:#fff;--text:#1c1c1a;--text2:#5d5d58;--muted:#8a8a85;--line:#e3e3df;--accent:#2f6fd6;--warn:#8a5a00;--warnbg:#fbf0d9;--nd:#ececea}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1e;--text:#f5f5f2;--text2:#d8d8d3;--muted:#bcbcb7;--line:#4a4a47;--accent:#6aa0f0;--warn:#f0c56a;--warnbg:#3a2f14;--nd:#292928}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}
main{max-width:520px;margin:0 auto;padding:16px}
h1{font-size:18px;font-weight:500;margin:0}.sub{color:var(--muted);font-size:12px;margin:2px 0 8px}
.warn{background:var(--warnbg);color:var(--warn);padding:8px 12px;border-radius:8px;font-size:13px;margin:0 0 12px}
.ctl{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;margin:0 0 8px}
.ctl input[type=search]{flex:1 1 100%;min-width:0;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--text);font-size:15px}
.ctl label{font-size:13px;color:var(--muted);white-space:nowrap}
.seg{display:flex;gap:8px;margin:0 0 12px;align-items:center;font-size:13px;color:var(--muted)}
.seg button{font:inherit;padding:4px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--text2)}
.seg button.on{background:var(--text);color:var(--bg);border-color:var(--text)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:0 0 12px}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.card h2{font-size:15px;font-weight:500;margin:0}.bd{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}.badge.rev{background:var(--accent);color:var(--bg)}.badge.sys{background:#2d6a4f;color:#fff}.badge.syp{background:transparent;color:var(--muted);border:1px dashed var(--muted)}.badge{font-size:11px;background:var(--warnbg);color:var(--warn);padding:2px 8px;border-radius:8px;white-space:nowrap}
.mk{border-top:1px solid var(--line);margin-top:10px;padding-top:8px}
.h{font-size:13px;font-weight:500;margin:0;display:flex;justify-content:space-between;gap:8px}.lnx{font-weight:400;color:var(--text2)}
.tgd{margin:0}.tgd summary{list-style:none;cursor:pointer}.tgd summary::-webkit-details-marker{display:none}.tgx{font-size:11px;color:var(--text2);margin:3px 4px 0}.tgx .sg{display:block;margin-top:3px}.tgx .sg i{font-style:normal;color:var(--text3,var(--text2));text-decoration:underline dotted}
.mlt{width:100%;border-collapse:collapse;font-size:11px;margin-top:4px}.mlt th,.mlt td{padding:2px 4px;text-align:right;border-top:1px solid var(--line)}.mlt th.l,.mlt td.l{text-align:left}.mln{font-size:10px;color:var(--muted);margin:4px 0 0}.tpr{background:var(--nd);border-radius:10px;padding:8px 12px;margin:0 0 12px;font-size:12px;color:var(--text2)}.tpr summary{font-size:13px;font-weight:600;color:var(--text);cursor:pointer}.tpr .tgrp{border-top:1px solid var(--line);margin-top:6px;padding-top:4px}.tpr .tn{margin:2px 0}#up{position:fixed;right:14px;bottom:18px;z-index:50;padding:10px 14px;border:1px solid var(--line);border-radius:999px;background:var(--text);color:var(--card);font-size:14px;font-weight:600;box-shadow:0 2px 8px rgba(0,0,0,.25);opacity:0;pointer-events:none;transition:opacity .2s}#up.show{opacity:.92;pointer-events:auto}.tpr .tgrp>summary{font-size:12px;font-weight:400;color:var(--text2);cursor:pointer}.tpr a.gl{color:inherit;text-decoration:underline dotted}.card.hl{outline:2px solid var(--text2);outline-offset:2px}.card{scroll-margin-top:8px}.tpr ul{margin:2px 0 2px 16px;padding:0}.tpr li{margin:2px 0}.tpr small{color:var(--muted);font-size:10px}.tpr b{color:var(--text)}.glance{background:var(--nd);border-radius:8px;padding:8px 10px;margin:6px 0 8px;font-size:12px;color:var(--text2)}.glance .gh{margin:0 0 4px;font-size:12px;font-weight:600;color:var(--text)}.glance .gm{margin:8px 0 2px}.glance small{color:var(--muted);font-size:10px}.glance .gt{width:100%;border-collapse:collapse;font-size:11px}.glance .gt th,.glance .gt td{padding:2px 4px;text-align:right;border-top:1px solid var(--line);vertical-align:top}.glance .gt th.l,.glance .gt td.l{text-align:left}.glance .gt th{font-weight:500;color:var(--muted);font-size:10px}.glance b{color:var(--text)}
.trd{margin:4px 0}.trd>summary{cursor:pointer;font-size:13px;color:var(--text2)}.trd ul{margin:2px 0 6px;padding-left:18px}.trd li{font-size:13px;margin:2px 0}.trd small{color:var(--muted)}.ttr{margin:4px 0;font-size:13px;color:var(--text2)}.ttr small{color:var(--muted)}.trh{font-weight:600;margin:6px 0 0;font-size:13px}
.sysl{font-size:12px;color:var(--text2);margin:2px 0 4px}.sysl small{color:var(--muted)}.sig{margin:2px 0 2px}.sig .tg{font-size:11px;padding:2px 7px}.dt>summary{font-size:13px;color:var(--text2);padding:8px 0 2px;margin-top:8px;border-top:1px solid var(--line)}.skey{border-top:1px solid var(--line);margin-top:6px;padding-top:4px}.skey>summary{font-size:12px;color:var(--text2)}
.tgs{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 2px}.tg{font-size:12px;border:1px solid var(--line);border-radius:10px;padding:3px 9px;color:var(--text2);background:var(--bg)}.tg.rv{border-color:var(--accent)}.tg small{display:block;color:var(--muted);font-size:11px}
.mdl{font-size:12px;color:var(--text2);margin:2px 0 4px} .mn{opacity:.6;font-size:.85em}.sides{font-size:11px;color:var(--muted);margin:0}.sides a{color:inherit;text-decoration:underline}.now{font-size:12px;color:var(--text2);margin:2px 0 4px}
.sbs{margin:8px 0 2px}.sbh{font-size:13px;margin:12px 0 2px;display:flex;justify-content:space-between;gap:8px}.sbh b{font-weight:600}.sbh span{color:var(--text2);text-align:right;white-space:nowrap}.sb{display:grid;grid-template-columns:44px minmax(40px,auto) 1fr minmax(40px,auto);gap:7px;align-items:center;font-size:12px;color:var(--text2);margin:3px 0}.sb u{display:block;height:7px;border-radius:4px;background:color-mix(in srgb,var(--muted) 32%,transparent);overflow:hidden}.sb u.x{background:none}.sb u s{display:block;height:100%;background:var(--accent)}.sb em{font-style:normal;text-align:right}.sbn{font-size:12px;color:var(--muted);margin:6px 0 0}
svg{display:block}.nd{fill:var(--nd)}.zl{stroke:var(--muted);stroke-dasharray:3 3}.gl{fill:none;stroke:var(--accent);stroke-width:2}
.ll{fill:none;stroke:var(--text);stroke-width:1.5}.mv{stroke:var(--warn);stroke-dasharray:2 3}.tipl{stroke:var(--muted);stroke-dasharray:2 3}
.dot{fill:var(--warn)}.ring{fill:none;stroke:var(--accent);stroke-width:1.5}.tk{fill:var(--muted);font-size:11px}.tx{fill:var(--text2);font-size:11px}
.flag{font-size:12px;background:var(--warnbg);color:var(--warn);padding:4px 8px;border-radius:6px;margin:6px 0 0}
.chip{font-size:12px;background:var(--bg);color:var(--text2);padding:4px 8px;border-radius:6px;margin:6px 0 0}
details{margin-top:6px}summary{font-size:12px;color:var(--muted);cursor:pointer}
table{width:100%;border-collapse:collapse;font-size:12px;margin-top:4px}th,td{text-align:left;padding:2px 4px;border-bottom:1px solid var(--line)}
.note{font-size:12px;color:var(--muted);margin:16px 0 0}
/* readability: slightly larger small print; the chart axis text follows the brighter dark palette */
.tgx,.tg small,.sides,.sbn,.sbh span,.sb{font-size:12px}.mln,.tpr small,.glance small,.glance .gt th{font-size:11px}.glance .gt,.glance .gt td,.mlt{font-size:12px}.tk,.tx{font-size:12px}.mn{opacity:.85}.sub{font-size:13px}summary{font-size:13px}.chip{font-size:13px}.tg{font-size:13px}.now,.mdl,.sysl{font-size:13px}
"""

JS = """
const q=document.getElementById('q'),f=document.getElementById('f'),r=document.getElementById('r'),sy=document.getElementById('sy'),list=document.getElementById('list');
function key(c){const t=+c.dataset.tip,now=Date.now()/1000;const g=!t?2:(t>=now?0:1);return [g,g===1?-t:(g===0?t:0)]}
function sortBy(k){const cs=[...list.children];cs.sort((a,b)=>{if(k==='flags'){const d=(+b.dataset.flags)-(+a.dataset.flags);if(d)return d}
const A=key(a),B=key(b);return A[0]-B[0]||A[1]-B[1]||a.dataset.n.localeCompare(b.dataset.n)});
cs.forEach(c=>list.appendChild(c));document.querySelectorAll('.seg:not(.days) button').forEach(x=>x.classList.toggle('on',x.dataset.k===k))}
let day='all';
function go(){const t=q.value.toLowerCase();document.querySelectorAll('.toprow').forEach(c=>{c.style.display=(c.dataset.n.includes(t)&&(day==='all'||c.dataset.day===day))?'':'none'});document.querySelectorAll('.tgrp').forEach(g=>{g.style.display=[...g.querySelectorAll('.toprow')].some(x=>x.style.display!=='none')?'':'none'});document.querySelectorAll('.card').forEach(c=>{
c.style.display=(c.dataset.n.includes(t)&&(!f.checked||+c.dataset.flags>0)&&(!r.checked||+c.dataset.rev>0)&&(!sy.checked||+c.dataset.sys>0)&&(day==='all'||c.dataset.day===day))?'':'none'})}
q.addEventListener('input',go);f.addEventListener('change',go);r.addEventListener('change',go);sy.addEventListener('change',go);
document.querySelectorAll('.seg:not(.days) button').forEach(x=>x.addEventListener('click',()=>sortBy(x.dataset.k)));
document.querySelectorAll('.days button').forEach(x=>x.addEventListener('click',()=>{day=x.dataset.d;document.querySelectorAll('.days button').forEach(y=>y.classList.toggle('on',y===x));go()}));
document.addEventListener('click',e=>{const a=e.target.closest('a.gl');if(!a)return;e.preventDefault();const c=document.getElementById(a.dataset.t);if(!c)return;
if(c.style.display==='none'){q.value='';f.checked=false;r.checked=false;sy.checked=false;day='all';document.querySelectorAll('.days button').forEach(y=>y.classList.toggle('on',y.dataset.d==='all'));go()}
c.scrollIntoView({behavior:'smooth',block:'start'});c.classList.add('hl');setTimeout(()=>c.classList.remove('hl'),2500)});
const up=document.getElementById('up');
function upv(){up.classList.toggle('show',window.scrollY>600)}
window.addEventListener('scroll',upv,{passive:true});upv();
up.addEventListener('click',()=>window.scrollTo({top:0,behavior:'smooth'}));
sortBy('start');
"""


def order_key(item):
    tip, name = item["tip"], item["name"]
    if tip is None:
        return (2, 0, name)
    ts = tip.timestamp()
    if tip >= NOW:
        return (0, ts, name)
    return (1, -ts, name)


def systems_today_html(teams, tips, booklines):
    """Box listing, for each system, today's games whose line is in the system's range (fit, may fit, or why not)."""
    try:
        import systems, prices
        stats = systems.read_stats()
        pr = prices.read_prices()
        games = []
        for slug, tp in tips.items():
            tm = teams.get(slug)
            if tp is None or tp < NOW or not tm:
                continue
            p = pr.get(slug) or {}
            bl = booklines.get(slug) or {}
            raw = p.get("spread_away") if p.get("spread_away") not in (None, "") else bl.get("line_away")
            if raw in (None, ""):
                continue
            games.append((tp, f"{tm[0]} @ {tm[1]}", tm[0], tm[1], float(raw), bl.get("conf"), p))
        return systems.tabs_html(stats, games)
    except Exception:
        return ""


def top_reads_html(top_hits):
    """Groups (same past record) that clear the fixed cut-offs, each with today's games that belong to it. Records, not picks."""
    import glance as _g
    if not top_hits:
        return (f'<details class="tpr"><summary>Top reads: past records that stand out</summary>'
                f'<p class="mln">No tag record clears the bar for the games listed today ({_g.MIN_GAMES}+ past games and {_g.MIN_WIN:.0f}%+ on a spread or total, '
                f'or {_g.ML_EDGE:.0f}+ points above the price on a moneyline).</p></details>')
    groups = {}
    for g in sorted(top_hits, key=lambda x: x["tip"]):
        for h in g["hits"]:
            lab = re.sub(r"\s\d+(?:\.\d+)?(?: off)?(?=\s\(|$)", "", h["label"]) if h["be"] is None else "Moneyline price group"
            if "\U0001F4CA" in lab:
                lab += " (3+ points off the line)" if h["ctx"].startswith("Spread") else " (4+ points off the line)"
            key = (h["ctx"].split()[0], lab, h["w"], h["l"])
            groups.setdefault(key, {"h": h, "games": []})["games"].append((g, h))
    items = ""
    for (kind, lab, w, l), v in sorted(groups.items(), key=lambda kv: -kv[1]["h"]["pct"]):
        h = v["h"]
        vs = "break-even 52.4%" if h["be"] is None else f"price implies {h['be']:.0f}%"
        lis = ""
        for g, hh in v["games"]:
            d = (g["tip"].date() - NOW.date()).days
            lis += (f'<li class="toprow" data-n="{html.escape(g["name"].lower())}" data-day="{d}">'
                    f'{systems._link(g["name"])} <small>{day_word(g["tip"])} {clock(g["tip"])} ET \u00b7 {html.escape(hh["ctx"])} \u00b7 '
                    f'{hh["label"] if hh["be"] is not None else ""}{" " if hh["be"] is not None else ""}side: {hh["side"]}</small></li>')
        items += (f'<details class="tgrp"{" open" if len(v["games"]) <= 4 else ""}><summary>{kind} \u00b7 {lab}: <b>{w}-{l} ({h["pct"]:.0f}%)</b> '
                  f'<small>{len(v["games"])} game{"s" if len(v["games"]) != 1 else ""} today \u00b7 {w + l} past games \u00b7 95% range {h["lo"]:.0f}-{h["hi"]:.0f}% \u00b7 {vs}</small></summary><ul>{lis}</ul></details>')
    return ('<details class="tpr" open><summary>Top reads: past records that stand out</summary>'
            + items +
            f'<p class="mln">A group shows here when it has at least {_g.MIN_GAMES} past games and a win % of {_g.MIN_WIN:.0f}% or more '
            f'on a spread or total (break-even at -110 is 52.4%), or {_g.ML_EDGE:.0f}+ points above what the price implies on a moneyline. '
            'These cut-offs were set before looking at results. They are records of past games, not picks. '
            'The games listed under a record all share that one record, so they are one finding, not several. '
            'Many groups are checked every day, so some will clear the bar by luck alone. A wide 95% range means the record could easily be chance.</p></details>')


def bars_block(mk, tip, names, price):
    """The simple view: line, opener, prices and a bets bar and money bar per market. Uses the last snapshot before tip-off."""
    try:
        def last(L, k):
            return next((x[k] for x in reversed(L) if x[k] is not None), None)

        def bar(lab, v):
            return (f'<div class="sb"><span>{lab}</span><span>{v}%</span><u><s style="width:{v}%"></s></u><em>{100 - v}%</em></div>')

        S = {}
        for m in ("spread", "total", "moneyline"):
            L = [x for x in prep(mk[m]) if tip is None or x["t"] < tip] if m in mk else []
            if L:
                S[m] = L
        if not S:
            return ""
        out = []
        dec = lambda *k: " / ".join(f"{d:.2f}" for d in (_prdec(price.get(x)) for x in k) if d)
        sp_a = S["spread"][-1]["a"] if "spread" in S else None
        for m in ("spread", "total", "moneyline"):
            if m not in S:
                continue
            L = S[m]
            a, b, ln = L[-1]["a"], L[-1]["b"], last(L, "line")
            done = next((x for x in reversed(L) if x["gap"] is not None), None)
            flip = m == "moneyline" and sp_a is not None and a != sp_a and b == sp_a      # keep the away team on the left
            right = []
            if m == "spread":
                head = f"Spread: {html.escape(names[0] if names and len(names[0]) <= 15 else a)} {fmt_line(m, ln) if ln is not None else ''}"
                op, px = num(price.get("open_spread_away")), dec("spread_away_price", "spread_home_price")
                right = [f"opened {fmt_line(m, op)}" if op is not None else "", px]
            elif m == "total":
                head = f"Total: {f'{ln:g}' if ln is not None else ''}"
                op, px = num(price.get("open_total")), dec("over_price", "under_price")
                right = [f"opened {op:g}" if op is not None else "", px]
                a, b = "Over", "Under"
            else:
                head = "Moneyline"
                la, lb = last(L, "line"), last(L, "line_b")
                if flip:
                    a, b, la, lb = b, a, lb, la
                d1, d2 = _prdec(la), _prdec(lb)
                right = [f"{d1:.2f} / {d2:.2f}" if d1 and d2 else ""]
            out.append(f'<p class="sbh"><b>{head}</b><span>{" \u00b7 ".join(x for x in right if x)}</span></p>')
            if done is None:
                out.append('<p class="sbn">Percentages not posted yet</p>')
                continue
            bt, mn = (100 - done["bets"], 100 - done["money"]) if flip else (done["bets"], done["money"])
            out.append(f'<div class="sb"><span></span><span>{html.escape(a)}</span><u class="x"></u><em>{html.escape(b)}</em></div>' + bar("Bets", bt) + bar("Money", mn))
        when = "At tip-off" if tip is not None and tip < NOW else f"As of {stamp(max(L[-1]['t'] for L in S.values()))}"
        return f'<div class="sbs">{"".join(out)}<p class="sbn">{when}</p></div>'
    except Exception:
        return ""


def _prdec(x):
    v = x if isinstance(x, (int, float)) else num(x)
    return None if v is None or abs(v) < 100 else (1 + v / 100 if v > 0 else 1 + 100 / abs(v))


def fold_tags(strip):
    """The tag chips and their records, behind one tap with a count."""
    n = len(re.findall(r'class="tg[ "]', strip))
    return f'<details class="dt"><summary>Tags and past records ({n})</summary>{strip}</details>' if n else strip


def fold(inner):
    """The wordier context, tucked behind one tap."""
    return f'<details class="dt"><summary>Team totals, 1st half and trends</summary>{inner}</details>' if inner else ""


def main():
    rows = read_rows()
    if not rows:
        raise SystemExit("splits_log.csv is empty")
    for r in rows:
        r["t"] = datetime.strptime(r["ts_et"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
        for k in ("bets_a", "bets_b", "money_a", "money_b"):
            r[k] = pct(r[k])
    latest = max(r["t"] for r in rows)
    # Keep games seen in the last 12 hours, so a snapshot that only has some games
    # (for example overnight, between days) doesn't make the other cards disappear.
    live = {r["slug"] for r in rows if (latest - r["t"]).total_seconds() <= 12 * 3600}
    data = {}
    for r in rows:
        if r["slug"] in live:
            data.setdefault(r["slug"], {}).setdefault(r["market"], []).append(r)
    tips = read_tips()
    projs = read_projections()
    tstats = read_tagstats()
    teams = read_teams()
    booklines = read_booklines()
    try:
        import prices as _ps
        prices_ = _ps.read_prices()
    except Exception:
        prices_ = {}
    top_hits = []
    try:
        import ml_report
        mlstats = ml_report.read_stats()
    except Exception:
        mlstats = {}
    try:
        import model_pair as _mp
        pairstats = _mp.read_stats()
    except Exception:
        pairstats = {}
    try:
        import model_calib as _mc
        calibstats = _mc.read_stats()
    except Exception:
        calibstats = {}
    try:
        import spread_report as _sr
        spreadstats = _sr.read_stats()
    except Exception:
        spreadstats = {}
    try:
        import align
        alignstats = align.read_stats()
    except Exception:
        align, alignstats = None, {}

    games = []
    for slug, mk in data.items():
        tip = tips.get(slug)
        blocks, nflags, anyrev = [], 0, False
        if "spread" not in mk and slug in booklines and slug in teams:
            blocks.append(book_block(booklines[slug], teams[slug][0], projs.get(slug), teams[slug][1], tip, tstats))
        for market, label in MARKETS:
            if market in mk:
                n, rev, blk = market_block(market, label, prep(mk[market]), tip, projs.get(slug), tstats)
                if (tip is None or tip >= NOW) and slug in teams:
                    if market in ("spread", "total"):
                        blk = add_note(blk, book_check(market, prep(mk[market]), booklines.get(slug), teams[slug][0]))
                        blk = add_note(blk, price_note(market, slug, teams, tip))
                        if market == "spread":
                            blk = add_note(blk, spread_notes(prep(mk[market]), tip, projs.get(slug), spreadstats))
                            blk = add_note(blk, system_notes(slug, prep(mk[market]), tip, projs.get(slug), teams, booklines))
                        blk = add_note(blk, pair_notes(market, prep(mk[market]), tip, projs.get(slug), pairstats))
                        blk = add_note(blk, calib_notes(market, prep(mk[market]), tip, projs.get(slug), calibstats))
                    elif market == "moneyline":
                        blk = add_note(blk, ml_notes(prep(mk[market]), tip, teams[slug], mlstats))
                nflags += n
                anyrev = anyrev or rev
                blocks.append(blk)
        align_html = ""
        if align and "spread" in mk:
            try:
                cs_ = tg.classify("spread", prep(mk["spread"]), tip, projs.get(slug))
                mlr_ = ml_report.side_records(prep(mk["moneyline"]), tip, {"a": 1, "h": 0}) if "moneyline" in mk else []
                if cs_:
                    align_html = align.note(cs_, mlr_, cs_["a"], cs_["b"], alignstats)
            except Exception:
                align_html = ""
        glance_html = ""
        if (tip is None or tip >= NOW) and slug in teams:
            try:
                import glance
                sbm = {m: prep(mk[m]) for m in mk}
                _bl = booklines.get(slug)
                if _bl:
                    _aw, _hm = teams[slug]
                    if "spread" not in sbm:
                        _s = _bsnaps(_bl, "first_line_away", "line_away", _aw, _hm)
                        if _s:
                            sbm["spread"] = _s
                    if "total" not in sbm:
                        _s = _bsnaps(_bl, "first_total", "total", _aw, _hm)
                        if _s:
                            sbm["total"] = _s
                _h = []
                glance_html = glance.build(sbm, tip, projs.get(slug), teams[slug], tstats, pairstats, mlstats, calibstats, _h)
                if _h and tip is not None:
                    top_hits.append({"name": game_title(slug, teams), "tip": tip, "hits": _h})
            except Exception:
                glance_html = ""
        first_ts = min(r["t"] for v in mk.values() for r in v)
        if tip is None:
            status = "Tip time unknown"
        elif tip >= NOW:
            status = f"Tip {day_word(tip)} {clock(tip)} ET"
        else:
            status = f"Started {day_word(tip)} {clock(tip)} ET"
        sysb = system_badges(slug, mk, tip, projs.get(slug), teams, booklines)
        badge = sysb
        if anyrev:
            badge += '<span class="badge rev">Reverse move</span>'
        if nflags:
            badge += f'<span class="badge">{nflags} flag{"s" if nflags != 1 else ""}</span>'
        name = game_title(slug, teams)
        chk = fair_ = ""
        if (tip is None or tip >= NOW) and slug in teams:
            _bl = booklines.get(slug) or {}
            s0, s1 = ends(prep(mk["spread"])) if "spread" in mk else (None, None)
            t0, t1 = ends(prep(mk["total"])) if "total" in mk else (None, None)
            if s1 is None:
                s0, s1 = num(_bl.get("first_line_away")), num(_bl.get("line_away"))
            if t1 is None:
                t0, t1 = num(_bl.get("first_total")), num(_bl.get("total"))
            chk = models_block(projs.get(slug), *teams[slug], s1, t1, calibstats) + check_first(s1, t1, s0, t0, projs.get(slug), *teams[slug], calibstats)
            _px, _m = prices_.get(slug) or {}, (None, None)
            if "moneyline" in mk:
                _L = [x for x in prep(mk["moneyline"]) if x["line"] is not None and x["line_b"] is not None]
                if _L:
                    _m = (_prdec(_L[-1]["line"]), _prdec(_L[-1]["line_b"]))
                    _s = prep(mk["spread"])[-1] if "spread" in mk else None
                    if _s and _L[-1]["a"] != _s["a"] and _L[-1]["b"] == _s["a"]:       # some moneyline blocks list the home team first
                        _m = _m[::-1]
            fair_ = fair_block(projs.get(slug), *teams[slug], s1, t1, _px, _m)
        card = (
            f'<div class="card" id="{systems.gid(name)}" data-n="{html.escape(name.lower())}" '
            f'data-tip="{int(tip.timestamp()) if tip else 0}" data-flags="{nflags}" data-rev="{1 if anyrev else 0}" data-sys="{1 if sysb else 0}" data-day="{(tip.date() - NOW.date()).days if tip else 0}">'
            f'<div class="top"><h2>{html.escape(name)}</h2><div class="bd">{badge}</div></div>'
            f'<p class="sub">{status} · tracking since {stamp(first_ts)}</p>{system_line(slug, mk, tip, projs.get(slug), teams, booklines)}{chk}'
            f'{bars_block(mk, tip, teams.get(slug), prices_.get(slug) or {})}{fold_tags(signal_strip(glance_html))}{fold(tt_block(slug, mk, tip, projs.get(slug), teams, booklines) + h1_block(slug, tip, teams, booklines) + trend_block(slug, mk, tip, projs.get(slug), teams, booklines))}'
            f'<details class="dt"><summary>Details: tables, charts and history</summary>{glance_html}{fair_}{align_html}{"".join(blocks)}</details></div>')
        games.append({"tip": tip, "name": name, "html": card})
    _early = dict(booklines)
    try:
        import prices as _pr
        for _s, _p in _pr.read_prices().items():          # games on the ScoresAndOdds main page with no splits and no ESPN line yet
            if _s in _early or _s in data or _s not in teams:
                continue
            _la = _p.get("spread_away")
            if _la in (None, ""):
                continue
            _early[_s] = {"slug": _s, "away": teams[_s][0], "home": teams[_s][1], "provider": "ScoresAndOdds",
                          "first_line_away": _p.get("first_spread_away") or _la, "line_away": _la,
                          "first_total": _p.get("first_total") or _p.get("total") or "", "total": _p.get("total") or "",
                          "first_seen_et": _p.get("first_seen_et") or "", "last_seen_et": _p.get("last_seen_et") or "",
                          "conf": "", "neutral": ""}
    except Exception:
        pass
    for slug, bl in _early.items():
        if slug in data or slug not in teams:
            continue
        tip = tips.get(slug)
        if tip is None or tip < NOW:
            continue
        try:
            g_ = presplit_card(slug, bl, teams[slug], tip, projs.get(slug), tstats, mlstats, spreadstats, pairstats)
        except Exception:
            g_ = None
        if g_:
            games.append(g_)
    try:                                                                # games two days out that already have a DraftKings line
        import early
        two = early.cards(NOW, {systems.gid(g["name"]) for g in games if g.get("name") and g["tip"] and g["tip"] > NOW}, lambda p, a, h, sp, to, st: models_block(p, a, h, sp, to, st) + check_first(sp, to, sp, to, p, a, h, st), decimal_odds, calibstats)
    except Exception as e:
        print("early lines skipped:", repr(e)[:160])
        two = []
    games += two
    games.sort(key=order_key)

    age = (NOW - latest).total_seconds() / 60
    warn = (f'<p class="warn">Last snapshot is {age / 60:.1f} hours old, so the collector may be behind.</p>'
            if age > 45 and any(t > NOW for t in tips.values()) else '<p class="note">No upcoming college games are posted right now. Showing the last slate.</p>' if age > 45 else "")
    no_tips = ('<p class="warn">No tip times read yet, so cards are not sorted by start time.</p>'
               if not any(g["tip"] for g in games) else "")
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>NCAAB splits</title><style>{CSS}</style></head><body><main>{__import__("nav").tabs("ncaab")}'
        f'<h1>NCAAB splits</h1><p class="sub">Last snapshot {stamp(latest)} ET · '
        f'{len(games)} games · {len({r["ts_et"] for r in rows})} snapshots · '
        f'<a href="report.html" style="color:inherit">Results report</a></p>'
        # A plain link. Kalshi's numbers stay in the private project; this page never reads or shows them.
        '<p style="margin:0 0 12px"><a href="https://github.com/tennisskip-bets/kalshi-tracker/blob/main/MENS.md" style="color:inherit;display:inline-block;padding:8px 14px;border-radius:9px;'
        'border:1px solid color-mix(in srgb,currentColor 25%,transparent);text-decoration:none">Kalshi movement (private) \u203a</a></p>'
        f'{warn}{no_tips}'
        f'{systems_today_html(teams, tips, booklines)}'
        f'{top_reads_html(top_hits)}'
        '<div class="ctl"><input id="q" type="search" placeholder="Search a team"><label>'
        '<input id="f" type="checkbox"> Flagged</label><label>'
        '<input id="r" type="checkbox"> Reverse moves</label><label>'
        '<input id="sy" type="checkbox"> Fits a system</label></div>'
        '<div class="seg"><span>Sort</span><button data-k="start" class="on">Start time</button>'
        '<button data-k="flags">Most flags</button></div>'
        '<div class="seg days" style="flex-wrap:wrap"><span>Day</span><button data-d="all" class="on">All</button>'
        '<button data-d="-1">Yesterday</button><button data-d="0">Today</button>'
        '<button data-d="1">Tomorrow</button>'
        + (f'<button data-d="2">{NOW + timedelta(days=2):%a}</button>' if two else "") + '</div>'
        f'<div id="list">{"".join(g["html"] for g in games)}</div>'
        '<p class="note">Chart key: blue line is money % minus bets % for the first listed side (above 0 means '
        'money is heavier than tickets); the black step line is the market line; an orange dashed line marks a '
        'line move; icon chips are tags; each shows how that same tag has done in finished games, and tapping a chip shows its record split by what the line did (see the Results report legend); a blue ring marks a gap jump of 5+ points; gray means no data or after tip-off. '
        'Line moves are measured from the first snapshot, not the true opening line. Flags only use '
        'snapshots before tip-off. Majority flips show as notes, not flags. A reverse move needs a 1-point spread move (1.5 on totals) toward one side '
        'while 60%+ of bets or money sit on the other. These are prompts to look closer, not betting '
        'advice, and reverse movement is not a proven edge.</p>'
        f'</main><button id="up" type="button" aria-label="Back to top">\u2191 Top</button><script>{JS}</script></body></html>')
    ids = set(re.findall(r'class="card" id="([^"]+)"', page))          # a game with no tile gets plain text, not a dead link
    page = re.sub(r'<a class="gl" href="#([^"]+)" data-t="[^"]+">(.*?)</a>',
                  lambda m: m.group(0) if m.group(1) in ids else m.group(2), page)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(page)
    print(f"wrote {OUT}: {len(games)} games, {len(page) // 1024} KB, "
          f"{sum(1 for g in games if g['tip'])} with tip times")


if __name__ == "__main__":
    main()
