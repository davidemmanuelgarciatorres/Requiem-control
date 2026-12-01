"""API del Business Reality Engine: modelo, simulaciones, planes, acciones autorizadas y resultados reales."""

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import AuthContext, client_ip, get_auth, require_permission
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import (
    BusinessEntity,
    BusinessSnapshot,
    DecisionPlan,
    PlanAction,
    Simulation,
    SimulationVersion,
)
from app.reality import model as bmodel
from app.reality import planning
from app.reality import simulation as sim_engine
from app.security.rate_limit import RateLimiter

router = APIRouter(tags=["reality"])
sim_limiter = RateLimiter(30, 60)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Modelo del negocio --------------------------------------------------------------------------------------
@router.get("/api/reality/model")
def get_model(
    ctx: AuthContext = Depends(require_permission("data.read")), db: Session = Depends(get_db, scope="function")
) -> dict[str, Any]:
    org = ctx.require_org()
    state = bmodel.build_state(db, org.id)
    prof = bmodel.get_profile(db, org.id)
    entities = db.execute(
        select(BusinessEntity)
        .where(BusinessEntity.organization_id == org.id)
        .order_by(BusinessEntity.kind, BusinessEntity.name)
    ).scalars()
    snaps = db.execute(
        select(BusinessSnapshot.version, BusinessSnapshot.created_at)
        .where(BusinessSnapshot.organization_id == org.id)
        .order_by(BusinessSnapshot.version.desc())
        .limit(20)
    ).all()
    return {
        "state": state,
        "graph": bmodel.graph(state),
        "profile": prof.data if prof else {},
        "profile_fields": {k: v[0] for k, v in bmodel.PROFILE_FIELDS.items()},
        "business_types": list(bmodel.BUSINESS_TYPES),
        "entities": [{"id": str(e.id), "kind": e.kind, "name": e.name, "attributes": e.attributes} for e in entities],
        "snapshots": [{"version": v, "created_at": c.isoformat()} for v, c in snaps],
    }


