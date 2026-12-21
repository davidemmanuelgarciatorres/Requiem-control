"""Cuentas: recuperar/cambiar contraseña, verificar correo e invitaciones por correo."""

import re
import time

import pytest
from sqlalchemy import text

from app import mailer
from tests.conftest import PASSWORD


@pytest.fixture(autouse=True)
def clean_outbox():
    mailer.outbox.clear()
    yield
    mailer.outbox.clear()


def link_token(kind_path: str) -> str:
    m = re.search(rf"{kind_path}\?token=([\w-]+)", mailer.outbox[-1].text)
    assert m, mailer.outbox[-1].text
    return m.group(1)


def test_register_sends_verification_and_verify_works_once(client):
    s = client.register("ana@example.com").json()
    assert s["user"]["email_verified"] is False
    assert mailer.outbox[-1].to == "ana@example.com" and "Confirma tu correo" in mailer.outbox[-1].subject
    token = link_token("/verify-email")
    assert client.send("POST", "/api/auth/email/verify", json={"token": token}).status_code == 200
    assert client.get("/api/auth/me").json()["user"]["email_verified"] is True
    r = client.send("POST", "/api/auth/email/verify", json={"token": token})
    assert r.status_code == 400 and r.json()["error"]["code"] == "auth.token_invalid"  # un solo uso


def test_forgot_password_does_not_reveal_accounts_and_reset_flow(client, make_client, owner_engine):
    client.register("ana@example.com")
    mailer.outbox.clear()
    other = make_client()
    a = other.http.post("/api/auth/password/forgot", json={"email": "nadie@example.com"})
    b = other.http.post("/api/auth/password/forgot", json={"email": "ANA@example.com"})
    assert a.status_code == b.status_code == 202 and a.json() == b.json()  # misma respuesta
    assert len(mailer.outbox) == 1 and mailer.outbox[0].to == "ana@example.com"
    token = link_token("/reset-password")
    with owner_engine.begin() as c:  # en la BD solo está el hash
        stored = c.execute(text("SELECT token_hash FROM auth_tokens WHERE purpose='password_reset'")).scalar_one()
    assert token.encode() not in bytes(stored)
    assert other.http.post("/api/auth/password/reset", json={"token": token, "password": "corta"}).status_code == 422
    r = other.http.post("/api/auth/password/reset", json={"token": token, "password": "una-nueva-clave-segura"})
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 401  # todas las sesiones se cerraron
    assert (
        other.http.post("/api/auth/password/reset", json={"token": token, "password": "otra-clave-larga-1"}).status_code
        == 400
    )
    assert other.login("ana@example.com", "una-nueva-clave-segura").status_code == 200
    assert other.get("/api/auth/me").json()["user"]["email_verified"] is True
    assert "cambió" in mailer.outbox[-1].subject


def test_without_email_the_app_says_so_instead_of_pretending(client, make_client, monkeypatch):
    from app.config import get_settings

    client.register("ana@example.com")
    monkeypatch.setattr(get_settings(), "email_provider", "smtp")  # sin servidor SMTP configurado
    mailer.outbox.clear()
    for email in ("ana@example.com", "nadie@example.com"):  # misma respuesta: no revela qué cuentas existen
        r = make_client().http.post("/api/auth/password/forgot", json={"email": email})
        assert r.status_code == 503 and r.json()["error"]["code"] == "email.not_configured"
    r = client.send("POST", "/api/auth/email/resend")
    assert r.status_code == 503 and r.json()["error"]["code"] == "email.not_configured"
    assert mailer.outbox == []


def test_reset_token_expires_and_new_request_invalidates_old(client, owner_engine):
    client.register("ana@example.com")
    client.http.post("/api/auth/password/forgot", json={"email": "ana@example.com"})
    first = link_token("/reset-password")
    client.http.post("/api/auth/password/forgot", json={"email": "ana@example.com"})
    second = link_token("/reset-password")
    assert (
        client.http.post(
            "/api/auth/password/reset", json={"token": first, "password": "clave-nueva-larga-1"}
        ).status_code
        == 400
    )
    with owner_engine.begin() as c:
        c.execute(text("UPDATE auth_tokens SET expires_at = now() - interval '1 minute'"))
    assert (
        client.http.post(
            "/api/auth/password/reset", json={"token": second, "password": "clave-nueva-larga-1"}
        ).status_code
        == 400
    )


