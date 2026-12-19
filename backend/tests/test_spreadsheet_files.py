"""REQUIEM Spreadsheet — fase 3: importar y exportar XLSX, CSV y TSV.

Los XLSX de prueba se crean con openpyxl (la misma biblioteca con la que se escriben muchos archivos de Excel
generados por sistemas) y con el propio exportador de REQUIEM, que guarda el resultado de cada fórmula como Excel.
"""

import csv
import io
import math
import re
import shutil
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from app.sheets import ops as sheet_ops
from app.sheets.files.formulas import excel_sheet_names, from_excel, to_excel
from app.sheets.files.xlsx_write import excel_code
from tests.test_plans_and_ranks import fill_usage
from tests.test_spreadsheet import apply, cells, new_book, put

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def upload(client, filename, content, status=201):
    headers = {"X-CSRF-Token": client.csrf} if client.csrf else {}
    r = client.http.post("/api/workbooks/import", files={"file": (filename, content)}, headers=headers)
    assert r.status_code == status, r.text
    return r.json()


def export(client, wb_id, fmt="xlsx", sheet=None, status=200):
    url = f"/api/workbooks/{wb_id}/export?format={fmt}" + (f"&sheet={sheet}" if sheet else "")
    r = client.get(url)
    assert r.status_code == status, r.text
    return r


def warning(report, code):
    return next((w for w in report["warnings"] if w["code"] == code), None)


def xlsx_bytes(book: XWorkbook) -> bytes:
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


# ---- traducción de fórmulas y nombres --------------------------------------------------------------------------


def test_formulas_travel_between_requiem_and_excel():
    sheets = {"Hoja 1": "Hoja 1", "Mi hoja": "Mi hoja"}
    assert from_excel("=_xlfn.XLOOKUP(A1,B:B,C:C)") == "=XLOOKUP(A1,B:B,C:C)"
    assert from_excel("=_xlfn._xlws.SORT(A1:A3)") == "=SORT(A1:A3)"
    assert from_excel('=sum(a1,"_xlfn.x")') == '=SUM(A1,"_xlfn.x")'  # dentro de un texto no se toca
    assert to_excel("=SUMA(A1;B1)", ".", sheets) == "SUM(A1,B1)"
    assert to_excel('=SI(A1>1,5;VERDADERO;"no")', ",", sheets) == 'IF(A1>1.5,TRUE,"no")'
    assert to_excel("=CONCAT(A1;B1)&DESVEST.M(C1:C3)", ".", sheets) == "_xlfn.CONCAT(A1,B1)&_xlfn.STDEV.S(C1:C3)"
    assert to_excel("='Mi hoja'!A1+Nada!B2", ".", sheets) == "'Mi hoja'!A1+#REF!"
    assert to_excel("=SUMA(", ".", sheets) is None
    long_name = "Ventas del primer trimestre de 2026 por región"
    names = excel_sheet_names([long_name, long_name + " (copia)", "History", "'Q1'"])
    assert all(len(n) <= 31 for n in names.values())
    assert len({n.casefold() for n in names.values()}) == 4
    assert names["History"] != "History" and names["'Q1'"] == "Q1"
    assert to_excel(f"='{long_name}'!A1", ".", names) == f"'{names[long_name]}'!A1"
    assert excel_code("dd/mm/aaaa") == "dd/mm/yyyy"
    assert excel_code("hh:mm AM/PM") == "hh:mm AM/PM"
    assert excel_code('0 "años"') == '0 "años"'
    assert excel_code("General") == "General"


# ---- XLSX → REQUIEM --------------------------------------------------------------------------------------------


def sample_book() -> bytes:
    """Un libro como los que llegan de Excel: formatos, fórmulas, tamaños, combinadas y cosas que no se importan."""
    book = XWorkbook()
    ws = book.active
    ws.title = "Ventas"
    ws.append(["Producto", "Unidades", "Precio", "Fecha", "Total"])
    ws.append(["Martillo", 12, 185, datetime(2026, 11, 30), "=B2*C2"])
    ws.append(["Taladro", 4, 1249.9, datetime(2026, 11, 3, 18, 30), "=B3*C3"])
    ws.append(["Pintura", 9, 389.5, datetime(2026, 11, 6), "=B4*C4"])
    ws["A5"] = "Total"
    ws["B5"] = "=SUM(B2:B4)"
    ws["E5"] = '=_xlfn.XLOOKUP("Taladro",A2:A4,E2:E4)'
    ws["A6"] = "00123"  # texto que parece número: sigue siendo texto
    ws["B6"] = "=Otra!A1*2"
    ws["C6"] = "=FOOBAR(1)"
    ws["D6"] = "=Precios_IVA*2"
    ws["A7"] = "Nota combinada"
    ws.merge_cells("A7:C7")
    for col in "ABCDE":
        ws[f"{col}1"].font = Font(bold=True, color="FFFFFF")
        ws[f"{col}1"].fill = PatternFill("solid", fgColor="1F4E78")
    ws["B1"].fill = PatternFill("solid", fgColor=Color(theme=4, tint=0.4))  # acento 1 aclarado del tema
    ws["A2"].fill = PatternFill("solid", fgColor="FFF2CC")  # relleno claro con texto automático (negro)
    ws["A3"].font = Font(name="Aptos", italic=True)
    ws["C2"].number_format = '"$"#,##0.00'
    ws["D2"].number_format = "dd/mm/yyyy"
    ws["D3"].number_format = "dd/mm/yyyy hh:mm"
    ws["E5"].border = Border(bottom=Side(style="double", color="FF0000"))
    ws["A7"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["F"].hidden = True
    ws.row_dimensions[1].height = 30
    ws.row_dimensions[10].hidden = True
    ws.freeze_panes = "A2"
    ws.sheet_properties.tabColor = "00B050"
    dv = DataValidation(type="list", formula1='"Sí,No"')  # validación de datos: se importa (fase 4)
    ws.add_data_validation(dv)
    dv.add("F2")
    ws.conditional_formatting.add("B2:B4", CellIsRule(operator="greaterThan", formula=["10"], font=Font(bold=True)))
    # Lo que REQUIEM todavía no importa: se cuenta en el informe.
    ws["A2"].comment = Comment("Revisar precio", "Ana")
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=4), titles_from_data=True)
    ws.add_chart(chart, "H2")
    book.defined_names["Precios_IVA"] = DefinedName("Precios_IVA", attr_text="Ventas!$C$2:$C$4", comment="Con IVA")
    book.defined_names["Oculto"] = DefinedName("Oculto", attr_text="Ventas!$A$1", hidden=True)  # no se importa
    book.defined_names["_xlfn.SWITCH"] = DefinedName("_xlfn.SWITCH", attr_text="#NAME?", hidden=True)  # interno
    other = book.create_sheet("Otra")
    other["A1"] = 21
    other["B1"] = "=Base+SUM(Precios_IVA)"
    other.defined_names["Base"] = DefinedName("Base", attr_text="Otra!$A$1")  # nombre solo de la hoja «Otra»
    secret = book.create_sheet("Oculta")
    secret["A1"] = "privado"
    secret.sheet_state = "hidden"
    return xlsx_bytes(book)


