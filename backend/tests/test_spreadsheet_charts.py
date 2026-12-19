"""REQUIEM Spreadsheet — fase 4: gráficos.

Un gráfico es un objeto de dibujo con series que apuntan a rangos de la hoja (como en Excel). Los rangos siguen a las
filas y columnas que se insertan o eliminan, a las hojas que cambian de nombre o se eliminan y a los bloques que se
mueven, con deshacer exacto. Los datos se leen de las celdas en el servidor y lo que no está en las celdas (histograma,
Pareto, cascada, líneas de tendencia) también se calcula ahí: el navegador solo dibuja.
"""

import math

import pytest

from app.sheets import chart_data as cd
from app.sheets import charts as ch
from app.sheets import drawings as dw
from tests.test_ai_gateway import org_id
from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_drawings import objects, undo


def chart(cid="g1", r=1, c=4, **kw):
    series = kw.pop(
        "series",
        [
            {"name_ref": "='Hoja 1'!$B$1", "values": "='Hoja 1'!$B$2:$B$6", "cats": "='Hoja 1'!$A$2:$A$6"},
            {"name_ref": "='Hoja 1'!$C$1", "values": "='Hoja 1'!$C$2:$C$6", "cats": "='Hoja 1'!$A$2:$A$6"},
        ],
    )
    return {"id": cid, "kind": "chart", "r": r, "c": c, "w": 480, "h": 288, "series": series, **kw}


def sales_book(client):
    """Mes, Ventas (con formato de moneda) y Gastos de enero a mayo, con una vacía, un texto y un error."""
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(
            s1,
            (0, 0, "Mes"),
            (0, 1, "Ventas"),
            (0, 2, "Gastos"),
            (1, 0, "Ene"),
            (1, 1, "1200"),
            (1, 2, "800"),
            (2, 0, "Feb"),
            (2, 1, "1500"),
            (2, 2, ""),
            (3, 0, "Mar"),
            (3, 1, "900"),
            (3, 2, "n/d"),
            (4, 0, "Abr"),
            (4, 1, "1800"),
            (4, 2, "=1/0"),
            (5, 0, "May"),
            (5, 1, "2100"),
            (5, 2, "1000"),
        ),
        {"type": "style", "sheet": s1, "ranges": [[1, 1, 5, 1]], "patch": {"nf": "$#,##0"}},
    )
    return wb, s1


def data(client, wb, sheet):
    r = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/charts")
    assert r.status_code == 200, r.text
    return r.json()


# ---- el modelo -----------------------------------------------------------------------------------------------------


def test_chart_model():
    o = dw.validate(
        chart(rot=30, fh=True, series=[{"values": "Hoja1!B2:B5", "cats": "Hoja1!a2:a5", "name": " Ventas "}])
    )
    assert o["series"][0]["values"] == "=Hoja1!B2:B5" and o["series"][0]["cats"] == "=Hoja1!A2:A5"
    assert o["series"][0]["name"] == "Ventas" and o["rot"] == 0 and not o["fh"]  # un gráfico no se gira
    assert o["chart"] == "column" and o["legend"] == "bottom" and o["axis_y"]["grid"] and o["title"] == ""
    assert dw.validate(chart(series=[{"values": "=#REF!"}]))["series"][0]["values"] == "=#REF!"  # se eliminó
    for bad in ("B2:B5", "Hoja1!B2:C5", "SUMA(Hoja1!B2:B5)", "Hoja1!B2:B5,Hoja1!C2:C5"):
        with pytest.raises(ValueError):
            dw.validate(chart(series=[{"values": bad}]))
    with pytest.raises(ValueError):  # el nombre es una celda
        dw.validate(chart(series=[{"values": "Hoja1!B2:B5", "name_ref": "Hoja1!B1:C1"}]))
    with pytest.raises(ValueError):
        dw.validate(chart(axis_y={"min": 10, "max": 5}))
    with pytest.raises(ValueError):
        dw.validate(chart(axis_y={"log": True, "min": 0}))
    with pytest.raises(ValueError):
        dw.validate(chart(chart="sunburst"))
    # circular, histograma, Pareto, cascada y embudo dibujan la primera serie pero conservan las demás (como Excel);
    # solo columnas, líneas y áreas combinan
    pie = dw.validate(chart(chart="pie"))
    assert len(pie["series"]) == 2
    combo = chart(chart="column")
    combo["series"][1] = {**combo["series"][1], "type": "line", "axis2": True}
    assert dw.validate(combo)["series"][1]["type"] == "line"
    radar = dw.validate({**combo, "chart": "radar"})
    assert radar["series"][1]["type"] is None and not radar["series"][1]["axis2"]
    # Las referencias siguen a la hoja: al duplicarla, la copia muestra sus propios datos
    copy = ch.retarget([dw.validate(chart())], "Hoja 1", "Copia de Hoja 1")
    assert copy[0]["series"][0]["values"] == "='Copia de Hoja 1'!$B$2:$B$6"
    assert ch.rewrite([dw.validate(chart())], lambda f: f) is None


