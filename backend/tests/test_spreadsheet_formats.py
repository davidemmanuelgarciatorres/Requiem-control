"""REQUIEM Spreadsheet — fase 3: más formatos.

Exportar TXT, JSON, SQL, HTML y XML de Excel 2003 (SpreadsheetML); importar XML 2003, páginas web con tablas y libros
.xls antiguos (también los «.xls» que en realidad son HTML, XML o texto). El SQL se ejecuta en SQLite y en PostgreSQL;
el XML se abre con LibreOffice (si está instalado) para comprobar que otro programa lo calcula igual.
"""

import io
import json
import sqlite3
from datetime import datetime
from xml.etree import ElementTree

import pytest
from openpyxl import load_workbook

from app.sheets.files.xml2003 import SS, from_r1c1, to_r1c1
from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_files import (
    SOFFICE,
    build_requiem_book,
    export,
    libreoffice_convert,
    names_book,
    portable_names,
    upload,
    warning,
)

NS = {"ss": SS}


def inventory_book(client):
    """Una tabla limpia, con un tipo por columna (para JSON y SQL)."""
    wb, s1 = new_book(client, "Inventario")
    apply(
        client,
        wb,
        put(
            s1,
            *[(0, c, h) for c, h in enumerate(["Producto", "Cantidad", "Precio", "Alta", "Activo", "Total", "Nota"])],
            (1, 0, "Martillo"),
            (1, 1, "12"),
            (1, 2, "$185.00"),
            (1, 3, "30/11/2026"),
            (1, 4, "VERDADERO"),
            (1, 5, "=B2*C2"),
            (1, 6, 'O\'Reilly "pro"'),
            (2, 0, "Taladro"),
            (2, 1, "4"),
            (2, 2, "$1,249.90"),
            (2, 3, "03/11/2026"),
            (2, 4, "FALSO"),
            (2, 5, "=B3*C3"),
            (2, 6, "x'); DROP TABLE t; --"),
            (4, 0, "Pintura"),
            (4, 1, "9"),
            (4, 2, "$389.50"),
            (4, 3, "06/11/2026"),
            (4, 4, "VERDADERO"),
            (4, 5, "=B5*C5/0"),
        ),
    )
    return wb, s1


# ---- notación F1C1


@pytest.mark.parametrize(
    ("a1", "row", "col", "r1c1"),
    [
        ("=SUM(B2:B3)", 3, 1, "=SUM(R[-2]C:R[-1]C)"),
        ("=$A$1*A1", 0, 0, "=R1C1*RC"),
        ("=A$1+$A1", 4, 2, "=R1C[-2]+R[-4]C1"),
        ("=SUM(A:A)", 0, 1, "=SUM(C[-1])"),
        ("=SUM($A:$C)", 0, 0, "=SUM(C1:C3)"),
        ("=SUM(3:5)", 0, 0, "=SUM(R[2]:R[4])"),
        ("='Hoja 2'!B2*2", 0, 0, "='Hoja 2'!R[1]C[1]*2"),
        ("=Datos!$B$2:$C$9", 0, 0, "=Datos!R2C2:R9C3"),
        ('=IF(A1>0,"RC R1C1 C3",ROUND(A1,2))', 0, 1, '=IF(RC[-1]>0,"RC R1C1 C3",ROUND(RC[-1],2))'),
        ("=COUNT(C1:C2)+RATE(1,2,3)", 5, 5, "=COUNT(R[-5]C[-3]:R[-4]C[-3])+RATE(1,2,3)"),
    ],
)
def test_r1c1_notation_both_ways(a1, row, col, r1c1):
    assert to_r1c1(a1, row, col) == r1c1
    assert from_r1c1(r1c1, row, col) == a1


def test_r1c1_outside_the_sheet_is_ref_error():
    assert from_r1c1("=R[-1]C+1", 0, 0) == "=#REF!+1"
    assert from_r1c1("=RC[-3]:RC", 0, 1) == "=#REF!"


# ---- exportar


