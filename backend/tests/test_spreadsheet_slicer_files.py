"""REQUIEM Spreadsheet — fase 4: segmentaciones de datos en XLSX.

REQUIEM escribe cada segmentación como Excel (su caché con el nombre definido `Slicer_…`, la parte `slicers` de su
hoja y su marco en el dibujo con un rectángulo de respaldo) y la vuelve a leer igual: la de una tabla dinámica con lo
elegido (también en un campo que no está en ninguna área) y la de una tabla con su columna. openpyxl y LibreOffice
abren el archivo (LibreOffice no tiene segmentaciones: muestra el rectángulo). Excel no está disponible aquí: el
formato sigue la especificación de Excel 2010 y 2013 (MS-XLSX) y no se probó en Excel.
"""

import io
import zipfile

import openpyxl
import pytest

from tests.test_spreadsheet import apply, new_book
from tests.test_spreadsheet_drawings import book_meta
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning
from tests.test_spreadsheet_formats import import_into
from tests.test_spreadsheet_pivot_files import patched, sales
from tests.test_spreadsheet_pivots import texts
from tests.test_spreadsheet_slicers import buttons, picked, select

PIVOT = {
    "id": "p1",
    "name": "Por región",
    "source": "=Datos!$A$1:$D$7",
    "r": 2,
    "c": 0,
    "rows": ["Región"],
    "values": [{"field": "Ventas"}],
}


def slicer(sid, **kw):
    return {"id": sid, "kind": "slicer", "r": 1, "c": 4, "w": 144, "h": 200, **kw}


def with_slicers(client):
    """Una tabla dinámica con dos segmentaciones (Producto, que no está en ninguna área, y Región, en filas) y una
    segmentación de la tabla «Ventas» (su columna Región)."""
    wb, s1, data = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": PIVOT})
    product = slicer(
        "s1", pivot="p1", field="Producto", name="Producto", caption="Artículo", cols=2, style="SlicerStyleDark3"
    )
    region = slicer("s2", pivot="p1", field="Región", name="Región", c=7, sort="desc", header=False)
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [product, region]})
    table = slicer("s3", table="Ventas", field="Región", name="Región", c=6)
    apply(client, wb, {"type": "objects_put", "sheet": data, "objects": [table]})
    select(client, wb, s1, "s1", ["s:a"])  # solo A: «Oeste» se queda sin datos
    select(client, wb, s1, "s2", ["s:norte", "s:sur", "s:oeste"])  # sin «Este»
    select(client, wb, data, "s3", ["Norte", "Sur"])
    return wb, s1, data


def slicers_of(meta, index):
    return {o["name"]: o for o in meta["sheets"][index]["objects"] if o["kind"] == "slicer"}