# ---- los datos -----------------------------------------------------------------------------------------------------


def test_series_values_categories_formats_and_hidden_rows(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [chart()]})
    got = data(client, wb, s1)["charts"]["g1"]["series"]
    assert [s["name"] for s in got] == ["Ventas", "Gastos"]
    assert got[0]["values"] == [1200, 1500, 900, 1800, 2100] and got[0]["fmt"] == "$#,##0"
    assert got[0]["cats"] == ["Ene", "Feb", "Mar", "Abr", "May"]
    assert got[1]["values"] == [800, None, 0, None, 1000]  # vacía y error sin valor; el texto vale 0 (Excel)
    # Las filas ocultas no se dibujan, salvo que el gráfico lo pida
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 2, "end": 3})
    got = data(client, wb, s1)["charts"]["g1"]["series"]
    assert got[0]["cats"] == ["Ene", "Abr", "May"] and got[0]["values"] == [1200, 1800, 2100]
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [chart(hidden_data=True, blanks="zero")]})
    got = data(client, wb, s1)["charts"]["g1"]["series"]
    assert got[0]["cats"] == ["Ene", "Feb", "Mar", "Abr", "May"]
    assert got[1]["values"] == [800, 0, 0, None, 1000]  # «celdas vacías como cero»
    # Un nombre escrito, sin categorías y una serie que ya no existe
    apply(
        client,
        wb,
        {
            "type": "objects_put",
            "sheet": s1,
            "objects": [chart("g2", series=[{"name": "Meta", "values": "='Hoja 1'!$B$2:$B$3"}, {"values": "=#REF!"}])],
        },
    )
    g2 = data(client, wb, s1)["charts"]["g2"]["series"]
    assert g2[0]["name"] == "Meta" and "cats" not in g2[0] and g2[0]["values"] == [1200]  # la fila 3 está oculta
    assert g2[1] == {"name": "Serie2", "values": [], "fmt": None, "missing": True}
    # Una columna completa se lee hasta la última fila con datos; una fila, a lo ancho
    whole = chart("g3", series=[{"values": "='Hoja 1'!$B:$B"}, {"values": "='Hoja 1'!$B$6:$C$6"}], hidden_data=True)
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [whole]})
    g3 = data(client, wb, s1)["charts"]["g3"]["series"]
    assert g3[0]["values"] == [0, 1200, 1500, 900, 1800, 2100] and g3[1]["values"] == [2100, 1000]


