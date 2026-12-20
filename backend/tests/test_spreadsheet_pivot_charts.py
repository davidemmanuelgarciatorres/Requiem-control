"""REQUIEM Spreadsheet — fase 4: gráficos dinámicos.

Un gráfico dinámico es un gráfico unido a una tabla dinámica: dibuja lo que ella muestra (una categoría por cada fila de
elementos, sin subtotales ni totales, y una serie por cada columna de elementos) y cambia con ella al cambiar sus
campos, filtrarla, contraerla o actualizarla, con deshacer exacto. Eliminar la tabla dinámica elimina sus gráficos.
"""

import io
import zipfile

import openpyxl
import pytest

from app.sheets import charts as ch
from app.sheets import drawings as dw
from tests.test_spreadsheet import apply, put
from tests.test_spreadsheet_charts import data
from tests.test_spreadsheet_drawings import book_meta, objects, undo
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning
from tests.test_spreadsheet_formats import import_into
from tests.test_spreadsheet_pivot_files import patched
from tests.test_spreadsheet_pivots import pivot, run, sales


def pivot_chart(pid="p1", cid="g1", **kw):
    return {"id": cid, "kind": "chart", "r": 1, "c": 8, "w": 480, "h": 288, "pivot": pid, "series": [], **kw}


def test_layout_and_model():
    # Dos niveles en filas: «Sur» contraída es una sola categoría; los subtotales y el total general no cuentan.
    out = run(
        rows=["Región", "Producto"],
        values=[{"field": "Ventas"}],
        fields={"Región": {"hidden": [""], "collapsed": ["s:sur"]}},
    )
    assert out.chart == {
        "cats": [[2, ["Este", "A"]], [4, ["Norte", "A"]], [5, ["Norte", "B"]], [6, ["Sur"]]],
        "series": [[1, "Suma de Ventas"]],
        "col": 0,
    }
    # Columnas y dos valores: una serie por cada columna de elementos, con los nombres unidos como Excel.
    out = run(
        rows=["Región"],
        cols=["Producto"],
        values=[{"field": "Ventas"}, {"field": "Ventas", "fn": "count"}],
        form="tabular",
        fields={"Región": {"hidden": [""]}},
    )
    assert [s[1] for s in out.chart["series"]] == [
        "A - Suma de Ventas",
        "A - Cuenta de Ventas",
        "B - Suma de Ventas",
        "B - Cuenta de Ventas",
    ]
    # Sin campos en filas: una sola categoría «Total»; sin valores, nada que dibujar.
    assert run(values=[{"field": "Ventas"}]).chart["cats"] == [[1, ["Total"]]]
    assert run(rows=["Región"]).chart == {"cats": [], "series": [], "col": 0}
    # El modelo: un gráfico dinámico puede no tener series todavía y no puede ser de dispersión.
    assert dw.validate(pivot_chart())["pivot"] == "p1"
    for bad in (pivot_chart(chart="scatter"), pivot_chart(pid="con espacios"), {**pivot_chart(), "pivot": None}):
        with pytest.raises(ValueError):
            dw.validate(bad)
    assert "radar" in ch.PIVOT_TYPES and "waterfall" not in ch.PIVOT_TYPES


def test_follows_its_pivot_table(client):
    client.register("ana@example.com")
    wb, s1, data_sheet = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])})
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [pivot_chart()]})
    g = objects(client, wb)[0]
    # Sus series las arma el servidor: los rangos apuntan a la tabla dinámica (A3:B6 → valores B4:B5).
    assert g["series"] == [
        {
            **g["series"][0],
            "name": "Suma de Ventas",
            "values": "='Hoja 1'!$B$4:$B$5",
            "cats": "='Hoja 1'!$A$4:$A$5",
        }
    ]
    got = data(client, wb, s1)["charts"]["g1"]["series"]
    assert [(s["name"], s["cats"], s["values"]) for s in got] == [("Suma de Ventas", ["Norte", "Sur"], [30, 12])]
    # El formato de una serie se conserva al cambiar la tabla dinámica.
    apply(
        client,
        wb,
        {"type": "objects_put", "sheet": s1, "objects": [{**g, "series": [{**g["series"][0], "color": "#FF0000"}]}]},
    )
    p = book_meta(client, wb)["sheets"][0]["pivots"][0]
    apply(
        client,
        wb,
        {"type": "pivot_put", "sheet": s1, "pivot": {**p, "rows": ["Región", "Producto"], "cols": []}},
    )
    g = objects(client, wb)[0]
    assert g["series"][0]["color"] == "#FF0000" and g["series"][0]["values"] == "='Hoja 1'!$B$5:$B$9"
    got = data(client, wb, s1)["charts"]["g1"]["series"][0]
    assert got["cats"] == ["Norte - A", "Norte - B", "Sur - A", "Sur - B"] and got["values"] == [10, 20, 5, 7]
    # Producto en columnas: una serie por producto.
    p = book_meta(client, wb)["sheets"][0]["pivots"][0]
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": {**p, "rows": ["Región"], "cols": ["Producto"]}})
    got = data(client, wb, s1)["charts"]["g1"]["series"]
    assert [(s["name"], s["values"]) for s in got] == [("A", [10, 5]), ("B", [20, 7])]
    assert objects(client, wb)[0]["series"][0]["color"] == "#FF0000"  # la primera serie conserva su color
    # Actualizar: el gráfico muestra los datos nuevos.
    apply(client, wb, put(data_sheet, (1, 2, "100")))
    apply(client, wb, {"type": "pivot_refresh"})
    assert data(client, wb, s1)["charts"]["g1"]["series"][0]["values"] == [100, 5]
    # Filas insertadas arriba: la tabla dinámica y el gráfico se mueven juntos.
    apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    assert objects(client, wb)[0]["series"][0]["values"] == "='Hoja 1'!$B$7:$B$8"
    assert data(client, wb, s1)["charts"]["g1"]["series"][0]["values"] == [100, 5]


