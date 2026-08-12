#!/usr/bin/env python3
"""
rss-digest: OPML in, one weekly HTML email out.

Usage:
    rss-digest                      # send today's digest
    rss-digest --dry-run            # print the digest instead of sending it
    rss-digest --output digest.html # also write the rendered HTML to a file

See README.md for configuration (YAML config file + environment variables).
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import smtplib
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import feedparser  # pip install feedparser
import yaml  # pip install pyyaml

__version__ = "1.0.0"

log = logging.getLogger("rss_digest")

DEFAULT_CONFIG_PATH = Path(
    os.environ.get("RSS_DIGEST_CONFIG", "~/.config/rss-digest/config.yaml")
).expanduser()

# ── Category styling ─────────────────────────────────────────────────────────
# Auto-assigned by order of appearance in the OPML file; override any of these
# per category in config.yaml under `categories:`.

DEFAULT_COLOR_PALETTE = [
    "#2563EB", "#7C3AED", "#059669", "#D97706",
    "#DC2626", "#0891B2", "#DB2777", "#4B5563",
]
DEFAULT_EMOJI_PALETTE = ["📰", "💻", "📚", "🚀", "🎯", "🌐", "🎨", "🔧"]


def build_category_styles(category_names: list[str], overrides: dict) -> dict[str, dict]:
    """Assign a color + emoji to each category, auto-rotating a default
    palette and letting config.yaml `categories:` overrides win."""
    styles = {}
    for i, name in enumerate(category_names):
        override = overrides.get(name, {}) if overrides else {}
        styles[name] = {
            "color": override.get("color", DEFAULT_COLOR_PALETTE[i % len(DEFAULT_COLOR_PALETTE)]),
            "emoji": override.get("emoji", DEFAULT_EMOJI_PALETTE[i % len(DEFAULT_EMOJI_PALETTE)]),
        }
    return styles


# ── Config ────────────────────────────────────────────────────────────────────

def load_config(path: Path) -> dict:
    if not path.exists():
        log.error("Config file not found: %s", path)
        log.error("Copy config.example.yaml there and adjust it (see README).")
        raise SystemExit(1)
    with path.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    smtp_env = {
        "host": os.environ.get("RSS_DIGEST_SMTP_HOST"),
        "port": os.environ.get("RSS_DIGEST_SMTP_PORT", "587"),
        "username": os.environ.get("RSS_DIGEST_SMTP_USERNAME"),
        "password": os.environ.get("RSS_DIGEST_SMTP_PASSWORD"),
        "from_addr": os.environ.get("RSS_DIGEST_SMTP_FROM"),
    }
    cfg["_smtp"] = smtp_env
    return cfg


def require_smtp_config(cfg: dict) -> dict:
    smtp = cfg["_smtp"]
    missing = [k for k in ("host", "username", "password") if not smtp.get(k)]
    if missing:
        env_names = ", ".join(f"RSS_DIGEST_SMTP_{m.upper()}" for m in missing)
        log.error("Missing SMTP settings. Set these environment variables: %s", env_names)
        raise SystemExit(1)
    if not smtp.get("from_addr"):
        smtp["from_addr"] = smtp["username"]
    return smtp


def resolve_recipients(cfg: dict) -> list[str]:
    to = (cfg.get("recipient") or {}).get("to")
    if not to:
        log.error("No recipient configured. Set recipient.to in config.yaml.")
        raise SystemExit(1)
    return [to] if isinstance(to, str) else list(to)


def expand_path(p: str) -> Path:
    return Path(os.path.expandvars(p)).expanduser()


# ── OPML parsing ──────────────────────────────────────────────────────────────

def parse_opml(opml_path: Path) -> dict[str, list[dict]]:
    """Return {category: [{title, xmlUrl, htmlUrl}, ...]}, in OPML order."""
    if not opml_path.exists():
        log.error("OPML file not found: %s", opml_path)
        raise SystemExit(1)
    tree = ET.parse(opml_path)
    body = tree.getroot().find("body")
    categories: dict[str, list[dict]] = {}
    for category in body:
        name = category.attrib.get("title") or category.attrib.get("text", "Uncategorized")
        feeds = []
        for feed in category:
            if feed.attrib.get("type") == "rss":
                feeds.append({
                    "title":   feed.attrib.get("title") or feed.attrib.get("text", ""),
                    "xmlUrl":  feed.attrib.get("xmlUrl", ""),
                    "htmlUrl": feed.attrib.get("htmlUrl", ""),
                })
        if feeds:
            categories.setdefault(name, []).extend(feeds)
    return categories


# ── Feed fetching ─────────────────────────────────────────────────────────────

_TAG_RE = re.compile(r"<[^>]+>")


def strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub(" ", raw))).strip()


def fetch_articles(feed_url: str, since: datetime) -> list[dict]:
    """Fetch and filter entries published after `since`."""
    try:
        parsed = feedparser.parse(feed_url, agent=f"rss-digest/{__version__}")
    except Exception as e:
        log.warning("  Could not fetch %s: %s", feed_url, e)
        return []

    articles = []
    for entry in parsed.entries:
        pub = None
        for field in ("published_parsed", "updated_parsed", "created_parsed"):
            raw = getattr(entry, field, None)
            if raw:
                try:
                    pub = datetime(*raw[:6], tzinfo=timezone.utc)
                    break
                except Exception:
                    continue

        # Include if within window, or if date is unknown (fail open).
        if pub is None or pub >= since:
            snippet = getattr(entry, "summary", "") or getattr(entry, "description", "")
            articles.append({
                "title":   getattr(entry, "title", "(no title)").strip(),
                "link":    getattr(entry, "link", feed_url),
                "date":    pub,
                "snippet": strip_html(snippet)[:1200],
                "source":  "",  # filled in by caller
                "ai_summary": None,
            })

    return articles


# ── Optional: Ollama one-sentence summaries ──────────────────────────────────

class OllamaSummarizer:
    """Thin, fail-soft client for local Ollama one-sentence summaries.

    Disables itself for the rest of the run after a few consecutive
    failures, so a stopped/unreachable Ollama never blocks the digest.
    """

    MAX_CONSECUTIVE_FAILURES = 3

    def __init__(self, cfg: dict):
        self.enabled = bool(cfg.get("enabled", False))
        self.host = cfg.get("host", "http://localhost:11434").rstrip("/")
        self.model = cfg.get("model", "llama3.2")
        self.timeout = float(cfg.get("timeout_seconds", 20))
        self._consecutive_failures = 0

    def summarize(self, title: str, snippet: str) -> str | None:
        if not self.enabled:
            return None
        if not snippet:
            return None

        prompt = (
            "Summarize the following article in exactly one concise, plain sentence. "
            "No preamble, no quotes, no markdown.\n\n"
            f"Title: {title}\n\nContent: {snippet}\n\nOne-sentence summary:"
        )
        payload = json.dumps({
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            summary = body.get("response", "").strip()
            self._consecutive_failures = 0
            return summary or None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
            self._consecutive_failures += 1
            log.warning("  Ollama summary failed for %r: %s", title, e)
            if self._consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES:
                log.warning(
                    "  Ollama failed %d times in a row, disabling summaries for this run.",
                    self._consecutive_failures,
                )
                self.enabled = False
            return None


# ── Email rendering ───────────────────────────────────────────────────────────

def render_html(digest: dict[str, list[dict]], styles: dict[str, dict], since: datetime) -> str:
    since_str = since.strftime("%B %d, %Y")
    today_str = datetime.now(timezone.utc).strftime("%B %d, %Y")

    sections_html = ""
    total_articles = sum(len(v) for v in digest.values())

    for category, articles in digest.items():
        if not articles:
            continue
        style = styles.get(category, {"color": "#374151", "emoji": "📂"})
        color, emoji = style["color"], style["emoji"]
        items_html = ""
        for a in articles:
            date_str = a["date"].strftime("%b %d") if a["date"] else "?"
            source = a.get("source", "")
            summary_html = ""
            if a.get("ai_summary"):
                summary_html = (
                    f'<span style="display:block; color:#6B7280; font-size:14px; '
                    f'margin-top:4px;">{html.escape(a["ai_summary"])}</span>'
                )
            items_html += f"""
            <tr>
              <td style="padding:10px 0; border-bottom:1px solid #f0f0f0;">
                <a href="{a['link']}" style="color:#111827; font-size:16px;
                   text-decoration:none; font-weight:500;">{html.escape(a['title'])}</a>
                {summary_html}
                <span style="display:block; color:#9CA3AF; font-size:13px; margin-top:3px;">
                  📌 {html.escape(source)} &nbsp;·&nbsp; 🗓 {date_str}
                </span>
              </td>
            </tr>"""

        sections_html += f"""
        <tr>
          <td style="padding:28px 0 8px;">
            <table width="100%" cellpadding="0" cellspacing="0">
              <tr>
                <td style="border-left:3px solid {color}; padding-left:12px;">
                  <span style="font-size:11px; font-weight:700; letter-spacing:1px;
                    text-transform:uppercase; color:{color};">{emoji} {html.escape(category)}</span>
                  <span style="font-size:11px; color:#9CA3AF; margin-left:8px;">
                    {len(articles)} article{"s" if len(articles) != 1 else ""}
                  </span>
                </td>
              </tr>
            </table>
            <table width="100%" cellpadding="0" cellspacing="0"
                   style="margin-top:8px;">
              {items_html}
            </table>
          </td>
        </tr>"""

    if not sections_html:
        sections_html = """
        <tr><td style="padding:40px 0; text-align:center; color:#9CA3AF;">
          No new articles this week.
        </td></tr>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0; padding:0; background:#F9FAFB; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#F9FAFB; padding:32px 16px;">
    <tr><td align="center">
      <table width="600" cellpadding="0" cellspacing="0" style="max-width:600px; width:100%;">

        <!-- Header -->
        <tr>
          <td style="background:#111827; border-radius:8px 8px 0 0; padding:28px 32px;">
            <p style="margin:0; font-size:11px; letter-spacing:1.5px; text-transform:uppercase;
               color:#6B7280;">Weekly Digest</p>
            <h1 style="margin:4px 0 0; font-size:22px; font-weight:700; color:#FFFFFF;">
              Your RSS Roundup
            </h1>
            <p style="margin:6px 0 0; font-size:13px; color:#9CA3AF;">
              {since_str} → {today_str} &nbsp;·&nbsp; {total_articles} new article{"s" if total_articles != 1 else ""}
            </p>
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td style="background:#FFFFFF; padding:8px 32px 24px; border-radius:0 0 8px 8px;">
            <table width="100%" cellpadding="0" cellspacing="0">
              {sections_html}
            </table>
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="padding:20px 0; text-align:center;">
            <p style="margin:0; font-size:11px; color:#9CA3AF;">
              Sent by rss-digest · unsubscribe by removing the cron job
            </p>
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""


