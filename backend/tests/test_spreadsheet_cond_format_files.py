"""REQUIEM Spreadsheet — fase 4: el formato condicional en los archivos (XLSX y ODS), como Excel y LibreOffice.

Las reglas se leen del XML de cada hoja: en XLSX, las de Excel 2007 con sus formatos diferenciales y la extensión `x14`
de Excel 2010+ (barras de datos con eje y color para negativos, iconos de estrellas, reglas que leen otra hoja); en
ODS, las de LibreOffice (`calcext:conditional-formats`) y, si el archivo no las tiene, las condiciones de ODF 1.2
(`style:map`). Se escriben como en el libro destino (su separador decimal y su orden de día y mes) y se revisan igual
que las del cuadro de diálogo. Al exportar, cada regla va como la guarda Excel (o LibreOffice en ODS) y el archivo
vuelve a REQUIEM con las mismas reglas.
"""

import copy
import io
import re
import zipfile
from xml.etree import ElementTree

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl.formatting.rule import CellIsRule, Rule
from openpyxl.styles import Font, PatternFill

from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_cond_format import RED, add, fills, marks, rules_of
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta, import_into
from tests.test_spreadsheet_validation_files import patch

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
_XM = "http://schemas.microsoft.com/office/excel/2006/main"
_CALCEXT = "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0"


def brief(rules):
    """Las reglas en orden de prioridad, sin su identificador ni las opciones que no usan."""
    return [{k: v for k, v in r.items() if k != "id" and v not in (None, False, 0, "")} for r in rules]


def first_rules(client, got):
    wb = got["workbook"]
    return brief(rules_of(client, wb, wb["sheets"][0]["id"]))


# ---- un libro de Excel ----------------------------------------------------------------------------------------------

