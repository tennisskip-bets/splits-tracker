"""Report section for our own NCAAB model: how close it gets to the final, and its record against the opening and closing line.

"Live" = the number was saved before tip-off. "Filled in" = calculated afterward from earlier games only, because the model did
not exist yet. Only the live rows are a fair test. Counts only, no recommendation.
"""
import csv
import os
from collections import defaultdict

LOG = "ncaab_model_log.csv"
KIND = (("live", "Live (saved before tip)"), ("replay", "Filled in afterward"))
CHIP = {"spread": 3, "total": 4}
_rows = None


def log():
    global _rows
    if _rows is None:
        _rows = {}
        if os.path.exists(LOG):
            with open(LOG, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    _rows[r["slug"]] = r                     # sorted by date, so the latest meeting wins
    return _rows


def is_live(slug):
    return (log().get(slug) or {}).get("kind") == "live"


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def section(games, projs):
    from combos_report import sample, table, wl_cells
    L = log()
    miss = defaultdict(list)                                 # (market, kind) -> [(line, ours, warren, haslam misses)]
    rec, toward = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0, 0.0, 0])
    for g in games:
        r = L.get(g["slug"])
        if not r:
            continue
        pr = projs.get(g["slug"]) or {}
        for mk, ck, col in (("spread", "cs", "spread_away"), ("total", "ct", "proj_total")):
            c = g.get(ck)
            if not c:
                continue
            fin = g["res"]["h"] - g["res"]["a"] if mk == "spread" else g["res"]["h"] + g["res"]["a"]
            nums = [fl((pr.get(k) or {}).get(col)) for k in ("ours", "warren", "haslam")]
            if None not in nums:
                miss[(mk, r["kind"])].append([abs(fin - x) for x in (c["close"], *nums)])
            ours = fl(r["spread" if mk == "spread" else "total"])
            early = (fl(r["early_spread"]), fl(r["early_line"])) if mk == "spread" else (fl(r["early_total"]), fl(r["early_total_line"]))
            for name, mine, line in (("close", ours, c["close"]), ("open", ours, fl(r["open_line" if mk == "spread" else "open_total"])),
                                     ("early", *early)):
                if mine is None or line is None or mine == line:
                    continue
                up, gap = mine > line, abs(mine - line)
                keys = [(mk, r["kind"], name, "all")] + ([(mk, r["kind"], name, "chip")] if gap >= CHIP[mk] else [])
                for k in keys:
                    if fin != line:
                        rec[k][0 if (fin > line) == up else 1] += 1
                    if name != "close":
                        mv = (c["close"] - line) * (1 if up else -1)
                        t = toward[k]
                        t[0] += mv > 0
                        t[1] += mv < 0
                        t[2] += mv
                        t[3] += 1
    acc = []
    for mk in ("spread", "total"):
        for kind, lab in KIND:
            v = miss[(mk, kind)]
            if not v:
                acc.append(f"<tr><td class='l'>{mk.title()} · {lab}</td><td>0</td><td colspan='4'>none yet</td></tr>")
                continue
            a = [sum(x[i] for x in v) / len(v) for i in range(4)]
            acc.append(f"<tr><td class='l'>{mk.title()} · {lab}</td><td>{len(v)}</td>" + "".join(f"<td>{x:.2f}</td>" for x in a) + "</tr>")
    names = (("close", "closing line"), ("open", "opening line"), ("early", "first line we saw"))
    rows = []
    for mk in ("spread", "total"):
        for kind, lab in KIND:
            rows.append(f"<tr class='bh'><td class='l' colspan='8'><b>{mk.title()} · {lab}</b></td></tr>")
            for name, txt in names:
                if kind == "replay" and name == "early":
                    continue
                for cut, ct in (("all", ""), ("chip", f", {CHIP[mk]}+ points apart")):
                    k = (mk, kind, name, cut)
                    w, l = rec.get(k, [0, 0])
                    t = toward.get(k)
                    mv = (f"<td>{100 * t[0] / (t[0] + t[1]):.0f}%</td><td>{t[2] / t[3]:+.2f}</td>" if t and t[0] + t[1] else "<td>-</td><td>-</td>")
                    rows.append(f"<tr><td class='l'>vs {txt}{ct}</td>{wl_cells(w, l)}{mv}<td>{sample(w + l)}</td></tr>")
    return ("<details class='sec' id='ourmodel'><summary class='big'>Our model: accuracy, and record vs the opening and closing line</summary>"
            "<p class='sub'>Settings were frozen Dec 24, 2026. <b>Live</b> rows count numbers saved before tip-off and are the fair test. "
            "<b>Filled in</b> rows were calculated afterward from earlier games only. Break-even at 1.91 is 52.4%.</p>"
            "<h3>Average miss, in points (lower is better)</h3><p class='sub'>Only games where all three models had a number.</p>"
            + table(["Group", "Games", "Closing line", "Our model", "WarrenNolan", "Haslametrics"], acc)
            + "<h3>Our side's record</h3><p class='sub'>&ldquo;First line we saw&rdquo; compares our number with the book's at the first moment both existed, "
            "so it is a line that was really there. &ldquo;Moved toward us&rdquo; = of the lines that moved by the close, how many moved toward our number. "
            "&ldquo;Avg move&rdquo; = points toward us (+) or away (-).</p>"
            + table(["Group", "Games", "Won", "Win %", "95% range", "Moved toward us", "Avg move", "Sample"], rows) + "</details>")
