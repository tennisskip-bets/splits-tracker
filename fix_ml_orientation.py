"""Repair moneyline prices that were attached to the wrong team.

ScoresAndOdds can list a game's two teams in a different order on the main page (where the prices come from)
than on the consensus page (where the splits come from) - for example neutral-site games. When that happens the
price lands on the wrong team and the favorite shows as the underdog.

Test used: the spread row for the same game. If a team is getting 2.5+ points on the spread but its moneyline
price makes it the favorite (or the reverse), the two prices are swapped back. Safe to run every time:
rows that are already right are not touched.
"""
import csv
import sys

LOG = "splits_log.csv"
MIN_SPREAD = 2.5


def num(x):
    try:
        return float(str(x).replace("o", "").replace("u", ""))
    except ValueError:
        return None


def main(path=LOG):
    import io
    with open(path, newline="", encoding="utf-8") as f:
        text = f.read()
    eol = "\r\n" if "\r\n" in text[:5000] else "\n"
    rows = list(csv.reader(io.StringIO(text, newline="")))
    head = rows[0]
    ix = {h: i for i, h in enumerate(head)}
    need = ("ts_et", "slug", "market", "line_a", "line_b")
    if any(k not in ix for k in need):
        print("fix_ml_orientation: unexpected columns, skipped")
        return
    import gamekey
    renamed = gamekey.repair_rows(rows[1:], ix["slug"], ix["ts_et"])     # first meetings of teams that already met twice
    if renamed:
        print(f"rematches: {renamed} splits rows moved to the first meeting")
    spreads = {}
    for r in rows[1:]:
        if len(r) > ix["line_b"] and r[ix["market"]] == "spread":
            v = num(r[ix["line_a"]])
            if v is not None:
                spreads.setdefault(r[ix["slug"]], []).append((r[ix["ts_et"]], v))
    fixed, games = 0, set()
    for r in rows[1:]:
        if len(r) <= ix["line_b"] or r[ix["market"]] != "moneyline":
            continue
        a, b = num(r[ix["line_a"]]), num(r[ix["line_b"]])
        sp = spreads.get(r[ix["slug"]])
        if a is None or b is None or not sp or a == b:
            continue
        ts = r[ix["ts_et"]]
        before = [v for t, v in sp if t <= ts]
        line = before[-1] if before else sp[0][1]
        if abs(line) < MIN_SPREAD:
            continue
        a_is_fav_by_price = a < b          # American: the lower number is the favorite
        a_is_fav_by_spread = line < 0      # side A laying points
        if a_is_fav_by_price != a_is_fav_by_spread:
            r[ix["line_a"]], r[ix["line_b"]] = r[ix["line_b"]], r[ix["line_a"]]
            fixed += 1
            games.add(r[ix["slug"]])
    if fixed or renamed:
        buf = io.StringIO()
        csv.writer(buf, lineterminator=eol).writerows(rows)
        out = buf.getvalue()
        if not text.endswith(eol):
            out = out[:-len(eol)]
        # safety: only the price columns and repaired names may differ, and the line count must be unchanged
        if out.count("\n") != text.count("\n"):
            print("fix_ml_orientation: line count would change, file left alone")
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write(out)
    print(f"fix_ml_orientation: swapped prices on {fixed} moneyline rows in {len(games)} games")


if __name__ == "__main__":
    main(*sys.argv[1:2])
