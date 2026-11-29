"""Pagos por transferencia (SPEI): solicitud con referencia, confirmación por el operador y vencimiento."""

import pytest
from sqlalchemy import text

from app import mailer, transfers
from app.config import get_settings
from tests.conftest import verify_email
from tests.test_ai_gateway import org_id


def _clabe(prefix17: str) -> str:
    """CLABE de PRUEBA con dígito de control correcto (no es una cuenta real)."""
    weights = (3, 7, 1) * 6
    total = sum((int(d) * w) % 10 for d, w in zip(prefix17, weights[:17], strict=True))
    return prefix17 + str((10 - total % 10) % 10)


TEST_CLABE = _clabe("00218000012345678")


@pytest.fixture
def bank(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "payment_transfer_bank", "Banco de Prueba")
    monkeypatch.setattr(s, "payment_transfer_holder", "Titular de Prueba")
    monkeypatch.setattr(s, "payment_transfer_clabe", TEST_CLABE)


@pytest.fixture
def operator(make_client, monkeypatch):
    c = make_client()
    c.register("ops@example.com", org="Operación")
    verify_email(c, "ops@example.com")
    monkeypatch.setattr(get_settings(), "platform_admin_emails", "ops@example.com")
    return c


def test_clabe_check_digit():
    assert transfers.clabe_valid(TEST_CLABE)
    assert not transfers.clabe_valid(TEST_CLABE[:-1] + str((int(TEST_CLABE[-1]) + 1) % 10))
    assert not transfers.clabe_valid("123")


def test_not_offered_without_bank_details(client):
    client.register("ana@example.com")
    st = client.get("/api/billing/transfer").json()
    assert st["available"] is False and st["bank"] is None
    r = client.send("POST", "/api/billing/transfer", json={"months": 1})
    assert r.status_code == 503 and r.json()["error"]["code"] == "payment.not_configured"


def test_request_confirm_extend_and_expire(client, operator, bank, owner_engine):
    client.register("ana@example.com")
    st = client.get("/api/billing/transfer").json()
    assert st["available"] and st["bank"]["clabe"] == TEST_CLABE
    assert {o["months"]: o["amount_cents"] for o in st["options"]} == {1: 40000, 3: 120000, 6: 228000, 12: 432000}
    assert client.send("POST", "/api/billing/transfer", json={"months": 2}).status_code == 422
    r = client.send("POST", "/api/billing/transfer", json={"months": 3}).json()
    first = r["requests"][0]
    assert first["status"] == "pending" and first["reference"].startswith("RC") and len(first["reference"]) == 8
    # Pedir de nuevo reemplaza la pendiente (una sola a la vez).
    r = client.send("POST", "/api/billing/transfer", json={"months": 1}).json()
    assert [x["status"] for x in r["requests"][:2]] == ["pending", "cancelled"]
    pending = r["requests"][0]

    # Solo el operador confirma; nada cambia hasta entonces.
    assert client.get("/api/organizations/current/subscription").json()["plan"]["code"] == "free"
    assert client.send("POST", f"/api/platform/payments/{pending['id']}", json={"confirm": True}).status_code == 403
    listed = operator.get("/api/platform/payments").json()
    assert listed[0]["reference"] == pending["reference"] and listed[0]["status"] == "pending"
    mailer.outbox.clear()
    out = operator.send("POST", f"/api/platform/payments/{pending['id']}", json={"confirm": True}).json()
    assert out["paid_until"]
    assert operator.send("POST", f"/api/platform/payments/{pending['id']}", json={"confirm": True}).status_code == 409
    sub = client.get("/api/organizations/current/subscription").json()
    assert sub["plan"]["code"] == "premium" and sub["status"] == "active"
    assert any("Recibimos tu pago" in m.subject for m in mailer.outbox)
    paid_until = client.get("/api/billing/transfer").json()["paid_until"]

    # Un segundo pago suma meses a partir de la fecha ya pagada.
    nxt = client.send("POST", "/api/billing/transfer", json={"months": 1}).json()["requests"][0]
    out2 = operator.send("POST", f"/api/platform/payments/{nxt['id']}", json={"confirm": True}).json()
    assert out2["paid_until"] > paid_until

    # Al vencer, vuelve sola a Gratis.
    with owner_engine.begin() as c:
        c.execute(
            text(
                "UPDATE subscriptions SET current_period_end = now() - interval '1 minute' WHERE organization_id = :o"
            ),
            {"o": org_id(client)},
        )
    assert transfers.expire_paid_periods() == 1
    assert client.get("/api/organizations/current/subscription").json()["plan"]["code"] == "free"


def test_payments_are_isolated_and_cancellable(client, make_client, operator, bank):
    client.register("ana@example.com")
    req = client.send("POST", "/api/billing/transfer", json={"months": 1}).json()["requests"][0]
    other = make_client()
    other.register("beto@example.com")
    assert other.get("/api/billing/transfer").json()["requests"] == []
    assert operator.send("POST", f"/api/platform/payments/{req['id']}", json={"confirm": False}).status_code == 200
    assert client.get("/api/billing/transfer").json()["requests"][0]["status"] == "cancelled"
    assert client.get("/api/organizations/current/subscription").json()["plan"]["code"] == "free"


def test_only_the_leader_requests_a_transfer(client, make_client, bank):
    client.register("lider@example.com")
    co = make_client()
    co.register("co@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "co@example.com", "role": "admin"})
    co.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert co.get("/api/billing/transfer").status_code == 200
    assert co.send("POST", "/api/billing/transfer", json={"months": 1}).status_code == 403
