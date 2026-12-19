"""REQUIEM Spreadsheet — fase 4: tablas dinámicas.

El cálculo (agrupar, resumir, subtotales, totales generales, «Mostrar valores como», agrupar fechas y números, ordenar,
filtrar, contraer) se prueba primero sin base de datos, contra resultados hechos a mano. Después, por la API: crear
una tabla dinámica escribe su resultado en las celdas de la hoja (como Excel), «Actualizar» lee otra vez el origen,
sus celdas no se pueden escribir a mano, se mueve con las filas que se insertan, su origen sigue a las celdas, a las
hojas y a las tablas, y todo se puede deshacer.
"""

import math

import pytest

from app.sheets import pivot_engine as pve
from app.sheets import pivots as pv
from app.sheets.calc import xl
from app.sheets.calc.xl import BLANK
from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_drawings import book_meta, undo

ES = {"locale": "es-MX", "decimal": "."}
# Región, Producto, Ventas, Fecha (1/1/2026 = 46023)
RECORDS = [
    ["Norte", "A", 10.0, 46023.0],
    ["Norte", "B", 20.0, 46054.0],
    ["Sur", "A", 5.0, 46023.0],
    ["sur", "B", 7.0, 46100.0],  # «sur» y «Sur» son el mismo elemento, como en Excel
    ["Este", "A", BLANK, 46400.0],  # sin ventas: su celda queda vacía
    [BLANK, "A", 1.0, 46023.0],  # sin región: «(en blanco)»
]


def src():
    return pve.Source(
        ["Región", "Producto", "Ventas", "Fecha"], [list(r) for r in RECORDS], [None, None, "#,##0", "dd/mm/yyyy"]
    )


def spec(**kw):
    return pv.validate({"id": "p1", "name": "TablaDinámica1", "source": "='Datos'!$A$1:$D$7", "r": 0, "c": 0, **kw})


def grid(out):
    """El resultado como texto, fila por fila («» = vacía), para compararlo con lo que muestra Excel."""
    rows = []
    for r in range(out.height):
        row = []
        for c in range(out.width):
            v, _ = out.cells.get((r, c), (None, None))
            row.append("" if v is None else (f"{v:g}" if isinstance(v, float) else str(v)))
        rows.append(row)
    return rows


def run(**kw):
    return pve.compute(src(), spec(**kw), ES)


# ---- el modelo -----------------------------------------------------------------------------------------------------


def test_model():
    p = spec(rows=["Región"], values=[{"field": "Ventas"}, {"field": "Ventas", "fn": "count"}])
    assert p["cols"] == [pv.VALUES]  # con dos campos de valores, «Σ Valores» va en columnas, como Excel
    assert spec(rows=["Región", pv.VALUES], values=[{"field": "Ventas"}])["rows"] == ["Región"]  # uno: no hace falta
    assert spec(source="Datos!a1:d7")["source"] == "=Datos!A1:D7"
    assert spec(source="=Tabla1")["source"] == "=Tabla1"
    assert p["style"] == "PivotStyleLight16" and p["form"] == "compact" and p["grand_rows"] and p["subtotals_top"]
    for bad in (
        {"rows": ["Región"], "cols": ["región"]},  # un campo en dos áreas
        {"filters": [pv.VALUES]},
        {"source": "=A1:B3"},  # sin hoja
        {"values": [{"field": "Ventas", "fn": "median"}]},
        {"id": "con espacios"},
        {"fields": {"Fecha": {"group": {"kind": "number", "start": 5, "end": 1}}}},
    ):
        with pytest.raises(ValueError):
            spec(**bad)
    # Se mueve con sus filas; insertar filas en medio la cortaría.
    p = {**spec(r=5, c=2), "range": [5, 2, 9, 4]}
    assert (
        pv.shift([p], "row", 0, 3, True)[0]["range"] == [8, 2, 12, 4] and pv.shift([p], "row", 0, 3, True)[0]["r"] == 8
    )
    assert pv.cut([p], "row", 7, 1, True) is not None and pv.cut([p], "row", 5, 1, True) is None
    assert pv.cut([p], "row", 4, 3, False) is not None and pv.cut([p], "row", 5, 5, False) is None
    assert pv.shift([p], "row", 5, 5, False) == []  # se eliminaron todas sus filas
    assert pv.cut([p], "row", 0, 1, True, band=(3, 9)) is not None  # desplazar celdas que la toman en parte
    assert pv.cut([p], "row", 20, 1, True, band=(3, 9)) is None  # debajo de ella: no la toca


