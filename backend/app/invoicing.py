"""Facturación electrónica (CFDI 4.0) con Facturapi — PREPARADA y APAGADA mientras no exista `FACTURAPI_KEY`.

- Cada organización guarda sus datos fiscales (receptor del CFDI).
- Quien opera la plataforma emite la factura de un pago YA CONFIRMADO con un botón: es una decisión humana, nunca
  se emite sola. La clave de idempotencia (una por pago) evita duplicados aunque se pulse dos veces o falle la red.
- La llave del proveedor vive solo en el servidor. Con una llave de prueba (`sk_test_…`) Facturapi no timbra ante
  el SAT: sirve para ensayar el flujo completo sin efectos fiscales. Para facturas reales se usa `sk_live_…` y se
  configuran el emisor y su CSD en el panel de Facturapi (no en esta app).

Referencia: SDK oficial `facturapi` (npm) — base `https://www.facturapi.io/v2`, autenticación `Bearer`.
"""

import logging
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx2
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.db import set_tenant_context
from app.errors import ApiError, not_found
from app.models import FiscalProfile, Invoice, PaymentRequest

log = logging.getLogger("requiem.invoicing")

API = "https://www.facturapi.io/v2"
PROVIDER = "facturapi"
PAYMENT_FORM_TRANSFER = "03"  # c_FormaPago del SAT: transferencia electrónica de fondos
UNIT_KEY_SERVICE = "E48"  # c_ClaveUnidad del SAT: unidad de servicio

# Regímenes fiscales del receptor (c_RegimenFiscal) habituales para quien paga una suscripción de software.
TAX_SYSTEMS: dict[str, str] = {
    "601": "General de Ley Personas Morales",
    "603": "Personas Morales con Fines no Lucrativos",
    "606": "Arrendamiento",
    "612": "Personas Físicas con Actividades Empresariales y Profesionales",
    "620": "Sociedades Cooperativas de Producción",
    "621": "Incorporación Fiscal",
    "622": "Actividades Agrícolas, Ganaderas, Silvícolas y Pesqueras",
    "623": "Opcional para Grupos de Sociedades",
    "624": "Coordinados",
    "625": "Actividades Empresariales con ingresos a través de Plataformas Tecnológicas",
    "626": "Régimen Simplificado de Confianza",
}
# Usos del CFDI (c_UsoCFDI) que tienen sentido para una suscripción.
CFDI_USES: dict[str, str] = {
    "G03": "Gastos en general",
    "G01": "Adquisición de mercancías",
    "S01": "Sin efectos fiscales",
}

_RFC = re.compile(r"^[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}$")
GENERIC_RFCS = {"XAXX010101000", "XEXX010101000"}

# Fábrica del cliente HTTP (las pruebas la sustituyen por un transporte simulado; nunca hay red en las pruebas).
client_factory: Callable[[], httpx2.Client] = lambda: httpx2.Client(timeout=30.0)  # noqa: E731


class ProviderError(Exception):
    def __init__(self, code: str, message: str, provider_code: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.provider_code = provider_code


def configured() -> bool:
    key = get_settings().facturapi_key
    return bool(key and key.get_secret_value().strip())


def livemode() -> bool:
    key = get_settings().facturapi_key
    return bool(key and key.get_secret_value().startswith("sk_live_"))


def status() -> dict[str, Any]:
    """Para la pantalla de estado: apagada / modo de prueba / facturas reales (sin exponer la llave)."""
    if not configured():
        return {"configured": False, "mode": None}
    return {"configured": True, "mode": "live" if livemode() else "test"}


def normalize_rfc(raw: str) -> str:
    return re.sub(r"[\s-]", "", raw).upper()


def validate_profile(rfc: str, tax_system: str, zip_code: str, cfdi_use: str) -> str:
    """Valida el formato (el SAT y Facturapi verifican además que el RFC exista y coincida). Devuelve el RFC limpio."""
    clean = normalize_rfc(rfc)
    if clean in GENERIC_RFCS:
        raise ApiError(422, "fiscal.generic_rfc", "Para facturar se necesita tu RFC, no el genérico.", {"field": "rfc"})
    if not _RFC.match(clean):
        raise ApiError(422, "fiscal.invalid_rfc", "El RFC no tiene un formato válido.", {"field": "rfc"})
    if tax_system not in TAX_SYSTEMS:
        raise ApiError(422, "fiscal.invalid_tax_system", "Elige un régimen fiscal.", {"field": "tax_system"})
    if not re.fullmatch(r"\d{5}", zip_code):
        raise ApiError(422, "fiscal.invalid_zip", "El código postal debe tener 5 dígitos.", {"field": "zip"})
    if cfdi_use not in CFDI_USES:
        raise ApiError(422, "fiscal.invalid_use", "Elige el uso del CFDI.", {"field": "cfdi_use"})
    return clean


def _call(method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, str] | None = None) -> Any:
    key = get_settings().facturapi_key
    if not configured() or key is None:
        raise ApiError(409, "invoice.not_configured", "La facturación no está configurada en el servidor.")
    headers = {"Authorization": f"Bearer {key.get_secret_value().strip()}"}
    try:
        with client_factory() as http:
            r = http.request(method, f"{API}{path}", json=body, params=params, headers=headers)
    except httpx2.HTTPError as e:
        raise ProviderError("invoice.unreachable", "No se pudo contactar a Facturapi.") from e
    if r.status_code >= 400:
        data: dict[str, Any] = {}
        try:
            data = r.json() if "json" in r.headers.get("content-type", "") else {}
        except ValueError:
            data = {}
        message = str(data.get("message") or f"Facturapi respondió {r.status_code}.")[:500]
        provider_code = str(data.get("code")) if data.get("code") else None
        code = "invoice.duplicate" if provider_code == "idempotency_key_in_use" else "invoice.rejected"
        raise ProviderError(code, message, provider_code)
    return r