def test_import_xlsx_keeps_values_formulas_formats_and_layout(client):
    client.register("ana@example.com")
    got = upload(client, "Ventas 2026.xlsx", sample_book())
    wb, report = got["workbook"], got["report"]
    assert wb["name"] == "Ventas 2026" and report["format"] == "xlsx"
    assert [(s["name"], s["hidden"]) for s in wb["sheets"]] == [("Ventas", False), ("Otra", False), ("Oculta", True)]
    ventas = wb["sheets"][0]
    assert ventas["color"] == "#00B050" and ventas["frozen_rows"] == 1 and ventas["frozen_cols"] == 0
    assert ventas["merges"] == [[6, 0, 6, 2]]
    assert ventas["col_widths"]["0"] == 140 and ventas["col_widths"]["1"] == 64  # ancho de Excel (no el de REQUIEM)
    assert ventas["row_heights"]["0"] == 40
    assert ventas["hidden_cols"] == [[5, 5]] and ventas["hidden_rows"] == [[9, 9]]

    c = cells(client, wb, ventas["id"])
    assert c[(1, 1)]["v"] == {"t": "n", "v": 12} and c[(1, 2)]["s"]["nf"] == '"$"#,##0.00'
    # Las fechas se leen como fechas: número de serie de Excel y, al editar, se ven como fecha.
    assert c[(1, 3)]["v"] == {"t": "n", "v": 46356} and c[(1, 3)]["i"] == "30/11/2026"
    assert c[(2, 3)]["i"] == "03/11/2026 18:30" and c[(2, 3)]["s"]["nf"] == "dd/mm/yyyy hh:mm"
    assert c[(5, 0)]["v"] == {"t": "s", "v": "00123"} and c[(5, 0)]["i"] == "'00123"
    # Las fórmulas se calculan con el motor de REQUIEM (sin los prefijos _xlfn. del archivo).
    assert c[(1, 4)]["i"] == "=B2*C2" and c[(1, 4)]["v"] == {"t": "n", "v": 2220}
    assert c[(4, 1)]["v"] == {"t": "n", "v": 25}
    assert c[(4, 4)]["i"] == '=XLOOKUP("Taladro",A2:A4,E2:E4)' and c[(4, 4)]["v"] == {"t": "n", "v": 4999.6}
    assert c[(5, 1)]["v"] == {"t": "n", "v": 42}  # entre hojas
    assert c[(5, 2)]["v"] == {"t": "e", "v": "#NAME?"}
    # Formato: negritas y colores; el tema de Office se resuelve; texto negro solo sobre relleno.
    assert c[(0, 0)]["s"]["b"] is True and c[(0, 0)]["s"]["bg"] == "#1F4E78" and c[(0, 0)]["s"]["fc"] == "#FFFFFF"
    assert c[(0, 1)]["s"]["bg"] == "#95B3D7"  # acento 1 del tema de openpyxl (4F81BD) aclarado 40 %
    assert c[(1, 0)]["s"] == {"bg": "#FFF2CC", "fc": "#000000"}
    assert c[(2, 0)]["s"] == {"i": True}  # la fuente Aptos no existe en REQUIEM: queda la predeterminada
    assert c[(4, 4)]["s"]["bb"] == {"s": "double", "c": "#FF0000"}
    assert c[(6, 0)]["s"] == {"ha": "center", "va": "middle", "wr": True}

    # Nombres definidos: los del libro y los de una hoja (los ocultos se informan; los internos de Excel, no).
    otra = wb["sheets"][1]["id"]
    assert wb["names"] == [
        {"name": "Base", "scope": otra, "formula": "=Otra!$A$1", "comment": None},
        {"name": "Precios_IVA", "scope": None, "formula": "=Ventas!$C$2:$C$4", "comment": "Con IVA"},
    ]
    assert cells(client, wb, otra)[(0, 1)]["v"] == {"t": "n", "v": pytest.approx(21 + 185 + 1249.9 + 389.5)}
    assert c[(5, 3)]["v"] == {"t": "e", "v": "#VALUE!"}  # =Precios_IVA*2: un rango donde va un valor, como Excel

    assert [(v["kind"], v["f1"], v["ranges"]) for v in ventas["validations"]] == [("list", "Sí, No", [[1, 5, 1, 5]])]
    rules = [(r["type"], r["op"], r["f1"], r["ranges"], r["style"]) for r in ventas["cond_formats"]]
    assert rules == [("cell", "gt", "10", [[1, 1, 3, 1]], {"b": True})]
    codes = {w["code"] for w in report["warnings"]}
    assert {"comments", "defined_names", "unknown_functions"} <= codes and "charts" not in codes
    (bars,) = [o for o in ventas["objects"] if o["kind"] == "chart"]  # el gráfico de columnas viene con sus rangos
    assert (
        bars["chart"] == "column"
        and bars["series"][0]["values"] == "=Ventas!$B$2:$B$4"
        and (bars["r"], bars["c"]) == (1, 7)
    )
    assert "validations" not in codes and "conditional_formats" not in codes
    assert warning(report, "unknown_functions")["items"] == ["FOOBAR"]
    assert warning(report, "fonts")["items"] == ["Aptos"]
    assert warning(report, "defined_names")["items"] == ["Oculto"]
    # openpyxl no guarda resultados: nada que comparar, y se dice.
    assert report["checked"] == 0 and report["unverified"] == 9 and report["mismatch_count"] == 0
    assert [s["formulas"] for s in report["sheets"]] == [8, 1, 0]
    # Cuenta como importación del plan.
    assert client.get("/api/organizations/current/subscription").json()["tools"]["imports"]["used"] == 1


