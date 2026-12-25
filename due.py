"""Is it time to run a page again? Usage: python due.py <status file> <minutes> [first hour ET] [last hour ET]
Reads the time written in the page's own status file and prints go=yes or go=no. Unreadable or missing means yes."""
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def due(path, minutes, lo=0, hi=24, now=None):
    now = now or datetime.now(ET)
    h = now.hour
    if not (lo <= h < hi if lo < hi else h >= lo or h < hi):
        return False
    try:
        m = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d [AP]M) ET", open(path, encoding="utf-8").readline())
        last = datetime.strptime(m.group(1), "%Y-%m-%d %I:%M %p").replace(tzinfo=ET)
    except (OSError, AttributeError, ValueError):
        return True
    return (now - last).total_seconds() >= minutes * 60


if __name__ == "__main__":
    a = sys.argv
    print("go=" + ("yes" if due(a[1], float(a[2]), *(int(x) for x in a[3:5])) else "no"))
