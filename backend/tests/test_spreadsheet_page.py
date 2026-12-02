"""REQUIEM Spreadsheet — fase 3: configuración de página (Diseño de página) para imprimir o guardar como PDF.

Es una operación más (con deshacer), se ajusta al insertar o eliminar filas y columnas como en Excel, se copia al
duplicar la hoja y viaja en XLSX (Excel y LibreOffice la usan al imprimir).
"""

import io

import pytest
from openpyxl import load_workbook

from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload


def setup_op(sheet, **setup):
    return {"type": "page_setup", "sheet": sheet, "setup": setup}


def meta(client, wb, sheet):
    return next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == sheet)


FULL = {
    "orientation": "landscape",
    "paper": "a4",
    "margins": {"top": 1, "bottom": 1, "left": 0.5, "right": 0.5, "header": 0.4, "footer": 0.4},
    "fit": True,
    "fit_width": 1,
    "fit_height": 0,
    "print_area": [0, 0, 19, 3],
    "title_rows": [0, 0],
    "gridlines": True,
    "center_h": True,
    "header": {"left": "&A", "center": "Ventas & más", "right": "&D"},
    "footer": {"center": "Página &P de &N"},
    "row_breaks": [10],
}


def test_page_setup_is_an_undoable_change(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    assert meta(client, wb, s1)["page_setup"] == {}  # predeterminada: carta vertical, márgenes normales, 100 %
    out = apply(client, wb, setup_op(s1, **FULL))
    got = meta(client, wb, s1)["page_setup"]
    assert got["orientation"] == "landscape" and got["paper"] == "a4" and got["fit"] is True
    assert got["print_area"] == [0, 0, 19, 3] and got["title_rows"] == [0, 0] and got["row_breaks"] == [10]
    assert got["header"] == {"left": "&A", "center": "Ventas & más", "right": "&D"}
    assert got["footer"] == {"center": "Página &P de &N"}  # solo lo distinto a lo predeterminado
    assert got["margins"] == {"top": 1, "bottom": 1, "left": 0.5, "right": 0.5, "header": 0.4, "footer": 0.4}
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert history[0]["kind"] == "page"
    apply(client, wb, *out["inverse"], kind="undo")
    assert meta(client, wb, s1)["page_setup"] == {}
    # Errores: área fuera de la hoja, márgenes que no dejan espacio, valores inválidos; un Observador no puede.
    assert apply(client, wb, setup_op(s1, print_area=[0, 0, 5000, 3]), status=422)["error"]["code"] == (
        "sheet.invalid_range"
    )
    too_wide = {"margins": {"left": 4.5, "right": 4.5}}
    assert apply(client, wb, setup_op(s1, **too_wide), status=422)["error"]["code"] == "request.invalid"
    assert apply(client, wb, setup_op(s1, scale=5), status=422)["error"]["code"] == "request.invalid"
    assert apply(client, wb, setup_op(s1, paper="carta"), status=422)["error"]["code"] == "request.invalid"
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    org = client.get("/api/auth/me").json()["active_organization"]["id"]
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org})
    r = viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [setup_op(s1, orientation="landscape")]})
    assert r.status_code == 403


def test_rows_and_columns_move_the_print_area_titles_and_breaks(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        setup_op(
            s1, print_area=[2, 1, 20, 5], title_rows=[2, 3], title_cols=[1, 1], row_breaks=[10, 15], col_breaks=[4]
        ),
    )
    ins = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    got = meta(client, wb, s1)["page_setup"]
    assert got["print_area"] == [4, 1, 22, 5] and got["title_rows"] == [4, 5] and got["row_breaks"] == [12, 17]
    apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 1, "count": 1})
    got = meta(client, wb, s1)["page_setup"]
    assert got["print_area"] == [4, 1, 22, 4] and "title_cols" not in got and got["col_breaks"] == [3]
    dele = apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 4, "count": 3})
    got = meta(client, wb, s1)["page_setup"]
    assert got["print_area"] == [4, 1, 19, 4] and "title_rows" not in got and got["row_breaks"] == [9, 14]
    apply(client, wb, *dele["inverse"], kind="undo")
    assert meta(client, wb, s1)["page_setup"]["title_rows"] == [4, 5]
    # La copia de una hoja lleva su configuración de página.
    copy = apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})["new_sheet"]
    assert meta(client, wb, copy)["page_setup"] == meta(client, wb, s1)["page_setup"]
    assert ins["inverse"][0]["type"] == "delete_rows"


def test_page_setup_travels_through_xlsx(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Reporte")
    apply(client, wb, put(s1, *[(r, 0, str(r)) for r in range(30)]), setup_op(s1, **FULL))
    x = load_workbook(io.BytesIO(export(client, wb["id"]).content))
    ws = x["Hoja 1"]
    assert ws.page_setup.orientation == "landscape" and int(ws.page_setup.paperSize) == 9  # A4
    assert (
        ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0
    )
    assert ws.page_margins.top == 1 and ws.page_margins.left == 0.5 and ws.page_margins.header == 0.4
    assert ws.print_area == "'Hoja 1'!$A$1:$D$20" and ws.print_title_rows == "$1:$1"
    assert ws.oddHeader.left.text == "&A" and ws.oddHeader.center.text == "Ventas & más"
    assert ws.oddFooter.center.text == "Página &P de &N"
    assert (
        [b.id for b in ws.row_breaks.brk] == [10] and ws.print_options.gridLines and ws.print_options.horizontalCentered
    )
    again = upload(client, "Reporte.xlsx", export(client, wb["id"]).content)
    assert again["workbook"]["sheets"][0]["page_setup"] == meta(client, wb, s1)["page_setup"]
    assert not any(w["code"] == "print_settings" for w in again["report"]["warnings"])


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_keeps_our_page_setup(client, tmp_path):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Reporte")
    apply(client, wb, put(s1, (0, 0, "x")), setup_op(s1, **FULL))
    theirs = libreoffice_convert(tmp_path, export(client, wb["id"]).content, "Reporte.xlsx", "xlsx")
    ws = load_workbook(io.BytesIO(theirs))["Hoja 1"]
    assert ws.page_setup.orientation == "landscape" and int(ws.page_setup.paperSize) == 9
    assert ws.print_area == "'Hoja 1'!$A$1:$D$20" and ws.print_title_rows == "$1:$1"
    assert "Página" in (ws.oddFooter.center.text or "")