def test_macros_are_dropped_with_a_warning_and_bad_files_are_refused(client, monkeypatch):
    client.register("ana@example.com")
    plain = sample_book()
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(plain)) as src, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("xl/vbaProject.bin", b"\x00" * 64)
    got = upload(client, "Con macros.xlsm", buf.getvalue())
    assert warning(got["report"], "macros") is not None
    assert cells(client, got["workbook"], got["workbook"]["sheets"][0]["id"])[(1, 4)]["v"]["v"] == 2220

    def refused(name, content, code):
        assert upload(client, name, content, status=422)["error"]["code"] == code

    refused("vacio.xlsx", b"", "import.empty")
    refused("informe.pdf", b"%PDF-1.4", "import.unsupported_format")
    refused("libro.ods", b"PK\x03\x04", "import.corrupt")
    not_ods = io.BytesIO()
    with zipfile.ZipFile(not_ods, "w") as z:
        z.writestr("mimetype", "application/zip")
        z.writestr("content.xml", "<x/>")
    refused("libro.ods", not_ods.getvalue(), "import.unsupported_format")
    refused("viejo.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, "import.corrupt")  # .xls dañado
    refused("viejo.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, "import.legacy_or_encrypted")
    refused("datos.csv", plain, "import.extension_mismatch")
    refused("datos.xlsx", b"a,b\n1,2\n", "import.extension_mismatch")
    refused("roto.xlsx", plain[: len(plain) // 2], "import.corrupt")
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", "0" * 20_000_000)
    refused("bomba.xlsx", bomb.getvalue(), "import.suspicious")
    refused("binario.csv", b"\x00\x01\x02" * 100, "import.binary")
    monkeypatch.setattr("app.sheets.files.xlsx_read.MAX_SHEET_CELLS", 10)
    refused("grande.xlsx", plain, "import.too_many_cells")
    # Nada de lo rechazado dejó libros a medias.
    assert [w["name"] for w in client.get("/api/workbooks").json()] == ["Con macros"]


def test_imports_respect_the_plan_and_permissions(client, make_client, owner_engine):
    client.register("ana@example.com")
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    org = client.get("/api/auth/me").json()["active_organization"]["id"]
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org})
    assert upload(viewer, "a.csv", b"a,b\n1,2\n", status=403)["error"]["code"] == "auth.forbidden"
    limit = client.get("/api/organizations/current/subscription").json()["tools"]["imports"]["limit"]
    fill_usage(owner_engine, client, "imports", limit)
    err = upload(client, "a.csv", b"a,b\n1,2\n", status=402)["error"]
    assert err["code"] == "plan.limit_reached" and err["tool"] == "imports"


# ---- REQUIEM → XLSX → REQUIEM ----------------------------------------------------------------------------------


def build_requiem_book(client):
    wb, s1 = new_book(client, "Cierre")
    long_name = "Resumen del primer trimestre de 2026 por región"
    s2 = apply(client, wb, {"type": "sheet_add", "name": long_name})["new_sheet"]
    apply(
        client,
        wb,
        put(
            s1,
            (0, 0, "Producto"),
            (0, 1, "Monto"),
            (1, 0, "Martillo"),
            (1, 1, "1200.5"),
            (2, 0, "Taladro"),
            (2, 1, "15%"),
            (3, 0, "Fecha"),
            (3, 1, "30/11/2026"),
            (4, 0, "Suma"),
            (4, 1, "=SUMA(B2:B3)"),
            (5, 1, '=SI(B5>100;"alto";"bajo")'),
            (6, 1, '=CONCAT(A2;" ";A3)'),
            (7, 1, f"='{long_name}'!A1*2"),
            (8, 1, "'=no es fórmula"),
            (9, 1, "VERDADERO"),
            (10, 1, "#N/A"),
            (11, 1, "=1/0"),
            (12, 1, "=DESVEST.M(B2:B3)"),
        ),
        put(s2, (0, 0, "21")),
        {
            "type": "style",
            "sheet": s1,
            "ranges": [[0, 0, 0, 1]],
            "patch": {"b": True, "bg": "#1F4E78", "fc": "#FFFFFF"},
        },
        {
            "type": "style",
            "sheet": s1,
            "ranges": [[4, 1, 4, 1]],
            "patch": {"nf": "#,##0.00", "bb": {"s": "double", "c": "#FF0000"}},
        },
        {"type": "merge", "sheet": s1, "range": [14, 0, 14, 2]},
        {"type": "resize", "sheet": s1, "axis": "col", "start": 0, "end": 0, "size": 150},
        {"type": "resize", "sheet": s1, "axis": "row", "start": 0, "end": 0, "size": 40},
        {"type": "hide", "sheet": s1, "axis": "row", "start": 20, "end": 21},
        {"type": "freeze", "sheet": s1, "rows": 1, "cols": 1},
        {"type": "sheet_update", "sheet": s2, "color": "#00B050"},
        {"type": "sheet_rename", "sheet": s1, "name": "Cierre"},
    )
    return wb, s1, s2, long_name


def test_export_xlsx_translates_formulas_keeps_results_and_reimports_identically(client):
    client.register("ana@example.com")
    wb, s1, _s2, long_name = build_requiem_book(client)
    r = export(client, wb["id"])
    assert r.headers["content-type"] == XLSX
    assert 'filename="Cierre.xlsx"' in r.headers["content-disposition"]
    content = r.content

    formulas = load_workbook(io.BytesIO(content))
    ws = formulas["Cierre"]
    short = formulas.sheetnames[1]
    assert len(short) <= 31 and short == long_name[:31]
    assert ws["B5"].value == "=SUM(B2:B3)"
    assert ws["B6"].value == '=IF(B5>100,"alto","bajo")'
    assert ws["B7"].value == '=_xlfn.CONCAT(A2," ",A3)'
    assert ws["B8"].value == f"='{short}'!A1*2"
    assert ws["B13"].value == "=_xlfn.STDEV.S(B2:B3)"
    assert ws["B9"].value == "=no es fórmula" and ws["B9"].data_type == "s"
    assert ws["B10"].value is True and ws["B11"].value == "#N/A" and ws["B11"].data_type == "e"
    assert ws["B4"].number_format == "dd/mm/yyyy" and ws["B4"].value == datetime(2026, 11, 30)
    assert ws["A1"].font.b and ws["A1"].fill.fgColor.rgb.endswith("1F4E78")
    assert ws["B5"].border.bottom.style == "double" and ws["B5"].number_format == "#,##0.00"
    assert [str(m) for m in ws.merged_cells.ranges] == ["A15:C15"]
    assert round(ws.column_dimensions["A"].width * 7) == 150 and ws.row_dimensions[1].height == 30
    assert ws.row_dimensions[21].hidden and ws.row_dimensions[22].hidden
    assert ws.freeze_panes == "B2"
    assert formulas[short].sheet_properties.tabColor.rgb.endswith("00B050")

    # El resultado de cada fórmula va guardado (lo ven las vistas previas que no calculan).
    results = load_workbook(io.BytesIO(content), data_only=True)["Cierre"]
    assert results["B5"].value == pytest.approx(1200.65) and results["B6"].value == "alto"
    assert results["B7"].value == "Martillo Taladro" and results["B8"].value == 42
    assert results["B12"].value == "#DIV/0!"

    # Volver a importarlo da lo mismo, y cada fórmula coincide con el resultado guardado.
    back = upload(client, "Cierre.xlsx", content)
    assert back["report"]["checked"] == 6 and back["report"]["mismatch_count"] == 0
    again = cells(client, back["workbook"], back["workbook"]["sheets"][0]["id"])
    original = cells(client, wb, s1)
    assert {k: v["v"] for k, v in again.items()} == {k: v["v"] for k, v in original.items()}
    assert again[(4, 1)]["i"] == "=SUM(B2:B3)"  # se importa en inglés, como la guarda Excel

    # Si el archivo dice otro resultado (otra aplicación calculó distinto), el informe lo muestra.
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as src, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(rb'(<c r="B5"[^>]*><f>[^<]*</f><v>)[^<]*(</v>)', rb"\g<1>999\g<2>", data)
            dst.writestr(item, data)
    tampered = upload(client, "Cierre otra.xlsx", buf.getvalue())["report"]
    assert tampered["mismatch_count"] == 1
    assert tampered["mismatches"][0] == {
        "sheet": "Cierre",
        "cell": "B5",
        "formula": "=SUM(B2:B3)",
        "file": "999",
        "requiem": "1200.65",
    }


# ---- CSV y TSV -------------------------------------------------------------------------------------------------


def test_csv_and_tsv_import_like_typing_in_the_cells(client):
    client.register("ana@example.com")
    data = 'Producto,Precio,Avance,Fecha,Total\nMartillo,"$1,200.50",15%,30/11/2026,=B2*2\nClavo,\'007,,,\n'
    got = upload(client, "Inventario.csv", data.encode())
    sheet = got["workbook"]["sheets"][0]
    assert got["workbook"]["name"] == "Inventario" and sheet["name"] == "Inventario"
    assert got["report"]["format"] == "csv" and got["report"]["details"]["delimiter"] == ","
    c = cells(client, got["workbook"], sheet["id"])
    assert c[(1, 1)]["v"] == {"t": "n", "v": 1200.5} and c[(1, 1)]["s"]["nf"].startswith("$")
    assert c[(1, 2)]["v"] == {"t": "n", "v": 0.15} and c[(1, 3)]["v"] == {"t": "n", "v": 46356}
    assert c[(1, 4)]["v"] == {"t": "n", "v": 2401} and c[(2, 1)]["v"] == {"t": "s", "v": "007"}

    # Separado por «;» con coma decimal (Excel en español) y en Windows-1252.
    latin = "Artículo;Importe\nTornillería;1.200,50\n".encode("cp1252")
    got = upload(client, "España.csv", latin)
    assert got["workbook"]["settings"]["decimal"] == "," and got["report"]["details"]["encoding"] == "Windows-1252"
    c = cells(client, got["workbook"], got["workbook"]["sheets"][0]["id"])
    assert c[(1, 0)]["v"]["v"] == "Tornillería" and c[(1, 1)]["v"] == {"t": "n", "v": 1200.5}

    got = upload(client, "Pedidos.tsv", b"Pedido\tMonto\n1001\t250\n")
    assert got["report"]["format"] == "tsv"
    c = cells(client, got["workbook"], got["workbook"]["sheets"][0]["id"])
    assert c[(1, 1)]["v"] == {"t": "n", "v": 250}


def test_csv_and_tsv_export_show_values_as_seen_and_block_formula_injection(client, make_client):
    client.register("ana@example.com")
    wb, s1, s2, _long = build_requiem_book(client)
    apply(client, wb, put(s1, (16, 0, "'+cmd|' /C calc'!A0"), (17, 0, "'@SUMA(1)"), (18, 0, "-5"), (19, 0, "'-hola")))
    r = export(client, wb["id"], "csv", s1)
    assert r.headers["content-type"].startswith("text/csv")
    assert 'filename="Cierre - Cierre.csv"' in r.headers["content-disposition"]
    text = r.content.decode("utf-8")
    assert text.startswith("﻿") and "\r\n" in text
    rows = list(csv.reader(io.StringIO(text[1:])))
    assert rows[1][:2] == ["Martillo", "1200.5"] and rows[2][1] == "15%" and rows[3][1] == "30/11/2026"
    assert rows[4][1] == "1,200.65" and rows[5][1] == "alto" and rows[9][1] == "VERDADERO"
    assert rows[8][1] == "'=no es fórmula" and rows[16][0] == "'+cmd|' /C calc'!A0" and rows[17][0] == "'@SUMA(1)"
    assert rows[18][0] == "-5" and rows[19][0] == "'-hola"
    # Por omisión, la primera hoja visible; TSV con tabulador.
    tsv = export(client, wb["id"], "tsv").content.decode("utf-8")
    assert tsv.splitlines()[0] == "﻿Producto\tMonto"
    other = export(client, wb["id"], "csv", s2).content.decode("utf-8")
    assert other.strip() == "﻿21"
    # Con coma decimal se separa con «;» (como Excel en español).
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"decimal": ","}})
    rows = list(csv.reader(io.StringIO(export(client, wb["id"], "csv", s1).content.decode()[1:]), delimiter=";"))
    assert rows[4][1] == "1.200,65"

    # Exportar requiere poder leer; otra organización no ve el libro.
    stranger = make_client()
    stranger.register("beto@example.com")
    assert export(stranger, wb["id"], status=404).json()["error"]["code"] == "workbook.not_found"
    assert export(client, wb["id"], "pdf", status=422).status_code == 422


