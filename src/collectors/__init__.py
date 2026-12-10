"""Collector registry and resilient multi-source runner."""

import logging

from src.collectors.base import BaseCollector, create_http_client
from src.collectors.github_releases import GitHubReleasesCollector
from src.collectors.rss import RssCollector
from src.collectors.web_changelog import WebChangelogCollector
from src.config_loader import SourceConfig
from src.models import CollectionReport, RawItem, SourceError

logger = logging.getLogger(__name__)

COLLECTORS: dict[str, BaseCollector] = {
    "rss": RssCollector(),
    "github_releases": GitHubReleasesCollector(),
    "web_changelog": WebChangelogCollector(),
}


def collect_all_sources(
    sources: list[SourceConfig],
    lookback_days: int = 7,
    timeout_seconds: int = 15,
) -> tuple[list[RawItem], CollectionReport]:
    """Run all enabled collectors, isolating failures per source."""
    enabled = [s for s in sources if s.enabled]
    report = CollectionReport(total_sources=len(enabled))
    collected: list[RawItem] = []

    with create_http_client(timeout_seconds=timeout_seconds) as client:
        for source in enabled:
            collector = COLLECTORS.get(source.type)
            if collector is None:
                report.failed_sources.append(
                    SourceError(
                        source_name=source.name,
                        url=source.url,
                        error=f"Unsupported collector type: {source.type}",
                    )
                )
                continue

            try:
                items = collector.collect(source, lookback_days, client)
                collected.extend(items)
                report.succeeded_sources += 1
                logger.info("Collected %d items from %s", len(items), source.name)
            except Exception as exc:  # noqa: BLE001 - isolate per-source failures
                logger.warning("Failed to collect from %s: %s", source.name, exc)
                report.failed_sources.append(
                    SourceError(
                        source_name=source.name,
                        url=source.url,
                        error=str(exc),
                    )
                )

    report.raw_items_count = len(collected)
    return collected, report
