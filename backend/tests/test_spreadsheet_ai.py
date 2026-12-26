"""IA en la hoja (Fase 6): preguntas, fórmulas, análisis, limpieza, informes, explicaciones y autorización."""

import json
import uuid

import pytest

from app.agents.providers import ProviderError, ProviderResult
from app.sheets.ai import guard
from tests.test_spreadsheet import apply, cells, new_book, org_id, put

SALES = [
    ["Fecha", "Zona", "Producto", "Venta", "Costo"],
    ["05/01/2026", "Norte", "Café", "100", "60"],
    ["20/01/2026", "Sur", "Té", "50", "20"],
    ["03/02/2026", "Norte", "Té", "80", "30"],
    ["15/02/2026", "Sur", "Café", "120", "70"],
    ["01/03/2026", "Centro", "Café", "150", "90"],
    ["10/03/2026", "Norte", "Té", "70", "35"],
]


def table(s, rows, r0=0, c0=0):
    return put(s, *((r0 + i, c0 + j, v) for i, row in enumerate(rows) for j, v in enumerate(row) if v != ""))


def ask(client, wb, s, text="", task="ask", at=(1, 3), status=201, **kw):
    body = {"task": task, "sheet": s, "r": at[0], "c": at[1], "text": text, **kw}
    res = client.send("POST", f"/api/workbooks/{wb['id']}/ai", json=body)
    assert res.status_code == status, res.text
    return res.json()


def accept(client, wb, run, items=None, status=200):
    res = client.send("POST", f"/api/workbooks/{wb['id']}/ai/{run['id']}/apply", json={"items": items})
    assert res.status_code == status, res.text
    return res.json()


def code(res):
    return res["error"]["code"]


def said(run):
    return " ".join(p["text"] for p in run["result"]["answer"])


@pytest.fixture
def book(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(client, wb, table(s, SALES))
    return wb, s


class Fake:
    """Un modelo falso: contesta lo que se le diga y guarda lo que recibió."""

    name = "gemini"
    simulated = False

    def __init__(self, *answers):
        self.answers = list(answers)
        self.seen: list[str] = []
        self.model = "fake"
        self.tier = "basic"

    def complete(self, *, system, messages):
        self.seen.append(messages[-1]["content"])
        got = self.answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return ProviderResult(
            text=got, provider="gemini", model="fake", simulated=False, input_tokens=9, output_tokens=9
        )


def use(fake_ai, *answers):
    fake = Fake(*answers)
    fake_ai(lambda model, tier: fake)
    return fake


# --------------------------------------------------------------------------- preguntas y fórmulas con reglas


@pytest.mark.parametrize(
    ("question", "formula", "value"),
    [
        ("¿Cuánto es la suma de Venta?", "=SUMA($D$2:$D$7)", "570"),
        (
            "promedio de las ventas de la zona norte",
            '=PROMEDIO.SI.CONJUNTO($D$2:$D$7,$B$2:$B$7,"Norte")',
            "83.33",
        ),
        ("cuántas ventas hay mayores a 90", '=CONTAR.SI.CONJUNTO($D$2:$D$7,">90")', "3"),
        ("suma de ventas entre 70 y 100", '=SUMAR.SI.CONJUNTO($D$2:$D$7,$D$2:$D$7,">=70",$D$2:$D$7,"<=100")', "250"),
        ("venta máxima de café", '=MAX.SI.CONJUNTO($D$2:$D$7,$C$2:$C$7,"Café")', "150"),
        ("¿Cuánto vendió Norte en febrero?", None, "80"),
        ("total de costo en 2026", None, "305"),
        ("¿cuántos registros hay de Sur?", '=CONTAR.SI.CONJUNTO($B$2:$B$7,"Sur")', "2"),
        ("mediana de la columna D", "=MEDIANA($D$2:$D$7)", "90"),
    ],
)
def test_questions_become_formulas_the_engine_calculates(client, book, question, formula, value):
    wb, s = book
    run = ask(client, wb, s, question)
    got = run["result"]["formula"]
    assert got["value"] == value and not got["error"], got
    if formula:
        assert got["text"] == formula
    assert run["result"]["engine"]["model"] is None  # sin modelo: lo contestaron las reglas


def test_question_in_english_and_with_a_decimal_comma(client, book):
    wb, s = book
    run = ask(client, wb, s, "average of Venta where Zona is Sur", language="en")
    assert run["result"]["formula"]["text"] == '=AVERAGEIFS($D$2:$D$7,$B$2:$B$7,"Sur")'
    assert "The average of «Venta» where «Zona» is «Sur»: 85.00." in said(run)
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"decimal": ","}})
    run = ask(client, wb, s, "suma de venta mayor a 99,5")
    assert run["result"]["formula"]["text"] == '=SUMAR.SI.CONJUNTO($D$2:$D$7;$D$2:$D$7;">99,5")'
    assert run["result"]["formula"]["value"] == "370"


