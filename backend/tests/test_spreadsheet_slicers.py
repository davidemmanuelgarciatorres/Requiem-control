"""REQUIEM Spreadsheet — fase 4: segmentaciones de datos.

Una segmentación muestra los elementos de un campo de una tabla dinámica, o de una columna de una tabla, como botones;
elegirlos filtra. Lo elegido no se guarda en el objeto sino donde Excel lo aplica: el filtro del campo en la tabla
dinámica (que se vuelve a calcular; un campo que no está en ninguna área también filtra mientras tenga segmentación)
o el criterio de la columna en el filtro de la tabla. Los botones sin datos con los demás filtros se marcan (Excel los
atenúa). Sigue a su tabla (renombrada, convertida en rango, columnas renombradas, hoja duplicada) y se va con su tabla
dinámica; todo se deshace exacto.
"""

import pytest

from app.sheets import drawings as dw
from app.sheets import pivot_engine as pve
from app.sheets import pivots as pv
from tests.test_spreadsheet import apply, put
from tests.test_spreadsheet_drawings import book_meta, objects, undo
from tests.test_spreadsheet_pivots import ES, grid, pivot, sales, spec, src, texts


def slicer(sid="s1", **kw):
    return {"id": sid, "kind": "slicer", "r": 1, "c": 6, "w": 144, "h": 200, "field": "Producto", **kw}


def buttons(client, wb, sheet):
    r = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/slicers")
    assert r.status_code == 200, r.text
    return {s["id"]: s for s in r.json()["slicers"]}


def picked(slicer_data):
    return [(b["label"], b["selected"], b["data"]) for b in slicer_data["items"]]


def select(client, wb, sheet, sid, keys, status=200, **kw):
    return apply(client, wb, {"type": "slicer_select", "sheet": sheet, "id": sid, "keys": keys, **kw}, status=status)


def test_model_and_engine():
    s = dw.validate(slicer(pivot="p1"))
    assert (s["caption"], s["header"], s["cols"], s["sort"], s["style"]) == ("", True, 1, "asc", "SlicerStyleLight1")
    assert dw.validate(slicer(table="Ventas", style="SlicerStyleDark6", cols=3))["table"] == "Ventas"
    for bad in (slicer(), slicer(pivot="p1", table="Ventas"), slicer(pivot="p1", style="Otro"), slicer(pivot="p 1")):
        with pytest.raises(ValueError):
            dw.validate(bad)
    # Un campo que no está en ninguna área filtra solo mientras tiene su segmentación (como Excel).
    kw = {"rows": ["Región"], "values": [{"field": "Ventas"}], "fields": {"Producto": {"hidden": ["s:b"]}}}
    assert grid(pve.compute(src(), spec(**kw), ES))[-1] == ["Total general", "43"]
    assert grid(pve.compute(src(), spec(**kw), ES, slicers=["producto"]))[-1] == ["Total general", "16"]
    got = pve.slicer_items(src(), spec(**kw), "Producto", ES, ["Producto"])
    assert got["level"] == "Producto" and not got["truncated"]
    assert [(i["key"], i["label"], i["selected"], i["data"]) for i in got["items"]] == [
        ("s:a", "A", True, True),
        ("s:b", "B", False, True),
    ]
    # Los botones sin datos con los filtros de los otros campos: Este y «(en blanco)» solo tienen ventas de A.
    kw = {"rows": ["Región"], "fields": {"Producto": {"hidden": ["s:a"]}, "Región": {"hidden": ["s:sur"]}}}
    got = pve.slicer_items(src(), spec(**kw), "Región", ES, ["Producto", "Región"])
    assert got["level"] == "Región"
    assert [(i["key"], i["selected"], i["data"]) for i in got["items"]] == [
        ("s:este", True, False),
        ("s:norte", True, True),
        ("s:sur", False, True),
        ("", True, False),
    ]
    desc = pve.slicer_items(src(), spec(**kw), "Región", ES, ["Producto", "Región"], "desc")
    assert [i["label"] for i in desc["items"]] == ["Sur", "Norte", "Este", "(en blanco)"]
    # Un campo agrupado por fechas en la tabla dinámica no tiene segmentación; uno que ya no está, tampoco.
    grouped = spec(rows=["Fecha"], fields={"Fecha": {"group": {"kind": "date", "by": ["years"]}}})
    for field, code in (("Fecha", "sheet.slicer_grouped"), ("Color", "sheet.pivot_field")):
        with pytest.raises(pv.PivotError) as e:
            pve.slicer_items(src(), grouped, field, ES, [])
        assert e.value.code == code


