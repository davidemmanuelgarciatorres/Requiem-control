"""REQUIEM Spreadsheet — fase 4: los estilos de celda viajan en XLSX y en ODS (importar y exportar).

XLSX: cada estilo integrado es un estilo con nombre de Excel (`<cellStyle>` con su `builtinId`) y la celda lo apunta
con `xfId`; al abrir se reconoce por el `builtinId` (el nombre puede venir traducido). ODS: como lo hace LibreOffice al
abrir un XLSX, un estilo con nombre «Excel Built-in …» del que heredan las celdas.
"""

import io
import re
import zipfile

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.styles import Font, NamedStyle, PatternFill

from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_cell_styles import cell_style
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta

STYLED = {
    (0, 0): "Good",
    (1, 0): "Heading 1",
    (2, 0): "20% - Accent1",
    (3, 0): "Comma",
    (4, 0): "Note",
    (5, 0): "Total",
}


def styled_book(client):
    """Seis celdas con un estilo cada una; a la de «Bueno» después se le quita el relleno y se le pone negrita."""
    wb, s1 = new_book(client)
    texts = ["Bien", "Ventas", "Acento", "1234.5", "Nota", "Total"]
    apply(client, wb, put(s1, *[(r, 0, t) for r, t in enumerate(texts)]))
    apply(client, wb, *[cell_style(s1, name, [r, c, r, c]) for (r, c), name in STYLED.items()])
    apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 0]], "patch": {"bg": None, "b": True}})
    return wb, s1


def styles_of(client, wb, rows=6):
    sheet = book_meta(client, wb)["sheets"][0]["id"]
    got = cells(client, wb, sheet, (0, 0, rows - 1, 0))
    return {k: (v.get("s") or {}) for k, v in got.items()}


def same_look(st):
    """Al importar, la letra automática sobre un relleno se guarda negra (la hoja es oscura): es lo mismo."""
    return {k: v for k, v in st.items() if not (k == "fc" and v == "#000000" and "bg" in st and "cn" in st)}


def looks(styles):
    return {k: same_look(v) for k, v in styles.items()}


def zip_text(content: bytes, part: str) -> str:
    return zipfile.ZipFile(io.BytesIO(content)).read(part).decode()


# ---- XLSX


def test_cell_styles_exported_to_xlsx_are_excel_builtin_styles_and_come_back_the_same(client):
    client.register("ana@example.com")
    wb, _s1 = styled_book(client)
    before = styles_of(client, wb)
    assert before[(0, 0)] == {"b": True, "fc": "#006100", "cn": "Good"}
    content = export(client, wb["id"]).content

    # Lo que Excel encuentra: los estilos con su builtinId (y su formato de Excel 2013+) y las celdas que los usan.
    styles_xml = zip_text(content, "xl/styles.xml")
    builtin = dict(re.findall(r'<cellStyle name="([^"]+)" xfId="\d+" builtinId="(\d+)"', styles_xml))
    assert builtin == {
        "Normal": "0", "Good": "26", "Heading 1": "16", "20% - Accent1": "30", "Comma": "3", "Note": "10", "Total": "25",
    }  # fmt: skip
    book = load_workbook(io.BytesIO(content))
    ws = book.worksheets[0]
    assert [ws.cell(row=r, column=1).style for r in range(1, 7)] == list(STYLED.values())
    good = next(s for s in book._named_styles if s.name == "Good")
    assert (good.font.color.rgb, good.fill.fgColor.rgb) == ("00006100", "00C6EFCE")
    a1 = ws["A1"]  # su formato propio: sin el relleno que se le quitó y en negrita
    assert a1.fill.fill_type is None and a1.font.b and a1.font.color.rgb == "00006100"
    assert ws["A4"].number_format == '_-* #,##0.00_-;-* #,##0.00_-;_-* "-"??_-;_-@_-'

    # Al volver a importarlo: los mismos estilos de celda y el mismo formato, sin avisos.
    back = upload(client, "Vuelta.xlsx", content)
    assert warning(back["report"], "cell_styles") is None
    assert looks(styles_of(client, back["workbook"])) == looks(before)


