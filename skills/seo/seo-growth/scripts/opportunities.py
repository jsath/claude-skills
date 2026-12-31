#!/usr/bin/env python3
"""Find search opportunities in your Google Search Console exports.

Finds four things: searches just off the top spots (striking distance), results
people see but do not click (ctr), searches that are growing (breakout), and
two of your pages showing up for the same search (overlap).

Input files can be CSV (query, page, clicks, impressions, position) or the JSON
rows from the Search Console API with keys [query, page] or [query]. The export
from the Search Console website has no page column. It still works, but overlap
needs a file with pages. Give two 28-day windows in a row, both ending on
complete days, with the same country and search type.

Reads local files only. Writes four CSV files and summary.json to --out, and
replaces them if you run it again.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
import math
from pathlib import Path

from common import find_phrase, host_of, is_own, load_config, read_table, under, write_table

COLUMNS = dict(query=["query", "top queries", "queries"],
               page=["page", "url", "landing page", "top pages"],
               clicks=["clicks"], impressions=["impressions"],
               position=["position", "average position", "avg. position"])


def number(text):
    value = float(text)
    return int(value) if value.is_integer() else value


def load_rows(path):
    if path.suffix.lower() == ".csv":
        return [dict(keys=[r["query"]] + ([r["page"]] if r["page"] else []),
                     **{k: number(r[k]) for k in ("clicks", "impressions", "position")})
                for r in read_table(path, COLUMNS, optional=("page",))]
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = data.get("rows") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError(f"{path} must hold a list of rows")
    return rows


def read(files, cfg):
    """Returns {query: [(impressions, clicks, position, page)]}, row count, has_pages."""
    seen, shapes, groups = set(), set(), defaultdict(list)
    for path in files:
        for n, row in enumerate(load_rows(path), 1):
            keys = row["keys"]
            if (not isinstance(keys, list) or len(keys) not in (1, 2)
                    or not all(isinstance(k, str) and k.strip() for k in keys)):
                raise ValueError(f"Bad query or page at {path} row {n}")
            q, page = keys[0].strip(), keys[1].strip() if len(keys) == 2 else ""
            if page and not is_own(host_of(page), cfg):
                raise ValueError(f'{path} row {n} has a page outside "domains" in your config: {page}')
            shapes.add(bool(page))
            if len(shapes) > 1:
                raise ValueError(f"{path} mixes rows with and without a page")
            if (q, page) in seen:
                raise ValueError(f"The same row appears twice at {path} row {n}. Check the export.")
            seen.add((q, page))
            i, c, p = (row[k] for k in ("impressions", "clicks", "position"))
            if i == 0 and c == 0:
                continue
            if not (0 <= c <= i and p >= 1 and all(map(math.isfinite, (i, c, p)))):
                raise ValueError(f"Bad numbers at {path} row {n}")
            if not find_phrase(q, cfg["brand_terms"]):
                groups[q].append((i, c, p, page))
    if not seen:
        raise ValueError(f"No rows in {', '.join(map(str, files))}")
    return groups, len(seen), shapes == {True}


def buyer_type(query, page, cfg):
    """Name of the group this search fits. People who will not buy are checked first."""
    groups = cfg["not_buyers"] + cfg["buyer_types"]
    for g in groups:
        if find_phrase(query, g.get("queries", [])):
            return g["name"]
    for g in groups:
        if page and under(page, g.get("pages", [])):
            return g["name"]
    return "unsorted"


def page_warning(name, page, cfg):
    if page and name in {g["name"] for g in cfg["buyer_types"]}:
        for g in cfg["not_buyers"]:
            if under(page, g.get("pages", [])):
                return f"buyer search on a page for {g['name']}"
    return ""


def ctr_floor(position):
    """Rough click-through rates (%) below which a result deserves a look. Not a benchmark."""
    return next((rate for pos, rate in [(1.5, 14), (2.5, 7), (3.5, 4.5), (5.5, 2.5), (8, 1.2)]
                 if position <= pos), 0)


EXTRAS = dict(striking=["screen"], ctr=["ctr_floor_pct"],
              breakout=["prior_impressions", "trend", "basis"],
              overlap=["window_days", "page_share_pct", "query_page_impressions", "status"])


def screen(args, cfg):
    current, n_now, pages_now = read(args.current, cfg)
    previous, n_before, _ = read(args.previous, cfg)
    queries, prior, extended, n_long = current, previous, current, None
    if args.queries:
        (queries, _, a), (prior, _, b) = read(args.queries, cfg), read(args.prior_queries, cfg)
        if a or b:
            raise ValueError("--queries and --prior-queries need exports without a page column")
    if args.ninety:
        extended, n_long, has_pages = read(args.ninety, cfg)
        if not has_pages:
            raise ValueError("--ninety needs an export with a page column")
    days = 90 if args.ninety else 28
    result = {name: [] for name in EXTRAS}

    def emit(name, q, row, *fields):
        i, c, p, page = row
        group = buyer_type(q, page, cfg)
        result[name].append([group, q, page, i, c, p, round(100 * c / i, 4), *fields,
                             page_warning(group, page, cfg)])

    for q, pairs in current.items():
        for row in pairs:
            i, c, p, _ = row
            if 5 <= p <= 30:
                if i >= (30 if args.small else 100):
                    emit("striking", q, row, "standard")
                elif i >= 20 and len(q.split()) >= 6:
                    emit("striking", q, row, "long search")
            if i >= 200 and 100 * c / i < ctr_floor(p):
                emit("ctr", q, row, ctr_floor(p))

    for q, rows in queries.items():
        i = sum(r[0] for r in rows)
        old = sum(r[0] for r in prior[q]) if q in prior else None
        if (old is None and i >= 50) or (old and i >= 75 and i >= 3 * old):
            page = max(current.get(q, []), default=(0, 0, 0, ""))[3]
            row = (i, sum(r[1] for r in rows), round(sum(r[0] * r[2] for r in rows) / i, 2), page)
            emit("breakout", q, row, "" if old is None else old,
                 "newly seen" if old is None else "3x or more",
                 "query totals" if args.queries or not pages_now else "sum of pages")

    for q, pairs in extended.items():
        total, clicks = sum(r[0] for r in pairs), sum(r[1] for r in pairs)
        # Skip when one page near the top already takes nearly every click.
        if total < 100 or (clicks and any(p <= 2.5 and c >= .85 * clicks for _, c, p, _ in pairs)):
            continue
        rivals = [r for r in pairs if r[0] >= .15 * total and r[2] >= 4]
        if len(rivals) >= 2:
            for row in rivals:
                emit("overlap", q, row, days, round(100 * row[0] / total, 2), total,
                     "check intent" if days == 90 else "early sign, get 90 days")

    def window(offset, length):
        return [str(args.end - timedelta(days=d)) for d in (offset + length - 1, offset)]

    summary = dict(brand=cfg["brand"], market=cfg["market"], current=window(0, 28),
                   previous=window(28, 28), overlap_window=window(0, days),
                   rows_read=[n_now, n_before, n_long], has_pages=pages_now,
                   notes=["This is a shortlist. Check the live results page before you change anything.",
                          "Searches with a brand term are left out.",
                          "Search Console hides rare searches, so newly seen does not always mean new.",
                          "Two pages on one search is not always a problem. Check what each reader wants."])
    if not pages_now and not args.ninety:
        summary["notes"].append("No page column, so overlap was not checked.")
    order = [g["name"] for g in cfg["buyer_types"]] + ["unsorted"] + [g["name"] for g in cfg["not_buyers"]]
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in result.items():
        rows.sort(key=lambda r: (order.index(r[0]), -r[3], r[1], r[2]))
        write_table(args.out / (name + ".csv"),
                    ["buyer_type", "query", "url", "impressions", "clicks", "avg_position", "ctr_pct"]
                    + EXTRAS[name] + ["page_warning"], rows)
        summary[name] = dict(rows=len(rows), queries=len({r[1] for r in rows}),
                             buyer_types=Counter(r[0] for r in rows))
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, required=True, help="your config.json")
    p.add_argument("--current", type=Path, nargs="+", required=True, help="latest 28 days")
    p.add_argument("--previous", type=Path, nargs="+", required=True, help="the 28 days before that")
    p.add_argument("--queries", type=Path, nargs="+", help="latest 28 days without pages, for better growth numbers")
    p.add_argument("--prior-queries", type=Path, nargs="+", help="the 28 days before that, without pages")
    p.add_argument("--ninety", type=Path, nargs="+", help="last 90 days with pages, for overlap")
    p.add_argument("--end", type=date.fromisoformat, required=True, help="last day in the exports, YYYY-MM-DD")
    p.add_argument("--out", type=Path, required=True, help="folder for the results")
    p.add_argument("--small", action="store_true", help="for small sites: 30 impressions instead of 100")
    args = p.parse_args()
    if bool(args.queries) != bool(args.prior_queries):
        p.error("Use both --queries and --prior-queries, or neither.")
    files = [f.resolve() for batch in (args.current, args.previous, args.queries, args.prior_queries,
                                       args.ninety) for f in batch or []]
    if len(set(files)) != len(files):
        p.error("The same file was given twice. Each time window needs its own export.")
    try:
        summary = screen(args, load_config(args.config))
    except (ValueError, OSError, KeyError) as err:
        p.error(str(err))
    for name in EXTRAS:
        print(f"{name}: {summary[name]['rows']} rows")
    print(f"Saved to {args.out}")


if __name__ == "__main__":
    main()
