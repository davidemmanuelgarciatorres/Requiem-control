"""REQUIEM Spreadsheet — fase 4: la validación de datos en los archivos (XLSX y ODS), como Excel y LibreOffice.

Las reglas se leen del XML de cada hoja (también las listas de Excel 2010+ que toman sus elementos de otra hoja, que
van en la extensión `x14`), se escriben como en el libro destino (su separador decimal y su orden de día y mes) y se
revisan igual que las del cuadro de diálogo. Al exportar, cada regla va como la guarda Excel (o LibreOffice en ODS) y
el archivo vuelve a REQUIEM con las mismas reglas.
"""

import io
import zipfile
from collections.abc import Callable
from xml.etree import ElementTree

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904
from openpyxl.worksheet.datavalidation import DataValidation

from app.sheets.refs import MAX_ROWS
from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta, import_into
from tests.test_spreadsheet_validation import choices, rejected, rule, rules_of, typed

_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_X14_LIST = (
    '<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}" '
    'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
    '<x14:dataValidations count="1" xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
    '<x14:dataValidation type="list" allowBlank="1" showInputMessage="1" showErrorMessage="1">'
    "<x14:formula1><xm:f>Listas!$A$1:$A$3</xm:f></x14:formula1><xm:sqref>J2:J9</xm:sqref>"
    "</x14:dataValidation></x14:dataValidations></ext></extLst>"
)