def test_export_limits(client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, *[(r, 0, str(r)) for r in range(20)]))
    monkeypatch.setattr("app.sheets.files.service.MAX_EXPORT_CELLS", 10)
    assert export(client, wb["id"], status=422).json()["error"]["code"] == "export.too_large"
    monkeypatch.setattr("app.sheets.files.service.MAX_DELIMITED_FIELDS", 10)
    assert export(client, wb["id"], "csv", status=422).json()["error"]["code"] == "export.too_large"
    assert sheet_ops.MAX_SHEET_CELLS == 200_000


# ---- verificación independiente con LibreOffice -----------------------------------------------------------------

SOFFICE = shutil.which("soffice")
_RECALC_ALWAYS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


def libreoffice_convert(tmp_path, content: bytes, name: str, to: str) -> bytes:
    """Abre el archivo con LibreOffice (recalculando todo con su propio motor) y lo guarda en otro formato."""
    profile = tmp_path / "perfil"
    (profile / "user").mkdir(parents=True, exist_ok=True)
    (profile / "user" / "registrymodifications.xcu").write_text(_RECALC_ALWAYS)
    src, out = tmp_path / "entrada", tmp_path / "salida"
    src.mkdir(exist_ok=True)
    out.mkdir(exist_ok=True)
    (src / name).write_bytes(content)
    subprocess.run(  # noqa: S603 - binario del sistema y archivos propios de la prueba
        [
            SOFFICE,
            f"-env:UserInstallation=file://{profile}",
            "--headless",
            "--convert-to",
            to,
            "--outdir",
            str(out),
            str(src / name),
        ],
        check=True,
        capture_output=True,
        timeout=180,
    )
    return (out / (name.rsplit(".", 1)[0] + "." + to.split(":")[0])).read_bytes()


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_opens_our_xlsx_and_its_engine_agrees_with_requiem(client, tmp_path):
    client.register("ana@example.com")
    wb, s1, _s2, _long = build_requiem_book(client)
    ours = export(client, wb["id"]).content
    theirs = libreoffice_convert(tmp_path, ours, "Cierre.xlsx", "xlsx")
    # LibreOffice conservó cada fórmula y la calculó con su motor.
    lo = load_workbook(io.BytesIO(theirs))["Cierre"]
    assert lo["B5"].value == "=SUM(B2:B3)" and lo["B6"].value == '=IF(B5>100,"alto","bajo")'
    lo_values = load_workbook(io.BytesIO(theirs), data_only=True)["Cierre"]
    assert lo_values["B5"].value == pytest.approx(1200.65) and lo_values["B7"].value == "Martillo Taladro"
    # Importar el archivo de LibreOffice: cada fórmula de REQUIEM da lo mismo que calculó LibreOffice.
    # (LibreOffice guarda VERDADERO y #N/A como las fórmulas =TRUE() y =#N/A: son 8 y no 6.)
    report = upload(client, "Cierre LibreOffice.xlsx", theirs)["report"]
    assert report["checked"] == 8 and report["mismatch_count"] == 0, report["mismatches"]
    assert cells(client, wb, s1)[(4, 1)]["v"] == {"t": "n", "v": pytest.approx(1200.65)}


