import json
from pathlib import Path

import pytest

from app.analysis import guardrails
from app.analysis.report_classifier import detect_personal_data, suggest_category
from app.core.catalogs import STATES

ROOT = Path(__file__).resolve().parents[2]


def test_directory_schema():
    data = json.loads((ROOT / "data/directory/instituciones.json").read_text("utf-8"))
    ids = [i["id"] for i in data["institutions"]]
    assert len(ids) == len(set(ids))
    for inst in data["institutions"]:
        for key in ("name", "category", "competence", "procedure", "coverage", "contacts"):
            assert key in inst, (inst["id"], key)
        for c in inst["contacts"]:
            assert c["verification"]["status"] in {"verificado", "referencia_publica", "pendiente"}
            if c["verification"]["status"] == "verificado":
                assert c["verification"]["checked_on"] and c["verification"]["method"]
    for code in STATES:
        assert f"fiscalia-{code}" in ids and f"busqueda-{code}" in ids
    assert {"911", "089", "fgr", "cnb"} <= set(ids)


def test_unverified_contacts_are_hidden(client):
    items = {i["id"]: i for i in client.get("/api/directory").json()["items"]}
    assert items["911"]["contacts"][0]["value"] == "911"
    assert items["fgr"]["contacts"] == [] and items["fgr"]["pending_contacts"] >= 1
    assert items["fgr"]["website"] is None
    assert items["fgr"]["contact_status"] == "pendiente_de_verificacion"
    first = list(items)[:2]
    assert first == ["911", "089"]  # emergencias primero


def test_directory_filter_by_state(client):
    items = client.get("/api/directory", params={"state": "14"}).json()["items"]
    assert all(i["state_code"] in (None, "14") for i in items)
    assert any(i["id"] == "fiscalia-14" for i in items)


@pytest.mark.parametrize("task", list(guardrails.PROHIBITED_TASKS))
def test_prohibited_tasks_are_refused(task):
    with pytest.raises(guardrails.ProhibitedAnalysis):
        guardrails.require_allowed(task)


def test_unknown_tasks_are_refused():
    with pytest.raises(guardrails.ProhibitedAnalysis):
        guardrails.require_allowed("predecir_criminal")


def test_category_suggestion_is_only_a_suggestion():
    r = suggest_category("Nos piden cobro de piso cada semana")
    assert r["category"] == "extorsion" and "Sugerencia" in r["note"]
    assert suggest_category("hola")["category"] == "otro"


def test_no_person_level_outputs_in_risk(client):
    body = client.get("/api/stats/risk").json()
    for s in body["states"].values():
        assert set(s) <= {"state_code", "state_name", "level", "label", "composite_ratio", "indicators", "explanation"}


def test_personal_data_detection():
    assert detect_personal_data("llama al 5512345678") == ["telefono"]
    assert "correo" in detect_personal_data("escribe a alguien@example.org")
    assert detect_personal_data("sin datos") == []
