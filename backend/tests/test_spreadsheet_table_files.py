"""REQUIEM Spreadsheet — fase 4: las tablas de Excel viajan en los archivos.

Al importar un XLSX, cada tabla del archivo (`xl/tables/tableN.xml`) vuelve a ser una tabla de REQUIEM con su nombre,
rango, encabezados, fila de totales (también lo que recuerda cuando está oculta), estilo y opciones; sus fórmulas
siguen funcionando y «esta fila» se escribe como la muestra Excel (`[@Monto]`). Lo que REQUIEM no tiene (un estilo
propio del libro, los criterios del filtro de una tabla) se avisa.
"""

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl.utils import get_column_letter, range_boundaries
from openpyxl.worksheet.filters import AutoFilter, FilterColumn, Filters
from openpyxl.worksheet.table import Table, TableColumn, TableStyleInfo

from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_files import SOFFICE, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta, import_into
from tests.test_spreadsheet_formulas import inputs, n, values
from tests.test_spreadsheet_tables import add, update

THIS_ROW = "=Ventas[[#This Row],[Cantidad]]*Ventas[[#This Row],[Precio]]"  # como lo guarda Excel en el archivo


def excel_table(ws, name, ref, columns, style="TableStyleMedium2", **extra):
    """Una tabla como la escribe Excel: con encabezados lleva su autofiltro (botones), que no cubre la fila de
    totales."""
    t = Table(displayName=name, ref=ref, **extra)
    if style is not None:
        t.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
    t.tableColumns = [c if isinstance(c, TableColumn) else TableColumn(id=i + 1, name=c) for i, c in enumerate(columns)]
    if extra.get("headerRowCount", 1):
        c0, r0, c1, r1 = range_boundaries(ref)
        r1 -= 1 if extra.get("totalsRowCount") else 0
        t.autoFilter = AutoFilter(ref=f"{get_column_letter(c0)}{r0}:{get_column_letter(c1)}{r1}")
    ws.add_table(t)
    return t


def ventas(ws):
    """La tabla «Ventas» como la deja Excel: encabezados, tres filas, una columna calculada y la fila de totales."""
    rows = [("Producto", "Cantidad", "Precio", "Importe"), ("Lapiz", 3, 10), ("Cuaderno", 5, 40), ("Goma", 2, 5)]
    for r, row in enumerate(rows, start=1):
        for c, v in enumerate(row, start=1):
            ws.cell(r, c).value = v
    for r in (2, 3, 4):
        ws.cell(r, 4).value = THIS_ROW
    ws["A5"] = "Total"
    ws["D5"] = "=SUBTOTAL(109,Ventas[Importe])"
    t = excel_table(
        ws,
        "Ventas",
        "A1:D5",
        [
            TableColumn(id=1, name="Producto", totalsRowLabel="Total"),
            TableColumn(id=2, name="Cantidad"),
            TableColumn(id=3, name="Precio"),
            TableColumn(id=4, name="Importe", totalsRowFunction="sum"),
        ],
        style="TableStyleMedium9",
        totalsRowCount=1,
    )
    t.tableStyleInfo.showFirstColumn = True
    return t


def excel_book():
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    ventas(ws)
    ws["F1"] = "=SUM(Ventas[Cantidad])"
    ws["F2"] = "=Ventas[[#Totals],[Importe]]"
    ws["F3"] = "=Ventas[[#This Row],[Precio]]"  # fuera de la tabla, en una de sus filas
    # Sin encabezados y con la fila de totales oculta, que recuerda su función (Excel la guarda en la columna).
    for r, (a, b) in enumerate([("Renta", 900), ("Luz", 250)], start=10):
        ws.cell(r, 1).value, ws.cell(r, 2).value = a, b
    excel_table(
        ws,
        "Gastos",
        "A10:B11",
        [TableColumn(id=1, name="Concepto"), TableColumn(id=2, name="Monto", totalsRowFunction="average")],
        headerRowCount=0,
        totalsRowCount=0,
    )
    # Un encabezado con número (otros programas lo dejan así; Excel lo convierte en texto).
    ws["H1"], ws["I1"], ws["H2"], ws["I2"] = "Año", 2024, "x", 1
    excel_table(ws, "Anual", "H1:I2", ["Año", "2024"])
    # Un estilo propio del libro y un filtro con criterio dentro de una tabla.
    otra = book.create_sheet("Otra")
    for r, row in enumerate([("Zona", "Meta"), ("Norte", 5), ("Sur", 7)], start=1):
        otra.cell(r, 1).value, otra.cell(r, 2).value = row
    t = excel_table(otra, "Metas", "A1:B3", ["Zona", "Meta"], style="MiEstiloAzul")
    t.autoFilter.filterColumn.append(FilterColumn(colId=0, filters=Filters(filter=["Norte"])))
    otra.row_dimensions[3].hidden = True
    return book