@router.put("/api/reality/profile")
def put_profile(
    body: dict[str, Any],
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    try:
        p = bmodel.save_profile(db, org.id, ctx.user.id, body)
    except bmodel.ProfileError as e:
        raise ApiError(422, "profile.invalid", str(e), {"field": e.field}) from e
    audit.record(
        db, "reality.profile_update", organization_id=org.id, user_id=ctx.user.id, details={"fields": sorted(body)}
    )
    return p.data


class EntityIn(Strict):
    kind: Literal["branch", "supplier", "department", "role", "channel", "market"]
    name: str = Field(min_length=1, max_length=120)
    attributes: dict[str, Any] = Field(default_factory=dict)


@router.post("/api/reality/entities", status_code=201)
def add_entity(
    body: EntityIn,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    if len(str(body.attributes)) > 2000:
        raise ApiError(422, "request.invalid", "Atributos demasiado grandes.")
    e = BusinessEntity(
        organization_id=org.id,
        kind=body.kind,
        name=body.name.strip(),
        attributes=body.attributes,
        created_by=ctx.user.id,
    )
    db.add(e)
    db.flush()
    return {"id": str(e.id), "kind": e.kind, "name": e.name, "attributes": e.attributes}


@router.delete("/api/reality/entities/{entity_id}", status_code=204)
def delete_entity(
    entity_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    e = db.execute(
        select(BusinessEntity).where(
            BusinessEntity.id == entity_id, BusinessEntity.organization_id == ctx.require_org().id
        )
    ).scalar_one_or_none()
    if e is None:
        raise not_found("entity")
    db.delete(e)
    return Response(status_code=204)


@router.post("/api/reality/snapshots", status_code=201)
def snapshot(
    ctx: AuthContext = Depends(require_permission("data.write")), db: Session = Depends(get_db, scope="function")
) -> dict[str, Any]:
    s = bmodel.take_snapshot(db, ctx.require_org().id, ctx.user.id)
    return {"version": s.version, "created_at": s.created_at.isoformat() if s.created_at else None}


@router.get("/api/reality/snapshots/{version}")
def get_snapshot(
    version: int,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    s = db.execute(
        select(BusinessSnapshot).where(
            BusinessSnapshot.organization_id == ctx.require_org().id, BusinessSnapshot.version == version
        )
    ).scalar_one_or_none()
    if s is None:
        raise not_found("snapshot")
    return {"version": s.version, "created_at": s.created_at.isoformat(), "state": s.state}


# --- Simulaciones ------------------------------------------------------------------------------------------
@router.get("/api/simulations/templates")
def templates(
    ctx: AuthContext = Depends(require_permission("data.read")), db: Session = Depends(get_db, scope="function")
) -> list[dict[str, Any]]:
    org = ctx.require_org()
    state = bmodel.build_state(db, org.id)
    out = []
    for key in sim_engine.TEMPLATES:
        hints = planning.calibration_hints(db, org.id, key)
        assumptions = [{**a, "calibration": hints.get(a["key"])} for a in sim_engine.default_assumptions(key, state)]
        out.append({"key": key, "assumptions": assumptions})
    return out


class InterpretIn(Strict):
    question: str = Field(min_length=1, max_length=500)


@router.post("/api/simulations/interpret")
def interpret(body: InterpretIn, ctx: AuthContext = Depends(require_permission("data.read"))) -> dict[str, Any]:
    return {"match": sim_engine.interpret(body.question)}


class SimulationIn(Strict):
    template: str = Field(min_length=1, max_length=48)
    title: str | None = Field(default=None, max_length=160)
    question: str | None = Field(default=None, max_length=500)
    overrides: dict[str, Any] = Field(default_factory=dict)
    horizon: int = Field(default=12, ge=sim_engine.MIN_H, le=sim_engine.MAX_H)


class RecalcIn(Strict):
    overrides: dict[str, Any] = Field(default_factory=dict)
    horizon: int | None = Field(default=None, ge=sim_engine.MIN_H, le=sim_engine.MAX_H)
    refresh_data: bool = False


def _validate_overrides(overrides: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for k, v in overrides.items():
        if not isinstance(k, str) or len(k) > 48:
            raise ApiError(422, "request.invalid", "Supuesto inválido.")
        vals = v if isinstance(v, dict) else {"base": v}
        out = {}
        for part in ("low", "base", "high"):
            x = vals.get(part)
            if x is None:
                continue
            if not isinstance(x, (int, float)) or isinstance(x, bool) or abs(float(x)) > 1e12 or float(x) != float(x):
                raise ApiError(422, "simulation.invalid_value", "Valor no válido.", {"assumption": k})
            out[part] = float(x)
        clean[k] = out
    return clean


def _new_version(
    db: Session, sim: Simulation, snap: BusinessSnapshot, overrides: dict[str, Any], horizon: int, user_id: UUID
) -> SimulationVersion:
    hints = planning.calibration_hints(db, sim.organization_id, sim.template)
    defaults = [
        {**a, "calibration": hints.get(a["key"])} for a in sim_engine.default_assumptions(sim.template, snap.state)
    ]
    assumptions = sim_engine.merge_assumptions(defaults, overrides)
    version = sim.latest_version + 1
    seed = 7919 * version + 17
    results = sim_engine.run(sim.template, snap.state, assumptions, horizon, seed=seed)
    v = SimulationVersion(
        organization_id=sim.organization_id,
        simulation_id=sim.id,
        version=version,
        snapshot_id=snap.id,
        inputs={"assumptions": assumptions, "overrides": overrides, "horizon": horizon, "seed": seed},
        results=results,
        engine_version=sim_engine.ENGINE_VERSION,
        created_by=user_id,
    )
    db.add(v)
    sim.latest_version = version
    sim.updated_at = datetime.now(UTC)
    db.flush()
    return v


def _version_out(v: SimulationVersion, snap_version: int | None) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "version": v.version,
        "snapshot_version": snap_version,
        "inputs": v.inputs,
        "results": v.results,
        "engine_version": v.engine_version,
        "created_at": v.created_at.isoformat(),
    }


def _sim_out(db: Session, sim: Simulation, version: int | None = None) -> dict[str, Any]:
    versions = (
        db.execute(
            select(SimulationVersion)
            .where(SimulationVersion.simulation_id == sim.id)
            .order_by(SimulationVersion.version)
        )
        .scalars()
        .all()
    )
    current = next((v for v in versions if v.version == (version or sim.latest_version)), None)
    if current is None:
        raise not_found("simulation_version")
    snap = db.get(BusinessSnapshot, current.snapshot_id) if current.snapshot_id else None
    plan = db.execute(
        select(DecisionPlan.id).where(DecisionPlan.simulation_id == sim.id).order_by(DecisionPlan.created_at.desc())
    ).first()
    return {
        "id": str(sim.id),
        "title": sim.title,
        "template": sim.template,
        "question": sim.question,
        "latest_version": sim.latest_version,
        "versions": [
            {"version": v.version, "created_at": v.created_at.isoformat(), "status": v.results.get("status")}
            for v in versions
        ],
        "current": _version_out(current, snap.version if snap else None),
        "plan_id": str(plan[0]) if plan else None,
        "created_at": sim.created_at.isoformat(),
    }


def _get_sim(db: Session, org_id: UUID, sim_id: UUID) -> Simulation:
    s = db.execute(
        select(Simulation).where(Simulation.id == sim_id, Simulation.organization_id == org_id)
    ).scalar_one_or_none()
    if s is None:
        raise not_found("simulation")
    return s


@router.post("/api/simulations", status_code=201)
def create_simulation(
    body: SimulationIn,
    ctx: AuthContext = Depends(require_permission("agents.run")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    if body.template not in sim_engine.TEMPLATES:
        raise ApiError(422, "simulation.unknown_template", "Tipo de decisión desconocido.")
    if not sim_limiter.hit(f"sim:{ctx.user.id}"):
        raise ApiError(429, "auth.rate_limited", "Demasiadas simulaciones seguidas. Espera un momento.")
    overrides = _validate_overrides(body.overrides)
    snap = bmodel.take_snapshot(db, org.id, ctx.user.id)
    sim = Simulation(
        organization_id=org.id,
        created_by=ctx.user.id,
        title=(body.title or body.template)[:160],
        template=body.template,
        question=body.question,
    )
    db.add(sim)
    db.flush()
    _new_version(db, sim, snap, overrides, body.horizon, ctx.user.id)
    audit.record(
        db,
        "simulation.create",
        organization_id=org.id,
        user_id=ctx.user.id,
        target_type="simulation",
        target_id=sim.id,
        details={"template": sim.template},
    )
    return _sim_out(db, sim)


@router.get("/api/simulations")
def list_simulations(
    ctx: AuthContext = Depends(require_permission("data.read")), db: Session = Depends(get_db, scope="function")
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Simulation)
        .where(Simulation.organization_id == ctx.require_org().id)
        .order_by(Simulation.updated_at.desc())
        .limit(100)
    ).scalars()
    return [
        {
            "id": str(s.id),
            "title": s.title,
            "template": s.template,
            "latest_version": s.latest_version,
            "updated_at": s.updated_at.isoformat(),
        }
        for s in rows
    ]


@router.get("/api/simulations/{sim_id}")
def get_simulation(
    sim_id: UUID,
    version: int | None = None,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return _sim_out(db, _get_sim(db, ctx.require_org().id, sim_id), version)


@router.post("/api/simulations/{sim_id}/recalculate")
def recalculate(
    sim_id: UUID,
    body: RecalcIn,
    ctx: AuthContext = Depends(require_permission("agents.run")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    sim = _get_sim(db, org.id, sim_id)
    if not sim_limiter.hit(f"sim:{ctx.user.id}"):
        raise ApiError(429, "auth.rate_limited", "Demasiadas simulaciones seguidas. Espera un momento.")
    last = db.execute(
        select(SimulationVersion).where(
            SimulationVersion.simulation_id == sim.id, SimulationVersion.version == sim.latest_version
        )
    ).scalar_one()
    snap = db.get(BusinessSnapshot, last.snapshot_id) if last.snapshot_id and not body.refresh_data else None
    if snap is None:
        snap = bmodel.take_snapshot(db, org.id, ctx.user.id)
    overrides = {**last.inputs.get("overrides", {}), **_validate_overrides(body.overrides)}
    _new_version(db, sim, snap, overrides, body.horizon or int(last.inputs.get("horizon", 12)), ctx.user.id)
    return _sim_out(db, sim)


@router.delete("/api/simulations/{sim_id}", status_code=204)
def delete_simulation(
    sim_id: UUID,
    ctx: AuthContext = Depends(require_permission("agents.manage")),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    sim = _get_sim(db, ctx.require_org().id, sim_id)
    db.delete(sim)
    return Response(status_code=204)


# --- Planes ------------------------------------------------------------------------------------------------
def _plan_out(db: Session, plan: DecisionPlan) -> dict[str, Any]:
    actions = db.execute(
        select(PlanAction).where(PlanAction.plan_id == plan.id).order_by(PlanAction.created_at)
    ).scalars()
    return {
        "id": str(plan.id),
        "title": plan.title,
        "status": plan.status,
        "simulation_id": str(plan.simulation_id) if plan.simulation_id else None,
        "content": plan.content,
        "approved_at": plan.approved_at.isoformat() if plan.approved_at else None,
        "created_at": plan.created_at.isoformat(),
        "actions": [
            {
                "id": str(a.id),
                "type": a.action_type,
                "level": a.level,
                "status": a.status,
                "payload": a.payload,
                "result": a.result,
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            }
            for a in actions
        ],
        "comparison": planning.comparison(db, plan),
        "available_actions": [{"type": k, **v} for k, v in planning.ACTIONS.items()],
    }


class PlanIn(Strict):
    version: int | None = None


@router.post("/api/simulations/{sim_id}/plan", status_code=201)
def create_plan(
    sim_id: UUID,
    body: PlanIn,
    ctx: AuthContext = Depends(require_permission("agents.run")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    sim = _get_sim(db, org.id, sim_id)
    v = db.execute(
        select(SimulationVersion).where(
            SimulationVersion.simulation_id == sim.id, SimulationVersion.version == (body.version or sim.latest_version)
        )
    ).scalar_one_or_none()
    if v is None:
        raise not_found("simulation_version")
    if v.results.get("status") != "ok":
        raise ApiError(409, "simulation.needs_input", "Completa los supuestos antes de crear un plan.")
    plan = DecisionPlan(
        organization_id=org.id,
        simulation_id=sim.id,
        simulation_version_id=v.id,
        title=sim.title,
        status="draft",
        content=planning.build_content(sim, v, ctx.user.preferred_language),
        created_by=ctx.user.id,
    )
    db.add(plan)
    db.flush()
    audit.record(db, "plan.create", organization_id=org.id, user_id=ctx.user.id, target_type="plan", target_id=plan.id)
    return _plan_out(db, plan)


@router.get("/api/decision-plans")
def list_plans(
    ctx: AuthContext = Depends(require_permission("data.read")), db: Session = Depends(get_db, scope="function")
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(DecisionPlan)
        .where(DecisionPlan.organization_id == ctx.require_org().id)
        .order_by(DecisionPlan.updated_at.desc())
        .limit(100)
    ).scalars()
    return [
        {"id": str(p.id), "title": p.title, "status": p.status, "updated_at": p.updated_at.isoformat()} for p in rows
    ]


@router.get("/api/decision-plans/{plan_id}")
def get_plan(
    plan_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return _plan_out(db, planning.get_plan(db, ctx.require_org().id, plan_id))


@router.patch("/api/decision-plans/{plan_id}")
def edit_plan(
    plan_id: UUID,
    body: dict[str, Any],
    ctx: AuthContext = Depends(require_permission("agents.run")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    plan = planning.get_plan(db, ctx.require_org().id, plan_id)
    if len(str(body)) > 50_000:
        raise ApiError(422, "request.invalid", "Plan demasiado grande.")
    planning.edit_plan(db, plan, body)
    audit.record(
        db,
        "plan.edit",
        organization_id=plan.organization_id,
        user_id=ctx.user.id,
        target_type="plan",
        target_id=plan.id,
        details={"fields": sorted(body)},
    )
    return _plan_out(db, plan)


@router.post("/api/decision-plans/{plan_id}/recalculate")
def recalc_plan(
    plan_id: UUID,
    body: RecalcIn,
    ctx: AuthContext = Depends(require_permission("agents.run")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Cambia supuestos del plan: nueva versión de la simulación y se recalculan las secciones financieras
    (las tareas editadas por la persona se conservan)."""
    org = ctx.require_org()
    plan = planning.get_plan(db, org.id, plan_id)
    if plan.status != "draft" or plan.simulation_id is None:
        raise ApiError(409, "plan.not_editable", "Solo se recalculan planes en borrador.")
    recalculate(plan.simulation_id, body, ctx, db)
    sim = _get_sim(db, org.id, plan.simulation_id)
    v = db.execute(
        select(SimulationVersion).where(
            SimulationVersion.simulation_id == sim.id, SimulationVersion.version == sim.latest_version
        )
    ).scalar_one()
    if v.results.get("status") != "ok":
        raise ApiError(409, "simulation.needs_input", "Completa los supuestos antes de recalcular el plan.")
    fresh = planning.build_content(sim, v, ctx.user.preferred_language)
    keep: dict[str, Any] = {
        k: plan.content[k] for k in ("tasks", "milestones", "notes", "objective") if k in plan.content
    }
    plan.content = {**fresh, **keep}
    plan.simulation_version_id = v.id
    plan.updated_at = datetime.now(UTC)
    db.flush()
    return _plan_out(db, plan)


@router.post("/api/decision-plans/{plan_id}/approve")
def approve_plan(
    plan_id: UUID,
    ctx: AuthContext = Depends(require_permission("approvals.decide")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    plan = planning.approve_plan(db, planning.get_plan(db, ctx.require_org().id, plan_id), ctx.user.id)
    return _plan_out(db, plan)


class StatusIn(Strict):
    status: Literal["completed", "abandoned"]


@router.post("/api/decision-plans/{plan_id}/status")
def set_status(
    plan_id: UUID,
    body: StatusIn,
    ctx: AuthContext = Depends(require_permission("approvals.decide")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    plan = planning.get_plan(db, ctx.require_org().id, plan_id)
    if plan.status in ("completed", "abandoned"):
        raise ApiError(409, "plan.closed", "El plan ya está cerrado.")
    plan.status = body.status
    plan.updated_at = datetime.now(UTC)
    audit.record(
        db,
        f"plan.{body.status}",
        organization_id=plan.organization_id,
        user_id=ctx.user.id,
        target_type="plan",
        target_id=plan.id,
    )
    db.flush()
    return _plan_out(db, plan)


class ActionIn(Strict):
    action_type: str = Field(min_length=1, max_length=48)
    task_id: str | None = Field(default=None, max_length=16)


@router.post("/api/decision-plans/{plan_id}/actions", status_code=201)
def request_action(
    plan_id: UUID,
    body: ActionIn,
    ctx: AuthContext = Depends(require_permission("agents.run")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    plan = planning.get_plan(db, ctx.require_org().id, plan_id)
    planning.request_action(db, plan, body.action_type, ctx.user.id, ctx.user.preferred_language, body.task_id)
    return _plan_out(db, plan)


class DecisionIn(Strict):
    approve: bool


@router.post("/api/plan-actions/{action_id}/decision")
def decide_action(
    action_id: UUID,
    body: DecisionIn,
    request: Request,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    org = ctx.require_org()
    a = db.execute(
        select(PlanAction).where(PlanAction.id == action_id, PlanAction.organization_id == org.id)
    ).scalar_one_or_none()
    if a is None:
        raise not_found("plan_action")
    planning.decide_action(db, a, approve=body.approve, user_id=ctx.user.id, permissions=ctx.permissions)
    _ = client_ip(request)
    return _plan_out(db, planning.get_plan(db, org.id, a.plan_id))


class OutcomeIn(Strict):
    month: int = Field(ge=1, le=60)
    revenue: float | None = Field(default=None, ge=-1e12, le=1e12)
    costs: float | None = Field(default=None, ge=-1e12, le=1e12)
    investment: float | None = Field(default=None, ge=0, le=1e12)


@router.post("/api/decision-plans/{plan_id}/outcomes", status_code=201)
def record_outcome(
    plan_id: UUID,
    body: OutcomeIn,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    plan = planning.get_plan(db, ctx.require_org().id, plan_id)
    planning.record_outcome(db, plan, body.month, body.model_dump(exclude={"month"}), ctx.user.id)
    audit.record(
        db,
        "plan.outcome",
        organization_id=plan.organization_id,
        user_id=ctx.user.id,
        target_type="plan",
        target_id=plan.id,
        details={"month": body.month},
    )
    return _plan_out(db, plan)
