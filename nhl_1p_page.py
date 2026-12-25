"""Build docs/nhl1p.html: today's first-period prices, forward results, and the backtest.

Reads nhl_1p_preds.csv, nhl_1p_params.json and nhl_1p_status.json (written by nhl_1p.py). Phone-friendly, no scripts
needed beyond the tab switcher.
"""
import html
import json
import math
import os
from datetime import datetime

import nhl_1p as m

OUT = "docs/nhl1p.html"

CSS = """
:root{--bg:#f6f6f4;--card:#fff;--text:#1c1c1a;--text2:#5d5d58;--muted:#8a8a85;--line:#e3e3df;--accent:#2f6fd6;--warn:#8a5a00;--warnbg:#fbf0d9;--nd:#ececea;--good:#2d6a4f}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1e;--text:#f5f5f2;--text2:#d8d8d3;--muted:#bcbcb7;--line:#4a4a47;--accent:#6aa0f0;--warn:#f0c56a;--warnbg:#3a2f14;--nd:#292928;--good:#74c69d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}
main{max-width:680px;margin:0 auto;padding:14px}h1{font-size:18px;font-weight:500;margin:0}
.sub{color:var(--muted);font-size:12px;margin:2px 0 10px}.sub a{color:var(--accent)}
.warn{background:var(--warnbg);color:var(--warn);padding:8px 12px;border-radius:8px;font-size:13px;margin:0 0 12px}
.seg{display:flex;gap:8px;margin:0 0 12px}.seg button{font:inherit;font-size:13px;padding:4px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--text2)}
.seg button.on{background:var(--text);color:var(--bg);border-color:var(--text)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:0 0 12px}
.card h2{font-size:15px;font-weight:500;margin:0;display:flex;justify-content:space-between;gap:8px}
.card h2 span{color:var(--muted);font-weight:400;font-size:13px}
.big{font-size:22px;font-weight:600;margin:6px 0 0}.big small{font-size:13px;font-weight:400;color:var(--text2)}
.row{font-size:13px;color:var(--text2);margin:4px 0 0}.row b{color:var(--text);font-weight:500}
.badge{font-size:11px;background:var(--warnbg);color:var(--warn);padding:1px 7px;border-radius:8px;margin-left:4px;white-space:nowrap}
.badge.ok{background:transparent;color:var(--good);border:1px solid var(--good)}
table{width:100%;border-collapse:collapse;font-size:12px;margin:6px 0 2px}th,td{padding:3px 5px;text-align:right;border-top:1px solid var(--line)}
th{font-weight:500;color:var(--muted);font-size:11px}th.l,td.l{text-align:left}
h3{font-size:14px;font-weight:600;margin:4px 0}p.note{font-size:12px;color:var(--muted);margin:4px 0}
.tab{display:none}.tab.on{display:block}
.sub2{display:flex;gap:8px;margin:0 0 12px}.sub2 a{font-size:13px;padding:4px 12px;border:1px solid var(--line);border-radius:8px;text-decoration:none;color:var(--text2)}
.sub2 a.on{background:var(--text);color:var(--bg);border-color:var(--text)}
"""

JS = """
document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>{
document.querySelectorAll('.seg button').forEach(x=>x.classList.toggle('on',x===b));
document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('on',t.id===b.dataset.t));});
"""

e = html.escape


def f(x, nd=2):
    v = m.num(x)
    return "" if v is None else f"{v:.{nd}f}"


def pct(x, nd=1):
    v = m.num(x)
    return "" if v is None else f"{100 * v:.{nd}f}%"


