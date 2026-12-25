"""One compact block at the top of a game card: for each market (spread, total, moneyline) a small table of the views
that apply to this game, each with the past record and win % of its group. Counts only, no recommendation. Several rows
use the same money data, so they overlap and are not independent."""
import html

import ml_report as ml
import model_calib
import model_pair
import tags as tg

SMALL = 30
MIN_GAMES, MIN_WIN, ML_EDGE = 30, 58.0, 8.0     # cut-offs for the top-reads list, fixed in advance
_HITS = None                                    # when a list, rows that clear the cut-offs are appended here
_CTX = ""


def wilson(w, l, z=1.96):
    n = w + l
    if not n:
        return 0.0, 0.0
    p = w / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return 100 * (c - m) / d, 100 * (c + m) / d


def _hit(label, side, w, l, be=None):
    """Record a row for the top-reads list when it clears the fixed cut-offs."""
    if _HITS is None or w + l < MIN_GAMES:
        return
    pct = 100 * w / (w + l)
    if be is None:
        ok = pct >= MIN_WIN
    else:
        ok = pct >= be + ML_EDGE
    if ok:
        lo, hi = wilson(w, l)
        _HITS.append({"ctx": _CTX, "label": label, "side": side, "w": w, "l": l, "pct": pct, "lo": lo, "hi": hi, "be": be})


def _pct(w, l):
    n = w + l
    return f"{100 * w / n:.0f}%" if n else "-"


def _tr(label, side, w, l, small_note=""):
    n = w + l
    _hit(label, side, w, l)
    rec = f"{w}-{l} <small>({n} games{', small' if n < SMALL else ''})</small>" if n else "<small>none yet</small>"
    return (f"<tr><td class='l'>{label}</td><td class='l'>{side}</td><td>{rec}</td>"
            f"<td><b>{_pct(w, l)}</b></td></tr>")


def _plain_tr(label, side, text):
    return f"<tr><td class='l'>{label}</td><td class='l'>{side}</td><td colspan='2'><small>{text}</small></td></tr>"


def _money(snaps):
    cur = next((s for s in reversed(snaps) if s.get("gap") is not None), None)
    if not cur:
        return ""
    return (f"Money {cur['money']}% vs bets {cur['bets']}% on {html.escape(cur['a'])} "
            f"(gap {cur['gap']:+d})")


def _market(market, label, snaps, tip, proj, teams, tstats, pairstats, calibstats=None):
    calibstats = calibstats or {}
    away, home = teams
    try:
        c = tg.classify(market, snaps, tip, proj)
    except Exception:
        return ""
    if not c or (market == "spread" and c["close"] == 0):
        return ""
    line = (f"{html.escape(home if c['close'] > 0 else away)} -{abs(c['close']):g}" if market == "spread"
            else f"{c['close']:g}")
    global _CTX
    _CTX = f"{label} {line}"
    head = f"<p class='gm'><b>{label} {line}</b> <small>{_money(snaps)}</small></p>"
    rows = ""
    thr = "3" if market == "spread" else "4"
    tagd = {t["code"]: t for t in c["tags"] if t["card"]}
    for t in c["tags"]:                                   # money / line-move tags: the same record the chip shows
        if not t["card"] or t["code"] in tg.MODEL_CODES:
            continue
        _, icon, short = tg.TAGS[t["code"]][:3]
        w, l, _ = tstats.get(t["key"], [0, 0, 0])
        rows += _tr(f"{icon} {short}", html.escape(str(t.get("team") or t.get("dir") or "")), w, l)
    for code, tcode, name in (("warren", "mwarren", "WarrenNolan"), ("haslam", "mhaslam", "Haslametrics"), ("ours", "mours", "Our model")):
        ms = model_pair.model_side(market, c["close"], (proj or {}).get(code))
        if not ms:
            continue
        side = ("Over" if ms[1] else "Under") if market == "total" else html.escape(away if ms[1] else home)
        t = tagd.get(tcode)
        if t:
            w, l, _ = tstats.get(t["key"], [0, 0, 0])
            rows += _tr(f"\U0001F4CA {name} {ms[0]:.1f}", side, w, l)
        else:
            b = model_calib._band(ms[0], model_calib.BANDS[market])
            w, l = (calibstats.get(f"{market}|{code}|{b}") or [0, 0])[:2]
            if w + l:
                rows += _tr(f"\U0001F4CF {name} {ms[0]:.1f} off ({b})", side, w, l)
            else:
                rows += _plain_tr(f"\U0001F4CA {name} {ms[0]:.1f}", side, f"under {thr} pts off the line, no record")
    p = model_pair.pair(market, c, proj)
    if p:
        lab = p["label"]
        who = lab if market == "total" else html.escape(away if p["side_a"] else home)
        gb = model_pair._band(p["small"], model_pair.GAP_BANDS[market])
        w, l = (pairstats.get(f"{market}|{lab}|gap|{gb}") or [0, 0])[:2]
        if w + l:
            rows += _tr(f"\U0001F91D WarrenNolan + Haslametrics, closer one {gb} off", who, w, l)
        else:
            w, l = (pairstats.get(f"{market}|{lab}|all") or [0, 0])[:2]
            rows += _tr("\U0001F91D WarrenNolan + Haslametrics", who, w, l)
    elif all(model_pair.model_side(market, c["close"], (proj or {}).get(k)) for k in ("warren", "haslam")):
        rows += _plain_tr("\U0001F91D WarrenNolan + Haslametrics", "-", "on different sides")
    q = model_pair.trio(market, c, proj)
    if q:
        lab, who = q["label"], q["label"] if market == "total" else html.escape(away if q["side_a"] else home)
        w, l = (pairstats.get(f"{market}|{lab}|all3") or [0, 0])[:2]
        rows += _tr("\U0001F3AF All three models", who, w, l)
    if not rows:
        return head
    return head + ("<table class='gt'><tr><th class='l'>View</th><th class='l'>Side</th><th>Past games</th><th>Win %</th></tr>"
                   + rows + "</table>")


