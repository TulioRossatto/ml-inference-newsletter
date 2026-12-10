"""Email delivery via Resend API or standard SMTP."""

import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import httpx

logger = logging.getLogger(__name__)


def _parse_recipients(raw: str) -> list[str]:
    return [addr.strip() for addr in raw.split(",") if addr.strip()]


def send_via_resend(
    subject: str,
    html_body: str,
    from_addr: str,
    to_addrs: list[str],
    api_key: str,
) -> None:
    """Send an HTML email using the Resend REST API."""
    response = httpx.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "from": from_addr,
            "to": to_addrs,
            "subject": subject,
            "html": html_body,
        },
        timeout=30,
    )
    if not response.is_success:
        logger.error("Resend API error %d: %s", response.status_code, response.text)
    response.raise_for_status()
    logger.info("Email sent via Resend to %d recipient(s).", len(to_addrs))


def send_via_smtp(
    subject: str,
    html_body: str,
    from_addr: str,
    to_addrs: list[str],
) -> None:
    """Send an HTML email using SMTP with STARTTLS."""
    host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()

    if not user or not password:
        raise ValueError("SMTP_USER and SMTP_PASSWORD must be set for SMTP delivery.")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = ", ".join(to_addrs)
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP(host, port, timeout=30) as server:
        server.starttls()
        server.login(user, password)
        server.sendmail(from_addr, to_addrs, msg.as_string())

    logger.info("Email sent via SMTP (%s) to %d recipient(s).", host, len(to_addrs))


def send_newsletter_email(subject: str, html_body: str) -> None:
    """Dispatch the newsletter email using the configured EMAIL_PROVIDER."""
    provider = os.getenv("EMAIL_PROVIDER", "resend").lower().strip()
    from_addr = os.getenv("EMAIL_FROM", "").strip()
    to_raw = (
        os.getenv("NEWSLETTER_TO_EMAILS") or os.getenv("NEWSLETTER_TO_EMAIL") or ""
    ).strip()
    to_addrs = _parse_recipients(to_raw)

    if not from_addr:
        raise ValueError("EMAIL_FROM environment variable is required.")
    if not to_addrs:
        raise ValueError("NEWSLETTER_TO_EMAILS environment variable is required.")

    if provider == "resend":
        api_key = os.getenv("RESEND_API_KEY", "").strip()
        if not api_key:
            raise ValueError("RESEND_API_KEY is required when EMAIL_PROVIDER=resend.")
        send_via_resend(subject, html_body, from_addr, to_addrs, api_key)
    elif provider == "smtp":
        send_via_smtp(subject, html_body, from_addr, to_addrs)
    else:
        raise ValueError(f"Unsupported EMAIL_PROVIDER: {provider}")
