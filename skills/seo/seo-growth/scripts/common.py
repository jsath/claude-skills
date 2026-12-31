"""Shared helpers: read the settings file, read CSV exports, match words. No network."""
import csv
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ENGINES = ["ChatGPT", "Gemini", "Claude", "Perplexity", "Google AI Overviews"]


def load_config(path):
    """Read config.json and check it. Raises ValueError with a plain message."""
    path = Path(path)
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as err:
        raise ValueError(f"{path} is not valid JSON: {err}") from err
    for key in ("brand", "brand_terms", "domains", "market"):
        if not cfg.get(key):
            raise ValueError(f'Fill in "{key}" in {path}')
    domains = []
    for value in cfg["domains"]:
        host = value.strip().lower().removeprefix("www.")
        if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z0-9-]+", host):
            raise ValueError(f'Write each domain like "example.com", not "{value}"')
        domains.append(host)
    cfg["domains"] = domains
    cfg.setdefault("language", "en")
    cfg.setdefault("device", "desktop")
    cfg.setdefault("ai_engines", ENGINES)
    cfg.setdefault("article_paths", [])
    for key, needed in (("buyer_types", "name"), ("not_buyers", "name"), ("pages", "path")):
        cfg.setdefault(key, [])
        if any(not item.get(needed) for item in cfg[key]):
            raise ValueError(f'Every entry in "{key}" needs a "{needed}"')
    cfg["prompts_path"] = path.resolve().parent / cfg.get("prompts_file", "prompts.csv")
    return cfg


def host_of(url):
    return (urlsplit(url).hostname or "").lower().rstrip(".").removeprefix("www.")


def is_own(host, cfg):
    """True for your domains and their subdomains. Look-alike domains do not count."""
    host = host.lower().rstrip(".").removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in cfg["domains"])


def page_key(url, cfg):
    """One name per page: no www, query string, fragment or trailing slash. '' if not yours."""
    if url.startswith("/"):
        url = f"https://{cfg['domains'][0]}{url}"
    host = host_of(url)
    return host + urlsplit(url).path.rstrip("/") if is_own(host, cfg) else ""


def under(url, prefixes):
    """True when the page path is one of the prefixes or sits below one."""
    path = urlsplit(url).path.rstrip("/") + "/"
    return any(path.startswith(p.rstrip("/") + "/") for p in prefixes)


def words(text):
    return " ".join(re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", text.lower())))


def find_phrase(text, phrases):
    """First phrase found as whole words. A * at the end of a word matches any ending."""
    text = words(text)
    for phrase in phrases:
        parts = [re.escape(words(w)) + (r"\w*" if w.endswith("*") else "")
                 for w in phrase.split() if words(w)]
        if parts and re.search(r"(?<!\w)" + " ".join(parts) + r"(?!\w)", text):
            return phrase
    return ""


def read_table(path, columns, optional=()):
    """Yield dicts with simple names. columns maps each name to the headers it may have."""
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        found = {(h or "").strip().lower(): h for h in reader.fieldnames or []}
        chosen = {name: next((found[a] for a in aliases if a in found), None)
                  for name, aliases in columns.items()}
        missing = [name for name, h in chosen.items() if h is None and name not in optional]
        if missing:
            raise ValueError(f"{path} has no column for: {', '.join(missing)}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Check the columns in {path} at line {reader.line_num}")
            yield {name: row[h].strip() if h else "" for name, h in chosen.items()}


def safe(value):
    """Stop a spreadsheet from running text in a cell as a formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_table(path, header, rows):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows([safe(v) for v in row] for row in rows)
