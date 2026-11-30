#!/usr/bin/env python3
"""YouTube + Google autocomplete for seed phrases (public endpoint, no key).

Usage: suggest.py "seed one" "seed two" ... [--expand]
--expand also queries each seed + a..z to surface long-tail searches.
Prints: source<TAB>seed<TAB>suggestion. Autocomplete = real searches people type; it has no volumes.
"""
import json, sys, time, urllib.parse, urllib.request, string

def get(q, ds):
    url = "https://suggestqueries.google.com/complete/search?client=firefox&hl=en&" + (f"ds={ds}&" if ds else "") + "q=" + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8", "replace"))[1]
    except Exception:
        return []

args = [a for a in sys.argv[1:] if a != "--expand"]
expand = "--expand" in sys.argv
seen = set()
for seed in args:
    qs = [seed] + ([f"{seed} {c}" for c in string.ascii_lowercase] if expand else [])
    for q in qs:
        for src, ds in (("youtube", "yt"), ("google", None)):
            for s in get(q, ds):
                if (src, s) not in seen:
                    seen.add((src, s)); print(f"{src}\t{seed}\t{s}")
        time.sleep(0.15)