# Los formatos diferenciales como los guarda Excel: el primero, el «Relleno rojo claro con texto rojo oscuro» en
# negrita; el segundo dice «sin cursiva» (no es lo mismo que no decir nada), tachado, subrayado doble, un formato de
# número y un borde superior.
_DXFS = (
    '<dxfs count="2">'
    '<dxf><font><b/><color rgb="FF9C0006"/></font><fill><patternFill><bgColor rgb="FFFFC7CE"/></patternFill></fill></dxf>'
    '<dxf><font><i val="0"/><strike/><u val="double"/></font><numFmt numFmtId="164" formatCode="0.00%"/>'
    '<border><top style="thin"><color rgb="FFE5484D"/></top></border></dxf>'
    "</dxfs>"
)
_ID = "{6A1D3E2B-0001-4C5D-9E8F-00000000000%d}"
_EXT_ID = (
    '<extLst><ext uri="{B025F937-C7B1-47D3-B67F-A62EFF666E3E}" '
    'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"><x14:id>' + _ID % 1 + "</x14:id></ext>"
    "</extLst>"
)
_RULES_2007 = (
    '<conditionalFormatting sqref="A1:A6"><cfRule type="cellIs" dxfId="0" priority="1" operator="greaterThan">'
    "<formula>10</formula></cfRule></conditionalFormatting>"
    '<conditionalFormatting sqref="B1:B6"><cfRule type="cellIs" dxfId="1" priority="2" operator="between">'
    "<formula>2</formula><formula>$M$1</formula></cfRule></conditionalFormatting>"
    # Barra de datos: lo de Excel 2007 aquí y, en la extensión x14 (al final de la hoja), el eje, el relleno sólido y
    # el color de los negativos.
    '<conditionalFormatting sqref="C1:C6"><cfRule type="dataBar" priority="3"><dataBar><cfvo type="min"/>'
    '<cfvo type="max"/><color rgb="FF638EC6"/></dataBar>' + _EXT_ID + "</cfRule></conditionalFormatting>"
    '<conditionalFormatting sqref="D1:D6"><cfRule type="colorScale" priority="4"><colorScale><cfvo type="min"/>'
    '<cfvo type="percentile" val="50"/><cfvo type="max"/><color rgb="FFF8696B"/><color rgb="FFFFEB84"/>'
    '<color rgb="FF63BE7B"/></colorScale></cfRule></conditionalFormatting>'
    '<conditionalFormatting sqref="E1:E6"><cfRule type="iconSet" priority="5"><iconSet iconSet="3Arrows" '
    'showValue="0" reverse="1"><cfvo type="percent" val="0"/><cfvo type="percent" val="33"/>'
    '<cfvo type="percent" val="67" gte="0"/></iconSet></cfRule></conditionalFormatting>'
    '<conditionalFormatting sqref="F1:F6">'
    '<cfRule type="top10" dxfId="0" priority="6" percent="1" bottom="1" rank="20"/>'
    '<cfRule type="aboveAverage" dxfId="0" priority="7" aboveAverage="0" equalAverage="1"/>'
    '<cfRule type="aboveAverage" dxfId="1" priority="8" stdDev="2"/></conditionalFormatting>'
    '<conditionalFormatting sqref="G1:G6">'
    '<cfRule type="containsText" dxfId="0" priority="9" operator="containsText" text="pag">'
    '<formula>NOT(ISERROR(SEARCH("pag",G1)))</formula></cfRule>'
    # «Comienza con» el contenido de una celda: Excel escribe la referencia en `text` y en la fórmula.
    '<cfRule type="beginsWith" dxfId="0" priority="10" operator="beginsWith" text="$M$2">'
    "<formula>LEFT(G1,LEN($M$2))=$M$2</formula></cfRule>"
    '<cfRule type="notContainsText" dxfId="0" priority="11" operator="notContains" text="a&quot;b">'
    '<formula>ISERROR(SEARCH("a""b",G1))</formula></cfRule>'
    '<cfRule type="endsWith" dxfId="0" priority="12" operator="endsWith" text="x">'
    '<formula>RIGHT(G1,LEN("x"))="x"</formula></cfRule></conditionalFormatting>'
    '<conditionalFormatting sqref="H1:H6"><cfRule type="timePeriod" dxfId="0" priority="13" timePeriod="lastWeek">'
    "<formula>AND(TODAY()-ROUNDDOWN(H1,0)&gt;=(WEEKDAY(TODAY())),TODAY()-ROUNDDOWN(H1,0)&lt;(WEEKDAY(TODAY())+7))"
    "</formula></cfRule></conditionalFormatting>"
    '<conditionalFormatting sqref="I1:I6">'
    '<cfRule type="containsBlanks" dxfId="0" priority="14"><formula>LEN(TRIM(I1))=0</formula></cfRule>'
    '<cfRule type="notContainsErrors" dxfId="1" priority="15" stopIfTrue="1"><formula>NOT(ISERROR(I1))</formula>'
    "</cfRule></conditionalFormatting>"
    '<conditionalFormatting sqref="J1:J6"><cfRule type="duplicateValues" dxfId="0" priority="16"/>'
    '<cfRule type="uniqueValues" dxfId="1" priority="17"/></conditionalFormatting>'
    # Dos rangos: Excel escribe la fórmula desde el primero de su sqref (K5); REQUIEM la ancla arriba (K1).
    '<conditionalFormatting sqref="K5:K6 K1:K2"><cfRule type="expression" dxfId="0" priority="18">'
    "<formula>MOD(ROW(K5),2)=0</formula></cfRule></conditionalFormatting>"
    '<conditionalFormatting sqref="L1:L6"><cfRule type="cellIs" dxfId="0" priority="19" operator="equal">'
    '<formula>"hola"</formula></cfRule></conditionalFormatting>'
    # Lo que REQUIEM no puede traer: de una tabla dinámica y con un vínculo a otro libro.
    '<conditionalFormatting sqref="Q1:Q6" pivot="1"><cfRule type="cellIs" dxfId="0" priority="23" '
    'operator="greaterThan"><formula>0</formula></cfRule></conditionalFormatting>'
    '<conditionalFormatting sqref="R1:R6"><cfRule type="expression" dxfId="0" priority="24">'
    "<formula>[1]Hoja1!$A$1&gt;0</formula></cfRule></conditionalFormatting>"
)
_X14_RULES = (
    '<extLst><ext uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}" '
    'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"><x14:conditionalFormattings>'
    '<x14:conditionalFormatting xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
    '<x14:cfRule type="dataBar" id="' + _ID % 1 + '"><x14:dataBar minLength="0" maxLength="100" gradient="0" '
    'axisPosition="middle"><x14:cfvo type="autoMin"/><x14:cfvo type="autoMax"/>'
    '<x14:negativeFillColor rgb="FF00B050"/><x14:axisColor rgb="FF000000"/></x14:dataBar></x14:cfRule>'
    "<xm:sqref>C1:C6</xm:sqref></x14:conditionalFormatting>"
    # Una regla que lee otra hoja: Excel la guarda solo en la extensión, con su formato diferencial adentro.
    '<x14:conditionalFormatting xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
    '<x14:cfRule type="expression" priority="20" id="' + _ID % 2 + '"><xm:f>Listas!$A$1&gt;N1</xm:f>'
    '<x14:dxf><font><b/><color rgb="FF9C0006"/></font><fill><patternFill><bgColor rgb="FFFFC7CE"/></patternFill>'
    "</fill></x14:dxf></x14:cfRule><xm:sqref>N1:N6</xm:sqref></x14:conditionalFormatting>"
    # Los iconos de Excel 2010+ (estrellas) también van solo en la extensión.
    '<x14:conditionalFormatting xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
    '<x14:cfRule type="iconSet" priority="21" id="' + _ID % 3 + '"><x14:iconSet iconSet="3Stars">'
    '<x14:cfvo type="percent"><xm:f>0</xm:f></x14:cfvo><x14:cfvo type="num"><xm:f>4</xm:f></x14:cfvo>'
    '<x14:cfvo type="percent"><xm:f>67</xm:f></x14:cfvo></x14:iconSet></x14:cfRule>'
    "<xm:sqref>O1:O6</xm:sqref></x14:conditionalFormatting>"
    # Iconos mezclados a mano: REQUIEM todavía no los tiene.
    '<x14:conditionalFormatting xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
    '<x14:cfRule type="iconSet" priority="22" id="' + _ID % 4 + '"><x14:iconSet iconSet="3Arrows" custom="1">'
    '<x14:cfvo type="percent"><xm:f>0</xm:f></x14:cfvo><x14:cfvo type="percent"><xm:f>33</xm:f></x14:cfvo>'
    '<x14:cfvo type="percent"><xm:f>67</xm:f></x14:cfvo><x14:cfIcon iconSet="3Flags" iconId="0"/>'
    '<x14:cfIcon iconSet="3Stars" iconId="1"/><x14:cfIcon iconSet="3Arrows" iconId="2"/></x14:iconSet>'
    "</x14:cfRule><xm:sqref>P1:P6</xm:sqref></x14:conditionalFormatting>"
    "</x14:conditionalFormattings></ext></extLst>"
)
S0 = {"b": True, "fc": "#9C0006", "bg": "#FFC7CE"}
S1 = {"i": False, "s": True, "u": "double", "bt": {"s": "thin", "c": "#E5484D"}, "nf": "0.00%"}