def patch(content: bytes, part: str, change: Callable[[str], str]) -> bytes:
    """El mismo paquete con una parte XML cambiada (lo que openpyxl no sabe escribir: el orden de `sqref`, la
    extensión `x14`…)."""
    src, out = zipfile.ZipFile(io.BytesIO(content)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == part:
                data = change(data.decode()).encode()
            dst.writestr(item, data)
    return out.getvalue()


def by_range(rules):
    return {tuple(tuple(x) for x in r["ranges"]): r for r in rules}


def excel_book() -> bytes:
    """Un libro como los que guarda Excel, con una regla de cada tipo."""
    book = XWorkbook()
    ws = book.active
    ws.title = "Pedidos"
    ws["E1"] = 10
    lists = book.create_sheet("Listas")
    for i, name in enumerate(["Norte", "Sur", "Centro"], start=1):
        lists[f"A{i}"] = name

    def add(dv, *refs):
        ws.add_data_validation(dv)
        for ref in refs:
            dv.add(ref)

    add(
        DataValidation(
            type="whole",
            operator="between",
            formula1="1",
            formula2="10",
            allow_blank=True,
            showInputMessage=True,
            promptTitle="Cantidad",
            prompt="Entre 1 y 10",
            showErrorMessage=True,
            errorStyle="warning",
            errorTitle="Revisa",
            error="Solo de 1 a 10",
        ),
        "B2:B10",
    )
    add(DataValidation(type="decimal", operator="greaterThan", formula1="$E$1*2", showErrorMessage=True), "C2:C5")
    add(DataValidation(type="list", formula1='"Pendiente,Enviado,Entregado"', showDropDown=True), "D2:D20")
    add(
        DataValidation(type="date", operator="between", formula1="46023", formula2="46387", showErrorMessage=True),
        "F2:F5",
    )
    add(DataValidation(type="time", operator="greaterThanOrEqual", formula1="0.5", showErrorMessage=True), "G2")
    add(DataValidation(type="textLength", operator="lessThanOrEqual", formula1="5", showErrorMessage=True), "H5:H6")
    add(DataValidation(type="custom", formula1="ISNUMBER(K2)", showErrorMessage=True), "I2:I10", "K2")
    add(DataValidation(type="whole", operator="lessThan", formula1="5.5", showErrorMessage=True), "L2")
    add(DataValidation(showInputMessage=True, prompt="Solo un aviso"), "M2")
    add(DataValidation(type="list", formula1="[1]Precios!$A$1:$A$5", showErrorMessage=True), "N2")  # otro libro
    content = xlsx_bytes(book)

    def excel_order(xml: str) -> str:
        # Excel escribe los rangos en el orden en que se eligieron: aquí K2 primero, y la fórmula escrita desde K2.
        xml = xml.replace('sqref="I2:I10 K2"', 'sqref="K2 I2:I10"')
        return xml.replace("</worksheet>", _X14_LIST + "</worksheet>")

    return patch(content, "xl/worksheets/sheet1.xml", excel_order)


def test_xlsx_from_excel_brings_every_kind_of_rule(client):
    client.register("ana@example.com")
    got = upload(client, "Pedidos.xlsx", excel_book())
    wb, report = got["workbook"], got["report"]
    s1 = wb["sheets"][0]["id"]
    rules = by_range(rules_of(client, wb, s1))
    common = {"allow_blank": False, "dropdown": True, "show_input": False, "input_title": None, "input_message": None}
    common |= {"show_error": True, "error_style": "stop", "error_title": None, "error_message": None}
    assert rules[((1, 1, 9, 1),)] == {
        **common,
        "kind": "whole",
        "op": "between",
        "f1": "1",
        "f2": "10",
        "allow_blank": True,
        "show_input": True,
        "input_title": "Cantidad",
        "input_message": "Entre 1 y 10",
        "error_style": "warning",
        "error_title": "Revisa",
        "error_message": "Solo de 1 a 10",
        "ranges": [[1, 1, 9, 1]],
    }
    decimal = {"kind": "decimal", "op": "gt", "f1": "=$E$1*2", "f2": None, "ranges": [[1, 2, 4, 2]]}
    assert rules[((1, 2, 4, 2),)] == {**common, **decimal}
    # «showDropDown» de Excel es al revés: 1 oculta la flecha. Sin el mensaje de error, Excel acepta cualquier valor.
    assert rules[((1, 3, 19, 3),)] | {"ranges": None} == {
        **common,
        "kind": "list",
        "op": "between",
        "f1": "Pendiente, Enviado, Entregado",
        "f2": None,
        "dropdown": False,
        "show_error": False,
        "ranges": None,
    }
    # Fechas y horas como se escriben en el libro (día/mes/año), no como números de serie.
    assert (rules[((1, 5, 4, 5),)]["f1"], rules[((1, 5, 4, 5),)]["f2"]) == ("01/01/2026", "31/12/2026")
    assert (rules[((1, 6, 1, 6),)]["op"], rules[((1, 6, 1, 6),)]["f1"]) == ("ge", "12:00:00")
    assert rules[((4, 7, 5, 7),)]["kind"] == "length" and rules[((4, 7, 5, 7),)]["f1"] == "5"
    # La fórmula estaba escrita desde K2 (el primer rango del archivo); REQUIEM la guarda desde su ancla, I2.
    custom = rules[((1, 8, 9, 8), (1, 10, 1, 10))]
    assert custom["kind"] == "custom" and custom["f1"] == "=ISNUMBER(I2)"
    # Un entero menor que 5,5: el límite no se puede escribir como entero, así que va como fórmula.
    assert (rules[((1, 11, 1, 11),)]["op"], rules[((1, 11, 1, 11),)]["f1"]) == ("lt", "=5.5")
    assert rules[((1, 12, 1, 12),)]["kind"] == "any" and rules[((1, 12, 1, 12),)]["input_message"] == "Solo un aviso"
    # La lista de Excel 2010+ que toma sus elementos de otra hoja (extensión x14).
    assert rules[((1, 9, 8, 9),)]["kind"] == "list" and rules[((1, 9, 8, 9),)]["f1"] == "=Listas!$A$1:$A$3"
    assert choices(client, wb, s1, 4, 9) == ["Norte", "Sur", "Centro"]
    # La regla que lee otro libro no se importa (y se dice).
    assert ((1, 13, 1, 13),) not in rules and len(rules) == 10
    assert warning(report, "validations") == {"code": "validations", "count": 1, "sheets": ["Pedidos"], "items": []}

    # Las reglas importadas funcionan como las del cuadro de diálogo.
    error = rejected(client, wb, typed(s1, (1, 1, "11")))
    assert (error["style"], error["title"], error["message"]) == ("warning", "Revisa", "Solo de 1 a 10")
    rejected(client, wb, typed(s1, (1, 2, "20")))  # no es mayor que E1*2
    apply(client, wb, typed(s1, (1, 2, "20.5"), (2, 5, "15/03/2026"), (1, 6, "18:30"), (4, 7, "abc")))
    rejected(client, wb, typed(s1, (3, 5, "15/03/2027")))
    rejected(client, wb, typed(s1, (5, 7, "")))  # «Omitir blancos» desactivado
    rejected(client, wb, typed(s1, (1, 8, "texto")))
    apply(client, wb, typed(s1, (1, 10, "5"), (1, 9, "Sur")))
    rejected(client, wb, typed(s1, (1, 10, "cinco")))
    rejected(client, wb, typed(s1, (1, 11, "6")))


def test_xlsx_from_a_mac_workbook_with_the_1904_date_system(client):
    client.register("ana@example.com")
    book = XWorkbook()
    book.epoch = CALENDAR_MAC_1904
    ws = book.active
    dv = DataValidation(type="date", operator="between", formula1="44561", formula2="44925", showErrorMessage=True)
    ws.add_data_validation(dv)
    dv.add("A1:A9")
    wb = upload(client, "Mac.xlsx", xlsx_bytes(book))["workbook"]
    rules = rules_of(client, wb, wb["sheets"][0]["id"])
    assert (rules[0]["f1"], rules[0]["f2"]) == ("01/01/2026", "31/12/2026")


def requiem_book(client):
    """Un libro de REQUIEM con reglas de cada tipo, como las pone el cuadro de diálogo."""
    wb, s1 = new_book(client, "Pedidos")
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Listas"})["new_sheet"]
    apply(client, wb, put(s2, (0, 0, "Norte"), (1, 0, "Sur"), (2, 0, "Centro")), put(s1, (0, 4, "10")))
    apply(
        client,
        wb,
        rule(
            s1,
            [(1, 1, 9, 1)],
            "whole",
            op="between",
            f1="1",
            f2="10",
            input_title="Cantidad",
            input_message="Entre 1 y 10\nsin decimales",
            error_style="warning",
            error_title="Revisa",
            error_message="Solo de 1 a 10",
        ),
        rule(s1, [(1, 2, 4, 2)], "decimal", op="gt", f1="=$E$1*2", show_input=False),
        rule(s1, [(1, 3, 19, 3)], "list", f1="Pendiente, Enviado, Entregado", dropdown=False),
        rule(s1, [(1, 4, 1, 4)], "list", f1="=Listas!$A$1:$A$3", error_style="information"),
        rule(s1, [(1, 5, 4, 5)], "date", op="not_between", f1="01/01/2026", f2="31/12/2026"),
        rule(s1, [(1, 6, 1, 6)], "time", op="ge", f1="12:00:00"),
        rule(s1, [(4, 7, 5, 7)], "length", op="le", f1="5", allow_blank=False),
        # Dos rangos: REQUIEM ancla la fórmula en I2; Excel la escribe desde el primer rango de su sqref (A6).
        rule(s1, [(5, 0, 6, 0), (1, 8, 3, 8)], "custom", at=(1, 8), f1="=ISNUMBER(I2)"),
        rule(s1, [(10, 10, 10, 10)], "any", input_message="Solo un aviso", show_error=False),
        rule(s1, [(0, 11, MAX_ROWS - 1, 11)], "decimal", op="ne", f1="0"),  # la columna L completa
    )
    return wb, s1, s2


def test_export_xlsx_keeps_the_rules_and_reimports_identically(client):
    client.register("ana@example.com")
    wb, s1, _s2 = requiem_book(client)
    mine = rules_of(client, wb, s1)
    content = export(client, wb["id"]).content
    ws = load_workbook(io.BytesIO(content))["Hoja 1"]
    dvs = {str(dv.sqref): dv for dv in ws.data_validations.dataValidation}
    assert set(dvs) == {"B2:B10", "C2:C5", "D2:D20", "E2", "F2:F5", "G2", "H5:H6", "A6:A7 I2:I4", "K11", "L1:L1048576"}
    whole = dvs["B2:B10"]
    assert (whole.type, whole.operator, whole.formula1, whole.formula2) == ("whole", "between", "1", "10")
    assert (whole.promptTitle, whole.prompt, whole.errorStyle, whole.errorTitle) == (
        "Cantidad",
        "Entre 1 y 10\nsin decimales",
        "warning",
        "Revisa",
    )
    assert whole.allow_blank and whole.showInputMessage and whole.showErrorMessage and not whole.showDropDown
    assert dvs["C2:C5"].formula1 == "$E$1*2" and not dvs["C2:C5"].showInputMessage
    assert dvs["D2:D20"].formula1 == '"Pendiente,Enviado,Entregado"' and dvs["D2:D20"].showDropDown  # sin flecha
    assert dvs["E2"].formula1 == "Listas!$A$1:$A$3" and dvs["E2"].errorStyle == "information"
    assert (dvs["F2:F5"].operator, dvs["F2:F5"].formula1, dvs["F2:F5"].formula2) == ("notBetween", "46023", "46387")
    assert (dvs["G2"].operator, dvs["G2"].formula1) == ("greaterThanOrEqual", "0.5")
    assert (dvs["H5:H6"].type, dvs["H5:H6"].formula1, dvs["H5:H6"].allow_blank) == ("textLength", "5", False)
    assert dvs["A6:A7 I2:I4"].formula1 == "ISNUMBER(A6)"  # escrita desde el primer rango del archivo
    assert dvs["K11"].type is None and dvs["K11"].prompt == "Solo un aviso" and not dvs["K11"].showErrorMessage
    # De vuelta en REQUIEM: las mismas reglas.
    back = upload(client, "Pedidos.xlsx", content)
    assert warning(back["report"], "validations") is None
    assert by_range(rules_of(client, back["workbook"], back["workbook"]["sheets"][0]["id"])) == by_range(mine)


def test_export_ods_keeps_the_rules_and_reimports_identically(client):
    client.register("ana@example.com")
    wb, s1, _s2 = requiem_book(client)
    mine = rules_of(client, wb, s1)
    content = export(client, wb["id"], "ods").content
    xml = zipfile.ZipFile(io.BytesIO(content)).read("content.xml").decode()
    checks = ElementTree.fromstring(xml).iter(f"{{{_TABLE}}}content-validation")  # noqa: S314 - archivo propio
    conditions = [x.get(f"{{{_TABLE}}}condition") for x in checks]
    assert conditions == [
        "of:cell-content-is-whole-number() and cell-content-is-between(1,10)",
        "of:cell-content-is-decimal-number() and cell-content()>[.$E$1]*2",
        'of:cell-content-is-in-list("Pendiente";"Enviado";"Entregado")',
        "of:cell-content-is-in-list([$Listas.$A$1:.$A$3])",
        "of:cell-content-is-date() and cell-content-is-not-between(46023,46387)",
        "of:cell-content-is-time() and cell-content()>=0.5",
        "of:cell-content-text-length()<=5",
        "of:is-true-formula(ISNUMBER([.I2]))",
        None,  # cualquier valor: solo el mensaje de entrada
        "of:cell-content-is-decimal-number() and cell-content()!=0",
    ]
    assert xml.index("<table:content-validations>") < xml.index("<table:table ")
    assert 'table:display-list="no"' in xml and 'table:message-type="warning"' in xml
    # Cada celda nombra su regla; las filas vacías con regla van repetidas (la columna L completa: 1 048 576 filas).
    table = next(ElementTree.fromstring(xml).iter(f"{{{_TABLE}}}table"))  # noqa: S314
    rows = list(table.iter(f"{{{_TABLE}}}table-row"))
    assert len(rows) < 30
    assert sum(int(r.get(f"{{{_TABLE}}}number-rows-repeated", "1")) for r in rows) == MAX_ROWS
    back = upload(client, "Pedidos.ods", content)
    assert warning(back["report"], "validations") is None
    assert by_range(rules_of(client, back["workbook"], back["workbook"]["sheets"][0]["id"])) == by_range(mine)


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_reads_our_rules_and_requiem_reads_libreoffice_rules(client, tmp_path):
    client.register("ana@example.com")
    wb, s1, _s2 = requiem_book(client)
    mine = by_range(rules_of(client, wb, s1))
    # Nuestro XLSX, abierto y guardado como ODS por LibreOffice; y nuestro ODS, guardado por LibreOffice como XLSX.
    lo_ods = libreoffice_convert(tmp_path / "a", export(client, wb["id"]).content, "Pedidos.xlsx", "ods")
    lo_xlsx = libreoffice_convert(tmp_path / "b", export(client, wb["id"], "ods").content, "Pedidos.ods", "xlsx")
    full = ((0, 11, MAX_ROWS - 1, 11),)
    for name, content in (("Pedidos LibreOffice.ods", lo_ods), ("Pedidos LibreOffice.xlsx", lo_xlsx)):
        back = upload(client, name, content)
        assert warning(back["report"], "validations") is None, name
        got = by_range(rules_of(client, back["workbook"], back["workbook"]["sheets"][0]["id"]))
        if name.endswith(".xlsx"):
            # LibreOffice guarda en XLSX la columna completa solo hasta cerca de lo usado (L1:L1001), aun con su propio
            # ODS: es cosa suya, no del archivo de REQUIEM.
            (cut,) = [k for k in got if k not in mine]
            assert len(cut) == 1 and cut[0][:2] == (0, 11) and cut[0][3] == 11 and cut[0][2] >= 1000
            got[full] = {**got.pop(cut), "ranges": [list(full[0])]}
        assert got == mine, name


def comma_book(client, name="Coma"):
    wb, s1 = new_book(client, name)
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"decimal": ",", "locale": "es-ES"}})
    return wb, s1


