"""Unit tests for the subscriber FastAPI endpoints and Firestore/env subscriber store."""

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import create_app
from src.delivery.email_sender import _inject_unsubscribe
from src.delivery.subscriber_store import load_subscribers


class InMemorySubscriberRepo:
    """In-memory stub for testing FastAPI endpoints without Firestore."""

    def __init__(self) -> None:
        self.records: dict[str, dict[str, str]] = {}

    def upsert_subscriber(self, email: str) -> str:
        norm = email.strip().lower()
        existing = self.records.get(norm)
        if existing:
            if existing["status"] == "active":
                return "exists"
            existing["status"] = "active"
            return "reactivated"
        self.records[norm] = {
            "email": norm,
            "status": "active",
            "unsubscribe_token": f"tok-{len(self.records) + 1}-abcdefgh",
        }
        return "created"

    def unsubscribe_by_token(self, token: str) -> bool:
        for rec in self.records.values():
            if rec["unsubscribe_token"] == token:
                rec["status"] = "unsubscribed"
                return True
        return False


def test_subscribe_and_unsubscribe_flow() -> None:
    repo = InMemorySubscriberRepo()
    client = TestClient(create_app(repo=repo))

    assert client.get("/api/health").json() == {"status": "ok"}

    # New subscription
    res = client.post("/api/subscribe", json={"email": "Tulio@Example.com", "website": ""})
    assert res.status_code == 200
    assert res.json()["status"] == "created"

    # Duplicate subscription
    dup = client.post("/api/subscribe", json={"email": "tulio@example.com", "website": ""})
    assert dup.status_code == 200
    assert dup.json()["status"] == "exists"

    # Invalid email
    bad = client.post("/api/subscribe", json={"email": "not-an-email", "website": ""})
    assert bad.status_code == 422

    # Honeypot bot silently ignored
    bot = client.post("/api/subscribe", json={"email": "bot@spam.com", "website": "http://spam"})
    assert bot.status_code == 200
    assert "bot@spam.com" not in repo.records

    # Unsubscribe
    token = repo.records["tulio@example.com"]["unsubscribe_token"]
    unsub = client.get(f"/api/unsubscribe?token={token}")
    assert unsub.status_code == 200
    assert "Inscrição cancelada" in unsub.text
    assert repo.records["tulio@example.com"]["status"] == "unsubscribed"


def test_env_subscriber_store_and_unsubscribe_injection(monkeypatch) -> None:
    monkeypatch.setenv("NEWSLETTER_TO_EMAILS", "a@example.com, b@example.com")
    monkeypatch.delenv("SUBSCRIBER_SOURCE", raising=False)

    subs = load_subscribers(source_mode="env")
    assert [s.email for s in subs] == ["a@example.com", "b@example.com"]

    html = "<p>Footer<!--UNSUBSCRIBE_LINK--></p>"
    rendered = _inject_unsubscribe(html, "tok123", "https://ml.otuliao.com.br")
    assert "https://ml.otuliao.com.br/api/unsubscribe?token=tok123" in rendered
    assert "Cancelar inscrição" in rendered


def test_web_templates_include_subscribe_form() -> None:
    index_tpl = Path("templates/web_index.html.j2").read_text(encoding="utf-8")
    edition_tpl = Path("templates/web_edition.html.j2").read_text(encoding="utf-8")
    assert "/api/subscribe" in index_tpl
    assert "/api/subscribe" in edition_tpl
    assert "portal-search-input" in edition_tpl


def test_fernet_email_encryption_roundtrip(monkeypatch) -> None:
    from cryptography.fernet import Fernet

    from src.delivery.subscriber_store import _decrypt_email, _get_fernet

    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("EMAIL_ENCRYPTION_KEY", key)
    fernet = _get_fernet()
    assert fernet is not None

    encrypted = fernet.encrypt(b"cliente@empresa.com").decode("utf-8")
    assert "cliente@empresa.com" not in encrypted
    assert _decrypt_email({"email_enc": encrypted}, fernet) == "cliente@empresa.com"
