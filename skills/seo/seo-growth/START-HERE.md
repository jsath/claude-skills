# Start here

This is a Claude skill that helps your website bring in more customers from Google and AI assistants. It finds the few pages worth fixing, helps you write the changes, protects pages that already work, and checks 28 days later if it paid off.

You do not need to be a developer. Nothing goes live without your yes.

## The ten steps

1. **Striking distance:** improve pages that almost rank at the top.
2. **Internal links:** link your own articles to the pages that bring in business.
3. **Click-through rate:** write clearer titles for results people see but skip.
4. **Growing searches:** spot new searches early and answer them.
5. **One page per search:** stop two of your pages competing with each other.
6. **AI citations:** see if ChatGPT, Claude, Gemini and others name you.
7. **Links from other sites:** find sites that mention competitors but not you.
8. **Page sets:** prove one page works before you make many like it.
9. **Original research:** publish a useful number nobody else has.
10. **Measure:** compare 28 days before and after, from search to booked call.

## Install it

**In the Claude app or on claude.ai**

1. Turn on code execution in **Settings > Capabilities**.
2. Open **Customize > Skills** (in newer versions, **Plugins** in the sidebar).
3. Choose to upload a skill and pick `seo-growth.zip`. Do not unzip it first.

On a Team or Enterprise plan, an admin may need to allow skills. Menu names change now and then.

**In Claude Code**

1. Unzip the file. You get one folder called `seo-growth`.
2. Move that folder into the `.claude/skills` folder in your home folder. If you unzipped it in Downloads:

```bash
mkdir -p ~/.claude/skills && cp -r ~/Downloads/seo-growth ~/.claude/skills/
```

3. Start a new session.

Claude Code is the better choice if you want Claude to read your site, pull your analytics or keep files between chats. In the app, attach your exports to the chat, and download `config.json`, `pages.csv` and `changes.csv` at the end so you can attach them next time.

## What to fill in first

Claude asks you for these and fills in the files:

1. Your brand name, website and country.
2. Who buys from you, and who searches for similar words but never buys.
3. Your five to ten most important pages, and the one search each page is for.
4. Anything on those pages that must not change.

Then export your data. In Google Search Console, open **Performance > Search results**, pick the last 28 days and choose **Export > CSV**. Do it again for the 28 days before that.

The `example` folder shows a filled-in setup for a made-up company.

## The first prompt to paste

```
Use the seo-growth skill for my website.

1. Ask me the setup questions one at a time, then show me the files you filled in.
2. Read the two Search Console exports I give you: the last 28 days and the 28 days before.
3. Give me the three changes most likely to bring in customers. For each one, tell me the page, the search, what you would change and why.
4. Check the page list before you suggest an edit.
5. Do not publish, send or spend anything without my yes.
```

## What works without paid tools

| Step | Free | A paid tool helps with |
|---|---|---|
| 1, 3, 4 | Yes, with the normal Search Console export | Nothing needed |
| 2 | Yes, in Claude Code | Large sites |
| 5 | Yes, with the Search Console API or an add-on that includes pages | Nothing needed |
| 6 | Yes, if you ask the questions by hand | Asking many questions every month |
| 7 | Partly. You see your own links and the pages AI assistants use | Seeing who links to competitors |
| 8, 9 | Yes | Nothing needed |
| 10 | Yes, with Search Console and PostHog or GA4. Both have free plans | Nothing needed |

You need a Claude plan that can use skills. The scripts need Python 3.9 or newer, which the Claude app already has.

To check the install, ask Claude: "Run the seo-growth example." It uses made-up data.

Nobody can promise a top spot on Google or a mention in ChatGPT. This helps you do the right work in the right order and see what happened.

Made by Johann ([@johannships](https://johann.fyi/links)). Free, MIT licensed. More skills: [github.com/jsath/claude-skills](https://github.com/jsath/claude-skills).