def test_a_comma_decimal_workbook_writes_its_rules_as_the_files_expect(client):
    client.register("ana@example.com")
    wb, s1 = comma_book(client)
    long_formula = "=" + "+".join(["A1"] * 90) + ">0"
    apply(
        client,
        wb,
        rule(s1, [(1, 2, 8, 2)], "decimal", op="between", f1="1,5", f2="2,5"),
        rule(s1, [(1, 3, 8, 3)], "list", f1="Sí; No"),
        rule(s1, [(1, 4, 8, 4)], "custom", f1="=AND(E2>0,5;E2<3)"),
        rule(s1, [(1, 5, 1, 5)], "list", f1="1,5; 2,5"),  # elementos con coma: Excel no puede guardarlos
        rule(s1, [(10, 0, 10, 0)], "custom", f1=long_formula),  # más de 255 caracteres: tampoco
    )
    mine = by_range(rules_of(client, wb, s1))
    ws = load_workbook(io.BytesIO(export(client, wb["id"]).content)).worksheets[0]
    dvs = {str(dv.sqref): dv for dv in ws.data_validations.dataValidation}
    assert set(dvs) == {"C2:C9", "D2:D9", "E2:E9"}
    assert (dvs["C2:C9"].formula1, dvs["C2:C9"].formula2) == ("1.5", "2.5")
    assert dvs["D2:D9"].formula1 == '"Sí,No"' and dvs["E2:E9"].formula1 == "AND(E2>0.5,E2<3)"
    # En ODS cada elemento va entre comillas: la lista con comas sí se guarda.
    ods = export(client, wb["id"], "ods").content
    checks = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(ods)).read("content.xml"))  # noqa: S314
    assert [x.get(f"{{{_TABLE}}}condition") for x in checks.iter(f"{{{_TABLE}}}content-validation")] == [
        "of:cell-content-is-decimal-number() and cell-content-is-between(1.5,2.5)",
        'of:cell-content-is-in-list("Sí";"No")',
        "of:is-true-formula(AND([.E2]>0.5;[.E2]<3))",
        'of:cell-content-is-in-list("1,5";"2,5")',
        "of:is-true-formula(" + "+".join(["[.A1]"] * 90) + ">0)",
    ]
    # De vuelta en un libro con coma decimal (como hojas nuevas): las mismas reglas.
    target, t1 = comma_book(client, "Destino")
    out = import_into(client, target, "Coma.ods", ods, mode="sheets", sheet=t1)
    new = out["new_sheet"]
    assert warning(out["report"], "validations") is None
    assert by_range(rules_of(client, target, new)) == mine
    # En un libro con punto decimal, la coma separa los elementos: esa lista no se puede escribir (y se dice).
    plain = upload(client, "Coma.ods", ods)
    assert warning(plain["report"], "validations")["count"] == 1
    rules = by_range(rules_of(client, plain["workbook"], plain["workbook"]["sheets"][0]["id"]))
    assert rules[((1, 2, 8, 2),)]["f1"] == "1.5" and rules[((1, 4, 8, 4),)]["f1"] == "=AND(E2>0.5,E2<3)"
    assert rules[((1, 3, 8, 3),)]["f1"] == "Sí, No" and ((1, 5, 1, 5),) not in rules


