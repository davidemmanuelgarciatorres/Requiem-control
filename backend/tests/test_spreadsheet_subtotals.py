"""REQUIEM Spreadsheet — fase 4: Datos → Subtotal, como Excel.

En cada cambio de una columna se inserta una fila con SUBTOTAL para las columnas elegidas, un total general y el
esquema (detalle 2, subtotales 1, total general 0). Reemplazar quita los anteriores; sin reemplazar se anidan.
"""

from app.sheets import subtotals as sbt
from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_formulas import inputs, values
from tests.test_spreadsheet_outline import meta

DATA = [
    ("Región", "Mes", "Ventas"),
    ("Norte", "Ene", "10"),
    ("norte", "Feb", "20"),
    ("Sur", "Ene", "5"),
    ("Sur", "Feb", "7"),
    ("Este", "Ene", "1"),
]


def fill(client, wb, sheet, rows=DATA, top=0):
    apply(client, wb, put(sheet, *[(top + r, c, v) for r, row in enumerate(rows) for c, v in enumerate(row)]))


def subtotal(sheet, rng, by=0, fn=9, cols=(2,), **extra):
    return {"type": "subtotals", "sheet": sheet, "range": list(rng), "by": by, "fn": fn, "cols": list(cols), **extra}


def n(x):
    return {"t": "n", "v": x}


def s(x):
    return {"t": "s", "v": x}


def test_labels_groups_and_levels():
    assert sbt.label(9, "Norte", True) == "Total Norte" and sbt.label(9, "Norte", False) == "Norte Total"
    assert sbt.grand_label(1, True) == "Promedio general" and sbt.grand_label(3, False) == "Grand Count"
    assert sbt.is_subtotal("=subtotales(9;C2:C3)") and sbt.is_subtotal("= SUBTOTAL(9,C2:C3)")
    assert not sbt.is_subtotal("=SUMA(C2:C3)") and not sbt.is_subtotal("SUBTOTAL(") and not sbt.is_subtotal(None)
    rows = {1: s("Norte"), 2: s("NORTE"), 3: n(5), 4: n(5.0), 5: None, 6: None}
    assert [(g.a, g.b) for g in sbt.split(range(1, 7), rows)] == [(1, 2), (3, 4), (5, 6)]
    groups = sbt.split(range(1, 5), rows)
    assert sbt.layout(1, 4, groups, True, None) == ([2, 2, 1, 2, 2, 1], [3, 6])
    assert sbt.layout(1, 4, groups, False, None) == ([1, 2, 2, 1, 2, 2], [1, 4])
    assert sbt.segments(1, 8, {3, 6}) == [(1, 2), (4, 5), (7, 8)]