def test_change_password_keeps_current_session_and_closes_others(client, make_client):
    client.register("ana@example.com")
    phone = make_client()
    phone.login("ana@example.com")
    bad = client.send(
        "POST", "/api/auth/password/change", json={"current_password": "mala", "new_password": "nueva-clave-larga"}
    )
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "auth.wrong_password"
    r = client.send(
        "POST", "/api/auth/password/change", json={"current_password": PASSWORD, "new_password": "nueva-clave-larga"}
    )
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 200 and phone.get("/api/auth/me").status_code == 401
    assert (
        client.http.post(
            "/api/auth/password/change", json={"current_password": "x", "new_password": "y" * 12}
        ).status_code
        == 403
    )  # sin CSRF


def test_invitation_for_new_user_joins_existing_org_without_creating_one(client, make_client):
    client.register("owner@example.com", org="Ferretería")
    r = client.send(
        "POST", "/api/organizations/current/invitations", json={"email": "nuevo@example.com", "role": "member"}
    )
    assert r.status_code == 201, r.text
    assert "te invitó" in mailer.outbox[-1].subject and mailer.outbox[-1].to == "nuevo@example.com"
    token = link_token("/invite")
    assert client.get("/api/organizations/current/invitations").json()[0]["email"] == "nuevo@example.com"
    guest = make_client()
    p = guest.get(f"/api/invitations/preview?token={token}").json()
    assert p == {"organization": "Ferretería", "email": "nuevo@example.com", "expired": False}
    s = guest._remember(
        guest.http.post(
            "/api/auth/register",
            json={"email": "nuevo@example.com", "password": PASSWORD, "full_name": "Nuevo", "invite_token": token},
        )
    ).json()
    assert s["active_organization"]["name"] == "Ferretería" and s["role"] == "member" and len(s["memberships"]) == 1
    assert s["user"]["email_verified"] is True
    assert client.get("/api/organizations/current/invitations").json() == []
    assert guest.get(f"/api/invitations/preview?token={token}").status_code == 400  # ya usada


def test_invitation_is_bound_to_its_email_and_existing_users_accept_it(client, make_client):
    client.register("owner@example.com", org="Ferretería")
    client.send("POST", "/api/organizations/current/invitations", json={"email": "beto@example.com", "role": "viewer"})
    token = link_token("/invite")
    intruder = make_client()
    intruder.register("intruso@example.com", org="Otra")
    assert intruder.send("POST", "/api/invitations/accept", json={"token": token}).status_code == 400  # otro correo
    beto = make_client()
    beto.register("beto@example.com", org="Propia")
    r = beto.send("POST", "/api/invitations/accept", json={"token": token})
    assert r.status_code == 200
    me = beto.get("/api/auth/me").json()
    assert me["active_organization"]["name"] == "Ferretería" and me["role"] == "viewer"
    bad = make_client()
    reg = bad.http.post(
        "/api/auth/register",
        json={"email": "z@example.com", "password": PASSWORD, "full_name": "Z", "invite_token": token},
    )
    assert reg.status_code == 400


def test_invitation_rules(client, make_client):
    client.register("owner@example.com")
    assert (
        client.send(
            "POST", "/api/organizations/current/invitations", json={"email": "x@example.com", "role": "owner"}
        ).status_code
        == 422
    )
    for i in range(2):  # plan gratuito: 3 miembros (1 actual + 2 invitaciones pendientes)
        assert (
            client.send(
                "POST", "/api/organizations/current/invitations", json={"email": f"p{i}@example.com"}
            ).status_code
            == 201
        )
    r = client.send("POST", "/api/organizations/current/invitations", json={"email": "p9@example.com"})
    assert r.status_code == 402
    inv = client.get("/api/organizations/current/invitations").json()[0]
    assert client.send("DELETE", f"/api/organizations/current/invitations/{inv['id']}").status_code == 204
    other = make_client()
    other.register("other@example.com", org="Ajena")
    assert other.get("/api/organizations/current/invitations").json() == []
    assert other.send("DELETE", f"/api/organizations/current/invitations/{inv['id']}").status_code == 404


def test_list_and_revoke_sessions(client, make_client):
    client.register("ana@example.com")
    phone = make_client()
    phone.login("ana@example.com")
    sessions = client.get("/api/auth/sessions").json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    current = next(s for s in sessions if s["current"])
    other = next(s for s in sessions if not s["current"])
    assert client.send("DELETE", f"/api/auth/sessions/{current['id']}").status_code == 409
    assert client.send("DELETE", f"/api/auth/sessions/{other['id']}").status_code == 204
    assert phone.get("/api/auth/me").status_code == 401
    intruder = make_client()
    intruder.register("x@example.com")
    assert intruder.send("DELETE", f"/api/auth/sessions/{current['id']}").status_code == 404  # no es suya
    third = make_client()
    third.login("ana@example.com")
    assert client.send("POST", "/api/auth/sessions/revoke-others").json() == {"revoked": 1}
    assert third.get("/api/auth/me").status_code == 401 and client.get("/api/auth/me").status_code == 200


