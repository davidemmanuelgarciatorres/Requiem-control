"""Pruebas con datos FICTICIOS. Ningún dato personal real se usa en esta carpeta."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.context import AppContext  # noqa: E402
from app.core.security import hash_password, iso, utcnow  # noqa: E402
from app.main import create_app  # noqa: E402

logging.getLogger("httpx").setLevel(logging.WARNING)

PASSWORD = "contraseña-de-prueba-123"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        env="test",
        db_path=tmp_path / "test.sqlite3",
        storage_dir=tmp_path / "evidencias",
        encryption_key=Fernet.generate_key().decode(),
        demo_data=True,
        max_upload_mb=2,
        report_rate_per_hour=1000,
        login_rate_per_15min=1000,
    )


@pytest.fixture
def ctx(settings: Settings) -> AppContext:
    return AppContext.build(settings)


@pytest.fixture
def client(settings: Settings, ctx: AppContext) -> TestClient:
    return TestClient(create_app(settings, ctx))


def make_user(ctx: AppContext, username: str, role: str) -> None:
    with ctx.db.transaction() as conn:
        conn.execute(
            "INSERT INTO users(username, password_hash, role, created_at) VALUES (?,?,?,?)",
            (username, hash_password(PASSWORD), role, iso(utcnow())),
        )


def login(client: TestClient, username: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def moderator(client: TestClient, ctx: AppContext) -> dict:
    make_user(ctx, "moderadora", "moderador")
    return login(client, "moderadora")


@pytest.fixture
def editor(client: TestClient, ctx: AppContext) -> dict:
    make_user(ctx, "editora", "editor")
    return login(client, "editora")


@pytest.fixture
def admin(client: TestClient, ctx: AppContext) -> dict:
    make_user(ctx, "administradora", "admin")
    return login(client, "administradora")


VALID_REPORT = {
    "state_code": "14",
    "municipality": "Municipio ficticio",
    "locality": "Colonia ficticia, cerca de la plaza",
    "incident_date": "2026-11-01",
    "category": "extorsion",
    "description": "Texto ficticio de prueba: a varios comercios les piden una cuota semanal para dejarlos trabajar.",
    "urgency": "media",
    "victims_at_risk": "false",
    "acknowledgement": "true",
}


def submit(client: TestClient, files=None, **overrides):
    data = {**VALID_REPORT, **overrides}
    return client.post("/api/reports", data=data, files=files or [])
