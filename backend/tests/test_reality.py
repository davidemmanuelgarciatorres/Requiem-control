"""Business Reality Engine: modelo unificado, simulación, planes, acciones autorizadas y aprendizaje."""

import pytest

from app.reality import simulation as eng
from tests.test_agents import import_dataset

MONTHS8 = (
    "Fecha;Concepto;Monto\n"
    + "".join(f"15/{m:02d}/2026;Ventas;{v}\n15/{m:02d}/2026;Renta;-{c}\n" for m, v, c in [
        (1, 100000, 60000), (2, 104000, 61000), (3, 98000, 60500), (4, 107000, 62000),
        (5, 111000, 63000), (6, 103000, 61500), (7, 115000, 64000), (8, 118000, 65000),
    ])
).encode()  # fmt: skip


def sim(client, template, overrides=None, horizon=12, **kw):
    r = client.send(
        "POST", "/api/simulations", json={"template": template, "overrides": overrides or {}, "horizon": horizon, **kw}
    )
    assert r.status_code == 201, r.text
    return r.json()


def profile(client, **data):
    r = client.send("PUT", "/api/reality/profile", json=data)
    assert r.status_code == 200, r.text
    return r.json()


def kpis(s, scenario="expected"):
    return s["current"]["results"]["scenarios"][scenario]["kpis"]


# --- Modelo -------------------------------------------------------------------------------------------------
def test_model_without_data_lists_what_is_missing_and_never_invents(client):
    client.register("ana@example.com")
    m = client.get("/api/reality/model").json()
    assert m["state"]["financial"] is None and "revenue" in m["state"]["missing"]
    assert all(n["provenance"] == "missing" for n in m["graph"]["nodes"] if n["id"] in ("revenue", "cash"))
    assert {"from": "investment", "to": "cash", "effect": "-"} in m["graph"]["edges"]


def test_profile_is_validated_and_feeds_the_model(client):
    client.register("ana@example.com")
    bad = client.send("PUT", "/api/reality/profile", json={"cash_available": -5})
    assert bad.status_code == 422 and bad.json()["error"]["field"] == "cash_available"
    assert client.send("PUT", "/api/reality/profile", json={"hacker": 1}).status_code == 422
    profile(client, cash_available=250000, employees=6, avg_salary_monthly=12000, business_type="retail")
    m = client.get("/api/reality/model").json()
    nodes = {n["id"]: n for n in m["graph"]["nodes"]}
    assert nodes["cash"]["value"] == 250000 and nodes["cash"]["provenance"] == "profile"
    assert nodes["payroll"]["value"] == 72000 and nodes["payroll"]["provenance"] == "calculated"
    profile(client, cash_available="")  # vacío = borrar
    assert "cash_available" not in client.get("/api/reality/model").json()["profile"]


def test_model_uses_imported_finance_data(client):
    client.register("ana@example.com")
    import_dataset(client, content=MONTHS8, roles={"Concepto": "category"})
    st = client.get("/api/reality/model").json()["state"]
    assert st["financial"]["history_months"] == 8 and st["financial"]["avg_revenue"] == pytest.approx(
        (103000 + 115000 + 118000) / 3, 0.01
    )
    assert st["financial"]["volatility"] is not None
    keys = {f["key"]: f["provenance"] for f in st["facts"]}
    assert keys["revenue"] == "data" and keys["growth_monthly"] == "calculated"


def test_entities_and_isolation(client, make_client):
    client.register("ana@example.com")
    e = client.send("POST", "/api/reality/entities", json={"kind": "branch", "name": "Centro"}).json()
    other = make_client()
    other.register("beto@example.com")
    assert other.get("/api/reality/model").json()["entities"] == []
    assert other.send("DELETE", f"/api/reality/entities/{e['id']}").status_code == 404
    assert client.send("POST", "/api/reality/entities", json={"kind": "planet", "name": "x"}).status_code == 422
    assert client.send("DELETE", f"/api/reality/entities/{e['id']}").status_code == 204