def test_undo_delete_and_duplicate(client):
    client.register("ana@example.com")
    wb, s1, _data_sheet = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])})
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [pivot_chart()]})
    p = book_meta(client, wb)["sheets"][0]["pivots"][0]
    res = apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": {**p, "rows": ["Producto"]}})
    assert data(client, wb, s1)["charts"]["g1"]["series"][0]["cats"] == ["A", "B"]
    undo(client, wb, res)
    assert data(client, wb, s1)["charts"]["g1"]["series"][0]["cats"] == ["Norte", "Sur"]
    assert objects(client, wb)[0]["series"][0]["values"] == "='Hoja 1'!$B$4:$B$5"
    # Un gráfico de una tabla dinámica que no existe se rechaza.
    bad = apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [pivot_chart("zz", "g2")]}, status=422)
    assert bad["error"]["code"] == "sheet.chart_pivot"
    # Duplicar la hoja: la copia tiene su propia tabla dinámica y su gráfico es de ella.
    dup = apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    meta = book_meta(client, wb)
    copy = next(s for s in meta["sheets"] if s["id"] == dup["new_sheet"])
    assert copy["pivots"][0]["id"] != "p1" and copy["objects"][0]["pivot"] == copy["pivots"][0]["id"]
    # Eliminar la tabla dinámica elimina su gráfico; deshacer devuelve los dos.
    gone = apply(client, wb, {"type": "pivot_delete", "sheet": s1, "ids": ["p1"]})
    assert objects(client, wb) == []
    copy_now = next(s for s in book_meta(client, wb)["sheets"] if s["id"] == dup["new_sheet"])
    assert len(copy_now["objects"]) == 1  # el de la copia sigue (es de la otra tabla dinámica)
    undo(client, wb, gone)
    assert [o["id"] for o in objects(client, wb)] == ["g1"]
    assert data(client, wb, s1)["charts"]["g1"]["series"][0]["values"] == [30, 12]
    # Borrar todo el contenido de la tabla dinámica también se lleva su gráfico.
    box = book_meta(client, wb)["sheets"][0]["pivots"][0]["range"]
    cleared = apply(client, wb, {"type": "clear", "sheet": s1, "range": box, "what": "all"})
    assert objects(client, wb) == []
    undo(client, wb, cleared)
    assert [o["id"] for o in objects(client, wb)] == ["g1"]


def test_pivot_table_and_chart_on_a_new_sheet(client):
    # Insertar → Gráfico dinámico sobre datos: la hoja nueva, la tabla dinámica y su gráfico en un solo cambio.
    client.register("ana@example.com")
    wb, _s1, _data_sheet = sales(client)
    res = apply(
        client,
        wb,
        {"type": "sheet_add"},
        {"type": "pivot_put", "sheet": "new", "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])},
        {"type": "objects_put", "sheet": "new", "objects": [pivot_chart(c=4)]},
    )
    new = next(s for s in book_meta(client, wb)["sheets"] if s["id"] == res["new_sheet"])
    assert new["objects"][0]["pivot"] == "p1" and new["objects"][0]["series"][0]["values"].endswith("!$B$4:$B$5")
    assert data(client, wb, new["id"])["charts"]["g1"]["series"][0]["values"] == [30, 12]
    undo(client, wb, res)
    assert all(s["id"] != res["new_sheet"] for s in book_meta(client, wb)["sheets"])
    # Sin la hoja nueva antes en el mismo cambio, se rechaza.
    bad = apply(client, wb, {"type": "objects_put", "sheet": "new", "objects": [pivot_chart()]}, status=422)
    assert bad["error"]["code"] == "sheet.object_invalid"


def test_preview_of_a_pivot_chart(client):
    client.register("ana@example.com")
    wb, s1, _data_sheet = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])})
    url = f"/api/workbooks/{wb['id']}/sheets/{s1}/charts/preview"
    r = client.send("POST", url, json={"chart": {"chart": "bar", "pivot": "p1", "series": []}})
    assert r.status_code == 200, r.text
    assert r.json()["chart"]["series"][0]["values"] == [30, 12]
    r = client.send("POST", url, json={"chart": {"chart": "bar", "pivot": "nada", "series": []}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "sheet.chart_pivot"


def _two_pivot_charts(client):
    """Un libro con dos gráficos dinámicos: uno que dibuja Región × Producto (con un color propio) y otro de una tabla
    dinámica sin valores (vacío, como uno recién insertado en Excel)."""
    wb, s1, _ = sales(client)
    apply(
        client,
        wb,
        {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región", "Producto"], values=[{"field": "Ventas"}])},
    )
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [pivot_chart()]})
    g = objects(client, wb)[0]
    g = {**g, "series": [{**g["series"][0], "color": "#FF0000"}]}
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [g]})
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(id="p2", name="Vacía", r=20, rows=["Región"])})
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [pivot_chart("p2", "g2", r=20)]})
    return wb, s1


