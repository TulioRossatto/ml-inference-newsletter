"""Base collector interface and shared parsing utilities."""

import re
from abc import ABC, abstractmethod
from datetime import UTC, datetime, timedelta

import httpx
from bs4 import BeautifulSoup

from src.config_loader import SourceConfig
from src.models import RawItem

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; MLInferenceNewsletterBot/0.1; "
        "+https://github.com/TulioRossatto/ml-inference-newsletter)"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def clean_html(raw_html: str, max_chars: int = 1200) -> str:
    """Strip HTML tags and collapse whitespace to keep LLM prompts compact."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def matches_keywords(text: str, keywords: list[str]) -> bool:
    """Return True if keywords is empty or any keyword appears case-insensitively."""
    if not keywords:
        return True
    lowered = text.lower()
    return any(kw.lower() in lowered for kw in keywords)


def is_within_lookback(published_at: datetime | None, lookback_days: int) -> bool:
    """Check whether a timestamp falls within the lookback window.

    Items without a parseable timestamp are kept so changelogs without explicit
    dates are not silently dropped; deduplication handles repeats across weeks.
    """
    if published_at is None:
        return True
    now = datetime.now(UTC)
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=UTC)
    return published_at >= (now - timedelta(days=lookback_days))


def create_http_client(timeout_seconds: int = 15) -> httpx.Client:
    """Create a configured httpx Client with redirects and timeouts."""
    return httpx.Client(
        timeout=httpx.Timeout(timeout_seconds),
        headers=DEFAULT_HEADERS,
        follow_redirects=True,
    )


class BaseCollector(ABC):
    """Abstract collector for a single SourceConfig."""

    @abstractmethod
    def collect(
        self,
        source: SourceConfig,
        lookback_days: int,
        client: httpx.Client,
    ) -> list[RawItem]:
        """Fetch and normalize items from the configured source."""
