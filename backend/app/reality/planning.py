"""Planes de decisión, acciones autorizadas por nivel y aprendizaje (real frente a simulado).

- Un plan nace de una versión de simulación. NUNCA se aprueba solo: una persona con permiso lo aprueba.
- Las acciones tienen un NIVEL de autorización. Los niveles 1–3 solo preparan (nada cambia fuera del
  borrador); del 4 en adelante requieren aprobación de alguien con el permiso del nivel. La transición
  pending → approved es atómica y cada acción tiene una clave de idempotencia (no se ejecuta dos veces).
- Los resultados reales se comparan contra el escenario esperado ORIGINAL (no se reescribe la historia) y
  generan calibraciones que se SUGIEREN en simulaciones futuras.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import audit
from app.errors import ApiError, not_found
from app.models import DecisionPlan, ModelCalibration, PlanAction, PlanOutcome, Simulation, SimulationVersion
from app.reality import model as bmodel

# Nivel → permiso requerido para APROBAR la acción.
LEVELS: dict[int, str] = {
    1: "data.read",  # solo lectura
    2: "data.read",  # análisis
    3: "agents.run",  # redactar / preparar (nada se envía ni se modifica)
    4: "approvals.decide",  # modificaciones internas
    5: "org.update",  # acciones externas o en sistemas conectados
    6: "billing.manage",  # alto impacto financiero (solo el Líder)
}
ACTIONS: dict[str, dict[str, Any]] = {
    "plan.supplier_message": {"level": 3, "reversible": True},
    "plan.start": {"level": 4, "reversible": True},
    "plan.reserve_budget": {"level": 6, "reversible": True},
}
# Niveles de las acciones que proponen los agentes (para mostrarlos en las aprobaciones).
AGENT_ACTION_LEVELS = {"inventory.purchase_list": 4, "customers.follow_up_list": 4, "email.create_draft": 5}

# Qué supuestos explican cada métrica real, por plantilla (para analizar desviaciones).
METRIC_ASSUMPTIONS: dict[str, dict[str, list[str]]] = {
    "open_branch": {
        "revenue": ["revenue_ratio", "per_branch_revenue", "ramp_months"],
        "costs": ["branch_fixed_costs", "staff", "salary", "payroll_burden"],
        "investment": ["investment", "initial_inventory"],
    },
    "expand_city": {
        "revenue": ["revenue_ratio", "per_branch_revenue", "ramp_months"],
        "costs": ["branch_fixed_costs", "staff", "salary", "payroll_burden"],
        "investment": ["investment", "initial_inventory", "launch_marketing"],
    },
    "hire": {"revenue": ["revenue_uplift"], "costs": ["count", "salary", "payroll_burden"], "investment": []},
    "price_change": {"revenue": ["elasticity", "price_pct"], "costs": ["elasticity"], "investment": []},
    "supplier_increase": {"revenue": ["pass_through"], "costs": ["cost_pct", "affected_share"], "investment": []},
    "demand_change": {"revenue": ["demand_pct"], "costs": ["demand_pct"], "investment": []},
    "lose_customer": {"revenue": ["customer_share"], "costs": ["customer_share"], "investment": []},
    "expand_inventory": {"revenue": ["revenue_uplift"], "costs": ["holding_cost"], "investment": ["amount"]},
    "marketing": {"revenue": ["revenue_uplift"], "costs": ["spend_monthly"], "investment": []},
    "cost_reduction": {"revenue": [], "costs": ["savings_monthly"], "investment": ["one_time_cost"]},
    "payment_delay": {"revenue": [], "costs": [], "investment": []},
    "custom": {
        "revenue": ["volume_pct", "price_pct"],
        "costs": ["variable_cost_pct", "fixed_cost_monthly"],
        "investment": ["one_time"],
    },
}
SIGNIFICANT = 0.15

_T: dict[str, dict[str, str]] = {
    "es": {
        "before": "Antes",
        "during": "Implementación",
        "after": "Seguimiento",
        "validate": "Validar los supuestos clave con datos reales (cotizaciones, contratos, ventas)",
        "budget": "Confirmar presupuesto y fuente del financiamiento",
        "approve": "Aprobar el plan con las personas responsables",
        "execute": "Ejecutar las acciones principales del plan",
        "measure": "Registrar resultados reales cada mes en REQUIEM",
        "review": "Revisar desviaciones frente a la simulación y decidir si continuar",
        "location": "Elegir ubicación y negociar renta",
        "hire_staff": "Reclutar y capacitar al personal",
        "stock": "Comprar el inventario inicial",
        "open": "Abrir y lanzar la sucursal",
        "recruit": "Definir puestos, reclutar y contratar",
        "onboard": "Integrar y capacitar a las nuevas personas",
        "price": "Actualizar precios y comunicar el cambio a clientes",
        "suppliers": "Comparar proveedores alternativos y renegociar",
        "purchase": "Emitir la orden de compra aprobada",
        "campaign": "Diseñar y lanzar la campaña",
        "costs": "Identificar y aplicar los recortes de costos",
        "collections": "Ajustar política de cobranza y seguimiento a clientes",
        "risk_main": "El resultado depende sobre todo de: {factors}",
        "risk_cash": "El efectivo llega a su punto más bajo en el mes {month}",
        "risk_negative": "En el escenario conservador el efectivo sería negativo desde el mes {month}",
        "contingency": "Si el ingreso real queda por debajo del escenario conservador 2 meses seguidos, pausar y reevaluar",
        "reconsider_cash": "Reconsiderar si el efectivo cae por debajo de {amount}",
        "reconsider_rev": "Reconsiderar si los ingresos del mes {month} quedan por debajo de {amount}",
        "kpi_rev": "Ingreso adicional mensual (mes {month})",
        "kpi_cost": "Costo adicional mensual",
        "kpi_cash": "Efectivo mínimo",
    },
    "en": {
        "before": "Before",
        "during": "Implementation",
        "after": "Follow-up",
        "validate": "Validate key assumptions with real data (quotes, contracts, sales)",
        "budget": "Confirm the budget and funding source",
        "approve": "Approve the plan with the people responsible",
        "execute": "Carry out the plan's main actions",
        "measure": "Record real results in REQUIEM every month",
        "review": "Review deviations from the simulation and decide whether to continue",
        "location": "Choose the location and negotiate the lease",
        "hire_staff": "Recruit and train the staff",
        "stock": "Buy the initial inventory",
        "open": "Open and launch the branch",
        "recruit": "Define roles, recruit and hire",
        "onboard": "Onboard and train the new people",
        "price": "Update prices and communicate the change to customers",
        "suppliers": "Compare alternative suppliers and renegotiate",
        "purchase": "Issue the approved purchase order",
        "campaign": "Design and launch the campaign",
        "costs": "Identify and apply the cost cuts",
        "collections": "Adjust collection policy and customer follow-up",
        "risk_main": "The result depends mostly on: {factors}",
        "risk_cash": "Cash reaches its lowest point in month {month}",
        "risk_negative": "In the conservative scenario cash would be negative from month {month}",
        "contingency": "If real revenue stays below the conservative scenario for 2 months in a row, pause and reassess",
        "reconsider_cash": "Reconsider if cash falls below {amount}",
        "reconsider_rev": "Reconsider if month {month} revenue is below {amount}",
        "kpi_rev": "Additional monthly revenue (month {month})",
        "kpi_cost": "Additional monthly cost",
        "kpi_cash": "Minimum cash",
    },
}
# Tareas específicas por plantilla: (clave, rol, fase, semana de inicio, semanas).
_TASKS: dict[str, list[tuple[str, str, str, int, int]]] = {
    "open_branch": [
        ("location", "owner", "before", 1, 4),
        ("hire_staff", "admin", "before", 3, 4),
        ("stock", "manager", "during", 6, 2),
        ("open", "manager", "during", 8, 1),
    ],
    "expand_city": [
        ("location", "owner", "before", 1, 6),
        ("hire_staff", "admin", "before", 4, 6),
        ("stock", "manager", "during", 9, 2),
        ("open", "manager", "during", 11, 1),
    ],
    "hire": [("recruit", "admin", "before", 1, 4), ("onboard", "manager", "during", 5, 4)],
    "price_change": [("price", "manager", "during", 1, 2)],
    "supplier_increase": [("suppliers", "manager", "before", 1, 3)],
    "expand_inventory": [("purchase", "manager", "during", 1, 2)],
    "marketing": [("campaign", "manager", "during", 1, 4)],
    "cost_reduction": [("costs", "admin", "during", 1, 4)],
    "payment_delay": [("collections", "admin", "during", 1, 3)],
}


def _fmt(n: float) -> str:
    return f"{n:,.0f}"


def _recommendation(results: dict[str, Any]) -> dict[str, Any]:
    cons = results["scenarios"]["conservative"]["kpis"]
    exp = results["scenarios"]["expected"]["kpis"]
    reasons = []
    if cons["incremental_profit"] - cons["investment"] >= 0 and cons["first_negative_cash_month"] is None:
        verdict = "proceed"
        reasons.append({"code": "conservative_positive", "params": {}})
    elif exp["incremental_profit"] - exp["investment"] >= 0 and exp["first_negative_cash_month"] is None:
        verdict = "caution"
        reasons.append({"code": "expected_positive_conservative_not", "params": {}})
    else:
        verdict = "reconsider"
        reasons.append({"code": "expected_not_positive_or_cash", "params": {}})
    if exp["payback_month"]:
        reasons.append({"code": "payback", "params": {"month": exp["payback_month"]}})
    if results["confidence"]["level"] == "low":
        reasons.append({"code": "low_confidence", "params": {}})
    return {"verdict": verdict, "reasons": reasons}


def build_content(sim: Simulation, version: SimulationVersion, lang: str) -> dict[str, Any]:
    t = _T["en" if lang == "en" else "es"]
    res = version.results
    exp = res["scenarios"]["expected"]
    cons = res["scenarios"]["conservative"]
    base = res["baseline"]["months"]
    inc_rev = [m["revenue"] - b["revenue"] for m, b in zip(exp["months"], base, strict=True)]
    inc_cost = [m["costs"] - b["costs"] for m, b in zip(exp["months"], base, strict=True)]
    tasks: list[dict[str, Any]] = []

    def task(key: str, role: str, phase: str, week: int, weeks: int, deps: list[str]) -> str:
        tid = f"t{len(tasks) + 1}"
        tasks.append(
            {
                "id": tid,
                "title": t[key],
                "role": role,
                "phase": phase,
                "start_week": week,
                "weeks": weeks,
                "depends_on": deps,
                "status": "todo",
            }
        )
        return tid

    v = task("validate", "owner", "before", 1, 2, [])
    bdg = task("budget", "owner", "before", 1, 2, [v])
    apr = task("approve", "owner", "before", 2, 1, [bdg])
    prev = apr
    for key, role, phase, week, weeks in _TASKS.get(sim.template, [("execute", "manager", "during", 3, 4)]):
        prev = task(key, role, phase, week + 2, weeks, [prev])
    last_week = max(x["start_week"] + x["weeks"] for x in tasks)
    m = task("measure", "manager", "after", last_week, 4, [prev])
    task("review", "owner", "after", last_week + 4, 1, [m])

    k_month = min(len(inc_rev), 6)
    top = [s["key"] for s in res["sensitivity"][:3]]
    risks = []
    if top:
        risks.append(t["risk_main"].format(factors=", ".join(top)))
    risks.append(t["risk_cash"].format(month=exp["kpis"]["min_cash_month"]))
    if cons["kpis"]["first_negative_cash_month"]:
        risks.append(t["risk_negative"].format(month=cons["kpis"]["first_negative_cash_month"]))
    cons_rev = cons["months"][k_month - 1]["revenue"]
    return {
        "objective": sim.title,
        "scenario": "expected",
        "recommendation": _recommendation(res),
        "resources": {
            "investment": exp["kpis"]["investment"],
            "recurring_costs_monthly": round(inc_cost[-1], 2),
            "values": exp["values"],
        },
        "tasks": tasks,
        "milestones": [
            {"week": x["start_week"] + x["weeks"], "title": x["title"]} for x in tasks if x["id"] in (apr, prev, m)
        ],
        "risks": risks,
        "contingencies": [t["contingency"]],
        "kpis": [
            {
                "key": "incremental_revenue",
                "label": t["kpi_rev"].format(month=k_month),
                "target": round(inc_rev[k_month - 1], 2),
            },
            {"key": "incremental_costs", "label": t["kpi_cost"], "target": round(inc_cost[-1], 2)},
            {"key": "min_cash", "label": t["kpi_cash"], "target": exp["kpis"]["min_cash"]},
        ],
        "reconsider": [
            t["reconsider_cash"].format(amount=_fmt(min(0.0, cons["kpis"]["min_cash"]) or 0)),
            t["reconsider_rev"].format(month=k_month, amount=_fmt(cons_rev)),
        ],
        "notes": "",
    }


def get_plan(db: Session, org_id: uuid.UUID, plan_id: uuid.UUID) -> DecisionPlan:
    p = db.execute(
        select(DecisionPlan).where(DecisionPlan.id == plan_id, DecisionPlan.organization_id == org_id)
    ).scalar_one_or_none()
    if p is None:
        raise not_found("plan")
    return p


EDITABLE = {"objective", "tasks", "milestones", "risks", "contingencies", "reconsider", "notes", "kpis"}


def edit_plan(db: Session, plan: DecisionPlan, changes: dict[str, Any]) -> DecisionPlan:
    if plan.status not in ("draft", "approved", "in_progress"):
        raise ApiError(409, "plan.not_editable", "Este plan ya no se puede editar.")
    bad = set(changes) - EDITABLE
    if bad:
        raise ApiError(422, "request.invalid", "Campos no editables.", {"fields": sorted(bad)})
    plan.content = {**plan.content, **changes}
    plan.updated_at = datetime.now(UTC)
    db.flush()
    return plan


def approve_plan(db: Session, plan: DecisionPlan, user_id: uuid.UUID) -> DecisionPlan:
    claimed = db.execute(
        update(DecisionPlan)
        .where(DecisionPlan.id == plan.id, DecisionPlan.status == "draft")
        .values(status="approved", approved_by=user_id, approved_at=datetime.now(UTC), updated_at=datetime.now(UTC))
        .returning(DecisionPlan.id)
    ).first()
    if claimed is None:
        raise ApiError(409, "plan.already_decided", "Este plan ya fue aprobado o cerrado.")
    db.refresh(plan)
    audit.record(
        db,
        "plan.approved",
        organization_id=plan.organization_id,
        user_id=user_id,
        target_type="plan",
        target_id=plan.id,
    )
    return plan


# --- Acciones -------------------------------------------------------------------------------------------------
def describe(plan: DecisionPlan, action_type: str, lang: str) -> dict[str, Any]:
    es = lang != "en"
    res = plan.content.get("resources", {})
    inv = res.get("investment") or 0
    d = {
        "plan.supplier_message": (
            "Preparar un mensaje para proveedores (no se envía)" if es else "Prepare a supplier message (not sent)",
            "Ninguno: queda como borrador" if es else "None: it stays a draft",
        ),
        "plan.start": (
            "Marcar el plan como «en curso» y empezar a medir resultados"
            if es
            else "Mark the plan in progress and start tracking",
            "Estado del plan" if es else "Plan status",
        ),
        "plan.reserve_budget": (
            (
                f"Apartar {_fmt(inv)} del efectivo disponible del perfil del negocio"
                if es
                else f"Reserve {_fmt(inv)} from the business profile's available cash"
            ),
            "Perfil del negocio: efectivo disponible" if es else "Business profile: available cash",
        ),
    }[action_type]
    return {
        "intent": d[0],
        "why": plan.title,
        "affects": d[1],
        "consequence": (
            "Las simulaciones futuras partirán de ese efectivo"
            if action_type == "plan.reserve_budget" and es
            else "Future simulations will start from that cash"
            if action_type == "plan.reserve_budget"
            else ""
        ),
        "reversible": ACTIONS[action_type]["reversible"],
    }


def request_action(
    db: Session, plan: DecisionPlan, action_type: str, user_id: uuid.UUID, lang: str, task_id: str | None = None
) -> PlanAction:
    if action_type not in ACTIONS:
        raise ApiError(422, "plan.action_unknown", "Acción desconocida.")
    if action_type != "plan.supplier_message" and plan.status not in ("approved", "in_progress"):
        raise ApiError(409, "plan.not_approved", "Primero se debe aprobar el plan.")
    key = f"{plan.id}:{action_type}:{task_id or ''}"
    existing = db.execute(
        select(PlanAction).where(PlanAction.organization_id == plan.organization_id, PlanAction.idempotency_key == key)
    ).scalar_one_or_none()
    if existing is not None and existing.status not in ("rejected", "failed"):
        return existing  # misma solicitud repetida: no se duplica
    level = ACTIONS[action_type]["level"]
    payload = {**describe(plan, action_type, lang), "task_id": task_id}
    if existing is not None:  # reintento de una rechazada/fallida
        existing.status, existing.payload, existing.result = "pending", payload, None
        existing.decided_by = existing.decided_at = None
        action = existing
    else:
        action = PlanAction(
            organization_id=plan.organization_id,
            plan_id=plan.id,
            action_type=action_type,
            level=level,
            payload=payload,
            status="pending",
            idempotency_key=key,
            requested_by=user_id,
        )
        db.add(action)
    db.flush()
    if level <= 3:  # solo preparación: se genera el borrador, nada se envía ni se modifica
        action.result = _prepare(plan, action_type, lang)
        action.status = "prepared"
    audit.record(
        db,
        "plan.action_requested",
        organization_id=plan.organization_id,
        user_id=user_id,
        target_type="plan_action",
        target_id=action.id,
        details={"type": action_type, "level": level},
    )
    db.flush()
    return action


def _prepare(plan: DecisionPlan, action_type: str, lang: str) -> dict[str, Any]:
    if action_type == "plan.supplier_message":
        es = lang != "en"
        text = (
            f"Hola:\n\nEstamos planeando «{plan.title}». Nos gustaría revisar condiciones de precio, volumen "
            "y tiempos de entrega para los próximos meses. ¿Podemos agendar una llamada?\n\nSaludos."
            if es
            else f"Hello,\n\nWe are planning “{plan.title}”. We would like to review pricing, volume and delivery "
            "terms for the coming months. Could we schedule a call?\n\nBest regards."
        )
        return {"draft": text, "sent": False}
    return {}


def decide_action(
    db: Session, action: PlanAction, *, approve: bool, user_id: uuid.UUID, permissions: frozenset[str]
) -> PlanAction:
    if LEVELS[action.level] not in permissions:
        raise ApiError(
            403, "plan.action_level", "Tu rango no puede autorizar acciones de este nivel.", {"level": action.level}
        )
    new = "approved" if approve else "rejected"
    claimed = db.execute(
        update(PlanAction)
        .where(PlanAction.id == action.id, PlanAction.status == "pending")
        .values(status=new, decided_by=user_id, decided_at=datetime.now(UTC))
        .returning(PlanAction.id)
    ).first()
    if claimed is None:
        raise ApiError(409, "approval.already_decided", "Esta acción ya fue decidida.")
    db.refresh(action)
    audit.record(
        db,
        f"plan.action_{new}",
        organization_id=action.organization_id,
        user_id=user_id,
        target_type="plan_action",
        target_id=action.id,
        details={"type": action.action_type},
    )
    if approve:
        plan = db.get(DecisionPlan, action.plan_id)
        assert plan is not None
        try:
            with db.begin_nested():
                action.result = _execute(db, plan, action, user_id)
            action.status = "executed"
            audit.record(
                db,
                "plan.action_executed",
                organization_id=action.organization_id,
                user_id=user_id,
                target_type="plan_action",
                target_id=action.id,
                details=action.result,
            )
        except ApiError as e:
            action.status = "failed"
            action.result = {"error": e.code}
    db.flush()
    return action


def _execute(db: Session, plan: DecisionPlan, action: PlanAction, user_id: uuid.UUID) -> dict[str, Any]:
    if action.action_type == "plan.start":
        if plan.status != "approved":
            raise ApiError(409, "plan.not_approved", "El plan debe estar aprobado.")
        plan.status = "in_progress"
        plan.updated_at = datetime.now(UTC)
        return {"status": "in_progress"}
    if action.action_type == "plan.reserve_budget":
        amount = float(plan.content.get("resources", {}).get("investment") or 0)
        prof = bmodel.profile_values(bmodel.get_profile(db, plan.organization_id))
        if "cash_available" not in prof:
            raise ApiError(409, "plan.no_cash_in_profile", "El perfil no tiene efectivo disponible registrado.")
        before = float(prof["cash_available"])
        bmodel.save_profile(db, plan.organization_id, user_id, {"cash_available": max(0.0, before - amount)})
        return {"cash_before": before, "cash_after": max(0.0, before - amount), "reserved": amount}
    raise ApiError(422, "plan.action_unknown", "Acción desconocida.")


# --- Aprendizaje -----------------------------------------------------------------------------------------------
def _expected_increments(version: SimulationVersion) -> list[dict[str, float]]:
    exp = version.results["scenarios"]["expected"]["months"]
    base = version.results["baseline"]["months"]
    return [
        {"revenue": m["revenue"] - b["revenue"], "costs": m["costs"] - b["costs"], "investment": m["investment"]}
        for m, b in zip(exp, base, strict=True)
    ]


def record_outcome(
    db: Session, plan: DecisionPlan, month: int, actual: dict[str, float], user_id: uuid.UUID
) -> PlanOutcome:
    if plan.status not in ("approved", "in_progress", "completed"):
        raise ApiError(409, "plan.not_approved", "Solo se registran resultados de planes aprobados.")
    row = db.execute(
        select(PlanOutcome).where(PlanOutcome.plan_id == plan.id, PlanOutcome.month == month)
    ).scalar_one_or_none()
    clean = {
        k: round(float(v), 2) for k, v in actual.items() if k in ("revenue", "costs", "investment") and v is not None
    }
    if row is None:
        row = PlanOutcome(
            organization_id=plan.organization_id, plan_id=plan.id, month=month, actual=clean, created_by=user_id
        )
        db.add(row)
    else:
        row.actual = clean
    db.flush()
    _calibrate(db, plan)
    return row


def comparison(db: Session, plan: DecisionPlan) -> dict[str, Any]:
    version = db.get(SimulationVersion, plan.simulation_version_id) if plan.simulation_version_id else None
    sim = db.get(Simulation, plan.simulation_id) if plan.simulation_id else None
    if version is None or sim is None or version.results.get("status") != "ok":
        return {"available": False, "rows": [], "deviations": []}
    expected = _expected_increments(version)
    outcomes = (
        db.execute(select(PlanOutcome).where(PlanOutcome.plan_id == plan.id).order_by(PlanOutcome.month))
        .scalars()
        .all()
    )
    rows, sums = [], {"revenue": [0.0, 0.0], "costs": [0.0, 0.0], "investment": [0.0, 0.0]}
    for o in outcomes:
        if o.month > len(expected):
            continue
        e = expected[o.month - 1]
        row: dict[str, Any] = {"month": o.month}
        for k in ("revenue", "costs", "investment"):
            if k in o.actual:
                row[k] = {"expected": round(e[k], 2), "actual": o.actual[k]}
                sums[k][0] += e[k]
                sums[k][1] += o.actual[k]
        rows.append(row)
    deviations = []
    sens_rank = {s["key"]: i for i, s in enumerate(version.results["sensitivity"])}
    for k, (exp_sum, act_sum) in sums.items():
        if exp_sum == 0 and act_sum == 0:
            continue
        dev = (act_sum - exp_sum) / abs(exp_sum) if exp_sum else None
        candidates = sorted(METRIC_ASSUMPTIONS.get(sim.template, {}).get(k, []), key=lambda a: sens_rank.get(a, 99))
        deviations.append(
            {
                "metric": k,
                "expected": round(exp_sum, 2),
                "actual": round(act_sum, 2),
                "deviation": round(dev, 4) if dev is not None else None,
                "significant": dev is None or abs(dev) >= SIGNIFICANT,
                "likely_assumptions": candidates,
            }
        )
    return {"available": True, "rows": rows, "deviations": deviations, "original_version": version.version}


def _calibrate(db: Session, plan: DecisionPlan) -> None:
    """Guarda real ÷ estimado para el supuesto principal de cada métrica (evidencia, no ajuste automático)."""
    sim = db.get(Simulation, plan.simulation_id) if plan.simulation_id else None
    if sim is None:
        return
    for d in comparison(db, plan)["deviations"]:
        if (
            not d["likely_assumptions"]
            or not d["expected"]
            or d["actual"] is None
            or d["expected"] <= 0
            or d["actual"] <= 0
        ):
            continue
        key = d["likely_assumptions"][0]
        ratio = round(d["actual"] / d["expected"], 4)
        row = db.execute(
            select(ModelCalibration).where(ModelCalibration.plan_id == plan.id, ModelCalibration.assumption == key)
        ).scalar_one_or_none()
        if row is None:
            db.add(
                ModelCalibration(
                    organization_id=plan.organization_id,
                    template=sim.template,
                    assumption=key,
                    ratio=ratio,
                    plan_id=plan.id,
                )
            )
        else:
            row.ratio = Decimal(str(ratio))
    db.flush()


def calibration_hints(db: Session, org_id: uuid.UUID, template: str) -> dict[str, dict[str, Any]]:
    rows = db.execute(
        select(ModelCalibration.assumption, func.avg(ModelCalibration.ratio), func.count())
        .where(ModelCalibration.organization_id == org_id, ModelCalibration.template == template)
        .group_by(ModelCalibration.assumption)
    ).all()
    return {a: {"ratio": round(float(r), 4), "evidence": int(n)} for a, r, n in rows}
