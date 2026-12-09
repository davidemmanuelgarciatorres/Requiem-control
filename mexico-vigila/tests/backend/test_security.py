from conftest import PASSWORD, make_user, submit


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert "geolocation=()" in r.headers["permissions-policy"]


def test_sensitive_responses_not_cached(client):
    assert client.post("/api/reports/followup", json={"code": "AAAA-BBBB-CCCC"}).headers["cache-control"] == "no-store"


def test_xss_payload_is_stored_as_plain_text_and_served_as_json(client, moderator):
    payload = "<script>alert('xss')</script><img src=x onerror=alert(1)> texto ficticio de prueba suficiente"
    submit(client, description=payload)
    rid = client.get("/api/staff/reports", headers=moderator).json()["items"][0]["id"]
    r = client.get(f"/api/staff/reports/{rid}", headers=moderator)
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["description"] == payload  # se conserva literal; la interfaz nunca lo inserta como HTML


def test_sql_injection_attempts_are_inert(client, ctx, editor):
    r = client.get("/api/verifications", params={"rating": "x' OR '1'='1"})
    assert r.status_code == 200 and r.json()["items"] == []
    r = client.get("/api/documents-search", params={"q": 'homicidio" OR 1=1; DROP TABLE documents; --'})
    assert r.status_code == 200
    r = client.get("/api/transparency/records", params={"entity": "x'; DROP TABLE transparency_records; --"})
    assert r.status_code == 200 and r.json()["items"] == []
    with ctx.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] >= 1
        assert conn.execute("SELECT COUNT(*) FROM transparency_records").fetchone()[0] >= 1


def test_control_characters_removed(client, moderator):
    submit(client, description="Texto ficticio\x00 con caracteres\x1b de control incluidos aquí.")
    rid = client.get("/api/staff/reports", headers=moderator).json()["items"][0]["id"]
    d = client.get(f"/api/staff/reports/{rid}", headers=moderator).json()["description"]
    assert "\x00" not in d and "\x1b" not in d


def test_login_wrong_password_and_lockout(client, ctx):
    make_user(ctx, "usuaria", "editor")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "usuaria", "password": "mala"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "usuaria", "password": PASSWORD})
    assert r.status_code == 423


def test_unknown_user_same_error(client):
    r = client.post("/api/auth/login", json={"username": "noexiste", "password": "x"})
    assert r.status_code == 401 and r.json()["detail"] == "Usuario o contraseña incorrectos"


def test_logout_invalidates_session(client, editor):
    assert client.get("/api/auth/me", headers=editor).status_code == 200
    client.post("/api/auth/logout", headers=editor)
    assert client.get("/api/auth/me", headers=editor).status_code == 401


def test_role_based_access(client, editor, moderator, admin):
    assert client.get("/api/admin/audit", headers=editor).status_code == 403
    assert client.get("/api/admin/audit", headers=moderator).status_code == 403
    assert client.get("/api/admin/audit", headers=admin).status_code == 200
    assert client.get("/api/staff/verifications", headers=moderator).status_code == 403
    assert client.get("/api/staff/verifications", headers=editor).status_code == 200
    assert client.get("/api/staff/reports", headers=admin).status_code == 200


def test_audit_log_records_actions_without_content(client, moderator, admin):
    submit(client, description="Contenido ficticio confidencial-ABC que no debe aparecer en la auditoría.")
    rid = client.get("/api/staff/reports", headers=moderator).json()["items"][0]["id"]
    client.get(f"/api/staff/reports/{rid}", headers=moderator)
    log = client.get("/api/admin/audit", headers=admin).json()["items"]
    actions = {e["action"] for e in log}
    assert {"report.created", "report.viewed", "auth.login"} <= actions
    assert "confidencial-ABC" not in str(log)


def test_admin_user_management(client, admin):
    r = client.post("/api/admin/users", json={"username": "nueva", "password": "corta", "role": "editor"}, headers=admin)
    assert r.status_code == 422
    r = client.post("/api/admin/users", json={"username": "nueva", "password": "una-contraseña-larga", "role": "editor"},
                    headers=admin)
    assert r.status_code == 201
    uid = r.json()["id"]
    assert client.post(f"/api/admin/users/{uid}/deactivate", headers=admin).status_code == 200
    r = client.post("/api/auth/login", json={"username": "nueva", "password": "una-contraseña-larga"})
    assert r.status_code == 401


def test_validation_errors_do_not_echo_input(client):
    r = client.post("/api/reports/followup", json={"code": "x"})
    assert r.status_code == 422
    assert "input" not in str(r.json())


def test_production_requires_encryption_key(tmp_path):
    import pytest

    from app.core.config import Settings
    from app.core.context import AppContext
    from app.core.crypto import ConfigurationError

    s = Settings(env="production", db_path=tmp_path / "p.db", storage_dir=tmp_path / "e", encryption_key=None)
    with pytest.raises(ConfigurationError):
        AppContext.build(s)


def test_production_hides_api_docs(tmp_path):
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app

    s = Settings(env="production", db_path=tmp_path / "p.db", storage_dir=tmp_path / "e",
                 encryption_key=Fernet.generate_key().decode(), demo_data=False)
    c = TestClient(create_app(s))
    assert c.get("/api/docs").status_code == 404
    assert "strict-transport-security" in c.get("/api/health").headers
    assert c.get("/api/alerts").json()["items"] == []  # sin demostración en producción
