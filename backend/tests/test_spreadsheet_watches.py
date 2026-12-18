"""REQUIEM Spreadsheet — fase 4: Fórmulas → Ventana Inspección, como Excel.

Las celdas que se vigilan son del libro (cada hoja las guarda, como `cellWatches` en XLSX), se mueven con sus celdas al
insertar o eliminar filas, columnas o celdas, se deshacen como cualquier cambio y la ventana trae su valor, su fórmula
y el nombre definido que apunta a cada una.
"""

import io
import zipfile

from openpyxl import Workbook as XWorkbook

from app.sheets import watches as wt
from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_files import export, upload, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta
from tests.test_spreadsheet_formulas import add_sheet


def watch(sheet, *cells):
    return {"type": "watches", "sheet": sheet, "cells": [list(x) for x in cells]}


def window(client, wb):
    res = client.get(f"/api/workbooks/{wb['id']}/watches")
    assert res.status_code == 200, res.text
    return [(w["sheet_name"], w["r"], w["c"], w["name"], w["i"], w["v"]) for w in res.json()["watches"]]


def sheet_watches(client, wb, index=0):
    return book_meta(client, wb)["sheets"][index]["watches"]


def test_watches_module():
    assert wt.load([[1, 2], [1, 2], [-1, 0], ["a", 1], [True, 1], [3, 0]]) == [(1, 2), (3, 0)]
    cells = [[2, 1], [5, 3], [7, 1]]
    assert wt.shift(cells, "row", 3, 2, True) == [[2, 1], [7, 3], [9, 1]]
    assert wt.shift(cells, "row", 5, 1, False) == [[2, 1], [6, 1]]  # la de la fila eliminada desaparece
    assert wt.shift(cells, "col", 1, 1, False) == [[5, 2]]
    assert wt.shift(cells, "row", 0, 1, True, band=(2, 5)) == [[2, 1], [6, 3], [7, 1]]  # insertar celdas en C:F
    assert wt.inside(cells, 6, 4) == [[2, 1], [5, 3]]


def test_watch_window_values_names_moves_and_undo(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(client, wb, put(s1, (0, 0, "5"), (1, 0, "=A1*2")), put(s2, (2, 1, "hola")))
    apply(client, wb, {"type": "name_put", "name": "Doble", "formula": "='Hoja 1'!$A$2"})
    res = apply(client, wb, watch(s1, (1, 0), (4, 4)), watch(s2, (2, 1)))
    assert sheet_watches(client, wb) == [[1, 0], [4, 4]] and sheet_watches(client, wb, 1) == [[2, 1]]
    assert window(client, wb) == [
        ("Hoja 1", 1, 0, "Doble", "=A1*2", {"t": "n", "v": 10}),
        ("Hoja 1", 4, 4, None, None, None),  # una celda vacía también se vigila
        ("Hoja 2", 2, 1, None, "hola", {"t": "s", "v": "hola"}),
    ]
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert history[0]["kind"] == "watch" and res["revision"] == history[0]["revision"]
    # El valor sigue a la fórmula; insertar filas mueve las inspecciones con sus celdas
    apply(client, wb, put(s1, (0, 0, "7")))
    assert window(client, wb)[0][5] == {"t": "n", "v": 14}
    apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    assert sheet_watches(client, wb) == [[3, 0], [6, 4]]
    assert window(client, wb)[0][:5] == ("Hoja 1", 3, 0, "Doble", "=A3*2")
    apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 4, "count": 1})  # la de E7 se va con su columna
    assert sheet_watches(client, wb) == [[3, 0]]
    undo = client.get(f"/api/workbooks/{wb['id']}/history").json()[0]
    assert undo["kind"] == "structure"
    apply(client, wb, watch(s1))  # eliminar todas
    assert sheet_watches(client, wb) == [] and len(window(client, wb)) == 1


def test_watch_limits_and_read_only(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    res = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [watch(s1, (5000, 0))]})
    assert res.status_code == 422 and res.json()["error"]["code"] == "sheet.invalid_range"
    too_many = [[r, 0] for r in range(wt.MAX_WATCHES + 1)]
    res = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [watch(s1, *too_many)]})
    assert res.status_code == 422
    other = make_client()
    other.register("eva@example.com", org="Otra")
    assert other.get(f"/api/workbooks/{wb['id']}/watches").status_code == 404


def test_watches_in_xlsx_and_duplicated_sheets(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "1")), watch(s1, (0, 0), (9, 2)))
    content = export(client, wb["id"]).content
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        xml = zf.read("xl/worksheets/sheet1.xml").decode()
    assert '<cellWatches><cellWatch r="A1" /><cellWatch r="C10" /></cellWatches>' in xml.replace('"/>', '" />')
    assert xml.index("<cellWatches") > xml.index("<pageMargins")  # en su lugar dentro de la hoja
    back = upload(client, "Inspección.xlsx", content)
    assert book_meta(client, back["workbook"])["sheets"][0]["watches"] == [[0, 0], [9, 2]]
    apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    assert sheet_watches(client, wb, 1) == [[0, 0], [9, 2]]


def test_watches_from_an_excel_file(client):
    client.register("ana@example.com")
    book = XWorkbook()
    book.active["B2"] = 3
    content = xlsx_bytes(book)
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                watches = b'<cellWatches><cellWatch r="B2"/><cellWatch r="$D$4"/><cellWatch r="ZZZZ1"/></cellWatches>'
                data = data.replace(b"</worksheet>", watches + b"</worksheet>")
            dst.writestr(item, data)
    out = upload(client, "Excel.xlsx", buf.getvalue())
    assert book_meta(client, out["workbook"])["sheets"][0]["watches"] == [[1, 1], [3, 3]]
