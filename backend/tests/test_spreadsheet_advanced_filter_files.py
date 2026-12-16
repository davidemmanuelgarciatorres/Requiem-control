"""REQUIEM Spreadsheet — fase 4: el filtro avanzado viaja en XLSX y en ODS (importar y exportar).

Excel no guarda un `<autoFilter>`: pone la hoja en modo filtro, guarda la lista en el nombre oculto
`_xlnm._FilterDatabase` y los criterios en `_xlnm.Criteria` (los dos de la hoja) y oculta las filas; «solo registros
únicos» no se guarda. LibreOffice (ODS) lo guarda como un rango de base de datos sin botones cuyo filtro dice dónde
están los criterios y si muestra repetidos.
"""

import io
import re
import zipfile

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl import load_workbook
from openpyxl.workbook.defined_name import DefinedName

from tests.test_spreadsheet import apply
from tests.test_spreadsheet_advanced_filter import LIST, LIST_RANGE, TOP, adv, book, criteria, shown
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta, import_into

ADV_IN_PLACE = {"criteria": [0, 0, 2, 2], "criteria_sheet": None, "unique": False, "lost": False}


def filtered_book(client, unique=False):
    """La lista de los ejemplos de Excel en A6:C12 con criterios en A1:C3: Alimentos con ventas > 6000, o Bebidas."""
    wb, s1 = book(client)
    apply(
        client,
        wb,
        criteria(s1, ("Tipo", "Vendedor", "Ventas"), ("Alimentos", "", ">6000"), ("Bebidas", "", "")),
        {"type": "hide", "sheet": s1, "axis": "row", "start": 14, "end": 14},  # oculta a mano, fuera de la lista
    )
    state = apply(client, wb, adv(s1, [0, 0, 2, 2], unique=unique))["sheets"][0]["auto_filter"]
    assert shown(state) == [6, 8, 9, 10]
    return wb, s1, state


def sheet_of(client, wb, name=None):
    sheets = book_meta(client, wb)["sheets"]
    return sheets[0] if name is None else next(s for s in sheets if s["name"] == name)


def defined_names(content: bytes) -> dict[str, tuple[str | None, str]]:
    xml = zipfile.ZipFile(io.BytesIO(content)).read("xl/workbook.xml").decode()
    out = {}
    for attrs, text in re.findall(r"<definedName ([^>]*)>([^<]*)</definedName>", xml):
        name = re.search(r'name="([^"]+)"', attrs)[1]
        local = re.search(r'localSheetId="(\d+)"', attrs)
        out[name] = (local[1] if local else None, text.replace("&apos;", "'"))
    return out


def database_ranges(content: bytes) -> str:
    xml = zipfile.ZipFile(io.BytesIO(content)).read("content.xml").decode()
    m = re.search(r"<table:database-ranges>.*?</table:database-ranges>", xml, re.S)
    return m[0] if m else ""


# ---- XLSX