def time12(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M").strftime("%a %-I:%M %p") + " EST"
    except ValueError:
        return s


def goalie_line(r, side):
    name = r.get(f"{side}_goalie") or ""
    if not name:
        return f"{e(r[side])}: <i>not posted</i>"
    st = r.get(f"{side}_goalie_status") or ""
    cls = "badge ok" if st.lower().startswith("confirm") else "badge"
    fac = m.num(r.get(f"{side}_gfac"))
    fac_s = f" ×{fac:.2f}" if fac is not None else ""
    return f"{e(r[side])}: {e(name)}<span class='{cls}'>{e(st)}</span><small>{fac_s}</small>"


def card(r):
    lam = m.num(r["lam_final"])
    p05, p15, p25 = (m.num(r[k]) for k in ("p_o05", "p_o15", "p_o25"))
    b2b = []
    if r.get("b2b_away") == "1":
        b2b.append(f"{r['away']} back-to-back")
    if r.get("b2b_home") == "1":
        b2b.append(f"{r['home']} back-to-back")
    parts = []
    if r.get("lam_mkt"):
        parts.append(f"market {f(r['lam_mkt'])}")
    parts.append(f"team {f(r['lam_team_xg'])}")
    mk = ""
    if r.get("mkt_total"):
        prices = ""
        if r.get("mkt_over") and r.get("mkt_under"):
            po, pu = m.american_to_prob(r["mkt_over"]), m.american_to_prob(r["mkt_under"])
            if po and pu:
                prices = f" (o {1 / po:.2f} / u {1 / pu:.2f})"
        mk = (f"<p class='row'>Full-game total <b>{e(r['mkt_total'])}</b>{prices}"
              f"{' · ' + e(r['mkt_book']) if r.get('mkt_book') else ''}</p>")
    frozen = "<span class='badge'>frozen at puck drop</span>" if r.get("frozen") == "1" else ""
    return (f"<div class='card'><h2>{e(r['away'])} @ {e(r['home'])}<span>{e(time12(r['start_et']))}</span></h2>"
            f"<p class='big'>Over 1.5: {pct(p15)} <small>fair {f(r['fair_o15'])} / under {f(r['fair_u15'])}</small>{frozen}</p>"
            f"<p class='row'>Expected 1P goals <b>{lam:.2f}</b> ({' · '.join(parts)})</p>"
            f"<p class='row'>Over 0.5 {pct(p05)} ({1 / p05:.2f}) · Over 2.5 {pct(p25)} ({1 / p25:.2f})</p>"
            f"{mk}<p class='row'>{goalie_line(r, 'away')}<br>{goalie_line(r, 'home')}</p>"
            + (f"<p class='row'>{' · '.join(b2b)}</p>" if b2b else "") + "</div>")


def metric_table(rows_by_variant):
    h = ("<table><tr><th class='l'>Version</th><th>Games</th><th>Avg λ</th><th>Avg goals</th>"
         "<th>Log loss</th><th>Brier</th><th>0-goal pred / actual</th></tr>")
    for name, mt in rows_by_variant:
        if not mt:
            continue
        h += (f"<tr><td class='l'>{e(name)}</td><td>{mt['n']}</td><td>{mt['avg_lam']:.2f}</td>"
              f"<td>{mt['avg_goals']:.2f}</td><td>{mt['logloss']:.4f}</td><td>{mt['brier']:.4f}</td>"
              f"<td>{100 * mt['pred_zero']:.1f}% / {100 * mt['obs_zero']:.1f}%</td></tr>")
    return h + "</table>"


def calib_table(cal):
    if not cal:
        return ""
    h = "<table><tr><th class='l'>Model over 1.5</th><th>Games</th><th>Predicted</th><th>Actual</th></tr>"
    for c in cal:
        h += (f"<tr><td class='l'>{100 * c['lo']:.0f}–{100 * c['hi']:.0f}%</td><td>{c['n']}</td>"
              f"<td>{100 * c['pred']:.1f}%</td><td>{100 * c['obs']:.1f}%</td></tr>")
    return h + "</table>"


def _ll(lam, k):
    p = min(max(m.pois_over(max(lam, 0.05))[1], 1e-6), 1 - 1e-6)
    y = 1 if k >= 2 else 0
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def _compare(rows, key_a, key_b, base=None):
    """Mean log-loss difference (a minus b) over the same games and how many standard errors it is."""
    d = []
    for r in rows:
        la = m.num(r.get(key_a))
        lb = base if base is not None else m.num(r.get(key_b))
        if la is None or lb is None:
            continue
        k = int(r["total_1p"])
        d.append(_ll(la, k) - _ll(lb, k))
    if len(d) < 2:
        return None, 0.0, len(d)
    mean = sum(d) / len(d)
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (len(d) - 1))
    z = (mean / (sd / math.sqrt(len(d)))) if sd > 0 else 0.0
    return mean, z, len(d)


