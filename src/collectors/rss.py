"""RSS and Atom feed collector."""

from calendar import timegm
from datetime import UTC, datetime

import feedparser
import httpx

from src.collectors.base import BaseCollector, clean_html, is_within_lookback, matches_keywords
from src.config_loader import SourceConfig
from src.models import RawItem


def _parse_entry_date(entry: dict) -> datetime | None:
    """Convert feedparser struct_time fields to a UTC datetime."""
    parsed_struct = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed_struct:
        return None
    try:
        return datetime.fromtimestamp(timegm(parsed_struct), tz=UTC)
    except (TypeError, ValueError, OverflowError):
        return None


class RssCollector(BaseCollector):
    """Collects articles from RSS/Atom feeds with keyword and date filtering."""

    def collect(
        self,
        source: SourceConfig,
        lookback_days: int,
        client: httpx.Client,
    ) -> list[RawItem]:
        response = client.get(source.url)
        response.raise_for_status()

        feed = feedparser.parse(response.text)
        items: list[RawItem] = []

        for entry in feed.entries:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue

            published_at = _parse_entry_date(entry)
            if not is_within_lookback(published_at, lookback_days):
                continue

            raw_body = entry.get("summary") or entry.get("description") or ""
            if not raw_body and entry.get("content"):
                raw_body = entry["content"][0].get("value", "")
            summary_clean = clean_html(raw_body)

            if not matches_keywords(f"{title} {summary_clean}", source.keywords):
                continue

            items.append(
                RawItem(
                    title=title,
                    url=link,
                    source_name=source.name,
                    block_id=source.block,
                    published_at=published_at,
                    summary_raw=summary_clean,
                    source_type=source.type,
                )
            )

        return items