def excel_book() -> bytes:
    """Un libro como los que guarda Excel, con una regla de cada tipo."""
    book = XWorkbook()
    ws = book.active
    ws.title = "Ventas"
    for r, v in enumerate([5, 12, 3, 9, -2, 7], start=1):
        for c in range(1, 16):
            ws.cell(r, c, v)
    book.create_sheet("Listas")["A1"] = 4
    # Dos reglas cualesquiera para que openpyxl escriba la lista de formatos diferenciales (abajo se cambian).
    ws.conditional_formatting.add("Z1", CellIsRule(operator="equal", formula=["0"], font=Font(bold=True)))
    ws.conditional_formatting.add("Z2", Rule(type="expression", formula=["FALSE"]))
    content = xlsx_bytes(book)

    def sheet(xml: str) -> str:
        xml = re.sub(r"<conditionalFormatting .*?</conditionalFormatting>", "", xml, flags=re.DOTALL)
        xml = xml.replace("<pageMargins", _RULES_2007 + "<pageMargins", 1)
        return xml.replace("</worksheet>", _X14_RULES + "</worksheet>", 1)

    content = patch(content, "xl/worksheets/sheet1.xml", sheet)
    return patch(content, "xl/styles.xml", lambda xml: re.sub(r"<dxfs.*?</dxfs>", _DXFS, xml, flags=re.DOTALL))


def point(kind, value=None, color=None):
    return {k: v for k, v in (("kind", kind), ("value", value), ("color", color)) if v is not None}


def test_xlsx_from_excel_brings_every_kind_of_rule(client):
    client.register("ana@example.com")
    got = upload(client, "Ventas.xlsx", excel_book())
    col = {c: [[0, i, 5, i]] for i, c in enumerate("ABCDEFGHIJKLMNO")}
    assert first_rules(client, got) == [
        {"ranges": col["A"], "type": "cell", "op": "gt", "f1": "10", "style": S0},
        {"ranges": col["B"], "type": "cell", "op": "between", "f1": "2", "f2": "=$M$1", "style": S1},
        {
            "ranges": col["C"],
            "type": "bar",
            "bar": {
                "color": "#638EC6",
                "gradient": False,
                "negative": "#00B050",
                "axis": "middle",
                "show_value": True,
                "low": point("auto"),
                "high": point("auto"),
            },
        },
        {
            "ranges": col["D"],
            "type": "scale",
            "scale": [
                point("min", None, "#F8696B"),
                point("percentile", "50", "#FFEB84"),
                point("max", None, "#63BE7B"),
            ],
        },
        {
            "ranges": col["E"],
            "type": "icons",
            "icons": {
                "set": "3Arrows",
                "points": [
                    {"kind": "percent", "value": "33", "gte": True},
                    {"kind": "percent", "value": "67", "gte": False},
                ],
                "reverse": True,
                "show_value": False,
            },
        },
        {"ranges": col["F"], "type": "top", "rank": 20, "percent": True, "bottom": True, "style": S0},
        {"ranges": col["F"], "type": "average", "below": True, "equal": True, "style": S0},
        {"ranges": col["F"], "type": "average", "std_dev": 2, "style": S1},
        {"ranges": col["G"], "type": "text", "op": "contains", "f1": "pag", "style": S0},
        {"ranges": col["G"], "type": "text", "op": "begins", "f1": "=$M$2", "style": S0},
        {"ranges": col["G"], "type": "text", "op": "not_contains", "f1": 'a"b', "style": S0},
        {"ranges": col["G"], "type": "text", "op": "ends", "f1": "x", "style": S0},
        {"ranges": col["H"], "type": "date", "period": "last_week", "style": S0},
        {"ranges": col["I"], "type": "blanks", "style": S0},
        {"ranges": col["I"], "type": "no_errors", "style": S1, "stop": True},
        {"ranges": col["J"], "type": "duplicate", "style": S0},
        {"ranges": col["J"], "type": "unique", "style": S1},
        {"ranges": [[0, 10, 1, 10], [4, 10, 5, 10]], "type": "formula", "f1": "=MOD(ROW(K1),2)=0", "style": S0},
        {"ranges": col["L"], "type": "cell", "op": "eq", "f1": "hola", "style": S0},
        {"ranges": col["N"], "type": "formula", "f1": "=Listas!$A$1>N1", "style": S0},
        {
            "ranges": col["O"],
            "type": "icons",
            "icons": {
                "set": "3Stars",
                "points": [{"kind": "num", "value": "4", "gte": True}, {"kind": "percent", "value": "67", "gte": True}],
                "reverse": False,
                "show_value": True,
            },
        },
    ]
    # Los iconos mezclados a mano, la regla de la tabla dinámica y la que lee otro libro: se informan.
    assert warning(got["report"], "conditional_formats") == {
        "code": "conditional_formats",
        "count": 3,
        "sheets": ["Ventas"],
        "items": [],
    }
    # Y se aplican: «mayor que 10» en A (solo el 12) y la fórmula que lee la otra hoja en N (4 > N: el 3 y el -2).
    wb = got["workbook"]
    sheet = wb["sheets"][0]["id"]
    painted = fills(client, wb, sheet, (0, 0, 5, 15))
    assert {k for k in painted if k[1] == 0} == {(1, 0)}
    assert {k for k in painted if k[1] == 13} == {(2, 13), (4, 13)}
    assert marks(client, wb, sheet, (0, 0, 5, 15))[(1, 0)]["s"] == S0


