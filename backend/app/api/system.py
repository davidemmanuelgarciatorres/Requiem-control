"""Estado técnico del sistema: SOLO para propietario/administrador (permiso org.update).

Aquí se concentran los avisos que son para quien administra la app (proveedor de IA, variables
que faltan, entorno), para que no aparezcan en las pantallas del usuario final.
"""

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import ai_gateway, billing, entitlements, invoicing, mailer, transfers
from app.agents.providers import provider_configured, provider_status
from app.api import contact
from app.api.deps import AuthContext, require_permission
from app.config import get_settings
from app.db import get_db
from app.integrations import google
from app.models import Plan

router = APIRouter(prefix="/api/system", tags=["system"])
legal_router = APIRouter(prefix="/api/legal", tags=["legal"])
public_router = APIRouter(prefix="/api/public", tags=["public"])

LEGAL_FIELDS = ("legal_entity_name", "legal_address", "legal_contact_email", "legal_updated_on")


def legal_missing() -> list[str]:
    s = get_settings()
    return [f.upper() for f in LEGAL_FIELDS if not (getattr(s, f) or "").strip()]


@legal_router.get("")
def legal_info() -> dict[str, Any]:
    """Público: datos del responsable para el aviso de privacidad y los términos. Si faltan, la
    página muestra marcadores visibles en lugar de inventarlos."""
    s = get_settings()
    return {
        "entity_name": s.legal_entity_name,
        "address": s.legal_address,
        "contact_email": s.legal_contact_email,
        "updated_on": s.legal_updated_on,
        "complete": not legal_missing(),
    }


@public_router.get("/capabilities")
def capabilities() -> dict[str, bool]:
    """Público: qué servicios externos funcionan en este servidor, para que las páginas solo prometan lo que funciona
    (Google y Gmail, la IA real, el correo, el contacto, el pago de Premium). No dice qué falta ni cómo está
    configurado."""
    return {
        "google": not google.missing_configuration(),
        "ai": not provider_status().simulated,
        "email": mailer.configured(),
        "contact": contact.available(),
        "payments": not billing.missing_configuration() or transfers.bank_details() is not None,
    }


def _ai_costs(db: Session, org_id: Any) -> dict[str, Any]:
    """Modelos por plan, gasto del mes y pausas. Nunca incluye claves: solo si están configuradas."""
    s = get_settings()
    ent = entitlements.for_organization(db, org_id)
    plans = db.execute(select(Plan).where(Plan.is_public.is_(True)).order_by(Plan.price_cents)).scalars()
    routing = {}
    for p in plans:
        f = p.features or {}
        routing[p.code] = {"simple": f.get("ai_model_simple"), "complex": f.get("ai_model_complex")}
    cooldowns = db.execute(text("SELECT provider, until FROM ai_provider_cooldowns WHERE until > now()")).all()
    return {
        "enabled": s.ai_provider != "mock",
        "providers": {name: provider_configured(name) for name in ("gemini", "anthropic")},
        "routing": routing,
        "org_spend_usd": round(ai_gateway.org_spend_this_month(db, org_id), 6),
        "org_budget_usd": float(ent.features.get("ai_monthly_budget_usd", 0.5)),
        "global_spend_usd": round(ai_gateway.global_spend_this_month(db), 6),
        "global_budget_usd": s.ai_global_monthly_budget_usd,
        "cooldowns": [{"provider": p, "until": u.isoformat()} for p, u in cooldowns],
        "by_agent": ai_gateway.usage_by_agent(db, org_id),
    }


@router.get("/status")
def system_status(
    ctx: AuthContext = Depends(require_permission("org.update")), db: Session = Depends(get_db, scope="function")
) -> dict[str, Any]:
    s = get_settings()
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
    ai = provider_status()
    org = ctx.require_org()
    return {
        "environment": s.environment,
        "database": database,
        "ai": {
            "provider": ai.provider,
            "model": ai.model,
            "simulated": ai.simulated,
            "configured": ai.configured,
            "requested": s.ai_provider,
            "note": ai.note,
        },
        "google": {
            "missing": google.missing_configuration(),
            "plan_allows": google.plan_allows(db, org.id),
            "dev_override": s.allow_integrations_on_free,
        },
        "billing": {"missing": billing.missing_configuration(), "test_mode": billing.test_mode()},
        "invoicing": invoicing.status(),
        "worker": s.execution_mode,
        "email": {"provider": s.email_provider, "configured": mailer.configured()},
        "security": {"cookie_secure": s.cookie_secure},
        "legal": {"missing": legal_missing()},
        "ai_costs": _ai_costs(db, org.id),
    }