def test_an_advanced_filter_exported_to_xlsx_is_the_one_excel_writes_and_comes_back_the_same(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, state = filtered_book(client)
    content = export(client, wb["id"]).content

    # Lo que Excel encuentra: la hoja en modo filtro, sin <autoFilter>, la lista y los criterios con su nombre interno.
    names = defined_names(content)
    assert names["_xlnm._FilterDatabase"] == ("0", "'Hoja 1'!$A$6:$C$12")
    assert names["_xlnm.Criteria"] == ("0", "'Hoja 1'!$A$1:$C$3")
    sheet_xml = zipfile.ZipFile(io.BytesIO(content)).read("xl/worksheets/sheet1.xml").decode()
    assert re.search(r'<sheetPr[^>]*filterMode="1"', sheet_xml) and "<autoFilter" not in sheet_xml
    ws = load_workbook(io.BytesIO(content)).worksheets[0]
    assert [r for r in range(1, 17) if ws.row_dimensions[r].hidden] == [8, 12, 15]

    # Al volver a importarlo: el mismo filtro avanzado, las mismas filas a la vista y se puede volver a aplicar.
    back_wb = upload(client, "Vuelta.xlsx", content)["workbook"]
    back = sheet_of(client, back_wb)
    assert back["auto_filter"]["advanced"] == ADV_IN_PLACE
    assert back["auto_filter"]["range"] == state["range"] and back["auto_filter"]["hidden"] == state["hidden"]
    assert back["hidden_rows"] == [[14, 14]]
    again = apply(client, back_wb, {"type": "filter_apply", "sheet": back["id"]})
    assert shown(again["sheets"][0]["auto_filter"]) == [6, 8, 9, 10]

    if SOFFICE is None:
        pytest.skip("LibreOffice no está instalado")
    # LibreOffice abre el archivo y lo vuelve a guardar con los mismos nombres: REQUIEM lo lee igual.
    lo = libreoffice_convert(tmp_path, content, "Avanzado.xlsx", "xlsx")
    lo_names = defined_names(lo)
    assert lo_names["_xlnm.Criteria"][0] == "0"
    lo_sheet = sheet_of(client, upload(client, "LibreOffice.xlsx", lo)["workbook"])
    assert lo_sheet["auto_filter"]["advanced"] == ADV_IN_PLACE
    assert lo_sheet["auto_filter"]["hidden"] == state["hidden"]
    assert lo_sheet["hidden_rows"] == [[14, 14]]


def test_criteria_on_another_sheet_travel_in_xlsx(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Mis criterios"})["new_sheet"]
    apply(client, wb, criteria(s2, ("Vendedor",), ("Davolio",)))
    apply(client, wb, adv(s1, [0, 0, 1, 0], criteria_sheet=s2, unique=True))
    content = export(client, wb["id"]).content
    assert defined_names(content)["_xlnm.Criteria"] == ("0", "'Mis criterios'!$A$1:$A$2")
    back_wb = upload(client, "Vuelta.xlsx", content)["workbook"]
    sheets = book_meta(client, back_wb)["sheets"]
    adv_state = sheets[0]["auto_filter"]["advanced"]
    # «Solo registros únicos» no se guarda en XLSX (Excel tampoco lo guarda).
    assert adv_state == {"criteria": [0, 0, 1, 0], "criteria_sheet": sheets[1]["id"], "unique": False, "lost": False}
    assert shown(sheets[0]["auto_filter"]) == [7, 9]  # 11 (Carne davolio 450) repite la 7: lo ocultó «únicos»
    # Importada como hojas nuevas del libro abierto, los criterios apuntan a la hoja nueva (no a la de origen).
    target, t1 = book(client)
    out = import_into(client, target, "Vuelta.xlsx", content, mode="sheets", sheet=t1)
    added = {s["name"]: s for s in out["sheets"]}
    imported = next(s for s in out["sheets"] if s["auto_filter"].get("advanced"))
    assert imported["auto_filter"]["advanced"]["criteria_sheet"] == added["Mis criterios"]["id"]


def test_an_excel_file_with_an_advanced_filter_is_understood(client):
    client.register("ana@example.com")
    xbook = XWorkbook()
    ws = xbook.active
    ws.title = "Ventas"
    for r, row in enumerate([("Tipo", "Vendedor", "Ventas"), ("Carne", "", "")], start=1):
        for c, v in enumerate(row, start=1):
            ws.cell(row=r, column=c, value=v or None)
    for r, row in enumerate(LIST, start=TOP + 1):
        for c, v in enumerate(row, start=1):
            ws.cell(row=r, column=c, value=int(v) if v.isdigit() else v)
    ws.sheet_properties.filterMode = True
    ws.defined_names["_xlnm._FilterDatabase"] = DefinedName(
        "_xlnm._FilterDatabase", attr_text="Ventas!$A$6:$C$12", hidden=True
    )
    ws.defined_names["_xlnm.Criteria"] = DefinedName("_xlnm.Criteria", attr_text="Ventas!$A$1:$C$2")
    for r in (7, 9, 10, 11, 15):  # 7, 9, 10 y 11: no son «Carne»; 15 está fuera de la lista (oculta a mano)
        ws.row_dimensions[r].hidden = True
    # Una hoja con criterios que apuntan a una hoja que no existe: la lista queda con sus filas ocultas, sin criterios.
    other = xbook.create_sheet("Otra")
    for r, row in enumerate(LIST, start=1):
        for c, v in enumerate(row, start=1):
            other.cell(row=r, column=c, value=v)
    other.defined_names["_xlnm._FilterDatabase"] = DefinedName("_xlnm._FilterDatabase", attr_text="Otra!$A$1:$C$7")
    other.defined_names["_xlnm.Criteria"] = DefinedName("_xlnm.Criteria", attr_text="#REF!")
    other.row_dimensions[2].hidden = True
    out = upload(client, "Excel.xlsx", xlsx_bytes(xbook))
    sheets = {s["name"]: s for s in book_meta(client, out["workbook"])["sheets"]}
    ventas = sheets["Ventas"]
    assert ventas["auto_filter"]["range"] == LIST_RANGE
    assert ventas["auto_filter"]["advanced"] == {
        "criteria": [0, 0, 1, 2],
        "criteria_sheet": None,
        "unique": False,
        "lost": False,
    }
    assert shown(ventas["auto_filter"]) == [7, 11]
    assert ventas["hidden_rows"] == [[14, 14]]
    lost = sheets["Otra"]["auto_filter"]
    assert lost["advanced"]["lost"] is True and lost["hidden"] == [[1, 1]]
    assert warning(out["report"], "filter_criteria") is not None
    bad = apply(client, out["workbook"], {"type": "filter_apply", "sheet": sheets["Otra"]["id"]}, status=422)
    assert bad["error"]["code"] == "sheet.criteria_lost"


# ---- ODS


def test_an_advanced_filter_exported_to_ods_is_the_one_libreoffice_writes_and_comes_back_the_same(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, state = filtered_book(client, unique=True)
    content = export(client, wb["id"], fmt="ods").content
    ranges = database_ranges(content)
    # Sin botones; el filtro dice dónde están los criterios, que no muestra repetidos y sus condiciones traducidas.
    assert "display-filter-buttons" not in ranges
    assert "table:condition-source-range-address=\"'Hoja 1'.A1:'Hoja 1'.C3\"" in ranges
    assert 'table:display-duplicates="false"' in ranges
    assert (
        '<table:filter-or><table:filter-and><table:filter-condition table:field-number="0" table:operator="=" '
        'table:value="Alimentos"/><table:filter-condition table:field-number="2" table:operator="&gt;" '
        'table:value="6000" table:data-type="number"/></table:filter-and><table:filter-condition '
        'table:field-number="0" table:operator="=" table:value="Bebidas"/></table:filter-or>'
    ) in ranges

    back_wb = upload(client, "Vuelta.ods", content)["workbook"]
    back = sheet_of(client, back_wb)
    assert back["auto_filter"]["advanced"] == {**ADV_IN_PLACE, "unique": True}
    assert back["auto_filter"]["hidden"] == state["hidden"] and back["hidden_rows"] == [[14, 14]]

    if SOFFICE is None:
        pytest.skip("LibreOffice no está instalado")
    # LibreOffice lo abre como su filtro avanzado: lo vuelve a guardar en ODS con el rango de criterios…
    lo = libreoffice_convert(tmp_path, content, "Avanzado.ods", "ods")
    assert "condition-source-range-address" in database_ranges(lo)
    lo_sheet = sheet_of(client, upload(client, "LibreOffice.ods", lo)["workbook"])
    assert lo_sheet["auto_filter"]["advanced"] == {**ADV_IN_PLACE, "unique": True}
    assert lo_sheet["auto_filter"]["hidden"] == state["hidden"] and lo_sheet["hidden_rows"] == [[14, 14]]
    # …y en XLSX con los nombres de Excel.
    lo_x = libreoffice_convert(tmp_path, content, "Avanzado2.ods", "xlsx")
    assert defined_names(lo_x)["_xlnm.Criteria"] == ("0", "'Hoja 1'!$A$1:$C$3")
    x_sheet = sheet_of(client, upload(client, "LibreOffice.xlsx", lo_x)["workbook"])
    assert x_sheet["auto_filter"]["advanced"] == ADV_IN_PLACE
    assert x_sheet["auto_filter"]["hidden"] == state["hidden"]


def test_criteria_on_another_sheet_and_untranslatable_criteria_travel_in_ods(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Criterios"})["new_sheet"]
    # Un criterio calculado (fórmula bajo un título que no es de la lista): LibreOffice no lo tiene; se escribe una
    # condición que deja pasar todo (las filas ocultas siguen como filtradas) y REQUIEM lo vuelve a leer del rango.
    apply(client, wb, put_formula(s2))
    res = apply(client, wb, adv(s1, [0, 0, 1, 0], criteria_sheet=s2))
    assert shown(res["sheets"][0]["auto_filter"]) == [8, 9]
    content = export(client, wb["id"], fmt="ods").content
    ranges = database_ranges(content)
    assert 'table:condition-source-range-address="Criterios.A1:Criterios.A2"' in ranges
    assert 'table:operator="empty"' in ranges and 'table:operator="!="' in ranges
    back_wb = upload(client, "Vuelta.ods", content)["workbook"]
    sheets = book_meta(client, back_wb)["sheets"]
    assert sheets[0]["auto_filter"]["advanced"]["criteria_sheet"] == sheets[1]["id"]
    assert shown(sheets[0]["auto_filter"]) == [8, 9]
    again = apply(client, back_wb, {"type": "filter_apply", "sheet": sheets[0]["id"]})
    assert shown(again["sheets"][0]["auto_filter"]) == [8, 9]


def put_formula(sheet):
    """En A1 un título que no es de la lista y en A2 «ventas > 6000» como fórmula de la primera fila de datos."""
    return {
        "type": "set_cells",
        "sheet": sheet,
        "cells": [{"r": 0, "c": 0, "input": "Grandes"}, {"r": 1, "c": 0, "input": "='Hoja 1'!C7>6000"}],
    }


def test_a_libreoffice_advanced_filter_with_copy_output_is_not_a_filter_on_the_list(client):
    client.register("ana@example.com")
    wb, _s1, _state = filtered_book(client)
    content = export(client, wb["id"], fmt="ods").content
    xml = zipfile.ZipFile(io.BytesIO(content)).read("content.xml").decode()
    # Lo mismo que guarda LibreOffice al copiar el resultado a otro lugar (el filtro lleva su destino).
    xml = xml.replace(
        "<table:filter table:condition-source-range-address=",
        "<table:filter table:target-range-address=\"'Hoja 1'.E1\" table:condition-source-range-address=",
    )
    patched = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as src, zipfile.ZipFile(patched, "w") as dst:
        for item in src.infolist():
            data = xml.encode() if item.filename == "content.xml" else src.read(item.filename)
            dst.writestr(item, data)
    out = upload(client, "Copia.ods", patched.getvalue())
    sheet = sheet_of(client, out["workbook"])
    assert sheet["auto_filter"] == {}
    assert sheet["hidden_rows"] == [[7, 7], [11, 11], [14, 14]]  # las filas siguen ocultas, como en el archivo
