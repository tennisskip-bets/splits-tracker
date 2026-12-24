"""Full-season tests that need only closing lines and final scores (season_games.csv, written by season.py).

The tracker's own splits only go back to early December, so 500-ish graded games. The season log has several thousand finished
games with a closing line, which is enough to check the things that do not need splits:
  1. how often the underdog covers and the Over hits, by size of spread and total
  2. each named system (systems.py) applied to every game in the log, by season
  3. how line moves (opening line to close) did, once opening lines are saved
Rules are the ones already written in systems.py and tags.py; nothing here is tuned to the results. Records only.
Break-even at 1.91 (-110) is 52.4%. Units are at the saved closing price when there is one, else at 1.91.
"""
import csv
import html
import json
import math
import os

BREAK_EVEN = 52.4
SEASON_NAME = {"2025": "2024-25", "2026": "2025-26", "2027": "2026-27"}
OUT = os.path.join("docs", "fullseason.json")


def fnum(x):
    try:
        v = float(x)
        return v
    except (TypeError, ValueError):
        return None


def dec(american):
    a = fnum(american)
    if a is None or a == 0:
        return None
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def wilson(w, n, z=1.96):
    if not n:
        return None
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, c - h), min(1, c + h)


def load(path="season_games.csv"):
    rows = []
    if not os.path.exists(path):
        return rows
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        sa, sh = fnum(r.get("away_score")), fnum(r.get("home_score"))
        sp, tot = fnum(r.get("spread_away")), fnum(r.get("total"))
        if sa is None or sh is None or sp is None:
            continue
        rows.append({"id": r["event_id"], "date": r["date_et"], "season": r["season"], "away": r["away"], "home": r["home"],
                     "away_id": r["away_id"], "home_id": r["home_id"], "sa": sa, "sh": sh, "sp": sp, "tot": tot,
                     "osp": fnum(r.get("open_spread_away")), "otot": fnum(r.get("open_total")),
                     "px_a": dec(r.get("spread_px_away")), "px_h": dec(r.get("spread_px_home")),
                     "px_o": dec(r.get("over_px")), "px_u": dec(r.get("under_px"))})
    rows.sort(key=lambda g: (g["date"], g["id"]))
    return rows


class Tally:
    def __init__(self):
        self.w = self.l = self.p = 0
        self.units = 0.0

    def add(self, result, price=None):
        """result: 1 win, 0 loss, None push. price: decimal odds of the bet, else 1.91."""
        if result is None:
            self.p += 1
        elif result:
            self.w += 1
            self.units += (price or 1.909) - 1
        else:
            self.l += 1
            self.units -= 1

    @property
    def n(self):
        return self.w + self.l

    def cells(self):
        if not self.n:
            return "<td>0</td><td>-</td><td>-</td><td></td><td></td><td></td>"
        lo, hi = wilson(self.w, self.n)
        pct = 100 * self.w / self.n
        return (f"<td>{self.n}</td><td>{self.w}-{self.l}</td><td>{pct:.1f}%</td><td>{100 * lo:.0f}-{100 * hi:.0f}%</td>"
                f"<td>{pct - BREAK_EVEN:+.1f}</td><td>{self.units:+.1f}</td>")

    def as_list(self):
        return [self.w, self.l, self.p, round(self.units, 2)]


HEAD = ["Games", "Record", "Win %", "95% range", "vs 52.4%", "Units"]


def table(first, rows):
    th = f"<th class='l'>{first}</th>" + "".join(f"<th>{h}</th>" for h in HEAD)
    return f"<div class='tw'><table><tr>{th}</tr>{''.join(rows)}</table></div>"


def tr(label, t):
    return f"<tr><td class='l'>{label}</td>{t.cells()}</tr>"


def sname(s):
    return SEASON_NAME.get(s, s)


def band(x, edges):
    for lo, hi, lab in edges:
        if lo <= x < hi:
            return lab
    return None


SPREAD_BANDS = [(0, 3, "0 to 2.5"), (3, 6, "3 to 5.5"), (6, 9, "6 to 8.5"), (9, 12, "9 to 11.5"), (12, 16, "12 to 15.5"), (16, 99, "16+")]
TOTAL_BANDS = [(0, 130, "under 130"), (130, 140, "130 to 139.5"), (140, 150, "140 to 149.5"), (150, 160, "150 to 159.5"), (160, 999, "160+")]


