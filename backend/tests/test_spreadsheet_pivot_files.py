"""REQUIEM Spreadsheet — fase 4: tablas dinámicas en XLSX.

REQUIEM escribe cada tabla dinámica como Excel (su caché con los registros y su definición, marcada para actualizarse
al abrir) y la vuelve a leer igual. LibreOffice la abre como tabla dinámica, la calcula con su propio motor (y da lo
mismo que REQUIEM) y REQUIEM lee la que guarda LibreOffice. Lo que REQUIEM todavía no reproduce (un campo calculado,
«Diferencia de»…) queda con los valores del archivo y se informa.
"""

import io
import re
import zipfile

import openpyxl
import pytest

from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_drawings import book_meta
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning
from tests.test_spreadsheet_formats import import_into
from tests.test_spreadsheet_pivots import texts

ROWS = [
    ("Región", "Producto", "Ventas", "Fecha"),
    ("Norte", "A", "10", "15/01/2026"),
    ("Norte", "B", "20", "10/02/2026"),
    ("Sur", "A", "5", "20/01/2026"),
    ("Sur", "B", "7", "05/04/2026"),
    ("Este", "A", "3", "03/03/2027"),
    ("Oeste", "B", "12.5", "28/02/2026"),
]

# Por fecha (años y meses en columnas, dos campos de valores), en diseño tabular, ordenada de la Z a la A, con un
# elemento oculto y otro contraído.
BY_DATE = {
    "id": "p1",
    "name": "Ventas por región",
    "source": "=Datos!$A$1:$D$7",
    "r": 2,
    "c": 0,
    "rows": ["Región", "Producto"],
    "cols": ["Fecha"],
    "values": [{"field": "Ventas"}, {"field": "Ventas", "fn": "count", "name": "Cuántas"}],
    "fields": {
        "Fecha": {"group": {"kind": "date", "by": ["years", "months"]}},
        "Región": {"sort": "desc", "hidden": ["s:este"], "collapsed": ["s:sur"]},
    },
    "form": "tabular",
    "style": "PivotStyleMedium9",
}

# Sobre una tabla, con un filtro (un elemento elegido), números agrupados en intervalos, «% del total general» con su
# formato, «Total en», orden por un valor, diseño de esquema con los subtotales abajo, sin totales generales ni
# encabezados y con texto en las celdas vacías.
BY_TABLE = {
    "id": "p2",
    "name": "Por intervalos",
    "source": "=Ventas",
    "r": 2,
    "c": 14,
    "rows": ["Región", "Ventas"],
    "filters": ["Producto"],
    "values": [
        {"field": "Ventas", "show": "pct_grand", "fmt": "0.0%", "name": "Parte"},
        {"field": "Ventas", "fn": "max", "show": "running", "base": "Región"},
    ],
    "fields": {
        "Ventas": {"group": {"kind": "number", "start": 0, "end": 19, "step": 10}},
        "Producto": {"hidden": ["s:b"]},
        "Región": {"sort": "desc", "sort_by": 0, "subtotals": False},
    },
    "form": "outline",
    "subtotals_top": False,
    "grand_rows": False,
    "grand_cols": False,
    "headers": False,
    "empty": "—",
    "style": "PivotStyleLight16",
}


def sales(client):
    wb, s1 = new_book(client)
    apply(client, wb, {"type": "sheet_add", "name": "Datos"})
    data = book_meta(client, wb)["sheets"][1]["id"]
    apply(client, wb, put(data, *((r, c, v) for r, row in enumerate(ROWS) for c, v in enumerate(row))))
    apply(client, wb, {"type": "table_add", "sheet": data, "range": [0, 0, 6, 3], "name": "Ventas"})
    return wb, s1, data


def with_pivots(client):
    wb, s1, data = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": BY_DATE})
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": BY_TABLE})
    return wb, s1, data


def pivots(meta, index=0):
    return {p["name"]: p for p in meta["sheets"][index]["pivots"]}