def summary_box(graded, with_mkt, base):
    n = len(graded)
    if n < 100:
        stage = f"Too early to read: {n} graded games. Treat everything below as noise until about 300."
    elif n < 300:
        stage = f"Early read: {n} graded games. Patterns can still flip; about 300 is where they start to mean something."
    else:
        stage = f"{n} graded games: enough for the answers below to mean something."
    lines = []
    # 1. does the model beat the league average?
    if base:
        mean, z, _ = _compare(graded, "lam_final", None, base)
        if mean is None:
            a = "Not enough games yet."
        elif n < 100:
            a = f"Too few games to tell. So far it's {'ahead' if mean < 0 else 'behind'}, which means nothing yet."
        elif mean < 0 and z <= -2:
            a = "Yes, clearly. The model beats guessing the league average every game."
        elif mean < 0:
            a = "Slightly ahead, but not by enough to rule out luck yet."
        else:
            a = "No, not so far. Guessing the league average every game has done as well or better."
        lines.append(("Is the model better than a league-average guess?", a))
    # 2. which version is best?
    if with_mkt:
        names = {"lam_final": "the blend shown on the cards", "lam_mkt": "the market-only number",
                 "lam_team_xg": "the team-stats number"}
        scores = {k: sum(_ll(m.num(r[k]), int(r["total_1p"])) for r in with_mkt if m.num(r.get(k)) is not None)
                  / max(1, sum(1 for r in with_mkt if m.num(r.get(k)) is not None)) for k in names}
        best = min(scores, key=scores.get)
        a = f"So far, {names[best]} grades best."
        mm, zm, _ = _compare(with_mkt, "lam_mkt", "lam_final")
        mt, zt, _ = _compare(with_mkt, "lam_team_xg", "lam_final")
        if len(with_mkt) < 100:
            a += " Too few games to act on that yet; keep the 50/50 blend."
        elif mm is not None and zm <= -2:
            a += " The market-only number is clearly beating the blend, so the blend should lean more on the market."
        elif mt is not None and zt <= -2:
            a += " The team-stats number is clearly beating the blend, so the blend should lean more on team stats."
        else:
            a += " The gaps are small enough to be luck, so keep the 50/50 blend for now."
        lines.append(("Which version should I trust most?", a))
    # 3. calibration
    pred = sum(m.num(r["p_o15"]) for r in graded) / n
    act = sum(1 for r in graded if int(r["total_1p"]) >= 2) / n
    se = math.sqrt(max(pred * (1 - pred), 1e-9) / n)
    gap = act - pred
    if n < 50:
        a = (f"Too few games to tell. So far it expected overs {100 * pred:.0f}% of the time "
             f"and they hit {100 * act:.0f}%.")
    elif abs(gap) <= 2 * se:
        a = (f"Yes. It expected overs {100 * pred:.0f}% of the time and they hit {100 * act:.0f}%, "
             "within normal luck.")
    elif gap > 0:
        a = (f"It's running low: it expected overs {100 * pred:.0f}% of the time but they hit {100 * act:.0f}%. "
             "Its over prices may be too long and its under prices too short.")
    else:
        a = (f"It's running high: it expected overs {100 * pred:.0f}% of the time but they hit only {100 * act:.0f}%. "
             "Its over prices may be too short and its under prices too long.")
    lines.append(("When it says 55%, does it hit about 55%?", a))
    body = "".join(f"<p class='row'><b>{e(q)}</b><br>{e(a)}</p>" for q, a in lines)
    return f"<div class='card'><h2>Summary</h2><p class='note'>{e(stage)}</p>{body}</div>"


