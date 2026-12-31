#!/usr/bin/env python3
"""Make the two files links.py needs: crawl-pages.csv and crawl-links.csv.

Reads your sitemap and follows links on your own site. It obeys robots.txt,
waits between pages and changes nothing. It reads plain HTML, so links that only
appear after JavaScript runs are missed. For those sites, use an export from a
crawler that renders pages.
"""
import argparse
from collections import deque
import gzip
import html
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from urllib.parse import urldefrag, urljoin, urlsplit

from common import load_config, page_key, write_table

UA = "seo-growth-crawl/1.0"
OUTSIDE = {"nav", "header", "footer", "aside"}
SKIP = re.compile(r"\.(?:pdf|jpe?g|png|gif|webp|svg|css|js|json|xml|txt|zip|mp4|mp3|ico|woff2?)$", re.I)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.title, self.h1, self.robots, self.canonical = [], "", "", "", ""
        self.depth, self.inside, self.anchor = 0, None, None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in OUTSIDE:
            self.depth += 1
        elif tag == "title" and not self.title or tag == "h1" and not self.h1:
            self.inside = tag
        elif tag == "meta" and a.get("name", "").lower() in ("robots", "googlebot"):
            self.robots += " " + a.get("content", "").lower()
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonical = a.get("href", "")
        elif tag == "a" and a.get("href"):
            self.anchor = [a["href"], "nav" if self.depth else "body", "", a.get("rel", "")]
            self.links.append(self.anchor)

    def handle_endtag(self, tag):
        if tag in OUTSIDE:
            self.depth = max(0, self.depth - 1)
        elif tag == "a":
            self.anchor = None
        if tag == self.inside:
            self.inside = None

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor[2] += data
        if self.inside:
            setattr(self, self.inside, getattr(self, self.inside) + data)


def fetch(url):
    """Returns status, final URL, headers, body."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
            return r.status, r.url, r.headers, r.read()
    except urllib.error.HTTPError as err:
        with err:
            return err.code, url, err.headers, b""
    except (urllib.error.URLError, OSError) as err:
        print(f"Could not open {url}: {err}", file=sys.stderr)
        return 0, url, {}, b""


def sitemap_urls(start, seen):
    if start in seen or len(seen) > 50:
        return []
    seen.add(start)
    status, _, _, body = fetch(start)
    if status != 200:
        return []
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    text = body.decode("utf-8", "replace")
    found = [html.unescape(u.strip()) for u in re.findall(r"<loc>(.*?)</loc>", text, re.S)]
    if "<sitemapindex" in text:
        return [u for child in found for u in sitemap_urls(child, seen)]
    return found


def decode(body, headers):
    charset = getattr(headers, "get_content_charset", lambda: None)() or "utf-8"
    try:
        return body.decode(charset, "replace")
    except LookupError:  # the server named a charset that does not exist
        return body.decode("utf-8", "replace")


def clean(text):
    return " ".join(text.split())


def crawl(site, cfg, limit, delay):
    root = "{0.scheme}://{0.netloc}".format(urlsplit(site))
    robots = urllib.robotparser.RobotFileParser()
    status, _, _, body = fetch(root + "/robots.txt")
    text = body.decode("utf-8", "replace") if status == 200 else ""
    robots.parse(text.splitlines())
    maps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text) or [root + "/sitemap.xml"]
    seen_maps = set()
    todo = deque([site] + [u for m in maps for u in sitemap_urls(m, seen_maps)])
    seen, pages, links = set(), [], []
    while todo and len(pages) < limit:
        url = urldefrag(todo.popleft())[0]
        key = page_key(url, cfg)
        if (not key or key in seen or not url.startswith(("http://", "https://"))
                or SKIP.search(urlsplit(url).path) or not robots.can_fetch(UA, url)):
            continue
        seen.add(key)
        status, final, headers, body = fetch(url)
        kind = headers.get("Content-Type") or ""
        if status == 200 and page_key(final, cfg) != key:
            pages.append([url, "redirect", "false", "", ""])
            todo.append(final)
        elif status != 200 or "html" in kind:
            page = Page()
            page.feed(decode(body, headers))
            same = not page.canonical or page_key(urljoin(final, page.canonical), cfg) == key
            hidden = "noindex" in page.robots + (headers.get("X-Robots-Tag") or "").lower()
            pages.append([url, status, str(status == 200 and same and not hidden).lower(),
                          clean(page.title), clean(page.h1)])
            for href, area, anchor, rel in page.links:
                target = urldefrag(urljoin(final, href))[0]
                if page_key(target, cfg):
                    links.append([url, target, area, clean(anchor), rel])
                    todo.append(target)
        time.sleep(delay)
    return pages, links, bool(todo)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, required=True, help="your config.json")
    p.add_argument("--site", required=True, help="your home page, for example https://www.example.com/")
    p.add_argument("--max", type=int, default=500, help="most pages to open, default 500")
    p.add_argument("--delay", type=float, default=0.3, help="seconds between pages, default 0.3")
    p.add_argument("--out", type=Path, required=True, help="folder for the two files")
    args = p.parse_args()
    try:
        cfg = load_config(args.config)
        if not page_key(args.site, cfg) or not args.site.startswith("http"):
            raise ValueError('--site must be a full URL on one of the "domains" in your config')
        pages, links, more = crawl(args.site, cfg, args.max, args.delay)
        if not links:
            raise ValueError("No links found. The site may block crawlers or build its pages with JavaScript.")
        args.out.mkdir(parents=True, exist_ok=True)
        write_table(args.out / "crawl-pages.csv", ["url", "status", "indexable", "title", "h1"], pages)
        write_table(args.out / "crawl-links.csv", ["source", "target", "area", "anchor", "rel"], links)
    except (ValueError, OSError) as err:
        p.error(str(err))
    print(f"{len(pages)} pages and {len(links)} links saved to {args.out}")
    if more and len(pages) >= args.max:
        print("Stopped at --max. Raise it to cover the whole site.")


if __name__ == "__main__":
    main()