# ---- un libro de REQUIEM ---------------------------------------------------------------------------------------------


def requiem_book(client):
    """Un libro de REQUIEM con reglas de cada tipo, como las pone el cuadro de diálogo (la última que se agrega queda
    primero)."""
    wb, s1 = new_book(client, "Reglas")
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Otra hoja"})["new_sheet"]
    values = ["5", "12", "3", "9", "-2", "7"]
    apply(
        client,
        wb,
        put(s1, *((r, c, v) for r, v in enumerate(values) for c in range(16))),
        put(s1, (0, 11, "4"), (0, 12, "pa")),
        put(s2, (0, 0, "4")),
    )
    scale = [
        {"kind": "min", "color": "#F8696B"},
        {"kind": "percentile", "value": "50", "color": "#FFEB84"},
        {"kind": "max", "color": "#63BE7B"},
    ]
    bar = {"color": "#638EC6", "gradient": False, "negative": "#00B050", "axis": "middle", "show_value": False}
    arrows = {
        "set": "3Arrows",
        "points": [{"kind": "percent", "value": "33"}, {"kind": "percent", "value": "67", "gte": False}],
        "reverse": True,
        "show_value": False,
    }
    stars = {"set": "3Stars", "points": [{"kind": "num", "value": "4"}, {"kind": "percent", "value": "67"}]}
    rules = [
        add(s1, [(0, 15, 5, 15)], "unique", style=RED),
        add(s1, [(0, 14, 5, 14)], "cell", op="eq", f1="hola", style=RED),
        add(s1, [(0, 13, 5, 13)], "formula", f1="='Otra hoja'!$A$1>N1", style=RED),
        add(s1, [(0, 12, 5, 12)], "icons", icons=stars),
        add(s1, [(0, 11, 5, 11)], "no_errors", style={"b": False}),
        add(s1, [(0, 11, 5, 11)], "blanks", style=RED),
        add(s1, [(0, 10, 5, 10)], "date", period="last_week", style=RED),
        add(s1, [(0, 9, 5, 9)], "text", op="ends", f1="x", style=RED),
        add(s1, [(0, 9, 5, 9)], "text", op="begins", f1="=$M$1", style=RED),
        add(s1, [(0, 9, 5, 9)], "text", op="not_contains", f1="zz", style=RED),
        add(s1, [(0, 9, 5, 9)], "text", op="contains", f1='a"b', style=RED),
        add(s1, [(0, 8, 5, 8)], "duplicate", style={"bt": {"s": "thin", "c": "#E5484D"}}),
        add(s1, [(0, 7, 5, 7)], "average", std_dev=1, style={"u": "single", "s": True}),
        add(s1, [(0, 7, 5, 7)], "average", below=True, equal=True, style=RED),
        add(s1, [(0, 6, 5, 6)], "top", rank=2, percent=True, bottom=True, style=RED),
        add(s1, [(0, 5, 5, 5)], "icons", icons=arrows),
        add(s1, [(0, 4, 5, 4)], "bar", bar=bar),
        add(s1, [(0, 3, 5, 3)], "scale", scale=scale),
        add(s1, [(0, 2, 5, 2), (8, 2, 9, 2)], "formula", f1="=MOD(ROW(),2)=0", style={"bg": "#C6EFCE", "nf": "0.00%"}),
        add(s1, [(0, 1, 5, 1)], "cell", op="between", f1="2", f2="=$L$1", style={**RED, "i": False}),
        add(s1, [(0, 0, 5, 0)], "cell", op="gt", f1="6", style={**RED, "b": True}, stop=True),
    ]
    apply(client, wb, *rules)
    return wb, s1, s2