def dog_cover(g):
    """(side 'away'/'home' that is the underdog, covered 1/0/None). Pick'em: no underdog."""
    m = g["sa"] - g["sh"]
    if g["sp"] == 0:
        return None, None
    dog = "away" if g["sp"] > 0 else "home"
    v = m + g["sp"]
    if v == 0:
        return dog, None
    return dog, 1 if ((v > 0) == (dog == "away")) else 0


def bands_section(rows, seasons):
    out = []
    tabs = {}
    for g in rows:
        dog, res = dog_cover(g)
        b = band(abs(g["sp"]), SPREAD_BANDS)
        if dog and b:
            for s in (g["season"], "all"):
                tabs.setdefault(("dog", b, s), Tally()).add(res)
        if g["tot"] is not None:
            tb = band(g["tot"], TOTAL_BANDS)
            t = g["sa"] + g["sh"]
            if tb:
                r = None if t == g["tot"] else (1 if t > g["tot"] else 0)
                for s in (g["season"], "all"):
                    tabs.setdefault(("over", tb, s), Tally()).add(r)
    for kind, bands, title, first in (("dog", SPREAD_BANDS, "Underdog covered the closing spread, by size of the spread", "Spread size"),
                                      ("over", TOTAL_BANDS, "Game went Over the closing total, by size of the total", "Total")):
        rws = []
        for lo, hi, lab in bands:
            for s in seasons + ["all"]:
                t = tabs.get((kind, lab, s))
                if t and t.n:
                    rws.append(tr(f"{lab} · {'all seasons' if s == 'all' else sname(s)}", t))
        out.append(f"<h3>{title}</h3>" + table(first, rws))
    return "".join(out)


def conf_flag(g):
    try:
        import systems
        return systems.conf_same(g["away"], g["home"])
    except Exception:
        return None


def system_results(rows, seasons):
    import systems
    # each team's previous finished game, for the "lost and did not cover" system
    prev, last_state = {}, {}
    for g in rows:
        for side, tid in (("away", g["away_id"]), ("home", g["home_id"])):
            prev[(g["id"], side)] = last_state.get(tid)
        m = g["sa"] - g["sh"]
        for side, tid, mine in (("away", g["away_id"], m), ("home", g["home_id"], -m)):
            line = g["sp"] if side == "away" else -g["sp"]
            v = mine + line
            last_state[tid] = (mine < 0) and (v < 0)           # lost outright and did not cover
    out = []
    for s in systems.SYSTEMS:
        res = {}
        coverage = [0, 0]
        for g in rows:
            sp = g["sp"]
            if s["side"] == "dog":
                if sp == 0:
                    continue
                side = "away" if sp > 0 else "home"
            else:
                side = s["side"]
            line = sp if side == "away" else -sp
            if not (s["lo"] <= line <= s["hi"]):
                continue
            if s["conf"]:
                cf = conf_flag(g)
                coverage[1] += 1
                if cf is None:
                    continue
                coverage[0] += 1
                if (s["conf"] == "same") != bool(cf):
                    continue
            if s.get("last"):
                st = prev.get((g["id"], s.get("last_of", side)))
                if st is not True:
                    continue
            m = g["sa"] - g["sh"]
            v = (m if side == "away" else -m) + line
            result = None if v == 0 else (1 if v > 0 else 0)
            price = g["px_a"] if side == "away" else g["px_h"]
            cost_side = s.get("cost_of", side)
            cost_px = g["px_a"] if cost_side == "away" else g["px_h"]
            in_price = False
            if s["cost"] and cost_px is not None:
                lo, hi = s["cost"]                                   # American, e.g. -130 to -101 -> decimal 1.77 to 1.99
                in_price = dec(lo) - 0.0005 <= cost_px <= dec(hi) + 0.0005
            for sea in (g["season"], "all"):
                res.setdefault(("line", sea), Tally()).add(result, price)
                if s["cost"] and in_price:
                    res.setdefault(("price", sea), Tally()).add(result, price)
        out.append((s, res, coverage))
    return out


def systems_section(rows, seasons):
    import systems
    parts = ["<p class='sub'>Each system applied to every game in the season log, using the closing spread. "
             "\"Line range only\" ignores the price and last-game parts of a system; \"with price\" adds the price filter on games where the "
             "closing price is saved (it fills in as the log is rechecked). Same-conference systems only use games where both teams are in "
             "our conference table. Units are at the saved price, else at 1.91.</p>"]
    for s, res, cov in system_results(rows, seasons):
        tag = systems.tag(s)
        rws = []
        for kind, lab in (("line", "line range" + (" + last-game part" if s.get("last") else "") + (" + same conference" if s["conf"] == "same" else "")),
                          ("price", "with price filter")):
            for sea in seasons + ["all"]:
                t = res.get((kind, sea))
                if t and t.n:
                    rws.append(tr(f"{lab} · {'all seasons' if sea == 'all' else sname(sea)}", t))
        note = ""
        if cov[1] and s["conf"]:
            note = f" <small>(conference known for {cov[0]} of {cov[1]} games in range)</small>"
        parts.append(f"<h3>{tag} · {html.escape(s['short'])}{note}</h3>" + (table("Slice", rws) if rws else "<p class='sub'>No games in range yet.</p>"))
    return "".join(parts)


