"""Static HTML archive publisher (output/editions/ and output/index.html)."""

from pathlib import Path

from src.models import CollectionReport, NewsletterEdition
from src.pipeline.renderer import (
    render_email_html,
    render_pr_markdown,
    render_web_edition_html,
    render_web_index_html,
)


def publish_static_edition(
    edition: NewsletterEdition,
    output_dir: Path | str = "output",
    templates_dir: Path | str = "templates",
    report: CollectionReport | None = None,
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

    web_path.write_text(
        render_web_edition_html(edition, templates_dir=templates_dir),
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
    md_path.write_text(
        render_pr_markdown(edition, report=report) + "\n",
        encoding="utf-8",
    )

    edition_files = sorted(
        [p for p in editions_dir.glob("*.html") if not p.name.endswith(".email.html")],
        key=lambda p: p.stem,
        reverse=True,
    )
    editions_meta = [{"date": p.stem, "filename": p.name} for p in edition_files]
    index_path = out_root / "index.html"
    index_path.write_text(
        render_web_index_html(
            editions=editions_meta,
            title=edition.title,
            subtitle=edition.subtitle,
            templates_dir=templates_dir,
        ),
        encoding="utf-8",
    )

    return {
        "web_html": web_path,
        "email_html": email_path,
        "json": json_path,
        "markdown": md_path,
        "index_html": index_path,
    }
