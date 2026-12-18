"""REQUIEM Spreadsheet — fase 4: Fórmulas → Evaluar fórmula, como el cuadro de Excel.

Cada paso subraya lo que se calcula a continuación; el siguiente ya lo lleva sustituido. Las referencias de una celda
se cambian por su valor (vacía = 0), los rangos se quedan hasta que los usa su función y SI solo muestra la rama que
se usa. Se puede «entrar» en una celda con fórmula.
"""

from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_formulas import add_sheet


def evaluate(client, wb, sheet, r, c, status=200):
    res = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/evaluate?r={r}&c={c}")
    assert res.status_code == status, res.text
    return res.json()


def walk(got):
    """Cada paso como Excel lo muestra: el texto con lo subrayado entre corchetes, y su valor."""
    return [
        (x["text"][: x["start"]] + "[" + x["text"][x["start"] : x["end"]] + "]" + x["text"][x["end"] :], x["value"])
        for x in got["steps"]
    ]


def test_steps_like_excel(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(
            s1,
            (0, 0, "2"),
            (1, 0, "3"),
            (2, 0, "4"),
            (0, 1, "=A1+A2*(A3-1)"),
            (1, 1, '=SI(A1>5;"alto";A2&" bajo")'),
            (2, 1, "=SUMA(A1:A3)/C9"),
            (3, 1, '=SUMAR.SI(A1:A3;">2";A1:A3)+FILA(A3)'),
            (4, 1, "=-A1^2+5%"),
            (5, 1, "=SI.ERROR(1/0;C9)"),
        ),
    )
    got = evaluate(client, wb, s1, 0, 1)
    assert got["formula"] == "=A1+A2*(A3-1)" and got["result"] == "11" and got["kind"] == "number"
    assert walk(got) == [
        ("=[A1]+A2*(A3-1)", "2"),
        ("=2+[A2]*(A3-1)", "3"),
        ("=2+3*([A3]-1)", "4"),
        ("=2+3*[(4-1)]", "3"),
        ("=2+[3*3]", "9"),
        ("=[2+9]", "11"),
    ]
    assert not got["truncated"] and not got["random"] and not got["invalid"]
    # SI: la condición y solo la rama que se usa
    assert walk(evaluate(client, wb, s1, 1, 1)) == [
        ('=SI([A1]>5;"alto";A2&" bajo")', "2"),
        ('=SI([2>5];"alto";A2&" bajo")', "FALSO"),
        ('=SI(FALSO;"alto";[A2]&" bajo")', "3"),
        ('=SI(FALSO;"alto";[3&" bajo"])', '"3 bajo"'),
        ('=[SI(FALSO;"alto";"3 bajo")]', '"3 bajo"'),
    ]
    # Los rangos se quedan; una celda vacía muestra 0 y el error sale en su paso
    got = evaluate(client, wb, s1, 2, 1)
    assert walk(got) == [("=[SUMA(A1:A3)]/C9", "9"), ("=9/[C9]", "0"), ("=[9/0]", "#DIV/0!")]
    assert got["steps"][1]["kind"] == "blank" and got["result"] == "#DIV/0!" and got["kind"] == "error"
    # Lo que la función lee como referencia se queda escrito (el rango de SUMAR.SI, la celda de FILA)
    assert walk(evaluate(client, wb, s1, 3, 1)) == [
        ('=[SUMAR.SI(A1:A3;">2";A1:A3)]+FILA(A3)', "7"),
        ("=7+[FILA(A3)]", "3"),
        ("=[7+3]", "10"),
    ]
    # −A1 y 5% literal: la negación sí se calcula, 5% no
    assert walk(evaluate(client, wb, s1, 4, 1)) == [
        ("=-[A1]^2+5%", "2"),
        ("=[-2]^2+5%", "-2"),
        ("=[-2^2]+5%", "4"),  # la negación va antes que la potencia, como en Excel
        ("=[4+5%]", "4.05"),
    ]
    assert walk(evaluate(client, wb, s1, 5, 1)) == [
        ("=SI.ERROR([1/0];C9)", "#DIV/0!"),
        ("=SI.ERROR(#DIV/0!;[C9])", "0"),
        ("=[SI.ERROR(#DIV/0!;0)]", "0"),
    ]


