"""REQUIEM Spreadsheet — fase 4: subíndice y superíndice, orientación del texto y «Reducir hasta ajustar».

Son propiedades del formato de la celda (como en Excel: el subíndice de «Formato de celdas › Fuente» se aplica a toda
la celda). Se prueban el formato, la conversión con el «textRotation» de Excel y la ida y vuelta con XLSX, ODS,
XML 2003, HTML y .xls; con LibreOffice (si está instalado) se comprueba que otro programa los lee y los escribe igual.
"""

import io
import zipfile

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font

from app.sheets.styles import excel_rotation, from_excel_rotation
from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes

LAYOUT = {
    (0, 0): {"ts": "super"},
    (1, 0): {"ts": "sub", "b": True},
    (0, 1): {"rot": 45},
    (1, 1): {"rot": -30},
    (2, 1): {"rot": 90},
    (3, 1): {"rot": -90},
    (0, 2): {"vt": True},
    (1, 2): {"sh": True},
    (2, 2): {"sh": True, "rot": 15},
}


def style(sheet, r, c, patch):
    return {"type": "style", "sheet": sheet, "ranges": [[r, c, r, c]], "patch": patch}


def layout_book(client):
    wb, s1 = new_book(client, "Rotulos")
    texts = [(r, c, f"Texto {r + 1}-{c + 1}") for r, c in LAYOUT]
    apply(client, wb, put(s1, *texts), *[style(s1, r, c, patch) for (r, c), patch in LAYOUT.items()])
    return wb, s1


def layout_of(client, wb, sheet):
    got = cells(client, wb, sheet)
    return {key: got[key].get("s") for key in LAYOUT}


def test_text_layout_is_part_of_the_cell_format(client):
    client.register("ana@example.com")
    wb, s1 = layout_book(client)
    assert layout_of(client, wb, s1) == LAYOUT
    # Girado y vertical son una sola propiedad (como el «textRotation» de Excel): gana la última que se pide.
    out = apply(client, wb, style(s1, 0, 1, {"vt": True}))
    assert cells(client, wb, s1)[(0, 1)]["s"] == {"vt": True}
    apply(client, wb, style(s1, 0, 1, {"rot": -45}))
    assert cells(client, wb, s1)[(0, 1)]["s"] == {"rot": -45}
    # 0 grados es «sin girar»; «false» quita el subíndice o el ajuste.
    apply(client, wb, style(s1, 0, 1, {"rot": 0}), style(s1, 1, 0, {"ts": None}), style(s1, 1, 2, {"sh": False}))
    got = cells(client, wb, s1)
    assert "s" not in got[(0, 1)] or not got[(0, 1)]["s"]
    assert got[(1, 0)]["s"] == {"b": True} and not got[(1, 2)].get("s")
    apply(client, wb, *out["inverse"], kind="undo")
    assert cells(client, wb, s1)[(0, 1)]["s"] == {"rot": 45}
    # Fuera de rango o con valores inventados: se rechaza sin tocar nada.
    for patch in ({"rot": 91}, {"rot": -91}, {"ts": "middle"}, {"vt": "quizás"}, {"sh": 3}):
        bad = apply(client, wb, style(s1, 5, 5, patch), status=422)
        assert bad["error"]["code"] == "request.invalid", patch
    assert (5, 5) not in cells(client, wb, s1)


@pytest.mark.parametrize(
    ("excel", "requiem"),
    [
        (0, {}),
        (45, {"rot": 45}),
        (90, {"rot": 90}),
        (91, {"rot": -1}),
        (135, {"rot": -45}),
        (180, {"rot": -90}),
        (255, {"vt": True}),
        (200, {}),
    ],
)
def test_excel_text_rotation_codes(excel, requiem):
    assert from_excel_rotation(excel) == requiem
    if requiem:
        assert excel_rotation(requiem) == excel


def test_xlsx_keeps_text_layout_both_ways(client):
    client.register("ana@example.com")
    wb, s1 = layout_book(client)
    content = export(client, wb["id"]).content
    ws = load_workbook(io.BytesIO(content)).worksheets[0]
    assert ws["A1"].font.vertAlign == "superscript" and ws["A2"].font.vertAlign == "subscript" and ws["A2"].font.b
    rotations = {a: ws[a].alignment.textRotation for a in ("B1", "B2", "B3", "B4", "C1", "C3")}
    assert rotations == {"B1": 45, "B2": 120, "B3": 90, "B4": 180, "C1": 255, "C3": 15}
    assert ws["C2"].alignment.shrinkToFit and ws["C3"].alignment.shrinkToFit and not ws["B1"].alignment.shrinkToFit
    back = upload(client, "Rotulos.xlsx", content)
    assert not warning(back["report"], "rotation")
    assert layout_of(client, back["workbook"], back["workbook"]["sheets"][0]["id"]) == LAYOUT


