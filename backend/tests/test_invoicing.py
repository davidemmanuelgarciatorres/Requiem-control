"""Facturación CFDI con un Facturapi SIMULADO (en las pruebas nunca hay red ni facturas reales)."""
# ruff: noqa: F811 — los fixtures compartidos se importan y se reciben como parámetros (patrón de pytest)

import json

import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import text

from app import invoicing
from app.config import get_settings
from tests.test_ai_gateway import org_id
from tests.test_rls import app_conn, ctx  # noqa: F401 — conexión con el rol de la app
from tests.test_transfers import bank, operator  # noqa: F401 — fixtures compartidas

# RFC de pruebas que publica el SAT para ambientes de prueba (no es un contribuyente real).
FISCAL = {
    "rfc": " eku9003173c9 ",
    "legal_name": "Escuela   Kemper Urgate",
    "tax_system": "601",
    "zip": "42501",
    "cfdi_use": "G03",
    "email": "facturas@example.com",
}


class FakeFacturapi:
    """Imita las rutas de Facturapi que usamos (según su SDK oficial) y guarda cada petición recibida."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.invoices: list[dict] = []
        self.fail_next: tuple[int, dict] | None = None
        self.cut_after_create = False

    def posts(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests if r.method == "POST" and r.url.path == "/v2/invoices"]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        assert request.headers["authorization"] == "Bearer sk_test_fake"
        path = request.url.path
        if request.method == "POST" and path == "/v2/invoices":
            if self.fail_next:
                status, payload = self.fail_next
                self.fail_next = None
                return httpx2.Response(status, json=payload)
            body = json.loads(request.content)
            n = len(self.invoices) + 1
            inv = {"id": f"inv_{n}", "uuid": f"UUID-{n}", "status": "valid", "series": "A", "folio_number": n,
                   "total": body["items"][0]["product"]["price"], "livemode": False, "external_id": body["external_id"]}  # fmt: skip
            self.invoices.append(inv)
            if self.cut_after_create:  # Facturapi sí la creó, pero la respuesta nunca llegó
                self.cut_after_create = False
                raise httpx2.ConnectError("conexión cortada")
            return httpx2.Response(200, json=inv)
        if request.method == "GET" and path == "/v2/invoices":
            ext = request.url.params.get("external_id")
            return httpx2.Response(200, json={"data": [i for i in self.invoices if i["external_id"] == ext]})
        if request.method == "POST" and path.endswith("/email"):
            return httpx2.Response(200, json={"ok": True})
        if request.method == "GET" and path.endswith("/pdf"):
            return httpx2.Response(200, content=b"%PDF-1.7 prueba", headers={"content-type": "application/pdf"})
        if request.method == "GET" and path.endswith("/xml"):
            return httpx2.Response(200, content=b"<cfdi:Comprobante/>", headers={"content-type": "application/xml"})
        return httpx2.Response(404, json={"message": "No encontrado"})


@pytest.fixture
def facturapi(monkeypatch):
    fake = FakeFacturapi()
    monkeypatch.setattr(get_settings(), "facturapi_key", SecretStr("sk_test_fake"))
    monkeypatch.setattr(invoicing, "client_factory", lambda: httpx2.Client(transport=httpx2.MockTransport(fake)))
    return fake


def confirmed_payment(client, operator, months: int = 3) -> str:
    pid = client.send("POST", "/api/billing/transfer", json={"months": months}).json()["requests"][0]["id"]
    assert operator.send("POST", f"/api/platform/payments/{pid}", json={"confirm": True}).status_code == 200
    return pid


def test_invoicing_is_off_without_a_key(client, operator, bank, monkeypatch):
    def no_network():
        raise AssertionError("sin llave no se debe llamar a Facturapi")

    monkeypatch.setattr(invoicing, "client_factory", no_network)
    client.register("ana@example.com")
    assert client.get("/api/billing/fiscal-profile").json()["enabled"] is False
    pid = confirmed_payment(client, operator)
    r = operator.send("POST", f"/api/platform/payments/{pid}/invoice")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invoice.not_configured"
    assert operator.get("/api/platform/invoicing").json() == {"configured": False, "mode": None}


def test_fiscal_profile_is_validated_and_private(client, make_client, facturapi):
    client.register("ana@example.com")
    for patch, code in [
        ({"rfc": "XAXX010101000"}, "fiscal.generic_rfc"),
        ({"rfc": "NO-ES-UN-RFC1"}, "fiscal.invalid_rfc"),
        ({"tax_system": "999"}, "fiscal.invalid_tax_system"),
        ({"zip": "4250A"}, "fiscal.invalid_zip"),
        ({"cfdi_use": "D01"}, "fiscal.invalid_use"),
    ]:
        r = client.send("PUT", "/api/billing/fiscal-profile", json={**FISCAL, **patch})
        assert r.status_code == 422 and r.json()["error"]["code"] == code, (patch, r.text)
    saved = client.send("PUT", "/api/billing/fiscal-profile", json=FISCAL).json()["profile"]
    assert saved["rfc"] == "EKU9003173C9" and saved["legal_name"] == "ESCUELA KEMPER URGATE"
    got = client.get("/api/billing/fiscal-profile").json()
    assert got["enabled"] is True and got["profile"]["zip"] == "42501" and "601" in got["tax_systems"]
    # Otra organización no ve estos datos; un Colíder los ve pero no los cambia (solo el Líder).
    other = make_client()
    other.register("beto@example.com")
    assert other.get("/api/billing/fiscal-profile").json()["profile"] is None
    co = make_client()
    co.register("co@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "co@example.com", "role": "admin"})
    co.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert co.get("/api/billing/fiscal-profile").json()["profile"]["rfc"] == "EKU9003173C9"
    assert co.send("PUT", "/api/billing/fiscal-profile", json=FISCAL).status_code == 403


def test_operator_issues_the_invoice_once_and_the_customer_downloads_it(
    client,
    make_client,
    operator,
    bank,
    facturapi,
):
    client.register("ana@example.com")
    client.send("PUT", "/api/billing/fiscal-profile", json=FISCAL)
    pid = confirmed_payment(client, operator, months=3)
    row = next(p for p in operator.get("/api/platform/payments").json() if p["id"] == pid)
    assert row["has_fiscal_profile"] is True and row["invoice"] is None
    # Solo quien opera la plataforma emite; el cliente no puede.
    assert client.send("POST", f"/api/platform/payments/{pid}/invoice").status_code == 403

    inv = operator.send("POST", f"/api/platform/payments/{pid}/invoice").json()
    assert inv["status"] == "issued" and inv["sat_uuid"] == "UUID-1" and inv["emailed"] is True
    sent = facturapi.posts()[0]
    assert sent["customer"] == {"legal_name": "ESCUELA KEMPER URGATE", "tax_id": "EKU9003173C9", "tax_system": "601",
                                "email": "facturas@example.com", "address": {"zip": "42501"}}  # fmt: skip
    product = sent["items"][0]["product"]
    assert product["price"] == 1200.0 and product["tax_included"] is True
    assert product["taxes"] == [{"type": "IVA", "rate": 0.16}] and product["product_key"] == "81112106"
    assert product["unit_key"] == "E48" and sent["items"][0]["quantity"] == 1
    assert (sent["payment_form"], sent["payment_method"], sent["use"], sent["currency"]) == ("03", "PUE", "G03", "MXN")
    assert sent["external_id"] == f"rc-{pid}" and sent["idempotency_key"] == f"rc-{pid}-1"
    emailed = [json.loads(r.content) for r in facturapi.requests if r.url.path.endswith("/email")]
    assert emailed == [{"email": "facturas@example.com"}]

    # Pulsar otra vez no crea otra factura.
    again = operator.send("POST", f"/api/platform/payments/{pid}/invoice").json()
    assert again["id"] == inv["id"] and len(facturapi.posts()) == 1
    row = next(p for p in operator.get("/api/platform/payments").json() if p["id"] == pid)
    assert row["invoice"]["status"] == "issued" and row["invoice"]["sat_uuid"] == "UUID-1"

    mine = client.get("/api/billing/invoices").json()
    assert len(mine) == 1 and mine[0]["status"] == "issued" and mine[0]["reference"].startswith("RC")
    pdf = client.http.get(f"/api/billing/invoices/{inv['id']}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF") and "attachment" in pdf.headers["content-disposition"]
    assert (
        client.http.get(f"/api/billing/invoices/{inv['id']}/xml").headers["content-type"].startswith("application/xml")
    )
    other = make_client()
    other.register("beto@example.com")
    assert other.http.get(f"/api/billing/invoices/{inv['id']}/pdf").status_code == 404  # aislada por organización
    assert other.get("/api/billing/invoices").json() == []

    # Un pago que aún no se confirma no se factura.
    pending = client.send("POST", "/api/billing/transfer", json={"months": 1}).json()["requests"][0]["id"]
    r = operator.send("POST", f"/api/platform/payments/{pending}/invoice")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invoice.payment_not_confirmed"


def test_rejected_invoice_can_be_retried_and_a_lost_response_is_not_duplicated(
    client,
    operator,
    bank,
    facturapi,
):
    client.register("ana@example.com")
    client.send("PUT", "/api/billing/fiscal-profile", json=FISCAL)
    pid = confirmed_payment(client, operator)
    facturapi.fail_next = (400, {"message": "El RFC del receptor no está en la lista de contribuyentes."})
    failed = operator.send("POST", f"/api/platform/payments/{pid}/invoice").json()
    assert failed["status"] == "failed" and "RFC del receptor" in failed["error_message"]
    row = next(p for p in operator.get("/api/platform/payments").json() if p["id"] == pid)
    assert row["invoice"]["status"] == "failed" and "RFC" in row["invoice"]["error_message"]
    # El cliente corrige sus datos y el operador reintenta: otra clave de idempotencia, una sola factura válida.
    client.send("PUT", "/api/billing/fiscal-profile", json={**FISCAL, "zip": "42502"})
    ok = operator.send("POST", f"/api/platform/payments/{pid}/invoice").json()
    assert ok["status"] == "issued" and [p["idempotency_key"] for p in facturapi.posts()] == [
        f"rc-{pid}-1",
        f"rc-{pid}-2",
    ]

    # Se corta la red justo después de que Facturapi la crea: el reintento la ADOPTA en vez de duplicarla.
    second = confirmed_payment(client, operator, months=1)
    facturapi.cut_after_create = True
    lost = operator.send("POST", f"/api/platform/payments/{second}/invoice").json()
    assert lost["status"] == "failed" and "contactar" in lost["error_message"]
    posts_before = len(facturapi.posts())
    adopted = operator.send("POST", f"/api/platform/payments/{second}/invoice").json()
    assert adopted["status"] == "issued" and len(facturapi.posts()) == posts_before
    assert len([i for i in facturapi.invoices if i["external_id"] == f"rc-{second}"]) == 1


def test_without_fiscal_data_the_operator_is_told(client, operator, bank, facturapi):
    client.register("ana@example.com")
    pid = confirmed_payment(client, operator)
    row = next(p for p in operator.get("/api/platform/payments").json() if p["id"] == pid)
    assert row["has_fiscal_profile"] is False
    r = operator.send("POST", f"/api/platform/payments/{pid}/invoice")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invoice.no_fiscal_data"
    assert facturapi.requests == []
    assert operator.get("/api/platform/invoicing").json() == {"configured": True, "mode": "test"}


def test_fiscal_data_and_invoices_are_isolated_in_the_database(
    client,
    make_client,
    operator,
    bank,
    facturapi,
    app_conn,
):
    client.register("ana@example.com")
    client.send("PUT", "/api/billing/fiscal-profile", json=FISCAL)
    pid = confirmed_payment(client, operator)
    assert operator.send("POST", f"/api/platform/payments/{pid}/invoice").json()["status"] == "issued"
    beto = make_client()
    b = beto.register("beto@example.com").json()
    ctx(app_conn, b["user"]["id"], b["active_organization"]["id"])  # otra organización
    for table in ("fiscal_profiles", "invoices"):
        assert app_conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0, table
    ctx(app_conn)  # sin contexto
    for table in ("fiscal_profiles", "invoices"):
        assert app_conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0, table
    ctx(app_conn, "", org_id(client))  # la propia organización sí los ve
    assert app_conn.execute(text("SELECT count(*) FROM invoices")).scalar_one() == 1
