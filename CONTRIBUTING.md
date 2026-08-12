# Contributing

rss-digest is deliberately small: one script, a config file, a cron entry.
Contributions that keep that spirit are very welcome.

## Setup

```bash
git clone https://github.com/LeonardSchwier/rss-digest.git
cd rss-digest
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Before opening a PR

```bash
ruff check .
pytest
```

Try a real, harmless run against the example files:

```bash
cp config.example.yaml /tmp/config.yaml
cp subscriptions.example.opml /tmp/subscriptions.opml
python3 rss_digest.py --config /tmp/config.yaml --opml /tmp/subscriptions.opml --dry-run
```

## Scope

Good fits: bug fixes, better feed-parsing edge cases, small config options,
docs, tests. Things like a web UI, a database, or per-article emails are
explicitly out of scope — those are what the existing full-featured readers
already do well. If in doubt, open an issue before writing code.

## Reporting bugs

Please include the rss-digest version (`rss-digest --version`), your Python
version, and — if the bug is feed-related — the feed URL (or a minimal OPML
snippet) that triggers it.