# ---- el cálculo ----------------------------------------------------------------------------------------------------


def test_compact_layout_like_excel():
    out = run(rows=["Región"], values=[{"field": "Ventas"}])
    assert grid(out) == [
        ["Etiquetas de fila", "Suma de Ventas"],
        ["Este", ""],
        ["Norte", "30"],
        ["Sur", "12"],
        ["(en blanco)", "1"],
        ["Total general", "43"],
    ]
    assert out.marks == [[0, 0, "h", "rows"]]
    assert out.cells[(1, 1)][1] is None and out.cells[(2, 1)][1] == {"nf": "#,##0"}  # el formato de la columna
    assert out.cells[(0, 0)][1]["b"] and out.cells[(5, 0)][1]["b"]  # encabezados y total general en negrita

    out = run(rows=["Región"], cols=["Producto"], values=[{"field": "Ventas"}])
    assert grid(out) == [
        ["Suma de Ventas", "Etiquetas de columna", "", ""],
        ["Etiquetas de fila", "A", "B", "Total general"],
        ["Este", "", "", ""],
        ["Norte", "10", "20", "30"],
        ["Sur", "5", "7", "12"],
        ["(en blanco)", "1", "", "1"],
        ["Total general", "16", "27", "43"],
    ]
    # Dos niveles en filas: el grupo con su subtotal arriba, los elementos con sangría y el botón de contraer.
    out = run(rows=["Región", "Producto"], values=[{"field": "Ventas"}], fields={"Región": {"hidden": [""]}})
    assert grid(out) == [
        ["Etiquetas de fila", "Suma de Ventas"],
        ["Este", ""],
        ["A", ""],
        ["Norte", "30"],
        ["A", "10"],
        ["B", "20"],
        ["Sur", "12"],
        ["A", "5"],
        ["B", "7"],
        ["Total general", "42"],  # sin «(en blanco)»: los elementos ocultos no cuentan
    ]
    assert out.cells[(4, 0)][1]["ind"] == 1 and out.cells[(3, 0)][1]["b"]
    assert [3, 0, "r", "Región", "s:norte", False] in out.marks


def test_outline_tabular_and_subtotals():
    out = run(
        rows=["Región", "Producto"], values=[{"field": "Ventas"}], form="tabular", fields={"Región": {"hidden": [""]}}
    )
    assert grid(out) == [
        ["Región", "Producto", "Suma de Ventas"],
        ["Este", "A", ""],
        ["Total Este", "", ""],
        ["Norte", "A", "10"],
        ["", "B", "20"],
        ["Total Norte", "", "30"],
        ["Sur", "A", "5"],
        ["", "B", "7"],
        ["Total Sur", "", "12"],
        ["Total general", "", "42"],
    ]
    out = run(
        rows=["Región", "Producto"],
        values=[{"field": "Ventas"}],
        form="outline",
        subtotals_top=False,
        grand_rows=False,
        fields={"Región": {"hidden": ["", "s:este"]}, "Producto": {"sort": "desc"}},
    )
    assert grid(out) == [
        ["Región", "Producto", "Suma de Ventas"],
        ["Norte", "", ""],
        ["", "B", "20"],
        ["", "A", "10"],
        ["Total Norte", "", "30"],
        ["Sur", "", ""],
        ["", "B", "7"],
        ["", "A", "5"],
        ["Total Sur", "", "12"],
    ]
    # Sin subtotales y con un elemento contraído (solo su total).
    out = run(
        rows=["Región", "Producto"],
        values=[{"field": "Ventas"}],
        fields={"Región": {"subtotals": False, "collapsed": ["s:norte"], "hidden": ["", "s:este"]}},
    )
    assert grid(out) == [
        ["Etiquetas de fila", "Suma de Ventas"],
        ["Norte", "30"],
        ["Sur", ""],
        ["A", "5"],
        ["B", "7"],
        ["Total general", "42"],
    ]
    assert [1, 0, "r", "Región", "s:norte", True] in out.marks


