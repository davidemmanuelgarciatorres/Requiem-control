"""REQUIEM Spreadsheet — fase 4: el filtro de cada tabla (los botones de sus encabezados), como en Excel.

Cada tabla con encabezados y botón de filtro tiene su propio filtro, con los mismos criterios que el de la hoja: un
criterio por columna y las filas de datos que oculta (aparte de las ocultas a mano). SUBTOTALES y la fila de totales
no cuentan esas filas; ordenar, borrar y dar formato a lo que se ve las saltan. Sin botón de filtro, sin encabezados
o al convertir la tabla en rango, el filtro se va y vuelven a verse sus filas. Cambiar un criterio es un cambio de
filtro (no de estructura) y deshacer lo deja exactamente como estaba.
"""

import io

import pytest
from openpyxl import load_workbook

from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning
from tests.test_spreadsheet_filter import ROWS, custom, values
from tests.test_spreadsheet_formulas import n
from tests.test_spreadsheet_formulas import values as cell_values
from tests.test_spreadsheet_tables import add, tables, undo, update


def shop(client, totals=False):
    """La tabla «Tabla1» en A1:E8 (Producto, Categoría, Precio, Fecha, Nota), con la fila de totales si se pide."""
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, *[(r, c, v) for r, row in enumerate(ROWS) for c, v in enumerate(row) if v]))
    apply(client, wb, add(s1, (0, 0, 7, 4)))
    tid = tables(client, wb, s1)[0]["id"]
    if totals:
        apply(client, wb, update(s1, tid, totals=True))
    return wb, s1, tid


def col(sheet, table, c, criteria):
    return {"type": "filter_column", "sheet": sheet, "table": table, "col": c, "criteria": criteria}


def reapply(sheet, table, clear=False):
    return {"type": "filter_apply", "sheet": sheet, "table": table, "clear": clear}


def table_filter(client, wb, sheet):
    return tables(client, wb, sheet)[0]["autofilter"]


def listing(client, wb, sheet, c, table, status=200):
    r = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/filter/values?col={c}&table={table}")
    assert r.status_code == status, r.text
    return r.json()


HERRAMIENTA = values("Herramienta")


def test_a_table_filter_hides_its_rows_apart_and_undo_brings_them_back(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client)
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 2, "end": 2})

    out = apply(client, wb, col(s1, tid, 1, HERRAMIENTA))
    # Herramienta (sin distinguir mayúsculas): Martillo, Pinza y el otro Martillo; el resto de los datos se oculta.
    assert out["inverse"] == [
        {"type": "table_filter_restore", "sheet": s1, "id": tid, "autofilter": {"columns": {}, "hidden": []}}
    ]
    sheet = out["sheets"][0]
    assert sheet["tables"][0]["autofilter"] == {"columns": {"1": HERRAMIENTA}, "hidden": [[3, 6]]}
    # Lo oculto a mano queda aparte y el filtro de la hoja no cambia.
    assert sheet["hidden_rows"] == [[2, 2]] and sheet["auto_filter"] == {}
    # Un cambio de filtro, no de estructura (como el filtro de la hoja).
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "filter"

    # Otra columna: se ven las filas que cumplen las dos (los Martillos de 120 y 95).
    second = apply(client, wb, col(s1, tid, 2, custom(("gt", "90"))))
    assert table_filter(client, wb, s1)["hidden"] == [[2, 6]]
    # Deshacer, paso a paso, deja todo como estaba; rehacer vuelve a filtrar.
    redo = undo(client, wb, second)
    assert table_filter(client, wb, s1) == {"columns": {"1": HERRAMIENTA}, "hidden": [[3, 6]]}
    apply(client, wb, *redo["inverse"], kind="redo")
    assert table_filter(client, wb, s1)["hidden"] == [[2, 6]]
    first = undo(client, wb, out)
    assert table_filter(client, wb, s1) == {"columns": {}, "hidden": []}
    apply(client, wb, *first["inverse"], kind="redo")
    apply(client, wb, col(s1, tid, 2, custom(("gt", "90"))))

    # «Borrar filtro de…» una columna y «Volver a aplicar» con los datos de ahora (cambiar datos no filtra).
    apply(client, wb, col(s1, tid, 2, None))
    assert table_filter(client, wb, s1) == {"columns": {"1": HERRAMIENTA}, "hidden": [[3, 6]]}
    apply(client, wb, put(s1, (5, 1, "Herramienta")))
    assert table_filter(client, wb, s1)["hidden"] == [[3, 6]]
    apply(client, wb, reapply(s1, tid))
    assert table_filter(client, wb, s1)["hidden"] == [[3, 4], [6, 6]]
    # «Borrar» quita todos los criterios: se ven todas sus filas; deshacer los regresa.
    out = apply(client, wb, reapply(s1, tid, clear=True))
    assert table_filter(client, wb, s1) == {"columns": {}, "hidden": []}
    undo(client, wb, out)
    assert table_filter(client, wb, s1)["hidden"] == [[3, 4], [6, 6]]
    # Lo mismo otra vez no es una edición.
    assert apply(client, wb, reapply(s1, tid))["inverse"] == []


