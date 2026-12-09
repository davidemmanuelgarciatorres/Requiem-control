import sqlite3

from conftest import VALID_REPORT, submit


def test_report_is_created_with_followup_code_and_not_a_formal_complaint(client):
    r = submit(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "informacion_inicial"
    assert body["is_formal_complaint"] is False
    assert "NO es una denuncia formal" in body["notice"]
    assert len(body["followup_code"]) == 19
    assert body["emergency"] is None


def test_urgent_report_returns_emergency_guidance(client):
    body = submit(client, urgency="critica", victims_at_risk="true").json()
    assert "911" in body["emergency"]


def test_validation_rejects_bad_inputs(client):
    assert submit(client, state_code="99").status_code == 422
    assert submit(client, category="inventada").status_code == 422
    assert submit(client, urgency="maxima").status_code == 422
    assert submit(client, incident_date="2999-01-01").status_code == 422
    assert submit(client, description="corto").status_code == 422
    assert submit(client, description="x" * 5001).status_code == 422
    r = submit(client, acknowledgement="false")
    assert r.status_code == 422
    assert "denuncia formal" in str(r.json())


def test_no_proof_is_required(client):
    """Prevención temprana: se aceptan señales iniciales sin evidencia."""
    r = submit(client, description="Tengo una preocupación: vi a un adulto desconocido rondando la salida de la escuela.")
    assert r.status_code == 201
    assert r.json()["evidence_received"] == 0


def test_sensitive_fields_are_encrypted_at_rest(client, settings):
    secret = "Descripción ficticia con frase-centinela-única-XYZ para comprobar el cifrado en reposo."
    submit(client, description=secret, municipality="MunicipioCentinela")
    raw = settings.db_path.read_bytes()
    for wal in settings.db_path.parent.glob("*.sqlite3-wal"):
        raw += wal.read_bytes()
    assert b"frase-centinela" not in raw
    assert "MunicipioCentinela".encode() not in raw
    conn = sqlite3.connect(settings.db_path)
    stored = conn.execute("SELECT description_enc, followup_hash FROM reports").fetchone()
    assert stored[0].startswith(b"gAAAA")  # token Fernet


def test_followup_code_is_not_stored_in_clear(client, settings):
    body = submit(client).json()
    conn = sqlite3.connect(settings.db_path)
    stored = conn.execute("SELECT followup_hash FROM reports").fetchone()[0]
    assert body["followup_code"] not in stored
    assert len(stored) == 64


def test_followup_by_code(client):
    code = submit(client).json()["followup_code"]
    r = client.post("/api/reports/followup", json={"code": code.lower()})
    assert r.status_code == 200
    assert r.json()["status_label"] == "Información inicial"
    assert "description" not in r.json()
    assert client.post("/api/reports/followup", json={"code": "AAAA-BBBB-CCCC-DDDD"}).status_code == 404


def test_reports_are_never_public(client):
    submit(client)
    assert client.get("/api/staff/reports").status_code == 401
    assert client.get("/api/staff/reports/1").status_code == 401


def test_aggregate_applies_k_anonymity(client):
    for _ in range(4):
        submit(client)
    agg = client.get("/api/reports/aggregate").json()
    assert agg["total"] is None and agg["cells"] == [] and agg["by_state"]["14"] is None
    submit(client)
    agg = client.get("/api/reports/aggregate").json()
    assert agg["total"] == 5 and agg["by_state"]["14"] == 5


def test_personal_data_warning(client):
    body = submit(client, description="Texto ficticio: me llamaron del número 55 1234 5678 para pedirme dinero.").json()
    assert any("telefónico" in w for w in body["warnings"])


def test_moderation_flow_and_transitions(client, moderator):
    code = submit(client, urgency="critica", victims_at_risk="true").json()["followup_code"]
    items = client.get("/api/staff/reports", headers=moderator).json()["items"]
    rid = items[0]["id"]
    detail = client.get(f"/api/staff/reports/{rid}", headers=moderator).json()
    assert detail["description"] == VALID_REPORT["description"]
    assert detail["suggested_category"] == "extorsion"

    # Transición inválida
    r = client.post(f"/api/staff/reports/{rid}/status", json={"status": "corroborada"}, headers=moderator)
    assert r.status_code == 409
    # Canalizar exige nota interna
    r = client.post(f"/api/staff/reports/{rid}/status", json={"status": "canalizada"}, headers=moderator)
    assert r.status_code == 422
    r = client.post(
        f"/api/staff/reports/{rid}/status",
        json={"status": "pendiente_verificacion", "public_note": "Estamos revisando la información."},
        headers=moderator,
    )
    assert r.status_code == 200
    r = client.post(
        f"/api/staff/reports/{rid}/status",
        json={"status": "canalizada", "internal_note": "Canalizado a autoridad ficticia por oficio.",
              "public_note": "Se canalizó a una autoridad."},
        headers=moderator,
    )
    assert r.status_code == 200
    fu = client.post("/api/reports/followup", json={"code": code}).json()
    assert [h["status"] for h in fu["history"]] == ["informacion_inicial", "pendiente_verificacion", "canalizada"]
    # La persona denunciante ve notas públicas, nunca las internas.
    assert "oficio" not in str(fu)


def test_editor_cannot_moderate_reports(client, editor):
    submit(client)
    assert client.get("/api/staff/reports", headers=editor).status_code == 403


def test_report_rate_limit(client, ctx):
    object.__setattr__(ctx.settings, "report_rate_per_hour", 2)
    assert submit(client).status_code == 201
    assert submit(client).status_code == 201
    assert submit(client).status_code == 429