def test_values_area_sorting_and_filters():
    two = [{"field": "Ventas"}, {"field": "Ventas", "fn": "count", "name": "Pedidos"}]
    assert grid(run(rows=["Producto"], values=two)) == [
        ["Etiquetas de fila", "Suma de Ventas", "Pedidos"],
        ["A", "16", "3"],  # Este no tiene ventas: no cuenta como pedido
        ["B", "27", "2"],
        ["Total general", "43", "5"],
    ]
    assert grid(run(rows=["Producto", pv.VALUES], values=two)) == [
        ["Etiquetas de fila", ""],
        ["A", ""],
        ["Suma de Ventas", "16"],
        ["Pedidos", "3"],
        ["B", ""],
        ["Suma de Ventas", "27"],
        ["Pedidos", "2"],
        ["Total Suma de Ventas", "43"],
        ["Total Pedidos", "5"],
    ]
    # Ordenar por los valores (de mayor a menor) y filtrar con el área Filtros.
    out = run(
        rows=["Región"],
        filters=["Producto"],
        values=[{"field": "Ventas"}],
        fields={"Región": {"sort": "desc", "sort_by": 0}, "Producto": {"hidden": ["s:b"]}},
    )
    assert grid(out) == [
        ["Producto", "A"],
        ["", ""],
        ["Etiquetas de fila", "Suma de Ventas"],
        ["Norte", "10"],
        ["Sur", "5"],
        ["(en blanco)", "1"],
        ["Este", ""],
        ["Total general", "16"],
    ]
    assert [0, 1, "f", "Producto"] in out.marks
    out = run(rows=["Región"], filters=["Producto"], values=[{"field": "Ventas"}])
    assert grid(out)[0] == ["Producto", "(Todas)"]
    # Solo valores, sin filas ni columnas.
    assert grid(run(values=two)) == [["Suma de Ventas", "Pedidos"], ["43", "5"]]
    # Sin campos: el lugar que ocupará (Excel dibuja ahí las instrucciones).
    empty = run()
    assert (empty.height, empty.width) == pve.PLACEHOLDER and empty.marks == [[0, 0, "p"]]


def test_functions():
    vals = [{"field": "Ventas", "fn": fn} for fn in pv.FUNCS]
    out = pve.compute(src(), spec(values=vals), ES)
    got = dict(zip(pv.FUNCS, (out.cells[(1, j)][0] for j in range(len(pv.FUNCS))), strict=True))
    nums = [10, 20, 5, 7, 1]
    mean = sum(nums) / 5
    assert got["sum"] == 43 and got["count"] == 5 and got["countNums"] == 5 and got["average"] == mean
    assert got["max"] == 20 and got["min"] == 1 and got["product"] == 7000
    assert math.isclose(got["var"], sum((x - mean) ** 2 for x in nums) / 4)
    assert math.isclose(got["varp"], sum((x - mean) ** 2 for x in nums) / 5)
    assert math.isclose(got["stdDev"], math.sqrt(got["var"])) and math.isclose(got["stdDevp"], math.sqrt(got["varp"]))
    assert [out.cells[(0, j)][0] for j in range(3)] == ["Suma de Ventas", "Cuenta de Ventas", "Promedio de Ventas"]
    # Textos y errores en el origen: «Cuenta» los cuenta; la suma muestra el error; el promedio sin números, #¡DIV/0!
    s = pve.Source(["K", "V"], [["a", "x"], ["a", xl.NA], ["b", "y"], ["b", 2.0]], [None, None])
    out = pve.compute(
        s, spec(rows=["K"], values=[{"field": "V"}, {"field": "V", "fn": "count"}, {"field": "V", "fn": "average"}]), ES
    )
    row_a = [out.cells[(1, j)][0] for j in range(1, 4)]
    assert row_a[0] == xl.NA and row_a[1] == 2 and row_a[2] == xl.NA
    s = pve.Source(["K", "V"], [["a", "x"], ["b", 2.0]], [None, None])
    out = pve.compute(s, spec(rows=["K"], values=[{"field": "V"}, {"field": "V", "fn": "average"}]), ES)
    assert out.cells[(1, 1)][0] == 0 and out.cells[(1, 2)][0] == xl.DIV0  # solo texto: suma 0, promedio sin números


