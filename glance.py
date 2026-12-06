"""One compact block at the top of a game card: the spread, total and moneyline in the same order, each with what the
data shows now and the past record for this game's group. Counts only, no recommendation. Several lines use the same
money data, so they overlap and are not independent."""
import html

import ml_report as ml
import model_calib
import model_pair
import tags as tg

SMALL = 30


def _rec(r):
    w, l = r
    n = w + l
    if not n:
        return "no graded games yet"
    return f"{w}-{l} ({100 * w / n:.0f}%, {n} games" + (", small sample)" if n < SMALL else ")")


def _money(snaps, market):
    cur = next((s for s in reversed(snaps) if s.get("gap") is not None), None)
    if not cur:
        return ""
    return f"{cur['money']}% of the money on {cur['bets']}% of the bets on {html.escape(cur['a'])} (gap {cur['gap']:+d})"


def _model_lines(market, c, proj, tstats, away, home):
    """Same numbers as the chips: the card tag's record (this direction, gap at or over the chip threshold)."""
    out = []
    tags = {t["code"]: t for t in c["tags"] if t["code"] in ("mwarren", "mhaslam") and t["card"]}
    thr = "3" if market == "spread" else "4"
    for code, tcode in (("warren", "mwarren"), ("haslam", "mhaslam")):
        name = dict(model_calib.MODELS)[code]
        ms = model_pair.model_side(market, c["close"], (proj or {}).get(code))
        if not ms:
            continue
        side = ("Over" if ms[1] else "Under") if market == "total" else html.escape(away if ms[1] else home)
        dist = f"{ms[0]:.1f} {'past the line' if market == 'spread' else 'from the line'}"
        t = tags.get(tcode)
        if not t:
            out.append(f"{name}: {side}, {dist}. Under {thr} points from the line, so no chip record.")
            continue
        w, l, _ = tstats.get(t["key"], [0, 0, 0])
        n = w + l
        bw, bl, _ = tstats.get(f"{market}|base|-|{t['dir']}", [0, 0, 0])
        base = f" · base {100 * bw / (bw + bl):.0f}%" if bw + bl else ""
        rec = (f"{w}-{l} ({100 * w / n:.0f}%, {n} games{base}" + (", small sample)" if n < SMALL else ")")) if n else "no graded games yet"
        out.append(f"{name}: {side}, {dist}. Past games {thr}+ from the line on the {t['dir']}: {rec}.")
    return out


def _pair_line(market, c, proj, pairstats, away, home):
    p = model_pair.pair(market, c, proj)
    if not p:
        if all(model_pair.model_side(market, c["close"], (proj or {}).get(k)) for k, _ in model_calib.MODELS):
            return "The two models are on different sides."
        return ""
    lab = p["label"]
    who = lab if market == "total" else (html.escape(away if p["side_a"] else home))
    return f"Both models on {who}: past games with both on the {lab.lower() if market == 'spread' else lab}: " \
           f"{_rec(pairstats.get(f'{market}|{lab}|all', [0, 0]))}."


def build(snaps_by_market, tip, proj, teams, tstats, pairstats, mlstats):
    """snaps_by_market: {'spread': snaps, 'total': snaps, 'moneyline': snaps} (prepped). Returns HTML or ''."""
    away, home = teams
    rows = []
    for market, label in (("spread", "Spread"), ("total", "Total")):
        snaps = snaps_by_market.get(market)
        if not snaps:
            continue
        try:
            c = tg.classify(market, snaps, tip, proj)
        except Exception:
            c = None
        if not c or (market == "spread" and c["close"] == 0):
            continue
        last = snaps[-1]
        if market == "spread":
            line = f"{html.escape(home if c['close'] > 0 else away)} -{abs(c['close']):g}"
        else:
            line = f"{c['close']:g}"
        bits = [f"<b>{label} {line}</b>"]
        m = _money(snaps, market)
        if m:
            bits.append(m)
        bits += _model_lines(market, c, proj, tstats or {}, away, home)
        pl = _pair_line(market, c, proj, pairstats, away, home)
        if pl:
            bits.append(pl)
        rows.append("<br>".join(bits))
    ms = snaps_by_market.get("moneyline")
    if ms:
        try:
            recs = ml.side_records(ms, tip, {"a": 1, "h": 0})
            bits = ["<b>Moneyline</b>"]
            for r in recs:
                nm = away if r["away"] else home
                band = ml.price_band(r["close"])
                n, w, u, be = mlstats.get(f"price|{band}|all", [0, 0, 0, 0])
                txt = (f"{html.escape(nm)} {r['close']:.2f}: sides at this price won {w} of {n} ({100 * w / n:.0f}%), needs {be:.0f}%"
                       + (" (small sample)" if n < SMALL else "")) if n else f"{html.escape(nm)} {r['close']:.2f}: no graded games yet"
                bits.append(txt)
            if len(bits) > 1:
                rows.append("<br>".join(bits))
        except Exception:
            pass
    if not rows:
        return ""
    return ('<div class="glance"><p class="gh">This game at a glance</p>'
            + "".join(f"<p class='gr'>{r}</p>" for r in rows)
            + '<p class="mln">Past records are against the closing line or price. Break-even at -110 is 52.4%. '
              'Groups under 30 games are small samples. Several lines use the same data, so they overlap.</p></div>')