def test_export_xlsx_keeps_the_rules_and_reimports_identically(client):
    client.register("ana@example.com")
    wb, s1, _s2 = requiem_book(client)
    mine = brief(rules_of(client, wb, s1))
    assert len(mine) == 21 and mine[0]["stop"] is True
    content = export(client, wb["id"]).content
    xml = zipfile.ZipFile(io.BytesIO(content)).read("xl/worksheets/sheet1.xml").decode()
    root = ElementTree.fromstring(xml)  # noqa: S314 - archivo propio
    blocks: dict[str, list[ElementTree.Element]] = {}
    for block in root.iter(f"{{{_MAIN}}}conditionalFormatting"):
        blocks.setdefault(block.get("sqref"), []).extend(block.findall(f"{{{_MAIN}}}cfRule"))
    (gt,) = blocks["A1:A6"]
    assert (gt.get("type"), gt.get("operator"), gt.get("priority"), gt.get("stopIfTrue")) == (
        "cellIs",
        "greaterThan",
        "1",
        "1",
    )
    # La fórmula de dos rangos se escribe desde el primero (arriba a la izquierda), como la leen Excel y LibreOffice.
    assert blocks["C1:C6 C9:C10"][0].findtext(f"{{{_MAIN}}}formula") == "MOD(ROW(),2)=0"
    texts = {r.get("type"): (r.get("text"), r.findtext(f"{{{_MAIN}}}formula")) for r in blocks["J1:J6"]}
    assert texts["containsText"] == ('a"b', 'NOT(ISERROR(SEARCH("a""b",J1)))')
    assert texts["beginsWith"] == ("$M$1", "LEFT(J1,LEN($M$1))=$M$1")
    (arrows,) = blocks["F1:F6"]
    icon_set = arrows.find(f"{{{_MAIN}}}iconSet")
    assert (icon_set.get("iconSet"), icon_set.get("reverse"), icon_set.get("showValue")) == ("3Arrows", "1", "0")
    assert [p.get("gte") for p in icon_set.findall(f"{{{_MAIN}}}cfvo")] == [None, None, "0"]
    # Lo de Excel 2010+ va en la extensión x14: la barra con eje y negativos, la regla que lee otra hoja y las estrellas.
    x14 = {
        b.findtext(f"{{{_XM}}}sqref"): b.find(f"{{{_X14}}}cfRule")
        for b in root.iter(f"{{{_X14}}}conditionalFormatting")
    }
    assert set(x14) == {"E1:E6", "N1:N6", "M1:M6"}
    data_bar = x14["E1:E6"].find(f"{{{_X14}}}dataBar")
    assert (data_bar.get("gradient"), data_bar.get("axisPosition")) == ("0", "middle")
    assert data_bar.find(f"{{{_X14}}}negativeFillColor").get("rgb") == "FF00B050"
    assert x14["N1:N6"].findtext(f"{{{_XM}}}f") == "'Otra hoja'!$A$1>N1"
    assert x14["M1:M6"].find(f"{{{_X14}}}iconSet").get("iconSet") == "3Stars"
    # De vuelta en REQUIEM: las mismas reglas, en el mismo orden.
    back = upload(client, "Reglas.xlsx", content)
    assert warning(back["report"], "conditional_formats") is None
    assert first_rules(client, back) == mine


