"""Panel interno de la plataforma (solo para quien opera REQUIEM, definido en PLATFORM_ADMIN_EMAILS).

Muestra un resumen agregado de las organizaciones (plan, miembros, gasto de IA del mes). No muestra datos de
negocio de nadie. Permite asignar un plan manualmente (p. ej. clientes que pagan por transferencia).
"""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import audit, invoicing, transfers
from app.api.deps import AuthContext, client_ip, get_auth
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import User

router = APIRouter(prefix="/api/platform", tags=["platform"])
ORG_LIST_LIMIT = 100  # organizaciones por consulta: el panel muestra las más recientes y busca por nombre


def is_platform_admin(user: User) -> bool:
    """El correo debe estar en PLATFORM_ADMIN_EMAILS **y verificado**. Sin la verificación, cualquiera que
    registrara ese correo antes que el operador entraría al panel (confirmar pagos, cambiar planes)."""
    allowed = {e.strip().lower() for e in get_settings().platform_admin_emails.split(",") if e.strip()}
    return user.email_verified_at is not None and str(user.email).lower() in allowed


def require_platform_admin(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
    if not is_platform_admin(ctx.user):
        raise ApiError(403, "auth.forbidden", "No tienes permiso.")
    return ctx


@router.get("/me")
def me(ctx: AuthContext = Depends(get_auth)) -> dict[str, bool]:
    return {"admin": is_platform_admin(ctx.user)}


@router.get("/organizations")
def organizations(
    q: str = Query("", max_length=100),
    limit: int = Query(ORG_LIST_LIMIT, ge=1, le=500),
    _: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db, scope="function"),
) -> list[dict[str, Any]]:
    """Las más recientes primero; con `q`, las que contienen ese texto en el nombre (sin distinguir mayúsculas)."""
    term = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows = (
        db.execute(
            text(
                "SELECT * FROM platform_overview() WHERE (:term = '' OR name ILIKE '%' || :term || '%' ESCAPE '\\') "
                "ORDER BY created_at DESC LIMIT :limit"
            ),
            {"term": term, "limit": limit},
        )
        .mappings()
        .all()
    )
    return [
        {
            "id": str(r["id"]),
            "name": r["name"],
            "created_at": r["created_at"].isoformat(),
            "plan": r["plan"],
            "status": r["status"],
            "members": int(r["members"]),
            "ai_spend_month": float(r["ai_spend_month"]),
        }
        for r in rows
    ]


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: Literal["free", "premium"]


@router.post("/organizations/{org_id}/plan")
def set_plan(
    org_id: UUID,
    body: PlanIn,
    request: Request,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, str]:
    ids = {r[0] for r in db.execute(text("SELECT * FROM all_organization_ids()")).all()}
    if org_id not in ids:
        raise not_found("organization")
    db.execute(
        text("SELECT billing_apply(:o, :p, 'active', 'manual', NULL, NULL, NULL, false)"), {"o": org_id, "p": body.plan}
    )
    audit.record(
        db,
        "platform.plan_set",
        organization_id=None,  # acción del operador: no se escribe en la auditoría de otra organización
        target_type="organization",
        target_id=org_id,
        user_id=ctx.user.id,
        ip=client_ip(request),
        details={"plan": body.plan},
    )
    return {"plan": body.plan}


@router.get("/payments")
def payments(
    _: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db, scope="function")
) -> list[dict[str, Any]]:
    rows = transfers.platform_list(db)
    # Estado de la factura de cada pago confirmado (sin datos fiscales; solo si los capturó o no).
    inv = {
        str(r["payment_id"]): r for r in db.execute(text("SELECT * FROM platform_payment_invoices()")).mappings().all()
    }
    for row in rows:
        i = inv.get(row["id"])
        row["has_fiscal_profile"] = bool(i and i["has_fiscal_profile"])
        row["invoice"] = (
            {"status": i["status"], "sat_uuid": i["sat_uuid"], "error_message": i["error_message"]}
            if i and i["status"]
            else None
        )
    return rows


@router.get("/invoicing")
def invoicing_status(_: AuthContext = Depends(require_platform_admin)) -> dict[str, Any]:
    return invoicing.status()


@router.post("/payments/{payment_id}/invoice")
def issue_invoice(
    payment_id: UUID,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Emite el CFDI de un pago ya confirmado (decisión de quien opera; nunca automática). Idempotente."""
    return invoicing.invoice_out(invoicing.issue(db, payment_id, ctx.user.id))


class DecideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool


@router.post("/payments/{payment_id}")
def decide_payment(
    payment_id: UUID,
    body: DecideIn,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Confirmar SOLO después de ver el depósito en tu banco. Atómico: no se puede confirmar dos veces."""
    out = transfers.decide(db, payment_id, ctx.user.id, body.confirm)
    if body.confirm and out["paid_until"]:
        transfers.notify_confirmed(db, UUID(out["organization_id"]), out["paid_until"])
    return out


@router.get("/metrics")
def metrics(
    _: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db, scope="function")
) -> dict[str, Any]:
    """Últimos 30 días: visitas a páginas públicas, sitios de origen, registros y organizaciones que pagan."""
    visits = db.execute(
        text("SELECT day, sum(count) FROM page_visits WHERE day >= current_date - 29 GROUP BY day ORDER BY day")
    ).all()
    refs = db.execute(
        text(
            "SELECT referrer, sum(count) AS n FROM page_visits WHERE day >= current_date - 29 AND referrer <> '' "
            "GROUP BY referrer ORDER BY n DESC LIMIT 8"
        )
    ).all()
    signups = db.execute(text("SELECT * FROM platform_signups(30)")).all()
    overview = db.execute(text("SELECT plan, status FROM platform_overview()")).all()
    return {
        "visits": [{"day": d.isoformat(), "count": int(n)} for d, n in visits],
        "referrers": [{"host": h, "count": int(n)} for h, n in refs],
        "signups": [{"day": d.isoformat(), "count": int(n)} for d, n in signups],
        "organizations": len(overview),
        "paying": sum(1 for p, s in overview if p == "premium" and s == "active"),
        "trialing": sum(1 for p, s in overview if s == "trialing"),
    }