def test_export_json_and_txt_keep_types_and_what_is_seen(client):
    client.register("ana@example.com")
    wb, s1 = inventory_book(client)
    r = export(client, wb["id"], "json", s1)
    assert r.headers["content-type"].startswith("application/json")
    assert "Inventario - Hoja 1.json" in r.headers["content-disposition"]
    doc = json.loads(r.content)
    assert doc["workbook"] == "Inventario" and doc["sheet"] == "Hoja 1"
    assert doc["columns"] == ["Producto", "Cantidad", "Precio", "Alta", "Activo", "Total", "Nota"]
    assert doc["rows"] == [  # la fila vacía no se exporta; el error queda como su código
        {
            "Producto": "Martillo",
            "Cantidad": 12,
            "Precio": 185,
            "Alta": "2026-11-30",
            "Activo": True,
            "Total": 2220,
            "Nota": 'O\'Reilly "pro"',
        },
        {
            "Producto": "Taladro",
            "Cantidad": 4,
            "Precio": 1249.9,
            "Alta": "2026-11-03",
            "Activo": False,
            "Total": pytest.approx(4999.6),
            "Nota": "x'); DROP TABLE t; --",
        },
        {
            "Producto": "Pintura",
            "Cantidad": 9,
            "Precio": 389.5,
            "Alta": "2026-11-06",
            "Activo": True,
            "Total": "#DIV/0!",
            "Nota": None,
        },
    ]
    # Sin encabezados de texto, las columnas se llaman A, B, C…
    other, s = new_book(client, "Números")
    apply(client, other, put(s, (0, 0, "1"), (0, 1, "2"), (1, 0, "3")))
    doc = json.loads(export(client, other["id"], "json", s).content)
    assert doc["columns"] == ["A", "B"] and doc["rows"] == [{"A": 1, "B": 2}, {"A": 3, "B": None}]
    # TXT: separado por tabuladores, con los valores como se ven.
    r = export(client, wb["id"], "txt", s1)
    assert r.headers["content-type"].startswith("text/plain")
    lines = r.content.decode("utf-8-sig").splitlines()
    assert lines[0].split("\t")[:3] == ["Producto", "Cantidad", "Precio"]
    assert lines[2].split("\t")[:4] == ["Taladro", "4", "$1,249.90", "03/11/2026"]


def test_export_sql_runs_in_sqlite_and_postgresql(client, owner_engine):
    client.register("ana@example.com")
    wb, s1 = inventory_book(client)
    r = export(client, wb["id"], "sql", s1)
    sql = r.content.decode("utf-8")
    assert '"Cantidad" NUMERIC' in sql and '"Alta" DATE' in sql and '"Activo" BOOLEAN' in sql
    assert '"Total" NUMERIC' in sql and '"Nota" TEXT' in sql
    assert "-- 1 celdas con error de fórmula se escribieron como NULL." in sql
    lite = sqlite3.connect(":memory:")
    lite.executescript(sql)
    got = lite.execute('SELECT "Producto", "Cantidad", "Precio", "Alta", "Total", "Nota" FROM "Hoja 1"').fetchall()
    assert got == [
        ("Martillo", 12, 185, "2026-11-30", 2220, 'O\'Reilly "pro"'),
        ("Taladro", 4, 1249.9, "2026-11-03", pytest.approx(4999.6), "x'); DROP TABLE t; --"),
        ("Pintura", 9, 389.5, "2026-11-06", None, None),
    ]
    # El mismo script en PostgreSQL (en un esquema aparte que se borra al terminar).
    raw = owner_engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("CREATE SCHEMA sql_export_test")
        cur.execute("SET LOCAL search_path TO sql_export_test")  # solo en esta transacción (se deshace al final)
        cur.execute(sql)
        cur.execute('SELECT "Producto", "Cantidad", "Alta", "Activo", "Total" FROM "Hoja 1" ORDER BY "Alta"')
        rows = cur.fetchall()
        assert [(p, int(c), a.isoformat(), act, None if t is None else float(t)) for p, c, a, act, t in rows] == [
            ("Taladro", 4, "2026-11-03", False, pytest.approx(4999.6)),
            ("Pintura", 9, "2026-11-06", True, None),
            ("Martillo", 12, "2026-11-30", True, 2220.0),
        ]
    finally:
        raw.rollback()
        raw.close()


