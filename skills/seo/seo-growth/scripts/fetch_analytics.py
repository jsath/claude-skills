#!/usr/bin/env python3
"""Pull daily visits, enquiries and booked calls from PostHog or GA4 into one CSV.

Keys come from the environment only, never from a file or the command line:
  PostHog: POSTHOG_API_KEY, a personal key with the Query Read permission
  GA4:     GA4_ACCESS_TOKEN, a short-lived Google token with analytics.readonly
           (add GOOGLE_CLOUD_PROJECT if Google asks for a quota project)
The "analytics" part of config.json holds the project and your event names.

Read only. Each row is one day, source and landing page. An enquiry or booked
call counts once per visit. If you do not track one of them, its column is blank.
"""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request

from common import load_config, write_table

HEADER = ["date", "source", "medium", "page", "visits", "enquiries", "booked_calls"]
POSTHOG_MAX = 50000
GA4_PAGE = 100000


def post(url, key, body, headers=()):
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}", **dict(headers)})
    try:
        with urllib.request.urlopen(request, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as err:
        raise ValueError(f"{url} said {err.code}: {err.read().decode('utf-8', 'replace')[:300]}") from err


def secret(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Set {name} in your environment first. Do not put it in config.json.")
    return value


def event_name(settings, key):
    name = settings.get(key, "").strip()
    if name and not re.fullmatch(r"[\w $.:/-]+", name):
        raise ValueError(f'"{key}" has characters an event name should not have')
    return name


def posthog(settings, start, end):
    project = str(settings.get("project_id", ""))
    if not project.isdigit():
        raise ValueError('Put your PostHog project number in "project_id"')
    host = settings.get("host", "https://us.posthog.com").rstrip("/")
    if not host.startswith("https://"):
        raise ValueError('"host" must start with https://')

    def visits_with(name):
        return f"uniqIf($session_id, event = '{name}')" if name else "null"

    sql = f"""SELECT toDate(session.$start_timestamp) AS day,
  coalesce(nullIf(session.$entry_utm_source, ''), session.$entry_referring_domain, '') AS source,
  session.$channel_type AS medium, session.$entry_pathname AS page, uniq($session_id) AS visits,
  {visits_with(event_name(settings, 'enquiry_event'))} AS enquiries,
  {visits_with(event_name(settings, 'booked_call_event'))} AS booked_calls
FROM events
WHERE timestamp >= toDateTime('{start} 00:00:00') AND timestamp < toDateTime('{end} 00:00:00') + INTERVAL 2 DAY
  AND toDate(session.$start_timestamp) >= toDate('{start}') AND toDate(session.$start_timestamp) <= toDate('{end}')
GROUP BY day, source, medium, page ORDER BY day LIMIT {POSTHOG_MAX}"""
    data = post(f"{host}/api/projects/{project}/query/", secret("POSTHOG_API_KEY"),
                {"query": {"kind": "HogQLQuery", "query": sql}, "name": "seo-growth visits"})
    if len(data["results"]) >= POSTHOG_MAX:
        raise ValueError("Too many rows for one pull. Use a shorter date range.")
    return [["" if v is None else v for v in row] for row in data["results"]]


def ga4(settings, start, end):
    prop = str(settings.get("property_id", ""))
    if not prop.isdigit():
        raise ValueError('Put your GA4 property number in "property_id"')
    key = secret("GA4_ACCESS_TOKEN")
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    extra = {"x-goog-user-project": project} if project else {}

    def report(names, **filters):
        rows = []
        while True:
            data = post(f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport", key, {
                "dateRanges": [{"startDate": str(start), "endDate": str(end)}],
                "dimensions": [{"name": n} for n in names], "metrics": [{"name": "sessions"}],
                "limit": str(GA4_PAGE), "offset": str(len(rows)), **filters}, extra)
            page = data.get("rows", [])
            rows += [([d["value"] for d in r["dimensionValues"]], int(r["metricValues"][0]["value"])) for r in page]
            if not page or len(rows) >= data.get("rowCount", 0):
                return rows

    dims = ["date", "sessionSource", "sessionMedium", "landingPage"]
    names = [event_name(settings, k) for k in ("enquiry_event", "booked_call_event")]
    blank = [0 if n else "" for n in names]
    table = {tuple(k): [n, *blank] for k, n in report(dims)}
    wanted = sorted({n for n in names if n})
    if wanted:
        only = {"filter": {"fieldName": "eventName", "inListFilter": {"values": wanted}}}
        for (*k, event), n in report(dims + ["eventName"], dimensionFilter=only):
            row = table.setdefault(tuple(k), [0, *blank])
            for column, name in enumerate(names, 1):
                if name == event:
                    row[column] += n
    return [[f"{d[:4]}-{d[4:6]}-{d[6:]}", *rest, *numbers] for (d, *rest), numbers in sorted(table.items())]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, required=True, help="your config.json")
    p.add_argument("--start", type=date.fromisoformat, required=True, help="YYYY-MM-DD")
    p.add_argument("--end", type=date.fromisoformat, required=True, help="YYYY-MM-DD")
    p.add_argument("--out", type=Path, required=True, help="CSV file to write, for example visits.csv")
    args = p.parse_args()
    try:
        settings = load_config(args.config).get("analytics", {})
        tool = {"posthog": posthog, "ga4": ga4}.get(settings.get("tool", "").lower())
        if not tool:
            raise ValueError('Set "analytics" > "tool" to "posthog" or "ga4" in your config')
        rows = tool(settings, args.start, args.end)
        write_table(args.out, HEADER, rows)
    except (ValueError, OSError, KeyError) as err:
        p.error(str(err))
    print(f"{len(rows)} rows saved to {args.out}")


if __name__ == "__main__":
    main()
