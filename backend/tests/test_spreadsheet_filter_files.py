"""REQUIEM Spreadsheet — fase 4: el filtro automático viaja en XLSX (importar y exportar), como lo guarda Excel.

Excel guarda el rango, un criterio por columna y, aparte, las filas ocultas (las del filtro junto con las ocultas a
mano). Al importar, las filas ocultas en el archivo que el criterio también oculta son del filtro y las demás quedan
ocultas a mano: la hoja se ve igual que en Excel.
"""

from datetime import datetime

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.worksheet.filters import (
    ColorFilter,
    CustomFilter,
    CustomFilters,
    DateGroupItem,
    DynamicFilter,
    FilterColumn,
    Filters,
    IconFilter,
    Top10,
)

from tests.test_spreadsheet import apply, new_book
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_filter import col, custom, on, shop, values
from tests.test_spreadsheet_formats import book_meta, import_into

DATA = [
    ("Producto", "Categoría", "Precio", "Fecha"),
    ("Martillo", "Herramienta", 120, datetime(2026, 1, 15)),
    ("Pinza", "Herramienta", 85, datetime(2026, 2, 3)),
    ("Clavos", "Material", 30, datetime(2025, 12, 20)),
    ("Ñandú", "Otro", 40, datetime(2026, 1, 1)),
    ("Taladro", "Eléctrico", 1450, datetime(2026, 2, 28)),
    ("Llave", "Herramienta", 60, datetime(2026, 1, 2)),
    ("Foco", "Otro", 95, datetime(2026, 12, 6)),
]


def excel_sheet(book: XWorkbook, title: str, *columns: FilterColumn, hidden=()):
    """Una hoja con los datos, el filtro A1:D8 con esas columnas y las filas ocultas (1 = primera fila)."""
    ws = book.create_sheet(title)
    for row in DATA:
        ws.append(list(row))
    for r in range(2, 9):
        ws.cell(row=r, column=4).number_format = "dd/mm/yyyy"
    ws.auto_filter.ref = "A1:D8"
    for fc in columns:
        ws.auto_filter.filterColumn.append(fc)
    for r in hidden:
        ws.row_dimensions[r].hidden = True
    return ws


def imported(client, book: XWorkbook, name="Filtros.xlsx"):
    book.remove(book.worksheets[0])
    out = upload(client, name, xlsx_bytes(book))
    meta = book_meta(client, out["workbook"])
    return out, {s["name"]: s for s in meta["sheets"]}


def test_an_excel_filter_comes_with_its_criteria_and_the_view_of_the_file(client):
    client.register("ana@example.com")
    book = XWorkbook()
    # Categoría Herramienta u Otro y Precio > 50: no pasan Clavos (4), Ñandú (5) ni Taladro (6). En el archivo,
    # Ñandú se ve (Excel no había vuelto a aplicar el filtro), Llave (7) está oculta a mano y la fila 12 también.
    excel_sheet(
        book,
        "Ventas",
        FilterColumn(colId=1, filters=Filters(filter=["Herramienta", "Otro"])),
        FilterColumn(
            colId=2, customFilters=CustomFilters(customFilter=[CustomFilter(operator="greaterThan", val="50")])
        ),
        hidden=(4, 6, 7, 12),
    )
    out, sheets = imported(client, book)
    sheet = sheets["Ventas"]
    assert sheet["auto_filter"] == {
        "range": [0, 0, 7, 3],
        "columns": {
            "1": {"kind": "values", "items": ["Herramienta", "Otro"], "blanks": False},
            "2": {"kind": "custom", "rules": [{"op": "gt", "value": "50"}], "any": False},
        },
        "hidden": [[3, 3], [5, 5]],  # las ocultas del archivo que el criterio también oculta
    }
    assert sheet["hidden_rows"] == [[6, 6], [11, 11]]  # ocultas a mano: quitar el filtro no las muestra
    assert warning(out["report"], "filters") is None
    assert warning(out["report"], "filter_criteria") is None