def test_an_excel_table_comes_with_its_style_totals_and_formulas(client):
    client.register("ana@example.com")
    out = upload(client, "Tablas.xlsx", xlsx_bytes(excel_book()))
    report = out["report"]
    assert warning(report, "tables") is None and warning(report, "table_refs") is None
    assert warning(report, "table_styles")["items"] == ["MiEstiloAzul"]
    assert warning(report, "table_filters")["items"] == ["Metas"]
    assert report["mismatch_count"] == 0
    sheets = {s["name"]: s for s in book_meta(client, out["workbook"])["sheets"]}
    found = {t["name"]: t for s in sheets.values() for t in s["tables"]}
    assert set(found) == {"Ventas", "Gastos", "Anual", "Metas"}

    v = found["Ventas"]
    assert v["range"] == [0, 0, 4, 3] and v["header"] and v["totals"]
    assert (v["style"], v["banded_rows"], v["first_col"], v["last_col"]) == ("TableStyleMedium9", True, True, False)
    assert v["filter_button"] is True
    cols = {c["name"]: c for c in v["columns"]}
    assert list(cols) == ["Producto", "Cantidad", "Precio", "Importe"]
    assert (cols["Producto"]["label"], cols["Importe"]["total"]) == ("Total", "sum")

    datos = sheets["Datos"]["id"]
    got = inputs(client, out["workbook"], datos, (0, 0, 12, 9))
    # «Esta fila» como la muestra Excel: sin el nombre de la tabla adentro, con él afuera.
    assert got[(1, 3)] == "=[@Cantidad]*[@Precio]"
    assert got[(2, 5)] == "=Ventas[@Precio]"
    assert got[(0, 5)] == "=SUM(Ventas[Cantidad])" and got[(1, 5)] == "=Ventas[[#Totals],[Importe]]"
    vals = values(client, out["workbook"], datos, (0, 0, 12, 9))
    assert [vals[(r, 3)] for r in (1, 2, 3, 4)] == [n(30), n(200), n(10), n(240)]
    assert (vals[(0, 5)], vals[(1, 5)], vals[(2, 5)]) == (n(10), n(240), n(40))

    # Sin encabezados: los nombres del archivo; la fila de totales oculta recuerda su promedio.
    g = found["Gastos"]
    assert (g["range"], g["header"], g["totals"], g["filter_button"]) == ([9, 0, 10, 1], False, False, False)
    assert [c["name"] for c in g["columns"]] == ["Concepto", "Monto"]
    assert g["columns"][1]["total"] == "average"
    apply(client, out["workbook"], update(datos, g["id"], totals=True))
    assert values(client, out["workbook"], datos, (11, 1, 11, 1))[(11, 1)] == n(575)

    # El encabezado con número queda como texto fijo, igual que el nombre de su columna.
    assert [c["name"] for c in found["Anual"]["columns"]] == ["Año", "2024"]
    assert got[(0, 8)] == "'2024"

    # El estilo propio no existe en REQUIEM: la tabla queda sin estilo. El filtro de la tabla no se trae: la fila
    # que ocultaba sigue oculta.
    assert found["Metas"]["style"] is None
    assert sheets["Otra"]["hidden_rows"] == [[2, 2]]


def test_tables_that_cannot_be_kept_stay_as_cells_with_a_warning(client):
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    ws.title = "Hoja"
    for r in range(1, 5):
        ws.cell(r, 1).value, ws.cell(r, 2).value = f"t{r}", r
    excel_table(ws, "Buena", "A1:B4", ["t1", "1"])
    excel_table(ws, "Encimada", "B3:C4", ["1", "Columna2"])  # se encima con la anterior
    excel_table(ws, "Corta", "E1:G3", ["Uno"])  # menos columnas que su rango
    ws.merge_cells("J2:K2")
    ws["J1"], ws["K1"] = "a", "b"
    excel_table(ws, "Combinada", "J1:K3", ["a", "b"])
    ws["M1"] = "=SUM(Encimada[1])"
    out = upload(client, "Malas.xlsx", xlsx_bytes(book))
    assert sorted(warning(out["report"], "tables_invalid")["items"]) == ["Combinada", "Corta", "Encimada"]
    sheet = book_meta(client, out["workbook"])["sheets"][0]
    assert [t["name"] for t in sheet["tables"]] == ["Buena"]
    # La fórmula que leía una tabla que no se pudo traer da #REF!, como en Excel con una tabla que no existe.
    assert values(client, out["workbook"], sheet["id"], (0, 12, 0, 12))[(0, 12)]["v"] == "#REF!"