def test_show_values_as():
    def show(how, **kw):
        out = run(
            rows=["Región"],
            cols=["Producto"],
            values=[{"field": "Ventas", "show": how, **kw}],
            fields={"Región": {"hidden": ["", "s:este"]}},
        )
        return [[out.cells.get((r, c), (None,))[0] for c in range(1, 4)] for r in range(2, 5)]

    assert show("pct_grand") == [[10 / 42, 20 / 42, 30 / 42], [5 / 42, 7 / 42, 12 / 42], [15 / 42, 27 / 42, 1.0]]
    assert show("pct_col") == [[10 / 15, 20 / 27, 30 / 42], [5 / 15, 7 / 27, 12 / 42], [1.0, 1.0, 1.0]]
    assert show("pct_row") == [[10 / 30, 20 / 30, 1.0], [5 / 12, 7 / 12, 1.0], [15 / 42, 27 / 42, 1.0]]
    assert show("running", base="Región") == [[10, 20, 30], [15, 27, 42], [None, None, None]]
    assert show("pct_running", base="Región") == [[10 / 15, 20 / 27, 30 / 42], [1.0, 1.0, 1.0], [None, None, None]]
    assert show("rank_desc", base="Región") == [[1, 1, 1], [2, 2, 2], [None, None, None]]
    assert show("rank_asc", base="Producto") == [[1, 2, None], [1, 2, None], [1, 2, None]]
    out = run(rows=["Región"], values=[{"field": "Ventas", "show": "pct_grand"}])
    assert out.cells[(2, 1)][1]["nf"] == "0.00%"
    with pytest.raises(pv.PivotError) as e:
        run(rows=["Región"], values=[{"field": "Ventas", "show": "running", "base": "Fecha"}])
    assert e.value.code == "sheet.pivot_base"
    # Porcentaje del total principal: cada producto contra su región.
    out = run(
        rows=["Región", "Producto"],
        values=[{"field": "Ventas", "show": "pct_parent_row"}],
        fields={"Región": {"hidden": ["", "s:este"]}},
    )
    assert [out.cells[(r, 1)][0] for r in range(1, 8)] == [30 / 42, 1 / 3, 2 / 3, 12 / 42, 5 / 12, 7 / 12, 1.0]


def test_grouping():
    out = run(
        rows=["Fecha"],
        values=[{"field": "Ventas"}],
        fields={"Fecha": {"group": {"kind": "date", "by": ["months", "years", "quarters"]}}},
    )
    assert grid(out) == [
        ["Etiquetas de fila", "Suma de Ventas"],
        ["2026", "43"],
        ["Trim.1", "43"],
        ["ene", "16"],
        ["feb", "20"],
        ["mar", "7"],
        ["2027", ""],
        ["Trim.1", ""],
        ["ene", ""],
        ["Total general", "43"],
    ]
    assert [1, 0, "r", "Fecha|years", "y:2026", False] in out.marks
    assert pve.items(
        src(), spec(rows=["Fecha"], fields={"Fecha": {"group": {"kind": "date", "by": ["years"]}}}), "Fecha", ES
    ) == [
        {"key": "y:2026", "label": "2026", "hidden": False},
        {"key": "y:2027", "label": "2027", "hidden": False},
    ]
    out = run(
        rows=["Ventas"],
        values=[{"field": "Ventas", "fn": "count"}],
        fields={"Ventas": {"group": {"kind": "number", "start": 0, "end": 19, "step": 10}}},
    )
    assert grid(out) == [
        ["Etiquetas de fila", "Cuenta de Ventas"],
        ["0-9", "3"],
        ["10-19", "1"],
        [">19", "1"],
        ["(en blanco)", ""],
        ["Total general", "5"],
    ]
    with pytest.raises(pv.PivotError) as e:  # agrupar por fechas un campo de texto
        run(rows=["Región"], fields={"Región": {"group": {"kind": "date"}}})
    assert e.value.code == "sheet.pivot_group"
    # Las fechas sin agrupar se escriben como fechas (con el formato del origen).
    out = run(rows=["Fecha"], values=[{"field": "Ventas"}])
    assert out.cells[(1, 0)] == (46023.0, {"ha": "left", "nf": "dd/mm/yyyy"})