def test_export_ods_keeps_the_rules_and_reimports_identically(client):
    client.register("ana@example.com")
    wb, s1, _s2 = requiem_book(client)
    mine = brief(rules_of(client, wb, s1))
    content = export(client, wb["id"], "ods").content
    package = zipfile.ZipFile(io.BytesIO(content))
    xml = package.read("content.xml").decode()
    formats = list(ElementTree.fromstring(xml).iter(f"{{{_CALCEXT}}}conditional-format"))  # noqa: S314
    targets = [f.get(f"{{{_CALCEXT}}}target-range-address") for f in formats]
    assert targets[0] == "'Hoja 1'.A1:'Hoja 1'.A6" and "'Hoja 1'.C1:'Hoja 1'.C6 'Hoja 1'.C9:'Hoja 1'.C10" in targets
    first = formats[0].find(f"{{{_CALCEXT}}}condition")
    assert first.get(f"{{{_CALCEXT}}}value") == ">6"
    # Los estilos de las reglas van con nombre en styles.xml, como los de LibreOffice.
    style = first.get(f"{{{_CALCEXT}}}apply-style-name")
    assert f'style:name="{style}"' in package.read("styles.xml").decode()
    conditions = {c.get(f"{{{_CALCEXT}}}value") for f in formats for c in f.iter(f"{{{_CALCEXT}}}condition")}
    assert {
        'contains-text("a""b")',
        "formula-is(MOD(ROW();2)=0)",
        "formula-is([$'Otra hoja'.$A$1]>[.N1])",
    } <= conditions
    arrows = next(f.find(f"{{{_CALCEXT}}}icon-set") for f in formats if f.find(f"{{{_CALCEXT}}}icon-set") is not None)
    assert (arrows.get(f"{{{_CALCEXT}}}icon-set-type"), arrows.get(f"{{{_CALCEXT}}}custom")) == ("3Arrows", "true")
    back = upload(client, "Reglas.ods", content)
    assert warning(back["report"], "conditional_formats") is None
    got = first_rules(client, back)
    # LibreOffice no tiene «desviación estándar» en las reglas de promedio: va como la fórmula que hace lo mismo.
    deviation = next(i for i, r in enumerate(mine) if r.get("std_dev"))
    assert got[deviation] == {
        "ranges": [[0, 7, 5, 7]],
        "type": "formula",
        "f1": "=AND(ISNUMBER(H1),H1>AVERAGE($H$1:$H$6)+1*STDEV($H$1:$H$6))",
        "style": {"u": "single", "s": True},
    }
    # Tampoco tiene «Detener si es verdad» ni «>» en los umbrales de los iconos (siempre es «>=»): en ODS no se guardan.
    assert mine[0].pop("stop") is True and "stop" not in got[0]
    arrows = next(r["icons"] for r in mine if r["type"] == "icons" and r["icons"]["set"] == "3Arrows")
    assert arrows["points"][1]["gte"] is False
    arrows["points"][1]["gte"] = True
    assert got[:deviation] + got[deviation + 1 :] == mine[:deviation] + mine[deviation + 1 :]


def test_libreoffice_style_maps_without_its_extension(client):
    """Un ODS de un programa que solo escribe las condiciones de ODF 1.2 (`style:map` en el estilo de cada celda):
    las celdas con las mismas condiciones forman una regla por condición."""
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Base")
    apply(client, wb, put(s1, (0, 0, "1")), add(s1, [(0, 0, 0, 0)], "cell", op="gt", f1="0", style=RED))
    maps = (
        '<style:style style:name="cm1" style:family="table-cell" style:parent-style-name="Default">'
        '<style:map style:condition="cell-content()&gt;5" style:apply-style-name="Rojo" '
        "style:base-cell-address=\"'Hoja 1'.B2\"/>"
        '<style:map style:condition="cell-content-is-between(1;[.$D$1])" style:apply-style-name="Rojo" '
        "style:base-cell-address=\"'Hoja 1'.B2\"/></style:style>"
        '<style:style style:name="cm2" style:family="table-cell" style:parent-style-name="Default">'
        '<style:map style:condition="is-true-formula(LEN(TRIM([.C2]))=0)" style:apply-style-name="Negrita" '
        "style:base-cell-address=\"'Hoja 1'.C2\"/>"
        '<style:map style:condition="is-true-formula(MOD([.C2];2)=1)" style:apply-style-name="Negrita" '
        "style:base-cell-address=\"'Hoja 1'.C2\"/>"
        '<style:map style:condition="cell-content-is-whatever()" style:apply-style-name="Negrita" '
        "style:base-cell-address=\"'Hoja 1'.C2\"/></style:style>"
    )
    named = (
        '<style:style style:name="Rojo" style:family="table-cell" style:parent-style-name="Default">'
        '<style:text-properties fo:color="#9C0006" fo:font-weight="bold"/>'
        '<style:table-cell-properties fo:background-color="#FFC7CE"/></style:style>'
        '<style:style style:name="Negrita" style:family="table-cell" style:parent-style-name="Default">'
        '<style:text-properties fo:font-style="italic" style:text-underline-style="solid" '
        'style:text-underline-type="double"/></style:style>'
    )
    rows = (
        '<table:table-row table:number-rows-repeated="4"><table:table-cell/>'
        '<table:table-cell table:style-name="cm1" table:number-columns-repeated="1"/>'
        '<table:table-cell table:style-name="cm2" table:number-columns-repeated="2"/></table:table-row>'
    )

    def content(xml: str) -> str:
        xml = re.sub(r"<calcext:conditional-formats>.*?</calcext:conditional-formats>", "", xml, flags=re.DOTALL)
        xml = xml.replace("</office:automatic-styles>", maps + "</office:automatic-styles>", 1)
        return re.sub(r"(<table:table-row\b.*?</table:table-row>)", r"\1" + rows, xml, count=1, flags=re.DOTALL)

    def styles(xml: str) -> str:
        return xml.replace("</office:styles>", named + "</office:styles>", 1)

    ods = patch(patch(export(client, wb["id"], "ods").content, "content.xml", content), "styles.xml", styles)
    got = upload(client, "ODF 1.2.ods", ods)
    red = {"b": True, "fc": "#9C0006", "bg": "#FFC7CE"}
    lined = {"i": True, "u": "double"}
    assert first_rules(client, got) == [
        {"ranges": [[1, 1, 4, 1]], "type": "cell", "op": "gt", "f1": "5", "style": red},
        {"ranges": [[1, 1, 4, 1]], "type": "cell", "op": "between", "f1": "1", "f2": "=$D$1", "style": red},
        {"ranges": [[1, 2, 4, 3]], "type": "blanks", "style": lined},
        {"ranges": [[1, 2, 4, 3]], "type": "formula", "f1": "=MOD(C2,2)=1", "style": lined},
    ]
    assert warning(got["report"], "conditional_formats")["count"] == 1  # la condición que REQUIEM no conoce