# Diferencias conocidas entre LibreOffice y Excel en los casos de test_formula_functions (REQUIEM sigue a Excel).
LIBREOFFICE_DIFFERS = {
    # LibreOffice calcula distinto que Excel.
    "=0^0": "Excel da #NUM!; LibreOffice, 1",
    '="a"<TRUE': "en Excel los lógicos van después del texto al comparar",
    "=MROUND(5,-2)": "Excel da #NUM! si los signos son distintos",
    "=COUNTIF(G1:G5,3)": "Excel cuenta el texto «3» como 3 en CONTAR.SI",
    '=TEXTJOIN("-",FALSE,G2:G4)': "LibreOffice une VERDADERO como 1",
    "=TYPE(A1:B2)": "Excel da 64 para un rango",
    "=DAY(60)": "Excel cuenta el 29/02/1900 (error histórico de Lotus 1-2-3)",
    "=DATE(1900,1,1)": "antes del 1/3/1900 LibreOffice numera las fechas un día después que Excel",
    '=SUM("3",TRUE,G1:G2)': "Excel convierte el texto «3» escrito como argumento",
    "=ROUND(1)": "Excel no acepta REDONDEAR con un argumento",
    "=SUBTOTAL(9,1,2)": "Excel solo acepta referencias en SUBTOTALES; LibreOffice suma los números",
    # Referencia circular: Excel muestra 0 con un aviso; Google Sheets y REQUIEM, #REF!; LibreOffice, Err:522.
    "=Ciclo!A1": "referencia circular",
    # El perfil de LibreOffice está en inglés de EE. UU. (meses en inglés, fechas mes/día).
    '=TEXT(46356,"dddd d ""de"" mmmm")': "configuración regional",
    '=YEAR("30/11/2026")': "configuración regional",
    '=DATEVALUE("15/03/2026")': "configuración regional",
    # Depende de la celda en la que se calcula.
    "=ROW()": "celda distinta",
}


def _lo_explains(formula: str, expected, got) -> bool:
    if formula in LIBREOFFICE_DIFFERS:
        return True
    if ("XLOOKUP(" in formula or "XMATCH(" in formula) and got == {"t": "e", "v": "#NAME?"}:
        return True  # LibreOffice agregó BUSCARX y COINCIDIRX en la versión 24.8
    # LibreOffice exporta varios errores como #VALUE! o #N/A (sus códigos internos no tienen equivalente exacto).
    return isinstance(expected, str) and expected.startswith("#") and got is not None and got["t"] == "e"


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_function_cases_agree_with_libreoffice_except_known_differences(tmp_path):
    from app.sheets import values
    from app.sheets.calc.lexer import ALL_ERRORS
    from app.sheets.files.xlsx_read import _typed
    from tests.test_formula_functions import CASES, DATOS

    names = {"Datos": "Datos", "Hoja 2": "Hoja 2", "Ciclo": "Ciclo"}
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    for ref, v in DATOS.items():
        if isinstance(v, str) and v.startswith("="):
            ws[ref] = "=" + to_excel(v, ".", names)
        elif isinstance(v, str):
            typed = values.parse_input(v, decimal=".", dmy=True).value
            ws[ref] = typed["v"]
            if typed["t"] == "s":
                ws[ref].data_type = "s"
        else:
            ws[ref] = v
    other = book.create_sheet("Hoja 2")
    other["A1"], other["B1"] = 100, "=A1*2"
    loop = book.create_sheet("Ciclo")
    loop["A1"], loop["B1"] = "=B1", "=A1"
    rows = []
    for i, (formula, expected) in enumerate(CASES):
        if (f := to_excel(formula, ".", names)) is not None and "RAND" not in f and "NOW" not in f and "TODAY" not in f:
            ws.cell(row=200 + i, column=26).value = "=" + f
            rows.append((200 + i, formula, expected))
    computed = load_workbook(
        io.BytesIO(libreoffice_convert(tmp_path, xlsx_bytes(book), "casos.xlsx", "xlsx")), data_only=True
    )
    unexplained = []
    for row, formula, expected in rows:
        got = _typed(computed["Datos"].cell(row=row, column=26).value)
        if isinstance(expected, str) and expected in ALL_ERRORS:
            same = got == {"t": "e", "v": expected}
        elif isinstance(expected, bool):
            same = got == {"t": "b", "v": expected}
        elif isinstance(expected, int | float):
            same = got is not None and got["t"] == "n" and math.isclose(got["v"], expected, rel_tol=1e-9, abs_tol=1e-9)
        else:
            same = (got or {"t": "s", "v": ""}) == {"t": "s", "v": expected}
        if not same and not _lo_explains(formula, expected, got):
            unexplained.append((formula, expected, got))
    assert len(rows) > 350 and unexplained == []


def test_a_manipulated_file_cannot_break_sheet_names_or_merges(client):
    """Excel nunca escribe estos casos, pero un archivo manipulado podría: se corrigen con aviso, sin errores."""
    client.register("ana@example.com")
    book = XWorkbook()
    ws = book.active
    ws.title = "Ventas"
    ws["A1"] = 1
    ws.merge_cells("A3:B4")
    book.create_sheet("Otra")["A1"] = 2
    book.create_sheet("Tercera")["A1"] = 3
    long = "L" * 120
    ws["B1"] = f"='{long}'!A1*10"  # una fórmula y un nombre que apuntan a la hoja de nombre demasiado largo
    book.defined_names["Tercero"] = DefinedName("Tercero", attr_text=f"'{long}'!$A$1")
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes(book))) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/workbook.xml":
                data = data.replace(b'name="Otra"', b'name="ventas"').replace(
                    b'name="Tercera"', b'name="' + b"L" * 120 + b'"'
                )
            dst.writestr(item, data)
    got = upload(client, "manipulado.xlsx", out.getvalue())
    names = [s["name"] for s in got["workbook"]["sheets"]]
    assert names[0] == "Ventas" and names[1].casefold() != "ventas" and names[2] == "L" * 100
    assert warning(got["report"], "sheet_names")["items"] == ["L" * 40]
    assert got["workbook"]["sheets"][0]["merges"] == [[2, 0, 3, 1]]
    # La fórmula y el nombre siguen a la hoja con su nombre nuevo.
    b1 = cells(client, got["workbook"], got["workbook"]["sheets"][0]["id"])[(0, 1)]
    assert b1["i"] == f"={'L' * 100}!A1*10" and b1["v"] == {"t": "n", "v": 30}  # (sin comillas: no las necesita)
    assert got["workbook"]["names"][0]["formula"] == f"={'L' * 100}!$A$1"


