# Step 10: did it work?

Follow the whole chain, from a search to a booked call:

**impression > click > visit > enquiry > booked call**

More impressions with the same number of enquiries is not a win yet. The chain shows where people drop off.

Visits from AI assistants get their own chain. Search Console does not show how often an assistant named you, so that chain starts at the visit. Clicks from Google's own AI answers are counted by Google as normal search clicks, so they stay in the Google chain.

## What you need

1. **Search Console**, for impressions and clicks per day. Export the performance report as CSV and use the file with one row per date. For one page, add a page filter before you export.
2. **PostHog or GA4**, for visits, enquiries and booked calls.

Your site must send an event for an enquiry, such as a sent form. Send another when a call is booked. If calls are booked on another site, that site may have to send it. If you cannot track one, leave its name blank in `config.json`. The report then says "not tracked".

## Set up analytics

Fill in the `analytics` part of `config.json`:

| Setting | PostHog | GA4 |
|---|---|---|
| `tool` | `posthog` | `ga4` |
| `project_id` or `property_id` | Project number | Property number |
| `host` | `https://us.posthog.com`, `https://eu.posthog.com` or your own | not used |
| `enquiry_event`, `booked_call_event` | Your event names | Your event names |

The key goes in the terminal you start Claude from. It never goes in a file or in the chat.

**PostHog:** make a personal API key with only the Query Read permission.

```bash
read -rs POSTHOG_API_KEY && export POSTHOG_API_KEY    # paste the key, then press Enter
```

**GA4:** get a short-lived token with the Google Cloud command line tool.

```bash
gcloud auth application-default login \
  --scopes=https://www.googleapis.com/auth/analytics.readonly,https://www.googleapis.com/auth/cloud-platform
export GA4_ACCESS_TOKEN="$(gcloud auth application-default print-access-token)"
```

If Google asks for a quota project, also set `GOOGLE_CLOUD_PROJECT`.

Then pull the visits:

```bash
python3 scripts/fetch_analytics.py --config "$W/config.json" --start YYYY-MM-DD --end YYYY-MM-DD --out "$W/visits.csv"
```

**No key?** Export by hand. You need the columns `date,source,medium,page,visits,enquiries,booked_calls`. The last two can be blank. Claude can tidy an export into this shape.

## Compare

First see what is ready. Use the last complete day in Search Console:

```bash
python3 scripts/ledger.py --file "$W/changes.csv" due --as-of YYYY-MM-DD
```

Then compare:

```bash
python3 scripts/measure.py --search "$W/search-daily.csv" --visits "$W/visits.csv" \
  --changed YYYY-MM-DD --recrawled YYYY-MM-DD --page /services/example --out "$W/runs/YYYY-MM-DD/before-after.csv"
```

- **Before** is the 28 days up to the day before the change.
- **After** is 28 days, starting the day after the change. If you know when Google next crawled the page, add `--recrawled` and it starts the day after that. URL Inspection in Search Console shows the date.
- The day of the change is left out.
- `--page` keeps only visits that landed on that page. Use a Search Console export for the same page.

If the data does not cover all 28 days yet, the script stops and tells you which day to wait for.

## Read the result

- Clicks and visits never match exactly. Cookie banners, blockers and time zones cause gaps. A sudden big gap can mean tracking broke.
- Look at the `other` rows. If everything went up, it may be the season or an advert, not your change.
- Run it again for a similar page you did not touch. If both moved the same way, your change was probably not the reason.
- Small numbers jump around. Two booked calls after one is not a trend. Wait another 28 days.
- A before and after shows what happened, not why.

Decide: **keep**, **change again**, **undo**, or **wait**. Log it as `reviewed` with the numbers, clear the test in `pages.csv`, and lock what worked.