def same(a, b):
    """La misma tabla dinámica salvo su identificador (el que se importa recibe uno nuevo)."""
    return {k: v for k, v in a.items() if k != "id"} == {k: v for k, v in b.items() if k != "id"}


def norm(rows):
    """Las celdas con sus números redondeados (un valor que viaja en el archivo puede cambiar en su último dígito)."""
    return [[f"{float(v):.12g}" if re.fullmatch(r"-?\d+\.\d+", v) else v for v in row] for row in rows]


def numbers(rows):
    """Los números de un resultado, en orden: lo que debe dar igual en otro programa (los rótulos cambian de idioma)."""
    out = []
    for row in rows:
        for v in row:
            text = str(v if v is not None else "").lstrip("'")
            if re.fullmatch(r"-?\d+(\.\d+)?", text):
                out.append(round(float(text), 9))
    return out


def test_pivots_travel_to_xlsx_and_come_back_the_same(client):
    client.register("ana@example.com")
    wb, s1, _data = with_pivots(client)
    before = pivots(book_meta(client, wb))
    assert before["Ventas por región"]["range"] == [2, 0, 12, 11] and before["Por intervalos"]["range"][:2] == [2, 14]
    content = export(client, wb["id"]).content
    zf = zipfile.ZipFile(io.BytesIO(content))
    names = set(zf.namelist())
    assert {"xl/pivotTables/pivotTable1.xml", "xl/pivotTables/pivotTable2.xml"} <= names
    assert {"xl/pivotCache/pivotCacheDefinition1.xml", "xl/pivotCache/pivotCacheRecords2.xml"} <= names
    workbook_xml = zf.read("xl/workbook.xml").decode()
    assert workbook_xml.count("<pivotCache ") == 2
    cache = zf.read("xl/pivotCache/pivotCacheDefinition1.xml").decode()
    assert 'refreshOnLoad="1"' in cache and '<worksheetSource ref="A1:D7" sheet="Datos"/>' in cache
    assert 'name="Años" numFmtId="0" databaseField="0"' in cache and 'groupBy="months"' in cache
    assert '<worksheetSource name="Ventas"/>' in zf.read("xl/pivotCache/pivotCacheDefinition2.xml").decode()
    table = zf.read("xl/pivotTables/pivotTable2.xml").decode()
    assert 'showDataAs="percentOfTotal"' in table and 'showDataAs="runTotal"' in table
    assert 'rowGrandTotals="0"' in table and 'colGrandTotals="0"' in table and 'missingCaption="—"' in table
    assert '<pageField fld="1" item="0" hier="-1"/>' in table and "autoSortScope" in table  # «A», el primero
    # openpyxl (como Excel) reconoce las dos tablas dinámicas.
    ws = openpyxl.load_workbook(io.BytesIO(content))["Hoja 1"]
    assert sorted(p.name for p in ws._pivots) == ["Por intervalos", "Ventas por región"]
    # De vuelta en REQUIEM: las mismas tablas dinámicas y las mismas celdas.
    res = upload(client, "Ventas.xlsx", content)
    assert warning(res["report"], "pivots") is None and warning(res["report"], "pivots_order") is None
    back = book_meta(client, res["workbook"])
    after = pivots(back)
    assert set(after) == set(before)
    for name, p in before.items():
        assert same(p, after[name]), name
    new_s1 = back["sheets"][0]["id"]
    assert texts(client, res["workbook"], new_s1, (0, 0, 12, 24)) == texts(client, wb, s1, (0, 0, 12, 24))
    assert texts(client, wb, s1, (5, 0, 6, 3)) == [
        ["Región", "Producto", "Suma de Ventas", "Cuántas"],
        ["Sur", "", "5", "1"],  # contraída, ordenada de la Z a la A
    ]


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_computes_our_pivots_and_requiem_reads_its_pivots(client, tmp_path):
    client.register("ana@example.com")
    wb, s1, _data = with_pivots(client)
    content = export(client, wb["id"]).content
    ours = texts(client, wb, s1, (2, 0, 10, 11))
    # LibreOffice la abre como tabla dinámica (en ODS, «piloto de datos»), con el origen y las áreas.
    ods = libreoffice_convert(tmp_path / "ods", content, "Ventas.xlsx", "ods")
    body = zipfile.ZipFile(io.BytesIO(ods)).read("content.xml").decode()
    assert body.count("<table:data-pilot-table ") == 2 and 'table:name="Ventas por región"' in body
    # Y la calcula igual que REQUIEM (sus rótulos están en el idioma de LibreOffice).
    lo = libreoffice_convert(tmp_path / "xlsx", content, "Ventas.xlsx", "xlsx")
    ws = openpyxl.load_workbook(io.BytesIO(lo))["Hoja 1"]
    theirs = [[c.value for c in row] for row in ws.iter_rows(min_row=3, max_row=11, max_col=12)]
    assert numbers(theirs) == numbers(ours)
    assert [ws.cell(r, 1).value for r in (7, 8)] == ["Sur", "Oeste"]  # «Sur» contraída, «Este» oculta
    # REQUIEM lee la que guardó LibreOffice: mismas áreas, valores, agrupación, ocultos, orden y diseño.
    res = upload(client, "De LibreOffice.xlsx", lo)
    assert warning(res["report"], "pivots") is None and warning(res["report"], "pivots_order") is None
    got = pivots(book_meta(client, res["workbook"]))["Ventas por región"]
    want = pivots(book_meta(client, wb))["Ventas por región"]
    for key in ("source", "r", "c", "rows", "cols", "values", "form", "style", "grand_rows", "grand_cols"):
        assert got[key] == want[key], key
    assert got["fields"]["Región"]["hidden"] == ["s:este"] and got["fields"]["Región"]["sort"] == "desc"
    assert got["fields"]["Fecha"]["group"]["by"] == ["years", "months"]
    # LibreOffice no guarda en XLSX qué elementos están contraídos: REQUIEM la recalcula con «Sur» expandida.
    assert got["fields"]["Región"]["collapsed"] == []
    # Las tablas dinámicas de ODS todavía no se importan: quedan sus valores y se informa.
    from_ods = upload(client, "Ventas.ods", ods)
    assert warning(from_ods["report"], "pivots_ods")["count"] == 2
    assert book_meta(client, from_ods["workbook"])["sheets"][0]["pivots"] == []