def _charts(xlsx: bytes) -> list[str]:
    zf = zipfile.ZipFile(io.BytesIO(xlsx))
    return [zf.read(n).decode() for n in sorted(zf.namelist()) if n.startswith("xl/charts/chart")]


def test_in_xlsx(client, tmp_path):
    client.register("ana@example.com")
    wb, s1 = _two_pivot_charts(client)
    before = data(client, wb, s1)["charts"]
    content = export(client, wb["id"]).content
    openpyxl.load_workbook(io.BytesIO(content))
    # Como Excel: cada gráfico dice de qué tabla dinámica es («[Libro]Hoja!Nombre»).
    xml = _charts(content)
    assert "<pivotSource><name>[Ventas.xlsx]Hoja 1!TablaDinámica1</name>" in xml[0]
    assert "<pivotSource><name>[Ventas.xlsx]Hoja 1!Vacía</name>" in xml[1]
    # De vuelta: los dos siguen unidos a su tabla dinámica (también el vacío) y dibujan lo mismo.
    res = upload(client, "Ventas.xlsx", content)
    assert res["report"]["warnings"] == []
    sheet = book_meta(client, res["workbook"])["sheets"][0]
    ids = {p["name"]: p["id"] for p in sheet["pivots"]}
    got = {o["name"]: o for o in sheet["objects"]}
    assert len(got) == 2 and {o["pivot"] for o in got.values()} == {ids["TablaDinámica1"], ids["Vacía"]}
    full = next(o for o in got.values() if o["pivot"] == ids["TablaDinámica1"])
    assert full["series"][0]["color"] == "#FF0000" and full["series"][0]["values"] == "='Hoja 1'!$B$5:$B$9"
    assert next(o for o in got.values() if o["pivot"] == ids["Vacía"])["series"] == []
    after = data(client, res["workbook"], sheet["id"])["charts"][full["id"]]["series"]
    assert [(s["cats"], s["values"]) for s in after] == [(s["cats"], s["values"]) for s in before["g1"]["series"]]
    # Importado como hojas nuevas del mismo libro, la hoja se llama «Hoja 1 (2)» y el gráfico la sigue.
    into = import_into(client, wb, "Ventas.xlsx", content, mode="sheets", sheet=s1)
    assert into["report"]["warnings"] == []
    copy = next(x for x in book_meta(client, wb)["sheets"] if x["name"] == "Hoja 1 (2)")
    assert {o["pivot"] for o in copy["objects"]} == {p["id"] for p in copy["pivots"]}
    assert copy["objects"][0]["series"][0]["values"] == "='Hoja 1 (2)'!$B$5:$B$9"
    # Si su tabla dinámica no se pudo traer, el gráfico queda como uno normal con lo que dibujaba; el vacío no se trae.
    lost = patched(content, "xl/charts/chart1.xml", "!TablaDinámica1<", "!Otra<")
    lost = patched(lost, "xl/charts/chart2.xml", "!Vacía<", "!Otra<")
    res = upload(client, "Ventas.xlsx", lost)
    assert warning(res["report"], "pivot_charts")["count"] == 2
    objs = book_meta(client, res["workbook"])["sheets"][0]["objects"]
    assert len(objs) == 1 and objs[0]["pivot"] is None and objs[0]["series"][0]["values"] == "='Hoja 1'!$B$5:$B$9"


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_pivot_chart_in_libreoffice(client, tmp_path):
    """LibreOffice abre el archivo y conserva el gráfico, pero como gráfico normal (no lee `pivotSource` de XLSX): de
    vuelta en REQUIEM es un gráfico normal con los rangos de la tabla dinámica."""
    client.register("ana@example.com")
    wb, _s1 = _two_pivot_charts(client)
    lo = libreoffice_convert(tmp_path, export(client, wb["id"]).content, "Ventas.xlsx", "xlsx")
    assert _charts(lo) and all("pivotSource" not in x for x in _charts(lo))
    res = upload(client, "Ventas.xlsx", lo)
    objs = [o for o in book_meta(client, res["workbook"])["sheets"][0]["objects"] if o["kind"] == "chart"]
    assert [(o["pivot"], o["series"][0]["values"]) for o in objs if o["series"]] == [(None, "='Hoja 1'!$B$5:$B$9")]
