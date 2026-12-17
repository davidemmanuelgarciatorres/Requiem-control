"""REQUIEM Spreadsheet — fase 4: los hipervínculos viajan en XLSX, ODS, XML de Excel 2003 y XLS, y salen en HTML.

XLSX los guarda aparte del formato (`<hyperlinks>`, con la dirección en las relaciones de la hoja y el lugar del
libro en `location`); ODS, como LibreOffice, con el texto dentro de `<text:a>`; XML de Excel 2003 en `ss:HRef`. Las
direcciones que no se abren sin riesgo (archivos de la computadora, programas) llegan como texto, con un aviso.
"""

import io
import zipfile

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.worksheet.hyperlink import Hyperlink

from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta
from tests.test_spreadsheet_links import link

LINKS = {
    (0, 0): {"u": "https://ejemplo.com/precios?x=1", "t": "Lista de precios"},
    (1, 0): {"l": "'Mi hoja'!B3:C4", "t": "Al resumen"},
    (2, 0): {"u": "mailto:ana@ejemplo.com?subject=Hola"},
    (3, 0): {"u": "https://n.mx"},
    (4, 0): {"l": "Ventas"},
}
LOOK = {"fc": "#0563C1", "u": "single"}


def linked_book(client):
    wb, s1 = new_book(client)
    apply(client, wb, {"type": "sheet_add", "name": "Mi hoja"})
    apply(client, wb, put(s1, (0, 0, "Precios"), (1, 0, "Resumen"), (2, 0, "Escríbenos"), (3, 0, "42"), (4, 0, "Ir")))
    apply(client, wb, *[link(s1, (r, c, r, c), target=t) for (r, c), t in LINKS.items()])
    return wb, s1


def links_of(client, wb, rows=5):
    sheet = book_meta(client, wb)["sheets"][0]["id"]
    got = cells(client, wb, sheet, (0, 0, rows - 1, 0))
    return {k: (v.get("s") or {}).get("lk") for k, v in got.items()}, {k: v.get("v") for k, v in got.items()}


def zip_text(content: bytes, part: str) -> str:
    return zipfile.ZipFile(io.BytesIO(content)).read(part).decode()


def test_xlsx_links_like_excel_and_back(client):
    client.register("ana@example.com")
    wb, _s1 = linked_book(client)
    content = export(client, wb["id"]).content
    ws = load_workbook(io.BytesIO(content)).worksheets[0]
    got = {(r, 0): ws.cell(row=r + 1, column=1).hyperlink for r in range(5)}
    assert got[(0, 0)].target == "https://ejemplo.com/precios?x=1" and got[(0, 0)].tooltip == "Lista de precios"
    assert got[(1, 0)].location == "'Mi hoja'!B3:C4" and got[(1, 0)].target is None
    assert ws["A1"].font.color.rgb[-6:] == "0563C1" and ws["A1"].font.underline == "single"
    rels = zip_text(content, "xl/worksheets/_rels/sheet1.xml.rels")
    assert 'TargetMode="External"' in rels and "https://n.mx" in rels

    back = upload(client, "Ligas.xlsx", content)
    assert warning(back["report"], "hyperlinks") is None
    lks, vals = links_of(client, back["workbook"])
    assert lks == LINKS
    assert vals[(3, 0)] == {"t": "n", "v": 42}  # un número con vínculo sigue siendo número


def test_xlsx_from_excel_keeps_safe_links_and_warns_about_files_and_programs(client):
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    rows = [
        ("Sección", Hyperlink(ref="A1", target="https://x.mx/guia", location="pagos", tooltip="Ver")),
        ("Archivo", Hyperlink(ref="A2", target="file:///C:/Users/ana/datos.xlsx")),
        ("Relativo", Hyperlink(ref="A3", target="datos.xlsx")),
        ("Programa", Hyperlink(ref="A4", target="javascript:alert(1)")),
        ("Aquí", Hyperlink(ref="A5", location="Sheet!C9")),
    ]
    for i, (text, h) in enumerate(rows, start=1):
        ws.cell(row=i, column=1, value=text).hyperlink = h
    out = upload(client, "Excel.xlsx", xlsx_bytes(book))
    assert warning(out["report"], "hyperlinks")["count"] == 3
    lks, vals = links_of(client, out["workbook"])
    assert lks == {
        (0, 0): {"u": "https://x.mx/guia#pagos", "t": "Ver"},
        (1, 0): None,
        (2, 0): None,
        (3, 0): None,
        (4, 0): {"l": "Sheet!C9"},
    }
    assert vals[(1, 0)] == {"t": "s", "v": "Archivo"}  # el texto se queda


