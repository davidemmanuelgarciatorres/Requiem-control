"""Prueba gratis, avisos de uso, reportes por correo, selector de hoja de Excel y panel interno."""

import io

import pytest
from openpyxl import Workbook
from sqlalchemy import text

from app import automations, growth, mailer
from app.config import get_settings
from tests.conftest import verify_email
from tests.test_agents import activate, import_dataset
from tests.test_ai_gateway import org_id
from tests.test_plans_and_ranks import fill_usage


@pytest.fixture(autouse=True)
def clean_outbox():
    mailer.outbox.clear()
    yield
    mailer.outbox.clear()


def test_premium_trial_once_and_it_expires_without_charges(client, owner_engine):
    client.register("ana@example.com")
    st = client.get("/api/billing/status").json()
    assert st["trial"]["available"] is True and st["trial"]["active"] is False
    r = client.send("POST", "/api/billing/trial")
    assert r.status_code == 200
    sub = client.get("/api/organizations/current/subscription").json()
    assert sub["plan"]["code"] == "premium" and sub["status"] == "trialing"
    assert sub["tools"]["assistant"]["limit"] == 1000  # límites de Premium durante la prueba
    st = client.get("/api/billing/status").json()
    assert st["trial"]["active"] is True and st["trial"]["available"] is False and st["trial"]["ends_at"]
    assert client.send("POST", "/api/billing/trial").json()["error"]["code"] in (
        "billing.trial_used",
        "billing.already_premium",
    )
    with owner_engine.begin() as c:
        c.execute(text("UPDATE subscriptions SET current_period_end = now() - interval '1 minute'"))
    assert growth.expire_trials() == 1
    sub = client.get("/api/organizations/current/subscription").json()
    assert sub["plan"]["code"] == "free" and sub["status"] == "active"
    assert client.send("POST", "/api/billing/trial").json()["error"]["code"] == "billing.trial_used"