def test_subtotals_like_excel_undo_and_remove_all(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    fill(client, wb, s1)
    apply(client, wb, put(s1, (9, 0, "=SUMA(C2:C6)")))  # una fórmula debajo de la lista la sigue
    res = apply(client, wb, subtotal(s1, (0, 0, 5, 2)))
    assert res["info"]["subtotals"] == {"groups": 3, "range": [0, 0, 9, 2]}  # la lista con sus subtotales
    got = values(client, wb, s1, (0, 0, 13, 2))
    assert [got.get((r, 0)) for r in range(10)] == [
        s("Región"),
        s("Norte"),
        s("norte"),
        s("Total Norte"),
        s("Sur"),
        s("Sur"),
        s("Total Sur"),
        s("Este"),
        s("Total Este"),
        s("Total general"),
    ]
    assert [got.get((r, 2)) for r in (3, 6, 8, 9)] == [n(30), n(12), n(1), n(43)]
    assert inputs(client, wb, s1, (0, 0, 12, 2))[(3, 2)] == "=SUBTOTALES(9,C2:C3)"
    assert inputs(client, wb, s1, (0, 0, 12, 2))[(9, 2)] == "=SUBTOTALES(9,C2:C9)"
    # Como Excel: el rango crece con las filas insertadas dentro (no con la de justo después).
    assert inputs(client, wb, s1, (0, 0, 13, 2))[(13, 0)] == "=SUMA(C2:C8)"
    assert values(client, wb, s1, (13, 0, 13, 0))[(13, 0)] == n(85)
    m = meta(client, wb, s1)
    assert m["outline"]["rows"] == [[1, 2, 2], [3, 3, 1], [4, 5, 2], [6, 6, 1], [7, 7, 2], [8, 8, 1]]
    cell = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/cells?r0=3&c0=0&r1=3&c1=0").json()["cells"][0]
    assert cell["s"] == {"b": True}
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "subtotals"

    # Contraer en el nivel 2 deja ver solo los subtotales y el total general.
    apply(client, wb, {"type": "outline_show", "sheet": s1, "axis": "row", "level": 2})
    assert meta(client, wb, s1)["hidden_rows"] == [[1, 2], [4, 5], [7, 7]]

    # Deshacer deja la hoja como estaba.
    apply(client, wb, *res["inverse"], kind="undo")
    m = meta(client, wb, s1)
    assert m["outline"] == {} and inputs(client, wb, s1, (0, 0, 12, 2))[(9, 0)] == "=SUMA(C2:C6)"
    assert values(client, wb, s1, (0, 0, 6, 2))[(5, 0)] == s("Este")

    # Otra vez, con promedio y saltos de página; luego «Quitar todos».
    apply(client, wb, subtotal(s1, (0, 0, 5, 2), fn=1, page_breaks=True))
    m = meta(client, wb, s1)
    assert m["page_setup"]["row_breaks"] == [4, 7]
    assert values(client, wb, s1, (9, 0, 9, 2))[(9, 0)] == s("Promedio general")
    res = apply(client, wb, {"type": "subtotals_remove", "sheet": s1, "range": [0, 0, 9, 2]})
    assert res["info"]["subtotals"] == {"removed": 4, "range": [0, 0, 5, 2]}
    m = meta(client, wb, s1)
    assert m["outline"] == {} and m["page_setup"].get("row_breaks", []) == []
    assert [values(client, wb, s1, (0, 0, 6, 2)).get((r, 0)) for r in range(6)] == [s(x[0]) for x in DATA]
    r = apply(client, wb, {"type": "subtotals_remove", "sheet": s1, "range": [0, 0, 5, 2]}, status=422)
    assert r["error"]["code"] == "sheet.subtotal_none"


def test_replace_nested_summary_above_english_and_errors(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    fill(client, wb, s1)
    apply(client, wb, subtotal(s1, (0, 0, 5, 2)))
    # Reemplazar: los subtotales anteriores se van (no se acumulan).
    apply(client, wb, subtotal(s1, (0, 0, 9, 2), fn=4))
    got = values(client, wb, s1, (0, 0, 12, 2))
    assert [got.get((r, 0)) for r in (3, 9)] == [s("Máx. Norte"), s("Máx. general")] and got[(9, 2)] == n(20)
    assert got.get((10, 0)) is None

    # Sin reemplazar: se anidan dentro de los que hay (el detalle baja un nivel).
    apply(client, wb, subtotal(s1, (0, 0, 9, 2), by=1, fn=3, replace=False))
    got = values(client, wb, s1, (0, 0, 20, 2))
    labels = [got.get((r, 1)) or got.get((r, 0)) for r in range(16)]
    assert labels == [
        s("Mes"),
        s("Ene"),
        s("Cuenta Ene"),
        s("Feb"),
        s("Cuenta Feb"),
        s("Máx. Norte"),
        s("Ene"),
        s("Cuenta Ene"),
        s("Feb"),
        s("Cuenta Feb"),
        s("Máx. Sur"),
        s("Ene"),
        s("Cuenta Ene"),
        s("Máx. Este"),
        s("Máx. general"),
        s("Cuenta general"),
    ]
    assert got[(2, 2)] == n(1) and got[(15, 2)] == n(5)
    rows = meta(client, wb, s1)["outline"]["rows"]
    assert rows[:4] == [[1, 1, 3], [2, 2, 2], [3, 3, 3], [4, 4, 2]]

    # Resumen arriba, en un libro en inglés.
    wb2, s2 = new_book(client, "Sales")
    client.send("PATCH", f"/api/workbooks/{wb2['id']}", json={"settings": {"locale": "en-US"}})
    fill(client, wb2, s2)
    apply(client, wb2, subtotal(s2, (0, 0, 5, 2), below=False))
    got = values(client, wb2, s2, (0, 0, 10, 2))
    assert [got.get((r, 0)) for r in range(5)] == [
        s("Región"),
        s("Grand Total"),
        s("Norte Total"),
        s("Norte"),
        s("norte"),
    ]
    assert got[(1, 2)] == n(43) and got[(2, 2)] == n(30)
    m = meta(client, wb2, s2)
    assert m["outline"]["below"] is False and m["outline"]["rows"][:3] == [[2, 2, 1], [3, 4, 2], [5, 5, 1]]

    # Errores: columnas fuera de la lista, una tabla, una lista sin datos.
    r = apply(client, wb, subtotal(s1, (0, 0, 5, 2), cols=(7,)), status=422)
    assert r["error"]["code"] == "sheet.subtotal_column"
    r = apply(client, wb, subtotal(s1, (30, 0, 30, 2)), status=422)
    assert r["error"]["code"] == "sheet.subtotal_range"
    fill(client, wb, s1, top=40)
    apply(client, wb, {"type": "table_add", "sheet": s1, "range": [40, 0, 45, 2], "header": True})
    r = apply(client, wb, subtotal(s1, (40, 0, 45, 2)), status=422)
    assert r["error"]["code"] == "sheet.subtotal_table"


def _book_with_everything(client):
    """Un libro con fórmulas (de la hoja y de otra), un nombre, combinaciones, tamaños, filas ocultas, un grupo, saltos
    de página y paneles inmovilizados: todo lo que se mueve al insertar o eliminar filas."""
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add"})["new_sheet"]
    apply(
        client,
        wb,
        put(s1, *[(r, 0, str(r + 1)) for r in range(20)]),
        put(s1, (0, 1, "=SUMA(A3:A9)"), (4, 2, "=A5+A12"), (19, 1, "=PROMEDIO(A1:A20)"), (6, 3, "=A$15*2")),
        put(s2, (0, 0, "='Hoja 1'!A5+SUMA('Hoja 1'!A2:A13)"), (1, 0, "=Datos")),
        {"type": "name_put", "name": "Datos", "formula": "='Hoja 1'!$A$8:$A$11"},
        {"type": "merge", "sheet": s1, "range": [3, 4, 5, 4]},
        {"type": "resize", "sheet": s1, "axis": "row", "start": 7, "end": 7, "size": 40},
        {"type": "resize", "sheet": s1, "axis": "row", "start": 12, "end": 12, "size": 50},
        {"type": "hide", "sheet": s1, "axis": "row", "start": 14, "end": 15},
        {"type": "outline_group", "sheet": s1, "axis": "row", "start": 8, "end": 11},
        {"type": "page_setup", "sheet": s1, "setup": {"row_breaks": [10, 16]}},
        {"type": "freeze", "sheet": s1, "rows": 3, "cols": 0},
    )
    return wb, s1, s2


def _snapshot(client, wb, s1, s2):
    book = client.get(f"/api/workbooks/{wb['id']}").json()
    sheets = [{k: v for k, v in s.items() if k != "id"} for s in book["sheets"]]
    return (
        sheets,
        book["names"],
        inputs(client, wb, s1, (0, 0, 30, 5)),
        values(client, wb, s1, (0, 0, 30, 5)),
        values(client, wb, s2, (0, 0, 3, 1)),
    )


def test_rows_many_matches_row_by_row_and_undoes(client):
    """Insertar o eliminar en varios lugares de una vez (lo que usa Subtotal) deja todo igual que hacerlo fila por
    fila de abajo hacia arriba, y deshacer lo regresa como estaba."""
    client.register("ana@example.com")
    for insert, steps in ((True, [(12, 2), (7, 1), (7, 1), (2, 1)]), (False, [(13, 2), (9, 1), (4, 2)])):
        one = _book_with_everything(client)
        many = _book_with_everything(client)
        before = _snapshot(client, *many)
        kind = "insert_rows" if insert else "delete_rows"
        a = apply(client, one[0], *[{"type": kind, "sheet": one[1], "at": at, "count": k} for at, k in steps])
        b = apply(client, many[0], {"type": "rows_many", "sheet": many[1], "insert": insert, "steps": steps})
        assert _snapshot(client, *one) == _snapshot(client, *many)
        apply(client, one[0], *a["inverse"], kind="undo")
        apply(client, many[0], *b["inverse"], kind="undo")
        assert _snapshot(client, *many) == before == _snapshot(client, *one)
    wb, s1, _ = _book_with_everything(client)
    for steps in ([(3, 1), (5, 1)], [(5, 2), (6, 1)], [(5, 1), (5, 1)]):  # desordenados o encimados
        r = apply(client, wb, {"type": "rows_many", "sheet": s1, "insert": False, "steps": steps}, status=422)
        assert r["error"]["code"] == "sheet.invalid_position"
