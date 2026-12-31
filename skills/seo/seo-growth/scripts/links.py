#!/usr/bin/env python3
"""Find articles that should link to your important pages but do not yet.

Uses the "pages" list in your config: for each page, the topics that make an
article relevant and a link text to start from. Reads two crawl files, made by
crawl.py or exported from another crawler:
  pages: url, status, indexable, title, h1
  links: source, target, area (body or nav), anchor, rel
Screaming Frog column names also work.

Local files only. This is a shortlist. Open each article and place a link only
where it helps the reader.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import re

from common import find_phrase, load_config, page_key, read_table, under, write_table

PAGES = dict(url=["url", "address"], status=["status", "status code"], indexable=["indexable", "indexability"],
             title=["title", "title 1"], h1=["h1", "h1-1"])
LINKS = dict(source=["source"], target=["destination", "target"], area=["area", "link position"],
             anchor=["anchor", "anchor text"], rel=["rel"], follow=["follow"])
SEARCH = dict(url=["page", "url", "top pages"], clicks=["clicks"], impressions=["impressions"])
BUTTONS = re.compile(r"^(?:read|learn|view|see|find out|get started|contact|book)\b.{0,12}$|(?:read more|learn more|\u2192)$")


def scan(cfg, pages_file, links_file, search_file, out):
    pages = {}
    for p in read_table(pages_file, PAGES, optional=("h1",)):
        key = page_key(p["url"], cfg)
        if key:
            pages.setdefault(key, p)
    if not pages:
        raise ValueError('None of the crawled pages are on "domains" in your config')
    good = {k for k, p in pages.items()
            if p["status"] == "200" and p["indexable"].lower() in ("true", "yes", "indexable")}
    search = {}
    if search_file:
        for r in read_table(search_file, SEARCH):
            key = page_key(r["url"], cfg)
            clicks, views = search.get(key, (0, 0))
            search[key] = (clicks + float(r["clicks"]), views + float(r["impressions"]))
    body, by_anchor, in_text = defaultdict(set), defaultdict(set), defaultdict(set)
    for link in read_table(links_file, LINKS, optional=("rel", "follow")):
        src, dest = page_key(link["source"], cfg), page_key(link["target"], cfg)
        if (src == dest or src not in pages or dest not in pages
                or link["area"].lower() not in ("body", "content")):
            continue
        body[dest].add(src)  # any link in the page body means no new one is needed
        anchor = " ".join(link["anchor"].lower().split())
        if (src in good and anchor and len(anchor) <= 85 and not BUTTONS.search(anchor)
                and "nofollow" not in link["rel"].lower() and link["follow"].lower() != "false"):
            by_anchor[dest, anchor].add(src)
    if not body:
        raise ValueError("No links inside page text. Check the area column (body or nav).")
    for (dest, _), sources in by_anchor.items():
        if len(sources) < 5:  # the same text on five or more pages is usually a template
            in_text[dest] |= sources
    counts = [[pages[k]["url"], len(body[k]), len(in_text[k])] for k in sorted(pages)]
    not_buyer_words = [q for g in cfg["not_buyers"] for q in g.get("queries", [])]
    found = []
    for target in cfg["pages"]:
        dest = page_key(target["path"], cfg)
        if not target.get("topics"):
            continue
        if dest not in good:
            print(f"Check this page first, it is missing, broken or hidden from Google: {target['path']}")
            continue
        for src in sorted(good - body[dest] - {dest}):
            page = pages[src]
            if cfg["article_paths"] and not under(page["url"], cfg["article_paths"]):
                continue
            topic = " ".join([page["url"].split("/", 3)[-1], page["title"], page["h1"]])
            hit = find_phrase(topic, target["topics"])
            if not hit or find_phrase(topic, not_buyer_words):
                continue
            clicks, views = search.get(src, ("", ""))
            found.append([page["url"], pages[dest]["url"], hit, target.get("link_text", ""),
                          clicks, views, len(in_text[dest])])
    found.sort(key=lambda r: (-(r[4] or 0), -(r[5] or 0), r[6], r[0], r[1]))
    out.mkdir(parents=True, exist_ok=True)
    write_table(out / "link-counts.csv", ["url", "pages_linking_in_body", "text_link_estimate"], counts)
    write_table(out / "link-ideas.csv", ["article", "link_to", "matched_topic", "link_text_idea",
                                         "article_clicks", "article_impressions", "text_links_now"], found)
    return counts, found


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, required=True, help="your config.json")
    p.add_argument("--pages", type=Path, required=True, help="crawled pages CSV")
    p.add_argument("--links", type=Path, required=True, help="crawled links CSV")
    p.add_argument("--search", type=Path, help="Search Console pages export, to put articles with clicks first")
    p.add_argument("--out", type=Path, required=True, help="folder for the results")
    args = p.parse_args()
    try:
        counts, found = scan(load_config(args.config), args.pages, args.links, args.search, args.out)
    except (ValueError, OSError) as err:
        p.error(str(err))
    print(f"{len(counts)} pages checked, {len(found)} link ideas from {len({r[0] for r in found})} articles.")


if __name__ == "__main__":
    main()