def test_ods_rules_from_libreoffice_with_odd_text(client):
    """LibreOffice guarda las comillas de adentro de un texto sin duplicarlas (`contains-text("a"b")`); y una entrada
    que REQUIEM no conoce se informa sin perder las demás."""
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Base")
    apply(client, wb, add(s1, [(0, 0, 5, 0)], "text", op="contains", f1="ab", style=RED))

    def content(xml: str) -> str:
        assert "'contains-text(\"ab\")'" in xml
        xml = xml.replace("'contains-text(\"ab\")'", '\'contains-text("a"b")\'', 1)
        return xml.replace(
            "</calcext:conditional-format>", "<calcext:sparkline-group/></calcext:conditional-format>", 1
        )

    got = upload(client, "LibreOffice.ods", patch(export(client, wb["id"], "ods").content, "content.xml", content))
    assert first_rules(client, got) == [
        {"ranges": [[0, 0, 5, 0]], "type": "text", "op": "contains", "f1": 'a"b', "style": RED}
    ]
    assert warning(got["report"], "conditional_formats")["count"] == 1


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_reads_our_rules_and_requiem_reads_libreoffice_rules(client, tmp_path):
    client.register("ana@example.com")
    wb, s1, _s2 = requiem_book(client)
    mine = brief(rules_of(client, wb, s1))

    def at(test):
        return next(i for i, r in enumerate(mine) if test(r))

    arrows = at(lambda r: r["type"] == "icons" and r["icons"]["set"] == "3Arrows")
    stars = at(lambda r: r["type"] == "icons" and r["icons"]["set"] == "3Stars")
    deviation, begins = at(lambda r: r.get("std_dev")), at(lambda r: r.get("op") == "begins")
    other_sheet = at(lambda r: "Otra hoja" in r.get("f1", ""))

    def without_libreoffice_gaps():
        """Nuestras reglas sin lo que LibreOffice no tiene: «Detener si es verdad», iconos al revés y «>» en los
        umbrales de los iconos."""
        out = copy.deepcopy(mine)
        out[0].pop("stop")
        out[arrows]["icons"]["reverse"] = False
        out[arrows]["icons"]["points"][1]["gte"] = True
        return out

    # Nuestro XLSX, abierto y guardado como ODS por LibreOffice. Además, LibreOffice lee el «Comienza con» de una celda
    # como un texto, quita la desviación estándar del promedio (queda «por encima del promedio»), no trae la regla que
    # lee otra hoja y pone al final las demás reglas de la extensión x14 de Excel (las estrellas).
    lo_ods = libreoffice_convert(tmp_path / "a", export(client, wb["id"]).content, "Reglas.xlsx", "ods")
    want = without_libreoffice_gaps()
    want[begins]["f1"] = "$M$1"
    want[deviation].pop("std_dev")
    want = [r for i, r in enumerate(want) if i not in (stars, other_sheet)] + [want[stars]]
    back = upload(client, "Reglas LibreOffice.ods", lo_ods)
    assert warning(back["report"], "conditional_formats") is None
    assert first_rules(client, back) == want
    # Nuestro ODS, guardado por LibreOffice como XLSX. La desviación estándar ya va como fórmula (así la escribe REQUIEM
    # en ODS); LibreOffice 24.2 no lee de un ODS «Mostrar solo el icono» y guarda el «Comienza con» de una celda sin la
    # celda (esa regla se informa).
    lo_xlsx = libreoffice_convert(tmp_path / "b", export(client, wb["id"], "ods").content, "Reglas.ods", "xlsx")
    want = without_libreoffice_gaps()
    want[arrows]["icons"]["show_value"] = True
    style = want[deviation]["style"]
    want[deviation] = {
        "ranges": [[0, 7, 5, 7]],
        "type": "formula",
        "f1": "=AND(ISNUMBER(H1),H1>AVERAGE($H$1:$H$6)+1*STDEV($H$1:$H$6))",
        "style": style,
    }
    del want[begins]
    back = upload(client, "Reglas LibreOffice.xlsx", lo_xlsx)
    assert warning(back["report"], "conditional_formats")["count"] == 1
    assert first_rules(client, back) == want