def test_leader_transfers_leadership(client, make_client):
    client.register("lider@example.com")
    co = make_client()
    co.register("co@example.com")
    m = client.send(
        "POST", "/api/organizations/current/members", json={"email": "co@example.com", "role": "admin"}
    ).json()
    org = client.get("/api/auth/me").json()["active_organization"]["id"]
    co.send("POST", "/api/auth/switch-organization", json={"organization_id": org})
    assert (
        co.send("POST", "/api/organizations/current/transfer-leadership", json={"member_id": m["id"]}).status_code
        == 403
    )
    r = client.send("POST", "/api/organizations/current/transfer-leadership", json={"member_id": m["id"]})
    assert r.status_code == 200
    assert client.get("/api/auth/me").json()["role"] == "admin" and co.get("/api/auth/me").json()["role"] == "owner"
    assert (
        co.send("POST", "/api/organizations/current/transfer-leadership", json={"member_id": m["id"]}).status_code
        == 409
    )


@pytest.fixture
def crypto_key(monkeypatch):
    from cryptography.fernet import Fernet
    from pydantic import SecretStr

    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "integrations_encryption_key", SecretStr(Fernet.generate_key().decode()))


def test_two_factor_setup_login_replay_and_recovery(client, make_client, crypto_key, owner_engine):
    import time

    from app.security import totp

    client.register("ana@example.com")
    setup = client.send("POST", "/api/auth/mfa/setup").json()
    secret = setup["secret"]
    assert setup["otpauth_uri"].startswith("otpauth://totp/") and secret in setup["otpauth_uri"]
    with owner_engine.begin() as c:  # el secreto se guarda cifrado
        stored = c.execute(text("SELECT totp_pending_enc FROM users")).scalar_one()
    assert secret.encode() not in bytes(stored)
    assert client.send("POST", "/api/auth/mfa/enable", json={"code": "000000"}).status_code == 400
    t0 = time.time() - 30  # código del paso anterior (dentro de la tolerancia)
    codes = client.send("POST", "/api/auth/mfa/enable", json={"code": totp.code_at(secret, t0)}).json()[
        "recovery_codes"
    ]
    assert len(codes) == 8 and client.get("/api/auth/me").json()["user"]["mfa_enabled"] is True

    other = make_client()
    r = other.http.post("/api/auth/login", json={"email": "ana@example.com", "password": PASSWORD})
    assert r.status_code == 202 and r.json()["mfa_required"] is True
    assert other.get("/api/auth/me").status_code == 401  # sin sesión todavía
    token = r.json()["mfa_token"]
    assert other.http.post("/api/auth/login/mfa", json={"mfa_token": token, "code": "123456"}).status_code == 401
    ok = other._remember(
        other.http.post("/api/auth/login/mfa", json={"mfa_token": token, "code": totp.code_at(secret)})
    )
    assert ok.status_code == 200 and other.get("/api/auth/me").status_code == 200
    # El mismo token no sirve dos veces y el mismo código tampoco (anti-repetición).
    assert (
        other.http.post("/api/auth/login/mfa", json={"mfa_token": token, "code": totp.code_at(secret)}).status_code
        == 401
    )
    third = make_client()
    t3 = third.http.post("/api/auth/login", json={"email": "ana@example.com", "password": PASSWORD}).json()["mfa_token"]
    assert (
        third.http.post("/api/auth/login/mfa", json={"mfa_token": t3, "code": totp.code_at(secret)}).status_code == 401
    )
    # Código de recuperación: de un solo uso.
    assert third.http.post("/api/auth/login/mfa", json={"mfa_token": t3, "code": codes[0]}).status_code == 200
    fourth = make_client()
    t4 = fourth.http.post("/api/auth/login", json={"email": "ana@example.com", "password": PASSWORD}).json()[
        "mfa_token"
    ]
    assert fourth.http.post("/api/auth/login/mfa", json={"mfa_token": t4, "code": codes[0]}).status_code == 401
    # Desactivar pide contraseña y un código.
    assert client.send("POST", "/api/auth/mfa/disable", json={"password": "mala", "code": codes[1]}).status_code == 400
    assert (
        client.send("POST", "/api/auth/mfa/disable", json={"password": PASSWORD, "code": codes[1]}).status_code == 200
    )
    assert make_client().login("ana@example.com").status_code == 200


