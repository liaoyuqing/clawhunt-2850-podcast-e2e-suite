"""RSS 2.0 + iTunes feed rendering for published episodes."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape, quoteattr


def _fmt_date(value) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return format_datetime(value, usegmt=True)


def build_rss(program, items: list, base_url: str, self_path: str) -> str:
    channel_link = f"{base_url}/podcasts/{program.slug}"
    feed_url = f"{base_url}{self_path}"
    last_build = max((item.published_at for item in items), default=datetime.now(timezone.utc))
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">',
        "<channel>",
        f"<title>{escape(program.title)}</title>",
        f"<link>{escape(channel_link)}</link>",
        f"<description>{escape(program.description)}</description>",
        f"<language>{escape(program.language)}</language>",
        f"<itunes:author>{escape(program.author)}</itunes:author>",
        f'<atom:link xmlns:atom="http://www.w3.org/2005/Atom" href={quoteattr(feed_url)} rel="self" type="application/rss+xml"/>',
        f"<lastBuildDate>{_fmt_date(last_build)}</lastBuildDate>",
    ]
    for item in items:
        parts.extend(
            [
                "<item>",
                f"<title>{escape(item.title)}</title>",
                f"<description>{escape(item.description)}</description>",
                f'<guid isPermaLink="false">{escape(item.guid)}</guid>',
                f"<pubDate>{_fmt_date(item.published_at)}</pubDate>",
                f'<enclosure url={quoteattr(item.enclosure_url)} length="{item.enclosure_length}" type={quoteattr(item.enclosure_type)}/>',
                f"<itunes:author>{escape(program.author)}</itunes:author>",
                "</item>",
            ]
        )
    parts.extend(["</channel>", "</rss>"])
    return "\n".join(parts) + "\n"
