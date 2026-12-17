"""REQUIEM Spreadsheet — fase 4: el esquema (Datos → Agrupar) viaja en XLSX y ODS.

XLSX guarda el nivel de cada fila y columna (`outlineLevel`), marca `collapsed` en la fila de resumen de un grupo
contraído y dice en `outlinePr` si los resúmenes van debajo y a la derecha. ODS anida `table:table-row-group` y
`table:table-column-group` (con `table:display="false"` si está contraído), como LibreOffice.
"""

import io
import zipfile

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.worksheet.properties import Outline

from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta
from tests.test_spreadsheet_outline import grp, toggle
from tests.test_spreadsheet_subtotals import fill, subtotal

# filas 2 a 7 (nivel 1) con 3 a 4 adentro (nivel 2, contraído); columnas B y C (nivel 1)
OUTLINE = {"rows": [[1, 1, 1], [2, 3, 2], [4, 6, 1]], "cols": [[1, 2, 1]], "rows_closed": [[2, 2]]}


def grouped_book(client):
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, *[(r, 0, f"Fila {r + 1}") for r in range(9)]))
    apply(client, wb, grp(s1, 1, 6), grp(s1, 2, 3), grp(s1, 1, 2, axis="col"))
    apply(client, wb, toggle(s1, 2, 2, True))
    return wb, s1


def first_sheet(client, wb):
    return book_meta(client, wb)["sheets"][0]


def test_xlsx_outline_like_excel_and_back(client):
    client.register("ana@example.com")
    wb, s1 = grouped_book(client)
    assert first_sheet(client, wb)["outline"] == OUTLINE
    content = export(client, wb["id"]).content
    ws = load_workbook(io.BytesIO(content)).worksheets[0]
    assert [ws.row_dimensions[r].outlineLevel for r in range(1, 10)] == [0, 1, 2, 2, 1, 1, 1, 0, 0]
    assert ws.row_dimensions[5].collapsed and not ws.row_dimensions[8].collapsed  # el resumen va debajo del grupo
    assert ws.row_dimensions[3].hidden and ws.row_dimensions[4].hidden and not ws.row_dimensions[2].hidden
    assert ws.column_dimensions["B"].outlineLevel == 1 and ws.column_dimensions["C"].outlineLevel == 1
    assert ws.sheet_format.outlineLevelRow == 2
    back = upload(client, "Esquema.xlsx", content)
    assert warning(back["report"], "groups") is None
    sheet = first_sheet(client, back["workbook"])
    assert sheet["outline"] == OUTLINE and sheet["hidden_rows"] == [[2, 3]]


def test_an_excel_outline_with_summaries_above_and_left(client):
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    for r in range(1, 8):
        ws.cell(row=r, column=1, value=r)
    for r in (3, 4, 5):
        ws.row_dimensions[r].outlineLevel = 1
    for r in (6, 7):
        ws.row_dimensions[r].outlineLevel = 1
        ws.row_dimensions[r].hidden = True
    ws.row_dimensions[6].outlineLevel = 2  # dentro del grupo, otro más
    ws.row_dimensions[7].outlineLevel = 2
    ws.row_dimensions[5].collapsed = True  # resumen arriba: el grupo contraído es el de debajo (6 y 7)
    ws.column_dimensions["D"].outlineLevel = 1
    ws.sheet_properties.outlinePr = Outline(summaryBelow=False, summaryRight=False)
    out = upload(client, "Excel.xlsx", xlsx_bytes(book))
    assert warning(out["report"], "groups") is None
    assert first_sheet(client, out["workbook"])["outline"] == {
        "rows": [[2, 4, 1], [5, 6, 2]],
        "cols": [[3, 3, 1]],
        "rows_closed": [[5, 2]],
        "below": False,
        "right": False,
    }
    # Y sale igual.
    ws2 = load_workbook(io.BytesIO(export(client, out["workbook"]["id"]).content)).worksheets[0]
    assert ws2.sheet_properties.outlinePr.summaryBelow is False and ws2.row_dimensions[5].collapsed
    assert [ws2.row_dimensions[r].outlineLevel for r in range(2, 9)] == [0, 1, 1, 1, 2, 2, 0]


def test_too_deep_an_outline_comes_without_groups_and_a_warning(client):
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    ws["A1"] = 1
    ws.row_dimensions[2].outlineLevel = 8  # Excel no pasa de 7
    out = upload(client, "Hondo.xlsx", xlsx_bytes(book))
    assert warning(out["report"], "groups")["count"] == 1
    assert first_sheet(client, out["workbook"])["outline"] == {}


def test_ods_outline_like_libreoffice_and_back(client):
    client.register("ana@example.com")
    wb, _s1 = grouped_book(client)
    content = export(client, wb["id"], "ods").content
    xml = zipfile.ZipFile(io.BytesIO(content)).read("content.xml").decode()
    assert xml.count("<table:table-row-group") == 2 and xml.count("<table:table-column-group") == 1
    assert xml.count('<table:table-row-group table:display="false">') == 1
    assert xml.index("<table:table-row-group>") < xml.index('<table:table-row-group table:display="false">')
    back = upload(client, "Esquema.ods", content)
    assert warning(back["report"], "groups") is None
    sheet = first_sheet(client, back["workbook"])
    assert sheet["outline"] == OUTLINE and sheet["hidden_rows"] == [[2, 3]]


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
@pytest.mark.parametrize(("ours", "theirs"), [("xlsx", "ods"), ("ods", "xlsx"), ("xlsx", "xls")])
def test_libreoffice_keeps_our_outline(client, tmp_path, ours, theirs):
    client.register("ana@example.com")
    wb, _s1 = grouped_book(client)
    content = export(client, wb["id"], ours).content
    converted = libreoffice_convert(tmp_path, content, f"Esquema.{ours}", theirs)
    back = upload(client, f"Esquema.{theirs}", converted)
    assert warning(back["report"], "groups") is None
    sheet = first_sheet(client, back["workbook"])
    assert sheet["outline"] == OUTLINE and sheet["hidden_rows"] == [[2, 3]]


def test_subtotals_go_to_xlsx_as_excel_writes_them(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    fill(client, wb, s1)
    apply(client, wb, subtotal(s1, (0, 0, 5, 2)))
    ws = load_workbook(io.BytesIO(export(client, wb["id"]).content)).worksheets[0]
    assert ws["A4"].value == "Total Norte" and ws["C4"].value == "=SUBTOTAL(9,C2:C3)"
    assert ws["C10"].value == "=SUBTOTAL(9,C2:C9)" and ws["A10"].font.b
    assert [ws.row_dimensions[r].outlineLevel for r in range(1, 11)] == [0, 2, 2, 1, 2, 2, 1, 2, 1, 0]