def test_ods_links_like_libreoffice_and_back(client):
    client.register("ana@example.com")
    wb, _s1 = linked_book(client)
    content = export(client, wb["id"], "ods").content
    xml = zip_text(content, "content.xml")
    assert (
        '<text:a xlink:href="https://ejemplo.com/precios?x=1" xlink:type="simple" office:title="Lista de precios">'
        in xml
    )
    assert "xlink:href=\"#'Mi hoja'.B3:C4\"" in xml and 'xlink:href="#Ventas"' in xml
    back = upload(client, "Ligas.ods", content)
    assert warning(back["report"], "hyperlinks") is None
    lks, vals = links_of(client, back["workbook"])
    assert lks == LINKS and vals[(3, 0)] == {"t": "n", "v": 42}


def test_excel_2003_xml_and_html(client):
    client.register("ana@example.com")
    wb, _s1 = linked_book(client)
    xml = export(client, wb["id"], "xml").content.decode()
    assert 'ss:HRef="https://ejemplo.com/precios?x=1" ss:HRefScreenTip="Lista de precios"' in xml
    assert "ss:HRef=\"#'Mi hoja'!B3:C4\"" in xml
    back = upload(client, "Ligas.xml", xml.encode())
    assert links_of(client, back["workbook"])[0] == LINKS

    html = export(client, wb["id"], "html").content.decode()
    assert '<a href="https://ejemplo.com/precios?x=1" title="Lista de precios" rel="noopener noreferrer">' in html
    assert html.count("<a href") == 3  # los lugares del libro no son páginas: van como texto


def test_a_web_page_brings_its_full_safe_links(client):
    client.register("ana@example.com")
    page = (
        "<html><body><table>"
        '<tr><td><a href="https://ejemplo.com/a" title="A">Uno</a></td></tr>'
        '<tr><td><a href="pagina.html">Dos</a></td></tr>'
        '<tr><td><a href="javascript:alert(1)">Tres</a></td></tr>'
        '<tr><td><a href="mailto:ana@ejemplo.com">Cuatro</a></td></tr>'
        "</table></body></html>"
    )
    out = upload(client, "Pagina.html", page.encode())
    sheet = book_meta(client, out["workbook"])["sheets"][0]["id"]
    got = cells(client, out["workbook"], sheet, (0, 0, 3, 0))
    assert [(v["v"]["v"], (v.get("s") or {}).get("lk")) for _, v in sorted(got.items())] == [
        ("Uno", {"u": "https://ejemplo.com/a", "t": "A"}),
        ("Dos", None),
        ("Tres", None),
        ("Cuatro", {"u": "mailto:ana@ejemplo.com"}),
    ]
    assert got[(0, 0)]["s"] == {**LOOK, "lk": {"u": "https://ejemplo.com/a", "t": "A"}}


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
@pytest.mark.parametrize(("ours", "theirs"), [("xlsx", "ods"), ("ods", "xlsx"), ("xlsx", "xls")])
def test_libreoffice_keeps_our_links(client, tmp_path, ours, theirs):
    client.register("ana@example.com")
    wb, _s1 = linked_book(client)
    content = export(client, wb["id"], ours).content
    converted = libreoffice_convert(tmp_path, content, f"Ligas.{ours}", theirs)
    back = upload(client, f"Ligas.{theirs}", converted)
    lks, _vals = links_of(client, back["workbook"])
    # LibreOffice no guarda la información en pantalla, y en ODS solo guarda vínculos en celdas con texto (el del 42
    # se pierde); en .xls sí lo guarda, con la barra final que agrega a las direcciones.
    want = {k: {"u": v["u"]} if "u" in v else {"l": v["l"]} for k, v in LINKS.items()}
    want[(3, 0)] = {"u": "https://n.mx/"} if theirs == "xls" else None
    assert lks == want