def test_an_excel_file_with_translated_and_custom_styles(client):
    """Como los guarda Excel en español: «Bueno» y «Título 1» (por builtinId), listados por nombre y no en el orden de
    sus xfId; un estilo propio («Mi estilo») conserva el formato, sin nombre, y se avisa; «Hipervínculo» no cuenta."""
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    named = [
        NamedStyle("Mi estilo", font=Font(name="Calibri", sz=11, i=True)),
        NamedStyle("Título 1", builtinId=16, font=Font(name="Calibri", sz=15, b=True, color="44546A")),
        NamedStyle("Bueno", builtinId=26, font=Font(name="Calibri", sz=11, color="006100"),
                   fill=PatternFill("solid", fgColor="C6EFCE")),
        NamedStyle("Hipervínculo", builtinId=8, font=Font(name="Calibri", sz=11, u="single", color="0563C1")),
    ]  # fmt: skip
    for r, ns in enumerate(named, start=1):
        book.add_named_style(ns)
        ws.cell(row=r, column=1, value=ns.name).style = ns.name
    content = xlsx_bytes(book)
    # Excel lista los estilos por nombre: el orden ya no es el de sus xfId (openpyxl los volvería a numerar mal).
    xml = zip_text(content, "xl/styles.xml")
    block = re.search(r"<cellStyles[^>]*>(.*?)</cellStyles>", xml, re.S)
    items = sorted(re.findall(r"<cellStyle [^>]*/>", block[1]), key=lambda x: re.search(r'name="([^"]+)"', x)[1])
    xml = xml.replace(block[1], "".join(items))
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, xml if item.filename == "xl/styles.xml" else src.read(item.filename))

    res = upload(client, "Estilos.xlsx", buf.getvalue())
    got = styles_of(client, res["workbook"], rows=4)
    assert got[(0, 0)] == {"i": True}
    assert got[(1, 0)] == {"b": True, "fs": 15, "fc": "#44546A", "cn": "Heading 1"}
    assert got[(2, 0)] == {"fc": "#006100", "bg": "#C6EFCE", "cn": "Good"}
    assert "cn" not in got[(3, 0)]
    w = warning(res["report"], "cell_styles")
    assert w and w["items"] == ["Mi estilo"]


# ---- ODS


def test_cell_styles_exported_to_ods_are_named_styles_like_libreoffice_and_come_back_the_same(client):
    client.register("ana@example.com")
    wb, _s1 = styled_book(client)
    before = styles_of(client, wb)
    content = export(client, wb["id"], fmt="ods").content

    styles_xml = zip_text(content, "styles.xml")
    good = re.search(r'<style:style style:name="Excel_20_Built-in_20_Good"[^>]*>.*?</style:style>', styles_xml)
    assert good and 'style:display-name="Excel Built-in Good"' in good[0]
    assert 'fo:background-color="#C6EFCE"' in good[0] and 'fo:color="#006100"' in good[0]
    assert 'style:name="Excel_20_Built-in_20_20_25__20_-_20_Accent1"' in styles_xml
    content_xml = zip_text(content, "content.xml")
    a1 = re.search(
        r'<style:style style:name="ce\d+"[^>]*Excel_20_Built-in_20_Good"[^>]*>.*?</style:style>', content_xml
    )
    assert a1 and 'fo:background-color="transparent"' in a1[0]  # anula el relleno del estilo

    back = upload(client, "Vuelta.ods", content)
    assert warning(back["report"], "cell_styles") is None
    assert looks(styles_of(client, back["workbook"])) == looks(before)


def test_an_ods_cell_that_dropped_the_font_color_and_number_format_of_its_style(client):
    client.register("ana@example.com")
    wb, s1 = styled_book(client)
    apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[0, 0, 3, 0]], "patch": {"fc": None, "nf": None}})
    before = styles_of(client, wb)
    assert before[(3, 0)] == {"cn": "Comma"} and "fc" not in before[(0, 0)]
    back = upload(client, "Vuelta.ods", export(client, wb["id"], fmt="ods").content)
    assert looks(styles_of(client, back["workbook"])) == looks(before)


# ---- LibreOffice


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
@pytest.mark.parametrize(("source", "target"), [("xlsx", "ods"), ("xlsx", "xlsx"), ("ods", "xlsx"), ("ods", "ods")])
def test_libreoffice_keeps_the_cell_styles(client, tmp_path, source, target):
    client.register("ana@example.com")
    wb, _s1 = styled_book(client)
    before = styles_of(client, wb)
    content = export(client, wb["id"], fmt=source).content
    converted = libreoffice_convert(tmp_path, content, f"Estilos.{source}", target)
    back = upload(client, f"Desde LibreOffice.{target}", converted)
    after = styles_of(client, back["workbook"])
    assert {k: v.get("cn") for k, v in after.items()} == STYLED
    for key in before:  # el formato que se ve también es el mismo
        assert same_look({k: v for k, v in after[key].items() if k != "ff"}) == same_look(before[key]), key
