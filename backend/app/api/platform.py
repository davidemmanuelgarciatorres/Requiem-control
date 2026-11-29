"""Panel interno de la plataforma (solo para quien opera REQUIEM, definido en PLATFORM_ADMIN_EMAILS).

Muestra un resumen agregado de las organizaciones (plan, miembros, gasto de IA del mes). No muestra datos de
negocio de nadie. Permite asignar un plan manualmente (p. ej. clientes que pagan por transferencia).
"""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import AuthContext, client_ip, get_auth
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError, not_found

router = APIRouter(prefix="/api/platform", tags=["platform"])


def is_platform_admin(email: str) -> bool:
    allowed = {e.strip().lower() for e in get_settings().platform_admin_emails.split(",") if e.strip()}
    return email.lower() in allowed


def require_platform_admin(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
    if not is_platform_admin(str(ctx.user.email)):
        raise ApiError(403, "auth.forbidden", "No tienes permiso.")
    return ctx


@router.get("/me")
def me(ctx: AuthContext = Depends(get_auth)) -> dict[str, bool]:
    return {"admin": is_platform_admin(str(ctx.user.email))}


@router.get("/organizations")
def organizations(
    _: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = db.execute(text("SELECT * FROM platform_overview()")).mappings().all()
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
    db: Session = Depends(get_db),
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
