"""Prueba gratis de Premium, avisos de uso al 80 % y envío por correo de reportes programados.

Ninguna de estas funciones cobra nada: la prueba no pide tarjeta y al terminar la organización vuelve sola al
plan gratuito (sin cargos). Los avisos y reportes solo se envían si el correo está configurado.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import audit, billing, entitlements, mailer
from app.config import get_settings
from app.db import _session_factory, set_tenant_context
from app.errors import ApiError
from app.models import AgentExecution, Automation, Organization, OrganizationMember, Role, Subscription, User

log = logging.getLogger("requiem.growth")
TRIAL_DAYS = 14
ALERT_THRESHOLD = 0.8


def _apply(db: Session, org_id: uuid.UUID, plan: str, status: str, period_end: datetime | None) -> None:
    db.execute(
        text("SELECT billing_apply(:o, :p, :s, 'trial', NULL, NULL, :e, false)"),
        {"o": org_id, "p": plan, "s": status, "e": period_end},
    )


def trial_info(db: Session, org: Organization, sub: Subscription) -> dict[str, object]:
    on_trial = sub.provider == "trial" and sub.status == "trialing"
    return {
        "available": org.trial_used_at is None and sub.plan.code == "free",
        "active": on_trial,
        "ends_at": sub.current_period_end.isoformat() if on_trial and sub.current_period_end else None,
        "days": TRIAL_DAYS,
    }


def start_trial(db: Session, org: Organization, user_id: uuid.UUID) -> datetime:
    sub = billing.current(db, org.id)
    if org.trial_used_at is not None:
        raise ApiError(409, "billing.trial_used", "Tu organización ya usó su prueba gratis.")
    if sub.plan.code != "free":
        raise ApiError(409, "billing.already_premium", "Tu organización ya tiene Premium.")
    ends = datetime.now(UTC) + timedelta(days=TRIAL_DAYS)
    _apply(db, org.id, "premium", "trialing", ends)
    org.trial_used_at = datetime.now(UTC)
    audit.record(
        db, "billing.trial_started", organization_id=org.id, user_id=user_id, details={"ends_at": ends.isoformat()}
    )
    db.flush()
    return ends


def _org_ids(db: Session) -> list[uuid.UUID]:
    return [r[0] for r in db.execute(text("SELECT * FROM all_organization_ids()")).all()]


def expire_trials() -> int:
    """Las pruebas vencidas vuelven al plan gratuito (nunca se convierten en un cobro)."""
    n = 0
    with _session_factory()() as db:
        for org_id in _org_ids(db):
            set_tenant_context(db, user_id=None, org_id=org_id)
            sub = db.execute(select(Subscription).where(Subscription.organization_id == org_id)).scalar_one_or_none()
            if (
                sub
                and sub.provider == "trial"
                and sub.status == "trialing"
                and sub.current_period_end
                and sub.current_period_end < datetime.now(UTC)
            ):
                _apply(db, org_id, "free", "active", None)
                audit.record(db, "billing.trial_ended", organization_id=org_id)
                n += 1
            db.commit()
    return n


def _recipients(db: Session, org_id: uuid.UUID, roles: tuple[str, ...] = ("owner", "admin")) -> list[User]:
    return list(
        db.execute(
            select(User)
            .join(OrganizationMember, OrganizationMember.user_id == User.id)
            .join(Role, Role.id == OrganizationMember.role_id)
            .where(OrganizationMember.organization_id == org_id, Role.code.in_(roles), User.is_active)
        ).scalars()
    )


TOOL_NAMES = {
    "es": {"assistant": "consultas de IA", "imports": "importaciones", "exports": "exportaciones"},
    "en": {"assistant": "AI queries", "imports": "imports", "exports": "exports"},
}


def scan_usage_alerts() -> int:
    """Avisa (una vez por herramienta y mes) cuando una organización usa ≥ 80 % de un límite mensual."""
    if not mailer.configured():
        return 0
    sent = 0
    period = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with _session_factory()() as db:
        for org_id in _org_ids(db):
            set_tenant_context(db, user_id=None, org_id=org_id)
            org = db.get(Organization, org_id)
            if org is None:
                continue
            for tool, u in entitlements.usage_summary(db, org_id).items():
                if u["limit"] <= 0 or u["used"] / u["limit"] < ALERT_THRESHOLD:
                    continue
                claimed = db.execute(
                    text(
                        "INSERT INTO usage_alerts (organization_id, tool, period_start) VALUES (:o, :t, :p) "
                        "ON CONFLICT DO NOTHING RETURNING tool"
                    ),
                    {"o": org_id, "t": tool, "p": period},
                ).first()
                if claimed is None:
                    continue
                for user in _recipients(db, org_id):
                    lang = "en" if user.preferred_language == "en" else "es"
                    mailer.send_template(
                        user.email,
                        "usage",
                        lang,
                        org=org.name,
                        tool=TOOL_NAMES[lang][tool],
                        used=u["used"],
                        limit=u["limit"],
                        link=f"{get_settings().public_app_url}/settings#plan",
                    )
                sent += 1
            db.commit()
    return sent


def notify_report(db: Session, execution: AgentExecution) -> bool:
    """Si la ejecución vino de una automatización con «enviar por correo», manda el resumen a sus destinatarios."""
    a = db.execute(
        select(Automation).where(Automation.last_execution_id == execution.id, Automation.email_report)
    ).scalar_one_or_none()
    if a is None or not mailer.configured():
        return False
    summary = ((execution.output or {}).get("summary") or {}).get("text") or ""
    org = db.get(Organization, execution.organization_id)
    for user in _recipients(db, execution.organization_id, ("owner", "admin", "manager")):
        lang = "en" if user.preferred_language == "en" else "es"
        mailer.send_template(
            user.email,
            "report",
            lang,
            name=a.name,
            org=org.name if org else "",
            summary=summary[:2000] or "—",
            link=f"{get_settings().public_app_url}/agents/runs/{execution.id}",
        )
    return True