# --- Simulación ---------------------------------------------------------------------------------------------
def test_exact_deterministic_calculation():
    """Precio +10 % con elasticidad −1: volumen 0.9; ingresos 100,000·1.1·0.9 = 99,000; costo variable
    0.5·100,000·0.9 = 45,000; utilidad 99,000 − 45,000 − 30,000 = 24,000 (base: 20,000) → +4,000/mes."""
    state = {
        "financial": None,
        "profile": {"fixed_costs_monthly": 30000, "cash_available": 50000},
        "facts": [],
        "entities": {},
    }
    a = eng.merge_assumptions(
        eng.default_assumptions("price_change", state),
        {"base_revenue": 100000, "base_expenses": 80000, "price_pct": 0.10, "elasticity": -1.0},
    )
    r = eng.run("price_change", state, a, 12)
    m1 = r["scenarios"]["expected"]["months"][0]
    assert (m1["revenue"], m1["costs"], m1["profit"]) == (99000, 75000, 24000)
    assert r["scenarios"]["expected"]["kpis"]["incremental_profit"] == 48000
    assert r["baseline"]["months"][-1]["cash"] == 50000 + 12 * 20000
    assert r["montecarlo"]["available"] is False  # sin historia no se inventa una distribución


def test_hiring_shows_when_cash_runs_out():
    state = {
        "financial": None,
        "profile": {"fixed_costs_monthly": 30000, "cash_available": 100000},
        "facts": [],
        "entities": {},
    }
    a = eng.merge_assumptions(
        eng.default_assumptions("hire", state),
        {"base_revenue": 100000, "base_expenses": 80000, "count": 5, "salary": 10000, "payroll_burden": 0.3},
    )
    k = eng.run("hire", state, a, 6)["scenarios"]["expected"]["kpis"]
    # +65,000 de nómina: utilidad 20,000 − 65,000 = −45,000/mes → 55,000, 10,000, −35,000…
    assert k["first_negative_cash_month"] == 3 and k["incremental_profit"] == -65000 * 6


def test_branch_simulation_asks_first_then_versions_never_rewrite_history(client):
    client.register("ana@example.com")
    import_dataset(client, content=MONTHS8, roles={"Concepto": "category"})
    profile(client, cash_available=600000, employees=8, avg_salary_monthly=11000, branches=2, fixed_costs_monthly=30000)
    s = sim(client, "open_branch", title="Nueva sucursal en Zapopan")
    assert s["current"]["results"] == {"status": "needs_input", "missing": ["investment", "branch_fixed_costs"]}
    r = client.send(
        "POST",
        f"/api/simulations/{s['id']}/recalculate",
        json={
            "overrides": {"investment": {"low": 400000, "base": 500000, "high": 650000}, "branch_fixed_costs": 25000}
        },
    )
    s2 = r.json()
    assert s2["latest_version"] == 2 and s2["current"]["results"]["status"] == "ok"
    res = s2["current"]["results"]
    assert (
        kpis(s2, "conservative")["incremental_profit"]
        <= kpis(s2)["incremental_profit"]
        <= kpis(s2, "optimistic")["incremental_profit"]
    )
    assert kpis(s2)["investment"] >= 500000 and res["sensitivity"][0]["swing"] >= res["sensitivity"][-1]["swing"]
    assert res["montecarlo"]["available"] is True
    mc = res["montecarlo"]
    assert mc["total_profit"]["p10"] <= mc["total_profit"]["p50"] <= mc["total_profit"]["p90"]
    assert {d["key"] for d in res["data_used"]} >= {"revenue", "cash_available"}
    assert res["confidence"]["level"] in ("medium", "high")
    v1 = client.get(f"/api/simulations/{s['id']}?version=1").json()["current"]
    assert v1["results"]["status"] == "needs_input" and v1["snapshot_version"] == s2["current"]["snapshot_version"]
    # El mismo cálculo con la misma semilla da exactamente lo mismo (reproducible).
    st = client.get(f"/api/reality/snapshots/{v1['snapshot_version']}").json()["state"]
    again = eng.run("open_branch", st, s2["current"]["inputs"]["assumptions"], 12, seed=s2["current"]["inputs"]["seed"])
    assert again["montecarlo"] == mc