def test_english_words():
    out = pve.compute(src(), spec(rows=["Región"], values=[{"field": "Ventas"}]), {"locale": "en-US", "decimal": "."})
    assert grid(out)[0] == ["Row Labels", "Sum of Ventas"] and grid(out)[-1][0] == "Grand Total"
    assert grid(out)[-2][0] == "(blank)"


def test_missing_fields():
    with pytest.raises(pv.PivotError) as e:
        run(rows=["Ciudad"], values=[{"field": "Ventas"}])
    assert e.value.code == "sheet.pivot_field"
    out = pve.compute(src(), spec(rows=["Ciudad", "Región"], values=[{"field": "Ventas"}]), ES, strict=False)
    assert out.dropped == ["Ciudad"] and grid(out)[0] == ["Etiquetas de fila", "Suma de Ventas"]


# ---- por la API ----------------------------------------------------------------------------------------------------


def sales(client):
    """Hoja «Datos» con Región, Producto y Ventas; la tabla dinámica va en «Hoja 1»."""
    wb, s1 = new_book(client)
    apply(client, wb, {"type": "sheet_add", "name": "Datos"})
    data = book_meta(client, wb)["sheets"][1]["id"]
    rows = [
        ("Región", "Producto", "Ventas"),
        ("Norte", "A", "10"),
        ("Norte", "B", "20"),
        ("Sur", "A", "5"),
        ("Sur", "B", "7"),
    ]
    apply(client, wb, put(data, *((r, c, v) for r, row in enumerate(rows) for c, v in enumerate(row))))
    return wb, s1, data


def pivot(**kw):
    return {"id": "p1", "name": "TablaDinámica1", "source": "=Datos!$A$1:$C$5", "r": 2, "c": 0, **kw}


def texts(client, wb, sheet, rect=(0, 0, 12, 4)):
    got = cells(client, wb, sheet, rect)
    r0, c0, r1, c1 = rect
    return [[(got[(r, c)]["i"] or "") if (r, c) in got else "" for c in range(c0, c1 + 1)] for r in range(r0, r1 + 1)]