def test_the_button_list_of_a_table_column_and_what_is_refused(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client, totals=True)
    # La lista de una columna: sus filas de datos, sin la fila de totales («Total» no aparece).
    got = listing(client, wb, s1, 0, tid)
    assert "Total" not in [x["text"] for x in got["items"]]
    assert {"text": "Martillo", "count": 2} in got["items"] and got["rows"] == 7 and got["kind"] == "text"
    # Con otra columna filtrada, solo los valores de las filas que esa deja pasar (como Excel).
    apply(client, wb, col(s1, tid, 1, values("Material")))
    assert [x["text"] for x in listing(client, wb, s1, 0, tid)["items"]] == ["Clavos", "nube"]
    cats = listing(client, wb, s1, 1, tid)  # (la columna filtrada lista todo lo suyo)
    assert [x["text"] for x in cats["items"]] == ["Herramienta", "Material", "Otro"]
    prices = listing(client, wb, s1, 2, tid)
    assert [x["text"] for x in prices["items"]] == ["300"] and prices["blanks"] == 1 and prices["kind"] == "number"

    assert listing(client, wb, s1, 5, tid, status=422)["error"]["code"] == "sheet.filter_column"
    assert listing(client, wb, s1, 0, "nadaaqui", status=404)["error"]["code"] == "sheet.table_not_found"
    res = apply(client, wb, col(s1, tid, 7, HERRAMIENTA), status=422)
    assert res["error"]["code"] == "sheet.filter_column"
    # Sin botones no hay filtro: quitarlos muestra sus filas; después no se puede filtrar la tabla.
    out = apply(client, wb, update(s1, tid, filter_button=False))
    t = out["sheets"][0]["tables"][0]
    assert t["autofilter"] == {"columns": {}, "hidden": []} and not t["filter_button"]
    assert listing(client, wb, s1, 0, tid, status=422)["error"]["code"] == "sheet.table_no_filter"
    assert apply(client, wb, col(s1, tid, 1, HERRAMIENTA), status=422)["error"]["code"] == "sheet.table_no_filter"
    assert apply(client, wb, reapply(s1, tid), status=422)["error"]["code"] == "sheet.table_no_filter"
    undo(client, wb, out)
    assert table_filter(client, wb, s1)["hidden"] == [[1, 2], [4, 4], [6, 7]]
    # Un filtro que no cabe en la tabla no se puede restaurar.
    bad = {"type": "table_filter_restore", "sheet": s1, "id": tid, "autofilter": {"columns": {}, "hidden": [[8, 8]]}}
    assert apply(client, wb, bad, status=422)["error"]["code"] == "sheet.invalid_range"
    bad["autofilter"] = {"columns": {"9": HERRAMIENTA}, "hidden": []}
    assert apply(client, wb, bad, status=422)["error"]["code"] == "sheet.invalid_range"


def test_subtotal_and_the_totals_row_leave_out_what_the_table_filter_hides(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client, totals=True)
    # El total de Precio en la fila de totales y, fuera de la tabla, subtotales y una suma de la misma columna.
    apply(
        client,
        wb,
        put(s1, (8, 2, "=SUBTOTALES(109,[Precio])")),
        put(s1, (10, 2, "=SUBTOTALES(9,C2:C8)"), (11, 2, "=SUMA(C2:C8)"), (12, 2, "=SUBTOTALES(109,Tabla1[Precio])")),
    )
    before = cell_values(client, wb, s1, (8, 2, 12, 2))
    assert [before[(r, 2)] for r in (8, 10, 11, 12)] == [n(680), n(680), n(680), n(680)]
    apply(client, wb, col(s1, tid, 1, HERRAMIENTA))
    after = cell_values(client, wb, s1, (8, 2, 12, 2))
    # Se ven Martillo (120), Pinza (85) y Martillo (95): los subtotales cuentan solo esas; SUMA cuenta todo.
    assert [after[(r, 2)] for r in (8, 10, 11, 12)] == [n(300), n(300), n(680), n(300)]


