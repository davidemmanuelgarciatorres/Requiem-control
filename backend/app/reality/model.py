"""Modelo unificado del negocio.

Una sola representación compartida por el asistente, las simulaciones y los planes. Se construye con:

- **Datos importados**: finanzas mensuales (módulo `finance`: ingresos, gastos, tendencia y variabilidad).
- **Análisis previos**: última ejecución de los agentes de inventario y clientes (no se recalculan aquí).
- **Perfil del negocio**: hechos que una persona aporta (efectivo, costos fijos, personal…). Nunca se inventan:
  lo que falta queda en `missing` y las simulaciones lo piden como supuesto.
- **Entidades**: sucursales, proveedores, departamentos…

`DRIVERS` y `RELATIONS` describen cómo se conectan los elementos (p. ej. inversión → efectivo, personal →
costos fijos, inventario → capital de trabajo). El motor de simulación usa exactamente esas relaciones.
"""

import math
import statistics
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import finance
from app.models import AgentExecution, BusinessEntity, BusinessProfile, BusinessSnapshot

# Campos del perfil: (tipo, mínimo, máximo). Montos en la moneda de la organización.
PROFILE_FIELDS: dict[str, tuple[str, float, float]] = {
    "business_type": ("text", 0, 0),
    "cash_available": ("money", 0, 1e12),
    "fixed_costs_monthly": ("money", 0, 1e11),
    "employees": ("int", 0, 1e6),
    "avg_salary_monthly": ("money", 0, 1e9),
    "branches": ("int", 0, 1e5),
    "customer_payment_days": ("int", 0, 365),
    "supplier_payment_days": ("int", 0, 365),
    "debt_payments_monthly": ("money", 0, 1e11),
    "variable_cost_ratio": ("ratio", 0, 1),
}
BUSINESS_TYPES = ("retail", "wholesale", "services", "restaurant", "manufacturing", "ecommerce", "other")

# Nodos del modelo causal: dominio y unidad. Los valores salen de la instantánea.
DRIVERS: dict[str, tuple[str, str]] = {
    "demand": ("commercial", "index"),
    "price": ("commercial", "index"),
    "customers": ("commercial", "count"),
    "concentration": ("commercial", "ratio"),
    "revenue": ("financial", "money"),
    "variable_costs": ("financial", "money"),
    "supplier_prices": ("operational", "index"),
    "employees": ("operational", "count"),
    "payroll": ("financial", "money"),
    "fixed_costs": ("financial", "money"),
    "branches": ("operational", "count"),
    "inventory": ("inventory", "money"),
    "working_capital": ("financial", "money"),
    "investment": ("financial", "money"),
    "profit": ("financial", "money"),
    "cash": ("financial", "money"),
}
# (origen, destino, efecto) — «+» aumenta, «−» disminuye.
RELATIONS: list[tuple[str, str, str]] = [
    ("demand", "revenue", "+"),
    ("price", "revenue", "+"),
    ("price", "demand", "-"),
    ("customers", "revenue", "+"),
    ("concentration", "revenue", "risk"),
    ("demand", "variable_costs", "+"),
    ("supplier_prices", "variable_costs", "+"),
    ("employees", "payroll", "+"),
    ("payroll", "fixed_costs", "+"),
    ("branches", "fixed_costs", "+"),
    ("branches", "employees", "+"),
    ("branches", "inventory", "+"),
    ("branches", "investment", "+"),
    ("inventory", "working_capital", "+"),
    ("working_capital", "cash", "-"),
    ("investment", "cash", "-"),
    ("revenue", "profit", "+"),
    ("variable_costs", "profit", "-"),
    ("fixed_costs", "profit", "-"),
    ("profit", "cash", "+"),
]