def test_create_refresh_and_undo(client):
    client.register("ana@example.com")
    wb, s1, data = sales(client)
    res = apply(
        client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])}
    )
    assert res["info"]["pivot"]["range"] == [2, 0, 5, 1]
    assert texts(client, wb, s1, (2, 0, 5, 1)) == [
        ["Etiquetas de fila", "Suma de Ventas"],
        ["Norte", "30"],
        ["Sur", "12"],
        ["Total general", "42"],
    ]
    meta = book_meta(client, wb)["sheets"][0]
    p = meta["pivots"][0]
    assert (
        p["heads"] == ["Región", "Producto", "Ventas"] and p["kinds"] == ["t", "t", "n"] and p["range"] == [2, 0, 5, 1]
    )
    assert [5, 0, "h", "rows"] not in p["marks"] and [0, 0, "h", "rows"] in p["marks"]
    assert meta["col_widths"]["0"] >= 64  # autoajustar anchos

    # Cambian los datos: la tabla dinámica no cambia sola; «Actualizar» la vuelve a calcular.
    apply(client, wb, put(data, (5, 0, "Este"), (5, 1, "A"), (5, 2, "100")))
    assert texts(client, wb, s1, (5, 1, 5, 1)) == [["42"]]
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": {**p, "source": "=Datos!$A$1:$C$6"}})
    refreshed = apply(client, wb, {"type": "pivot_refresh"})
    assert refreshed["info"]["pivots_refreshed"] == 1
    assert texts(client, wb, s1, (3, 0, 6, 1)) == [
        ["Este", "100"],
        ["Norte", "30"],
        ["Sur", "12"],
        ["Total general", "142"],
    ]
    # Cambiar sus campos: más columnas (las que ya no ocupa se borran).
    wide = apply(
        client,
        wb,
        {"type": "pivot_put", "sheet": s1, "pivot": {**p, "source": "=Datos!$A$1:$C$6", "cols": ["Producto"]}},
    )
    assert wide["info"]["pivot"]["range"] == [2, 0, 7, 3]
    narrow = apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": {**p, "source": "=Datos!$A$1:$C$6"}})
    assert narrow["info"]["pivot"]["range"] == [2, 0, 6, 1] and texts(client, wb, s1, (2, 2, 7, 3)) == [["", ""]] * 6
    undo(client, wb, narrow)
    assert texts(client, wb, s1, (3, 3, 3, 3)) == [["Total general"]]
    # Deshacer la creación: sin tabla dinámica y sin sus celdas.
    first = apply(
        client,
        wb,
        {
            "type": "pivot_put",
            "sheet": s1,
            "pivot": pivot(id="p2", name="Otra", r=20, source="=Datos!$A$1:$C$6", values=[{"field": "Ventas"}]),
        },
    )
    assert texts(client, wb, s1, (20, 0, 21, 0)) == [["Suma de Ventas"], ["142"]]
    undo(client, wb, first)
    assert texts(client, wb, s1, (20, 0, 21, 0)) == [[""], [""]]
    assert [x["id"] for x in book_meta(client, wb)["sheets"][0]["pivots"]] == ["p1"]
    # Eliminarla borra sus celdas; deshacer la devuelve.
    gone = apply(client, wb, {"type": "pivot_delete", "sheet": s1, "ids": ["p1"]})
    assert book_meta(client, wb)["sheets"][0]["pivots"] == [] and texts(client, wb, s1, (2, 0, 2, 0)) == [[""]]
    undo(client, wb, gone)
    assert texts(client, wb, s1, (2, 0, 3, 0)) == [["Suma de Ventas"], ["Etiquetas de fila"]]  # la de Producto


def test_cells_are_protected(client):
    client.register("ana@example.com")
    wb, s1, _ = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])})
    bad = apply(client, wb, put(s1, (3, 1, "99")), status=422)
    assert bad["error"]["code"] == "sheet.pivot_cells"
    bad = apply(client, wb, {"type": "clear", "sheet": s1, "range": [3, 0, 3, 1]}, status=422)
    assert bad["error"]["code"] == "sheet.pivot_cells"
    apply(
        client, wb, {"type": "style", "sheet": s1, "ranges": [[3, 1, 4, 1]], "patch": {"fc": "#FF0000"}}
    )  # formato, sí
    bad = apply(client, wb, {"type": "merge", "sheet": s1, "range": [3, 0, 3, 1]}, status=422)
    assert bad["error"]["code"] == "sheet.pivot_merge"
    bad = apply(client, wb, {"type": "table_add", "sheet": s1, "range": [4, 0, 8, 2]}, status=422)
    assert bad["error"]["code"] == "sheet.table_pivot"
    bad = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 4, "count": 1}, status=422)
    assert bad["error"]["code"] == "sheet.pivot_split"
    # Borrar toda la tabla dinámica la elimina (como Excel); deshacer la devuelve.
    res = apply(client, wb, {"type": "clear", "sheet": s1, "range": [0, 0, 10, 5]})
    assert book_meta(client, wb)["sheets"][0]["pivots"] == []
    apply(client, wb, put(s1, (3, 1, "libre")))
    undo(client, wb, apply(client, wb, put(s1, (3, 1, ""))))
    undo(client, wb, res)
    assert len(book_meta(client, wb)["sheets"][0]["pivots"]) == 1 and texts(client, wb, s1, (3, 1, 3, 1)) == [["30"]]


