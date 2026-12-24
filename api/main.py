"""Lightweight FastAPI service for newsletter subscription and unsubscription."""

import hashlib
import html
import os
import re
import uuid
from datetime import UTC, datetime
from typing import Protocol

from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class SubscribeRequest(BaseModel):
    """Payload accepted by POST /api/subscribe."""

    email: str = Field(..., min_length=5, max_length=254)
    website: str = Field(default="", max_length=200)  # Honeypot anti-bot field


class SubscribeResponse(BaseModel):
    """Response returned after successful subscription."""

    status: str
    message: str


class SubscriberRepository(Protocol):
    """Persistence contract for subscribers."""

    def upsert_subscriber(self, email: str) -> str:
        """Activate or create a subscriber and return status ('created' | 'reactivated' | 'exists')."""

    def unsubscribe_by_token(self, token: str) -> bool:
        """Mark subscriber as unsubscribed by token. Returns True if found."""


class FirestoreSubscriberRepository:
    """Google Cloud Firestore implementation of SubscriberRepository."""

    def __init__(self, collection_name: str = "subscribers") -> None:
        from google.cloud import firestore

        key = os.getenv("EMAIL_ENCRYPTION_KEY", "").strip()
        if not key:
            raise RuntimeError("EMAIL_ENCRYPTION_KEY must be set to encrypt subscriber emails.")
        self._fernet = Fernet(key.encode("utf-8"))
        self._firestore_mod = firestore
        self._client = firestore.Client()
        self._collection = self._client.collection(collection_name)

    def _encrypt_email(self, email_norm: str) -> str:
        return self._fernet.encrypt(email_norm.encode("utf-8")).decode("utf-8")

    @staticmethod
    def _doc_id(email_norm: str) -> str:
        return hashlib.sha256(email_norm.encode("utf-8")).hexdigest()

    def upsert_subscriber(self, email: str) -> str:
        email_norm = email.strip().lower()
        doc_ref = self._collection.document(self._doc_id(email_norm))
        snap = doc_ref.get()
        now = datetime.now(UTC)

        if snap.exists:
            data = snap.to_dict() or {}
            if data.get("status") == "active":
                return "exists"
            doc_ref.update(
                {
                    "email_enc": self._encrypt_email(email_norm),
                    "email": self._firestore_mod.DELETE_FIELD,
                    "status": "active",
                    "updated_at": now,
                    "unsubscribe_token": data.get("unsubscribe_token") or uuid.uuid4().hex,
                }
            )
            return "reactivated"

        doc_ref.set(
            {
                "email_enc": self._encrypt_email(email_norm),
                "status": "active",
                "unsubscribe_token": uuid.uuid4().hex,
                "created_at": now,
                "updated_at": now,
                "source": "web",
            }
        )
        return "created"

    def unsubscribe_by_token(self, token: str) -> bool:
        docs = list(
            self._collection.where("unsubscribe_token", "==", token).limit(1).stream()
        )
        if not docs:
            return False
        docs[0].reference.update(
            {
                "status": "unsubscribed",
                "updated_at": datetime.now(UTC),
            }
        )
        return True


def create_app(repo: SubscriberRepository | None = None) -> FastAPI:
    """Create the FastAPI application with an optional injected repository."""
    app = FastAPI(title="Machine Learning em Foco API", version="0.1.0")
    allowed_origins = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "https://ml.otuliao.com.br,http://ml.otuliao.com.br,https://tuliorossatto.github.io",
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    collection_name = os.getenv("FIRESTORE_COLLECTION", "subscribers")
    store: SubscriberRepository | None = repo

    def get_repo() -> SubscriberRepository:
        nonlocal store
        if store is None:
            store = FirestoreSubscriberRepository(collection_name=collection_name)
        return store

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/subscribe", response_model=SubscribeResponse)
    def subscribe(payload: SubscribeRequest) -> SubscribeResponse:
        if payload.website.strip():
            # Silently accept honeypot submissions to avoid tipping off bots.
            return SubscribeResponse(
                status="ok",
                message="Inscrição confirmada! Você receberá a próxima edição (Seg, Qua ou Sex).",
            )

        email_norm = payload.email.strip().lower()
        if not EMAIL_REGEX.match(email_norm):
            raise HTTPException(status_code=422, detail="Informe um endereço de e-mail válido.")

        outcome = get_repo().upsert_subscriber(email_norm)
        if outcome == "exists":
            return SubscribeResponse(
                status="exists",
                message="Este e-mail já está inscrito na Machine Learning em Foco.",
            )
        return SubscribeResponse(
            status=outcome,
            message="Inscrição confirmada! Você receberá a próxima edição (Seg, Qua ou Sex).",
        )

    @app.get("/api/unsubscribe", response_class=HTMLResponse)
    def unsubscribe(token: str = Query(..., min_length=8, max_length=128)) -> HTMLResponse:
        removed = get_repo().unsubscribe_by_token(token.strip())
        if not removed:
            body = (
                "<h1>Link inválido ou expirado</h1>"
                "<p>Não encontramos uma assinatura ativa para este token.</p>"
            )
            return HTMLResponse(_render_status_page("Descadastro", body), status_code=404)

        safe_home = html.escape(os.getenv("PORTAL_BASE_URL", "https://ml.otuliao.com.br"))
        body = (
            "<h1>Inscrição cancelada</h1>"
            "<p>Seu e-mail foi removido da lista da <strong>Machine Learning em Foco</strong>.</p>"
            f'<p><a href="{safe_home}">Voltar para o portal</a></p>'
        )
        return HTMLResponse(_render_status_page("Inscrição cancelada", body), status_code=200)

    return app


def _render_status_page(title: str, inner_html: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} — Machine Learning em Foco</title>
  <style>
    body {{
      margin: 0; background: #f1f5f9; color: #0f172a;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      display: flex; align-items: center; justify-content: center; min-height: 100vh;
    }}
    .card {{
      max-width: 460px; background: #ffffff; border: 1px solid #e2e8f0;
      border-radius: 12px; padding: 32px; text-align: center;
    }}
    h1 {{ font-size: 22px; margin: 0 0 10px; }}
    p {{ font-size: 14px; color: #475569; line-height: 1.5; }}
    a {{ color: #0369a1; font-weight: 600; text-decoration: none; }}
  </style>
</head>
<body>
  <div class="card">{inner_html}</div>
</body>
</html>"""


app = create_app()
