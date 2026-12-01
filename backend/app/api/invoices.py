"""Datos fiscales y facturas de la organización (CFDI). Si el servidor no tiene `FACTURAPI_KEY`, la función aparece
apagada y no se ofrece en la interfaz."""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, invoicing
from app.api.deps import AuthContext, require_permission
from app.db import get_db
from app.models import FiscalProfile, Invoice, PaymentRequest

router = APIRouter(prefix="/api/billing", tags=["billing"])


class FiscalProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rfc: str = Field(min_length=12, max_length=16)
    legal_name: str = Field(min_length=2, max_length=254)
    tax_system: str = Field(min_length=3, max_length=3)
    zip: str = Field(min_length=5, max_length=5)
    cfdi_use: str = Field(default="G03", min_length=3, max_length=4)
    email: EmailStr


def _profile_out(p: FiscalProfile | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {
        "rfc": p.rfc,
        "legal_name": p.legal_name,
        "tax_system": p.tax_system,
        "zip": p.zip,
        "cfdi_use": p.cfdi_use,
        "email": p.email,
    }


@router.get("/fiscal-profile")
def get_fiscal_profile(
    ctx: AuthContext = Depends(require_permission("billing.read")), db: Session = Depends(get_db, scope="function")
) -> dict[str, Any]:
    org = ctx.require_org()
    return {
        "enabled": invoicing.configured(),
        "profile": _profile_out(db.get(FiscalProfile, org.id)),
        "tax_systems": invoicing.TAX_SYSTEMS,
        "cfdi_uses": invoicing.CFDI_USES,
    }


@router.put("/fiscal-profile")
def put_fiscal_profile(
    body: FiscalProfileIn,
    ctx: AuthContext = Depends(require_permission("billing.manage")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    rfc = invoicing.validate_profile(body.rfc, body.tax_system, body.zip, body.cfdi_use)
    p = db.get(FiscalProfile, org.id) or FiscalProfile(organization_id=org.id)
    # La razón social va como aparece en la constancia de situación fiscal (en mayúsculas, sin el régimen).
    p.rfc, p.legal_name, p.tax_system = rfc, " ".join(body.legal_name.split()).upper(), body.tax_system
    p.zip, p.cfdi_use, p.email, p.updated_by = body.zip, body.cfdi_use, str(body.email), ctx.user.id
    db.add(p)
    audit.record(db, "billing.fiscal_profile_updated", organization_id=org.id, user_id=ctx.user.id)
    db.flush()
    return {"profile": _profile_out(p)}


@router.get("/invoices")
def list_invoices(
    ctx: AuthContext = Depends(require_permission("billing.read")), db: Session = Depends(get_db, scope="function")
) -> list[dict[str, Any]]:
    org = ctx.require_org()
    rows = db.execute(
        select(Invoice, PaymentRequest.reference)
        .join(PaymentRequest, PaymentRequest.id == Invoice.payment_request_id)
        .where(Invoice.organization_id == org.id)
        .order_by(Invoice.created_at.desc())
        .limit(100)
    ).all()
    return [invoicing.invoice_out(inv, ref) for inv, ref in rows]


@router.get("/invoices/{invoice_id}/{fmt}")
def download_invoice(
    invoice_id: UUID,
    fmt: Literal["pdf", "xml"],
    ctx: AuthContext = Depends(require_permission("billing.read")),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    org = ctx.require_org()
    content, media, filename = invoicing.download(db, org.id, invoice_id, fmt)
    return Response(
        content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Content-Type-Options": "nosniff"},
    )