def render_plain(digest: dict[str, list[dict]], since: datetime) -> str:
    since_str = since.strftime("%Y-%m-%d")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [f"Weekly RSS Digest — {since_str} to {today_str}", "=" * 50, ""]
    for category, articles in digest.items():
        if not articles:
            continue
        lines.append(f"[{category.upper()}]")
        for a in articles:
            date_str = a["date"].strftime("%Y-%m-%d") if a["date"] else "?"
            lines.append(f"  {date_str}  {a['title']}")
            if a.get("ai_summary"):
                lines.append(f"           {a['ai_summary']}")
            lines.append(f"           {a['link']}")
        lines.append("")
    return "\n".join(lines)


# ── Email sending ─────────────────────────────────────────────────────────────

def send_email(smtp_cfg: dict, to_addrs: list[str], subject: str, html_body: str, plain_body: str) -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = smtp_cfg["from_addr"]
    msg["To"] = ", ".join(to_addrs)
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP(smtp_cfg["host"], int(smtp_cfg["port"])) as server:
        server.ehlo()
        server.starttls()
        server.login(smtp_cfg["username"], smtp_cfg["password"])
        server.sendmail(msg["From"], to_addrs, msg.as_string())
    log.info("Email sent to %s", ", ".join(to_addrs))


# ── CLI / main ─────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rss-digest",
        description="Turn an OPML feed list into one weekly HTML digest email.",
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH,
                         help=f"Path to config.yaml (default: {DEFAULT_CONFIG_PATH})")
    parser.add_argument("--opml", type=Path, default=None,
                         help="Override the opml_file set in config.yaml")
    parser.add_argument("--days", type=int, default=None,
                         help="Override digest.lookback_days from config.yaml")
    parser.add_argument("--dry-run", action="store_true",
                         help="Build the digest and print it instead of sending an email")
    parser.add_argument("--output", type=Path, default=None,
                         help="Also write the rendered HTML digest to this file")
    parser.add_argument("--no-ollama", action="store_true",
                         help="Force-disable Ollama summaries for this run")
    parser.add_argument("-v", "--verbose", action="store_true", help="Debug logging")
    parser.add_argument("--version", action="version", version=f"rss-digest {__version__}")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(message)s")

    cfg = load_config(args.config)

    opml_path = expand_path(str(args.opml)) if args.opml else expand_path(
        cfg.get("opml_file", "~/.config/rss-digest/subscriptions.opml")
    )
    lookback_days = args.days if args.days is not None else int(
        (cfg.get("digest") or {}).get("lookback_days", 7)
    )
    since = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    log.info("Fetching articles since %s", since.strftime("%Y-%m-%d %H:%M UTC"))

    ollama_cfg = dict(cfg.get("ollama") or {})
    if args.no_ollama:
        ollama_cfg["enabled"] = False
    summarizer = OllamaSummarizer(ollama_cfg)
    if summarizer.enabled:
        log.info("Ollama summaries enabled (model=%s, host=%s)", summarizer.model, summarizer.host)

    categories = parse_opml(opml_path)
    styles = build_category_styles(list(categories.keys()), cfg.get("categories") or {})

    digest: dict[str, list[dict]] = {}
    for category, feeds in categories.items():
        log.info("[%s]", category)
        all_articles = []
        for feed in feeds:
            log.info("  Fetching: %s …", feed["title"])
            articles = fetch_articles(feed["xmlUrl"], since)
            log.info("    %d article(s)", len(articles))
            for a in articles:
                a["source"] = feed["title"]
                a["ai_summary"] = summarizer.summarize(a["title"], a["snippet"])
            all_articles.extend(articles)
        all_articles.sort(key=lambda a: a["date"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        digest[category] = all_articles

    since_str_subj = since.strftime("%b %d")
    today_str_subj = datetime.now(timezone.utc).strftime("%b %d, %Y")
    subject = f"📰 Weekly RSS Digest — {since_str_subj} → {today_str_subj}"
    html_body = render_html(digest, styles, since)
    plain_body = render_plain(digest, since)

    if args.output:
        args.output.write_text(html_body, encoding="utf-8")
        log.info("Wrote HTML digest to %s", args.output)

    if args.dry_run:
        print(plain_body)
        log.info("Dry run: no email sent.")
        return

    smtp_cfg = require_smtp_config(cfg)
    to_addrs = resolve_recipients(cfg)
    send_email(smtp_cfg, to_addrs, subject, html_body, plain_body)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