def test_every_kind_of_excel_criteria_is_translated(client):
    client.register("ana@example.com")
    book = XWorkbook()
    fill = book._differential_styles.add(
        DifferentialStyle(fill=PatternFill(patternType="solid", fgColor="FFFDE2E1", bgColor="FFFDE2E1"))
    )
    font = book._differential_styles.add(DifferentialStyle(font=Font(color="FF1D4ED8")))
    rules = [CustomFilter(operator="equal", val="*ill*"), CustomFilter(operator="notEqual", val="Pi*")]
    excel_sheet(book, "Texto", FilterColumn(colId=0, customFilters=CustomFilters(_and=True, customFilter=rules)))
    excel_sheet(
        book,
        "Vacías",
        FilterColumn(colId=1, customFilters=CustomFilters(customFilter=[CustomFilter(operator="notEqual", val=" ")])),
    )
    excel_sheet(book, "Top", FilterColumn(colId=2, top10=Top10(top=False, percent=True, val=25)))
    excel_sheet(book, "Promedio", FilterColumn(colId=2, dynamicFilter=DynamicFilter(type="aboveAverage")))
    excel_sheet(book, "Periodo", FilterColumn(colId=3, dynamicFilter=DynamicFilter(type="M2")))
    excel_sheet(
        book,
        "Hasta",
        FilterColumn(
            colId=3, customFilters=CustomFilters(customFilter=[CustomFilter(operator="lessThanOrEqual", val="46037")])
        ),
    )  # 15/01/2026 como número de serie
    excel_sheet(book, "Relleno", FilterColumn(colId=0, colorFilter=ColorFilter(dxfId=fill)))
    excel_sheet(book, "Fuente", FilterColumn(colId=0, colorFilter=ColorFilter(dxfId=font, cellColor=False)))
    # Las fechas marcadas en «Filtrar por valores»: Excel las guarda agrupadas (enero de 2026 y el 6/12/2026).
    groups = [
        DateGroupItem(year=2026, month=1, dateTimeGrouping="month"),
        DateGroupItem(year=2026, month=12, day=6, dateTimeGrouping="day"),
    ]
    excel_sheet(book, "Fechas", FilterColumn(colId=3, filters=Filters(blank=True, dateGroupItem=groups)))
    # Por ícono todavía no: se avisa y sus filas siguen ocultas, a mano.
    excel_sheet(book, "Icono", FilterColumn(colId=2, iconFilter=IconFilter(iconSet="3Arrows", iconId=0)), hidden=(3,))
    out, sheets = imported(client, book)
    got = {name: s["auto_filter"]["columns"] for name, s in sheets.items()}
    assert got["Texto"] == {"0": custom(("contains", "ill"), ("not_begins", "Pi"))}
    assert got["Vacías"] == {"1": custom(("ne", ""))}
    assert got["Top"] == {"2": {"kind": "top", "n": 25, "percent": True, "bottom": True}}
    assert got["Promedio"] == {"2": {"kind": "average", "below": False}}
    assert got["Periodo"] == {"3": {"kind": "dynamic", "period": "m2"}}
    assert got["Hasta"] == {"3": custom(("le", "2026-01-15"))}  # fecha ISO: vale en cualquier libro
    assert got["Relleno"] == {"0": {"kind": "color", "by": "fill", "color": "#FDE2E1"}}
    assert got["Fuente"] == {"0": {"kind": "color", "by": "font", "color": "#1D4ED8"}}
    assert got["Fechas"]["3"]["kind"] == "values" and got["Fechas"]["3"]["blanks"] is True
    assert sorted(got["Fechas"]["3"]["items"]) == ["01/01/2026", "02/01/2026", "06/12/2026", "15/01/2026"]
    assert got["Icono"] == {}
    assert sheets["Icono"]["hidden_rows"] == [[2, 2]]
    assert warning(out["report"], "filter_criteria")["sheets"] == ["Icono"]