def results_tab(preds, P):
    graded = [r for r in preds if r.get("total_1p", "") != "" and m.num(r.get("lam_final")) is not None]
    if not graded:
        return "<p class='note'>No graded games yet. Each game's numbers freeze at puck drop and are graded after the final.</p>"
    base = None
    if P and P.get("share_by_season"):
        last = P["share_by_season"].get(str(m.TEST_SEASON)) or list(P["share_by_season"].values())[-1]
        base = last["avg_1p"]

    def pairs(key, sel=None):
        return [(m.num(r[key]), int(r["total_1p"])) for r in (sel or graded) if m.num(r.get(key)) is not None]

    with_mkt = [r for r in graded if m.num(r.get("lam_mkt")) is not None]
    rows = [("Final (blend)", m.metrics(pairs("lam_final"))),
            ("Team, goals only", m.metrics(pairs("lam_team_goals"))),
            ("Team + xG", m.metrics(pairs("lam_team_xg")))]
    if base:
        rows.append(("League average (baseline)", m.metrics([(base, int(r["total_1p"])) for r in graded])))
    h = summary_box(graded, with_mkt, base) + "<h3>All graded games</h3>" + metric_table(rows)
    if with_mkt:
        h += "<h3>Games with a market total</h3>" + metric_table([
            ("Final (blend)", m.metrics(pairs("lam_final", with_mkt))),
            ("Market only", m.metrics(pairs("lam_mkt", with_mkt))),
            ("Team + xG", m.metrics(pairs("lam_team_xg", with_mkt)))])
    h += ("<p class='note'>Lower log loss and Brier are better. A version only beats the baseline for real once the gap "
          "holds over a few hundred games.</p>")
    h += "<h3>Calibration (final)</h3>" + calib_table(m.calibration(
        [(m.num(r["p_o15"]), 1 if int(r["total_1p"]) >= 2 else 0) for r in graded]))
    h += ("<h3>Recent games</h3><table><tr><th class='l'>Game</th><th>λ</th><th>Over 1.5</th><th>1P goals</th></tr>")
    for r in sorted(graded, key=lambda r: r["start_et"], reverse=True)[:25]:
        hit = int(r["total_1p"]) >= 2
        h += (f"<tr><td class='l'>{e(r['date_et'][5:])} {e(r['away'])} @ {e(r['home'])}</td><td>{f(r['lam_final'])}</td>"
              f"<td>{pct(r['p_o15'], 0)}</td><td>{r['total_1p']}{' ✓' if hit else ''}</td></tr>")
    return h + "</table>"


def v2_section(P):
    v2 = P.get("v2")
    title = "<div class='card'><h2>Upgrade: first-period xG + goalie history</h2>"
    if not v2:
        return (title + "<p class='note'>Waiting for MoneyPuck shot data. It loads automatically; once it's in, "
                "the upgrade is tested here.</p></div>")
    if v2.get("status") != "fitted":
        return title + f"<p class='note'>Not tested yet: {e(v2.get('status', ''))}.</p></div>"
    t = v2["test"]
    live = P.get("live", "v1")
    verdict = ("Live: the upgrade beat the original on the test season, so the cards use it."
               if live == "v2" else
               "Not live: the upgrade did not beat the original on the test season, so the cards keep the original.")
    p2 = v2["params"]
    if v2.get("goalies_dropped"):
        verdict += " Goalie history made it worse on the test season, so that part is switched off."
    gk = "off" if p2.get("gK") is None else f"{p2['gK']:g} xG, earlier seasons weighted {p2['gc']:g}"
    return (title + f"<p class='row'><b>{e(verdict)}</b></p>"
            + metric_table([("Upgrade (team + goalies)", t["v2"]), ("Upgrade, team only", t["v2_team_only"]),
                            ("Original", t["v1"]), ("League average", t["baseline"])])
            + "<p class='note'>Test season, games the fit never saw. Lower log loss and Brier are better.</p><table>"
            + f"<tr><td class='l'>Weight on xG vs goals, first period</td><td>{p2['wx1']:g}</td></tr>"
            + f"<tr><td class='l'>Weight on xG vs goals, full game</td><td>{p2['wxf']:g}</td></tr>"
            + f"<tr><td class='l'>Weight on full game vs first period</td><td>{p2['wf']:g}</td></tr>"
            + f"<tr><td class='l'>Team shrinkage (games)</td><td>{p2['k']:g}</td></tr>"
            + f"<tr><td class='l'>Goalie shrinkage</td><td>{e(gk)}</td></tr></table>"
            + "<h3>Upgrade calibration (test season)</h3>" + calib_table(v2.get("test_calibration")) + "</div>")


