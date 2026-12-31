#!/usr/bin/env python3
"""Run every step on the made-up company in example/. No network, no keys.

Use it to check the install and to see what the result files look like.
"""
import argparse
from pathlib import Path
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parent
EXAMPLE = SCRIPTS.parent / "example"
DATA = EXAMPLE / "data"
CONFIG = ["--config", EXAMPLE / "config.json"]


def steps(out):
    log = ["ledger.py", "--file", out / "changes.csv"]
    change = [*log, "add", "--id", "EXP-01", "--date"]
    edit = ["protect.py", "--registry", EXAMPLE / "pages.csv", "--today", "2026-02-20", "check", "--url"]
    return [
        ("Search opportunities", 0, ["opportunities.py", *CONFIG, "--current", DATA / "search-now.csv",
                                     "--previous", DATA / "search-before.csv", "--ninety",
                                     DATA / "search-90-days.csv", "--end", "2026-03-08", "--out", out / "search"]),
        ("Internal links", 0, ["links.py", *CONFIG, "--pages", DATA / "crawl-pages.csv", "--links",
                               DATA / "crawl-links.csv", "--search", DATA / "search-pages.csv", "--out", out / "links"]),
        ("AI answers", 0, ["visibility.py", *CONFIG, "--current", DATA / "ai-answers-now.csv", "--previous",
                           DATA / "ai-answers-before.csv", "--out", out / "ai"]),
        ("Sites that could link to you", 0, ["prospects.py", *CONFIG, "--links", DATA / "backlinks.csv", "--ratings",
                                             DATA / "backlink-ratings.csv", "--out", out / "prospects.csv"]),
        ("Page check: a page with a running test", 1, [*edit, "/services/workers-comp", "--changing", "title"]),
        ("Page check: an open page", 0, [*edit, "/services/product-liability", "--changing", "title,intro"]),
        ("Change log", 0, [*change, "2026-02-02", "--state", "live", "--note", "New title on the workers comp page"]),
        ("Change log", 0, [*change, "2026-02-04", "--state", "recrawled", "--note", "Seen in URL Inspection"]),
        ("What is ready to measure", 0, [*log, "due", "--as-of", "2026-03-08"]),
        ("Before and after", 0, ["measure.py", "--search", DATA / "search-daily.csv", "--visits", DATA / "visits.csv",
                                 "--changed", "2026-02-02", "--recrawled", "2026-02-04", "--page",
                                 "/services/workers-comp", "--out", out / "before-after.csv"]),
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=Path("seo-growth-example"), help="new folder for the results")
    out = p.parse_args().out.resolve()
    if out.exists() and any(out.iterdir()):
        p.error(f"{out} is not empty. Choose another --out.")
    out.mkdir(parents=True, exist_ok=True)
    for title, expected, (script, *args) in steps(out):
        print(f"\n== {title}", flush=True)
        code = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *map(str, args)]).returncode
        if code != expected:
            print(f"\nFAILED: {script} ended with {code}, expected {expected}")
            return 1
    print(f"\nAll steps worked. Results are in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