def test_scatter_and_bubble_values(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "1"), (1, 0, "2.5"), (2, 0, "4"), (0, 1, "3"), (1, 1, "5"), (2, 1, "9")))
    apply(client, wb, put(s1, (0, 2, "10"), (1, 2, "20"), (2, 2, "0"), (0, 3, "a"), (1, 3, "b"), (2, 3, "c")))
    xy = {"values": "='Hoja 1'!$B$1:$B$3", "cats": "='Hoja 1'!$A$1:$A$3", "sizes": "='Hoja 1'!$C$1:$C$3"}
    text_x = {"values": "='Hoja 1'!$B$1:$B$3", "cats": "='Hoja 1'!$D$1:$D$3"}
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [chart(chart="bubble", series=[xy, text_x])]})
    got = data(client, wb, s1)["charts"]["g1"]["series"]
    assert got[0]["x"] == [1, 2.5, 4] and got[0]["values"] == [3, 5, 9] and got[0]["sizes"] == [10, 20, 0]
    assert got[1]["x"] == [1, 2, 3] and got[1]["cats"] == ["a", "b", "c"]  # X con texto: 1, 2, 3… como Excel


def test_histogram_pareto_and_waterfall():
    vals = [1, 2, 2, 3, 3, 3, 4, 4, 5, 9]
    n = len(vals)
    mean = sum(vals) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
    width = float(f"{3.5 * sd / n ** (1 / 3):.3g}")  # regla de Scott, como Excel, con tres cifras
    labels, counts = cd.bins(vals, {}, ".")
    assert len(labels) == math.ceil((9 - 1) / width) and sum(counts) == n
    assert labels[0] == f"[1, {1 + width:g}]" and labels[1].startswith("(")  # el primero cerrado, los demás (a, b]
    labels, counts = cd.bins(vals, {"width": 2}, ".")
    assert labels == ["[1, 3]", "(3, 5]", "(5, 7]", "(7, 9]"] and counts == [6, 3, 0, 1]
    labels, counts = cd.bins(vals, {"count": 2}, ",")
    assert labels == ["[1, 5]", "(5, 9]"] and counts == [9, 1]
    labels, counts = cd.bins(vals, {"width": 1, "over": 4, "under": 2}, ".")
    assert labels == ["≤2", "(2, 3]", "(3, 4]", ">4"] and counts == [3, 3, 2, 2]
    assert cd.bins([], {}, ".") == ([], [])
    assert cd.bins([5, 5, 5], {}, ".") == (["[5, 6]"], [3])  # todos iguales: un intervalo
    # Pareto: la suma de cada categoría, de mayor a menor, con el acumulado
    p = cd.pareto(["A", "B", "A", "C", "B", "A"], [5, 3, 5, 1, 1, None], {}, ".")
    assert p["cats"] == ["A", "B", "C"] and p["values"] == [10, 4, 1]
    assert [round(x, 4) for x in p["cum"]] == [0.6667, 0.9333, 1.0]
    p = cd.pareto(None, vals, {"width": 2}, ".")
    assert p["cats"] == ["[1, 3]", "(3, 5]", "(7, 9]", "(5, 7]"] and p["values"] == [6, 3, 1, 0]
    # Cascada: cada barra empieza donde terminó la anterior y un total va de cero a su valor
    w = cd.waterfall([100, -30, 50, 120, -20, None], [3])
    assert w == {"start": [0, 100, 70, 0, 120, 100], "end": [100, 70, 120, 120, 100, 100]}


