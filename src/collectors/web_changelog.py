"""Lightweight HTML changelog and blog post collector."""

import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from src.collectors.base import BaseCollector, matches_keywords
from src.config_loader import SourceConfig
from src.models import RawItem

SKIP_PATH_FRAGMENTS = (
    "/tag/",
    "/category/",
    "/author/",
    "/page/",
    "/login",
    "/signup",
    "/pricing",
    "/contact",
)


class WebChangelogCollector(BaseCollector):
    """Extracts candidate articles/release notes from HTML blog or changelog pages."""

    def collect(
        self,
        source: SourceConfig,
        lookback_days: int,
        client: httpx.Client,
    ) -> list[RawItem]:
        del lookback_days  # Web pages often omit machine-readable dates; deduplicator filters repeats.
        response = client.get(source.url)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        base_host = urlparse(source.url).netloc
        seen_urls: set[str] = set()
        items: list[RawItem] = []

        # Prioritize links inside <article> or headings, falling back to all <a> tags.
        candidates = soup.select("article a[href], main a[href], h2 a[href], h3 a[href]")
        if not candidates:
            candidates = soup.find_all("a", href=True)

        for anchor in candidates:
            href = (anchor.get("href") or "").strip()
            if not href or href.startswith(("#", "mailto:", "javascript:")):
                continue

            full_url = urljoin(source.url, href)
            parsed = urlparse(full_url)
            if parsed.netloc != base_host:
                continue
            if full_url.rstrip("/") == source.url.rstrip("/"):
                continue
            if any(frag in parsed.path.lower() for frag in SKIP_PATH_FRAGMENTS):
                continue
            if full_url in seen_urls:
                continue

            title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True)).strip()
            if len(title) < 12 or len(title) > 220:
                continue

            parent_text = ""
            if anchor.parent:
                parent_text = re.sub(
                    r"\s+", " ", anchor.parent.get_text(" ", strip=True)
                ).strip()[:600]

            if not matches_keywords(f"{title} {parent_text}", source.keywords):
                continue

            seen_urls.add(full_url)
            items.append(
                RawItem(
                    title=title,
                    url=full_url,
                    source_name=source.name,
                    block_id=source.block,
                    published_at=None,
                    summary_raw=parent_text,
                    source_type=source.type,
                )
            )
            if len(items) >= 15:
                break

        return items
