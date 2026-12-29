"""Static HTML archive publisher (output/editions/ and output/index.html)."""

import json
import logging
import shutil
from pathlib import Path

from src.models import CollectionReport, NewsletterEdition
from src.pipeline.renderer import (
    render_404_html,
    render_email_html,
    render_pr_markdown,
    render_web_edition_html,
)

logger = logging.getLogger(__name__)


def publish_static_edition(
    edition: NewsletterEdition,
    output_dir: Path | str = "output",
    templates_dir: Path | str = "templates",
    report: CollectionReport | None = None,
    api_base_url: str = "",
) -> dict[str, Path]:
    """Write static web HTML, email HTML, JSON snapshot, PR markdown, and update index.html."""
    out_root = Path(output_dir)
    editions_dir = out_root / "editions"
    editions_dir.mkdir(parents=True, exist_ok=True)

    stem = edition.edition_date
    web_path = editions_dir / f"{stem}.html"
    email_path = editions_dir / f"{stem}.email.html"
    json_path = editions_dir / f"{stem}.json"
    md_path = editions_dir / f"{stem}.md"

    edition_files = sorted(
        [
            p
            for p in list(editions_dir.glob("*.html")) + [web_path]
            if not p.name.endswith(".email.html")
        ],
        key=lambda p: p.stem,
        reverse=True,
    )
    seen_dates: set[str] = set()
    editions_meta: list[dict[str, str]] = []
    for p in edition_files:
        if p.stem not in seen_dates:
            seen_dates.add(p.stem)
            editions_meta.append({"date": p.stem, "filename": p.name})

    web_path.write_text(
        render_web_edition_html(
            edition,
            templates_dir=templates_dir,
            editions_meta=editions_meta,
            is_index=False,
            api_base_url=api_base_url,
        ),
        encoding="utf-8",
    )
    email_path.write_text(
        render_email_html(edition, templates_dir=templates_dir),
        encoding="utf-8",
    )
    json_path.write_text(
        edition.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    archive_path = editions_dir / "archive.json"
    archive_items: list[dict] = []
    json_files = sorted(
        [p for p in editions_dir.glob("*.json") if p.name != "archive.json"],
        key=lambda p: p.stem,
        reverse=True,
    )
    loaded_editions: list[tuple[Path, NewsletterEdition]] = []
    for jf in json_files:
        try:
            ed = NewsletterEdition.model_validate_json(jf.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Skipping invalid edition JSON %s: %s", jf, exc)
            continue
        loaded_editions.append((jf, ed))
        for block in ed.blocks:
            block_tag = (
                "Core Stack"
                if block.featured
                else ("Open-Source" if block.id == "opensource" else "Ecossistema")
            )
            for item in block.items:
                archive_items.append(
                    {
                        "edition_date": ed.edition_date,
                        "block_id": block.id,
                        "block_tag": block_tag,
                        "title": item.title,
                        "url": item.url,
                        "source_name": item.source_name,
                        "summary": item.summary,
                        "why_it_matters": item.why_it_matters,
                        "tags": item.tags,
                    }
                )
    archive_path.write_text(
        json.dumps({"items": archive_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # Re-render all past edition HTML pages so every page shares the latest template & full edition list.
    for jf, past_ed in loaded_editions:
        if jf.stem == stem:
            continue
        (editions_dir / f"{jf.stem}.html").write_text(
            render_web_edition_html(
                past_ed,
                templates_dir=templates_dir,
                editions_meta=editions_meta,
                is_index=False,
                api_base_url=api_base_url,
            ),
            encoding="utf-8",
        )
    md_path.write_text(
        render_pr_markdown(edition, report=report) + "\n",
        encoding="utf-8",
    )

    index_path = out_root / "index.html"
    index_path.write_text(
        render_web_edition_html(
            edition,
            templates_dir=templates_dir,
            editions_meta=editions_meta,
            is_index=True,
            api_base_url=api_base_url,
        ),
        encoding="utf-8",
    )

    cname_path = out_root / "CNAME"
    if not cname_path.exists():
        cname_path.write_text("ml.otuliao.com.br\n", encoding="utf-8")

    not_found_path = out_root / "404.html"
    not_found_path.write_text(
        render_404_html(title=edition.title, templates_dir=templates_dir),
        encoding="utf-8",
    )

    assets_src = Path(templates_dir) / "assets"
    if assets_src.is_dir():
        assets_dst = out_root / "assets"
        shutil.copytree(assets_src, assets_dst, dirs_exist_ok=True)

    return {
        "web_html": web_path,
        "email_html": email_path,
        "json": json_path,
        "archive_json": archive_path,
        "markdown": md_path,
        "index_html": index_path,
        "not_found_html": not_found_path,
    }
