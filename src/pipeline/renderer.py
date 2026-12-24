"""Jinja2 rendering for email HTML, static web HTML, and PR review Markdown."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from src.models import CollectionReport, NewsletterEdition


def _get_env(templates_dir: Path | str = "templates") -> Environment:
    return Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )


def render_email_html(
    edition: NewsletterEdition,
    templates_dir: Path | str = "templates",
) -> str:
    """Render the responsive email HTML with inline styles."""
    env = _get_env(templates_dir)
    template = env.get_template("email.html.j2")
    return template.render(edition=edition)


def render_web_edition_html(
    edition: NewsletterEdition,
    templates_dir: Path | str = "templates",
    editions_meta: list[dict[str, str]] | None = None,
    is_index: bool = False,
    api_base_url: str = "",
) -> str:
    """Render the standalone static web edition HTML."""
    env = _get_env(templates_dir)
    template = env.get_template("web_edition.html.j2")
    return template.render(
        edition=edition,
        editions_meta=editions_meta or [],
        is_index=is_index,
        api_base_url=api_base_url,
    )


def render_web_index_html(
    editions: list[dict[str, str]],
    title: str,
    subtitle: str,
    templates_dir: Path | str = "templates",
) -> str:
    """Render the archive index.html listing all generated editions."""
    env = _get_env(templates_dir)
    template = env.get_template("web_index.html.j2")
    return template.render(editions=editions, title=title, subtitle=subtitle)


def render_404_html(
    title: str,
    templates_dir: Path | str = "templates",
) -> str:
    """Render the custom 404.html page for GitHub Pages."""
    env = _get_env(templates_dir)
    template = env.get_template("404.html.j2")
    return template.render(title=title)


def render_pr_markdown(
    edition: NewsletterEdition,
    report: CollectionReport | None = None,
) -> str:
    """Render a clean Markdown preview for Pull Request review."""
    lines = [
        f"# {edition.title} — {edition.edition_date}",
        f"_{edition.subtitle}_",
        "",
    ]
    if edition.intro_note:
        lines.extend([f"> {edition.intro_note}", ""])

    for block in edition.blocks:
        badge = " ⭐ **SPOTLIGHT**" if block.featured else ""
        lines.append(f"## {block.title}{badge}")
        if block.description:
            lines.append(f"_{block.description}_")
        lines.append("")

        if not block.items:
            lines.append(f"*{block.empty_message}*")
            lines.append("")
            continue

        for item in block.items:
            tags = " ".join(f"`{t}`" for t in item.tags)
            lines.append(f"### [{item.title}]({item.url})")
            lines.append(f"**Source:** {item.source_name} | {tags}")
            lines.append(f"- {item.summary}")
            lines.append(f"- **Why it matters:** {item.why_it_matters}")
            lines.append("")

    if report is not None:
        lines.extend(
            [
                "---",
                "### Collection Report",
                f"- Sources succeeded: {report.succeeded_sources}/{report.total_sources}",
                f"- Raw items collected: {report.raw_items_count}",
                f"- After deduplication: {report.deduped_items_count}",
                f"- Selected for edition: {report.selected_items_count}",
                f"- LLM tokens: {report.total_tokens} (input: {report.input_tokens}, output: {report.output_tokens})",
            ]
        )
        if report.failed_sources:
            lines.append("- Failed sources:")
            for err in report.failed_sources:
                lines.append(f"  - `{err.source_name}`: {err.error}")

    return "\n".join(lines)