def test_pivot_slicer(client):
    client.register("ana@example.com")
    wb, s1, _data = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])})
    total = (5, 0, 5, 1)
    assert texts(client, wb, s1, total) == [["Total general", "42"]]
    # Producto no está en ninguna área: su segmentación filtra la tabla dinámica.
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer(pivot="p1")]})
    got = buttons(client, wb, s1)["s1"]
    assert got["name"] == "TablaDinámica1" and got["missing"] is None and not got["filtered"]
    assert picked(got) == [("A", True, True), ("B", True, True)]
    res = select(client, wb, s1, "s1", ["s:a"])
    assert texts(client, wb, s1, total) == [["Total general", "15"]]
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["fields"]["Producto"]["hidden"] == ["s:b"]
    got = buttons(client, wb, s1)["s1"]
    assert got["filtered"] and picked(got) == [("A", True, True), ("B", False, True)]
    undo(client, wb, res)
    assert texts(client, wb, s1, total) == [["Total general", "42"]]
    select(client, wb, s1, "s1", ["s:b"])
    assert texts(client, wb, s1, total) == [["Total general", "27"]]
    # Elegir lo mismo no cambia nada; «Borrar filtro» (None) vuelve a mostrar todo.
    assert select(client, wb, s1, "s1", ["s:b"])["inverse"] == []
    select(client, wb, s1, "s1", None)
    assert texts(client, wb, s1, total) == [["Total general", "42"]]
    for keys, code in (([], "sheet.slicer_empty"), (["s:zzz"], "sheet.slicer_empty")):
        assert select(client, wb, s1, "s1", keys, status=422)["error"]["code"] == code
    assert select(client, wb, s1, "nada", None, status=422)["error"]["code"] == "sheet.slicer_missing"

    # Una segmentación de un campo en filas usa el filtro de ese campo: el mismo que su botón.
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer("s2", pivot="p1", field="Región")]})
    select(client, wb, s1, "s2", ["s:sur"])
    assert texts(client, wb, s1, (3, 0, 4, 1)) == [["Sur", "12"], ["Total general", "12"]]
    select(client, wb, s1, "s1", ["s:a"])  # con Producto en A, Norte no tiene datos (está oculta)
    got = buttons(client, wb, s1)
    assert picked(got["s2"]) == [("Norte", False, True), ("Sur", True, True)]
    assert picked(got["s1"]) == [("A", True, True), ("B", False, True)]

    # Quitar la segmentación de un campo sin área deja de filtrar (se borra lo oculto); deshacer la devuelve.
    res = apply(client, wb, {"type": "objects_delete", "sheet": s1, "ids": ["s1"]})
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["fields"]["Producto"]["hidden"] == []
    assert texts(client, wb, s1, (4, 0, 4, 1)) == [["Total general", "12"]]
    undo(client, wb, res)
    assert {o["id"] for o in objects(client, wb)} == {"s1", "s2"}
    assert texts(client, wb, s1, (4, 0, 4, 1)) == [["Total general", "5"]]
    # Agregar una segmentación a un campo sin área que ya tenía algo oculto lo vuelve a aplicar.
    apply(client, wb, {"type": "objects_delete", "sheet": s1, "ids": ["s1", "s2"]})
    # (Región está en filas: su filtro se queda, como el de su botón)
    assert texts(client, wb, s1, (3, 0, 4, 1)) == [["Sur", "12"], ["Total general", "12"]]
    p = book_meta(client, wb)["sheets"][0]["pivots"][0]
    p["fields"]["Producto"] = {"hidden": ["s:a"]}
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": p})
    assert texts(client, wb, s1, (3, 0, 3, 1)) == [["Sur", "12"]]  # sin segmentación, lo oculto de Producto no filtra
    res = apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer(pivot="p1")]})
    assert texts(client, wb, s1, (3, 0, 3, 1)) == [["Sur", "7"]]
    undo(client, wb, res)
    assert objects(client, wb) == [] and texts(client, wb, s1, (3, 0, 3, 1)) == [["Sur", "12"]]

    # Eliminar la tabla dinámica elimina sus segmentaciones (deshacer las devuelve).
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer(pivot="p1"), slicer("s2", pivot="p1")]})
    res = apply(client, wb, {"type": "pivot_delete", "sheet": s1, "ids": ["p1"]})
    assert objects(client, wb) == []
    undo(client, wb, res)
    assert [o["id"] for o in objects(client, wb)] == ["s1", "s2"]