def test_groups_answer_who_has_the_most(client, book):
    wb, s = book
    run = ask(client, wb, s, "¿Qué zona vendió más?")
    assert "«Norte»: 250" in said(run) and run["status"] == "answered"
    assert run["result"]["groups"] == [
        {"label": "Norte", "value": "250"},
        {"label": "Sur", "value": "170"},
        {"label": "Centro", "value": "150"},
    ]
    assert "«Centro»: 150" in said(ask(client, wb, s, "¿qué zona tiene menos venta?"))
    months = ask(client, wb, s, "ventas por mes")["result"]["groups"]
    assert [x["value"] for x in months] == ["150", "200", "220"]
    assert ask(client, wb, s, "costo promedio por producto")["result"]["groups"][0] == {
        "label": "Café",
        "value": "73.33",
    }


def test_conditions_are_never_mistaken_for_column_math(client, book):
    wb, s = book
    run = ask(client, wb, s, "suma de la venta si el costo es mayor a 50")
    if run["result"].get("understood") is not False:
        assert run["result"]["formula"]["value"] == "370"
    run = ask(client, wb, s, "suma de venta donde costo mayor a 50")
    assert run["result"]["formula"]["text"] == '=SUMAR.SI.CONJUNTO($D$2:$D$7,$E$2:$E$7,">50")'
    assert run["result"]["formula"]["value"] == "370"
    for question in (
        "venta menos costo menos 5",
        "venta menos costo si es de febrero",
        "¿qué zonas tienen más de 90 de venta?",
    ):
        out = ask(client, wb, s, question)["result"]
        assert out.get("understood") is False, (question, out)
    assert "«Norte»: 250" in said(ask(client, wb, s, "zona con más venta"))
    counted = said(ask(client, wb, s, "¿cuántas zonas hay?"))
    assert "«Zona»: 3." in counted and "6 registros" in counted


def test_distinct_values_are_counted_by_the_engine(client, book):
    wb, s = book
    assert "«Producto»: 2." in said(ask(client, wb, s, "¿cuántos productos distintos hay?"))
    assert "«Zona» donde «Producto» es «Café»: 3." in said(ask(client, wb, s, "zonas distintas de café"))


def test_what_is_not_understood_is_said_and_never_guessed(client, book):
    wb, s = book
    for question in (
        "¿Cuánto gastamos en publicidad?",
        "suma de ventas de Mérida",
        "hola",
        "suma",
        "ventas de 2026 con descuento",
    ):
        run = ask(client, wb, s, question)
        assert run["result"].get("understood") is False, (question, run["result"])
        assert "formula" not in run["result"] and run["result"]["ideas"]
    assert code(ask(client, wb, s, "  ", status=422)) == "sheet.ai_empty"


def test_a_formula_is_written_only_when_someone_accepts_it(client, book):
    wb, s = book
    run = ask(client, wb, s, "suma de venta", at=(9, 6))
    assert run["result"]["formula"]["at"] == "G10" and (9, 6) not in cells(client, wb, s)
    res = accept(client, wb, run)
    assert res["cells"][0]["i"] == "=SUMA($D$2:$D$7)" and res["cells"][0]["v"]["v"] == 570
    assert code(accept(client, wb, run, status=409)) == "sheet.ai_done"
    log = client.get(f"/api/workbooks/{wb['id']}/history").json()[0]
    assert log["kind"] == "ai"
    # Con la celda activa ocupada se propone la primera libre a la derecha, sin tocar los datos.
    assert ask(client, wb, s, "suma de venta", at=(1, 3))["result"]["formula"]["at"] == "G1"


def test_a_stale_proposal_is_refused(client, book):
    wb, s = book
    run = ask(client, wb, s, "suma de venta")
    apply(client, wb, put(s, (1, 3, "999")))
    assert code(accept(client, wb, run, status=409)) == "sheet.ai_stale"
    assert client.get(f"/api/workbooks/{wb['id']}/ai").json()[0]["status"] == "expired"