def test_xlsx_from_excel_with_text_turned_down_and_stacked(client):
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    ws.title = "Excel"
    for addr, rotation in (("A1", 135), ("A2", 180), ("A3", 255), ("A4", 60)):
        ws[addr] = addr
        ws[addr].alignment = Alignment(textRotation=rotation)
    ws["B1"], ws["B2"], ws["B3"] = "x2", "H2O", "Un texto que no cabe"
    ws["B1"].font = Font(vertAlign="superscript")
    ws["B2"].font = Font(vertAlign="subscript", italic=True)
    ws["B3"].alignment = Alignment(shrink_to_fit=True, horizontal="center")
    got = upload(client, "Excel.xlsx", xlsx_bytes(book))
    assert not warning(got["report"], "rotation") and not warning(got["report"], "shrink")
    c = cells(client, got["workbook"], got["workbook"]["sheets"][0]["id"])
    assert [c[(r, 0)]["s"] for r in range(4)] == [{"rot": -45}, {"rot": -90}, {"vt": True}, {"rot": 60}]
    assert c[(0, 1)]["s"] == {"ts": "super"} and c[(1, 1)]["s"] == {"ts": "sub", "i": True}
    assert c[(2, 1)]["s"] == {"sh": True, "ha": "center"}


def test_ods_xml2003_and_html_keep_text_layout(client):
    client.register("ana@example.com")
    wb, _s1 = layout_book(client)
    ods = export(client, wb["id"], "ods").content
    with zipfile.ZipFile(io.BytesIO(ods)) as z:
        content = z.read("content.xml").decode()
    for attr in (
        'style:rotation-angle="45"',
        'style:rotation-angle="330"',
        'style:rotation-angle="270"',
        'style:direction="ttb"',
        'style:shrink-to-fit="true"',
        'style:text-position="super 58%"',
        'style:text-position="sub 58%"',
    ):
        assert attr in content, attr
    back = upload(client, "Rotulos.ods", ods)
    assert layout_of(client, back["workbook"], back["workbook"]["sheets"][0]["id"]) == LAYOUT

    xml = export(client, wb["id"], "xml").content.decode()
    for attr in ('ss:Rotate="45"', 'ss:Rotate="-30"', 'ss:VerticalText="1"', 'ss:ShrinkToFit="1"'):
        assert attr in xml, attr
    assert 'ss:VerticalAlign="Superscript"' in xml and 'ss:VerticalAlign="Subscript"' in xml
    back = upload(client, "Rotulos.xml", xml.encode())
    assert layout_of(client, back["workbook"], back["workbook"]["sheets"][0]["id"]) == LAYOUT

    page = export(client, wb["id"], "html").content.decode()
    assert "<sup>Texto 1-1</sup>" in page and "<sub>Texto 2-1</sub>" in page
    assert '<span style="display:inline-block;transform:rotate(-45deg)">Texto 1-2</span>' in page
    assert '<span style="display:inline-block;transform:rotate(30deg)">Texto 2-2</span>' in page
    assert "writing-mode:vertical-rl;text-orientation:upright" in page


def test_ods_text_turned_upside_down_is_reported(client):
    client.register("ana@example.com")
    wb, _s1 = layout_book(client)
    source = io.BytesIO(export(client, wb["id"], "ods").content)
    target = io.BytesIO()
    with zipfile.ZipFile(source) as z, zipfile.ZipFile(target, "w") as out:
        for item in z.infolist():
            data = z.read(item.filename)
            if item.filename == "content.xml":
                data = data.replace(b'style:rotation-angle="45"', b'style:rotation-angle="180deg"')
                data = data.replace(b'style:rotation-angle="330"', b'style:rotation-angle="-0.5236rad"')
            out.writestr(item, data)
    got = upload(client, "Rotulos.ods", target.getvalue())
    assert warning(got["report"], "rotation")["count"] >= 1  # 180°: Excel y REQUIEM giran de -90° a 90°
    c = cells(client, got["workbook"], got["workbook"]["sheets"][0]["id"])
    assert not c[(0, 1)].get("s") and c[(1, 1)]["s"] == {"rot": -30}


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_reads_and_writes_text_layout(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1 = layout_book(client)
    # LibreOffice no tiene subíndice o superíndice para toda la celda (lo convierte en texto con formato dentro de
    # la celda), así que aquí se comprueban el giro, el texto vertical y «Reducir hasta ajustar». Además fija la
    # alineación «General» del texto girado en izquierda o derecha, según el ángulo, para verlo como en Excel.
    want = {key: {k: v for k, v in st.items() if k not in ("ts", "ha")} or None for key, st in LAYOUT.items()}

    def turned(book):
        got = layout_of(client, book, book["sheets"][0]["id"])
        return {key: {k: v for k, v in (st or {}).items() if k not in ("ts", "ha")} or None for key, st in got.items()}

    # Nuestro XLSX abierto por LibreOffice y guardado como ODS, y nuestro ODS guardado como XLSX.
    lo_ods = libreoffice_convert(tmp_path / "a", export(client, wb["id"]).content, "Rotulos.xlsx", "ods")
    assert turned(upload(client, "Rotulos LibreOffice.ods", lo_ods)["workbook"]) == want
    lo_xlsx = libreoffice_convert(tmp_path / "b", export(client, wb["id"], "ods").content, "Rotulos.ods", "xlsx")
    ws = load_workbook(io.BytesIO(lo_xlsx)).worksheets[0]
    assert ws["B1"].alignment.textRotation == 45 and ws["B2"].alignment.textRotation == 120
    assert ws["C1"].alignment.textRotation == 255 and ws["C2"].alignment.shrinkToFit
    assert turned(upload(client, "Rotulos LibreOffice.xlsx", lo_xlsx)["workbook"]) == want
    # Excel 97-2003 (.xls) escrito por LibreOffice.
    xls = libreoffice_convert(tmp_path / "c", export(client, wb["id"]).content, "Rotulos.xlsx", "xls")
    assert turned(upload(client, "Rotulos.xls", xls)["workbook"]) == want