def test_without_buttons_headers_or_table_the_rows_show_again(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client)
    apply(client, wb, col(s1, tid, 1, HERRAMIENTA))
    hidden = {"columns": {"1": HERRAMIENTA}, "hidden": [[3, 6]]}
    # Ocultar los encabezados quita los botones y el filtro (como Excel); deshacer los regresa.
    out = apply(client, wb, update(s1, tid, header=False))
    assert tables(client, wb, s1)[0]["autofilter"] == {"columns": {}, "hidden": []}
    undo(client, wb, out)
    assert table_filter(client, wb, s1) == hidden
    # Convertir en rango: ya no hay filtro y sus filas se ven; las bandas quedan como las filas que se ven.
    out = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    sheet = out["sheets"][0]
    assert sheet["tables"] == [] and sheet["hidden_rows"] == [] and sheet["auto_filter"] == {}
    got = cells(client, wb, s1, (1, 0, 4, 0))
    assert [(got[(r, 0)]["s"] or {}).get("bg") for r in (1, 2, 3, 4)] == ["#DAE3F3", None, "#DAE3F3", None]
    undo(client, wb, out)
    assert table_filter(client, wb, s1) == hidden


def test_sort_and_visible_only_edits_skip_rows_a_table_filter_hides(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client)
    apply(client, wb, col(s1, tid, 1, HERRAMIENTA))
    sort = {"type": "sort", "sheet": s1, "range": [1, 0, 7, 4], "keys": [{"index": 2}]}
    apply(client, wb, sort)
    got = cells(client, wb, s1, (0, 0, 7, 2))
    assert [got[(r, 0)]["i"] for r in range(8)] == [
        "Producto", "Pinza", "Martillo", "Clavos", "Ñandú", "nube", "árbol", "Martillo",
    ]  # fmt: skip
    res = apply(
        client,
        wb,
        {"type": "clear", "sheet": s1, "range": [1, 4, 7, 4], "what": "contents", "visible": True},
        {"type": "style", "sheet": s1, "ranges": [[1, 0, 7, 0]], "patch": {"b": True}, "visible": True},
    )
    got = cells(client, wb, s1, (0, 0, 7, 4))
    assert [r for r in range(1, 8) if (got[(r, 0)]["s"] or {}).get("b")] == [1, 2, 7]
    assert (got.get((1, 4)) or {}).get("i") in (None, "")  # la nota de Pinza (ya en la fila 1) se borró
    undo(client, wb, res)
    assert cells(client, wb, s1, (1, 4, 1, 4))[(1, 4)]["i"] == "urgente"


def test_the_table_filter_moves_with_its_table(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client)
    apply(client, wb, col(s1, tid, 1, HERRAMIENTA), col(s1, tid, 2, custom(("gt", "90"))))
    start = table_filter(client, wb, s1)
    assert start["hidden"] == [[2, 6]]
    # Filas arriba: la tabla y sus filas ocultas bajan.
    res = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    t = res["sheets"][0]["tables"][0]
    assert t["range"] == [2, 0, 9, 4] and t["autofilter"]["hidden"] == [[a + 2, b + 2] for a, b in start["hidden"]]
    undo(client, wb, res)
    # Columnas antes: los criterios se mueven con su columna.
    res = apply(client, wb, {"type": "insert_cols", "sheet": s1, "at": 0, "count": 1})
    assert set(res["sheets"][0]["tables"][0]["autofilter"]["columns"]) == {"2", "3"}
    undo(client, wb, res)
    # Eliminar una columna filtrada quita su criterio y vuelve a ver qué filas se ocultan.
    res = apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 2, "count": 1})
    t = res["sheets"][0]["tables"][0]
    assert t["autofilter"] == {"columns": {"1": HERRAMIENTA}, "hidden": [[3, 6]]}
    undo(client, wb, res)
    assert table_filter(client, wb, s1) == start
    # Sin su fila de encabezados la tabla se queda sin filtro: sus filas se ven.
    res = apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 0, "count": 1})
    assert res["sheets"][0]["tables"][0]["autofilter"] == {"columns": {}, "hidden": []}
    undo(client, wb, res)
    assert table_filter(client, wb, s1) == start
    # Mostrar filas también muestra las que ocultaba el filtro de la tabla; deshacer las oculta otra vez.
    res = apply(client, wb, {"type": "unhide", "sheet": s1, "axis": "row", "start": 0, "end": 4})
    assert res["sheets"][0]["tables"][0]["autofilter"]["hidden"] == [[5, 6]]
    undo(client, wb, res)
    assert table_filter(client, wb, s1) == start
    # Cortar y pegar la tabla: su filtro va con ella.
    cut = {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [0, 0, 7, 4], "dst": [20, 1, 20, 1], "cut": True}
    res = apply(client, wb, cut)
    t = res["sheets"][0]["tables"][0]
    assert t["range"] == [20, 1, 27, 5]
    assert t["autofilter"] == {
        "columns": {"2": HERRAMIENTA, "3": start["columns"]["2"]},
        "hidden": [[a + 20, b + 20] for a, b in start["hidden"]],
    }
    undo(client, wb, res)
    assert table_filter(client, wb, s1) == start


