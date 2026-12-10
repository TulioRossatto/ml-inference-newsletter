"""GitHub Releases collector using the GitHub REST API."""

import os
from datetime import datetime
from urllib.parse import urlparse

import httpx

from src.collectors.base import BaseCollector, clean_html, is_within_lookback, matches_keywords
from src.config_loader import SourceConfig
from src.models import RawItem


def _extract_owner_repo(repo_url: str) -> str:
    """Extract 'owner/repo' from a GitHub repository URL."""
    parsed = urlparse(repo_url.rstrip("/"))
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise ValueError(f"Invalid GitHub repository URL: {repo_url}")
    return f"{parts[0]}/{parts[1]}"


class GitHubReleasesCollector(BaseCollector):
    """Fetches recent non-draft releases from a GitHub repository."""

    def collect(
        self,
        source: SourceConfig,
        lookback_days: int,
        client: httpx.Client,
    ) -> list[RawItem]:
        owner_repo = _extract_owner_repo(source.url)
        api_url = f"https://api.github.com/repos/{owner_repo}/releases?per_page=10"

        headers = {"Accept": "application/vnd.github+json"}
        token = os.getenv("GITHUB_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        response = client.get(api_url, headers=headers)
        response.raise_for_status()

        releases = response.json()
        items: list[RawItem] = []

        for rel in releases:
            if rel.get("draft"):
                continue

            pub_str = rel.get("published_at") or rel.get("created_at")
            published_at = datetime.fromisoformat(pub_str) if pub_str else None
            if not is_within_lookback(published_at, lookback_days):
                continue

            tag = rel.get("tag_name") or ""
            rel_name = (rel.get("name") or tag).strip()
            title = f"{source.name}: {rel_name}" if rel_name else source.name
            html_url = rel.get("html_url") or source.url
            body = clean_html(rel.get("body") or "")

            if not matches_keywords(f"{title} {body}", source.keywords):
                continue

            items.append(
                RawItem(
                    title=title,
                    url=html_url,
                    source_name=source.name,
                    block_id=source.block,
                    published_at=published_at,
                    summary_raw=body,
                    source_type=source.type,
                )
            )

        return items