def test_table_names_that_clash_in_the_open_workbook_are_renamed_and_formulas_follow(client):
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    ventas(ws)
    ws["F1"] = "=SUM(Ventas[Cantidad])"
    content = xlsx_bytes(book)
    wb, s1 = new_book(client, "Destino")
    apply(
        client,
        wb,
        put(s1, (0, 0, "Mes"), (1, 0, "Enero")),
        add(s1, (0, 0, 1, 0), name="Ventas"),
        put(s1, (5, 0, "=ROWS(Ventas)")),
    )
    before = book_meta(client, wb)
    out = import_into(client, wb, "Ventas.xlsx", content, mode="sheets", sheet=s1, base_revision=before["revision"])
    assert warning(out["report"], "table_names")["items"] == ["Ventas"]
    meta = book_meta(client, wb)
    new = next(s for s in meta["sheets"] if s["name"] == "Datos")
    assert [t["name"] for t in new["tables"]] == ["Ventas_2"]
    got = inputs(client, wb, new["id"], (0, 0, 5, 5))
    assert got[(0, 5)] == "=SUM(Ventas_2[Cantidad])" and got[(1, 3)] == "=[@Cantidad]*[@Precio]"
    assert values(client, wb, new["id"], (0, 0, 5, 5))[(0, 5)] == n(10)
    # La tabla del libro no cambió y su fórmula sigue leyéndola.
    assert values(client, wb, s1, (5, 0, 5, 0))[(5, 0)] == n(1)
    # Deshacer quita la hoja importada con su tabla.
    apply(client, wb, *out["inverse"], kind="undo")
    after = book_meta(client, wb)
    assert [s["name"] for s in after["sheets"]] == [s["name"] for s in before["sheets"]]
    assert [t["name"] for s in after["sheets"] for t in s["tables"]] == ["Ventas"]


def test_importing_at_a_cell_brings_the_cells_with_their_table_references_as_cells(client):
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    ventas(ws)
    ws["F1"] = "=SUM(Ventas[Cantidad])"
    wb, s1 = new_book(client, "Destino")
    before = book_meta(client, wb)
    out = import_into(
        client, wb, "Ventas.xlsx", xlsx_bytes(book), mode="here", sheet=s1, r=0, c=0, base_revision=before["revision"]
    )
    assert warning(out["report"], "tables_here")["count"] == 1
    assert book_meta(client, wb)["sheets"][0]["tables"] == []
    got = inputs(client, wb, s1, (0, 0, 5, 5))
    assert got[(1, 3)] == "=$B2*$C2" and got[(0, 5)] == "=SUM($B$2:$B$4)" and got[(4, 3)] == "=SUBTOTAL(109,$D$2:$D$4)"
    vals = values(client, wb, s1, (0, 0, 5, 5))
    assert (vals[(1, 3)], vals[(4, 3)], vals[(0, 5)]) == (n(30), n(240), n(10))


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_the_xlsx_libreoffice_writes_from_an_excel_table_comes_back_as_a_table(client, tmp_path):
    """LibreOffice guarda la tabla (nombre, rango, encabezados, totales y sus funciones) y las referencias, pero no el
    estilo: REQUIEM la lee como tabla sin estilo, con sus fórmulas funcionando."""
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    ventas(ws)
    ws["F1"] = "=SUM(Ventas[Cantidad])"
    lo = libreoffice_convert(tmp_path, xlsx_bytes(book), "Ventas.xlsx", "xlsx")
    out = upload(client, "LibreOffice.xlsx", lo)
    assert out["report"]["mismatch_count"] == 0
    sheet = book_meta(client, out["workbook"])["sheets"][0]
    (t,) = sheet["tables"]
    assert (t["name"], t["range"], t["header"], t["totals"], t["style"]) == ("Ventas", [0, 0, 4, 3], True, True, None)
    assert t["columns"][3]["total"] == "sum"
    got = inputs(client, out["workbook"], sheet["id"], (0, 0, 5, 5))
    assert got[(1, 3)] == "=[@Cantidad]*[@Precio]" and got[(0, 5)] == "=SUM(Ventas[Cantidad])"
    assert values(client, out["workbook"], sheet["id"], (4, 3, 4, 3))[(4, 3)] == n(240)