def test_step_in_names_tables_and_other_sheets(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(
        client,
        wb,
        put(s1, (0, 0, "5"), (1, 0, "=A1*2"), (2, 0, "=A2+'Hoja 2'!B2+A2+Tasa")),
        put(s2, (1, 1, "=1+1")),
    )
    apply(client, wb, {"type": "name_put", "name": "Tasa", "formula": "='Hoja 1'!$A$1"})
    got = evaluate(client, wb, s1, 2, 0)
    assert walk(got) == [
        ("=[A2]+'Hoja 2'!B2+A2+Tasa", "10"),
        ("=10+['Hoja 2'!B2]+A2+Tasa", "2"),
        ("=[10+2]+A2+Tasa", "12"),
        ("=12+[A2]+Tasa", "10"),
        ("=[12+10]+Tasa", "22"),
        ("=22+[Tasa]", "5"),
        ("=[22+5]", "27"),
    ]
    cells = [x["cell"] for x in got["steps"]]
    # Se puede entrar en A2 y en 'Hoja 2'!B2 (tienen fórmula), solo la primera vez; no en A1 (Tasa) que es un número
    assert cells[0] == {"sheet": s1, "name": "Hoja 1", "r": 1, "c": 0}
    assert cells[1] == {"sheet": s2, "name": "Hoja 2", "r": 1, "c": 1}
    assert cells[3] is None and cells[5] is None
    inner = evaluate(client, wb, s1, 1, 0)
    assert walk(inner) == [("=[A1]*2", "5"), ("=[5*2]", "10")]


def test_decimal_comma_random_invalid_and_errors(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    assert client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"decimal": ","}}).status_code == 200
    apply(client, wb, put(s1, (0, 0, "1,5"), (0, 1, "=A1*2,5"), (1, 1, "=ALEATORIO()*0"), (2, 1, "=1+"), (3, 1, "7")))
    got = evaluate(client, wb, s1, 0, 1)
    assert walk(got) == [("=[A1]*2,5", "1,5"), ("=[1,5*2,5]", "3,75")] and got["result"] == "3,75"
    assert evaluate(client, wb, s1, 1, 1)["random"] is True
    bad = evaluate(client, wb, s1, 2, 1)
    assert bad["invalid"] and bad["steps"] == [] and bad["result"] == "#ERROR!"
    no = evaluate(client, wb, s1, 3, 1, status=422)
    assert no["error"]["code"] == "sheet.evaluate_not_formula"
    assert evaluate(client, wb, s1, 9, 9, status=422)["error"]["code"] == "sheet.evaluate_not_formula"


def test_evaluate_is_read_only_and_tenant_isolated(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "=1+2")))
    before = client.get(f"/api/workbooks/{wb['id']}").json()["revision"]
    assert evaluate(client, wb, s1, 0, 0)["result"] == "3"
    assert client.get(f"/api/workbooks/{wb['id']}").json()["revision"] == before
    other = make_client()
    other.register("eva@example.com", org="Otra")
    res = other.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/evaluate?r=0&c=0")
    assert res.status_code == 404


def test_choose_nested_parentheses_and_long_formulas(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    long = "=" + "+".join(["A1"] * 300)
    apply(client, wb, put(s1, (0, 0, "1"), (0, 1, '=ELEGIR(A1+1;"a";"b";"c")'), (1, 1, "=((A1))*-(1-3)"), (2, 1, long)))
    assert walk(evaluate(client, wb, s1, 0, 1)) == [
        ('=ELEGIR([A1]+1;"a";"b";"c")', "1"),
        ('=ELEGIR([1+1];"a";"b";"c")', "2"),
        ('=[ELEGIR(2;"a";"b";"c")]', '"b"'),
    ]
    assert walk(evaluate(client, wb, s1, 1, 1)) == [
        ("=[((A1))]*-(1-3)", "1"),  # los paréntesis se van con lo que encierran
        ("=1*-[(1-3)]", "-2"),
        ("=1*[-(-2)]", "2"),
        ("=[1*2]", "2"),
    ]
    got = evaluate(client, wb, s1, 2, 1)
    assert got["truncated"] and len(got["steps"]) == 500 and got["result"] == "300"
