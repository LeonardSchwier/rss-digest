#!/usr/bin/env python3
"""Regenerate examples/sample-digest.html from fixed, fake sample data.

Used to produce the README screenshot without depending on live feed
content (which changes) or anyone's real subscriptions.

Usage: python3 examples/generate_sample_digest.py
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rss_digest as rd  # noqa: E402

NOW = datetime(2026, 8, 10, 9, 0, tzinfo=timezone.utc)
SINCE = NOW - timedelta(days=7)


def days_ago(n: int) -> datetime:
    return NOW - timedelta(days=n)


DIGEST = {
    "Tech": [
        {
            "title": "Why we moved our build system off the cloud",
            "link": "https://example.com/posts/build-system",
            "date": days_ago(1),
            "source": "Example Engineering Blog",
            "ai_summary": "A team explains why self-hosting CI cut both build "
                           "times and monthly costs in half.",
        },
        {
            "title": "A gentle introduction to structured concurrency",
            "link": "https://example.com/posts/structured-concurrency",
            "date": days_ago(2),
            "source": "Example Engineering Blog",
            "ai_summary": "Structured concurrency ties a task's lifetime to its "
                           "scope, making cancellation and error handling predictable.",
        },
        {
            "title": "Release notes: v2.4.0",
            "link": "https://example.com/releases/v2.4.0",
            "date": days_ago(4),
            "source": "Example Project",
            "ai_summary": None,
        },
    ],
    "Learning": [
        {
            "title": "The physics of why bicycles don't fall over",
            "link": "https://example.org/articles/bicycle-physics",
            "date": days_ago(3),
            "source": "Example Science Weekly",
            "ai_summary": "Bicycle stability turns out to depend more on rider "
                           "steering and geometry than on gyroscopic wheel effects.",
        },
        {
            "title": "A short history of the paper map",
            "link": "https://example.org/articles/paper-maps",
            "date": days_ago(6),
            "source": "Example History Notes",
            "ai_summary": None,
        },
    ],
    "Open Source": [
        {
            "title": "Maintainer roundtable: burnout and sustainable pace",
            "link": "https://example.net/posts/maintainer-roundtable",
            "date": days_ago(2),
            "source": "Example OSS Digest",
            "ai_summary": "Long-time maintainers share how they set boundaries "
                           "and share load without letting projects stall.",
        },
    ],
}


def main() -> None:
    styles = rd.build_category_styles(
        list(DIGEST.keys()),
        {
            "Tech": {"color": "#2563EB", "emoji": "💻"},
            "Learning": {"color": "#D97706", "emoji": "📚"},
            "Open Source": {"color": "#059669", "emoji": "🚀"},
        },
    )
    html = rd.render_html(DIGEST, styles, SINCE)
    out = Path(__file__).resolve().parent / "sample-digest.html"
    out.write_text(html, encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
