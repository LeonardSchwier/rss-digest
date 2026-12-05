# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Removed
- Python 3.9 support (end of life since October 2025). Python 3.10 to 3.13 are tested.

## [1.0.0] - 2026-08-12

### Added
- OPML-based feed subscriptions, grouped into categories.
- Weekly (or any configurable lookback window) HTML + plain-text digest email.
- YAML configuration file; SMTP credentials read from environment variables.
- Auto-assigned category colors/emojis, overridable per category in config.
- Optional local one-sentence article summaries via [Ollama](https://ollama.com),
  off by default and fail-soft (a stopped/unreachable Ollama never blocks a run).
- `--dry-run` and `--output` flags for previewing a digest without sending mail.
- Cron and systemd timer examples.