def test_trendlines():
    xs = [1.0, 2.0, 3.0, 4.0, 5.0]
    t = cd.trendline(xs, [3, 5, 7, 9, 11], {"kind": "linear", "forward": 1, "backward": 0}, ".")
    assert t["eq"] == "y = 2x + 1" and t["r2"] == pytest.approx(1)
    assert t["points"][0] == pytest.approx([1, 3]) and t["points"][-1] == pytest.approx(
        [6, 13]
    )  # pronóstico de 1 periodo
    t = cd.trendline(xs, [5, 3, 1, -1, -3], {"kind": "linear"}, ",")
    assert t["eq"] == "y = -2x + 7"
    ys = [2 * math.exp(0.5 * x) for x in xs]
    t = cd.trendline(xs, ys, {"kind": "exp"}, ".")
    assert t["eq"] == "y = 2e^(0.5x)" and t["r2"] == pytest.approx(1)
    t = cd.trendline(xs, [x * x - 2 * x + 3 for x in xs], {"kind": "poly", "order": 2}, ".")
    assert t["eq"] == "y = 1x^2 - 2x + 3" and t["r2"] == pytest.approx(1)
    t = cd.trendline(xs, [3 * math.log(x) + 1 for x in xs], {"kind": "log"}, ".")
    assert t["eq"] == "y = 3ln(x) + 1"
    t = cd.trendline(xs, [4 * x**1.5 for x in xs], {"kind": "power"}, ".")
    assert t["eq"] == "y = 4x^1.5" and t["r2"] == pytest.approx(1)
    t = cd.trendline(xs, [1, 2, 3, 4, 10], {"kind": "movavg", "period": 2}, ".")
    assert t["points"] == [[2, 1.5], [3, 2.5], [4, 3.5], [5, 7]] and t["eq"] is None
    noisy = cd.trendline(xs, [1, 3, 2, 5, 4], {"kind": "linear"}, ".")
    assert 0 < noisy["r2"] < 1 and noisy["eq"] == "y = 0.8x + 0.6"
    assert cd.trendline([1.0], [1.0], {"kind": "linear"}, ".") is None
    assert cd.trendline(xs, [-1, -2, -3, -4, -5], {"kind": "exp"}, ".") is None  # sin valores positivos


def test_derived_data_through_the_api(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    one = [{"values": "='Hoja 1'!$B$2:$B$6", "cats": "='Hoja 1'!$A$2:$A$6", "trend": {"kind": "linear"}}]
    apply(
        client,
        wb,
        {
            "type": "objects_put",
            "sheet": s1,
            "objects": [
                chart("h", chart="histogram", series=one, bins={"width": 500}),
                chart("p", chart="pareto", series=one),
                chart("w", chart="waterfall", series=one, totals=[4]),
                chart("l", chart="line", series=one),
                chart("pie", chart="pie", series=one),
            ],
        },
    )
    got = data(client, wb, s1)["charts"]
    assert got["h"]["derived"] == {"cats": ["[900, 1400]", "(1400, 1900]", "(1900, 2400]"], "values": [2, 2, 1]}
    assert got["p"]["derived"]["cats"] == ["May", "Abr", "Feb", "Ene", "Mar"]
    assert got["w"]["derived"]["end"] == [1200, 2700, 3600, 5400, 2100]
    assert got["l"]["series"][0]["trend"]["eq"] == "y = 210x + 870"
    assert "trend" not in got["pie"]["series"][0] and "trend" not in got["h"]["series"][0]  # Excel tampoco


# ---- los rangos siguen a la hoja ------------------------------------------------------------------------------------


def test_charts_follow_rows_sheets_and_moves_with_undo(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    added = apply(client, wb, {"type": "sheet_add", "name": "Gráficos"})
    s2 = next(s["id"] for s in added["sheets"] if s["name"] == "Gráficos")
    apply(client, wb, {"type": "objects_put", "sheet": s2, "objects": [chart(r=0, c=0)]})

    def refs():
        return objects(client, wb, 1)[0]["series"][0]

    assert refs()["values"] == "='Hoja 1'!$B$2:$B$6"
    # Filas insertadas en la hoja de los datos: el gráfico de otra hoja las sigue, y deshacer vuelve exacto
    ins = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    assert refs()["values"] == "='Hoja 1'!$B$4:$B$8" and refs()["name_ref"] == "='Hoja 1'!$B$3"
    assert data(client, wb, s2)["charts"]["g1"]["series"][0]["values"] == [1200, 1500, 900, 1800, 2100]
    undo(client, wb, ins)
    assert refs()["values"] == "='Hoja 1'!$B$2:$B$6"
    # Columnas eliminadas: el rango se queda en #REF! y deshacer lo recupera
    gone = apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 1, "count": 1})
    assert refs()["values"] == "=#REF!" and objects(client, wb, 1)[0]["series"][1]["values"] == "='Hoja 1'!$B$2:$B$6"
    undo(client, wb, gone)
    assert refs()["values"] == "='Hoja 1'!$B$2:$B$6"
    # Cambiar el nombre de la hoja
    apply(client, wb, {"type": "sheet_rename", "sheet": s1, "name": "Datos 2026"})
    assert refs()["values"] == "='Datos 2026'!$B$2:$B$6" and refs()["cats"] == "='Datos 2026'!$A$2:$A$6"
    # Mover el bloque (cortar y pegar): el gráfico lo sigue
    moved = apply(
        client,
        wb,
        {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [0, 0, 5, 2], "dst": [10, 3, 10, 3], "cut": True},
    )
    assert refs()["values"] == "='Datos 2026'!$E$12:$E$16"
    undo(client, wb, moved)
    assert refs()["values"] == "='Datos 2026'!$B$2:$B$6"
    # Eliminar la hoja de los datos y recuperarla
    dropped = apply(client, wb, {"type": "sheet_delete", "sheet": s1})
    assert objects(client, wb, 0)[0]["series"][0]["values"] == "=#REF!"  # solo queda «Gráficos»
    assert data(client, wb, s2)["charts"]["g1"]["series"][0]["missing"]
    undo(client, wb, dropped)
    assert refs()["values"] == "='Datos 2026'!$B$2:$B$6"
    # En la misma hoja: insertar filas mueve el gráfico y sus rangos
    apply(
        client,
        wb,
        {
            "type": "objects_put",
            "sheet": s1,
            "objects": [chart("own", r=8, c=0, series=[{"values": "='Datos 2026'!$B$2:$B$6"}])],
        },
    )
    ins = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 1, "count": 1})
    own = objects(client, wb, 0)[0]
    assert own["r"] == 9 and own["series"][0]["values"] == "='Datos 2026'!$B$3:$B$7"
    undo(client, wb, ins)
    own = objects(client, wb, 0)[0]
    assert own["r"] == 8 and own["series"][0]["values"] == "='Datos 2026'!$B$2:$B$6"
    # Al duplicar la hoja, el gráfico de la copia muestra los datos de la copia
    apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    assert objects(client, wb, 1)[0]["series"][0]["values"] == "='Copia de Datos 2026'!$B$2:$B$6"
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert history[0]["kind"] != "objects"  # la copia de la hoja es un solo paso


