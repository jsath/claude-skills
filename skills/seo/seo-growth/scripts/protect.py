#!/usr/bin/env python3
"""Check the page list before you edit a page, so a new edit cannot undo one that works.

The page list is a CSV with these columns:
  url                 a path like /services/roofing, or a full URL
  target_keyword      the one search this page is for
  do_not_change       parts to leave alone, split by |
  must_keep           anything else to keep, in your own words
  running_test        ID of a test in progress, or blank
  earliest_edit_date  YYYY-MM-DD, or blank

"check" exits 0 when the edit is clear and 1 when you should stop.
"review" lists every page and flags two pages with the same keyword.
"""
import argparse
from datetime import date
from pathlib import Path
import sys
from urllib.parse import urlsplit

from common import host_of, read_table, words

FIELDS = ("url", "target_keyword", "do_not_change", "must_keep", "running_test", "earliest_edit_date")
PARTS = ("title", "description", "url", "h1", "headings", "intro", "body", "links", "images",
         "schema", "buttons", "all")


def split_url(url):
    path = urlsplit(url).path.rstrip("/") or "/"
    return ("" if url.startswith("/") else host_of(url)), path


def same_page(a, b):
    (host_a, path_a), (host_b, path_b) = split_url(a), split_url(b)
    return path_a == path_b and (host_a == host_b or not host_a or not host_b)


def parts(text, where):
    found = {p.strip().lower() for p in text.replace(",", "|").split("|") if p.strip()}
    if found - set(PARTS):
        raise ValueError(f"{where}: unknown part {', '.join(sorted(found - set(PARTS)))}. "
                         f"Use: {', '.join(PARTS)}. Put anything else in must_keep.")
    return found


def load(path):
    pages = []
    for row in read_table(path, {f: [f] for f in FIELDS}):
        url = row["url"]
        if not url.startswith(("/", "https://", "http://")):
            raise ValueError(f'Start the url with / or https://: "{url}"')
        if any(same_page(url, p["url"]) for p in pages):
            raise ValueError(f"{url} is listed twice")
        row["parts"] = parts(row["do_not_change"], url)
        try:
            row["until"] = date.fromisoformat(row["earliest_edit_date"]) if row["earliest_edit_date"] else None
        except ValueError:
            raise ValueError(f"{url}: write earliest_edit_date as YYYY-MM-DD") from None
        pages.append(row)
    return pages


def stops(page, changing, today):
    """Reasons to stop. An empty list means the edit is clear."""
    why = []
    if page["until"] and today < page["until"]:
        why.append(f"no edits before {page['until']}")
    if page["running_test"]:
        why.append(f"test {page['running_test']} is still running. Record its result first")
    if "all" in changing | page["parts"]:
        locked = page["parts"]
    else:
        locked = page["parts"] & changing
    if locked:
        why.append(f"do not change: {', '.join(sorted(locked))}")
    return why


def shared_keywords(pages):
    owners = {}
    for page in pages:
        if page["target_keyword"]:
            owners.setdefault(words(page["target_keyword"]), []).append(page["url"])
    return {k: urls for k, urls in owners.items() if len(urls) > 1}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--registry", type=Path, required=True, help="your pages.csv")
    p.add_argument("--today", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD, default today")
    sub = p.add_subparsers(required=True, dest="action")
    c = sub.add_parser("check", help="run before every edit")
    c.add_argument("--url", required=True, help="the page you want to edit")
    c.add_argument("--changing", required=True, help="parts you will change, split by commas: " + ", ".join(PARTS))
    sub.add_parser("review", help="list every page and flag shared keywords")
    args = p.parse_args()
    try:
        pages = load(args.registry)
        if args.action == "check":
            changing = parts(args.changing, "--changing")
            if not changing:
                raise ValueError("--changing needs at least one part")
            page = next((x for x in pages if same_page(x["url"], args.url)), None)
    except (ValueError, OSError) as err:
        p.error(str(err))
    if args.action == "review":
        for page in pages:
            why = stops(page, set(), args.today)
            print(f"{page['url']} | {page['target_keyword'] or 'no keyword yet'} | "
                  f"{'HOLD: ' + '; '.join(why) if why else 'open'}")
        shared = shared_keywords(pages)
        for keyword, urls in shared.items():
            print(f'SAME KEYWORD "{keyword}": {", ".join(urls)}. Pick one page to own it.')
        return 1 if shared else 0
    if page is None:
        print(f"STOP {args.url} is not in the page list. Add it first.")
        return 1
    why = stops(page, changing, args.today)
    print("STOP " + "; ".join(why) if why else "CLEAR to edit " + ", ".join(sorted(changing)))
    print(f"Keyword this page is for: {page['target_keyword'] or 'not set'}")
    if page["parts"]:
        print(f"Leave alone: {', '.join(sorted(page['parts']))}")
    if page["must_keep"]:
        print(f"Must keep: {page['must_keep']}")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