def test_export_html_shows_the_sheet_safely(client):
    client.register("ana@example.com")
    wb, s1, _s2, _long = build_requiem_book(client)
    apply(client, wb, put(s1, (16, 0, "<script>alert(1)</script> & <b>x</b>")))
    r = export(client, wb["id"], "html", s1)
    assert r.headers["content-type"].startswith("text/html")
    assert "attachment" in r.headers["content-disposition"]  # se descarga, nunca se abre dentro de REQUIEM
    page = r.content.decode("utf-8")
    assert "<script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &lt;b&gt;x&lt;/b&gt;" in page
    assert '<td style="font-weight:700;color:#FFFFFF;background:#1F4E78">Producto</td>' in page
    assert ">1,200.65</td>" in page and ">15%</td>" in page and ">30/11/2026</td>" in page
    assert '<td colspan="3"></td>' in page  # combinada A15:C15
    assert '<col style="width:150px">' in page and '<tr style="height:40px">' in page
    assert page.count("<tr") == 17  # filas 1 a 17 (las ocultas 21-22 están fuera del rango usado)


def test_export_xml2003_reimports_identically(client):
    client.register("ana@example.com")
    wb, s1, _s2, long_name = build_requiem_book(client)
    r = export(client, wb["id"], "xml")
    assert r.headers["content-type"].startswith("application/xml") and "Cierre.xml" in r.headers["content-disposition"]
    root = ElementTree.fromstring(r.content)  # noqa: S314 - el archivo que acaba de escribir REQUIEM
    sheets = root.findall("ss:Worksheet", NS)
    assert [s.get(f"{{{SS}}}Name") for s in sheets] == ["Cierre", long_name[:31]]
    formulas = {c.get(f"{{{SS}}}Formula") for c in sheets[0].iter(f"{{{SS}}}Cell") if c.get(f"{{{SS}}}Formula")}
    assert "=SUM(R[-3]C:R[-2]C)" in formulas and '=IF(R[-1]C>100,"alto","bajo")' in formulas
    assert f"='{long_name[:31]}'!R[-7]C[-1]*2" in formulas
    got = upload(client, "Cierre.xml", r.content)
    report = got["report"]
    assert report["format"] == "xml"
    assert report["checked"] == 6 and report["mismatch_count"] == 0, report["mismatches"]
    new = got["workbook"]
    meta = new["sheets"][0]
    assert meta["merges"] == [[14, 0, 14, 2]] and meta["frozen_rows"] == 1 and meta["frozen_cols"] == 1
    assert meta["hidden_rows"] == [[20, 21]] and meta["col_widths"]["0"] == 150 and meta["row_heights"]["0"] == 40
    c = cells(client, new, meta["id"])
    assert c[(4, 1)]["i"] == "=SUM(B2:B3)" and c[(4, 1)]["v"] == {"t": "n", "v": pytest.approx(1200.65)}
    assert c[(4, 1)]["s"]["nf"] == "#,##0.00" and c[(4, 1)]["s"]["bb"] == {"s": "double", "c": "#FF0000"}
    assert c[(0, 0)]["s"] == {"b": True, "bg": "#1F4E78", "fc": "#FFFFFF"}
    assert c[(3, 1)]["i"] == "30/11/2026" and c[(8, 1)]["v"] == {"t": "s", "v": "=no es fórmula"}
    assert c[(9, 1)]["v"] == {"t": "b", "v": True} and c[(10, 1)]["v"] == {"t": "e", "v": "#N/A"}
    # Nombres definidos (del libro y de hoja) también viajan.
    wb2, _a, _b = names_book(client)
    again = upload(client, "Nombres.xml", export(client, wb2["id"], "xml").content)
    assert portable_names(again["workbook"], comments=False)[0][:3] == ("Doble", None, "=SUM(Ventas)*2")
    assert again["report"]["mismatch_count"] == 0 and again["report"]["checked"] == 3


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_opens_our_xml2003_and_computes_the_same(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, _s2, _long = build_requiem_book(client)
    xlsx = libreoffice_convert(tmp_path / "a", export(client, wb["id"], "xml").content, "Cierre.xml", "xlsx")
    vals = load_workbook(io.BytesIO(xlsx), data_only=True)["Cierre"]
    assert vals["B5"].value == pytest.approx(1200.65) and vals["B6"].value == "alto"
    assert vals["B7"].value == "Martillo Taladro" and vals["B8"].value == 42
    assert vals["B4"].value == datetime(2026, 11, 30)
    ws = load_workbook(io.BytesIO(xlsx))["Cierre"]
    assert ws["B5"].value == "=SUM(B2:B3)" and ws["A1"].font.b


# ---- importar


SPREADSHEET_2003 = """<?xml version="1.0"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:o="urn:schemas-microsoft-com:office:office"
 xmlns:x="urn:schemas-microsoft-com:office:excel" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Styles>
  <Style ss:ID="Default" ss:Name="Normal"><Font ss:FontName="Arial" ss:Size="10"/></Style>
  <Style ss:ID="h"><Font ss:FontName="Arial" ss:Size="10" ss:Bold="1" ss:Color="#FFFFFF"/>
   <Interior ss:Color="#1F4E78" ss:Pattern="Solid"/><Alignment ss:Horizontal="Center"/></Style>
  <Style ss:ID="d"><NumberFormat ss:Format="Short Date"/></Style>
  <Style ss:ID="m" ss:Parent="h"><NumberFormat ss:Format="Currency"/>
   <Borders><Border ss:Position="Bottom" ss:LineStyle="Double" ss:Weight="3" ss:Color="#FF0000"/></Borders></Style>
 </Styles>
 <Names><NamedRange ss:Name="Montos" ss:RefersTo="=Movimientos!R2C3:R4C3"/></Names>
 <Worksheet ss:Name="Movimientos">
  <Table>
   <Column ss:Width="112.5"/><Column ss:Index="3" ss:Span="1" ss:Width="60"/><Column ss:Hidden="1"/>
   <Row ss:Height="30">
    <Cell ss:StyleID="h"><Data ss:Type="String">Fecha</Data></Cell>
    <Cell ss:StyleID="h"><Data ss:Type="String">Concepto</Data></Cell>
    <Cell ss:StyleID="h" ss:MergeAcross="1"><Data ss:Type="String">Monto</Data></Cell>
   </Row>
   <Row><Cell ss:StyleID="d"><Data ss:Type="DateTime">2026-11-30T00:00:00.000</Data></Cell>
    <Cell><Data ss:Type="String">Venta &amp; envío</Data></Cell><Cell><Data ss:Type="Number">1250.5</Data></Cell></Row>
   <Row ss:Hidden="1"><Cell><Data ss:Type="DateTime">2026-11-03T18:30:00.000</Data></Cell>
    <Cell ss:Index="3"><Data ss:Type="Number">-200</Data></Cell><Cell><Data ss:Type="Boolean">1</Data></Cell></Row>
   <Row ss:Index="5"><Cell ss:Index="2"><Data ss:Type="String">Total</Data></Cell>
    <Cell ss:StyleID="m" ss:Formula="=SUM(R[-3]C:R[-1]C)"><Data ss:Type="Number">1050.5</Data></Cell>
    <Cell ss:Formula="=R[-3]C[-1]/0"><Data ss:Type="Error">#DIV/0!</Data></Cell></Row>
  </Table>
  <WorksheetOptions xmlns="urn:schemas-microsoft-com:office:excel">
   <FreezePanes/><FrozenNoSplit/><SplitHorizontal>1</SplitHorizontal><TopRowBottomPane>1</TopRowBottomPane>
  </WorksheetOptions>
 </Worksheet>
 <Worksheet ss:Name="Oculta"><Table><Row><Cell ss:Formula="=SUM(Montos)"><Data ss:Type="Number">1050.5</Data></Cell>
  </Row></Table><WorksheetOptions xmlns="urn:schemas-microsoft-com:office:excel"><Visible>SheetHidden</Visible>
  </WorksheetOptions></Worksheet>
</Workbook>
"""


def test_import_xml2003_from_another_system(client):
    client.register("ana@example.com")
    for filename in ("movimientos.xml", "movimientos.xls"):  # muchos sistemas lo descargan con la extensión .xls
        got = upload(client, filename, SPREADSHEET_2003.encode("utf-8"))
        report, book = got["report"], got["workbook"]
        assert report["format"] == "xml" and report["checked"] == 3 and report["mismatch_count"] == 0, report
        assert [(s["name"], s["hidden"]) for s in book["sheets"]] == [("Movimientos", False), ("Oculta", True)]
        assert portable_names(book) == [("Montos", None, "=Movimientos!$C$2:$C$4", None)]
        meta = book["sheets"][0]
        assert meta["frozen_rows"] == 1 and meta["merges"] == [[0, 2, 0, 3]] and meta["hidden_rows"] == [[2, 2]]
        assert meta["col_widths"]["0"] == 150 and meta["col_widths"]["2"] == 80 and meta["col_widths"]["3"] == 80
        assert meta["hidden_cols"] == [[4, 4]] and meta["row_heights"]["0"] == 40
        c = cells(client, book, meta["id"])
        assert c[(0, 0)]["s"] == {"b": True, "fc": "#FFFFFF", "bg": "#1F4E78", "ha": "center"}
        assert c[(1, 0)]["v"] == {"t": "n", "v": 46356} and c[(1, 0)]["i"] == "30/11/2026"
        assert c[(2, 0)]["i"] == "03/11/2026 18:30" and c[(2, 3)]["v"] == {"t": "b", "v": True}
        assert c[(1, 1)]["v"] == {"t": "s", "v": "Venta & envío"}
        assert c[(4, 2)]["i"] == "=SUM(C2:C4)" and c[(4, 2)]["v"] == {"t": "n", "v": 1050.5}
        assert c[(4, 2)]["s"]["nf"] == "$#,##0.00" and c[(4, 2)]["s"]["bb"] == {"s": "double", "c": "#FF0000"}
        assert c[(4, 3)]["i"] == "=C2/0" and c[(4, 3)]["v"] == {"t": "e", "v": "#DIV/0!"}
        hidden = cells(client, book, book["sheets"][1]["id"])
        assert hidden[(0, 0)]["i"] == "=SUM(Montos)" and hidden[(0, 0)]["v"] == {"t": "n", "v": 1050.5}
    bad = upload(client, "otro.xml", b"<?xml version='1.0'?><catalogo><libro/></catalogo>", status=422)
    assert bad["error"]["code"] == "import.unsupported_format"


def _entity_bomb(root_open: str, root_close: str) -> bytes:
    entities = '<!ENTITY a "aaaaaaaaaa">' + "".join(
        f'<!ENTITY {n} "{("&" + p + ";") * 10}">' for p, n in zip("abcde", "bcdef", strict=True)
    )
    return f"<?xml version='1.0'?><!DOCTYPE x [{entities}]>{root_open}&f;{root_close}".encode()


def _zip_with(base: bytes, part: str, xml: bytes) -> bytes:
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, xml if item.filename == part else src.read(item.filename))
    return out.getvalue()