class ProfileError(ValueError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


def validate_profile(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key not in PROFILE_FIELDS:
            raise ProfileError(key, "Campo desconocido.")
        if value is None or value == "":
            continue
        kind, lo, hi = PROFILE_FIELDS[key]
        if kind == "text":
            if value not in BUSINESS_TYPES:
                raise ProfileError(key, "Tipo de negocio no válido.")
            out[key] = value
            continue
        try:
            num = float(value)
        except (TypeError, ValueError) as e:
            raise ProfileError(key, "Debe ser un número.") from e
        if not math.isfinite(num) or num < lo or num > hi:
            raise ProfileError(key, "Valor fuera de rango.")
        out[key] = int(num) if kind == "int" else round(num, 4 if kind == "ratio" else 2)
    return out


def get_profile(db: Session, org_id: uuid.UUID) -> BusinessProfile | None:
    return db.execute(select(BusinessProfile).where(BusinessProfile.organization_id == org_id)).scalar_one_or_none()


def save_profile(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, data: dict[str, Any]) -> BusinessProfile:
    clean = validate_profile(data)
    p = get_profile(db, org_id)
    stamped = {k: {"value": v, "updated_at": datetime.now(UTC).isoformat()} for k, v in clean.items()}
    if p is None:
        p = BusinessProfile(organization_id=org_id, data=stamped, updated_by=user_id)
        db.add(p)
    else:
        merged = dict(p.data)
        for k in data:  # vacío = borrar el dato
            if k not in clean:
                merged.pop(k, None)
        merged.update(stamped)
        p.data = merged
        p.updated_by = user_id
        p.updated_at = datetime.now(UTC)
    db.flush()
    return p


def profile_values(p: BusinessProfile | None) -> dict[str, Any]:
    return {k: v["value"] for k, v in (p.data if p else {}).items()}


def _latest_output(db: Session, org_id: uuid.UUID, agent_id: str) -> tuple[dict[str, Any], AgentExecution] | None:
    ex = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.organization_id == org_id,
            AgentExecution.agent_id == agent_id,
            AgentExecution.status.in_(("completed", "awaiting_approval")),
        )
        .order_by(AgentExecution.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if ex is None or not ex.output:
        return None
    return ex.output, ex


def _metrics(output: dict[str, Any]) -> dict[str, Any]:
    return {m["key"]: m["value"] for m in output.get("metrics", [])}


def _financial(db: Session, org_id: uuid.UUID) -> dict[str, Any] | None:
    ov = finance.overview(db, org_id, None)
    if not ov.get("dataset") or not ov.get("monthly"):
        return None
    months = ov["monthly"][-24:]
    # Promedio de los últimos 3 meses (o los que haya): base de las proyecciones.
    recent = months[-3:]
    avg_rev = statistics.fmean(m["income"] for m in recent)
    avg_exp = statistics.fmean(m["expenses"] for m in recent)
    growth = volatility = None
    incomes = [m["income"] for m in months if m["income"] > 0]
    if len(incomes) >= 4:
        changes = [incomes[i] / incomes[i - 1] - 1 for i in range(1, len(incomes))]
        growth = max(-0.10, min(0.10, statistics.median(changes)))  # acotado: una tendencia, no una promesa
        if len(incomes) >= 6:
            logs = [math.log(incomes[i] / incomes[i - 1]) for i in range(1, len(incomes))]
            volatility = statistics.pstdev(logs)
    return {
        "months": [{"period": m["period"], "income": m["income"], "expenses": m["expenses"]} for m in months],
        "basis_months": len(recent),
        "history_months": len(months),
        "avg_revenue": round(avg_rev, 2),
        "avg_expenses": round(avg_exp, 2),
        "growth_monthly": round(growth, 4) if growth is not None else None,
        "volatility": round(volatility, 4) if volatility is not None else None,
        "source": {"dataset": ov["dataset"]["name"], "dataset_id": ov["dataset"]["id"], "period": ov["period"]},
    }


def build_state(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    """Estado actual del negocio a partir de TODO lo disponible, con la procedencia de cada hecho."""
    profile = profile_values(get_profile(db, org_id))
    fin = _financial(db, org_id)
    inv = _latest_output(db, org_id, "inventory-analyst")
    cust = _latest_output(db, org_id, "customer-ops")
    entities = dict(
        db.execute(
            select(BusinessEntity.kind, func.count())
            .where(BusinessEntity.organization_id == org_id)
            .group_by(BusinessEntity.kind)
        ).all()
    )
    facts: list[dict[str, Any]] = []

    def fact(key: str, value: Any, provenance: str, source: str) -> None:
        if value is not None:
            facts.append({"key": key, "value": value, "provenance": provenance, "source": source})

    if fin:
        src = f"{fin['source']['dataset']} ({fin['source']['period']['from']} → {fin['source']['period']['to']})"
        fact("revenue", fin["avg_revenue"], "data", src)
        fact("expenses", fin["avg_expenses"], "data", src)
        fact("growth_monthly", fin["growth_monthly"], "calculated", src)
        fact("volatility", fin["volatility"], "calculated", src)
    for k, v in profile.items():
        fact(k, v, "profile", "Perfil del negocio")
    inventory = None
    if inv:
        m = _metrics(inv[0])
        inventory = {**m, "execution_id": str(inv[1].id), "at": inv[1].created_at.isoformat()}
        fact("inventory_value", m.get("inventory_value"), "data", "Análisis de inventario")
    customers = None
    if cust:
        m = _metrics(cust[0])
        customers = {**m, "execution_id": str(cust[1].id), "at": cust[1].created_at.isoformat()}
        fact("customers", m.get("customers"), "data", "Análisis de clientes")
        fact("concentration", m.get("top20_share"), "data", "Análisis de clientes")
    if entities.get("branch") and "branches" not in profile:
        fact("branches", entities["branch"], "data", "Entidades registradas")

    wanted = ["revenue", "expenses", "cash_available", "fixed_costs_monthly", "employees", "avg_salary_monthly"]
    have = {f["key"] for f in facts}
    return {
        "taken_at": datetime.now(UTC).isoformat(),
        "financial": fin,
        "profile": profile,
        "inventory": inventory,
        "customers": customers,
        "entities": entities,
        "facts": facts,
        "missing": [k for k in wanted if k not in have],
    }


def take_snapshot(db: Session, org_id: uuid.UUID, user_id: uuid.UUID | None) -> BusinessSnapshot:
    version = (
        int(
            db.execute(
                select(func.coalesce(func.max(BusinessSnapshot.version), 0)).where(
                    BusinessSnapshot.organization_id == org_id
                )
            ).scalar_one()
        )
        + 1
    )
    snap = BusinessSnapshot(organization_id=org_id, version=version, state=build_state(db, org_id), created_by=user_id)
    db.add(snap)
    db.flush()
    return snap


def graph(state: dict[str, Any]) -> dict[str, Any]:
    """Grafo de relaciones con los valores actuales y su procedencia (o «sin dato»)."""
    by_key = {f["key"]: f for f in state["facts"]}
    fin = state.get("financial") or {}
    prof = state.get("profile") or {}
    values: dict[str, tuple[Any, str]] = {}

    def put(node: str, key: str) -> None:
        if key in by_key:
            values[node] = (by_key[key]["value"], by_key[key]["provenance"])

    put("revenue", "revenue")
    put("cash", "cash_available")
    put("employees", "employees")
    put("branches", "branches")
    put("inventory", "inventory_value")
    put("customers", "customers")
    put("concentration", "concentration")
    put("fixed_costs", "fixed_costs_monthly")
    if "avg_salary_monthly" in prof and "employees" in prof:
        values["payroll"] = (round(prof["avg_salary_monthly"] * prof["employees"], 2), "calculated")
    if fin and "fixed_costs_monthly" in prof:
        values["variable_costs"] = (round(max(0.0, fin["avg_expenses"] - prof["fixed_costs_monthly"]), 2), "calculated")
    if fin:
        values["profit"] = (round(fin["avg_revenue"] - fin["avg_expenses"], 2), "calculated")
    nodes = [
        {
            "id": k,
            "domain": d,
            "unit": u,
            "value": values[k][0] if k in values else None,
            "provenance": values[k][1] if k in values else "missing",
        }
        for k, (d, u) in DRIVERS.items()
    ]
    return {"nodes": nodes, "edges": [{"from": a, "to": b, "effect": e} for a, b, e in RELATIONS]}
