#!/usr/bin/env python3
"""Compare how often AI assistants name, recommend and cite you, month to month.

1. --template makes a CSV with one row per question and assistant.
2. You or Claude ask the questions and fill in the answers.
3. --current (and --previous) turns the filled files into rates.

It asks nothing itself, so there is no network, no key and no cost. Missing
answers are left out of the rates, never counted as a no.
"""
import argparse
import datetime as dt
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit

from common import find_phrase, is_own, load_config, read_table, write_table

GOOGLE = "Google AI Overviews"
SETUP = ("engine", "provider", "model", "market", "language", "device", "method")
FIELDS = ("prompt_id", "prompt", *SETUP, "observed_at", "status", "mention",
          "recommendation", "citation_urls")
STATES = {"answered", "failed", "no_answer", "no_overview", "unattempted"}
METRICS = ("mention", "recommendation", "owned_citation")


def panel(cfg):
    names = ("id", "category", "prompt")
    prompts = list(read_table(cfg["prompts_path"], {n: [n] for n in names}))
    if not prompts:
        raise ValueError(f"{cfg['prompts_path']} has no questions")
    if len({p["id"] for p in prompts}) != len(prompts) or len({p["prompt"] for p in prompts}) != len(prompts):
        raise ValueError("Each question needs its own id and its own text")
    for p in prompts:
        if find_phrase(p["prompt"], cfg["brand_terms"]):
            raise ValueError(f"{p['id']} names your brand. Take it out, or the result means nothing.")
    return {p["id"]: p for p in prompts}


def write(path, header, rows):
    if path.exists():
        raise ValueError(f"{path} already exists. Choose a new name.")
    write_table(path, header, rows)


def template(path, cfg):
    write(path, FIELDS, [(uid, p["prompt"], engine, "", "", cfg["market"], cfg["language"], cfg["device"],
                          "", "", "unattempted", "", "", "")
                         for engine in cfg["ai_engines"] for uid, p in panel(cfg).items()])


def citation(value):
    """Check a source URL and drop its parameters."""
    url = urlsplit(value)
    host = (url.hostname or "").lower().rstrip(".")
    if (url.scheme not in ("http", "https") or url.username is not None or url.port
            or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host) or re.search(r"[\s@\\]|%40", value, re.I)):
        raise ValueError(f"Not a public page URL: {value}")
    return urlunsplit((url.scheme, host, url.path or "/", "", ""))


def load(path, prompts, cfg):
    """Keep the first answer per question and setup, or the first try if none answered."""
    records, times = {}, []
    for n, row in enumerate(read_table(path, {f: [f] for f in FIELDS}), 2):
        try:
            uid, status = row["prompt_id"], row["status"]
            if uid not in prompts or row["prompt"] != prompts[uid]["prompt"]:
                raise ValueError("the question or id does not match your prompts file")
            if row["engine"] not in cfg["ai_engines"] or status not in STATES:
                raise ValueError("unknown engine or status")
            if status == "no_overview" and row["engine"] != GOOGLE:
                raise ValueError(f"no_overview is only for {GOOGLE}")
            if status != "answered" and any(row[k] for k in ("mention", "recommendation", "citation_urls")):
                raise ValueError("only answered rows can have results")
            if status == "unattempted":
                continue
            setup = tuple(row[k] for k in SETUP)
            if any(not v or "@" in v for v in setup):
                raise ValueError(f"fill in {', '.join(SETUP)}")
            when = dt.datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
            if when.tzinfo is None:
                raise ValueError("observed_at needs a time zone, for example 2026-03-01T09:00:00Z")
            times.append(when)
            flags = row["mention"], row["recommendation"]
            if status == "answered" and (any(v not in ("0", "1") for v in flags) or flags == ("0", "1")):
                raise ValueError("use 0 or 1, and mark every recommendation as a mention too")
            urls = {citation(v.strip()) for v in row["citation_urls"].split("|") if v.strip()}
            order = (status != "answered", when)
            if (setup, uid) not in records or order < records[setup, uid]["order"]:
                records[setup, uid] = dict(status=status, order=order, urls=urls,
                                           mention=flags[0] == "1", recommendation=flags[1] == "1",
                                           owned_citation=any(is_own(urlsplit(u).hostname, cfg) for u in urls))
        except ValueError as err:
            raise ValueError(f"{path.name} row {n}: {err}") from err
    return records, times


def percent(rows, metric):
    return round(100 * sum(r[metric] for r in rows) / len(rows), 3) if rows else ""


def compare(current, previous, out, cfg):
    prompts = panel(cfg)
    now, dates = load(current, prompts, cfg)
    old, before = load(previous, prompts, cfg) if previous else ({}, [])
    if dates and before and max(before) >= min(dates):
        raise ValueError("Every previous answer must be older than the current ones")
    if out.exists() and any(out.iterdir()):
        raise ValueError("Use an empty --out folder so past results are kept")
    periods = {"current": now, **({"previous": old} if previous else {})}
    categories = ["All", *sorted({p["category"] for p in prompts.values()})]
    coverage, matched, sources = [], [], []
    for setup in sorted({s for s, _ in set(now) | set(old)}):
        for group in categories:
            keys = [(setup, uid) for uid, p in prompts.items() if group in ("All", p["category"])]
            for period, data in periods.items():
                tried = [data[k] for k in keys if k in data]
                answers = [r for r in tried if r["status"] == "answered"]
                other = [sum(r["status"] == s for r in tried) for s in ("failed", "no_answer", "no_overview")]
                rates = [v for m in METRICS for v in (sum(r[m] for r in answers), percent(answers, m))]
                coverage.append((period, *setup, group, len(keys), len(tried), len(answers), *other, *rates))
            if previous:
                both = [k for k in keys if all(d.get(k, {}).get("status") == "answered" for d in (old, now))]
                for m in METRICS:
                    a, b = ([d[k] for k in both] for d in (old, now))
                    x, y = percent(a, m), percent(b, m)
                    matched.append((*setup, group, m, len(both), x, y, round(y - x, 3) if both else ""))
    for period, data in periods.items():
        for (setup, uid), row in sorted(data.items()):
            for url in sorted(row["urls"]):
                host = urlsplit(url).hostname
                sources.append((period, *setup, uid, prompts[uid]["category"], host, url, int(is_own(host, cfg))))
    out.mkdir(parents=True, exist_ok=True)
    write(out / "coverage.csv", ("period", *SETUP, "category", "planned", "tried", "answered", "failed",
          "no_answer", "no_overview", *(m + s for m in METRICS for s in ("_count", "_pct"))), coverage)
    write(out / "matched.csv", (*SETUP, "category", "metric", "matched_answers", "previous_pct",
          "current_pct", "change_points"), matched)
    write(out / "sources.csv", ("period", *SETUP, "prompt_id", "category", "source_host", "source_url",
          "owned"), sources)
    print(f"{len(now)} answers tried now, {len(old)} before. Missing answers are not in the rates.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, required=True, help="your config.json")
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--template", type=Path, help="make an empty answer sheet here")
    choice.add_argument("--current", type=Path, help="filled answer sheet")
    p.add_argument("--previous", type=Path, help="older answer sheet to compare with")
    p.add_argument("--out", type=Path, help="empty folder for the results")
    args = p.parse_args()
    if args.current and not args.out:
        p.error("--current needs --out")
    try:
        cfg = load_config(args.config)
        if args.template:
            template(args.template, cfg)
            print(f"Saved {args.template}")
        else:
            compare(args.current, args.previous, args.out, cfg)
    except (ValueError, OSError) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