def _invoice_body(pay: PaymentRequest, profile: FiscalProfile, attempt: int) -> dict[str, Any]:
    months = pay.months
    period = "1 mes" if months == 1 else f"{months} meses"
    return {
        "customer": {
            "legal_name": profile.legal_name,
            "tax_id": profile.rfc,
            "tax_system": profile.tax_system,
            "email": profile.email,
            "address": {"zip": profile.zip},
        },
        "items": [
            {
                "quantity": 1,
                "product": {
                    "description": f"Suscripción REQUIEM CONTROL Premium, {period} (referencia {pay.reference})",
                    "product_key": get_settings().invoice_product_key,
                    "price": round(pay.amount_cents / 100, 2),
                    "tax_included": True,  # el precio publicado ya incluye IVA
                    "taxes": [{"type": "IVA", "rate": 0.16}],
                    "unit_key": UNIT_KEY_SERVICE,
                    "unit_name": "Servicio",
                },
            }
        ],
        "payment_form": PAYMENT_FORM_TRANSFER,
        "payment_method": "PUE",
        "use": profile.cfdi_use,
        "currency": pay.currency,
        "external_id": f"rc-{pay.id}",  # para encontrarla después aunque se haya cortado la red
        "idempotency_key": f"rc-{pay.id}-{attempt}",  # un reintento tras corregir datos usa otra clave
    }


def _find_existing(pay: PaymentRequest) -> dict[str, Any] | None:
    """Factura válida (o timbrándose) que Facturapi ya tenga para este pago: se adopta en vez de duplicarla."""
    found = _call("GET", "/invoices", params={"external_id": f"rc-{pay.id}"}).json()
    for item in found.get("data") or []:
        if item.get("status") in ("valid", "pending"):
            return dict(item)
    return None


def _apply(inv: Invoice, data: dict[str, Any]) -> None:
    inv.provider_id = str(data.get("id") or "") or None
    inv.sat_uuid = str(data.get("uuid") or "") or None
    inv.series = str(data.get("series") or "") or None
    inv.folio = str(data.get("folio_number")) if data.get("folio_number") is not None else None
    if data.get("livemode") is not None:
        inv.livemode = bool(data.get("livemode"))
    state = data.get("status")
    if state == "valid":
        inv.status, inv.issued_at, inv.error_code, inv.error_message = "issued", datetime.now(UTC), None, None
    elif state == "pending":
        inv.status = "pending"  # el timbrado sigue en curso; se puede consultar de nuevo
    else:
        inv.status, inv.error_code = "failed", "invoice.rejected"
        inv.error_message = f"Facturapi devolvió el estado «{state}»."