def source_book() -> bytes:
    """Un libro con una lista que lee otra hoja, un decimal, una lista escrita y una fórmula."""
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    ws.append(["Clave", "Zona", "Factor", "Activo", "Valor", "Código"])
    lists = book.create_sheet("Listas")
    for i, name in enumerate(["Norte", "Sur", "Centro"], start=1):
        lists[f"A{i}"] = name
    rules = [
        (DataValidation(type="list", formula1="Listas!$A$1:$A$3", showErrorMessage=True), "B2:B9"),
        (
            DataValidation(type="decimal", operator="between", formula1="1.5", formula2="2.5", showErrorMessage=True),
            "C2:C9",
        ),
        (DataValidation(type="list", formula1='"Sí,No"', showErrorMessage=True), "D2:D9"),
        (DataValidation(type="custom", formula1="AND(E2>0.5,E2<3)", showErrorMessage=True), "E2:E9"),
        (DataValidation(type="list", formula1='"1;2,3"', showErrorMessage=True), "F2"),
    ]
    for dv, ref in rules:
        ws.add_data_validation(dv)
        dv.add(ref)
    return xlsx_bytes(book)


def test_import_into_the_open_workbook_brings_the_rules_with_new_sheets_but_not_at_a_cell(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Destino")
    apply(client, wb, {"type": "sheet_add", "name": "Listas"})
    out = import_into(client, wb, "Origen.xlsx", source_book(), mode="sheets", sheet=s1)
    names = {s["name"]: s["id"] for s in out["sheets"]}
    assert set(names) == {"Hoja 1", "Listas", "Datos", "Listas (2)"}
    rules = by_range(rules_of(client, wb, names["Datos"]))
    # La lista sigue a su hoja, que entró con otro nombre porque «Listas» ya existía.
    assert rules[((1, 1, 8, 1),)]["f1"] == "='Listas (2)'!$A$1:$A$3"
    assert rules[((1, 5, 1, 5),)]["f1"] == "1;2, 3"  # con punto decimal la coma separa los elementos
    apply(client, wb, put(names["Listas (2)"], (3, 0, "Este")))
    assert choices(client, wb, names["Datos"], 1, 1) == ["Norte", "Sur", "Centro"]
    # En un libro con coma decimal, los límites y las fórmulas se escriben con coma; «;» separa los elementos.
    comma, c1 = comma_book(client)
    out = import_into(client, comma, "Origen.xlsx", source_book(), mode="sheets", sheet=c1)
    datos = next(s["id"] for s in out["sheets"] if s["name"] == "Datos")
    rules = by_range(rules_of(client, comma, datos))
    assert (rules[((1, 2, 8, 2),)]["f1"], rules[((1, 2, 8, 2),)]["f2"]) == ("1,5", "2,5")
    assert rules[((1, 3, 8, 3),)]["f1"] == "Sí; No" and rules[((1, 4, 8, 4),)]["f1"] == "=AND(E2>0,5;E2<3)"
    assert ((1, 5, 1, 5),) not in rules and warning(out["report"], "validations")["count"] == 1
    apply(client, comma, typed(datos, (1, 2, "2,1"), (1, 3, "No")))
    rejected(client, comma, typed(datos, (2, 2, "3")))
    # En una celda (como pegar) entran las celdas sin sus reglas, y se dice.
    out = import_into(client, wb, "Origen.xlsx", source_book(), mode="here", sheet=s1, r=0, c=0)
    assert warning(out["report"], "validations_here")["count"] == 5
    assert rules_of(client, wb, s1) == []
    assert book_meta(client, wb)["sheets"][0]["validations"] == []


def test_messages_longer_than_excel_allows_are_shortened(client):
    client.register("ana@example.com")
    book = XWorkbook()
    dv = DataValidation(
        type="whole",
        operator="greaterThan",
        formula1="0",
        showInputMessage=True,
        promptTitle="T" * 40,
        prompt="p" * 300,
        showErrorMessage=True,
        errorTitle="E" * 40,
        error="e" * 300,
    )
    book.active.add_data_validation(dv)
    dv.add("A1:A5")
    got = upload(client, "Largo.xlsx", xlsx_bytes(book))
    (only,) = rules_of(client, got["workbook"], got["workbook"]["sheets"][0]["id"])
    lengths = [len(only[k]) for k in ("input_title", "input_message", "error_title", "error_message")]
    assert lengths == [32, 255, 32, 225]
    assert warning(got["report"], "validation_messages")["count"] == 1


def test_ods_rules_written_by_other_programs(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client, "Base")
    apply(client, wb, put(s1, (0, 0, "Título")))
    defs = (
        "<table:content-validations>"
        # Lista ordenada (REQUIEM la muestra como está escrita), mensaje de entrada guardado pero oculto y una macro
        # en lugar del mensaje de error (se detiene, como si fuera «Detener»). La hoja de la celda base no importa.
        '<table:content-validation table:name="v1" table:condition=\'of:cell-content-is-in-list("b";"a")\' '
        'table:display-list="sort-ascending" table:base-cell-address="Otra.A1">'
        '<table:help-message table:title="Elige" table:display="false"><text:p>Una letra</text:p></table:help-message>'
        '<table:error-message table:message-type="macro" table:display="true"/></table:content-validation>'
        # Límites separados por «;» y sin el tipo (programas antiguos): cualquier número.
        '<table:content-validation table:name="v2" table:condition="cell-content-is-between(1;[.C2])" '
        'table:allow-empty-cell="false" table:base-cell-address="\'Hoja 1\'.$B$2"/>'
        # Una fórmula relativa, escrita desde la celda base.
        '<table:content-validation table:name="v3" table:condition="of:is-true-formula([.D2]&gt;[.C2])" '
        "table:base-cell-address=\"'Hoja 1'.E2\"/>"
        '<table:content-validation table:name="v4" table:condition="of:cell-content-is-whatever()"/>'
        "</table:content-validations>"
    )
    rows = (
        '<table:table-row table:number-rows-repeated="3">'
        '<table:table-cell table:content-validation-name="v1"/>'
        '<table:table-cell table:content-validation-name="v2"/>'
        '<table:table-cell table:number-columns-repeated="2"/>'
        '<table:table-cell table:number-columns-spanned="2" table:number-rows-spanned="1" '
        'table:content-validation-name="v3"/><table:covered-table-cell table:content-validation-name="v3"/>'
        '<table:table-cell table:content-validation-name="v4"/><table:table-cell table:content-validation-name="v9"/>'
        "</table:table-row>"
    )

    def change(xml: str) -> str:
        first = xml.index("<table:table ")
        xml = xml[:first] + defs + xml[first:]
        return xml.replace("</table:table>", rows + "</table:table>", 1)

    got = upload(client, "Otro programa.ods", patch(export(client, wb["id"], "ods").content, "content.xml", change))
    rules = by_range(rules_of(client, got["workbook"], got["workbook"]["sheets"][0]["id"]))
    assert set(rules) == {((1, 0, 3, 0),), ((1, 1, 3, 1),), ((1, 4, 3, 5),)}
    v1 = rules[((1, 0, 3, 0),)]
    assert (v1["kind"], v1["f1"], v1["dropdown"], v1["allow_blank"]) == ("list", "b, a", True, True)
    assert (v1["show_input"], v1["input_title"], v1["input_message"]) == (False, "Elige", "Una letra")
    assert (v1["show_error"], v1["error_style"]) == (True, "stop")
    v2 = rules[((1, 1, 3, 1),)]
    assert (v2["kind"], v2["op"], v2["f1"], v2["f2"], v2["allow_blank"]) == ("decimal", "between", "1", "=C2", False)
    assert rules[((1, 4, 3, 5),)]["f1"] == "=D2>C2"
    # La condición desconocida y la regla que el archivo no define: se informan.
    assert warning(got["report"], "validations")["count"] == 2