def test_chart_access(client, make_client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [chart()]})
    other = make_client()
    other.register("beto@example.com")
    assert other.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/charts").status_code == 404
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert (
        viewer.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/charts").json()["charts"]["g1"]["series"][0]["name"]
        == "Ventas"
    )
    bad = viewer.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [{"type": "objects_put", "sheet": s1, "objects": [chart("g2")]}]},
    )
    assert bad.status_code == 403
    missing = client.get(f"/api/workbooks/{wb['id']}/sheets/00000000-0000-0000-0000-000000000000/charts")
    assert missing.status_code == 404

    # La vista previa de «Insertar gráfico» calcula sin guardar (también para quien solo ve el libro)
    url = f"/api/workbooks/{wb['id']}/sheets/{s1}/charts/preview"
    pre = viewer.send("POST", url, json={"chart": {"chart": "pie", "series": [{"values": "='Hoja 1'!$B$2:$B$3"}]}})
    assert pre.status_code == 200 and pre.json()["chart"]["series"][0]["values"] == [1200, 1500]
    assert len(objects(client, wb)) == 1
    bad = client.send("POST", url, json={"chart": {"chart": "pie", "series": [{"values": "B2:B3"}]}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "sheet.chart_invalid"


def test_files_with_charts_still_download(client):
    """Un libro con gráficos se descarga en cada formato (en XLSX van los gráficos; ver test_spreadsheet_chart_files;
    en los demás, solo los datos)."""
    from tests.test_spreadsheet_files import export

    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [chart(), {**chart("g2"), "chart": "pie"}]})
    for fmt in ("xlsx", "ods", "xml", "html", "csv"):
        assert export(client, wb["id"], fmt).content
