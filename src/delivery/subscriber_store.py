"""Subscriber loading from environment variables or Google Cloud Firestore."""

import logging
import os
from dataclasses import dataclass

from cryptography.fernet import Fernet

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Subscriber:
    """Active newsletter recipient."""

    email: str
    unsubscribe_token: str = ""


def _get_fernet() -> Fernet | None:
    key = os.getenv("EMAIL_ENCRYPTION_KEY", "").strip()
    if not key:
        return None
    return Fernet(key.encode("utf-8"))


def _decrypt_email(data: dict, fernet: Fernet | None) -> str:
    enc = (data.get("email_enc") or "").strip()
    if enc:
        if fernet is None:
            raise RuntimeError(
                "EMAIL_ENCRYPTION_KEY is required to decrypt Firestore subscriber emails."
            )
        return fernet.decrypt(enc.encode("utf-8")).decode("utf-8").strip()
    return (data.get("email") or "").strip()


def load_subscribers(
    source_mode: str = "env",
    collection_name: str = "subscribers",
) -> list[Subscriber]:
    """Load active subscribers from 'env' (default) or 'firestore'."""
    mode = (os.getenv("SUBSCRIBER_SOURCE") or source_mode).strip().lower()

    if mode == "env":
        raw = (
            os.getenv("NEWSLETTER_TO_EMAILS") or os.getenv("NEWSLETTER_TO_EMAIL") or ""
        ).strip()
        return [Subscriber(email=addr.strip()) for addr in raw.split(",") if addr.strip()]

    if mode == "firestore":
        from google.cloud import firestore

        fernet = _get_fernet()
        client = firestore.Client()
        docs = client.collection(collection_name).where("status", "==", "active").stream()
        subscribers: list[Subscriber] = []
        for doc in docs:
            data = doc.to_dict() or {}
            email = _decrypt_email(data, fernet)
            if email:
                subscribers.append(
                    Subscriber(
                        email=email,
                        unsubscribe_token=(data.get("unsubscribe_token") or "").strip(),
                    )
                )
        logger.info("Loaded %d active subscriber(s) from Firestore.", len(subscribers))
        return subscribers

    raise ValueError(f"Unsupported subscriber_source: {mode}")


def list_all_subscribers(collection_name: str = "subscribers") -> list[dict[str, str]]:
    """Return decrypted subscriber metadata for local CLI inspection."""
    from google.cloud import firestore

    fernet = _get_fernet()
    client = firestore.Client()
    docs = client.collection(collection_name).stream()
    rows: list[dict[str, str]] = []
    for doc in docs:
        data = doc.to_dict() or {}
        rows.append(
            {
                "email": _decrypt_email(data, fernet),
                "status": str(data.get("status") or ""),
                "source": str(data.get("source") or ""),
                "created_at": str(data.get("created_at") or ""),
            }
        )
    return rows
