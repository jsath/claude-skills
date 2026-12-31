#!/usr/bin/env python3
"""Compare 28 days before a change with 28 days after, from search to booked call.

Google:        impressions, clicks, visits, enquiries, booked calls
AI assistants: visits, enquiries, booked calls (counted apart from Google)
Everything else: the same three, so you can see if the whole site moved

--search is the daily file from a Search Console export: date, clicks, impressions.
--visits is date, source, medium, page, visits, enquiries, booked_calls. Use
fetch_analytics.py, or export it from your analytics tool by hand.

The day of the change is left out. A blank enquiry or booked call column shows as
"not tracked", never as zero. A before and after does not prove the change did it.
"""
import argparse
from datetime import date
from pathlib import Path
import re

from common import read_table, words, write_table
from ledger import windows

SEARCH = dict(date=["date", "dates"], clicks=["clicks"], impressions=["impressions"])
VISITS = dict(date=["date", "day"], source=["source", "session source"], medium=["medium", "session medium"],
              page=["page", "landing page"], visits=["visits", "sessions"], enquiries=["enquiries"],
              booked_calls=["booked_calls", "booked calls"])
AI_SITES = ("chatgpt.com", "openai.com", "claude.ai", "perplexity.ai", "gemini.google.com",
            "copilot.microsoft.com", "copilot.com", "meta.ai", "grok.com", "deepseek.com", "mistral.ai")
AI_NAMES = {"chatgpt", "openai", "claude", "perplexity", "gemini", "copilot", "grok", "deepseek"}
STEPS = ("visits", "enquiries", "booked_calls")
SMALL = 30


def channel(source, medium):
    """google, ai or other. AI is checked first because Gemini sits on a Google address."""
    source, medium = source.lower().removeprefix("www."), words(medium)
    if medium == "ai" or source in AI_NAMES or any(source == s or source.endswith("." + s) for s in AI_SITES):
        return "ai"
    if medium in ("organic", "organic search", "") and (
            re.fullmatch(r"google(\.[a-z]{2,3}){0,2}", source) or source == "com.google.android.googlequicksearchbox"):
        return "google"
    return "other"


def day(text):
    return date.fromisoformat(f"{text[:4]}-{text[4:6]}-{text[6:]}" if re.fullmatch(r"\d{8}", text) else text[:10])


def total(rows, span, field):
    return sum(r[field] for r in rows if span[0] <= r["day"] <= span[1])


def measure(search_file, visits_file, live, crawl=None, page=None):
    before, after = spans = windows(live, crawl)
    search = [dict(day=day(r["date"]), clicks=float(r["clicks"]), impressions=float(r["impressions"]))
              for r in read_table(search_file, SEARCH)]
    if not search:
        raise ValueError(f"{search_file} has no rows")
    first, last = min(r["day"] for r in search), max(r["day"] for r in search)
    if last < after[1]:
        raise ValueError(f"Too early. Search data ends {last}. Measure once it covers {after[1]}.")
    if first > before[0]:
        raise ValueError(f"Search data starts {first}. Export it from {before[0]}.")
    raw = list(read_table(visits_file, VISITS, optional=("medium", "page", "enquiries", "booked_calls")))
    if not raw:
        raise ValueError(f"{visits_file} has no rows")
    tracked = {}
    for step in STEPS:
        filled = [bool(r[step]) for r in raw]
        if any(filled) and not all(filled):
            raise ValueError(f"{step} is filled in on some rows only. Use 0, or leave the whole column blank.")
        tracked[step] = all(filled)
    if not tracked["visits"]:
        raise ValueError(f"{visits_file} has no visits")
    if page and not any(r["page"] for r in raw):
        raise ValueError("--page needs a page column in the visits file")
    path = (page or "").rstrip("/") or "/"
    rows = [dict(day=day(r["date"]), channel=channel(r["source"], r["medium"]),
                 **{s: float(r[s]) if tracked[s] else 0 for s in STEPS})
            for r in raw if not page or (r["page"].split("?")[0].rstrip("/") or "/") == path]
    notes = []
    seen = [day(r["date"]) for r in raw]
    if min(seen) > before[0] or max(seen) < after[1]:
        notes.append(f"Visits run from {min(seen)} to {max(seen)}. Check that the export covers "
                     f"{before[0]} to {after[1]}.")
    chains = [("google", "impressions", search), ("google", "clicks", search)]
    chains += [(name, step, [r for r in rows if r["channel"] == name])
               for name in ("google", "ai", "other") for step in STEPS]
    table, previous = [], (None, None)
    for name, step, data in chains:
        if not tracked.get(step, True):
            table.append([name, step, "not tracked", "not tracked", "", "", "", ""])
            previous = (None, None)
            continue
        a, b = (round(total(data, span, step)) for span in spans)
        starts = step == "impressions" or (name != "google" and step == "visits")
        rates = ["" if starts or not p else round(100 * v / p, 2) for v, p in zip((a, b), previous)]
        table.append([name, step, a, b, b - a, round(100 * (b - a) / a, 1) if a else "", *rates])
        if name != "other" and max(a, b) < SMALL:
            notes.append(f"{name} {step.replace('_', ' ')}: {a} then {b}. Too few to call a trend.")
        previous = (a, b)
    return spans, table, notes


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--search", type=Path, required=True, help="daily Search Console CSV")
    p.add_argument("--visits", type=Path, required=True, help="daily visits CSV")
    p.add_argument("--changed", type=date.fromisoformat, required=True, help="day the change went live, YYYY-MM-DD")
    p.add_argument("--recrawled", type=date.fromisoformat, help="day Google next crawled the page, if you know it")
    p.add_argument("--page", help="one landing page, like /services/roofing. Export --search for that page too")
    p.add_argument("--out", type=Path, required=True, help="CSV file to write")
    args = p.parse_args()
    if args.recrawled and args.recrawled < args.changed:
        p.error("--recrawled cannot be before --changed")
    try:
        (before, after), table, notes = measure(args.search, args.visits, args.changed, args.recrawled, args.page)
        write_table(args.out, ["channel", "step", "before", "after", "change", "change_pct",
                               "pct_of_last_step_before", "pct_of_last_step_after"], table)
    except (ValueError, OSError) as err:
        p.error(str(err))
    print(f"Before {before[0]} to {before[1]}. After {after[0]} to {after[1]}.")
    for name, step, a, b, change, pct, *_ in table:
        percent = "" if pct == "" else f", {pct:+.1f}%"
        tail = "" if change == "" else f"  ({change:+d}{percent})"
        print(f"{name:<7} {step.replace('_', ' '):<13} {a:>11} {b:>11}{tail}")
    for note in notes:
        print("Note:", note)


if __name__ == "__main__":
    main()