def test_two_factor_attempts_are_limited(client, make_client, crypto_key):
    from app.security import totp

    client.register("ana@example.com")
    secret = client.send("POST", "/api/auth/mfa/setup").json()["secret"]
    client.send("POST", "/api/auth/mfa/enable", json={"code": totp.code_at(secret)})
    other = make_client()
    token = other.http.post("/api/auth/login", json={"email": "ana@example.com", "password": PASSWORD}).json()[
        "mfa_token"
    ]
    for _ in range(5):
        other.http.post("/api/auth/login/mfa", json={"mfa_token": token, "code": "000000"})
    r = other.http.post("/api/auth/login/mfa", json={"mfa_token": token, "code": "111111"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "auth.mfa_expired"


def test_password_guessing_is_capped_per_account_across_ips(client, make_client, monkeypatch):
    from app.api import auth as auth_api

    monkeypatch.setattr(auth_api.login_limiter, "limit", 1000)  # como si cada intento viniera de otra IP
    monkeypatch.setattr(auth_api.login_account_limiter, "limit", 3)
    client.register("ana@example.com")
    make_client().register("beto@example.com")
    attacker = make_client()
    wrong = {"email": "ana@example.com", "password": "no-es-la-clave"}
    for _ in range(2):
        assert attacker.http.post("/api/auth/login", json=wrong).status_code == 401
    assert make_client().login("ana@example.com").status_code == 200  # entrar bien reinicia el tope
    for _ in range(3):
        assert attacker.http.post("/api/auth/login", json=wrong).status_code == 401
    r = attacker.http.post("/api/auth/login", json={**wrong, "password": PASSWORD})
    assert r.status_code == 429 and r.json()["error"]["code"] == "auth.rate_limited"  # ni con la correcta, por ahora
    assert make_client().login("beto@example.com").status_code == 200  # las demás cuentas no se afectan


def test_two_factor_guessing_is_capped_per_person_across_challenges(client, make_client, crypto_key, monkeypatch):
    from app.api import auth as auth_api
    from app.security import totp

    monkeypatch.setattr(auth_api.mfa_limiter, "limit", 6)
    client.register("ana@example.com")
    secret = client.send("POST", "/api/auth/mfa/setup").json()["secret"]
    client.send("POST", "/api/auth/mfa/enable", json={"code": totp.code_at(secret)})
    attacker = make_client()  # ya sabe la contraseña y pide desafíos nuevos para seguir probando códigos
    creds = {"email": "ana@example.com", "password": PASSWORD}
    for _ in range(2):
        token = attacker.http.post("/api/auth/login", json=creds).json()["mfa_token"]
        for _ in range(3):
            r = attacker.http.post("/api/auth/login/mfa", json={"mfa_token": token, "code": "000000"})
            assert r.status_code == 401
    token = attacker.http.post("/api/auth/login", json=creds).json()["mfa_token"]
    r = attacker.http.post(
        "/api/auth/login/mfa", json={"mfa_token": token, "code": totp.code_at(secret, time.time() + 30)}
    )
    assert r.status_code == 429 and r.json()["error"]["code"] == "auth.rate_limited"


def test_two_factor_requires_server_encryption_key(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "integrations_encryption_key", None)
    client.register("ana@example.com")
    r = client.send("POST", "/api/auth/mfa/setup")
    assert r.status_code == 503 and r.json()["error"]["code"] == "mfa.not_configured"


def test_rate_limiter_has_its_own_connections_so_bursts_cannot_deadlock():
    """Con el grupo principal agotado (todas las peticiones con su conexión), el límite debe seguir respondiendo
    al instante. Antes compartían grupo y una ráfaga de inicios de sesión se bloqueaba 30 s y fallaba con 500."""
    from app.db import get_engine
    from app.security.rate_limit import RateLimiter

    engine = get_engine()
    held = []
    try:
        for _ in range(engine.pool.size() + getattr(engine.pool, "_max_overflow", 10)):
            held.append(engine.connect())
        started = time.monotonic()
        assert RateLimiter(5, 60).hit("regresion-grupo") is True
        assert time.monotonic() - started < 5
    finally:
        for c in held:
            c.close()
