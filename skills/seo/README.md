# SEO skills

Three Claude skills that help people find your website on Google and in AI answers. Free, MIT licensed.

| Skill | What it does | What it needs |
|---|---|---|
| [seo-growth](seo-growth/SKILL.md) | Picks the pages worth improving, protects the ones that work, and compares 28 days before and after each change | A Google Search Console export. Python 3.9 or newer. Works in the Claude app and Claude Code |
| [seo-agent](seo-agent/SKILL.md) | Checks your site for technical problems (indexing, links, schema, speed) and opens each fix as a pull request for you to review | Claude Code and Python 3. Search Console access is optional |
| [llms-txt](llms-txt/SKILL.md) | Writes a short file that tells AI tools what your business does. It is a proposal, not a ranking guarantee | Works in chat. Claude Code can put it live |

For YouTube titles and descriptions, use [youtube-seo](../social/youtube-seo/SKILL.md). It lives with the social skills because it works on a channel, not a website.

## Which one first?

- **Your site has pages and you want more customers from it:** start with [seo-growth](seo-growth/START-HERE.md).
- **Pages are missing from Google, or you just moved your site:** run seo-agent first.
- **You have ten minutes:** do llms-txt.

## Install

For Claude Code:

```bash
git clone https://github.com/jsath/claude-skills.git
mkdir -p ~/.claude/skills
cp -r claude-skills/skills/seo/seo-growth ~/.claude/skills/    # one skill
cp -r claude-skills/skills/seo/{seo-growth,seo-agent,llms-txt} ~/.claude/skills/    # or all three
```

Start a new session and say "use the seo-growth skill for my website". For the Claude app, zip one skill folder and upload it. [START-HERE](seo-growth/START-HERE.md) has the steps.

For seo-agent, copy `sites/example.md` to `sites/<your-site>.md`, fill it in, then run `/seo-agent <your-site>`.

## Paid tools

You do not need any. A backlink tool shows who links to your competitors, and an AI answer tracker saves you asking questions by hand. No keys come with these skills. Each skill tells you how to use your own.

## Want help?

[Join AI Operators on Skool](https://www.johann.fyi/go/skool?utm_source=github&utm_medium=readme&utm_campaign=seo-skills): build courses, call replays, and a weekly live build call with me on Premium.
