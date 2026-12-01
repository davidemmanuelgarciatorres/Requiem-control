"""Cobros (Fase 8): estado, suscribirse (Stripe Checkout), administrar (portal) y webhook firmado."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import audit, billing, growth, transfers
from app.api.deps import AuthContext, require_permission
from app.db import get_db

router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.get("/status")
def status(
    ctx: AuthContext = Depends(require_permission("billing.read")), db: Session = Depends(get_db, scope="function")
) -> dict[str, Any]:
    sub = billing.current(db, ctx.require_org().id)
    return {
        "configured": not billing.missing_configuration(),
        "test_mode": billing.test_mode(),
        "can_manage": "billing.manage" in ctx.permissions,
        "plan": sub.plan.code,
        "status": sub.status,
        "current_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
        "cancel_at_period_end": sub.cancel_at_period_end,
        "has_customer": bool(sub.provider_customer_id),
        "price_cents": next((p for p in [sub.plan.price_cents] if sub.plan.code == "premium"), None),
        "trial": growth.trial_info(db, ctx.require_org(), sub),
    }


@router.get("/transfer")
def transfer_status(
    ctx: AuthContext = Depends(require_permission("billing.read")), db: Session = Depends(get_db, scope="function")
) -> dict[str, Any]:
    """Pago por transferencia (SPEI): datos bancarios, montos y solicitudes de esta organización."""
    return transfers.status(db, ctx.require_org().id)


class TransferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    months: int = Field(ge=1, le=12)


@router.post("/transfer", status_code=201)
def transfer_request(
    body: TransferIn,
    ctx: AuthContext = Depends(require_permission("billing.manage")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    transfers.request(db, org.id, ctx.user.id, body.months)
    return transfers.status(db, org.id)


@router.post("/trial")
def start_trial(
    ctx: AuthContext = Depends(require_permission("billing.manage")), db: Session = Depends(get_db, scope="function")
) -> dict[str, str]:
    """Prueba gratis de Premium (14 días, una por organización, sin tarjeta y sin cobro al terminar)."""
    ends = growth.start_trial(db, ctx.require_org(), ctx.user.id)
    return {"ends_at": ends.isoformat()}


@router.post("/checkout")
def checkout(
    ctx: AuthContext = Depends(require_permission("billing.manage")), db: Session = Depends(get_db, scope="function")
) -> dict[str, str]:
    org = ctx.require_org()
    url = billing.checkout(db, org_id=org.id, user_email=str(ctx.user.email))
    audit.record(
        db,
        "billing.checkout_started",
        organization_id=org.id,
        user_id=ctx.user.id,
        target_type="subscription",
        target_id=None,
    )
    return {"url": url}


@router.post("/portal")
def portal(
    ctx: AuthContext = Depends(require_permission("billing.manage")), db: Session = Depends(get_db, scope="function")
) -> dict[str, str]:
    return {"url": billing.portal(db, org_id=ctx.require_org().id)}


@router.post("/webhook/stripe")
async def stripe_webhook(request: Request, db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    """Llamado por Stripe (sin sesión). La firma se verifica antes de leer el contenido."""
    payload = await request.body()
    if len(payload) > 512 * 1024:
        return {"result": "ignored"}
    result = billing.parse_and_handle(db, payload, request.headers.get("stripe-signature"))
    return {"result": result}