@pytest.mark.parametrize(
    ("request_", "first", "values"),
    [
        ("resta el costo a la venta", "=D2-E2", [40, 30, 50, 50, 60, 35]),
        ("venta menos costo", "=D2-E2", [40, 30, 50, 50, 60, 35]),
        ("aumenta la venta 10%", "=D2*(1+10%)", [110, 55, 88, 132, 165, 77]),
        ("porcentaje del total de venta", "=D2/SUMA($D$2:$D$7)", None),
    ],
)
def test_row_by_row_calculations_fill_a_free_column(client, book, request_, first, values):
    wb, s = book
    run = ask(client, wb, s, request_, task="formula")
    assert run["result"]["formula"]["text"] == first
    assert run["result"]["formula"]["at"] == "F2:F7" and run["result"]["formula"]["fill"] == 6
    accept(client, wb, run)
    got = cells(client, wb, s)
    assert got[(0, 5)]["v"]["t"] == "s"
    column = [got[(r, 5)]["v"]["v"] for r in range(1, 7)]
    if values:
        assert column == pytest.approx(values)
    else:
        assert sum(column) == pytest.approx(1)


# --------------------------------------------------------------------------- con un modelo


def test_the_model_writes_the_formula_and_the_engine_checks_it(client, book, fake_ai):
    wb, s = book
    good = json.dumps({"formula": "=SUMA(D2:D7)-SUMA(E2:E7)", "explanation": "Resta los costos. La utilidad es 9999."})
    fake = use(fake_ai, good)
    run = ask(client, wb, s, "¿qué utilidad bruta me queda?")
    out = run["result"]
    assert out["formula"]["value"] == "265" and out["engine"]["model"] == "fake"
    assert "9999" not in said(run) and "Resta los costos." in said(run) and out["dropped"] == 1
    # El modelo recibe nombres y rangos de columnas, nunca lo que dicen las celdas.
    assert "Zona" in fake.seen[0] and "Norte" not in fake.seen[0] and "150" not in fake.seen[0]


@pytest.mark.parametrize(
    "bad",
    [
        '{"formula": "=INVENTADA(D2:D7)", "explanation": "x"}',
        '{"formula": "=SUMA(Otra!A1)", "explanation": "x"}',
        '{"formula": "=SUMA(", "explanation": "x"}',
        '{"formula": "=NOEXISTE*2", "explanation": "x"}',
        "no sé",
    ],
)
def test_a_bad_formula_from_the_model_never_reaches_the_person(client, book, fake_ai, bad):
    wb, s = book
    use(fake_ai, bad)
    run = ask(client, wb, s, "¿qué utilidad bruta me queda?", task="formula")
    assert run["result"]["understood"] is False and run["status"] == "answered"


def test_model_errors_fall_back_to_the_rules(client, book, fake_ai):
    wb, s = book
    use(fake_ai, ProviderError("ai.unreachable", "sin red"))
    run = ask(client, wb, s, task="analyze")
    assert run["result"]["findings"] and run["result"]["answer"] == []
    assert run["result"]["engine"] == {"model": None, "reason": "ai.unreachable", "cached": False}


def test_numbers_that_are_not_in_the_facts_are_dropped():
    facts = {"rows": 12, "highlights": ["«Venta» suma 1,234.50; subió 12.5%"], "share": 0.4567}
    keep = [
        "Vendiste 1,234.50.",
        "Son 1.234,5 en total.",
        "Hay 12 filas y subió 12.5%.",
        "Es 45.7 %.",
        "Sin cifras.",
        "Fueron 1235.",
    ]
    for text in keep:
        assert guard.keep_supported(text, facts) == (text, 0), text
    for text in ("Vendiste 1,300.", "Subió 14%.", "Crecerá 20 veces.", "Son 12,345."):
        assert guard.keep_supported(text, facts) == ("", 1), text
    assert guard.keep_supported("Hay 12 filas. Ganarás 900. Bien.", facts) == ("Hay 12 filas. Bien.", 1)


# --------------------------------------------------------------------------- analizar, limpiar, informe y explicar