def test_sheet_names_are_made_valid_and_unique():
    from app.sheets.files.service import safe_sheet_names

    assert safe_sheet_names(["Ventas", "ventas", "a?b/c", "", "Hoja 4", "x" * 150]) == [
        "Ventas",
        "ventas (2)",
        "a b c",
        "Hoja 4",
        "Hoja 4 (2)",
        "x" * 100,
    ]


# ---- ODS (LibreOffice / OpenOffice) ------------------------------------------------------------------------------

ODS = "application/vnd.oasis.opendocument.spreadsheet"


def test_openformula_travels_between_requiem_and_ods():
    from app.sheets.files.odf_formulas import from_odf, to_odf
    from app.sheets.files.ods_write import paragraphs

    sheets = {"Hoja 1", "Mi hoja", "Ciclo"}
    assert from_odf("of:=SUM([.A1:.A3];[$'Mi hoja'.B1])") == ("=SUM(A1:A3,'Mi hoja'!B1)", False)
    assert from_odf('of:=COM.MICROSOFT.CONCAT([.A1];" ";[.$B$2])') == ('=CONCAT(A1," ",$B$2)', False)
    assert from_odf("of:=IF(TRUE();1;SUM([.C:.C]))")[0] == "=IF(TRUE(),1,SUM(C:C))"
    assert from_odf("of:=[$Ciclo.A1:.B2]")[0] == "=Ciclo!A1:B2"
    assert from_odf("of:=['file:///x.ods'#$Hoja1.A1]") == ("=#REF!", True)
    assert from_odf("of:=[.#REF!]+1")[0] == "=#REF!+1"
    assert from_odf('of:="[.A1]"&[.A1]')[0] == '="[.A1]"&A1'  # dentro de un texto no se toca
    assert from_odf("texto") == (None, False)
    assert to_odf("=SUMA(A1:A3;'Mi hoja'!B1)", ".", sheets) == "of:=SUM([.A1:.A3];[$'Mi hoja'.B1])"
    assert to_odf('=SI(A1>1,5;VERDADERO;"no")', ",", sheets) == 'of:=IF([.A1]>1.5;TRUE();"no")'
    assert to_odf("=CONCAT(A1;B:B)+Nada!A1+Ciclo!$A$1", ".", sheets) == (
        "of:=COM.MICROSOFT.CONCAT([.A1];[.B:.B])+#REF!+[$Ciclo.$A$1]"
    )
    assert to_odf("=SUMA(", ".", sheets) is None
    # Texto en ODF: los espacios repetidos, tabuladores y saltos de línea se escriben aparte.
    assert paragraphs("a b") == "<text:p>a b</text:p>"
    assert (
        paragraphs("  a\tb  \nc")
        == '<text:p><text:s text:c="2"/>a<text:tab/>b<text:s text:c="2"/></text:p><text:p>c</text:p>'
    )


def test_number_formats_travel_between_excel_codes_and_ods():
    from xml.etree import ElementTree

    from app.sheets.files.odf_numfmt import NS, excel_code, odf_number_styles, styles_by_name

    def back(code):
        xml = odf_number_styles(code, "N1")
        if xml is None:
            return None
        root = ElementTree.fromstring("<r " + " ".join(f'xmlns:{k}="{v}"' for k, v in NS.items()) + f">{xml}</r>")  # noqa: S314 - XML generado por la prueba
        return excel_code("N1", styles_by_name(list(root)))

    for same in ["0", "0.00", "#,##0", "#,##0.00", "#,#00", "0%", "0.00%", "0.00E+00", "#,##0,", "dd/mm/yyyy"]:
        assert back(same) == same, same
    for same in [
        "dd/mm/yyyy hh:mm",
        "hh:mm",
        "h:mm:ss",
        "[h]:mm",
        "d mmm yyyy",
        "hh:mm AM/PM",
        "@",
        "#,##0.00;[Red]-#,##0.00",
    ]:
        assert back(same) == same, same
    assert back('"$"#,##0.00') == "$#,##0.00"
    assert back("# ?/?") is None  # las fracciones no tienen equivalente: quedan con el formato automático


def test_export_ods_keeps_everything_and_reimports_identically(client):
    client.register("ana@example.com")
    wb, s1, _s2, long_name = build_requiem_book(client)
    r = export(client, wb["id"], "ods")
    assert r.headers["content-type"] == ODS and 'filename="Cierre.ods"' in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        first = z.infolist()[0]
        assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
        content = z.read("content.xml").decode()
    assert 'table:formula="of:=SUM([.B2:.B3])"' in content
    assert "COM.MICROSOFT.CONCAT" in content and "COM.MICROSOFT.STDEV.S" in content
    assert f"[$'{long_name}'.A1]" in content  # en ODS los nombres de hoja no se recortan

    back = upload(client, "Cierre.ods", r.content)
    assert back["report"]["format"] == "ods" and back["report"]["mismatch_count"] == 0
    assert back["report"]["checked"] == 7  # las 6 fórmulas + el #N/A escrito a mano, que en ODS va como =#N/A
    got_wb = back["workbook"]
    assert [s["name"] for s in got_wb["sheets"]] == ["Cierre", long_name]
    original, again = cells(client, wb, s1), cells(client, got_wb, got_wb["sheets"][0]["id"])
    assert {k: v["v"] for k, v in again.items()} == {k: v["v"] for k, v in original.items()}
    for key in [(0, 0), (0, 1), (4, 1), (3, 1), (2, 1)]:
        assert again[key]["s"] == original[key]["s"], key
    assert again[(4, 1)]["i"] == "=SUM(B2:B3)" and again[(3, 1)]["i"] == "30/11/2026"
    meta, orig = got_wb["sheets"][0], wb_meta(client, wb)
    for field in ("merges", "frozen_rows", "frozen_cols", "hidden_rows", "col_widths", "row_heights"):
        assert meta[field] == orig[field], field
    assert got_wb["sheets"][1]["color"] == "#00B050"


