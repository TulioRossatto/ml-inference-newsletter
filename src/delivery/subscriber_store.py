"""Subscriber loading from environment variables or Google Cloud Firestore."""

import logging
import os
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Subscriber:
    """Active newsletter recipient."""

    email: str
    unsubscribe_token: str = ""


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

        client = firestore.Client()
        docs = client.collection(collection_name).where("status", "==", "active").stream()
        subscribers: list[Subscriber] = []
        for doc in docs:
            data = doc.to_dict() or {}
            email = (data.get("email") or "").strip()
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
