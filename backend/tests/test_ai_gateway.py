"""Enrutamiento de modelos por complejidad y plan, y control de costos de IA."""

from sqlalchemy import text

from app import ai_gateway, entitlements
from app.agents import providers
from app.config import get_settings
from tests.test_agents import activate, import_dataset, run
from tests.test_finance import CSV


class Recorder:
    """Proveedor falso: registra qué modelo se usó y cuántas veces."""

    def __init__(self, calls, fail=None):
        self.calls, self.fail = calls, fail

    def __call__(self, model, tier="advanced"):
        calls, fail = self.calls, self.fail

        class P:
            name, simulated = providers.MODEL_CATALOG[model].provider, False

            def __init__(self):
                self.model, self.tier = model, tier

            def _result(self, txt):
                if fail:
                    raise providers.ProviderError(fail, "x")
                calls.append((model, tier))
                return providers.ProviderResult(
                    text=txt, provider=self.name, model=model, simulated=False,
                    input_tokens=1200, output_tokens=80, cost_usd=0.0003,
                )  # fmt: skip

            def complete(self, *, system, messages):
                return self._result("[VERIFIED] Respuesta de IA.")

            def summarize(self, **_):
                return self._result("Resumen de IA.")

        return P()


def ask(client, q, conv=None):
    body = {"question": q, **({"conversation_id": conv} if conv else {})}
    return client.send("POST", "/api/assistant/messages", json=body).json()["answer"]


def events(owner_engine, org_id=None):
    with owner_engine.begin() as c:
        q = "SELECT feature, agent_id, model, complexity, status, input_tokens, output_tokens, cost_usd FROM ai_usage_events"
        rows = c.execute(
            text(q + (" WHERE organization_id = :o" if org_id else "") + " ORDER BY id"), {"o": org_id}
        ).all()
    return [dict(r._mapping) for r in rows]


def org_id(client):
    return client.get("/api/auth/me").json()["active_organization"]["id"]


# --- Enrutamiento ----------------------------------------------------------------------------------------------
def test_question_complexity():
    assert ai_gateway.classify_question("¿Cuánto vendí?") == "simple"
    assert ai_gateway.classify_question("¿Por qué bajaron mis ventas?") == "complex"
    assert ai_gateway.classify_question("Compara octubre y noviembre") == "complex"
    assert ai_gateway.classify_question("hola", intents=["finance", "inventory"]) == "complex"
    assert ai_gateway.classify_question("x" * 200) == "complex"
    assert ai_gateway.classify_facts({"highlights": ["a"]}) == "simple"
    assert ai_gateway.classify_facts({"highlights": ["a"] * 6}) == "complex"


def test_free_always_uses_flash_lite_and_premium_routes_by_complexity(client, fake_ai, premium):
    calls = []
    fake_ai(Recorder(calls))
    client.register("ana@example.com")
    ask(client, "¿Cuánto vendí?")
    ask(client, "¿Por qué bajaron mis ventas frente al mes pasado?")
    assert [m for m, _ in calls] == ["gemini-2.5-flash-lite", "gemini-2.5-flash-lite"]  # techo del plan gratuito
    premium(client)
    ask(client, "¿Cuántos clientes tengo?")
    ask(client, "Compara mis gastos y explica la tendencia")
    assert [m for m, _ in calls[2:]] == ["gemini-2.5-flash-lite", "gemini-2.5-flash"]


def test_plan_models_come_from_the_database_and_never_exceed_it(client, fake_ai, owner_engine, monkeypatch):
    calls = []
    fake_ai(Recorder(calls))
    client.register("ana@example.com")
    with owner_engine.begin() as c:  # Claude Sonnet preparado como proveedor adicional, sin credencial
        c.execute(text(
            "UPDATE plans SET features = features || '{\"ai_model_complex\": \"claude-sonnet-5-5\"}' WHERE code = 'free'"
        ))  # fmt: skip
    try:
        ask(client, "¿Por qué bajaron mis ventas?")
        assert calls[-1][0] == "gemini-2.5-flash-lite"  # sin clave de Anthropic → modelo simple del plan
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-real")
        ent = entitlements.for_organization  # el plan ahora permite Sonnet para tareas complejas
        from app.db import _session_factory

        db = _session_factory()()
        try:
            from app.db import set_tenant_context

            set_tenant_context(db, user_id=None, org_id=org_id(client))
            r = ai_gateway.route(ent(db, org_id(client)), "complex")
            assert r.model == "claude-sonnet-5-5" and r.provider == "anthropic"
            assert ai_gateway.route(ent(db, org_id(client)), "simple").model == "gemini-2.5-flash-lite"
        finally:
            db.close()
    finally:
        with owner_engine.begin() as c:
            c.execute(text(
                "UPDATE plans SET features = features || '{\"ai_model_complex\": \"gemini-2.5-flash-lite\"}' "
                "WHERE code = 'free'"
            ))  # fmt: skip