def test_every_template_runs_and_unknown_is_rejected(client):
    client.register("ana@example.com")
    profile(client, cash_available=100000, fixed_costs_monthly=20000, avg_salary_monthly=9000, employees=3)
    base = {"base_revenue": 90000, "base_expenses": 70000}
    needs = {
        "open_branch": {"investment": 300000, "branch_fixed_costs": 20000, "per_branch_revenue": 90000},
        "expand_city": {"investment": 400000, "branch_fixed_costs": 25000, "per_branch_revenue": 90000},
        "hire": {"count": 2},
        "price_change": {"price_pct": 0.05},
        "supplier_increase": {"cost_pct": 0.12},
        "demand_change": {"demand_pct": -0.15},
        "lose_customer": {"customer_share": 0.2},
        "expand_inventory": {"amount": 50000},
        "marketing": {"spend_monthly": 5000},
        "cost_reduction": {"savings_monthly": 4000},
        "payment_delay": {"delay_days": 30},
        "custom": {},
    }
    assert set(needs) == set(eng.TEMPLATES)
    for t, extra in needs.items():
        s = sim(client, t, {**base, **extra}, horizon=6)
        assert s["current"]["results"]["status"] == "ok", (t, s["current"]["results"])
    assert client.send("POST", "/api/simulations", json={"template": "nope"}).status_code == 422
    assert (
        client.send("POST", "/api/simulations", json={"template": "hire", "overrides": {"count": "x"}}).status_code
        == 422
    )
    assert client.send("POST", "/api/simulations", json={"template": "hire", "horizon": 99}).status_code == 422
    k = kpis(sim(client, "supplier_increase", {**base, "cost_pct": 0.12}, horizon=6))
    assert k["incremental_profit"] < 0
    k = kpis(sim(client, "payment_delay", {**base, "delay_days": 30}, horizon=6))
    assert k["incremental_profit"] == 0 and k["min_cash"] < 100000 + 6 * 20000


def test_questions_are_interpreted_without_inventing_numbers(client):
    client.register("ana@example.com")
    m = lambda q: client.send("POST", "/api/simulations/interpret", json={"question": q}).json()["match"]  # noqa: E731
    assert m("¿Qué pasaría si abro otra sucursal?") == {"template": "open_branch", "overrides": {}}
    assert m("¿Puedo pagar contratar 5 empleados?") == {"template": "hire", "overrides": {"count": 5}}
    assert m("¿Qué pasa si mi proveedor sube 12% los precios?") == {
        "template": "supplier_increase",
        "overrides": {"cost_pct": 0.12},
    }
    assert m("What if sales decrease by 15%?") == {"template": "demand_change", "overrides": {"demand_pct": -0.15}}
    assert m("¿Y si me expando a otra ciudad?")["template"] == "expand_city"
    assert m("¿Cuánto vendí ayer?") is None


# --- Planes, acciones y aprendizaje --------------------------------------------------------------------------
def ready_branch(client):
    profile(client, cash_available=600000, fixed_costs_monthly=30000, avg_salary_monthly=11000, employees=6, branches=1)
    return sim(
        client,
        "open_branch",
        {"base_revenue": 150000, "base_expenses": 110000, "investment": 500000, "branch_fixed_costs": 25000},
        title="Sucursal norte",
    )


