"""Keep splits_log.csv small: finished months move to their own file, splits_log_2026-12.csv and so on.

splits_log.csv always holds the newest rows, so collecting works as before. A month moves out three days after it ends,
which leaves time for late fixes to games that run across the month change. build_page.read_rows() reads every file together,
so pages and reports still see the whole season. Safe to run every time: it does nothing when there is nothing to move.
Nothing is ever deleted: the new files are checked row by row before the old one is replaced.
"""
import csv
import io
import os
import re
from collections import Counter
from datetime import datetime, timedelta

LOG = "splits_log.csv"
WAIT = 3                                     # days after a month ends before it moves
MONTH = re.compile(r"^\d{4}-\d{2}$")


def month_file(m):
    return f"splits_log_{m}.csv"


def load(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        text = f.read()
    rows = [r for r in csv.reader(io.StringIO(text, newline="")) if r]
    return rows[0], rows[1:], "\r\n" if "\r\n" in text[:5000] else "\n"


def save(path, head, rows, eol):
    with open(path + ".tmp", "w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator=eol).writerows([head, *rows])


def main():
    head, rows, eol = load(LOG)
    if not rows or head[0] != "ts_et":
        print("split_log: nothing to do")
        return
    newest = max(r[0] for r in rows if MONTH.match(r[0][:7]))
    keep = (datetime.strptime(newest[:10], "%Y-%m-%d") - timedelta(days=WAIT)).strftime("%Y-%m")
    old = {}
    for r in rows:
        if MONTH.match(r[0][:7]) and r[0][:7] < keep:
            old.setdefault(r[0][:7], []).append(r)
    if not old:
        print("split_log: no finished month to move")
        return
    live = [r for r in rows if not MONTH.match(r[0][:7]) or r[0][:7] >= keep]
    plan = []
    for m, new in sorted(old.items()):
        path, have = month_file(m), []
        if os.path.exists(path):             # a month file from before: add only rows it doesn't have
            h, have, _ = load(path)
            if h != head:
                raise SystemExit(f"split_log: {path} has other columns, nothing moved")
            left = Counter(map(tuple, have))
            extra = []
            for r in new:
                if left[tuple(r)]:
                    left[tuple(r)] -= 1
                else:
                    extra.append(r)
            new = extra
        plan.append((path, have + new))
    plan.append((LOG, live))
    for path, L in plan:                     # write everything beside the real files and read it back first
        save(path, head, L, eol)
        h, back, _ = load(path + ".tmp")
        if h != head or back != L:
            for p, _ in plan:
                if os.path.exists(p + ".tmp"):
                    os.remove(p + ".tmp")
            raise SystemExit(f"split_log: {path} did not read back the same, nothing moved")
    for path, _ in plan:
        os.replace(path + ".tmp", path)
    print("split_log: moved " + ", ".join(f"{len(v):,} rows to {month_file(m)}" for m, v in sorted(old.items())) + f"; {len(live):,} rows stay in {LOG}")


if __name__ == "__main__":
    main()
