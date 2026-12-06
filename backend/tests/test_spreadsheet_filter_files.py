"""REQUIEM Spreadsheet — fase 4: el filtro automático viaja en XLSX y en ODS (importar y exportar).

Excel guarda el rango, un criterio por columna y, aparte, las filas ocultas (las del filtro junto con las ocultas a
mano). Al importar, las filas ocultas en el archivo que el criterio también oculta son del filtro y las demás quedan
ocultas a mano: la hoja se ve igual que en Excel. LibreOffice (ODS) guarda las condiciones unidas con «y» y «o» y marca
qué filas oculta el filtro: se respetan tal cual.
"""

import io
import re
import zipfile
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


# ---- ODS


def ods_patched(content: bytes, ranges: str, marks: dict[int, str]) -> bytes:
    """El ODS de REQUIEM con otros rangos de base de datos (como los escribe LibreOffice) y la visibilidad de algunas
    filas cambiada (fila → «filter» o «collapse»; las filas de la hoja se escriben una por una)."""
    src = zipfile.ZipFile(io.BytesIO(content))
    xml = src.read("content.xml").decode()
    xml = re.sub(r"<table:database-ranges>.*?</table:database-ranges>", "", xml)
    xml = xml.replace(
        "</office:spreadsheet>", f"<table:database-ranges>{ranges}</table:database-ranges></office:spreadsheet>"
    )
    rows = xml.split("<table:table-row ")
    for r, mark in marks.items():
        tag, rest = rows[r + 1].split(">", 1)
        tag = re.sub(r' table:visibility="\w+"', "", tag)
        rows[r + 1] = f'{tag} table:visibility="{mark}">{rest}'
    xml = "<table:table-row ".join(rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            data = xml.encode() if info.filename == "content.xml" else src.read(info.filename)
            z.writestr(info, data, compress_type=zipfile.ZIP_STORED if info.filename == "mimetype" else None)
    return out.getvalue()


def db_range(body: str, name: str = "__Anonymous_Sheet_DB__0", buttons: bool = True) -> str:
    flags = ' table:display-filter-buttons="true"' if buttons else ""
    return (
        f'<table:database-range table:name="{name}" table:target-range-address="&apos;Hoja 1&apos;.A1:&apos;Hoja 1&apos;.E8"'
        f"{flags}><table:filter>{body}</table:filter></table:database-range>"
    )


def cond(field: int, op: str, value: str = "", extra: str = "", items: tuple[str, ...] = ()) -> str:
    attrs = f'{extra} table:value="{value}" table:operator="{op}" table:field-number="{field}"'
    if not items:
        return f"<table:filter-condition{attrs}/>"
    body = "".join(f'<table:filter-set-item table:value="{x}"/>' for x in items)
    return f"<table:filter-condition{attrs}>{body}</table:filter-condition>"


def test_an_ods_filter_from_libreoffice_comes_with_its_criteria_and_the_rows_it_filtered(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 9, "end": 9})
    base = export(client, wb["id"], "ods").content
    herramienta = cond(1, "=", "Herramienta", items=("Herramienta", "Otro"))
    # Categoría Herramienta u Otro, y Precio > 50 o vacío: LibreOffice lo guarda repartido, (A y B) o (A y C).
    sum_of_products = (
        f"<table:filter-or><table:filter-and>{herramienta}{cond(2, '&gt;', '50')}</table:filter-and>"
        f"<table:filter-and>{herramienta}{cond(2, 'empty', extra=' table:data-type="number"')}</table:filter-and>"
        "</table:filter-or>"
    )
    # Filtradas: Clavos, Ñandú, nube y árbol (3 a 6); la 7 está oculta a mano y la 9 (fuera del rango) también.
    content = ods_patched(
        base,
        db_range(sum_of_products),
        {3: "filter", 4: "filter", 5: "filter", 6: "filter", 7: "collapse", 9: "filter"},
    )
    out = upload(client, "LibreOffice.ods", content)
    sheet = book_meta(client, out["workbook"])["sheets"][0]
    assert sheet["auto_filter"] == {
        "range": [0, 0, 7, 4],
        "columns": {"1": values("Herramienta", "Otro"), "2": custom(("gt", "50"), ("eq", ""), any_=True)},
        "hidden": [[3, 6]],
    }
    assert sheet["hidden_rows"] == [[7, 7], [9, 9]]
    assert out["report"]["warnings"] == []

    # Lo que REQUIEM no tiene se avisa y el resto llega: una expresión regular, una «o» entre columnas distintas, un
    # segundo filtro en la hoja y un filtro estándar sin botones. Las filas filtradas siguen siéndolo.
    regex = f"<table:filter-and>{cond(0, 'match', '^M')}{cond(1, '=', 'Herramienta')}{cond(3, '!empty', extra=' table:data-type="number"')}</table:filter-and>"
    across = f"<table:filter-or>{cond(1, '=', 'Otro')}{cond(2, '&gt;', '100')}</table:filter-or>"
    cases = {
        "regex": (db_range(regex), {"1": custom(("eq", "Herramienta")), "3": custom(("ne", ""))}, "filter_criteria"),
        "across": (db_range(across), {}, "filter_criteria"),
        "extra": (
            db_range(across, "Otro") + db_range(regex) + db_range(across, "Estándar", buttons=False),
            {"1": custom(("eq", "Herramienta")), "3": custom(("ne", ""))},
            "filters",
        ),
    }
    for name, (ranges, columns, code) in cases.items():
        out = upload(client, f"{name}.ods", ods_patched(base, ranges, {4: "filter"}))
        sheet = book_meta(client, out["workbook"])["sheets"][0]
        assert sheet["auto_filter"]["columns"] == columns, name
        assert sheet["auto_filter"]["hidden"] == [[4, 4]], name
        assert warning(out["report"], code) is not None, name


