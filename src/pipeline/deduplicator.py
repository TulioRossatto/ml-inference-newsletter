"""URL canonicalization, title-similarity deduplication, and sent-history state."""

import hashlib
import json
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from src.models import RawItem

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "source",
}


def canonicalize_url(url: str) -> str:
    """Normalize a URL by stripping tracking query params, fragments, and trailing slashes."""
    parsed = urlparse(url.strip())
    clean_query = urlencode(
        [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() not in TRACKING_PARAMS]
    )
    clean_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            clean_path,
            "",
            clean_query,
            "",
        )
    )


def url_hash(url: str) -> str:
    """Return a SHA-256 hex digest of the canonicalized URL."""
    return hashlib.sha256(canonicalize_url(url).encode("utf-8")).hexdigest()


class SentHistoryStore:
    """Persists hashes of already-published URLs to prevent cross-edition repeats."""

    def __init__(self, state_file: Path | str = "state/sent_history.json") -> None:
        self.path = Path(state_file)
        self._entries: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self._entries = {}
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self._entries = data.get("sent", {})

    def is_sent(self, url: str) -> bool:
        """Return True if this URL was already published in a previous edition."""
        return url_hash(url) in self._entries

    def mark_sent(self, urls: list[str], edition_date: str) -> None:
        """Record URLs as published and persist to disk."""
        now_iso = datetime.now(UTC).isoformat()
        for url in urls:
            key = url_hash(url)
            self._entries[key] = {
                "url": canonicalize_url(url),
                "edition_date": edition_date,
                "recorded_at": now_iso,
            }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"sent": self._entries}
        self.path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )


def _titles_similar(a: str, b: str, threshold: float = 0.85) -> bool:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio() >= threshold


def deduplicate_items(
    items: list[RawItem],
    history: SentHistoryStore,
) -> list[RawItem]:
    """Remove items already in sent history or duplicated within the current batch."""
    seen_hashes: set[str] = set()
    kept: list[RawItem] = []

    for item in items:
        if history.is_sent(item.url):
            continue
        item_hash = url_hash(item.url)
        if item_hash in seen_hashes:
            continue
        if any(_titles_similar(item.title, existing.title) for existing in kept):
            continue
        seen_hashes.add(item_hash)
        kept.append(item)

    return kept