def test_pivot_slicer_errors_and_copies(client):
    client.register("ana@example.com")
    wb, s1, data = sales(client)
    p = pivot(rows=["Región"], values=[{"field": "Ventas"}])
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": p})
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer(pivot="p1")]})
    select(client, wb, s1, "s1", ["s:a"])
    # Al duplicar la hoja, la copia de la segmentación es de la copia de la tabla dinámica.
    apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    copy = book_meta(client, wb)["sheets"][1]
    assert copy["pivots"][0]["id"] != "p1" and copy["objects"][0]["pivot"] == copy["pivots"][0]["id"]
    select(client, wb, copy["id"], "s1", None)
    assert texts(client, wb, copy["id"], (5, 0, 5, 1)) == [["Total general", "42"]]
    assert texts(client, wb, s1, (5, 0, 5, 1)) == [["Total general", "15"]]
    # Si el campo ya no está en el origen, la segmentación lo dice y no filtra.
    apply(client, wb, put(data, (0, 1, "Artículo")))
    apply(client, wb, {"type": "pivot_refresh", "sheet": s1})
    got = buttons(client, wb, s1)["s1"]
    assert got["missing"] == "field" and got["items"] == []
    assert select(client, wb, s1, "s1", None, status=422)["error"]["code"] == "sheet.slicer_field"
    # Si la tabla dinámica ya no está (se eliminó su hoja), también.
    apply(client, wb, {"type": "objects_put", "sheet": data, "objects": [slicer("s9", pivot="p1", field="Región")]})
    apply(client, wb, {"type": "sheet_delete", "sheet": s1})
    assert buttons(client, wb, data)["s9"]["missing"] == "target"
    assert select(client, wb, data, "s9", None, status=422)["error"]["code"] == "sheet.slicer_target"


def table_book(client):
    wb, s1, data = sales(client)
    apply(client, wb, put(data, (5, 0, "Este"), (5, 1, ""), (5, 2, "3")))
    apply(client, wb, {"type": "table_add", "sheet": data, "range": [0, 0, 5, 2], "name": "Ventas"})
    return wb, s1, data


def hidden_rows(client, wb, index=1):
    return book_meta(client, wb)["sheets"][index]["tables"][0]["autofilter"]["hidden"]