def test_a_filter_exported_to_ods_is_the_one_libreoffice_writes_and_comes_back_the_same(client, tmp_path):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(
        client,
        wb,
        on(s1),
        col(s1, 0, custom(("begins", "M"), ("ends", "a"), any_=True)),
        col(s1, 1, values("Herramienta", "Material")),
        col(s1, 2, custom(("ne", ""))),
        col(s1, 3, custom(("ge", "01/01/2026"), ("le", "31/12/2026"))),
        {"type": "hide", "sheet": s1, "axis": "row", "start": 10, "end": 10},
    )
    state = book_meta(client, wb)["sheets"][0]["auto_filter"]
    assert state["hidden"] == [[3, 6]]  # se ven Martillo, Pinza y Martillo
    content = export(client, wb["id"], "ods").content
    xml = zipfile.ZipFile(io.BytesIO(content)).read("content.xml").decode()
    # Como LibreOffice: «o» de una columna repartida entre las demás, valores elegidos, «no vacías», fechas como
    # número de serie, comodines como Excel y las filas filtradas aparte de las ocultas a mano.
    assert 'table:use-wildcards="true"' in xml and 'table:case-sensitive="false"' in xml
    ranges = re.search(r"<table:database-ranges>(.*)</table:database-ranges>", xml).group(1)
    assert ranges.startswith(
        '<table:database-range table:name="__Anonymous_Sheet_DB__0" '
        "table:target-range-address=\"'Hoja 1'.A1:'Hoja 1'.E8\" table:display-filter-buttons=\"true\"><table:filter><table:filter-or><table:filter-and>"
    )
    assert ranges.count("<table:filter-and>") == 2
    assert ranges.count('<table:filter-set-item table:value="Material"/>') == 2
    assert (
        'table:operator="begins-with" table:value="M"' in ranges
        and 'table:operator="ends-with" table:value="a"' in ranges
    )
    assert 'table:operator="!=" table:value=""' in ranges
    assert (
        'table:operator="&gt;=" table:value="46023"' in ranges
        and 'table:operator="&lt;=" table:value="46387"' in ranges
    )
    assert re.findall(r'table:visibility="(\w+)"', xml) == ["filter"] * 4 + ["collapse"]

    back = book_meta(client, upload(client, "Vuelta.ods", content)["workbook"])["sheets"][0]
    dates = custom(("ge", "2026-01-01"), ("le", "2026-12-31"))
    assert back["auto_filter"] == {**state, "columns": {**state["columns"], "3": dates}}
    assert back["hidden_rows"] == [[10, 10]]

    # Promedio y periodos no existen en LibreOffice: no se escriben, pero sus filas siguen filtradas.
    wb2, s2 = shop(client)
    apply(
        client,
        wb2,
        on(s2),
        col(s2, 0, {"kind": "color", "by": "fill", "color": "#FF0000"}),
        col(s2, 2, {"kind": "average", "below": True}),
    )
    state2 = book_meta(client, wb2)["sheets"][0]["auto_filter"]
    content2 = export(client, wb2["id"], "ods").content
    xml2 = zipfile.ZipFile(io.BytesIO(content2)).read("content.xml").decode()
    assert 'table:operator="=" table:value="#ff0000" loext:data-type="background-color"' in xml2
    assert "average" not in xml2.lower()
    back2 = book_meta(client, upload(client, "Color.ods", content2)["workbook"])["sheets"][0]
    assert back2["auto_filter"]["columns"] == {"0": state2["columns"]["0"]}
    assert back2["auto_filter"]["hidden"] == state2["hidden"]

    if SOFFICE is None:
        pytest.skip("LibreOffice no está instalado")
    # LibreOffice abre el filtro de REQUIEM y lo vuelve a guardar igual.
    lo = libreoffice_convert(tmp_path, content, "Filtro.ods", "ods")
    again = book_meta(client, upload(client, "LibreOffice.ods", lo)["workbook"])["sheets"][0]
    assert again["auto_filter"] == back["auto_filter"]
    assert again["hidden_rows"] == [[10, 10]]


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_the_ods_libreoffice_writes_from_an_excel_filter_is_understood(client, tmp_path):
    client.register("ana@example.com")
    book = XWorkbook()
    fill = book._differential_styles.add(
        DifferentialStyle(fill=PatternFill(patternType="solid", fgColor="FFFDE2E1", bgColor="FFFDE2E1"))
    )
    rules = [CustomFilter(operator="equal", val="*ill*"), CustomFilter(operator="notEqual", val="Pi*")]
    excel_sheet(book, "Texto", FilterColumn(colId=0, customFilters=CustomFilters(_and=True, customFilter=rules)))
    excel_sheet(book, "Inferior", FilterColumn(colId=2, top10=Top10(top=False, percent=True, val=25)))
    excel_sheet(book, "Relleno", FilterColumn(colId=0, colorFilter=ColorFilter(dxfId=fill)))
    groups = [DateGroupItem(year=2026, month=1, dateTimeGrouping="month")]
    excel_sheet(book, "Fechas", FilterColumn(colId=3, filters=Filters(dateGroupItem=groups)), hidden=(3, 4, 6, 8))
    book.remove(book.worksheets[0])
    ods = libreoffice_convert(tmp_path, xlsx_bytes(book), "Filtros.xlsx", "ods")
    out = upload(client, "Filtros.ods", ods)
    sheets = {s["name"]: s for s in book_meta(client, out["workbook"])["sheets"]}
    got = {name: s["auto_filter"]["columns"] for name, s in sheets.items()}
    assert got["Texto"] == {"0": custom(("contains", "ill"), ("not_begins", "Pi"))}
    assert got["Inferior"] == {"2": {"kind": "top", "n": 25, "percent": True, "bottom": True}}
    assert got["Relleno"] == {"0": {"kind": "color", "by": "fill", "color": "#FDE2E1"}}
    # Las fechas elegidas llegan en ISO y se vuelven las fechas de la columna como se ven.
    assert got["Fechas"]["3"]["kind"] == "values"
    assert sorted(got["Fechas"]["3"]["items"]) == ["01/01/2026", "02/01/2026", "15/01/2026"]
    assert sheets["Fechas"]["auto_filter"]["hidden"] == [[2, 3], [5, 5], [7, 7]]
    assert sheets["Fechas"]["hidden_rows"] == []