def test_uploaded_xml_with_entity_declarations_is_refused(client):
    """Ningún archivo de Excel o LibreOffice declara entidades: se rechazan (expansión exponencial, XXE) como
    archivo dañado, nunca con un error 500 ni expandiendo el texto."""
    from openpyxl import Workbook

    client.register("ana@example.com")
    ss = 'xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"'
    bomb = _entity_bomb(
        f"<Workbook {ss}><Worksheet ss:Name='H'><Table><Row><Cell><Data ss:Type='String'>",
        "</Data></Cell></Row></Table></Worksheet></Workbook>",
    )
    assert upload(client, "bomba.xml", bomb, status=422)["error"]["code"] == "import.corrupt"
    wb = Workbook()
    wb.active["A1"] = "hola"
    raw = io.BytesIO()
    wb.save(raw)
    sheet = _entity_bomb(
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>',
        "</t></is></c></row></sheetData></worksheet>",
    )
    bad = upload(client, "bomba.xlsx", _zip_with(raw.getvalue(), "xl/worksheets/sheet1.xml", sheet), status=422)
    assert bad["error"]["code"].startswith("import."), bad


WEB_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Estado de cuenta</title>
<style>td { color: red }</style><script>document.write('<table><tr><td>malo</td></tr></table>')</script></head>
<body><h1>Banco</h1>
<table border="1"><caption>Movimientos noviembre</caption>
 <tr><th>Fecha</th><th>Concepto</th><th colspan="2">Importe</th></tr>
 <tr><td>30/11/2026</td><td rowspan="2" style="background-color:#FFF2CC;font-style:italic">Depósito<br>en  ventanilla</td>
     <td style="text-align:right">$1,234.50</td><td>15%</td></tr>
 <tr><td>01/12/2026</td><td bgcolor="yellow">-$200.00</td><td><b>=HYPERLINK("http://malo")</b></td></tr>
 <tr><td>Total <table><tr><td>anidada</td></tr></table></td><td></td><td>1034.5</td><td>VERDADERO</td></tr>