def backtest_tab(P):
    if not P or "params" not in P:
        return "<p class='note'>The model fits itself after the first run finishes loading past seasons.</p>"
    p = P["params"]
    h = v2_section(P) + (f"<p class='note'>Fitted on {e(P['fitted_on'])}, tested on {e(P['tested_on'])} (games the fit never saw). "
         f"Each game only used results from earlier dates. Frozen {e(P['fitted_at'])}.</p>"
         "<h3>Test season</h3>" + metric_table([("Model", P["test"]["model"]), ("League average", P["test"]["baseline"])])
         + "<h3>Fit season</h3>" + metric_table([("Model", P["fit"]["model"]), ("League average", P["fit"]["baseline"])])
         + "<h3>Test-season calibration</h3>" + calib_table(P.get("test_calibration")))
    h += ("<h3>Fitted settings</h3><table>"
          f"<tr><td class='l'>Shrinkage (games of league-average prior)</td><td>{p['k']}</td></tr>"
          f"<tr><td class='l'>Weight on full-game goals vs 1P goals</td><td>{p['wf']}</td></tr>"
          f"<tr><td class='l'>Carry-over of last season's team ratings</td><td>{p['c']}</td></tr>"
          f"<tr><td class='l'>Back-to-back: own scoring ×</td><td>{p['b2b_score']}</td></tr>"
          f"<tr><td class='l'>Back-to-back: opponent scoring ×</td><td>{p['b2b_concede']}</td></tr>"
          f"<tr><td class='l'>First-period share of all goals (backtest; live cards use this season's rolling rate)</td><td>{100 * P['share']:.1f}%</td></tr></table>")
    h += "<h3>First period by season</h3><table><tr><th class='l'>Season</th><th>Games</th><th>Avg 1P</th><th>Avg full</th><th>Share</th></tr>"
    for y, s in sorted(P.get("share_by_season", {}).items()):
        h += (f"<tr><td class='l'>{y}-{str(int(y) + 1)[2:]}</td><td>{s['games']}</td><td>{s['avg_1p']:.2f}</td>"
              f"<td>{s['avg_full']:.2f}</td><td>{100 * s['share']:.1f}%</td></tr>")
    fx = P.get("fixed", {})
    h += (f"</table><p class='note'>Set before looking at results: market weight {fx.get('market_weight')}, "
          f"xG weight {fx.get('xg_weight')}, goalie shrinkage {fx.get('goalie_k')} xG, goalie cap {fx.get('goalie_cap')}.</p>")
    return h


def main():
    preds = m.read_csv(m.PREDS)
    P = json.load(open(m.PARAMS)) if os.path.exists(m.PARAMS) else None
    st = json.load(open(m.STATUS)) if os.path.exists(m.STATUS) else {}
    upcoming = sorted([r for r in preds if r.get("total_1p", "") == "" and r.get("lam_final")],
                      key=lambda r: r["start_et"])
    cutoff = (datetime.now(m.ET)).strftime("%Y-%m-%d")
    upcoming = [r for r in upcoming if r["date_et"] >= cutoff or r.get("frozen") != "1"]
    warn = "".join(f"<p class='warn'>{e(n)}</p>" for n in st.get("notes", []))
    cards = "".join(card(r) for r in upcoming) or "<p class='note'>No upcoming games priced right now.</p>"
    page = ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>NHL 1st period</title><style>{CSS}</style></head><body><main>{__import__('nav').tabs('nhl')}"
            "<div class='sub2'><a href='nhl.html'>Games</a><a class='on' href='nhl1p.html'>1st period</a></div>"
            f"<h1>NHL first period: over 1.5</h1><p class='sub'>Updated {e(time12(st.get('run_et', '')))} · "
            + (f"Model {e(st['model'].split(' ')[0])} · " if st.get('model') else "")
            + (f"1P share this season {100 * st['share']:.1f}% ({st.get('share_games', 0)} games)" if st.get('share') else "")
            + "</p>" + warn +
            "<div class='seg'><button class='on' data-t='t1'>Today</button><button data-t='t2'>Results</button>"
            "<button data-t='t3'>Backtest</button></div>"
            f"<div class='tab on' id='t1'>{cards}<p class='note'>Fair prices are decimal with no margin. "
            "Starting goalies are shown for reference; backtests found they don't improve first-period prices, "
            "so they don't change the numbers.</p></div>"
            f"<div class='tab' id='t2'>{results_tab(preds, P)}</div>"
            f"<div class='tab' id='t3'>{backtest_tab(P)}</div>"
            f"</main><script>{JS}</script></body></html>")
    os.makedirs("docs", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"wrote {OUT}: {len(upcoming)} cards")


if __name__ == "__main__":
    main()
