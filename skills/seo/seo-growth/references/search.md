# Steps 1 to 5: search and your own pages

## Get the data

In Google Search Console, open **Performance > Search results**. Use search type Web and your main country. Pick 28 complete days, then the 28 days before that. The last two or three days are often not final, so leave them out.

| Way to export | Good for | Limit |
|---|---|---|
| **Export > CSV** on the website | Steps 1, 3 and 4. Use the queries file | No page column, and at most 1,000 rows |
| The Search Console API, or an add-on that uses it | All five steps | Needs a short setup |

For the API, ask for the dimensions `query` then `page`, `dataState` set to `final`, up to 25,000 rows at a time. Add to `startRow` until no rows come back. Save the rows as JSON. You can also save a CSV with the columns `query,page,clicks,impressions,position`.

Google hides rare searches, so the rows never add up to the full total. That is normal.

```bash
python3 scripts/opportunities.py --config "$W/config.json" \
  --current "$W/now.csv" --previous "$W/before.csv" --ninety "$W/90-days.csv" \
  --end YYYY-MM-DD --out "$W/runs/YYYY-MM-DD/search"
```

`--ninety` is optional and needs pages. Use `--small` if your site gets little traffic.

| Result file | What is in it |
|---|---|
| `striking.csv` | Position 5 to 30 with 100 views or more (30 with `--small`), or six words or more with 20 views |
| `ctr.csv` | 200 views or more, position 8 or better, few clicks. The cut-offs are rough. Compare with your own pages |
| `breakout.csv` | Newly seen with 50 views, or three times the views with at least 75 |
| `overlap.csv` | Two or more pages that each get 15% or more of the views for one search |

Rows are sorted by buyer type. People who will not buy are at the bottom. If many rows say `unsorted`, add words to `config.json`.

## 1. Striking distance

Search the phrase yourself. Look at the top five results that match your buyer. What do they answer that you do not: price, steps, proof, who it is for? Add what is missing to your own page, using facts you can back up. Do not write a new page for the same search.

## 2. Internal links

Work backwards. Start from a page that brings in business and find articles that should link to it.

```bash
python3 scripts/crawl.py --config "$W/config.json" --site https://www.example.com/ --out "$W/crawl"
python3 scripts/links.py --config "$W/config.json" --pages "$W/crawl/crawl-pages.csv" \
  --links "$W/crawl/crawl-links.csv" --search "$W/pages-export.csv" --out "$W/runs/YYYY-MM-DD/links"
```

`--search` is optional. It is the pages file from a Search Console export, and it puts articles with clicks first. If your site needs JavaScript to show its links, export pages and links from a crawler that can render pages. `links.py` also reads Screaming Frog column names.

Open each article in `link-ideas.csv`. Add the link inside a sentence where it helps the reader. Use words that describe the page. One good link is enough.

## 3. Click-through rate

A low rate is not always a bad title. Look at the live results page first. Ads, maps and AI answers take clicks too. Then check that the page matches what people want.

Change the title or the description, not both. Say what is on the page. Leave it alone for 28 days.

## 4. Growing searches

Check it is real: more than one day, and more than one odd phrase. Then find the page that fits and add a section that answers the question. Write a new page only when no page fits and the reader wants something different.

## 5. One page per search

Two pages in one search is not always a problem. A price guide and a service page can both belong there. It is a problem when they answer the same question and swap places from week to week.

Pick the owner and write it in `pages.csv`. Link the other page to it. Merge pages only when they do the same job, and with a redirect and the user's yes.