def test_analysis_finds_trend_leader_outlier_relation_and_quality(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    rows = [["Fecha", "Zona", "Venta", "Costo"]]
    for i in range(12):
        rows.append(
            [f"{i + 1:02d}/{1 + i // 6:02d}/2026", "Norte" if i % 3 else "Sur", str(100 + i * 10), str(50 + i * 5)]
        )
    rows.append(["15/02/2026", "Norte", "9000", "4500"])
    rows.append(["15/02/2026", "Norte", "", "=1/0"])
    apply(client, wb, table(s, rows))
    out = ask(client, wb, s, task="analyze")["result"]
    kinds = {f["kind"] for f in out["findings"]}
    assert {"summary", "trend", "top", "outlier", "relation", "quality"} <= kinds
    text = " ".join(f["text"] for f in out["findings"])
    assert "C14" in text and "Hay fórmulas con error en «Costo» (1)." in text and "«Venta» (1)" in text
    assert next(f for f in out["findings"] if f["kind"] == "outlier")["range"] == [13, 2, 13, 2]
    assert out["source"] == "'Hoja 1'!A1:D15" and out["engine"]["reason"] == "ai_disabled"


def test_cleaning_applies_only_the_chosen_fixes(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    rows = [
        ["Zona", "Venta"],
        ["Norte", "1"],
        ["norte", "2"],
        ["NORTE ", "3"],
        ["Sur", "'4"],
        ["Norte", "1"],
        ["A-1", "5"],
        ["a1", "6"],
    ]
    apply(client, wb, table(s, rows))
    run = ask(client, wb, s, task="clean", at=(1, 0))
    items = {i["id"]: i for i in run["result"]["items"]}
    assert set(items) == {"trim", "numbers", "merge-A", "duplicates"} and items["merge-A"]["count"] == 2
    assert {"before": "norte", "after": "Norte"} in items["merge-A"]["samples"] and "ops" not in items["trim"]
    assert run["result"]["can_share"] is False  # sin modelo no se ofrece compartir valores
    assert code(accept(client, wb, run, items=["nada"], status=422)) == "sheet.ai_nothing"
    accept(client, wb, run, items=["merge-A", "numbers"])
    got = cells(client, wb, s)
    assert [got[(r, 0)]["v"]["v"] for r in range(1, 8)] == ["Norte", "Norte", "Norte", "Sur", "Norte", "A-1", "a1"]
    assert got[(4, 1)]["v"] == {"t": "n", "v": 4} and (5, 0) in got  # las repetidas no se tocaron
    log = client.get(f"/api/workbooks/{wb['id']}/ai").json()[0]
    assert log["status"] == "applied" and len(log["items"]) == 2 and log["can_undo"]


def test_the_model_only_sees_values_with_permission_and_cannot_invent_them(client, fake_ai):
    client.register("ana@example.com")
    wb, s = new_book(client)
    rows = [["Ciudad", "Venta"], ["Ciudad de México", "1"], ["CDMX", "2"], ["CDMX", "4"], ["León", "3"], ["León", "3"]]
    apply(client, wb, table(s, rows))
    fake = use(
        fake_ai, '[{"to": "CDMX", "from": ["Ciudad de México", "Guadalajara"]}, {"to": "París", "from": ["León"]}]'
    )
    run = ask(client, wb, s, task="clean", at=(1, 0))
    assert fake.seen == [] and run["result"]["can_share"] is True
    run = ask(client, wb, s, task="clean", at=(1, 0), share_values=True)
    item = next(i for i in run["result"]["items"] if i["source"] == "ai")
    assert item["samples"] == [{"before": "Ciudad de México", "after": "CDMX"}] and "Guadalajara" not in fake.seen[0]
    accept(client, wb, run, items=[item["id"]])
    assert cells(client, wb, s)[(1, 0)]["v"]["v"] == "CDMX" and cells(client, wb, s)[(4, 0)]["v"]["v"] == "León"


def test_the_report_is_a_new_sheet_of_live_formulas(client, book):
    wb, s = book
    run = ask(client, wb, s, task="report")
    assert run["result"]["report"]["sheet"] == "Informe" and len(run["result"]["report"]["sections"]) == 4
    res = accept(client, wb, run)
    new = res["new_sheet"]
    sheet = next(x for x in res["sheets"] if x["id"] == new)
    assert sheet["name"] == "Informe" and [o["chart"] for o in sheet["objects"]] == ["column", "line"]
    got = cells(client, wb, new)
    by_label = {x["v"]["v"]: got.get((r, 1)) for (r, c), x in got.items() if c == 0 and x["v"]}
    assert by_label["Total de Venta"]["v"]["v"] == 570 and by_label["Total de Venta"]["i"].startswith("=SUMA('Hoja 1'!")
    assert by_label["Norte"]["v"]["v"] == 250
    assert not [x for x in got.values() if x["v"] and x["v"]["t"] == "e"]
    monthly = [
        got[(r, 1)]["v"]["v"] for (r, c), x in sorted(got.items()) if c == 0 and (x["i"] or "").startswith("=FECHA(")
    ]
    assert monthly == [150, 200, 220]
    apply(client, wb, put(s, (1, 3, "1100")))  # el informe sigue a los datos
    assert (
        next(x for x in cells(client, wb, new).values() if x["i"] == by_label["Total de Venta"]["i"])["v"]["v"] == 1570
    )
    assert ask(client, wb, s, task="report")["result"]["report"]["sheet"] == "Informe 2"


def test_explaining_a_formula_an_error_and_a_value(client, book):
    wb, s = book
    apply(client, wb, put(s, (9, 0, "=SUMA(D2:D7)/2"), (9, 1, "=1/0")))
    text = said(ask(client, wb, s, task="explain", at=(9, 0)))
    assert "A10 contiene =SUMA(D2:D7)/2 y da 285." in text and "SUMA: Suma números." in text and "«Venta»" in text
    assert "→ 570" in text
    assert "#DIV/0!: Divide entre cero" in said(ask(client, wb, s, task="explain", at=(9, 1)))
    text = said(ask(client, wb, s, task="explain", at=(5, 3)))
    assert "D6 es «Venta»" in text and "lugar 1 de 6" in text and "arriba del promedio (95)" in text
    assert code(ask(client, wb, s, task="explain", at=(30, 3), status=422)) == "sheet.ai_empty_cell"


# --------------------------------------------------------------------------- permisos, límites y aislamiento


def test_undo_status_and_discard(client, book):
    wb, s = book
    run = ask(client, wb, s, "suma de venta")
    res = accept(client, wb, run)
    body = {"base_revision": res["revision"], "kind": "undo", "ops": res["inverse"]}
    assert client.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body).status_code == 200
    other = ask(client, wb, s, "suma de venta")
    assert client.send("POST", f"/api/workbooks/{wb['id']}/ai/{other['id']}/discard").status_code == 204
    log = client.get(f"/api/workbooks/{wb['id']}/ai").json()
    assert [x["status"] for x in log] == ["discarded", "undone"] and log[1]["applied_by"]
    assert code(accept(client, wb, other, status=409)) == "sheet.ai_done"


def test_an_observer_can_ask_but_not_apply_and_other_companies_see_nothing(client, book, make_client):
    wb, s = book
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    run = ask(viewer, wb, s, "suma de venta")
    assert viewer.send("POST", f"/api/workbooks/{wb['id']}/ai/{run['id']}/apply", json={}).status_code == 403
    other = make_client()
    other.register("otra@example.com")
    assert other.get(f"/api/workbooks/{wb['id']}/ai").status_code == 404
    assert other.send("POST", f"/api/workbooks/{wb['id']}/ai/{run['id']}/apply", json={}).status_code == 404
    mine, _ = new_book(other)
    assert other.send("POST", f"/api/workbooks/{mine['id']}/ai/{run['id']}/apply", json={}).status_code == 404
    assert client.send("POST", f"/api/workbooks/{wb['id']}/ai/{uuid.uuid4()}/apply", json={}).status_code == 404


def test_the_plan_limit_counts_and_is_checked_on_the_server(client, book, owner_engine):
    from sqlalchemy import text

    wb, s = book
    ask(client, wb, s, "suma de venta")
    with owner_engine.begin() as conn:
        old = conn.execute(text("SELECT features FROM plans WHERE code = 'free'")).scalar_one()
        conn.execute(
            text("UPDATE plans SET features = features || '{\"max_assistant_questions\": 1}' WHERE code = 'free'")
        )
    try:
        body = {"task": "ask", "sheet": s, "r": 1, "c": 3, "text": "suma de venta"}
        res = client.send("POST", f"/api/workbooks/{wb['id']}/ai", json=body)
        assert res.status_code in (402, 403, 409, 429) and code(res.json()) == "plan.limit_reached"
    finally:
        with owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE plans SET features = CAST(:f AS jsonb) WHERE code = 'free'"), {"f": json.dumps(old)}
            )
