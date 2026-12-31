# Steps 6 and 7: AI answers and links from other sites

## 6. AI citations

Three different things, counted apart:

- **Mention:** the answer names you.
- **Recommendation:** the answer suggests you for the job. Every recommendation is also a mention.
- **Citation:** the answer links to a page on your site.

Write 20 to 50 questions in `prompts.csv`, the way a buyer would ask them. Never name your brand. Make the answer sheet:

```bash
python3 scripts/visibility.py --config "$W/config.json" --template "$W/answers-YYYY-MM.csv"
```

Ask each question in a new chat, with memory and custom instructions off. Fill in the sheet:

- `status`: `answered`, `failed`, `no_answer`, `no_overview` (Google only) or `unattempted`.
- `mention` and `recommendation`: 0 or 1. Fill these only for `answered`.
- `citation_urls`: the links in the answer, split by `|`.
- `provider`, `model`, `method`: how you asked. Use the same words every month.
- `observed_at`: date and time with a time zone, like `2026-03-01T09:00:00Z`.

You can do this by hand for free. Start with ten questions and two assistants. A paid tracker can fill the same columns. Then compare two months:

```bash
python3 scripts/visibility.py --config "$W/config.json" --current "$W/answers-now.csv" \
  --previous "$W/answers-before.csv" --out "$W/runs/YYYY-MM-DD/ai"
```

`matched.csv` compares only questions answered both times with the same setup. AI answers change from one chat to the next, so do not read much into one answer.

`sources.csv` lists the pages the assistants used. That is your to-do list. If a page on another site keeps showing up, see if you belong on it (step 7). If a question has no good source, write a clear answer on your own page, with facts and a date.

## 7. Links from other sites

Get links to your site and two to five competitors. Search Console shows your own links for free. For competitors you need a backlink tool, or you can start with the sources from step 6. Make a CSV with `source_url,target_domain`.

```bash
python3 scripts/prospects.py --config "$W/config.json" --links "$W/links.csv" \
  --ratings "$W/ratings.csv" --out "$W/runs/YYYY-MM-DD/prospects.csv"
```

Ratings are optional. Read the page, then give 0 to 5 for each part. Leave it blank when you do not know.

| Part | Weight | 5 means |
|---|---:|---|
| `relevance` | 30 | It helps your exact buyer choose |
| `citation` | 25 | AI assistants keep using this page |
| `traffic` | 15 | The page gets real visits from your market |
| `credibility` | 15 | A named author, sources, clear rules for who gets in |
| `referral` | 10 | A reader could become a customer |
| `authority` | 5 | Good sites link to it |

`points` is what the page has earned. `possible_max` is where it could end up once the blanks are filled. Compare pages with the same parts filled in.

For the best three, draft a short note: the page, the exact spot, what is missing for the reader, and what you can add. Say who you are. If a link to you is broken, start there, because it is the easiest one to fix. The user sends it.

Skip paid links that are meant to pass ranking, link swaps and fake reviews. Paid placements must be labelled.