def test_a_filter_exported_to_xlsx_is_the_one_excel_writes_and_comes_back_the_same(client, tmp_path):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(
        client,
        wb,
        on(s1),
        col(s1, 1, values("Herramienta", "Otro")),
        col(s1, 2, {"kind": "top", "n": 3, "percent": False, "bottom": False}),
        col(s1, 3, custom(("ge", "01/01/2026"))),
        {"type": "hide", "sheet": s1, "axis": "row", "start": 10, "end": 10},
    )
    state = book_meta(client, wb)["sheets"][0]["auto_filter"]
    assert state["hidden"] == [[2, 6]]  # se ven Martillo (120) y Martillo (95)
    content = export(client, wb["id"]).content

    # Lo que Excel encuentra en el archivo.
    ws = load_workbook(__import__("io").BytesIO(content)).worksheets[0]
    assert ws.auto_filter.ref == "A1:E8"
    by_col = {fc.colId: fc for fc in ws.auto_filter.filterColumn}
    assert sorted(by_col) == [1, 2, 3]
    assert by_col[1].filters.filter == ["Herramienta", "Otro"]
    assert (by_col[2].top10.val, by_col[2].top10.top in (None, True)) == (3, True)
    rule = by_col[3].customFilters.customFilter[0]
    assert (rule.operator, rule.val) == ("greaterThanOrEqual", "46023")  # 01/01/2026 como número de serie
    assert [r for r in range(1, 13) if ws.row_dimensions[r].hidden] == [3, 4, 5, 6, 7, 11]

    # Y al volver a importarlo, el mismo filtro y las mismas filas a la vista.
    back = book_meta(client, upload(client, "Vuelta.xlsx", content)["workbook"])["sheets"][0]
    assert back["auto_filter"]["range"] == state["range"]
    assert back["auto_filter"]["hidden"] == state["hidden"]
    assert back["auto_filter"]["columns"]["1"] == state["columns"]["1"]
    assert back["auto_filter"]["columns"]["2"] == state["columns"]["2"]
    assert back["auto_filter"]["columns"]["3"] == custom(("ge", "2026-01-01"))
    assert back["hidden_rows"] == [[10, 10]]

    if SOFFICE is None:
        pytest.skip("LibreOffice no está instalado")
    # LibreOffice abre el archivo con su filtro y lo vuelve a guardar: REQUIEM lo lee igual.
    lo = libreoffice_convert(tmp_path, content, "Filtro.xlsx", "xlsx")
    again = book_meta(client, upload(client, "LibreOffice.xlsx", lo)["workbook"])["sheets"][0]
    assert again["auto_filter"]["range"] == state["range"]
    assert again["auto_filter"]["hidden"] == state["hidden"]
    assert again["auto_filter"]["columns"]["1"] == state["columns"]["1"]
    assert again["hidden_rows"] == [[10, 10]]


def test_import_into_the_open_workbook_keeps_the_filter_with_undo_and_warns_in_a_cell(client):
    client.register("ana@example.com")
    book = XWorkbook()
    excel_sheet(book, "Ventas", FilterColumn(colId=1, filters=Filters(filter=["Otro"])), hidden=(2, 3, 4, 6, 7))
    book.remove(book.worksheets[0])
    content = xlsx_bytes(book)
    wb, s1 = new_book(client, "Destino")
    out = import_into(client, wb, "Ventas.xlsx", content, mode="sheets", sheet=s1)
    added = next(s for s in out["sheets"] if s["name"] == "Ventas")
    assert added["auto_filter"]["hidden"] == [[1, 3], [5, 6]]
    assert added["hidden_rows"] == []
    undo = apply(client, wb, *out["inverse"], kind="undo")
    assert [s["name"] for s in undo["sheets"]] == ["Hoja 1"]
    redo = apply(client, wb, *undo["inverse"], kind="redo")
    assert next(s for s in redo["sheets"] if s["name"] == "Ventas")["auto_filter"]["hidden"] == [[1, 3], [5, 6]]
    # En la celda seleccionada se traen las celdas, no el filtro (como al pegar), y se avisa.
    here = import_into(client, wb, "Ventas.xlsx", content, mode="here", sheet=s1, r=0, c=0)
    assert warning(here["report"], "filters_here") is not None
    assert book_meta(client, wb)["sheets"][0]["auto_filter"] == {}
