# rss-digest

**One weekly email. Not two hundred unread items on Monday morning.**

[![CI](https://github.com/LeonardSchwier/rss-digest/actions/workflows/ci.yml/badge.svg)](https://github.com/LeonardSchwier/rss-digest/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)

<p align="center">
  <img src="docs/digest-screenshot.png" alt="Example rss-digest email: categorized articles with optional one-sentence AI summaries" width="560">
</p>

## The gap this fills

RSS tooling tends to sit at two extremes. On one end there's [rss2email](https://github.com/rss2email/rss2email) and friends: every new article becomes its own email, so a handful of active feeds can bury your inbox in a day. On the other end there are full-blown readers, like Miniflux, FreshRSS, or Tiny Tiny RSS, which are great, but come with a database, a web server, and yet another app to keep patched and logged into.

**rss-digest is the space in between.** One Python file, one YAML config, one cron entry (or systemd timer). It reads an OPML export, groups it by category, and once a week (or whatever interval you choose) sends a single, readable HTML email with everything that's new. No database. No web UI. No per-article noise.

It's been running unattended for months against 25+ feeds across several categories, once a week instead of once an article.

## Features

- **OPML in, HTML email out.** Point it at any OPML export (Feedly, NetNewsWire, Reeder, Inoreader, ...); no proprietary subscription format.
- **Weekly by default, configurable window.** `lookback_days` in the config controls the digest period; run it from cron/systemd on whatever schedule you like.
- **Grouped by category**, with auto-assigned colors and emoji per category (or set your own).
- **Optional local AI summaries.** Enable [Ollama](https://ollama.com) and get a one-sentence summary under each article title, generated entirely on your own machine; no article content leaves your network. Off by default; a stopped or unreachable Ollama never blocks a run.
- **Secrets stay out of the config file.** SMTP credentials are read from environment variables, so `config.yaml` is safe to keep in a dotfiles repo or share in a bug report.
- **`--dry-run` and `--output`** to preview a digest without sending mail.
- **No dependencies beyond `feedparser` and `PyYAML`.** No database, no background service, no web server.

## How it compares

| | **rss-digest** | rss2email | Miniflux / FreshRSS / TT-RSS |
|---|---|---|---|
| Setup | 1 script + config + cron | 1 script + config + cron | Server, database, web app |
| Delivery | 1 email per digest period | 1 email per article | Read in a web/mobile UI |
| Categorization | Yes, from OPML | No | Yes |
| AI summaries | Optional, local (Ollama) | No | Varies by plugin |
| Moving parts | None (stateless) | None (stateless) | Database, cron/worker, HTTP server |

If you want every article the moment it's published, or a full reading-list UI with read/unread state, those other tools do that better. If you want *one calm email a week*, that's what this is for.

## Quick start

```bash
git clone https://github.com/LeonardSchwier/rss-digest.git
cd rss-digest
pip install -e .

# 1. Config
mkdir -p ~/.config/rss-digest
cp config.example.yaml ~/.config/rss-digest/config.yaml
cp subscriptions.example.opml ~/.config/rss-digest/subscriptions.opml   # replace with your own export
$EDITOR ~/.config/rss-digest/config.yaml

# 2. SMTP credentials via environment variables (see below)
export RSS_DIGEST_SMTP_HOST=smtp.example.com
export RSS_DIGEST_SMTP_USERNAME=you@example.com
export RSS_DIGEST_SMTP_PASSWORD=your-app-password

# 3. Try it without sending anything
rss-digest --dry-run

# 4. Send it for real
rss-digest
```

No `pip install`? `python3 rss_digest.py` works the same way once `pip install -r requirements.txt` has been run; it's still just one file.

## Configuration

### `config.yaml`

See [`config.example.yaml`](config.example.yaml) for a complete, commented example. Key fields:

| Field | Required | Description |
|---|---|---|
| `opml_file` | yes (or `--opml`) | Path to your OPML subscriptions export. |
| `recipient.to` | yes | Recipient email address, or a list of addresses. |
| `recipient.from` | no | Sender address. Falls back to `RSS_DIGEST_SMTP_FROM`, then to the SMTP username. |
| `digest.lookback_days` | no (default `7`) | How many days back to look for articles. |
| `categories.<name>.color` / `.emoji` | no | Override the auto-assigned look for a specific OPML category. |
| `ollama.enabled` | no (default `false`) | Turn on local one-sentence article summaries. |
| `ollama.host` | no (default `http://localhost:11434`) | Ollama API endpoint. |
| `ollama.model` | no (default `llama3.2`) | Any model you've pulled with `ollama pull`. |
| `ollama.timeout_seconds` | no (default `20`) | Per-request timeout before that article's summary is skipped. |

### Environment variables

SMTP credentials are intentionally kept out of `config.yaml` so the file is safe to commit or share.

| Variable | Required | Description |
|---|---|---|
| `RSS_DIGEST_SMTP_HOST` | yes | SMTP server hostname. |
| `RSS_DIGEST_SMTP_PORT` | no (default `587`) | SMTP port (STARTTLS). |
| `RSS_DIGEST_SMTP_USERNAME` | yes | SMTP login. |
| `RSS_DIGEST_SMTP_PASSWORD` | yes | SMTP password or app password. |
| `RSS_DIGEST_SMTP_FROM` | no | From address. Defaults to `RSS_DIGEST_SMTP_USERNAME`. |
| `RSS_DIGEST_CONFIG` | no | Overrides the default config path (`~/.config/rss-digest/config.yaml`). |

### CLI flags

```
rss-digest --config PATH   Path to config.yaml (default: ~/.config/rss-digest/config.yaml)
rss-digest --opml PATH     Override opml_file from config.yaml
rss-digest --days N        Override digest.lookback_days
rss-digest --dry-run       Build the digest and print it, don't send mail
rss-digest --output FILE   Also write the rendered HTML to a file
rss-digest --no-ollama     Force-disable Ollama for this run
rss-digest -v              Verbose logging
```

## Optional: AI summaries with Ollama

With [Ollama](https://ollama.com) installed and running locally, rss-digest can add a one-sentence summary under each article title:

```bash
ollama pull llama3.2   # or any other model you prefer
```

```yaml
ollama:
  enabled: true
  model: llama3.2
```

This is entirely opt-in and entirely local: article text is sent to `ollama.host` (`http://localhost:11434` by default) and nowhere else. If Ollama is unreachable, slow, or fails repeatedly, rss-digest logs a warning, disables itself for the rest of that run, and still sends the digest, with plain titles and links instead of summaries. A large digest with summarization enabled will take longer to build, roughly proportional to article count and model speed; a small/fast model is usually the better fit here.

## Running on a schedule

### Cron

Putting SMTP credentials directly in a crontab line leaves them visible to anyone who runs `crontab -l`. The recommended pattern is a small wrapper that sources an env file first; see [`examples/cron-wrapper.sh`](examples/cron-wrapper.sh) and [`examples/rss-digest.env.example`](examples/rss-digest.env.example):

```bash
cp examples/rss-digest.env.example /etc/rss-digest.env && chmod 600 /etc/rss-digest.env
cp examples/cron-wrapper.sh /usr/local/bin/rss-digest-cron.sh && chmod 700 /usr/local/bin/rss-digest-cron.sh
crontab -e
```

```cron
0 5 * * 1 /usr/local/bin/rss-digest-cron.sh >> /var/log/rss-digest.log 2>&1
```

### systemd timer

See [`examples/systemd/rss-digest.service`](examples/systemd/rss-digest.service) and [`rss-digest.timer`](examples/systemd/rss-digest.timer), which use `EnvironmentFile=` for the same effect:

```bash
sudo cp examples/systemd/rss-digest.* /etc/systemd/system/
sudo systemctl enable --now rss-digest.timer
```

## Previewing a digest

`examples/sample-digest.html` is a static, pre-rendered example (fake data, no real feeds); open it directly in a browser to see the layout without running anything. It is generated by `python3 examples/generate_sample_digest.py` from fixed sample data, so the README screenshot never depends on live feeds or real subscriptions; regenerate it instead of editing it by hand. To preview your own real digest without sending an email:

```bash
rss-digest --output digest.html --dry-run
open digest.html   # or xdg-open on Linux
```

## FAQ

**Where do I get an OPML file?** Almost every feed reader can export one; look for "Export OPML" in settings. `subscriptions.example.opml` shows the expected shape if you want to write one by hand.

**Gmail / Outlook as the sender?** Use an app password, not your normal login password. Both providers require one for SMTP when 2FA is on.

**A category isn't showing the color/emoji I expected.** Category names must match exactly between your OPML file and the `categories:` section of `config.yaml`, including case.

**Can I send to multiple people?** Yes, set `recipient.to` to a YAML list instead of a single string.

**Does this store anything?** No. Nothing is written to disk except what you explicitly ask for with `--output`; there's no database and no read/unread state between runs.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bug fixes, feed-parsing edge cases, small config additions, and tests are welcome. Feature requests that would require a database or web UI are (deliberately) out of scope; see [CONTRIBUTING.md](CONTRIBUTING.md#scope) for why.

## License

[MIT](LICENSE)
