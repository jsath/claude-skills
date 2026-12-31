#!/usr/bin/env python3
"""Find sites that link to your competitors but not to you, and score them.

--links takes one or more CSVs with source_url,target_domain. Put your own links
and your competitors' links in. Use the main domain as target_domain.
Optional columns: publisher_domain (merges subdomains) and publisher_group (one
name for the same article on several sites).

--ratings is optional: source_url,kind,relevance,citation,traffic,credibility,
referral,authority,evidence,as_of. One row per URL, 0 to 5 per factor, with a
source and a YYYY-MM-DD date. Leave a factor blank when you do not know.
Kinds: independent, partner, unknown, paid, owned, reject.

Local files only. A gap means a gap in the files you gave it.
"""
import argparse
import csv
from datetime import date
from pathlib import Path
import re
from urllib.parse import urlsplit

from common import is_own, load_config, write_table

WEIGHTS = dict(relevance=30, citation=25, traffic=15, credibility=15, referral=10, authority=5)
KINDS = ("independent", "partner", "unknown", "paid", "owned", "reject")
US = "(you)"
COLUMNS = ("publisher status competitor_count competitors pages source_url publisher_domain kind "
           "points evaluated possible_max unknown_factors").split()


def rows(path, required):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = [(h or "").strip() for h in reader.fieldnames or []]
        if len(set(headers)) != len(headers) or not set(required) <= set(headers):
            raise ValueError(f"{path} needs these columns: {', '.join(required)}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Check the columns in {path} at line {reader.line_num}")
            yield {k.strip(): v.strip() for k, v in row.items()}


def domain(value, source=False):
    u = urlsplit(value if source or "://" in value else "//" + value)
    host = (u.hostname or "").rstrip(".").encode("idna").decode().lower()
    if (u.username is not None or (source and u.scheme not in ("http", "https"))
            or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z0-9-]+", host)):
        raise ValueError(f'Not a valid {"page URL" if source else "domain"}: {value}')
    return host.removeprefix("www.")


def score(row):
    """Points earned so far, and the most it could reach once the blanks are filled."""
    earned = evaluated = 0
    missing = []
    for factor, weight in WEIGHTS.items():
        value = row.get(factor, "")
        if value.lower() in ("", "unknown", "na", "n/a"):
            missing.append(factor)
            continue
        rating = float(value)
        if not 0 <= rating <= 5:
            raise ValueError(f"{factor} must be 0 to 5")
        if not row.get("evidence"):
            raise ValueError(f"Say where the {factor} rating came from in the evidence column")
        date.fromisoformat(row.get("as_of", ""))
        earned += weight * rating / 5
        evaluated += weight
    return dict(points=round(earned, 2), evaluated=evaluated,
                possible_max=round(earned + 100 - evaluated, 2), unknown_factors=", ".join(missing))


def analyze(files, cfg, ratings=None):
    rated = {}
    for r in rows(ratings, ["source_url", "kind"]) if ratings else []:
        url, kind = r["source_url"], r["kind"].lower() or "unknown"
        domain(url, True)
        if url in rated or kind not in KINDS:
            raise ValueError(f"Listed twice or unknown kind in ratings: {url}")
        rated[url] = dict(kind=kind, **score(r))
    sources, parents, groups = {}, {}, {}
    for path in files:
        for row in rows(path, ["source_url", "target_domain"]):
            url = row["source_url"]
            host = domain(url, True)
            pub = domain(row.get("publisher_domain") or host)
            if pub != host and (not host.endswith("." + pub) or parents.setdefault(host, pub) != pub):
                raise ValueError(f"Check publisher_domain for {host}")
            group = row.get("publisher_group", "").casefold()
            if group and groups.setdefault(pub, group) != group:
                raise ValueError(f"Two different groups for {pub}")
            target = domain(row["target_domain"])
            sources.setdefault(url, set()).add(US if is_own(target, cfg) else target)
    if set(rated) - set(sources):
        raise ValueError(f"Rated page is not in the links files: {sorted(set(rated) - set(sources))[0]}")
    targets = set().union(*sources.values())
    publishers = {}
    for url, linked in sources.items():
        host = domain(url, True)
        pub = parents.get(host, host)
        entry = publishers.setdefault(groups.get(pub, pub), dict(targets=set(), pages=[]))
        entry["targets"] |= linked
        details = rated.get(url, dict(kind="unknown", **score({})))
        if is_own(host, cfg) or any(host == t or host.endswith("." + t) for t in targets):
            details = dict(details, kind="owned")
        if linked - {US}:
            entry["pages"].append(dict(source_url=url, publisher_domain=pub, **details))
    result = []
    for name, entry in publishers.items():
        if not entry["pages"]:
            continue
        rivals = sorted(entry["targets"] - {US})
        page = min(entry["pages"], key=lambda p: (KINDS.index(p["kind"]), -p["evaluated"], -p["points"],
                                                  p["source_url"]))
        status = ("excluded" if page["kind"] in ("paid", "owned", "reject")
                  else "already links to you" if US in entry["targets"]
                  else "gap" if US in targets else "add your own links first")
        result.append(dict(publisher=name, status=status, competitor_count=len(rivals),
                           competitors=", ".join(rivals), pages=len(entry["pages"]), **page))
    return sorted(result, key=lambda r: (r["status"] != "gap", KINDS.index(r["kind"]), -r["competitor_count"],
                                         -r["evaluated"], -r["points"], r["publisher"]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, required=True, help="your config.json")
    p.add_argument("--links", type=Path, required=True, nargs="+")
    p.add_argument("--ratings", type=Path)
    p.add_argument("--out", type=Path, required=True, help="CSV file to write")
    args = p.parse_args()
    if args.out.resolve() in {f.resolve() for f in args.links + [args.ratings] if f}:
        p.error("Choose a new file name for --out.")
    try:
        result = analyze(args.links, load_config(args.config), args.ratings)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        write_table(args.out, COLUMNS, [[r[c] for c in COLUMNS] for r in result])
    except (ValueError, OSError) as err:
        p.error(str(err))
    print(f"{len(result)} sites, {sum(r['status'] == 'gap' for r in result)} link to a competitor but not to you.")


if __name__ == "__main__":
    main()
