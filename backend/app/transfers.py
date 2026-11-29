"""Pagos por transferencia bancaria (SPEI).

1. La organización pide pagar N meses de Premium → se crea una solicitud con una referencia única y se le
   muestran los datos bancarios configurados en el servidor (nunca en el código).
2. Quien opera la plataforma ve el depósito en su banco y lo confirma en el panel interno → Premium se activa
   hasta la fecha pagada (si ya tenía meses pagados, se suman).
3. Al vencer, el trabajador la regresa al plan gratuito. Nunca se cobra nada automáticamente.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import audit, billing, mailer
from app.config import get_settings
from app.db import _session_factory, set_tenant_context
from app.errors import ApiError
from app.models import Organization, PaymentRequest, Plan, Subscription, User

MONTHS = (1, 3, 6, 12)
# Descuento por pagar por adelantado (meses → % de descuento).
DISCOUNTS = {1: 0, 3: 0, 6: 5, 12: 10}
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin 0/O ni 1/I para evitar confusiones al teclear


def clabe_valid(clabe: str) -> bool:
    """CLABE de 18 dígitos con su dígito de control (pesos 3, 7, 1)."""
    if len(clabe) != 18 or not clabe.isdigit():
        return False
    weights = (3, 7, 1) * 6
    total = sum((int(d) * w) % 10 for d, w in zip(clabe[:17], weights[:17], strict=True))
    return (10 - total % 10) % 10 == int(clabe[17])


def bank_details() -> dict[str, str] | None:
    s = get_settings()
    clabe = (s.payment_transfer_clabe or "").replace(" ", "")
    if not (s.payment_transfer_bank and s.payment_transfer_holder and clabe_valid(clabe)):
        return None
    return {"bank": s.payment_transfer_bank, "holder": s.payment_transfer_holder, "clabe": clabe}


def price(plan: Plan, months: int) -> int:
    return round(plan.price_cents * months * (100 - DISCOUNTS[months]) / 100)


def _out(p: PaymentRequest) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "months": p.months,
        "amount_cents": p.amount_cents,
        "currency": p.currency,
        "reference": p.reference,
        "status": p.status,
        "created_at": p.created_at.isoformat(),
        "confirmed_at": p.confirmed_at.isoformat() if p.confirmed_at else None,
    }


def status(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    premium = db.execute(select(Plan).where(Plan.code == "premium")).scalar_one()
    rows = (
        db.execute(
            select(PaymentRequest)
            .where(PaymentRequest.organization_id == org_id)
            .order_by(PaymentRequest.created_at.desc())
            .limit(10)
        )
        .scalars()
        .all()
    )
    sub = billing.current(db, org_id)
    return {
        "available": bank_details() is not None,
        "bank": bank_details(),
        "options": [{"months": m, "amount_cents": price(premium, m), "discount_pct": DISCOUNTS[m]} for m in MONTHS],
        "currency": premium.currency,
        "paid_until": sub.current_period_end.isoformat()
        if sub.provider == "transfer" and sub.current_period_end
        else None,
        "requests": [_out(r) for r in rows],
    }


def request(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, months: int) -> PaymentRequest:
    if months not in MONTHS:
        raise ApiError(422, "payment.invalid_months", "Elige 1, 3, 6 o 12 meses.")
    if bank_details() is None:
        raise ApiError(503, "payment.not_configured", "El pago por transferencia no está disponible.")
    pending = db.execute(
        select(PaymentRequest).where(PaymentRequest.organization_id == org_id, PaymentRequest.status == "pending")
    ).scalar_one_or_none()
    if pending is not None:
        pending.status = "cancelled"  # se reemplaza por la nueva (p. ej. cambió el número de meses)
        db.flush()
    premium = db.execute(select(Plan).where(Plan.code == "premium")).scalar_one()
    ref = "RC" + "".join(secrets.choice(_ALPHABET) for _ in range(6))
    p = PaymentRequest(
        organization_id=org_id,
        requested_by=user_id,
        plan_code="premium",
        months=months,
        amount_cents=price(premium, months),
        currency=premium.currency,
        reference=ref,
    )
    db.add(p)
    db.flush()
    audit.record(
        db,
        "payment.requested",
        organization_id=org_id,
        user_id=user_id,
        details={"months": months, "reference": ref, "amount_cents": p.amount_cents},
    )
    return p


def platform_list(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(text("SELECT * FROM platform_payments()")).mappings().all()
    return [
        {
            **{k: r[k] for k in ("months", "amount_cents", "currency", "reference", "status", "organization")},
            "id": str(r["id"]),
            "organization_id": str(r["organization_id"]),
            "created_at": r["created_at"].isoformat(),
            "confirmed_at": r["confirmed_at"].isoformat() if r["confirmed_at"] else None,
        }
        for r in rows
    ]


def decide(db: Session, payment_id: uuid.UUID, user_id: uuid.UUID, confirm: bool) -> dict[str, Any]:
    row = (
        db.execute(
            text("SELECT * FROM platform_payment_decide(:i, :u, :c)"), {"i": payment_id, "u": user_id, "c": confirm}
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ApiError(409, "payment.already_decided", "Esa solicitud ya fue decidida o no existe.")
    org_id, months = row["organization_id"], int(row["months"])
    paid_until = None
    if confirm:
        current_end = db.execute(text("SELECT subscription_period_end(:o)"), {"o": org_id}).scalar()
        start = max(datetime.now(UTC), current_end) if current_end else datetime.now(UTC)
        paid_until = start + timedelta(days=30 * months)
        db.execute(
            text("SELECT billing_apply(:o, :p, 'active', 'transfer', NULL, NULL, :e, false)"),
            {"o": org_id, "p": row["plan_code"], "e": paid_until},
        )
    audit.record(
        db,
        "payment.confirmed" if confirm else "payment.cancelled",
        organization_id=None,
        user_id=user_id,
        target_type="payment_request",
        target_id=payment_id,
        details={"months": months},
    )
    return {"organization_id": str(org_id), "paid_until": paid_until.isoformat() if paid_until else None}


def expire_paid_periods() -> int:
    """Los periodos pagados por transferencia que vencieron regresan al plan gratuito (sin cobros)."""
    n = 0
    with _session_factory()() as db:
        for (org_id,) in db.execute(text("SELECT * FROM all_organization_ids()")).all():
            set_tenant_context(db, user_id=None, org_id=org_id)
            sub = db.execute(select(Subscription).where(Subscription.organization_id == org_id)).scalar_one_or_none()
            if (
                sub
                and sub.provider == "transfer"
                and sub.current_period_end
                and sub.current_period_end < datetime.now(UTC)
            ):
                db.execute(
                    text("SELECT billing_apply(:o, 'free', 'active', 'transfer', NULL, NULL, NULL, false)"),
                    {"o": org_id},
                )
                audit.record(db, "payment.period_ended", organization_id=org_id)
                n += 1
            db.commit()
    return n


def notify_confirmed(db: Session, org_id: uuid.UUID, paid_until: str) -> None:
    if not mailer.configured():
        return
    org = db.get(Organization, org_id)
    from app.growth import _recipients

    set_tenant_context(db, user_id=None, org_id=org_id)
    for user in _recipients(db, org_id, ("owner",)):
        assert isinstance(user, User)
        lang = "en" if user.preferred_language == "en" else "es"
        mailer.send_template(
            user.email,
            "payment_confirmed",
            lang,
            org=org.name if org else "",
            date=paid_until[:10],
            link=f"{get_settings().public_app_url}/settings#plan",
        )
