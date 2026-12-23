"""Gemini como cerebro principal: gratis, con sus límites contados con franqueza."""

import json

from conftest import use

from booths.core.providers import simple_schema
from booths.tools import builtin

MINUTE = 'quotaId: "GenerateRequestsPerMinutePerProjectPerModel-FreeTier" "retryDelay": "0.01s"'
DAY = 'quotaId: "GenerateRequestsPerDayPerProjectPerModel-FreeTier" "retryDelay": "0.01s"'


def test_gemini_goes_first_and_is_free(chat, client, core, model, claude, gemini):
    model.queue = [[use("calculate", expression="2+2")], "Cuatro."]
    run = chat.send("suma")
    assert (run["provider"], run["model"], run["cost"]) == ("gemini", "gemini-3.5-flash-lite", 0)
    assert run["message"]["text"] == "Cuatro."
    assert model.requests[1]["messages"][-2]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "firma"
    assert client.get("/api/status").json()["provider"] == "gemini"
    assert model.requests[0]["reasoning_effort"] == "medium"


def test_free_even_with_zero_budget_but_paid_counts(chat, core, model, gemini):
    core.settings.update({"daily_budget": 0})
    model.queue = ["Hola."]
    assert chat.send("Hola")["provider"] == "gemini"
    core.settings.update({"gemini_paid": True})
    assert chat.send("Hola otra vez")["provider"] == "limitado" and len(model.requests) == 1
    core.settings.update({"daily_budget": 1})
    model.queue = ["Hola."]
    assert chat.send("Y otra")["cost"] > 0


def test_minute_limit_waits_even_mid_task(chat, model, gemini):
    model.queue = [[use("project_list")], (429, MINUTE), "Ninguno."]
    run = chat.send("Mis proyectos")
    assert run["status"] == "terminada" and run["message"]["text"] == "Ninguno." and len(model.requests) == 3


def test_daily_limit_is_told_and_not_hammered(chat, model, gemini):
    model.queue = [(429, DAY)]
    run = chat.send("Hola")
    assert run["provider"] == "limitado" and "cuota diaria" in run["message"]["meta"]["notices"][0]
    assert len(model.requests) == 1


def test_bad_key_and_missing_model(chat, model, gemini):
    model.queue = [(400, "Please pass a valid API key"), (404, "not available to new users")]
    assert "clave de Gemini no es válida" in chat.send("Hola")["message"]["meta"]["notices"][0]
    assert "Elige otro" in chat.send("Hola otra vez")["message"]["meta"]["notices"][0]


def test_old_order_gets_gemini_when_key_is_saved(client, core):
    core.settings.update({"provider_order": ["compatible", "anthropic"]})
    client.put("/api/secrets/gemini_api_key", json={"value": "clave-de-prueba"})
    assert core.settings.current.provider_order == ["gemini", "compatible", "anthropic"]


def test_schemas_are_simple_and_complete(chat, model, gemini):
    model.queue = ["Hola."]
    chat.send("Hola")
    tools = [t["function"] for t in model.requests[0]["tools"]]
    text = json.dumps(tools)
    assert len(tools) > 30
    assert not any(f'"{k}"' in text for k in ("$ref", "$defs", "anyOf", "additionalProperties", "exclusiveMinimum"))

    def typed(s):
        assert "type" in s or "enum" in s, s
        for v in [*s.get("properties", {}).values(), *([s["items"]] if "items" in s else [])]:
            typed(v)

    for name, cls in vars(builtin).items():
        if isinstance(cls, type) and name.endswith("Args"):
            full = cls.model_json_schema()
            short = simple_schema(full)
            assert set(short.get("properties", {})) == set(full.get("properties", {}))
            typed(short)
