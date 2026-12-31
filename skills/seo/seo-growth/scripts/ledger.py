#!/usr/bin/env python3
"""A log of your SEO changes, and when each one is ready to measure.

Rows are only ever added, never edited. Local file only. It does not schedule
or remind: run "due" when you want to know what to check.
"""
import argparse
import csv
from datetime import date, timedelta
from pathlib import Path
import re

try:
    import fcntl
except ImportError:  # Windows has no fcntl. Do not run two copies at once there.
    fcntl = None

HEADER = ["id", "date", "state", "note"]
STATES = ["proposed", "draft", "held", "live", "recrawled", "reviewed", "closed"]


def record(events, uid, when, state, note):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", uid):
        raise ValueError("Use letters, numbers, - and _ in the ID")
    if not note.strip() or note.lstrip()[0] in "=+-@" or state not in STATES:
        raise ValueError("Check the note and the state")
    prior = events.setdefault(uid, [])
    if prior and (when < prior[-1][0] or prior[-1][1] in ("closed", "reviewed")):
        raise ValueError("Dates must go forward. Use a new ID after a change is closed.")
    if prior and prior[-1] == (when, state, note):
        raise ValueError("This row is already in the log")
    earlier = {s for _, s, _ in prior}
    if "live" in earlier and state not in ("recrawled", "reviewed", "closed"):
        raise ValueError("Use a new ID for another change to the same page")
    if state in ("recrawled", "reviewed") and "live" not in earlier:
        raise ValueError("Log the change as live first")
    prior.append((when, state, note))


def windows(live, crawl=None):
    """28 full days before the change, and 28 after it (or after Google's next crawl)."""
    day = timedelta(days=1)
    start = (crawl or live) + day
    return (live - 28 * day, live - day), (start, start + 27 * day)


def due(events, as_of):
    for uid, history in sorted(events.items()):
        if history[-1][1] in ("reviewed", "closed"):
            continue
        live = next((d for d, s, _ in history if s == "live"), None)
        if live is None:
            continue
        crawl = next((d for d, s, _ in history if s == "recrawled"), None)
        before, after = windows(live, crawl)
        yield [uid, *before, *after, "recorded" if crawl else "check crawl",
               "due" if after[1] <= as_of else "waiting"]


def run(args):
    adding = args.action == "add"
    events = {}
    with args.file.open("a+" if adding else "r", encoding="utf-8", newline="") as f:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX if adding else fcntl.LOCK_SH)
        f.seek(0)
        reader = csv.reader(f, strict=True)
        header = next(reader, None)
        if header != HEADER and not (adding and header is None):
            raise ValueError(f"{args.file} is not a change log. Its first line must be {','.join(HEADER)}")
        for uid, d, state, note in reader:
            record(events, uid, date.fromisoformat(d), state, note)
        if adding:
            record(events, args.id, args.date, args.state, args.note)
            f.seek(0)
            if header and not f.read().endswith(("\r", "\n")):
                raise ValueError("The last line is cut off. Fix the file before adding to it.")
            f.seek(0, 2)
            writer = csv.writer(f)
            if not header:
                writer.writerow(HEADER)
            writer.writerow([args.id, args.date, args.state, args.note])
            print(f"Added {args.id} {args.state}")
        else:
            print("id,before_start,before_end,after_start,after_end,crawl,status")
            for row in due(events, args.as_of):
                print(*row, sep=",")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", type=Path, required=True, help="your changes.csv, created on first use")
    sub = p.add_subparsers(required=True, dest="action")
    a = sub.add_parser("add", help="log one step of a change")
    a.add_argument("--id", required=True, help="one ID per change, for example EXP-01")
    a.add_argument("--date", type=date.fromisoformat, required=True, help="YYYY-MM-DD")
    a.add_argument("--state", choices=STATES, required=True)
    a.add_argument("--note", required=True)
    b = sub.add_parser("due", help="list changes and when to measure them")
    b.add_argument("--as-of", required=True, type=date.fromisoformat, help="last complete day of data, YYYY-MM-DD")
    args = p.parse_args()
    try:
        run(args)
    except (ValueError, OSError, csv.Error) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