def test_destination_and_source_checks(client):
    client.register("ana@example.com")
    wb, s1, data = sales(client)
    apply(client, wb, put(s1, (4, 1, "ocupada")))
    bad = apply(
        client,
        wb,
        {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])},
        status=422,
    )
    assert bad["error"]["code"] == "sheet.pivot_not_empty" and bad["error"]["range"] == [2, 0, 5, 1]
    res = apply(
        client,
        wb,
        {
            "type": "pivot_put",
            "sheet": s1,
            "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}]),
            "overwrite": True,
        },
    )
    undo(client, wb, res)
    assert texts(client, wb, s1, (4, 1, 4, 1)) == [["ocupada"]]  # deshacer devuelve lo que había
    cases = [
        ({**pivot(), "r": 1, "c": 1}, data, "sheet.pivot_overlap"),  # encima de sus datos
        ({**pivot(), "rows": ["Ciudad"]}, s1, "sheet.pivot_field"),
        ({**pivot(), "source": "=Nada!$A$1:$B$3"}, s1, "sheet.pivot_source"),
    ]
    for p, sheet, code in cases:
        bad = apply(client, wb, {"type": "pivot_put", "sheet": sheet, "pivot": p}, status=422)
        assert bad["error"]["code"] == code, (p, bad)
    apply(client, wb, put(data, (0, 1, "")))
    bad = apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot()}, status=422)
    assert bad["error"]["code"] == "sheet.pivot_header" and bad["error"]["column"] == "B"
    info = client.send("POST", f"/api/workbooks/{wb['id']}/pivots/source", json={"source": "Datos!A1:A5"})
    assert info.status_code == 200 and info.json()["heads"] == ["Región"] and info.json()["records"] == 4
    assert info.json()["source"] == "=Datos!A1:A5" and info.json()["range"] == [0, 0, 4, 0]
    info = client.send("POST", f"/api/workbooks/{wb['id']}/pivots/source", json={"source": "=B1:B3"})
    assert info.status_code == 422 and info.json()["error"]["code"] == "sheet.pivot_source"


def test_follows_rows_sheets_and_tables(client):
    client.register("ana@example.com")
    wb, s1, data = sales(client)
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": pivot(rows=["Región"], values=[{"field": "Ventas"}])})
    moved = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    p = book_meta(client, wb)["sheets"][0]["pivots"][0]
    assert p["r"] == 4 and p["range"] == [4, 0, 7, 1] and texts(client, wb, s1, (4, 0, 4, 0)) == [["Etiquetas de fila"]]
    apply(client, wb, put(s1, (6, 1, "x")), status=422)  # sus celdas se movieron con ella y siguen protegidas
    undo(client, wb, moved)
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["range"] == [2, 0, 5, 1]
    # El origen sigue a sus celdas (filas insertadas en los datos) y a la hoja (nombre nuevo).
    grow = apply(client, wb, {"type": "insert_rows", "sheet": data, "at": 3, "count": 1})
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["source"] == "=Datos!$A$1:$C$6"
    undo(client, wb, grow)
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["source"] == "=Datos!$A$1:$C$5"
    renamed = apply(client, wb, {"type": "sheet_rename", "sheet": data, "name": "Ventas 2026"})
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["source"] == "='Ventas 2026'!$A$1:$C$5"
    apply(client, wb, {"type": "pivot_refresh", "sheet": s1, "ids": ["p1"]})
    undo(client, wb, renamed)
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["source"] == "=Datos!$A$1:$C$5"
    # Sin la hoja del origen, actualizar avisa (como el #¡REF! de Excel).
    dropped = apply(client, wb, {"type": "sheet_delete", "sheet": data})
    assert book_meta(client, wb)["sheets"][0]["pivots"][0]["source"] == "=#REF!"
    bad = apply(client, wb, {"type": "pivot_refresh"}, status=422)
    assert bad["error"]["code"] == "sheet.pivot_source"
    undo(client, wb, dropped)
    # Con una tabla de origen: crece con la tabla y sigue su nombre; al convertirla en rango, el origen es su rango.
    apply(client, wb, {"type": "table_add", "sheet": data, "range": [0, 0, 4, 2], "name": "Ventas"})
    res = apply(
        client,
        wb,
        {
            "type": "pivot_put",
            "sheet": s1,
            "pivot": pivot(id="p2", name="T", r=20, source="=Ventas", values=[{"field": "Ventas"}]),
        },
    )
    assert texts(client, wb, s1, (21, 0, 21, 0)) == [["42"]]
    table = book_meta(client, wb)["sheets"][1]["tables"][0]
    apply(client, wb, {"type": "table_update", "sheet": data, "id": table["id"], "name": "Ventas2026"})
    by_id = {x["id"]: x for x in book_meta(client, wb)["sheets"][0]["pivots"]}
    assert by_id["p2"]["source"] == "=Ventas2026"
    apply(client, wb, {"type": "table_delete", "sheet": data, "id": table["id"]})
    by_id = {x["id"]: x for x in book_meta(client, wb)["sheets"][0]["pivots"]}
    assert by_id["p2"]["source"] == "=Datos!$A$1:$C$5"
    assert res["info"]["pivot"]["range"] == [20, 0, 21, 0]