def test_only_the_leader_starts_a_trial(client, make_client):
    client.register("lider@example.com")
    co = make_client()
    co.register("co@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "co@example.com", "role": "admin"})
    co.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert co.send("POST", "/api/billing/trial").status_code == 403


def test_usage_alert_at_80_percent_is_sent_once(client, owner_engine):
    client.register("ana@example.com")
    fill_usage(owner_engine, client, "assistant", 39)
    assert growth.scan_usage_alerts() == 0  # 39/50 = 78 %
    fill_usage(owner_engine, client, "assistant", 1)
    assert growth.scan_usage_alerts() == 1
    mail = mailer.outbox[-1]
    assert mail.to == "ana@example.com" and "40 de 50" in mail.subject
    assert growth.scan_usage_alerts() == 0  # una vez por mes y herramienta


def test_scheduled_report_is_emailed_when_requested(client, owner_engine):
    client.register("ana@example.com")
    ds = import_dataset(client)
    activate(client, "financial-analyst")
    body = {"name": "Finanzas", "agent_id": "financial-analyst", "dataset_id": ds["id"], "frequency": "daily", "hour": 8,
            "email_report": True}  # fmt: skip
    a = client.send("POST", "/api/automations", json=body).json()
    assert a["email_report"] is True
    with owner_engine.begin() as c:
        c.execute(text("UPDATE automations SET next_run_at = now() - interval '1 minute'"))
    mailer.outbox.clear()
    assert automations.run_due() == 1
    assert any("Reporte programado: Finanzas" in m.subject for m in mailer.outbox)


def _two_sheet_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.append(["Nota"])
    ws.append(["Ver hoja Ventas"])
    ws2 = wb.create_sheet("Ventas")
    ws2.append(["Fecha", "Monto"])
    for d, m in (("2026-10-01", 100), ("2026-10-02", 200)):
        ws2.append([d, m])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_choose_excel_sheet(client, make_client):
    client.register("ana@example.com")
    p = client.upload("libro.xlsx", _two_sheet_xlsx()).json()
    assert p["sheets"] == ["Resumen", "Ventas"] and p["options"]["sheet"] == "Resumen"
    r = client.send("POST", f"/api/datasets/uploads/{p['id']}/sheet", json={"sheet": "Ventas"})
    assert r.status_code == 200 and r.json()["options"]["sheet"] == "Ventas" and r.json()["row_count"] == 2
    assert client.send("POST", f"/api/datasets/uploads/{p['id']}/sheet", json={"sheet": "Nope"}).status_code == 422
    other = make_client()
    other.register("x@example.com")
    assert other.send("POST", f"/api/datasets/uploads/{p['id']}/sheet", json={"sheet": "Ventas"}).status_code == 404


def test_platform_panel_is_only_for_configured_admins(client, make_client, monkeypatch):
    client.register("ana@example.com")
    assert client.get("/api/platform/me").json() == {"admin": False}
    assert client.get("/api/platform/organizations").status_code == 403
    admin = make_client()
    admin.register("ops@example.com", org="Operación")
    monkeypatch.setattr(get_settings(), "platform_admin_emails", "OPS@example.com, otra@example.com")
    # Sin verificar el correo no hay panel: nadie puede adelantarse a registrar el correo del operador.
    assert admin.get("/api/platform/me").json() == {"admin": False}
    assert admin.get("/api/platform/organizations").status_code == 403
    verify_email(admin, "ops@example.com")
    assert admin.get("/api/platform/me").json() == {"admin": True}
    orgs = admin.get("/api/platform/organizations").json()
    target = next(o for o in orgs if o["name"] != "Operación")
    assert target["plan"] == "free" and target["members"] == 1 and "ai_spend_month" in target
    assert (
        admin.send("POST", f"/api/platform/organizations/{target['id']}/plan", json={"plan": "premium"}).status_code
        == 200
    )
    assert client.get("/api/organizations/current/subscription").json()["plan"]["code"] == "premium"
    assert (
        client.send("POST", f"/api/platform/organizations/{target['id']}/plan", json={"plan": "free"}).status_code
        == 403
    )
    bogus = "00000000-0000-0000-0000-000000000000"
    assert admin.send("POST", f"/api/platform/organizations/{bogus}/plan", json={"plan": "free"}).status_code == 404
    # Con miles de organizaciones el panel no las baja todas: las más recientes, y búsqueda por nombre.
    newest = admin.get("/api/platform/organizations?limit=1").json()
    assert [o["name"] for o in newest] == [orgs[0]["name"]]
    found = admin.get("/api/platform/organizations?q=operaC").json()
    assert [o["name"] for o in found] == ["Operación"]
    assert admin.get("/api/platform/organizations?q=100%25_").json() == []  # % y _ se buscan como texto
    assert admin.get("/api/platform/organizations?limit=0").status_code == 422


@pytest.mark.parametrize("kind", ["hardware", "restaurant", "store"])
def test_sample_data_feeds_every_module(client, kind):
    from tests.test_agents import run

    client.register("ana@example.com")
    r = client.send("POST", "/api/datasets/samples", json={"kind": kind})
    assert r.status_code == 201 and len(r.json()["datasets"]) == 3
    names = {d["name"] for d in client.get("/api/datasets").json()}
    assert names == {"Movimientos (ejemplo)", "Inventario (ejemplo)", "Ventas por cliente (ejemplo)"}
    # No cuenta como importación del plan y no se puede cargar dos veces.
    assert client.get("/api/organizations/current/subscription").json()["tools"]["imports"]["used"] == 0
    assert client.send("POST", "/api/datasets/samples", json={"kind": kind}).status_code == 409
    fin = client.get("/api/finance/overview").json()
    assert len(fin["monthly"]) >= 11 and fin["metrics"]
    ids = {d["name"]: d["id"] for d in client.get("/api/datasets").json()}
    for agent, ds in (("inventory-analyst", "Inventario (ejemplo)"), ("customer-ops", "Ventas por cliente (ejemplo)")):
        activate(client, agent) if agent == "inventory-analyst" else None
        client.send("PUT", f"/api/agents/{agent}/activation", json={"active": True})
        ex = client.get(f"/api/agents/executions/{run(client, agent, ids[ds]).json()['id']}").json()
        assert ex["status"] in ("completed", "awaiting_approval"), ex
    model = client.get("/api/reality/model").json()
    assert model["state"]["financial"]["history_months"] >= 11 and model["profile"]["cash_available"]
    assert client.send("POST", "/api/datasets/samples", json={"kind": "nope"}).status_code == 422


def test_contact_form_emails_the_operator(make_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "platform_admin_emails", "ops@example.com")
    anon = make_client()
    mailer.outbox.clear()
    body = {
        "name": "Laura",
        "email": "laura@example.com",
        "topic": "sales",
        "message": "Quiero una demo para mi tienda.",
    }
    assert anon.http.post("/api/contact", json=body).status_code == 202
    assert mailer.outbox[-1].to == "ops@example.com" and "laura@example.com" in mailer.outbox[-1].text
    n = len(mailer.outbox)
    assert anon.http.post("/api/contact", json={**body, "website": "spam.example"}).status_code == 202
    assert len(mailer.outbox) == n  # el campo trampa descarta bots
    assert anon.http.post("/api/contact", json={**body, "name": "x\r\nBcc: a@b.c"}).status_code == 202
    assert "\n" not in mailer.outbox[-1].subject  # sin inyección de encabezados
    for _ in range(5):
        anon.http.post("/api/contact", json=body)
    assert anon.http.post("/api/contact", json=body).status_code == 429


def test_visit_referrer_keeps_only_plain_domains(make_client, owner_engine):
    anon = make_client()
    for ref in (
        "https://<script>.example/",
        "https://ex ample.com/",
        "javascript:alert(1)",
        "https://xn--and-6ma2c.mx/a?b=c",
    ):
        assert anon.http.post("/api/metrics/visit", json={"path": "/", "referrer": ref}).status_code == 204
    with owner_engine.begin() as c:
        refs = {r for (r,) in c.execute(text("SELECT referrer FROM page_visits"))}
    assert refs == {"", "xn--and-6ma2c.mx"}


def test_operator_can_verify_their_email_from_the_server(make_client, monkeypatch, capsys):
    from app import admin_cli

    admin = make_client()
    admin.register("ops@example.com", org="Operación")
    monkeypatch.setattr(get_settings(), "platform_admin_emails", "ops@example.com")
    assert admin_cli.main(["verify-email", "nadie@example.com", "--yes"]) == 1
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert admin_cli.main(["verify-email", "ops@example.com"]) == 1  # sin confirmar no cambia nada
    assert admin.get("/api/platform/me").json() == {"admin": False}
    monkeypatch.setattr("builtins.input", lambda _: "sí")
    assert admin_cli.main(["verify-email", "OPS@example.com"]) == 0
    assert admin.get("/api/platform/me").json() == {"admin": True}
    assert admin_cli.main(["verify-email", "ops@example.com"]) == 0  # repetirlo no hace daño
    assert admin_cli.main([]) == 2 and "verify-email" in capsys.readouterr().out


def test_contact_form_without_destination(make_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "platform_admin_emails", "")
    monkeypatch.setattr(get_settings(), "legal_contact_email", None)
    r = make_client().http.post("/api/contact", json={"name": "A", "email": "a@example.com", "message": "hola hola"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "contact.not_configured"


SHEET_V1 = b"Fecha,Concepto,Monto\n2026-10-01,Ventas,1000\n2026-10-02,Renta,-300\n"
SHEET_V2 = SHEET_V1 + b"2026-11-01,Ventas,1500\n2026-11-02,Renta,-300\n"


@pytest.fixture
def sheet(monkeypatch):
    from app.integrations import google

    state = {"content": SHEET_V1}
    monkeypatch.setattr(google, "sheet_as_csv", lambda db, org, sid, tab: ("Ventas - Hoja1.csv", state["content"]))
    return state


def _import_sheet(client):
    p = client.send(
        "POST", "/api/integrations/google/sheets/import", json={"spreadsheet_id": "abc123def456ghi", "tab": "Hoja1"}
    ).json()
    cols = [
        {"key": c["key"], "name": c["name"], "type": c["type"], "role": c["suggested_role"], "include": True}
        for c in p["report"]["columns"]
    ]
    return client.send(
        "POST", f"/api/datasets/uploads/{p['id']}/confirm", json={"name": "Ventas", "columns": cols}
    ).json()


def test_refresh_dataset_from_google_sheets(client, sheet):
    client.register("ana@example.com")
    ds = _import_sheet(client)
    assert next(d for d in client.get("/api/datasets").json() if d["id"] == ds["id"])["refreshable"] is True
    sheet["content"] = SHEET_V2
    r = client.send("POST", f"/api/datasets/{ds['id']}/refresh")
    assert r.status_code == 200 and r.json()["row_count"] == 4
    assert client.get("/api/organizations/current/subscription").json()["tools"]["imports"]["used"] == 2
    sheet["content"] = b"Fecha,Otra\n2026-10-01,1\n"
    bad = client.send("POST", f"/api/datasets/{ds['id']}/refresh")
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "dataset.columns_changed"
    assert client.get(f"/api/datasets/{ds['id']}").json()["row_count"] == 4  # nada se tocó
    other = import_dataset(client)
    assert client.send("POST", f"/api/datasets/{other['id']}/refresh").json()["error"]["code"] == "dataset.no_source"


def test_automation_refreshes_the_sheet_before_analyzing(client, sheet, owner_engine):
    client.register("ana@example.com")
    ds = _import_sheet(client)
    activate(client, "financial-analyst")
    body = {"name": "F", "agent_id": "financial-analyst", "dataset_id": ds["id"], "frequency": "daily", "hour": 8,
            "refresh_source": True}  # fmt: skip
    assert client.send("POST", "/api/automations", json=body).json()["refresh_source"] is True
    sheet["content"] = SHEET_V2
    with owner_engine.begin() as c:
        c.execute(text("UPDATE automations SET next_run_at = now() - interval '1 minute'"))
    assert automations.run_due() == 1
    assert client.get(f"/api/datasets/{ds['id']}").json()["row_count"] == 4
    # Si alguien cambia los encabezados de la hoja, la automatización avisa y no analiza datos viejos.
    sheet["content"] = b"Fecha,Monto\n2026-12-01,10\n"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE automations SET next_run_at = now() - interval '1 minute'"))
    assert automations.run_due() == 0
    err = client.get("/api/automations").json()[0]["last_error"]
    assert err["code"] == "dataset.columns_changed" and err["missing"] == ["Concepto"]
    assert client.get(f"/api/datasets/{ds['id']}").json()["row_count"] == 4


def test_automation_without_import_quota_reports_and_does_not_analyze_stale_data(client, sheet, owner_engine):
    client.register("ana@example.com")
    ds = _import_sheet(client)
    activate(client, "financial-analyst")
    body = {"name": "F", "agent_id": "financial-analyst", "dataset_id": ds["id"], "frequency": "daily", "hour": 8,
            "refresh_source": True}  # fmt: skip
    auto = client.send("POST", "/api/automations", json=body).json()
    fill_usage(owner_engine, client, "imports", 10_000)
    sheet["content"] = SHEET_V2
    with owner_engine.begin() as c:
        c.execute(text("UPDATE automations SET next_run_at = now() - interval '1 minute'"))
    assert automations.run_due() == 0  # no se lanzó ningún análisis con datos viejos
    got = next(x for x in client.get("/api/automations").json() if x["id"] == auto["id"])
    assert got["last_error"]["code"] == "plan.limit_reached" and got["last_error"]["tool"] == "imports"
    assert got["last_execution_id"] is None and got["next_run_at"] is not None
    assert client.get(f"/api/datasets/{ds['id']}").json()["row_count"] == 2  # las filas no cambiaron


def test_anonymous_visit_counts(make_client, owner_engine, monkeypatch):
    anon = make_client()
    for path, ref in [
        ("/", "https://www.google.com/search?q=x"),
        ("/", ""),
        ("/secret/admin", ""),
        ("/privacy", "https://facebook.com/"),
    ]:
        assert anon.http.post("/api/metrics/visit", json={"path": path, "referrer": ref}).status_code == 204
    with owner_engine.begin() as c:
        rows = {(p, r): n for p, r, n in c.execute(text("SELECT path, referrer, count FROM page_visits"))}
        cols = [
            r[0]
            for r in c.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'page_visits'")
            )
        ]
    assert rows == {("/", "www.google.com"): 1, ("/", ""): 1, ("other", ""): 1, ("/privacy", "facebook.com"): 1}
    assert set(cols) == {"day", "path", "referrer", "count"}  # sin IP ni identificadores
    admin = make_client()
    admin.register("ops@example.com")
    verify_email(admin, "ops@example.com")
    monkeypatch.setattr(get_settings(), "platform_admin_emails", "ops@example.com")
    m = admin.get("/api/platform/metrics").json()
    assert sum(v["count"] for v in m["visits"]) == 4 and m["referrers"][0]["host"] in ("www.google.com", "facebook.com")
    assert m["signups"][-1]["count"] >= 1 and m["organizations"] >= 1