def moves_section(rows):
    have = [g for g in rows if g["otot"] is not None and g["osp"] is not None]
    if len(have) < 200:
        return (f"<p class='sub'>Opening lines are saved for {len(have)} games so far. This table appears once there are at least 200 "
                "(the Season log workflow adds them 1,500 games per run).</p>")
    tt, ss = {}, {}
    for g in have:
        # total: grade the Over against the closing total
        if g["tot"] is not None:
            d = g["tot"] - g["otot"]
            t = g["sa"] + g["sh"]
            r = None if t == g["tot"] else (1 if t > g["tot"] else 0)
            lab = ("up 3+" if d >= 3 else "up 1.5 to 2.5" if d >= 1.5 else "down 3+" if d <= -3 else "down 1.5 to 2.5" if d <= -1.5 else "within 1")
            for s in (g["season"], "all"):
                tt.setdefault((lab, s), Tally()).add(r)
        # spread: grade the side the line moved toward, against the close
        dsp = g["sp"] - g["osp"]
        if abs(dsp) >= 1:
            toward_away = dsp < 0
            m = g["sa"] - g["sh"]
            v = (m + g["sp"]) if toward_away else -(m + g["sp"])
            r = None if v == 0 else (1 if v > 0 else 0)
            fav_side = "away" if g["sp"] < 0 else ("home" if g["sp"] > 0 else None)
            tw = "away" if toward_away else "home"
            kind = "any" if fav_side is None else ("toward the favorite" if tw == fav_side else "toward the underdog")
            for s in (g["season"], "all"):
                ss.setdefault(("moved 1+ " + kind, s), Tally()).add(r)
                ss.setdefault(("moved 1+ toward either side", s), Tally()).add(r)
    seasons = sorted({g["season"] for g in have})
    order_t = ["up 3+", "up 1.5 to 2.5", "within 1", "down 1.5 to 2.5", "down 3+"]
    rt = [tr(f"Total {lab} · {'all seasons' if s == 'all' else sname(s)}", tt[(lab, s)]) for lab in order_t for s in seasons + ["all"] if (lab, s) in tt]
    order_s = ["moved 1+ toward either side", "moved 1+ toward the favorite", "moved 1+ toward the underdog"]
    rs = [tr(f"Spread {lab} · {'all seasons' if s == 'all' else sname(s)}", ss[(lab, s)]) for lab in order_s for s in seasons + ["all"] if (lab, s) in ss]
    return (f"<p class='sub'>Opening to closing line (DraftKings, from ESPN) on {len(have)} games.</p>"
            "<h3>Total: the Over, graded against the closing total, by how the total moved</h3>" + table("Total move", rt) +
            "<h3>Spread: the side the line moved toward, graded against the closing spread</h3>" + table("Spread move", rs))


def compute():
    rows = load()
    seasons = sorted({g["season"] for g in rows})
    if not rows:
        return "", {}
    html_ = ("<details class='sec'><summary class='big'>Full season: tests that need only closing lines</summary>"
             f"<p class='sub'>{len(rows)} finished games with a closing spread, "
             f"{', '.join(sname(s) + ': ' + str(sum(1 for g in rows if g['season'] == s)) for s in seasons)}. "
             "This is the season log from ESPN (DraftKings lines), not our splits tracker, so it has no splits, only lines and final scores. "
             "At 1.91 (-110) a side needs 52.4% to break even. Records only.</p>"
             "<h3 style='margin-top:14px'>Line moves</h3>" + moves_section(rows) +
             "<h2>Named systems on the full season</h2>" + systems_section(rows, seasons) +
             "<h2>Base rates by size of spread and total</h2>" + bands_section(rows, seasons) + "</details>")
    return html_, {"games": len(rows)}


def section():
    try:
        h, meta = compute()
        os.makedirs("docs", exist_ok=True)
        json.dump(meta, open(OUT, "w"))
        return h
    except Exception as e:
        print("full-season section skipped:", repr(e)[:200])
        return ""


if __name__ == "__main__":
    h = section()
    print(len(h), "chars")
