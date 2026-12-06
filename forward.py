"""Forward test: the same views as the rest of the report, counting only games that tipped on or after FORWARD_START.

Everything looked at before that date was chosen after seeing results. The definitions below are frozen as of that date
(model-distance bands, both-models-agree, views lined up), so this record is the fair one. Counts only, no recommendation.
"""
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import align
import ml_report as ml
import model_calib
import model_pair
from combos_report import side_cover, table, wl_cells, sample

FORWARD_START = datetime(2026, 12, 6, 0, 0, tzinfo=ZoneInfo("America/New_York"))
CUT = {"spread": ("0-0.9", "1-1.9", "2-2.9"), "total": ("0-1.9", "2-3.9")}


def section(games, projs):
    fwd = [g for g in games if g["tip"] >= FORWARD_START]
    cal = model_calib.records(fwd, projs)
    pair = model_pair.records(fwd, projs)
    rows = ""
    for market, cut_txt in (("spread", "3+ from the line"), ("total", "4+ from the line")):
        for code, name in model_calib.MODELS:
            near = [cal.get(f"{market}|{code}|{b}", [0, 0]) for b in CUT[market]]
            allr = cal.get(f"{market}|{code}|all", [0, 0])
            nw, nl = sum(r[0] for r in near), sum(r[1] for r in near)
            fw, fl = allr[0] - nw, allr[1] - nl
            rows += (f"<tr><td class='l'>{market.title()}: {name}, closer than the chip threshold</td>{wl_cells(nw, nl)}<td>{sample(nw + nl)}</td></tr>"
                     f"<tr><td class='l'>{market.title()}: {name}, {cut_txt}</td>{wl_cells(fw, fl)}<td>{sample(fw + fl)}</td></tr>")
    prow = ""
    for market in ("spread", "total"):
        for side in model_pair.SIDES[market]:
            w, l = pair.get(f"{market}|{side}|all", [0, 0])
            prow += f"<tr><td class='l'>{market.title()}: both models on the {side}</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>"
    cells = defaultdict(lambda: [0, 0])
    for g in fwd:
        cs = g["cs"]
        if not cs:
            continue
        mlr = ml.side_records(g["mlp"], g["tip"], g["res"]) if g["mlp"] else []
        ld = align.lead(cs, align.views(cs, mlr))
        if not ld:
            continue
        side, n, d = ld
        cv = side_cover({"away": side == "a"}, g["res"], cs["close"])
        if cv is None or d == "Pick'em":
            continue
        cells[align.key(d, n)][0 if cv else 1] += 1
    arow = ""
    for d in ("Favorite", "Underdog"):
        for n in (1, 2, 3):
            w, l = cells.get(align.key(d, n), [0, 0])
            arow += f"<tr><td class='l'>{d} leads by {align.net_label(n)} views</td>{wl_cells(w, l)}<td>{sample(w + l)}</td></tr>"
    n_games = sum(1 for g in fwd if g.get("cs") or g.get("ct"))
    head = ["Group", "Games", "Won", "Win %", "95% range", "Sample"]
    return ("<details class='sec' id='forward'><summary class='big'>Forward test: games from Dec 6 on</summary>"
            "<p class='sub'>Same groups as the rest of this report, counting only games that tipped on or after Dec 6, 2026. The groups "
            f"and cut-offs are frozen as of that date, so this record was not chosen after seeing results. {n_games} graded games so far. "
            "Expect small samples for weeks. Break-even at -110 is 52.4%.</p>"
            "<h3>Model distance (the chip thresholds)</h3>" + table(head, [rows]) +
            "<h3>Both models on the same side</h3>" + table(head, [prow]) +
            "<h3>Views lined up</h3>" + table(head, [arow]) + "</details>")
