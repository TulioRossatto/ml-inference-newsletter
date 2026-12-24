"""Unit tests for configuration, collectors, deduplication, curation, and rendering."""

from datetime import UTC, datetime
from pathlib import Path

import httpx

from src.collectors.github_releases import GitHubReleasesCollector
from src.collectors.rss import RssCollector
from src.collectors.web_changelog import WebChangelogCollector
from src.config_loader import SourceConfig, ThemeConfig, load_settings, load_theme
from src.delivery.static_publisher import publish_static_edition
from src.models import RawItem
from src.pipeline.curator import curate_edition
from src.pipeline.deduplicator import SentHistoryStore, canonicalize_url, deduplicate_items


def test_default_settings_and_theme_validate() -> None:
    settings = load_settings("config/settings.yaml")
    assert settings.active_theme == "ml-inference"
    assert settings.preview_mode is False
    assert settings.language_mode == "pt-br"

    theme = load_theme(settings.active_theme)
    assert theme.blocks[0].id == "core_stack"
    assert theme.blocks[0].featured is True
    assert len(theme.sources) > 0


def test_template_theme_validates() -> None:
    theme = load_theme("_template")
    assert isinstance(theme, ThemeConfig)
    assert len(theme.blocks) >= 1


def test_canonicalize_url_strips_tracking_and_fragment() -> None:
    url = "https://Example.COM/blog/post/?utm_source=x&id=42&ref=hn#top"
    assert canonicalize_url(url) == "https://example.com/blog/post?id=42"


def test_deduplicate_items_filters_history_and_similar_titles(tmp_path: Path) -> None:
    history = SentHistoryStore(tmp_path / "sent_history.json")
    history.mark_sent(["https://aws.amazon.com/post-1?utm_source=rss"], "2026-12-01")

    items = [
        RawItem(
            title="Already sent item",
            url="https://aws.amazon.com/post-1/",
            source_name="AWS",
            block_id="core_stack",
        ),
        RawItem(
            title="SageMaker adds faster vLLM container support",
            url="https://aws.amazon.com/post-2",
            source_name="AWS",
            block_id="core_stack",
        ),
        RawItem(
            title="SageMaker adds faster vLLM container support!",
            url="https://other-mirror.com/post-2",
            source_name="Mirror",
            block_id="core_stack",
        ),
    ]
    result = deduplicate_items(items, history)
    assert len(result) == 1
    assert result[0].url == "https://aws.amazon.com/post-2"


def test_rss_collector_parses_and_filters() -> None:
    now_rfc = datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S GMT")
    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>AWS</title>
      <item>
        <title>Amazon SageMaker launches FP8 inference optimization</title>
        <link>https://aws.amazon.com/sagemaker-fp8</link>
        <pubDate>{now_rfc}</pubDate>
        <description><![CDATA[<p>Lower latency for LLMs.</p>]]></description>
      </item>
      <item>
        <title>Unrelated marketing event</title>
        <link>https://aws.amazon.com/event</link>
        <pubDate>{now_rfc}</pubDate>
        <description>Join our webinar.</description>
      </item>
    </channel></rss>"""

    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=rss_xml))
    source = SourceConfig(
        name="AWS Test",
        block="core_stack",
        type="rss",
        url="https://aws.amazon.com/feed.xml",
        keywords=["sagemaker", "inference"],
    )
    with httpx.Client(transport=transport) as client:
        items = RssCollector().collect(source, lookback_days=7, client=client)

    assert len(items) == 1
    assert "FP8" in items[0].title
    assert items[0].summary_raw == "Lower latency for LLMs."


def test_github_releases_collector() -> None:
    now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    payload = [
        {
            "draft": False,
            "tag_name": "v0.7.0",
            "name": "v0.7.0 - Speculative Decoding",
            "html_url": "https://github.com/vllm-project/vllm/releases/tag/v0.7.0",
            "published_at": now_iso,
            "body": "Major throughput boost for Llama models.",
        }
    ]
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    source = SourceConfig(
        name="vLLM",
        block="opensource",
        type="github_releases",
        url="https://github.com/vllm-project/vllm",
        keywords=[],
    )
    with httpx.Client(transport=transport) as client:
        items = GitHubReleasesCollector().collect(source, lookback_days=7, client=client)

    assert len(items) == 1
    assert "v0.7.0" in items[0].title


def test_web_changelog_collector() -> None:
    html = """
    <html><body><main>
      <article><a href="/blog/faster-cold-starts">Cutting GPU Cold Starts by 40%</a></article>
      <article><a href="/tag/engineering">Engineering Tag</a></article>
    </main></body></html>
    """
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=html))
    source = SourceConfig(
        name="Baseten",
        block="benchmark",
        type="web_changelog",
        url="https://www.baseten.co/blog/",
        keywords=["cold start", "gpu"],
    )
    with httpx.Client(transport=transport) as client:
        items = WebChangelogCollector().collect(source, lookback_days=7, client=client)

    assert len(items) == 1
    assert items[0].url == "https://www.baseten.co/blog/faster-cold-starts"


def test_fallback_curation_and_static_publish(tmp_path: Path) -> None:
    theme = load_theme("ml-inference")
    raw_items = [
        RawItem(
            title="Databricks Model Serving adds Speculative Decoding",
            url="https://databricks.com/blog/speculative",
            source_name="Databricks Blog",
            block_id="core_stack",
            summary_raw="Faster token generation on Mosaic AI.",
        )
    ]
    edition = curate_edition(
        theme=theme,
        items=raw_items,
        language_mode="pt-br",
        use_llm=False,
        edition_date="2026-12-10",
    )
    paths = publish_static_edition(edition, output_dir=tmp_path / "output")
    assert paths["web_html"].exists()
    assert paths["email_html"].exists()
    assert paths["json"].exists()
    assert paths["archive_json"].exists()
    assert paths["markdown"].exists()
    assert paths["index_html"].exists()
    assert "Databricks Model Serving" in paths["archive_json"].read_text(encoding="utf-8")
    email_html = paths["email_html"].read_text(encoding="utf-8")
    assert "Databricks Model Serving" in email_html
    assert "Machine Learning em Foco" in email_html
    assert "ML EM FOCO" in email_html
    assert "Nesta edição" in email_html
    assert "OTuliaO" in email_html