def test_ai_disabled_never_calls_a_provider(client, fake_ai, monkeypatch):
    calls = []
    fake_ai(Recorder(calls))
    monkeypatch.setattr(get_settings(), "ai_provider", "mock")
    client.register("ana@example.com")
    a = ask(client, "hola")
    assert calls == [] and a["meta"]["simulated"] is True


# --- Registro de consumo -----------------------------------------------------------------------------------------
def test_tokens_and_cost_are_recorded_per_org_and_agent(client, fake_ai, owner_engine):
    calls = []
    fake_ai(Recorder(calls))
    client.register("ana@example.com")
    ask(client, "¿Cuánto vendí?")
    ds = import_dataset(client, content=CSV, roles={"Concepto": "category"})
    activate(client, "financial-analyst")
    e = client.get(f"/api/agents/executions/{run(client, 'financial-analyst', ds['id']).json()['id']}").json()
    assert e["output"]["summary"]["text"] == "Resumen de IA." and e["usage"]["input_tokens"] == 1200
    rows = events(owner_engine, org_id(client))
    assert [(r["feature"], r["agent_id"], r["status"]) for r in rows] == [
        ("assistant", None, "ok"),
        ("agent_summary", "financial-analyst", "ok"),
    ]
    assert all(r["input_tokens"] == 1200 and r["output_tokens"] == 80 and float(r["cost_usd"]) == 0.0003 for r in rows)
    costs = client.get("/api/system/status").json()["ai_costs"]
    assert costs["org_spend_usd"] == 0.0006
    assert {(x["feature"], x["agent_id"]) for x in costs["by_agent"]} == {
        ("assistant", None),
        ("agent_summary", "financial-analyst"),
    }


def test_repeated_requests_are_served_from_the_cache(client, fake_ai, owner_engine):
    calls = []
    fake_ai(Recorder(calls))
    client.register("ana@example.com")
    first = ask(client, "¿Cuánto vendí?")
    second = ask(client, "  ¿Cuánto vendí?  ")
    assert len(calls) == 1 and second["meta"]["cached"] is True and first["parts"] == second["parts"]
    assert [r["status"] for r in events(owner_engine)] == ["ok", "cached"]
    assert float(events(owner_engine)[1]["cost_usd"]) == 0
    import_dataset(client, content=CSV)  # los datos cambiaron: el contexto es otro → no se reutiliza
    ask(client, "¿Cuánto vendí?")
    assert len(calls) == 2


def test_cache_and_ledger_are_isolated_between_organizations(client, make_client, fake_ai):
    calls = []
    fake_ai(Recorder(calls))
    client.register("ana@example.com")
    other = make_client()
    other.register("beto@example.com")
    ask(client, "hola")
    ask(other, "hola")
    assert len(calls) == 2  # la caché de otra organización nunca se reutiliza
    assert len(client.get("/api/system/status").json()["ai_costs"]["by_agent"]) == 1
    assert other.get("/api/system/status").json()["ai_costs"]["org_spend_usd"] == 0.0003
    from sqlalchemy import create_engine

    from tests.conftest import APP_URL

    app_engine = create_engine(APP_URL)  # rol de la aplicación (sin BYPASSRLS)
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": org_id(client)})
        visible = c.execute(text("SELECT count(*) FROM ai_usage_events")).scalar_one()
        cached = c.execute(text("SELECT count(*) FROM ai_response_cache")).scalar_one()
    app_engine.dispose()
    assert cached == 1
    assert visible == 1


