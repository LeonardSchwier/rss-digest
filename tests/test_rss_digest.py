import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from textwrap import dedent

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rss_digest as rd  # noqa: E402

# ── parse_opml ────────────────────────────────────────────────────────────────

def write_opml(tmp_path: Path) -> Path:
    opml = dedent("""\
        <?xml version="1.0" encoding="UTF-8"?>
        <opml version="2.0">
          <body>
            <outline text="Tech">
              <outline type="rss" text="Example Feed" xmlUrl="https://example.com/feed.xml" htmlUrl="https://example.com" />
            </outline>
            <outline text="Learning">
              <outline type="rss" text="Another Feed" xmlUrl="https://example.org/feed.xml" />
              <outline text="not-a-feed-outline" />
            </outline>
          </body>
        </opml>
    """)
    path = tmp_path / "subscriptions.opml"
    path.write_text(opml, encoding="utf-8")
    return path


def test_parse_opml_groups_feeds_by_category(tmp_path):
    categories = rd.parse_opml(write_opml(tmp_path))
    assert list(categories.keys()) == ["Tech", "Learning"]
    assert categories["Tech"] == [
        {"title": "Example Feed", "xmlUrl": "https://example.com/feed.xml", "htmlUrl": "https://example.com"}
    ]
    assert len(categories["Learning"]) == 1  # the non-rss outline is skipped


def test_parse_opml_missing_file_exits(tmp_path):
    with pytest.raises(SystemExit):
        rd.parse_opml(tmp_path / "does-not-exist.opml")


# ── fetch_articles ────────────────────────────────────────────────────────────

class FakeEntry:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def _time_struct(dt: datetime):
    return dt.timetuple()


def test_fetch_articles_filters_by_date(monkeypatch):
    now = datetime.now(timezone.utc)
    recent = FakeEntry(title="Recent", link="https://example.com/1",
                        published_parsed=_time_struct(now - timedelta(days=1)),
                        summary="<p>Hello <b>world</b></p>")
    old = FakeEntry(title="Old", link="https://example.com/2",
                     published_parsed=_time_struct(now - timedelta(days=30)))
    undated = FakeEntry(title="Undated", link="https://example.com/3")

    fake_parsed = types.SimpleNamespace(entries=[recent, old, undated])
    monkeypatch.setattr(rd.feedparser, "parse", lambda *a, **k: fake_parsed)

    since = now - timedelta(days=7)
    articles = rd.fetch_articles("https://example.com/feed.xml", since)

    titles = {a["title"] for a in articles}
    assert titles == {"Recent", "Undated"}  # old is excluded, undated fails open
    recent_article = next(a for a in articles if a["title"] == "Recent")
    assert recent_article["snippet"] == "Hello world"


def test_fetch_articles_handles_parse_errors(monkeypatch):
    def boom(*a, **k):
        raise ValueError("network down")

    monkeypatch.setattr(rd.feedparser, "parse", boom)
    assert rd.fetch_articles("https://example.com/feed.xml", datetime.now(timezone.utc)) == []


# ── category styling ──────────────────────────────────────────────────────────

def test_build_category_styles_auto_assigns_and_respects_overrides():
    styles = rd.build_category_styles(
        ["Tech", "Learning", "Other"],
        {"Learning": {"color": "#ABCDEF", "emoji": "🧪"}},
    )
    assert styles["Tech"]["color"] == rd.DEFAULT_COLOR_PALETTE[0]
    assert styles["Learning"] == {"color": "#ABCDEF", "emoji": "🧪"}
    assert styles["Other"]["color"] == rd.DEFAULT_COLOR_PALETTE[2]


# ── rendering ─────────────────────────────────────────────────────────────────

def test_render_plain_includes_titles_links_and_summaries():
    since = datetime(2026, 1, 1, tzinfo=timezone.utc)
    digest = {
        "Tech": [{
            "title": "Some Article",
            "link": "https://example.com/a",
            "date": since,
            "ai_summary": "A one-sentence summary.",
        }]
    }
    plain = rd.render_plain(digest, since)
    assert "Some Article" in plain
    assert "https://example.com/a" in plain
    assert "A one-sentence summary." in plain


def test_render_html_escapes_titles():
    since = datetime(2026, 1, 1, tzinfo=timezone.utc)
    digest = {"Tech": [{
        "title": "<script>alert(1)</script>",
        "link": "https://example.com/a",
        "date": since,
        "source": "Example",
        "ai_summary": None,
    }]}
    styles = rd.build_category_styles(["Tech"], {})
    out = rd.render_html(digest, styles, since)
    assert "<script>alert(1)</script>" not in out
    assert "&lt;script&gt;" in out


def test_render_html_handles_empty_digest():
    since = datetime(2026, 1, 1, tzinfo=timezone.utc)
    out = rd.render_html({}, {}, since)
    assert "No new articles this week." in out


# ── config ────────────────────────────────────────────────────────────────────

def test_load_config_reads_yaml_and_env(tmp_path, monkeypatch):
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "recipient:\n  to: you@example.com\ndigest:\n  lookback_days: 3\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("RSS_DIGEST_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("RSS_DIGEST_SMTP_USERNAME", "you@example.com")
    monkeypatch.setenv("RSS_DIGEST_SMTP_PASSWORD", "secret")
    monkeypatch.delenv("RSS_DIGEST_SMTP_FROM", raising=False)

    cfg = rd.load_config(config_path)
    assert cfg["digest"]["lookback_days"] == 3
    smtp = rd.require_smtp_config(cfg)
    assert smtp["host"] == "smtp.example.com"
    assert smtp["from_addr"] == "you@example.com"  # falls back to username


def test_load_config_missing_file_exits(tmp_path):
    with pytest.raises(SystemExit):
        rd.load_config(tmp_path / "nope.yaml")


def test_require_smtp_config_missing_vars_exits(tmp_path, monkeypatch):
    config_path = tmp_path / "config.yaml"
    config_path.write_text("recipient:\n  to: you@example.com\n", encoding="utf-8")
    for var in ("RSS_DIGEST_SMTP_HOST", "RSS_DIGEST_SMTP_USERNAME", "RSS_DIGEST_SMTP_PASSWORD"):
        monkeypatch.delenv(var, raising=False)

    cfg = rd.load_config(config_path)
    with pytest.raises(SystemExit):
        rd.require_smtp_config(cfg)


def test_resolve_recipients_accepts_string_or_list():
    assert rd.resolve_recipients({"recipient": {"to": "a@example.com"}}) == ["a@example.com"]
    assert rd.resolve_recipients({"recipient": {"to": ["a@example.com", "b@example.com"]}}) == [
        "a@example.com", "b@example.com"
    ]


# ── Ollama summarizer ─────────────────────────────────────────────────────────

def test_ollama_summarizer_disabled_by_default_returns_none():
    summarizer = rd.OllamaSummarizer({})
    assert summarizer.summarize("Title", "Some content") is None


def test_ollama_summarizer_disables_after_repeated_failures(monkeypatch):
    def boom(*a, **k):
        raise OSError("connection refused")

    monkeypatch.setattr(rd.urllib.request, "urlopen", boom)
    summarizer = rd.OllamaSummarizer({"enabled": True, "timeout_seconds": 0.01})

    for _ in range(rd.OllamaSummarizer.MAX_CONSECUTIVE_FAILURES):
        assert summarizer.summarize("Title", "Some content") is None
        assert summarizer.enabled or _ == rd.OllamaSummarizer.MAX_CONSECUTIVE_FAILURES - 1

    assert summarizer.enabled is False