def test_plan_lifecycle_with_leveled_authorization(client, make_client):
    client.register("lider@example.com")
    s = ready_branch(client)
    plan = client.send("POST", f"/api/simulations/{s['id']}/plan", json={}).json()
    c = plan["content"]
    assert (
        plan["status"] == "draft"
        and len(c["tasks"]) >= 6
        and c["recommendation"]["verdict"] in ("proceed", "caution", "reconsider")
    )
    assert c["resources"]["investment"] >= 500000 and c["kpis"] and c["risks"] and c["reconsider"]
    pid = plan["id"]
    # Un Miembro puede preparar, pero no aprobar.
    member = make_client()
    member.register("miembro@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "miembro@example.com", "role": "member"})
    org = client.get("/api/auth/me").json()["active_organization"]["id"]
    member.send("POST", "/api/auth/switch-organization", json={"organization_id": org})
    assert member.send("POST", f"/api/decision-plans/{pid}/approve").status_code == 403
    draft = member.send(
        "POST", f"/api/decision-plans/{pid}/actions", json={"action_type": "plan.supplier_message"}
    ).json()
    msg = next(a for a in draft["actions"] if a["type"] == "plan.supplier_message")
    assert msg["status"] == "prepared" and msg["result"]["sent"] is False and msg["level"] == 3
    assert (
        member.send("POST", f"/api/decision-plans/{pid}/actions", json={"action_type": "plan.start"}).status_code == 409
    )  # no aprobado
    approved = client.send("POST", f"/api/decision-plans/{pid}/approve").json()
    assert approved["status"] == "approved" and approved["approved_at"]
    assert client.send("POST", f"/api/decision-plans/{pid}/approve").status_code == 409
    p = member.send("POST", f"/api/decision-plans/{pid}/actions", json={"action_type": "plan.start"}).json()
    start = next(a for a in p["actions"] if a["type"] == "plan.start")
    again = member.send("POST", f"/api/decision-plans/{pid}/actions", json={"action_type": "plan.start"}).json()
    assert len([a for a in again["actions"] if a["type"] == "plan.start"]) == 1  # sin duplicados
    assert member.send("POST", f"/api/plan-actions/{start['id']}/decision", json={"approve": True}).status_code == 403
    done = client.send("POST", f"/api/plan-actions/{start['id']}/decision", json={"approve": True}).json()
    assert (
        done["status"] == "in_progress"
        and next(a for a in done["actions"] if a["type"] == "plan.start")["status"] == "executed"
    )
    assert client.send("POST", f"/api/plan-actions/{start['id']}/decision", json={"approve": True}).status_code == 409
    # Nivel 6 (alto impacto): solo el Líder.
    r = client.send("POST", f"/api/decision-plans/{pid}/actions", json={"action_type": "plan.reserve_budget"}).json()
    res = next(a for a in r["actions"] if a["type"] == "plan.reserve_budget")
    assert res["level"] == 6 and res["payload"]["reversible"] is True and res["payload"]["intent"]
    out = client.send("POST", f"/api/plan-actions/{res['id']}/decision", json={"approve": True}).json()
    exec_ = next(a for a in out["actions"] if a["type"] == "plan.reserve_budget")
    assert exec_["status"] == "executed" and exec_["result"]["cash_after"] == 600000 - c["resources"]["investment"]


def test_co_leader_cannot_authorize_high_impact(client, make_client):
    client.register("lider@example.com")
    s = ready_branch(client)
    pid = client.send("POST", f"/api/simulations/{s['id']}/plan", json={}).json()["id"]
    client.send("POST", f"/api/decision-plans/{pid}/approve")
    co = make_client()
    co.register("co@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "co@example.com", "role": "admin"})
    co.send(
        "POST",
        "/api/auth/switch-organization",
        json={"organization_id": client.get("/api/auth/me").json()["active_organization"]["id"]},
    )
    r = co.send("POST", f"/api/decision-plans/{pid}/actions", json={"action_type": "plan.reserve_budget"}).json()
    aid = next(a for a in r["actions"] if a["type"] == "plan.reserve_budget")["id"]
    d = co.send("POST", f"/api/plan-actions/{aid}/decision", json={"approve": True})
    assert d.status_code == 403 and d.json()["error"]["code"] == "plan.action_level"


def test_editing_and_recalculating_keeps_user_tasks(client):
    client.register("ana@example.com")
    s = ready_branch(client)
    plan = client.send("POST", f"/api/simulations/{s['id']}/plan", json={}).json()
    tasks = plan["content"]["tasks"]
    tasks[0]["title"] = "Visitar 3 locales"
    assert client.send("PATCH", f"/api/decision-plans/{plan['id']}", json={"tasks": tasks}).status_code == 200
    assert client.send("PATCH", f"/api/decision-plans/{plan['id']}", json={"recommendation": {}}).status_code == 422
    r = client.send(
        "POST", f"/api/decision-plans/{plan['id']}/recalculate", json={"overrides": {"investment": 800000}}
    ).json()
    assert r["content"]["tasks"][0]["title"] == "Visitar 3 locales"
    assert r["content"]["resources"]["investment"] > plan["content"]["resources"]["investment"]
    assert client.get(f"/api/simulations/{s['id']}").json()["latest_version"] == 2


def test_real_results_are_compared_and_calibrate_future_estimates(client):
    client.register("ana@example.com")
    s = ready_branch(client)
    plan = client.send("POST", f"/api/simulations/{s['id']}/plan", json={}).json()
    pid = plan["id"]
    assert (
        client.send("POST", f"/api/decision-plans/{pid}/outcomes", json={"month": 1, "revenue": 1}).status_code == 409
    )  # sin aprobar
    client.send("POST", f"/api/decision-plans/{pid}/approve")
    exp = client.get(f"/api/simulations/{s['id']}").json()["current"]["results"]
    m1 = exp["scenarios"]["expected"]["months"][0]["revenue"] - exp["baseline"]["months"][0]["revenue"]
    m2 = exp["scenarios"]["expected"]["months"][1]["revenue"] - exp["baseline"]["months"][1]["revenue"]
    client.send(
        "POST",
        f"/api/decision-plans/{pid}/outcomes",
        json={"month": 1, "revenue": round(m1 * 0.5, 2), "investment": 650000},
    )
    r = client.send(
        "POST", f"/api/decision-plans/{pid}/outcomes", json={"month": 2, "revenue": round(m2 * 0.5, 2)}
    ).json()
    devs = {d["metric"]: d for d in r["comparison"]["deviations"]}
    assert devs["revenue"]["deviation"] == pytest.approx(-0.5, abs=0.01) and devs["revenue"]["significant"] is True
    assert devs["revenue"]["likely_assumptions"][0] in ("revenue_ratio", "per_branch_revenue", "ramp_months")
    assert r["comparison"]["original_version"] == 1  # la simulación original no se reescribe
    t = next(x for x in client.get("/api/simulations/templates").json() if x["key"] == "open_branch")
    hint = next(a["calibration"] for a in t["assumptions"] if a["key"] == devs["revenue"]["likely_assumptions"][0])
    assert hint == {"ratio": pytest.approx(0.5, abs=0.01), "evidence": 1}


def test_simulations_and_plans_are_isolated(client, make_client):
    client.register("ana@example.com")
    s = ready_branch(client)
    pid = client.send("POST", f"/api/simulations/{s['id']}/plan", json={}).json()["id"]
    other = make_client()
    other.register("beto@example.com")
    assert other.get(f"/api/simulations/{s['id']}").status_code == 404
    assert other.get(f"/api/decision-plans/{pid}").status_code == 404
    assert other.send("POST", f"/api/decision-plans/{pid}/approve").status_code == 404
    assert other.get("/api/simulations").json() == [] and other.get("/api/decision-plans").json() == []


def test_assistant_turns_decision_questions_into_simulations(client):
    client.register("ana@example.com")
    a = client.send("POST", "/api/assistant/messages", json={"question": "¿Qué pasaría si abro otra sucursal?"}).json()[
        "answer"
    ]
    assert a["meta"]["simulation"] == {"template": "open_branch", "overrides": {}}
    assert a["parts"][-1]["kind"] == "suggestion" and "simularla" in a["parts"][-1]["text"]
    b = client.send("POST", "/api/assistant/messages", json={"question": "¿Cuánto vendí?"}).json()["answer"]
    assert "simulation" not in b["meta"]