def patched(content: bytes, part: str, old: str, new: str) -> bytes:
    """El mismo XLSX con un cambio en una de sus partes (para simular lo que escribe Excel)."""
    src = zipfile.ZipFile(io.BytesIO(content))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == part:
                text = data.decode()
                assert old in text, (part, old)
                data = text.replace(old, new, 1).encode()
            dst.writestr(info, data)
    return out.getvalue()


def test_what_requiem_cannot_reproduce_keeps_the_values_of_the_file(client):
    client.register("ana@example.com")
    wb, s1, _data = with_pivots(client)
    content = export(client, wb["id"]).content
    file_cells = texts(client, wb, s1, (0, 0, 12, 24))
    table1, table2 = "xl/pivotTables/pivotTable1.xml", "xl/pivotTables/pivotTable2.xml"
    cases = {
        # «Diferencia de» (REQUIEM todavía no la tiene).
        "difference": patched(content, table2, 'showDataAs="runTotal"', 'showDataAs="difference"'),
        # Un campo calculado de la caché.
        "calculated": patched(
            content,
            "xl/pivotCache/pivotCacheDefinition1.xml",
            '<cacheField name="Ventas" numFmtId="0">',
            '<cacheField name="Ventas" numFmtId="0" formula="Ventas*2" databaseField="0">',
        ),
        # Un filtro de etiqueta.
        "label filter": patched(
            content,
            table1,
            "<pivotTableStyleInfo",
            '<filters count="1"><filter fld="0" type="captionEqual" evalOrder="-1" id="1"/></filters>'
            "<pivotTableStyleInfo",
        ),
        # Una definición dañada.
        "broken": patched(content, table2, "<location ", "<location <"),
    }
    for case, data in cases.items():
        res = upload(client, f"{case}.xlsx", data)
        w = warning(res["report"], "pivots")
        assert w is not None and w["count"] == 1, case
        meta = book_meta(client, res["workbook"])
        kept = [p["name"] for p in meta["sheets"][0]["pivots"]]
        assert len(kept) == 1 and kept[0] not in w["items"], case
        # Las celdas de la que no se pudo reproducir son las del archivo; la otra se volvió a calcular igual.
        assert norm(texts(client, res["workbook"], meta["sheets"][0]["id"], (0, 0, 12, 24))) == norm(file_cells), case

    # Sin «Ordenar», Excel guarda el orden de los elementos en la lista: de la Z a la A se lee como tal…
    manual = patched(content, table1, 'sortType="ascending"', 'sortType="manual"')  # «Producto»
    manual = patched(
        manual, table1, '<items count="3"><item x="0"/><item x="1"/>', '<items count="3"><item x="1"/><item x="0"/>'
    )
    res = upload(client, "De la Z a la A.xlsx", manual)
    assert warning(res["report"], "pivots_order") is None
    assert pivots(book_meta(client, res["workbook"]))["Ventas por región"]["fields"]["Producto"]["sort"] == "desc"
    # … y otro orden manual (aquí, el del origen) se ordena de la A a la Z y se informa.
    manual = patched(content, table1, 'sortType="descending"', 'sortType="manual"')  # «Región»
    manual = patched(
        manual,
        table1,
        '<item x="1" sd="0"/><item x="3"/><item x="0"/><item x="2" h="1"/>',
        '<item x="0"/><item x="1" sd="0"/><item x="2" h="1"/><item x="3"/>',
    )
    res = upload(client, "Orden manual.xlsx", manual)
    assert warning(res["report"], "pivots_order")["items"] == ["Ventas por región"]
    region = pivots(book_meta(client, res["workbook"]))["Ventas por región"]["fields"]["Región"]
    assert region["sort"] == "asc" and region["hidden"] == ["s:este"] and region["collapsed"] == ["s:sur"]