</table>
<table><tr><td>Otra</td><td>2</td></tr></table>
</body></html>"""


def test_import_tables_from_a_web_page(client):
    client.register("ana@example.com")
    for filename in ("estado.html", "estado.xls"):
        got = upload(client, filename, WEB_PAGE.encode("utf-8"))
        assert got["report"]["format"] == "html"
        book = got["workbook"]
        assert [s["name"] for s in book["sheets"]] == ["Movimientos noviembre", "Tabla 2"]  # el script no cuenta
        meta = book["sheets"][0]
        assert meta["merges"] == [[0, 2, 0, 3], [1, 1, 2, 1]]
        c = cells(client, book, meta["id"])
        assert c[(0, 0)]["s"] == {"b": True} and c[(0, 2)]["v"] == {"t": "s", "v": "Importe"}
        assert c[(1, 0)]["v"] == {"t": "n", "v": 46356} and c[(1, 0)]["s"]["nf"] == "dd/mm/yyyy"
        assert c[(1, 1)]["v"] == {"t": "s", "v": "Depósito\nen ventanilla"}
        assert c[(1, 1)]["s"] == {"i": True, "bg": "#FFF2CC"}
        assert c[(1, 2)]["v"] == {"t": "n", "v": 1234.5} and c[(1, 2)]["s"]["ha"] == "right"
        assert c[(1, 3)]["v"] == {"t": "n", "v": 0.15}
        assert c[(2, 2)]["v"] == {"t": "n", "v": -200} and c[(2, 2)]["s"]["bg"] == "#FFFF00"  # junto a la combinada
        assert c[(2, 3)]["i"] == '\'=HYPERLINK("http://malo")' and c[(2, 3)]["s"] == {"b": True}  # nunca fórmula
        assert c[(3, 0)]["v"] == {"t": "s", "v": "Total anidada"} and c[(3, 3)]["v"] == {"t": "b", "v": True}
    assert upload(client, "vacia.html", b"<html><body><p>Hola</p></body></html>", status=422)["error"]["code"] == (
        "import.empty"
    )


def test_text_saved_as_xls_and_broken_xls(client):
    client.register("ana@example.com")
    got = upload(client, "reporte.xls", b"Clave\tNombre\n0012\tMartillo\n")
    assert got["report"]["format"] == "csv" and got["report"]["details"]["delimiter"] == "\t"
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600
    assert upload(client, "roto.xls", ole, status=422)["error"]["code"] == "import.corrupt"
    assert upload(client, "roto.xlsx", ole, status=422)["error"]["code"] == "import.legacy_or_encrypted"


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_import_xls_97_2003(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, _s2, _long = build_requiem_book(client)
    xls = libreoffice_convert(tmp_path / "a", export(client, wb["id"]).content, "Cierre.xlsx", "xls")
    assert xls.startswith(b"\xd0\xcf\x11\xe0")  # binario de Excel 97-2003
    got = upload(client, "Cierre.xls", xls)
    report, book = got["report"], got["workbook"]
    assert report["format"] == "xls" and warning(report, "xls_values")["count"] == 1
    meta = book["sheets"][0]
    assert meta["name"] == "Cierre" and meta["merges"] == [[14, 0, 14, 2]] and meta["hidden_rows"] == [[20, 21]]
    # (LibreOffice sin pantalla no escribe el inmovilizado en el .xls, como pasa con ODS: no se puede comprobar aquí.)
    assert abs(meta["col_widths"]["0"] - 150) <= 15
    c = cells(client, book, meta["id"])
    # Valores (las fórmulas llegan con su último resultado), fechas como fechas y formatos.
    assert c[(4, 1)]["v"] == {"t": "n", "v": pytest.approx(1200.65)} and c[(4, 1)]["i"] == "1200.65"
    assert c[(4, 1)]["s"]["nf"] == "#,##0.00" and c[(4, 1)]["s"]["bb"]["s"] == "double"
    assert c[(3, 1)]["i"] == "30/11/2026" and c[(5, 1)]["v"] == {"t": "s", "v": "alto"}
    assert c[(9, 1)]["v"] == {"t": "b", "v": True} and c[(11, 1)]["v"] == {"t": "e", "v": "#DIV/0!"}
    assert c[(0, 0)]["s"]["b"] is True and c[(0, 0)]["s"]["bg"] == "#1F4E78" and c[(0, 0)]["s"]["fc"] == "#FFFFFF"
    # Nombres definidos que son rangos.
    wb2, _a, _b = names_book(client)
    xls2 = libreoffice_convert(tmp_path / "b", export(client, wb2["id"]).content, "Nombres.xlsx", "xls")
    names = portable_names(upload(client, "Nombres.xls", xls2)["workbook"], comments=False)
    assert ("Ventas", None, "='Hoja 1'!$A$1:$A$3", None) in names and ("Local", 1, "='Hoja 2'!$A$1", None) in names


def test_every_format_respects_permissions_and_limits(client, make_client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = inventory_book(client)
    for fmt in ("txt", "json", "sql", "html", "xml"):
        assert export(client, wb["id"], fmt, s1 if fmt != "xml" else None).status_code == 200
    assert client.get(f"/api/workbooks/{wb['id']}/export?format=pdf").status_code == 422
    stranger = make_client()
    stranger.register("otra@example.com")
    assert stranger.get(f"/api/workbooks/{wb['id']}/export?format=json").status_code == 404
    from app.sheets.files import service as files

    monkeypatch.setattr(files, "MAX_DELIMITED_FIELDS", 10)
    assert export(client, wb["id"], "sql", s1, status=422).json()["error"]["code"] == "export.too_large"


# ---- importar al libro abierto (Datos → Obtener datos / Importar datos) ----------------------------------------


def import_into(client, wb, filename, content, status=200, **fields):
    headers = {"X-CSRF-Token": client.csrf} if client.csrf else {}
    data = {k: str(v) for k, v in fields.items()}
    r = client.http.post(
        f"/api/workbooks/{wb['id']}/import", files={"file": (filename, content)}, data=data, headers=headers
    )
    assert r.status_code == status, r.text
    return r.json()


def book_meta(client, wb):
    return client.get(f"/api/workbooks/{wb['id']}").json()


def test_import_file_as_new_sheets_of_the_open_workbook_with_undo(client):
    client.register("ana@example.com")
    source, _s1, _s2 = names_book(client)  # «Hoja 1» y «Hoja 2», nombres del libro y de hoja
    xlsx = export(client, source["id"]).content
    wb, s1 = new_book(client, "Destino")
    s9 = apply(client, wb, {"type": "sheet_add", "name": "Al final"})["new_sheet"]
    apply(client, wb, put(s1, (0, 0, "mío")), {"type": "name_put", "name": "Tasa", "formula": "=0.5"})
    before = book_meta(client, wb)
    out = import_into(client, wb, "Nombres.xlsx", xlsx, mode="sheets", sheet=s1, base_revision=before["revision"])
    # Las hojas del archivo entran después de la actual, con nombre único; sus fórmulas siguen a sus hojas.
    names = [s["name"] for s in sorted(out["sheets"], key=lambda s: s["position"])]
    assert names == ["Hoja 1", "Hoja 1 (2)", "Hoja 2", "Al final"]
    new1 = next(s["id"] for s in out["sheets"] if s["name"] == "Hoja 1 (2)")
    new2 = next(s["id"] for s in out["sheets"] if s["name"] == "Hoja 2")
    assert out["new_sheet"] == new1 and set(out["refetch"]) >= {new1, new2} and out["stale"] is False
    assert not any(c["sheet"] in (new1, new2) for c in out["cells"])  # se leen completas, no van en la respuesta
    assert cells(client, wb, new2)[(1, 0)]["v"] == {"t": "n", "v": 10}  # nombre de su propia hoja
    # Nombres: los del archivo se agregan; «Tasa» ya existía en el libro y se conserva la de aquí (se avisa).
    got = {(n["name"], n["scope"]) for n in book_meta(client, wb)["names"]}
    assert got == {("Tasa", None), ("Ventas", None), ("Doble", None), ("Local", new2)}
    assert warning(out["report"], "defined_names")["items"] == ["Tasa"]
    tasa = next(n for n in book_meta(client, wb)["names"] if n["name"] == "Tasa")
    assert tasa["formula"] == "=0.5" and cells(client, wb, new1)[(4, 0)]["v"] == {"t": "n", "v": pytest.approx(90)}
    report = out["report"]
    assert [s["name"] for s in report["sheets"]] == ["Hoja 1 (2)", "Hoja 2"] and report["checked"] == 3
    assert report["mismatch_count"] == 1  # con la Tasa del libro (0.5) el resultado ya no es el del archivo
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert history[0]["kind"] == "import"
    # Deshacer quita las hojas y los nombres; rehacer los devuelve completos.
    undo = apply(client, wb, *out["inverse"], kind="undo")
    meta = book_meta(client, wb)
    assert [s["name"] for s in meta["sheets"]] == ["Hoja 1", "Al final"] and meta["names"] == before["names"]
    apply(client, wb, *undo["inverse"], kind="redo")
    meta = book_meta(client, wb)
    assert [s["name"] for s in meta["sheets"]] == ["Hoja 1", "Hoja 1 (2)", "Hoja 2", "Al final"]
    assert cells(client, wb, new2)[(1, 0)]["v"] == {"t": "n", "v": 10}
    assert s9 in {s["id"] for s in meta["sheets"]}
    # Cuenta como importación del plan.
    assert client.get("/api/organizations/current/subscription").json()["tools"]["imports"]["used"] == 1


def test_import_at_the_selected_cell_like_pasting(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Destino")
    apply(client, wb, put(s1, (5, 2, "antes"), (9, 9, "=D7+1")))
    csv = b"Producto,Monto\nMartillo,1200.5\n,=B2*2\n"
    out = import_into(client, wb, "datos.csv", csv, mode="here", sheet=s1, r=5, c=2)
    c = cells(client, wb, s1)
    assert c[(5, 2)]["v"] == {"t": "s", "v": "Producto"} and c[(6, 3)]["v"] == {"t": "n", "v": 1200.5}
    assert c[(7, 3)]["i"] == "=D7*2" and c[(7, 3)]["v"] == {"t": "n", "v": 2401}  # B2 → D7, como al pegar
    assert c[(9, 9)]["v"] == {"t": "n", "v": 1201.5}  # lo que ya leía esas celdas se recalcula
    assert any((x["r"], x["c"]) == (9, 9) for x in out["cells"])
    apply(client, wb, *out["inverse"], kind="undo")
    c = cells(client, wb, s1)
    assert c[(5, 2)]["v"] == {"t": "s", "v": "antes"} and (6, 3) not in c and c[(9, 9)]["v"] == {"t": "n", "v": 1}


def test_import_into_a_comma_decimal_workbook(client):
    client.register("ana@example.com")
    src, s = new_book(client, "Origen")
    apply(client, src, put(s, (0, 0, "1200.5"), (0, 1, "=A1*1.5"), (1, 0, "30/11/2026")))
    xlsx = export(client, src["id"]).content
    wb, s1 = new_book(client, "Coma")
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"decimal": ",", "locale": "es-ES"}})
    import_into(client, wb, "Origen.xlsx", xlsx, mode="here", sheet=s1, r=0, c=0)
    c = cells(client, wb, s1)
    assert c[(0, 0)]["i"] == "1200,5" and c[(0, 0)]["v"] == {"t": "n", "v": 1200.5}
    assert c[(0, 1)]["i"] == "=A1*1,5" and c[(0, 1)]["v"] == {"t": "n", "v": 1800.75}
    assert c[(1, 0)]["i"] == "30/11/2026"


def test_import_into_checks_permissions_place_and_plan(client, make_client, owner_engine):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Destino")
    csv = b"a,b\n1,2\n"
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    org = client.get("/api/auth/me").json()["active_organization"]["id"]
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org})
    assert import_into(viewer, wb, "a.csv", csv, status=403, mode="sheets")["error"]["code"] == "auth.forbidden"
    stranger = make_client()
    stranger.register("otra@example.com")
    assert import_into(stranger, wb, "a.csv", csv, status=404, mode="sheets")["error"]["code"] == "workbook.not_found"
    bogus = "00000000-0000-0000-0000-000000000000"
    assert import_into(client, wb, "a.csv", csv, status=404, mode="here", sheet=bogus)["error"]["code"] == (
        "sheet.not_found"
    )
    far = import_into(client, wb, "a.csv", csv, status=422, mode="here", sheet=s1, r=1_048_575, c=0)
    assert far["error"]["code"] == "sheet.too_big"
    assert import_into(client, wb, "a.csv", csv, status=422, mode="otro")["error"]["code"] == "request.invalid"
    # Una edición de otra persona mientras tanto: la respuesta pide volver a leer todo.
    rev = book_meta(client, wb)["revision"]
    apply(client, wb, put(s1, (0, 0, "otro cambio")))
    stale = import_into(client, wb, "a.csv", csv, mode="sheets", sheet=s1, base_revision=rev)
    assert stale["stale"] is True and set(stale["refetch"]) == {s["id"] for s in stale["sheets"]}
    limit = client.get("/api/organizations/current/subscription").json()["tools"]["imports"]["limit"]
    from tests.test_plans_and_ranks import fill_usage

    fill_usage(owner_engine, client, "imports", limit)
    err = import_into(client, wb, "a.csv", csv, status=402, mode="sheets")["error"]
    assert err["code"] == "plan.limit_reached" and err["tool"] == "imports"