def test_copies_of_the_sheet_keep_the_table_filter(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client)
    apply(client, wb, col(s1, tid, 1, HERRAMIENTA))
    dup = apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    copy = next(s for s in dup["sheets"] if s["id"] != s1)
    assert copy["tables"][0]["autofilter"] == table_filter(client, wb, s1)


def test_xlsx_keeps_the_table_filter_and_tells_it_apart_from_hidden_rows(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client, totals=True)
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 1, "end": 1})  # Martillo, a mano
    apply(client, wb, col(s1, tid, 1, HERRAMIENTA), col(s1, tid, 2, custom(("ge", "90"))))
    assert table_filter(client, wb, s1)["hidden"] == [[2, 6]]

    data = export(client, wb["id"], "xlsx").content
    ws = load_workbook(io.BytesIO(data)).active
    t = ws.tables["Tabla1"]
    assert t.autoFilter.ref == "A1:E8"  # sin la fila de totales
    fcs = {fc.colId: fc for fc in t.autoFilter.filterColumn}
    assert set(fcs) == {1, 2}
    assert list(fcs[1].filters.filter) == ["Herramienta"]
    rule = fcs[2].customFilters.customFilter[0]
    assert (rule.operator, rule.val) == ("greaterThanOrEqual", "90")
    # Excel guarda juntas las ocultas a mano y las del filtro.
    assert [r for r in range(1, 10) if ws.row_dimensions[r].hidden] == [2, 3, 4, 5, 6, 7]

    out = upload(client, "Filtrada.xlsx", data)
    assert warning(out["report"], "filter_criteria") is None
    sheet = client.get(f"/api/workbooks/{out['workbook']['id']}").json()["sheets"][0]
    back = sheet["tables"][0]["autofilter"]
    assert back["columns"] == table_filter(client, wb, s1)["columns"]
    # Al leerlas se reparten: las que el filtro oculta son suyas; la de Martillo (que sí pasa el filtro), a mano.
    assert back["hidden"] == [[2, 6]] and sheet["hidden_rows"] == [[1, 1]]


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_keeps_the_table_filter_and_its_totals(client, tmp_path):
    client.register("ana@example.com")
    wb, s1, tid = shop(client, totals=True)
    apply(
        client,
        wb,
        put(s1, (8, 2, "=SUBTOTALES(109,[Precio])"), (10, 2, "=SUBTOTALES(109,C2:C8)")),
        col(s1, tid, 1, HERRAMIENTA),
    )
    again = libreoffice_convert(tmp_path, export(client, wb["id"], "xlsx").content, "Filtrada.xlsx", "xlsx")
    ws = load_workbook(io.BytesIO(again), data_only=True).active
    # LibreOffice calcula con su motor la fila de totales y el subtotal de lo que se ve: lo mismo que REQUIEM.
    assert (ws["C9"].value, ws["C11"].value) == (300, 300)
    assert [r for r in range(1, 12) if ws.row_dimensions[r].hidden] == [4, 5, 6, 7]
    [t] = ws.tables.values()
    assert [(fc.colId, list(fc.filters.filter)) for fc in t.autoFilter.filterColumn] == [(1, ["Herramienta"])]
    # Y al volver, la tabla trae su filtro con las mismas filas ocultas.
    out = upload(client, "DeLibreOffice.xlsx", again)
    sheet = client.get(f"/api/workbooks/{out['workbook']['id']}").json()["sheets"][0]
    assert sheet["tables"][0]["autofilter"] == table_filter(client, wb, s1) and sheet["hidden_rows"] == []


def test_formats_without_tables_keep_the_filtered_rows_hidden(client):
    client.register("ana@example.com")
    wb, s1, tid = shop(client)
    apply(client, wb, col(s1, tid, 1, HERRAMIENTA))
    # En ODS una tabla es un rango con nombre, sin filtro: lo que ocultaba su filtro queda oculto a mano.
    out = upload(client, "Filtrada.ods", export(client, wb["id"], "ods").content)
    sheet = client.get(f"/api/workbooks/{out['workbook']['id']}").json()["sheets"][0]
    assert sheet["tables"] == [] and sheet["auto_filter"] == {} and sheet["hidden_rows"] == [[3, 6]]
