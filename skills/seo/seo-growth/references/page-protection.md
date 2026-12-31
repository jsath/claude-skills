# Protect pages that work

A page can lose its traffic because someone "improved" it. The usual story: a title test wins in March, and a rewrite in May removes the title. The page list stops that.

## The page list

`pages.csv` has one row per important page.

| Column | What to write | Example |
|---|---|---|
| `url` | Path or full address | `/services/roofing` |
| `target_keyword` | The one search this page is for | `roofing insurance` |
| `do_not_change` | Parts to leave alone, split by a vertical bar | `title\|h1` |
| `must_keep` | Anything else, in your own words | `The price table` |
| `running_test` | ID of the test from `changes.csv`, or blank | `EXP-01` |
| `earliest_edit_date` | First day edits are allowed again, or blank | `2026-03-05` |

Parts you can lock: `title`, `description`, `url`, `h1`, `headings`, `intro`, `body`, `links`, `images`, `schema`, `buttons`, `all`.

## Before every edit

```bash
python3 scripts/protect.py --registry "$W/pages.csv" check --url /services/roofing --changing title,intro
```

- **STOP, no edits before a date.** Wait. An edit now mixes two changes and you learn nothing.
- **STOP, a test is running.** Record its result first, then clear the column.
- **STOP, do not change.** That part is working. Leave it, or ask the owner of the site.
- **STOP, not in the list.** Add the page and its keyword first.
- **CLEAR.** Go ahead, and keep what it lists.

Real problems come first. If a page is broken, wrong or unsafe, tell the user and fix it with their yes. Log it, and end any test on that page.

## Fill it in

Start with pages that bring in clicks or enquiries. Lock a part only when you have a reason, such as a test that won, a passage AI assistants quote, or an address other sites link to. If everything is locked, nobody will trust the list.

Once a month, list every page and find two pages with the same keyword:

```bash
python3 scripts/protect.py --registry "$W/pages.csv" review
```
