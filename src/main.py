"""CLI entrypoint for validating configs, generating editions, and publishing."""

import argparse
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.collectors import collect_all_sources
from src.config_loader import load_settings, load_theme
from src.delivery.email_sender import send_newsletter_email
from src.delivery.static_publisher import publish_static_edition
from src.delivery.subscriber_store import list_all_subscribers, load_subscribers
from src.models import NewsletterEdition
from src.pipeline.curator import curate_edition
from src.pipeline.deduplicator import SentHistoryStore, deduplicate_items
from src.pipeline.renderer import render_email_html

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("newsletter")


def _cmd_validate_config(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings)
    theme_name = args.theme or settings.active_theme
    theme = load_theme(theme_name)
    print(
        f"Config OK: theme='{theme.theme_id}' ({len(theme.blocks)} blocks, "
        f"{len(theme.sources)} sources), preview_mode={settings.preview_mode}, "
        f"language_mode={settings.language_mode}"
    )
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings)
    theme_name = args.theme or settings.active_theme
    theme = load_theme(theme_name)

    preview_mode = settings.preview_mode
    if args.preview is not None:
        preview_mode = args.preview

    language_mode = args.language or settings.language_mode

    logger.info(
        "Running theme='%s' | preview_mode=%s | language_mode=%s | dry_run=%s",
        theme.theme_id,
        preview_mode,
        language_mode,
        args.dry_run,
    )

    raw_items, report = collect_all_sources(
        sources=theme.sources,
        lookback_days=settings.lookback_days,
        timeout_seconds=settings.request_timeout_seconds,
    )

    history = SentHistoryStore(settings.state_file)
    deduped = deduplicate_items(raw_items, history)
    report.deduped_items_count = len(deduped)

    edition = curate_edition(
        theme=theme,
        items=deduped,
        language_mode=language_mode,
        max_items_per_block=settings.max_items_per_block,
        use_llm=not args.no_llm,
        report=report,
    )
    report.selected_items_count = len(edition.all_urls)

    artifacts = publish_static_edition(
        edition=edition,
        output_dir=settings.output_dir,
        report=report,
        api_base_url=settings.api_base_url,
    )

    logger.info(
        "Report: sources=%d/%d | raw=%d | deduped=%d | selected=%d | tokens=%d (in=%d, out=%d)",
        report.succeeded_sources,
        report.total_sources,
        report.raw_items_count,
        report.deduped_items_count,
        report.selected_items_count,
        report.total_tokens,
        report.input_tokens,
        report.output_tokens,
    )
    logger.info("Generated static files: %s", artifacts["web_html"])

    if args.dry_run:
        logger.info("Dry-run enabled: skipping email delivery and state update.")
        return 0

    if preview_mode:
        logger.info("Preview mode enabled: draft saved for review; email not sent yet.")
        return 0

    email_html = artifacts["email_html"].read_text(encoding="utf-8")
    subject = f"{edition.title} — {edition.edition_date}"
    subscribers = load_subscribers(source_mode=settings.subscriber_source)
    unsubscribe_base_url = settings.api_base_url or settings.portal_base_url
    send_newsletter_email(
        subject=subject,
        html_body=email_html,
        subscribers=subscribers,
        portal_base_url=unsubscribe_base_url,
    )
    history.mark_sent(edition.all_urls, edition.edition_date)
    logger.info("Edition published and recorded in %s.", settings.state_file)
    return 0


def _cmd_publish(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings)
    json_path = Path(args.edition_json)
    if not json_path.exists():
        raise FileNotFoundError(f"Edition JSON not found: {json_path}")

    edition = NewsletterEdition.model_validate_json(json_path.read_text(encoding="utf-8"))
    email_html = render_email_html(edition)
    subject = f"{edition.title} — {edition.edition_date}"

    if args.dry_run:
        logger.info("Dry-run publish: would send '%s' (%d items).", subject, len(edition.all_urls))
        return 0

    subscribers = load_subscribers(source_mode=settings.subscriber_source)
    unsubscribe_base_url = settings.api_base_url or settings.portal_base_url
    send_newsletter_email(
        subject=subject,
        html_body=email_html,
        subscribers=subscribers,
        portal_base_url=unsubscribe_base_url,
    )
    history = SentHistoryStore(settings.state_file)
    history.mark_sent(edition.all_urls, edition.edition_date)
    logger.info("Published approved edition '%s' and updated %s.", edition.edition_date, settings.state_file)
    return 0


def _cmd_list_subscribers(args: argparse.Namespace) -> int:
    rows = list_all_subscribers(collection_name=args.collection)
    print(f"Total subscribers: {len(rows)}")
    for row in rows:
        print(f"- {row['email']} | status={row['status']} | source={row['source']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Modular Weekly Newsletter CLI")
    parser.add_argument("--settings", default="config/settings.yaml", help="Path to settings.yaml")
    subparsers = parser.add_subparsers(dest="command", required=True)

    val_p = subparsers.add_parser("validate-config", help="Validate settings and theme YAML")
    val_p.add_argument("--theme", default=None, help="Theme name override")
    val_p.set_defaults(func=_cmd_validate_config)

    run_p = subparsers.add_parser("run", help="Collect, curate, render, and optionally send")
    run_p.add_argument("--theme", default=None, help="Theme name override")
    run_p.add_argument(
        "--preview",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Override preview_mode from settings.yaml",
    )
    run_p.add_argument(
        "--language",
        choices=["original", "pt-br"],
        default=None,
        help="Override language_mode from settings.yaml",
    )
    run_p.add_argument("--dry-run", action="store_true", help="Do not send email or update state")
    run_p.add_argument("--no-llm", action="store_true", help="Skip LLM curation (raw mode)")
    run_p.set_defaults(func=_cmd_run)

    pub_p = subparsers.add_parser("publish", help="Send an already-generated edition JSON")
    pub_p.add_argument("--edition-json", required=True, help="Path to output/editions/<date>.json")
    pub_p.add_argument("--dry-run", action="store_true", help="Validate without sending email")
    pub_p.set_defaults(func=_cmd_publish)

    sub_p = subparsers.add_parser(
        "list-subscribers", help="Decrypt and list subscribers from Firestore"
    )
    sub_p.add_argument("--collection", default="subscribers", help="Firestore collection name")
    sub_p.set_defaults(func=_cmd_list_subscribers)

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