def comma_book(client):
    wb, s1 = new_book(client, "Coma")
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"decimal": ",", "locale": "es-ES"}})
    return wb, s1


def test_a_comma_decimal_workbook_writes_its_rules_as_the_files_expect(client):
    client.register("ana@example.com")
    wb, s1 = comma_book(client)
    scale = [{"kind": "num", "value": "1,5", "color": "#FFFFFF"}, {"kind": "max", "color": "#63BE7B"}]
    apply(
        client,
        wb,
        add(s1, [(0, 0, 5, 0)], "cell", op="between", f1="1,5", f2="2,5", style=RED),
        add(s1, [(0, 1, 5, 1)], "formula", f1="=AND(B1>0,5;B1<3)", style=RED),
        add(s1, [(0, 2, 5, 2)], "scale", scale=scale),
    )
    mine = brief(rules_of(client, wb, s1))
    xlsx = export(client, wb["id"]).content
    xml = zipfile.ZipFile(io.BytesIO(xlsx)).read("xl/worksheets/sheet1.xml").decode()
    assert "<formula>1.5</formula><formula>2.5</formula>" in xml and "<formula>AND(B1&gt;0.5,B1&lt;3)</formula>" in xml
    assert '<cfvo type="num" val="1.5"' in xml
    ods = export(client, wb["id"], "ods").content
    content = zipfile.ZipFile(io.BytesIO(ods)).read("content.xml").decode()
    assert 'calcext:value="between(1.5,2.5)"' in content and "formula-is(AND([.B1]&gt;0.5;[.B1]&lt;3))" in content
    # Al libro de coma vuelven igual; en uno de punto, con punto.
    for name, data in (("Coma.xlsx", xlsx), ("Coma.ods", ods)):
        back, b1 = comma_book(client)
        out = import_into(client, back, name, data, mode="sheets", sheet=b1)
        sheet = next(s["id"] for s in out["sheets"] if s["id"] != b1)
        assert brief(rules_of(client, back, sheet)) == mine, name
        scale, formula, between = first_rules(client, upload(client, name, data))
        assert (between["f1"], between["f2"]) == ("1.5", "2.5") and formula["f1"] == "=AND(B1>0.5,B1<3)", name
        assert scale["scale"][0]["value"] == "1.5", name


def source_book() -> bytes:
    """Un libro con una regla que lee otra hoja (solo en la extensión x14) y una de valor de la celda."""
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    ws.append([1, 2, 3])
    book.create_sheet("Listas")["A1"] = 2
    ws.conditional_formatting.add(
        "A1:C1", CellIsRule(operator="greaterThan", formula=["1"], fill=PatternFill(bgColor="FFC7CE"))
    )
    x14 = (
        '<extLst><ext uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}" '
        'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"><x14:conditionalFormattings>'
        '<x14:conditionalFormatting xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
        '<x14:cfRule type="expression" priority="2" id="{6A1D3E2B-0001-4C5D-9E8F-000000000009}">'
        "<xm:f>A1&gt;Listas!$A$1</xm:f><x14:dxf><font><b/></font></x14:dxf></x14:cfRule><xm:sqref>A1:C1</xm:sqref>"
        "</x14:conditionalFormatting></x14:conditionalFormattings></ext></extLst>"
    )
    return patch(
        xlsx_bytes(book), "xl/worksheets/sheet1.xml", lambda xml: xml.replace("</worksheet>", x14 + "</worksheet>")
    )


def test_import_into_the_open_workbook_brings_the_rules_with_new_sheets_but_not_at_a_cell(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Destino")
    apply(client, wb, {"type": "sheet_add", "name": "Listas"})
    out = import_into(client, wb, "Origen.xlsx", source_book(), mode="sheets", sheet=s1)
    names = {s["name"]: s["id"] for s in out["sheets"]}
    assert set(names) == {"Hoja 1", "Listas", "Datos", "Listas (2)"}
    # La fórmula sigue a su hoja, que entró con otro nombre porque «Listas» ya existía.
    assert brief(rules_of(client, wb, names["Datos"])) == [
        {"ranges": [[0, 0, 0, 2]], "type": "cell", "op": "gt", "f1": "1", "style": {"bg": "#FFC7CE"}},
        {"ranges": [[0, 0, 0, 2]], "type": "formula", "f1": "=A1>'Listas (2)'!$A$1", "style": {"b": True}},
    ]
    bold = {k for k, v in marks(client, wb, names["Datos"], (0, 0, 0, 2)).items() if v.get("s", {}).get("b")}
    assert bold == {(0, 2)}
    # En una celda (como pegar) entran las celdas sin sus reglas, y se dice.
    out = import_into(client, wb, "Origen.xlsx", source_book(), mode="here", sheet=s1, r=0, c=0)
    assert warning(out["report"], "cond_formats_here")["count"] == 2
    assert rules_of(client, wb, s1) == []
    assert book_meta(client, wb)["sheets"][0]["cond_formats"] == []