def test_import_into_the_open_workbook(client):
    client.register("ana@example.com")
    source, _s1, _data = with_pivots(client)
    content = export(client, source["id"]).content
    wb, s1 = new_book(client, "Destino")
    apply(client, wb, {"type": "sheet_add", "name": "Datos"})  # «Datos» ya existe: la del archivo se renombra
    before = book_meta(client, wb)
    out = import_into(client, wb, "Ventas.xlsx", content, mode="sheets", sheet=s1, base_revision=before["revision"])
    assert warning(out["report"], "pivots") is None
    meta = book_meta(client, wb)
    names = [s["name"] for s in sorted(meta["sheets"], key=lambda s: s["position"])]
    assert "Datos (2)" in names and "Hoja 1 (2)" in names
    home = next(i for i, s in enumerate(meta["sheets"]) if s["name"] == "Hoja 1 (2)")
    got = pivots(meta, home)
    # Su origen sigue a la hoja renombrada (y el de la tabla, a la tabla, que también se renombró).
    assert got["Ventas por región"]["source"] == "='Datos (2)'!$A$1:$D$7"
    assert got["Por intervalos"]["source"].startswith("=Ventas")
    new_home = meta["sheets"][home]["id"]
    assert texts(client, wb, new_home, (5, 0, 6, 3))[1] == ["Sur", "", "5", "1"]
    # En la celda seleccionada se traen sus valores, como celdas normales.
    here = import_into(client, wb, "Ventas.xlsx", content, mode="here", sheet=s1, r=0, c=0)
    assert warning(here["report"], "pivots_here")["count"] == 2
    meta = book_meta(client, wb)
    assert next(s for s in meta["sheets"] if s["id"] == s1)["pivots"] == []
    assert texts(client, wb, s1, (6, 0, 6, 3)) == [["Sur", "", "5", "1"]]