def test_slicers_travel_to_xlsx_and_come_back_the_same(client):
    client.register("ana@example.com")
    wb, s1, data = with_slicers(client)
    ours = texts(client, wb, s1, (2, 0, 6, 1))
    assert ours == [
        ["Etiquetas de fila", "Suma de Ventas"],
        ["Norte", "10"],
        ["Sur", "5"],
        ["Total general", "15"],
        ["", ""],
    ]
    before = buttons(client, wb, s1)
    content = export(client, wb["id"]).content
    zf = zipfile.ZipFile(io.BytesIO(content))
    names = set(zf.namelist())
    assert {f"xl/slicerCaches/slicerCache{n}.xml" for n in (1, 2, 3)} <= names
    assert {"xl/slicers/slicer1.xml", "xl/slicers/slicer2.xml"} <= names
    types = zf.read("[Content_Types].xml").decode()
    assert types.count("application/vnd.ms-excel.slicerCache+xml") == 3
    assert types.count("application/vnd.ms-excel.slicer+xml") == 2
    book = zf.read("xl/workbook.xml").decode()
    assert '<definedName name="Slicer_Producto">#N/A</definedName>' in book
    assert '<definedName name="Slicer_Región">#N/A</definedName>' in book
    assert '<definedName name="Slicer_Región1">#N/A</definedName>' in book
    assert book.count("<x14:slicerCache ") == 3 and "<x15:slicerCaches" in book
    # La caché de la segmentación de la tabla dinámica: cada elemento con su lugar en la caché de la tabla dinámica,
    # los elegidos y los que no tienen datos con los demás filtros.
    product = zf.read("xl/slicerCaches/slicerCache1.xml").decode()
    assert 'name="Slicer_Producto" sourceName="Producto"' in product
    assert '<pivotTable tabId="1" name="Por región"/>' in product
    assert '<i x="0" s="1"/><i x="1"/>' in product
    region = zf.read("xl/slicerCaches/slicerCache2.xml").decode()
    assert 'sortOrder="descending"' in region and '<i x="3" s="1" nd="1"/>' in region  # Oeste: solo vende B
    assert '<i x="2"/>' in region  # Este, oculto
    table = zf.read("xl/slicerCaches/slicerCache3.xml").decode()
    assert '<x15:tableSlicerCache tableId="1" column="1"' in table
    # La tabla dinámica guarda el filtro de Producto (sin área) y el número de su caché para las segmentaciones.
    pivot = zf.read("xl/pivotTables/pivotTable1.xml").decode()
    assert '<pivotField showAll="0"><items count="3"><item x="0"/><item x="1" h="1"/>' in pivot
    assert 'pivotCacheId="1"' in zf.read("xl/pivotCache/pivotCacheDefinition1.xml").decode()
    slicers = zf.read("xl/slicers/slicer1.xml").decode()
    assert 'name="Producto" cache="Slicer_Producto" caption="Artículo" columnCount="2"' in slicers
    assert 'style="SlicerStyleDark3"' in slicers and 'showCaption="0"' in slicers
    drawing = zf.read("xl/drawings/drawing1.xml").decode()
    assert drawing.count("<sle:slicer ") == 2 and 'Requires="a14"' in drawing
    assert 'Requires="sle15"' in zf.read("xl/drawings/drawing2.xml").decode()
    sheet = zf.read("xl/worksheets/sheet1.xml").decode()
    assert "{A8765BA9-456A-4dab-B4F3-ACF838C121DE}" in sheet and sheet.endswith("</extLst></worksheet>")
    # openpyxl lo abre (sus nombres definidos son los de las cachés).
    assert set(openpyxl.load_workbook(io.BytesIO(content)).defined_names) == {
        "Slicer_Producto",
        "Slicer_Región",
        "Slicer_Región1",
    }

    # REQUIEM lo vuelve a leer igual: sin avisos, sin los nombres de las cachés, con lo elegido y su aspecto.
    res = upload(client, "Segmentaciones.xlsx", content)
    assert warning(res["report"], "objects") is None and warning(res["report"], "pivots") is None
    meta = book_meta(client, res["workbook"])
    assert meta["names"] == []
    new_pivot = meta["sheets"][0]["pivots"][0]
    got = slicers_of(meta, 0)
    assert set(got) == {"Producto", "Región"}
    p, r = got["Producto"], got["Región"]
    assert (p["pivot"], p["field"], p["caption"], p["cols"], p["style"], p["header"]) == (
        new_pivot["id"],
        "Producto",
        "Artículo",
        2,
        "SlicerStyleDark3",
        True,
    )
    assert (r["pivot"], r["field"], r["sort"], r["header"], r["caption"]) == (
        new_pivot["id"],
        "Región",
        "desc",
        False,
        "",
    )
    assert (p["r"], p["c"], p["w"], p["h"]) == (1, 4, 144, 200)
    assert new_pivot["fields"]["Producto"]["hidden"] == ["s:b"]
    home = meta["sheets"][0]["id"]
    assert texts(client, res["workbook"], home, (2, 0, 6, 1)) == ours
    after = buttons(client, res["workbook"], home)
    assert [picked(after[o["id"]]) for o in (p, r)] == [picked(before["s1"]), picked(before["s2"])]
    t = slicers_of(meta, 1)["Región 1"]  # el nombre de una segmentación es único en el libro (como en Excel)
    assert (t["table"], t["field"], t["pivot"]) == ("Ventas", "Región", None)
    assert picked(buttons(client, res["workbook"], meta["sheets"][1]["id"])[t["id"]]) == picked(
        buttons(client, wb, data)["s3"]
    )


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_opens_the_file_with_slicers(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, _data = with_slicers(client)
    content = export(client, wb["id"]).content
    # LibreOffice no tiene segmentaciones: muestra el rectángulo de respaldo y conserva la tabla dinámica.
    ods = libreoffice_convert(tmp_path / "ods", content, "Segmentaciones.xlsx", "ods")
    body = zipfile.ZipFile(io.BytesIO(ods)).read("content.xml").decode()
    assert body.count("Esta forma representa una segmentación de datos.") == 3
    assert body.count("<table:data-pilot-table ") == 1
    # Lo que guarda LibreOffice se importa (los rectángulos, como formas).
    lo = libreoffice_convert(tmp_path / "xlsx", content, "Segmentaciones.xlsx", "xlsx")
    res = upload(client, "De LibreOffice.xlsx", lo)
    assert warning(res["report"], "pivots") is None


def test_what_cannot_travel(client):
    client.register("ana@example.com")
    wb, s1, _data = with_slicers(client)
    content = export(client, wb["id"]).content
    # Si su tabla dinámica no se puede reproducir, la segmentación no se importa y se informa.
    broken = patched(content, "xl/pivotTables/pivotTable1.xml", "<location ", "<location <")
    res = upload(client, "Dañada.xlsx", broken)
    assert warning(res["report"], "pivots")["count"] == 1
    assert warning(res["report"], "objects")["items"] == ["slicer"]
    meta = book_meta(client, res["workbook"])
    assert slicers_of(meta, 0) == {} and set(slicers_of(meta, 1)) == {"Región 1"}
    # Una caché que no está en el archivo: tampoco.
    lost = patched(content, "xl/slicers/slicer1.xml", 'cache="Slicer_Producto"', 'cache="Slicer_Otra"')
    res = upload(client, "Sin caché.xlsx", lost)
    assert warning(res["report"], "objects")["items"] == ["slicer"]
    assert set(slicers_of(book_meta(client, res["workbook"]), 0)) == {"Región"}
    # La de un campo agrupado en intervalos no va en el archivo (Excel guarda esos elementos de otro modo).
    apply(
        client,
        wb,
        {
            "type": "pivot_put",
            "sheet": s1,
            "pivot": {
                **PIVOT,
                "rows": ["Región", "Ventas"],
                "fields": {"Ventas": {"group": {"kind": "number", "start": 0, "end": 19, "step": 10}}},
            },
        },
    )
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer("s4", pivot="p1", field="Ventas", c=10)]})
    zf = zipfile.ZipFile(io.BytesIO(export(client, wb["id"]).content))
    assert "Slicer_Ventas" not in zf.read("xl/workbook.xml").decode()
    assert zf.read("xl/drawings/drawing1.xml").decode().count("<sle:slicer ") == 2


def test_import_into_the_open_workbook(client):
    client.register("ana@example.com")
    source, _s1, _data = with_slicers(client)
    content = export(client, source["id"]).content
    wb, s1 = new_book(client, "Destino")
    apply(client, wb, {"type": "table_add", "sheet": s1, "range": [0, 0, 2, 1], "name": "Ventas"})
    before = book_meta(client, wb)
    out = import_into(client, wb, "Ventas.xlsx", content, mode="sheets", sheet=s1, base_revision=before["revision"])
    assert warning(out["report"], "objects") is None
    meta = book_meta(client, wb)
    by_name = {s["name"]: s for s in meta["sheets"]}
    renamed = by_name["Datos"]["tables"][0]["name"]
    assert renamed != "Ventas"  # «Ventas» ya estaba: la del archivo se renombra y su segmentación la sigue
    assert {o["table"] for o in by_name["Datos"]["objects"] if o["kind"] == "slicer"} == {renamed}
    home = by_name["Hoja 1 (2)"]
    pivot = home["pivots"][0]
    assert {o["pivot"] for o in home["objects"] if o["kind"] == "slicer"} == {pivot["id"]}
    assert texts(client, wb, home["id"], (5, 0, 5, 1)) == [["Total general", "15"]]