def issue(db: Session, payment_id: uuid.UUID, operator_id: uuid.UUID) -> Invoice:
    """Emite (o recupera) el CFDI de un pago confirmado. Idempotente por pago."""
    if not configured():
        raise ApiError(409, "invoice.not_configured", "La facturación no está configurada en el servidor.")
    org_id = db.execute(text("SELECT platform_payment_org(:i)"), {"i": payment_id}).scalar()
    if org_id is None:
        raise not_found("payment")
    set_tenant_context(db, user_id=None, org_id=org_id)
    # Bloquea el pago mientras se emite: dos clics simultáneos no generan dos facturas.
    pay = db.execute(
        select(PaymentRequest).where(PaymentRequest.id == payment_id).with_for_update()
    ).scalar_one_or_none()
    if pay is None:
        raise not_found("payment")
    if pay.status != "confirmed":
        raise ApiError(409, "invoice.payment_not_confirmed", "Solo se factura un pago ya confirmado.")
    profile = db.get(FiscalProfile, org_id)
    if profile is None:
        raise ApiError(409, "invoice.no_fiscal_data", "El cliente todavía no capturó sus datos fiscales.")
    inv = db.execute(select(Invoice).where(Invoice.payment_request_id == payment_id)).scalar_one_or_none()
    if inv is not None and inv.status == "issued":
        return inv
    if inv is None:
        inv = Invoice(
            organization_id=org_id,
            payment_request_id=payment_id,
            provider=PROVIDER,
            total_cents=pay.amount_cents,
            currency=pay.currency,
            livemode=livemode(),
            status="pending",
            attempts=0,
            created_by=operator_id,
        )
        db.add(inv)
    try:
        data: dict[str, Any] | None = None
        if inv.provider_id and inv.status == "pending":  # se pidió y quedó timbrándose: se consulta su estado
            data = dict(_call("GET", f"/invoices/{inv.provider_id}").json())
        elif inv.attempts > 0:  # ya se intentó: si Facturapi sí la creó (p. ej. se cortó la red), se adopta
            data = _find_existing(pay)
        if data is None:
            inv.attempts += 1
            data = dict(_call("POST", "/invoices", _invoice_body(pay, profile, inv.attempts)).json())
        _apply(inv, data)
    except ProviderError as e:
        inv.status, inv.error_code, inv.error_message = "failed", e.code, e.message
    db.flush()
    if inv.status == "issued" and inv.emailed_at is None and inv.provider_id:
        try:  # Facturapi envía el PDF y el XML al correo del cliente; si falla, la factura sigue siendo válida
            _call("POST", f"/invoices/{inv.provider_id}/email", {"email": profile.email})
            inv.emailed_at = datetime.now(UTC)
        except ProviderError as e:
            log.warning("La factura %s se emitió pero no se pudo enviar por correo: %s", inv.id, e.code)
    audit.record(
        db,
        "invoice.issued" if inv.status == "issued" else f"invoice.{inv.status}",
        organization_id=None,
        user_id=operator_id,
        target_type="payment_request",
        target_id=payment_id,
        details={"status": inv.status, "livemode": inv.livemode, "error": inv.error_code},
    )
    db.flush()
    return inv


def download(db: Session, org_id: uuid.UUID, invoice_id: uuid.UUID, fmt: str) -> tuple[bytes, str, str]:
    """PDF o XML de una factura emitida de la organización (se pide a Facturapi con la llave del servidor)."""
    inv = db.get(Invoice, invoice_id)
    if inv is None or inv.organization_id != org_id:
        raise not_found("invoice")
    if inv.status != "issued" or not inv.provider_id:
        raise ApiError(409, "invoice.not_issued", "Esta factura todavía no se emite.")
    try:
        r = _call("GET", f"/invoices/{inv.provider_id}/{fmt}")
    except ProviderError as e:
        raise ApiError(502, e.code, e.message) from e
    media = "application/pdf" if fmt == "pdf" else "application/xml"
    name = f"factura-{inv.series or ''}{inv.folio or inv.sat_uuid or inv.id}.{fmt}"
    return r.content, media, re.sub(r"[^A-Za-z0-9._-]", "", name)


def invoice_out(inv: Invoice, reference: str | None = None) -> dict[str, Any]:
    return {
        "id": str(inv.id),
        "payment_request_id": str(inv.payment_request_id),
        "reference": reference,
        "status": inv.status,
        "sat_uuid": inv.sat_uuid,
        "series": inv.series,
        "folio": inv.folio,
        "total_cents": inv.total_cents,
        "currency": inv.currency,
        "livemode": inv.livemode,
        "error_message": inv.error_message if inv.status == "failed" else None,
        "emailed": inv.emailed_at is not None,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "issued_at": inv.issued_at.isoformat() if inv.issued_at else None,
    }