def test_table_slicer(client):
    client.register("ana@example.com")
    wb, s1, data = table_book(client)
    table = book_meta(client, wb)["sheets"][1]["tables"][0]
    # La segmentación puede ir en otra hoja: la tabla se nombra, porque su nombre es único en el libro.
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer(table="Ventas")]})
    got = buttons(client, wb, s1)["s1"]
    assert got["name"] == "Ventas" and picked(got) == [
        ("A", True, True),
        ("B", True, True),
        ("(en blanco)", True, True),
    ]
    res = select(client, wb, s1, "s1", ["A"])
    criteria = book_meta(client, wb)["sheets"][1]["tables"][0]["autofilter"]["columns"]["1"]
    assert criteria == {"kind": "values", "items": ["A"], "blanks": False}
    assert hidden_rows(client, wb) == [[2, 2], [4, 5]]
    undo(client, wb, res)
    assert hidden_rows(client, wb) == []
    select(client, wb, s1, "s1", ["b", ""])  # sin distinguir mayúsculas; «» son las vacías
    assert book_meta(client, wb)["sheets"][1]["tables"][0]["autofilter"]["columns"]["1"] == {
        "kind": "values",
        "items": ["B"],
        "blanks": True,
    }
    # Con el filtro de otra columna (su botón), los elementos sin datos se marcan.
    apply(
        client,
        wb,
        {
            "type": "filter_column",
            "sheet": data,
            "table": table["id"],
            "col": 0,
            "criteria": {"kind": "values", "items": ["Norte"]},
        },
    )
    assert picked(buttons(client, wb, s1)["s1"]) == [
        ("A", False, True),
        ("B", True, True),
        ("(en blanco)", True, False),
    ]
    select(client, wb, s1, "s1", ["A", "B", ""])  # todos = sin criterio en esa columna
    assert "1" not in book_meta(client, wb)["sheets"][1]["tables"][0]["autofilter"]["columns"]
    for keys, code in (([], "sheet.slicer_empty"), (["Z"], "sheet.slicer_empty")):
        assert select(client, wb, s1, "s1", keys, status=422)["error"]["code"] == code

    # Sigue a la tabla y a sus columnas renombradas; sin botones de filtro no se puede elegir.
    apply(client, wb, {"type": "table_update", "sheet": data, "id": table["id"], "name": "Pedidos"})
    assert objects(client, wb)[0]["table"] == "Pedidos"
    apply(client, wb, put(data, (0, 1, "Artículo")))
    assert objects(client, wb)[0]["field"] == "Artículo"
    assert picked(buttons(client, wb, s1)["s1"]) == [("A", True, True), ("B", True, True), ("(en blanco)", True, False)]
    apply(client, wb, {"type": "table_update", "sheet": data, "id": table["id"], "filter_button": False})
    assert select(client, wb, s1, "s1", ["A"], status=422)["error"]["code"] == "sheet.table_no_filter"
    apply(client, wb, {"type": "table_update", "sheet": data, "id": table["id"], "filter_button": True})
    # Al duplicar la hoja de la tabla, la segmentación de la copia es de la tabla copiada.
    apply(
        client, wb, {"type": "objects_put", "sheet": data, "objects": [slicer("s2", table="Pedidos", field="Región")]}
    )
    apply(client, wb, {"type": "sheet_duplicate", "sheet": data})
    copy = book_meta(client, wb)["sheets"][2]
    assert copy["tables"][0]["name"] != "Pedidos" and copy["objects"][0]["table"] == copy["tables"][0]["name"]
    # Convertir la tabla en rango elimina sus segmentaciones (deshacer las devuelve).
    res = apply(client, wb, {"type": "table_delete", "sheet": data, "id": table["id"]})
    assert objects(client, wb) == [] and objects(client, wb, 1) == []
    assert buttons(client, wb, s1) == {}
    undo(client, wb, res)
    assert [o["id"] for o in objects(client, wb)] == ["s1"] and [o["id"] for o in objects(client, wb, 1)] == ["s2"]
    # Una tabla que ya no está: la segmentación lo dice.
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer("s3", table="Otra")]})
    assert buttons(client, wb, s1)["s3"]["missing"] == "target"
    assert select(client, wb, s1, "s3", None, status=422)["error"]["code"] == "sheet.slicer_target"


def test_slicers_in_files(client):
    """En XLSX viajan (ver test_spreadsheet_slicer_files.py); ODS no tiene segmentaciones: no se escriben."""
    client.register("ana@example.com")
    wb, s1, _data = table_book(client)
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [slicer(table="Ventas")]})
    for fmt in ("xlsx", "ods"):
        r = client.get(f"/api/workbooks/{wb['id']}/export?format={fmt}")
        assert r.status_code == 200, r.text
        assert (b"slicerCache" in r.content) == (fmt == "xlsx")