def test_items_endpoint_and_dropped_fields(client):
    client.register("ana@example.com")
    wb, s1, data = sales(client)
    p = pivot(
        rows=["Región"], cols=["Producto"], values=[{"field": "Ventas"}], fields={"Producto": {"hidden": ["s:b"]}}
    )
    apply(client, wb, {"type": "pivot_put", "sheet": s1, "pivot": p})
    r = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/pivots/p1/items?field=Producto")
    assert r.status_code == 200 and r.json()["items"] == [
        {"key": "s:a", "label": "A", "hidden": False},
        {"key": "s:b", "label": "B", "hidden": True},
    ]
    r = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/pivots/zz/items?field=Producto")
    assert r.status_code == 404
    # Si el origen pierde un campo, «Actualizar» lo quita de la tabla dinámica (como Excel).
    apply(client, wb, put(data, (0, 1, "Artículo")))
    apply(client, wb, {"type": "pivot_refresh", "sheet": s1})
    p = book_meta(client, wb)["sheets"][0]["pivots"][0]
    assert p["cols"] == [] and p["heads"] == ["Región", "Artículo", "Ventas"]
    assert texts(client, wb, s1, (2, 0, 2, 1)) == [["Etiquetas de fila", "Suma de Ventas"]]


def test_on_a_new_sheet_in_one_step(client):
    """«Nueva hoja de cálculo»: la hoja y la tabla dinámica van en el mismo cambio y se deshacen juntas."""
    client.register("ana@example.com")
    wb, _, _ = sales(client)
    res = apply(
        client,
        wb,
        {"type": "sheet_add"},
        {"type": "pivot_put", "sheet": "new", "pivot": pivot(r=2, rows=["Región"], values=[{"field": "Ventas"}])},
    )
    new = res["new_sheet"]
    meta = book_meta(client, wb)
    assert len(meta["sheets"]) == 3
    assert next(s for s in meta["sheets"] if s["id"] == new)["pivots"][0]["range"] == [2, 0, 5, 1]
    assert texts(client, wb, new, (3, 0, 4, 1)) == [["Norte", "30"], ["Sur", "12"]]
    undo(client, wb, res)
    assert len(book_meta(client, wb)["sheets"]) == 2
    # Sin una hoja agregada antes en el mismo cambio, «new» no vale.
    bad = apply(client, wb, {"type": "pivot_put", "sheet": "new", "pivot": pivot(rows=["Región"])}, status=422)
    assert bad["error"]["code"] == "sheet.pivot_invalid"