def _ml(snaps, tip, teams, mlstats):
    away, home = teams
    try:
        recs = ml.side_records(snaps, tip, {"a": 1, "h": 0})
    except Exception:
        return ""
    rows = ""
    for r in recs:
        nm = html.escape(away if r["away"] else home)
        band = ml.price_band(r["close"])
        n, w, u, be = mlstats.get(f"price|{band}|all", [0, 0, 0, 0])
        if n:
            global _CTX
            _CTX = "Moneyline"
            _hit(f"{nm} at {r['close']:.2f}", "wins outright", w, n - w, be)
            rows += (f"<tr><td class='l'>{nm} at {r['close']:.2f}</td><td class='l'>won {w} of {n}"
                     f"<small>{' (small)' if n < SMALL else ''}</small></td><td><small>needs {be:.0f}%</small></td>"
                     f"<td><b>{100 * w / n:.0f}%</b></td></tr>")
        else:
            rows += f"<tr><td class='l'>{nm} at {r['close']:.2f}</td><td colspan='3'><small>none yet</small></td></tr>"
    if not rows:
        return ""
    return ("<p class='gm'><b>Moneyline</b> <small>sides at the same price</small></p><table class='gt'>"
            "<tr><th class='l'>Side</th><th class='l'>Past games</th><th>Break-even</th><th>Win %</th></tr>" + rows + "</table>")


def build(snaps_by_market, tip, proj, teams, tstats, pairstats, mlstats, calibstats=None, hits=None):
    global _HITS
    _HITS = hits
    """snaps_by_market: {'spread': snaps, 'total': snaps, 'moneyline': snaps} (prepped). Returns HTML or ''."""
    parts = []
    for market, label in (("spread", "Spread"), ("total", "Total")):
        if snaps_by_market.get(market):
            parts.append(_market(market, label, snaps_by_market[market], tip, proj, teams, tstats or {}, pairstats or {}, calibstats or {}))
    if snaps_by_market.get("moneyline"):
        parts.append(_ml(snaps_by_market["moneyline"], tip, teams, mlstats or {}))
    parts = [p for p in parts if p]
    if not parts:
        return ""
    return ('<div class="glance"><p class="gh">This game at a glance</p>' + "".join(parts)
            + '<p class="mln">Win % = how often past games in that group covered the closing line (moneyline: won the game). '
              'Break-even at -110 is 52.4%. "Small" = under 30 games. Rows overlap, so they are not independent.</p></div>')