def wb_meta(client, wb):
    return client.get(f"/api/workbooks/{wb['id']}").json()["sheets"][0]


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_reads_our_ods_and_requiem_reads_libreoffice_ods(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, _s2, _long = build_requiem_book(client)
    # LibreOffice abre nuestro ODS, recalcula con su motor y lo guarda como XLSX: fórmulas y resultados intactos.
    xlsx = libreoffice_convert(tmp_path / "a", export(client, wb["id"], "ods").content, "Cierre.ods", "xlsx")
    ws = load_workbook(io.BytesIO(xlsx))["Cierre"]
    assert ws["B5"].value == "=SUM(B2:B3)" and ws["B6"].value == '=IF(B5>100,"alto","bajo")'
    vals = load_workbook(io.BytesIO(xlsx), data_only=True)["Cierre"]
    assert (
        vals["B5"].value == pytest.approx(1200.65) and vals["B7"].value == "Martillo Taladro" and vals["B8"].value == 42
    )
    assert vals["B4"].value == datetime(2026, 11, 30) and ws["A1"].font.b
    # (El inmovilizado va en settings.xml, que LibreOffice solo aplica con una ventana abierta, no al convertir sin
    # pantalla: lo prueba la ida y vuelta con REQUIEM.)
    # Un ODS escrito por LibreOffice (con formatos): REQUIEM lo importa y cada fórmula coincide con LibreOffice.
    lo_ods = libreoffice_convert(tmp_path / "b", export(client, wb["id"]).content, "Cierre.xlsx", "ods")
    got = upload(client, "Cierre LibreOffice.ods", lo_ods)
    report = got["report"]
    assert report["format"] == "ods" and report["checked"] >= 6 and report["mismatch_count"] == 0, report["mismatches"]
    sheet = got["workbook"]["sheets"][0]
    assert sheet["merges"] == [[14, 0, 14, 2]]
    # LibreOffice pasa el ancho de Excel (en caracteres) a su medida con sus propias fuentes: ±10 %.
    assert sheet["hidden_rows"] == [[20, 21]] and abs(sheet["col_widths"]["0"] - 150) <= 15
    c = cells(client, got["workbook"], sheet["id"])
    assert c[(0, 0)]["s"]["b"] is True and c[(0, 0)]["s"]["bg"] == "#1F4E78" and c[(0, 0)]["s"]["fc"] == "#FFFFFF"
    assert c[(4, 1)]["s"]["nf"] == "#,##0.00" and c[(4, 1)]["s"]["bb"]["s"] == "double"
    assert c[(3, 1)]["v"] == {"t": "n", "v": 46356} and c[(3, 1)]["i"] == "30/11/2026"


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_function_cases_written_by_libreoffice_as_ods_agree_with_requiem(client, tmp_path):
    """Los casos de las 190 funciones, guardados por LibreOffice en ODS (OpenFormula), importados en REQUIEM."""
    from app.sheets.files.ods_read import read_ods
    from tests.test_formula_functions import CASES, DATOS

    client.register("ana@example.com")
    names = {"Datos": "Datos", "Hoja 2": "Hoja 2", "Ciclo": "Ciclo"}
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    from app.sheets import values

    for ref, v in DATOS.items():
        if isinstance(v, str) and v.startswith("="):
            ws[ref] = "=" + to_excel(v, ".", names)
        elif isinstance(v, str):
            typed = values.parse_input(v, decimal=".", dmy=True).value
            ws[ref] = typed["v"]
            if typed["t"] == "s":
                ws[ref].data_type = "s"
        else:
            ws[ref] = v
    other = book.create_sheet("Hoja 2")
    other["A1"], other["B1"] = 100, "=A1*2"
    loop = book.create_sheet("Ciclo")
    loop["A1"], loop["B1"] = "=B1", "=A1"
    rows = {}
    for i, (formula, expected) in enumerate(CASES):
        if (f := to_excel(formula, ".", names)) is not None and "RAND" not in f and "NOW" not in f and "TODAY" not in f:
            ws.cell(row=200 + i, column=26).value = "=" + f
            rows[(199 + i, 25)] = (formula, expected)
    lo_ods = libreoffice_convert(tmp_path, xlsx_bytes(book), "casos.xlsx", "ods")
    imported = upload(client, "casos.ods", lo_ods)
    sheet = imported["workbook"]["sheets"][0]
    ours = cells(client, imported["workbook"], sheet["id"], (199, 25, 199 + len(CASES), 25))
    theirs = read_ods(lo_ods, max_uncompressed=100 * 1024 * 1024).sheets[0].cached
    unexplained = []
    for key, (formula, expected) in rows.items():
        got, lo = ours[key]["v"], theirs.get(key)
        same = lo is None or (
            math.isclose(got["v"], lo["v"], rel_tol=1e-9, abs_tol=1e-9)
            if got and lo and got["t"] == lo["t"] == "n"
            else (got or {"t": "s", "v": ""}) == lo
        )
        if not same and not _lo_explains(formula, expected, lo):
            unexplained.append((formula, got, lo))
    assert len(rows) > 350 and unexplained == []


def test_ods_safety_macros_encryption_and_huge_repeats(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Base")
    apply(client, wb, put(s1, (0, 0, "1"), (1, 0, "=A1*2")))
    base = export(client, wb["id"], "ods").content

    def patched(extra=None, replace=None):
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(base)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                data = src.read(item.filename)
                if replace and item.filename in replace:
                    data = replace[item.filename](data)
                dst.writestr(item, data)
            for name, data in (extra or {}).items():
                dst.writestr(name, data)
        return out.getvalue()

    # Macros de LibreOffice Basic: se avisa; no se importan ni se ejecutan.
    got = upload(client, "macros.ods", patched(extra={"Basic/Standard/Module1.xml": "<x/>"}))
    assert warning(got["report"], "macros") is not None
    assert cells(client, got["workbook"], got["workbook"]["sheets"][0]["id"])[(1, 0)]["v"] == {"t": "n", "v": 2}
    # Cifrado: se pide quitar la contraseña.
    encrypted = patched(
        replace={
            "META-INF/manifest.xml": lambda d: d.replace(
                b"</manifest:manifest>", b"<manifest:encryption-data/></manifest:manifest>"
            )
        }
    )
    assert upload(client, "cifrado.ods", encrypted, status=422)["error"]["code"] == "import.encrypted"

    # Un millón de filas repetidas y columnas enteras con formato: se leen sin expandirlas.
    def huge(content):
        row = (
            b'<table:table-row table:number-rows-repeated="1048000">'
            b'<table:table-cell table:number-columns-repeated="16000" table:style-name="ce1"/></table:table-row>'
        )
        return content.replace(b"</table:table>", row + b"</table:table>", 1)

    got = upload(client, "enorme.ods", patched(replace={"content.xml": huge}))
    assert got["report"]["sheets"][0]["cells"] == 2


# ---- nombres definidos ------------------------------------------------------------------------------------------


def names_book(client):
    """Un libro con nombres del libro y de una hoja, un nombre que usa otro nombre y un comentario."""
    wb, s1 = new_book(client, "Nombres")
    s2 = apply(client, wb, {"type": "sheet_add"})["new_sheet"]
    apply(
        client,
        wb,
        put(s1, (0, 0, "10"), (1, 0, "20"), (2, 0, "30"), (0, 1, "0.16"), (4, 0, "=SUMA(Ventas)*(1+Tasa)")),
        put(s1, (5, 0, "=Doble")),
        put(s2, (0, 0, "5"), (1, 0, "=Local*2")),
        {"type": "name_put", "name": "Ventas", "formula": "A1:A3", "home": s1},
        {"type": "name_put", "name": "Tasa", "formula": "='Hoja 1'!B1", "comment": "IVA"},
        {"type": "name_put", "name": "Doble", "formula": "=SUMA(Ventas)*2"},
        {"type": "name_put", "name": "Local", "formula": "A1", "scope": s2},
    )
    return wb, s1, s2


def portable_names(workbook, comments=True):
    """Nombres sin los ids de las hojas (que cambian en cada libro): alcance = posición de la hoja."""
    pos = {s["id"]: i for i, s in enumerate(workbook["sheets"])}
    return sorted(
        (n["name"], pos.get(n["scope"]) if n["scope"] else None, n["formula"], n["comment"] if comments else None)
        for n in workbook["names"]
    )


def without_comments(names):
    return [(n, sc, f, None) for n, sc, f, _c in names]


EXPECTED_NAMES = [
    ("Doble", None, "=SUMA(Ventas)*2", None),
    ("Local", 1, "='Hoja 2'!$A$1", None),
    ("Tasa", None, "='Hoja 1'!$B$1", "IVA"),
    ("Ventas", None, "='Hoja 1'!$A$1:$A$3", None),
]
# Del archivo, las funciones llegan con su nombre en inglés (como las fórmulas de las celdas importadas).
IMPORTED_NAMES = [(n, sc, f.replace("SUMA(", "SUM("), c) for n, sc, f, c in EXPECTED_NAMES]


def test_names_travel_to_xlsx_and_ods_and_back(client):
    client.register("ana@example.com")
    wb, _s1, _s2 = names_book(client)
    assert portable_names(client.get(f"/api/workbooks/{wb['id']}").json()) == EXPECTED_NAMES
    x = load_workbook(io.BytesIO(export(client, wb["id"]).content))
    assert {n: d.attr_text for n, d in x.defined_names.items()} == {
        "Doble": "SUM(Ventas)*2",
        "Tasa": "'Hoja 1'!$B$1",
        "Ventas": "'Hoja 1'!$A$1:$A$3",
    }
    assert x.defined_names["Tasa"].comment == "IVA"
    assert {n: (d.attr_text, d.localSheetId) for n, d in x["Hoja 2"].defined_names.items()} == {
        "Local": ("'Hoja 2'!$A$1", 1)
    }
    content = zipfile.ZipFile(io.BytesIO(export(client, wb["id"], "ods").content)).read("content.xml").decode()
    assert (
        '<table:named-range table:name="Ventas" table:base-cell-address="$\'Hoja 1\'.$A$1" '
        "table:cell-range-address=\"$'Hoja 1'.$A$1:.$A$3\"/>" in content
    )
    assert (
        'table:name="Doble" table:base-cell-address="$\'Hoja 1\'.$A$1" table:expression="of:=SUM([.Ventas'
        not in content
    )
    assert 'table:expression="of:=SUM(Ventas)*2"' in content
    # Al volver a importar: los mismos nombres (los de hoja, en la hoja equivalente) y los mismos resultados.
    for fmt in ("xlsx", "ods"):
        got = upload(client, f"Nombres.{fmt}", export(client, wb["id"], fmt).content)
        # ODS no tiene comentarios para los nombres: se pierden solo ahí.
        expected = IMPORTED_NAMES if fmt == "xlsx" else without_comments(IMPORTED_NAMES)
        assert portable_names(got["workbook"], comments=fmt == "xlsx") == expected, fmt
        assert warning(got["report"], "defined_names") is None
        assert got["report"]["checked"] == 3 and got["report"]["mismatch_count"] == 0, got["report"]["mismatches"]
        sheets = got["workbook"]["sheets"]
        assert cells(client, got["workbook"], sheets[0]["id"])[(4, 0)]["v"] == {"t": "n", "v": pytest.approx(69.6)}
        assert cells(client, got["workbook"], sheets[1]["id"])[(1, 0)]["v"] == {"t": "n", "v": 10}


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_computes_our_names_and_requiem_reads_its_names(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, _s2 = names_book(client)
    for fmt in ("xlsx", "ods"):
        # LibreOffice abre nuestro archivo, calcula los nombres con su motor y los conserva.
        theirs = libreoffice_convert(tmp_path / fmt, export(client, wb["id"], fmt).content, f"Nombres.{fmt}", "xlsx")
        vals = load_workbook(io.BytesIO(theirs), data_only=True)
        assert vals["Hoja 1"]["A5"].value == pytest.approx(69.6), fmt
        assert vals["Hoja 1"]["A6"].value == 120 and vals["Hoja 2"]["A2"].value == 10, fmt
        got = upload(client, f"Nombres LibreOffice {fmt}.xlsx", theirs)
        # (LibreOffice no guarda comentarios en los nombres.)
        assert portable_names(got["workbook"], comments=False) == without_comments(IMPORTED_NAMES), fmt
        assert got["report"]["checked"] == 3 and got["report"]["mismatch_count"] == 0, got["report"]["mismatches"]
    # Un ODS escrito por LibreOffice: sus `named-range` y `named-expression` se importan.
    lo_ods = libreoffice_convert(tmp_path / "c", export(client, wb["id"]).content, "Nombres.xlsx", "ods")
    got = upload(client, "Nombres LibreOffice.ods", lo_ods)
    assert portable_names(got["workbook"], comments=False) == without_comments(IMPORTED_NAMES)
    assert got["report"]["checked"] == 3 and got["report"]["mismatch_count"] == 0, got["report"]["mismatches"]


def test_every_import_warning_has_its_text_in_spanish_and_english():
    """Cada aviso del informe de importación tiene su texto en la interfaz; si no, se vería como «Otros elementos»."""
    root = Path(__file__).resolve().parents[2]
    pattern = re.compile(r'\bwarn\(\s*"([a-z0-9_]+)"')
    codes = {
        code for p in (root / "backend" / "app" / "sheets").rglob("*.py") for code in pattern.findall(p.read_text())
    }
    assert {"tables_invalid", "table_names", "paper_size"} <= codes
    for lang in ("es", "en"):
        path = root / "frontend" / "src" / "i18n" / f"{lang}.ts"
        if not path.exists():
            pytest.skip("la interfaz no está en este directorio")
        text = path.read_text()
        block = text[text.index("importWarnings: {") :]
        block = block[: block.index("\n    },")]
        keys = set(re.findall(r"^\s+([a-z0-9_]+):", block, re.MULTILINE))
        assert sorted(codes - keys) == [], lang