# --- Protecciones -----------------------------------------------------------------------------------------------
def test_monthly_org_budget_blocks_paid_calls(client, fake_ai, owner_engine):
    calls = []
    fake_ai(Recorder(calls))
    client.register("ana@example.com")
    with owner_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO ai_usage_events (organization_id, feature, provider, model, complexity, status, cost_usd) "
                "VALUES (:o, 'assistant', 'gemini', 'gemini-2.5-flash-lite', 'simple', 'ok', 0.5)"
            ),
            {"o": org_id(client)},
        )
    a = ask(client, "¿Cuánto vendí?")
    assert calls == [] and a["meta"]["ai_skipped"] == "budget" and a["parts"]  # respuesta determinista igual
    assert events(owner_engine)[-1]["status"] == "skipped_budget"


def test_global_budget_blocks_every_organization(client, fake_ai, monkeypatch):
    calls = []
    fake_ai(Recorder(calls))
    monkeypatch.setattr(get_settings(), "ai_global_monthly_budget_usd", 0.0)
    client.register("ana@example.com")
    assert ask(client, "hola")["meta"]["ai_skipped"] == "global_budget" and calls == []


def test_per_minute_throttle_per_organization(client, fake_ai, monkeypatch):
    calls = []
    fake_ai(Recorder(calls))
    monkeypatch.setattr(get_settings(), "ai_org_calls_per_minute", 2)
    client.register("ana@example.com")
    for q in ("uno", "dos", "tres"):
        last = ask(client, q)
    assert len(calls) == 2 and last["meta"]["ai_skipped"] == "throttled"


def test_quota_exhaustion_pauses_the_provider_without_switching(client, fake_ai, owner_engine):
    fake_ai(Recorder([], fail="ai.rate_limited"))
    client.register("ana@example.com")
    a = ask(client, "uno")
    assert a["meta"]["provider_error"] == "ai.rate_limited" and a["parts"]
    calls = []
    fake_ai(Recorder(calls))  # aunque el proveedor ya respondiera, sigue en pausa: no se insiste
    b = ask(client, "dos")
    assert calls == [] and b["meta"]["ai_skipped"] == "cooldown"
    assert [r["status"] for r in events(owner_engine)] == ["error", "skipped_cooldown"]
    st = client.get("/api/system/status").json()["ai_costs"]
    assert st["cooldowns"][0]["provider"] == "gemini"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE ai_provider_cooldowns SET until = now() - interval '1 second'"))
    ask(client, "tres")
    assert len(calls) == 1


def test_agent_summary_falls_back_to_the_template_when_skipped(client, fake_ai, monkeypatch):
    calls = []
    fake_ai(Recorder(calls))
    monkeypatch.setattr(get_settings(), "ai_global_monthly_budget_usd", 0.0)
    client.register("ana@example.com")
    ds = import_dataset(client, content=CSV, roles={"Concepto": "category"})
    activate(client, "financial-analyst")
    e = client.get(f"/api/agents/executions/{run(client, 'financial-analyst', ds['id']).json()['id']}").json()
    assert calls == [] and e["output"]["summary"]["simulated"] is True and e["status"] == "completed"


def test_keys_are_never_exposed(client, fake_ai):
    fake_ai(Recorder([]))
    client.register("ana@example.com")
    body = client.get("/api/system/status").text
    assert "test-key-not-real" not in body
    assert client.get("/api/system/status").json()["ai_costs"]["providers"]["gemini"] is True


def test_new_plan_limits(client, premium):
    client.register("ana@example.com")
    s = client.get("/api/organizations/current/subscription").json()
    assert (s["plan"]["max_monthly_executions"], s["plan"]["max_members"]) == (50, 3)
    assert {k: v["limit"] for k, v in s["tools"].items()} == {"assistant": 50, "imports": 10, "exports": 15}
    assert s["plan"]["features"]["max_automations"] == 2
    premium(client)
    s = client.get("/api/organizations/current/subscription").json()
    assert (s["plan"]["max_monthly_executions"], s["plan"]["max_members"]) == (1000, 15)
    assert {k: v["limit"] for k, v in s["tools"].items()} == {"assistant": 1000, "imports": 200, "exports": 300}
    assert s["plan"]["features"]["max_automations"] == 15
