"""REQUIEM Spreadsheet — tablas (Insertar → Tabla, Inicio → Dar formato como tabla), como las de Excel: nombre único en
el libro, encabezados que son los nombres de las columnas, fila de totales, estilo y opciones, y una tabla que se mueve
con sus celdas. Deshacer deja todo exactamente como estaba."""

from tests.test_spreadsheet import apply, cells, new_book, put, snapshot
from tests.test_spreadsheet_formulas import add_sheet, inputs, n, values


def meta(client, wb, sheet):
    return next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == sheet)


def tables(client, wb, sheet):
    return meta(client, wb, sheet)["tables"]


def add(sheet, rng, **extra):
    return {"type": "table_add", "sheet": sheet, "range": list(rng), **extra}


def update(sheet, table_id, **changes):
    return {"type": "table_update", "sheet": sheet, "id": table_id, **changes}


def state(client, wb, *sheets):
    """Lo que debe quedar igual al deshacer: celdas, estructura y tablas de cada hoja."""
    return [(snapshot(client, wb, s), tables(client, wb, s), meta(client, wb, s)["merges"]) for s in sheets]


def undo(client, wb, out):
    return apply(client, wb, *out["inverse"], kind="undo")


def names(table):
    return [c["name"] for c in table["columns"]]


def sales(sheet, r=0, c=0):
    """Encabezados y tres filas de datos (desde A1, o desde la fila `r` y la columna `c`)."""
    rows = [
        ("Producto", "Cantidad", "Monto"),
        ("Martillo", "2", "150"),
        ("Clavos", "10", "35.5"),
        ("Pinzas", "1", "220"),
    ]
    return put(sheet, *[(r + i, c + j, v) for i, row in enumerate(rows) for j, v in enumerate(row)])


def test_a_table_takes_its_column_names_from_the_headers_and_undo_removes_it(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(s1, (0, 0, "Producto"), (0, 1, "Precio"), (0, 3, "precio"), (0, 4, "2024"), (0, 5, "=1+1")),
        put(s1, *[(r, c, str(r * 10 + c)) for r in range(1, 4) for c in range(6)]),
    )
    before = state(client, wb, s1)

    out = apply(client, wb, add(s1, (0, 0, 3, 5)))
    [t] = tables(client, wb, s1)
    assert out["info"]["table"] == {"id": t["id"], "name": "Tabla1"}
    assert t["name"] == "Tabla1" and t["range"] == [0, 0, 3, 5] and t["header"] and not t["totals"]
    assert t["style"] == "TableStyleMedium2" and t["banded_rows"] and not t["banded_cols"] and t["filter_button"]
    # Como Excel: vacío → «Columna3», repetido (sin distinguir mayúsculas) → con número, número y fórmula → su texto.
    assert names(t) == ["Producto", "Precio", "Columna3", "precio2", "2024", "2"]
    heads = inputs(client, wb, s1, (0, 0, 0, 5))
    assert heads == {
        (0, 0): "Producto",
        (0, 1): "Precio",
        (0, 2): "Columna3",
        (0, 3): "precio2",
        (0, 4): "'2024",
        (0, 5): "'2",
    }

    assert state(client, wb, s1) != before
    redo = undo(client, wb, out)
    assert state(client, wb, s1) == before
    apply(client, wb, *redo["inverse"], kind="redo")
    assert tables(client, wb, s1)[0]["id"] == t["id"] and names(tables(client, wb, s1)[0])[3] == "precio2"


def test_without_headers_a_header_row_is_inserted_above_the_data(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "1"), (1, 0, "2"), (0, 1, "a"), (1, 1, "b"), (0, 3, "fuera"), (5, 5, "=A2")))
    before = state(client, wb, s1)

    out = apply(client, wb, add(s1, (0, 0, 1, 1), header=False))
    [t] = tables(client, wb, s1)
    assert t["range"] == [0, 0, 2, 1] and names(t) == ["Columna1", "Columna2"]
    got = inputs(client, wb, s1, (0, 0, 6, 6))
    # Solo bajan las celdas de la tabla; lo de al lado se queda y las fórmulas las siguen.
    assert got == {
        (0, 0): "Columna1",
        (0, 1): "Columna2",
        (1, 0): "1",
        (2, 0): "2",
        (1, 1): "a",
        (2, 1): "b",
        (0, 3): "fuera",
        (5, 5): "=A3",
    }
    undo(client, wb, out)
    assert state(client, wb, s1) == before


def test_only_a_header_row_takes_the_row_below_and_names_are_unique_in_the_book(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(client, wb, put(s1, (0, 0, "Fecha"), (0, 1, "Nota")), {"type": "name_put", "name": "Ventas", "formula": "=1"})

    apply(client, wb, add(s1, (0, 0, 0, 1)))
    assert tables(client, wb, s1)[0]["range"] == [0, 0, 1, 1]
    apply(client, wb, add(s2, (5, 5, 6, 6)))
    assert tables(client, wb, s2)[0]["name"] == "Tabla2"

    # El nombre es único entre tablas y nombres definidos (sin distinguir mayúsculas), y sigue las reglas de Excel.
    taken = apply(client, wb, add(s2, (10, 0, 12, 1), name="ventas"), status=409)
    assert taken["error"]["code"] == "table.name_taken"
    assert apply(client, wb, add(s2, (10, 0, 12, 1), name="TABLA1"), status=409)["error"]["code"] == "table.name_taken"
    assert apply(client, wb, add(s2, (10, 0, 12, 1), name="B2"), status=422)["error"]["code"] == "name.invalid"
    assert apply(client, wb, add(s2, (10, 0, 12, 1), name="Con espacio"), status=422)["error"]["code"] == "name.invalid"
    clash = apply(client, wb, {"type": "name_put", "name": "tabla2", "formula": "=1"}, status=409)
    assert clash["error"]["code"] == "table.name_taken"
    style = apply(client, wb, add(s2, (10, 0, 12, 1), style="TableStyleNeon9"), status=422)
    assert style["error"]["code"] == "request.invalid"

    t1 = tables(client, wb, s1)[0]
    renamed = apply(client, wb, update(s1, t1["id"], name="Inventario"))
    assert tables(client, wb, s1)[0]["name"] == "Inventario"
    assert apply(client, wb, update(s1, t1["id"], name="tabla2"), status=409)["error"]["code"] == "table.name_taken"
    apply(client, wb, update(s1, t1["id"], name="INVENTARIO"))  # cambiar solo mayúsculas sí se puede
    assert tables(client, wb, s1)[0]["name"] == "INVENTARIO"
    undo(client, wb, renamed)
    assert tables(client, wb, s1)[0]["name"] == "Tabla1"


def test_tables_do_not_overlap_tables_merged_cells_or_the_sheet_filter(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)))
    t = tables(client, wb, s1)[0]

    assert apply(client, wb, add(s1, (3, 2, 6, 4)), status=422)["error"]["code"] == "sheet.table_overlap"
    merged = apply(client, wb, {"type": "merge", "sheet": s1, "range": [1, 0, 1, 1]}, status=422)
    assert merged["error"]["code"] == "sheet.table_merge"
    apply(client, wb, {"type": "merge", "sheet": s1, "range": [10, 0, 10, 1]})
    assert apply(client, wb, add(s1, (9, 0, 12, 2)), status=422)["error"]["code"] == "sheet.table_merged"
    apply(
        client, wb, put(s1, (20, 0, "Zona"), (21, 0, "Norte")), {"type": "filter", "sheet": s1, "range": [20, 0, 20, 0]}
    )
    assert apply(client, wb, add(s1, (20, 0, 22, 1)), status=422)["error"]["code"] == "sheet.table_filter"
    apply(client, wb, {"type": "filter", "sheet": s1, "range": None})
    over = apply(client, wb, {"type": "filter", "sheet": s1, "range": [1, 1, 1, 1]}, status=422)
    assert over["error"]["code"] == "sheet.filter_table"
    assert tables(client, wb, s1) == [t]


def test_writing_a_header_renames_its_column_like_excel_and_undo_restores_it(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    before = state(client, wb, s1)

    # Repetir un nombre: el número lo lleva la columna que se acaba de escribir (la otra no cambia).
    out = apply(client, wb, put(s1, (0, 0, "MONTO")))
    assert names(tables(client, wb, s1)[0]) == ["MONTO2", "Cantidad", "Monto"]
    assert inputs(client, wb, s1, (0, 0, 0, 0)) == {(0, 0): "MONTO2"}
    undo(client, wb, out)
    assert state(client, wb, s1) == before

    # Vaciar un encabezado le pone «ColumnaN»; un número o una fórmula se vuelven su texto.
    out = apply(client, wb, put(s1, (0, 0, ""), (0, 1, "7"), (0, 2, "=SUMA(B2:B4)")))
    t = tables(client, wb, s1)[0]
    assert t["id"] == tid and names(t) == ["Columna1", "7", "13"]
    got = cells(client, wb, s1, (0, 0, 0, 2))
    assert {k: v["i"] for k, v in got.items()} == {(0, 0): "Columna1", (0, 1): "'7", (0, 2): "'13"}
    assert {k: v["v"] for k, v in got.items()} == {
        (0, 0): {"t": "s", "v": "Columna1"},
        (0, 1): {"t": "s", "v": "7"},
        (0, 2): {"t": "s", "v": "13"},
    }
    undo(client, wb, out)
    assert state(client, wb, s1) == before

    # Borrar la fila de encabezados con «Borrar todo»: vuelven los nombres predeterminados.
    out = apply(client, wb, {"type": "clear", "sheet": s1, "range": [0, 0, 0, 2]})
    assert names(tables(client, wb, s1)[0]) == ["Columna1", "Columna2", "Columna3"]
    undo(client, wb, out)
    assert state(client, wb, s1) == before


def test_totals_row_like_excel_remembers_its_functions_and_makes_room(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    before = state(client, wb, s1)

    out = apply(client, wb, update(s1, tid, totals=True))
    t = tables(client, wb, s1)[0]
    assert t["totals"] and t["range"] == [0, 0, 4, 2]
    assert inputs(client, wb, s1, (4, 0, 4, 2)) == {(4, 0): "Total", (4, 2): "=SUBTOTALES(109,Tabla1[Monto])"}
    assert [(c["total"], c["label"]) for c in t["columns"]] == [(None, "Total"), (None, None), ("sum", None)]
    undo(client, wb, out)
    assert state(client, wb, s1) == before

    # Lo escrito en la fila de totales queda en su columna: al ocultarla y volverla a mostrar, sale igual.
    apply(client, wb, update(s1, tid, totals=True))
    apply(client, wb, put(s1, (4, 1, "=SUBTOTALES(101,Tabla1[Cantidad])"), (4, 2, "=MAX(C2:C4)")))
    t = tables(client, wb, s1)[0]
    assert [(c["total"], c["label"], c["formula"]) for c in t["columns"]] == [
        (None, "Total", None),
        ("average", None, None),
        ("custom", None, "=MAX(C2:C4)"),
    ]
    apply(client, wb, update(s1, tid, totals=False))
    assert tables(client, wb, s1)[0]["range"] == [0, 0, 3, 2]
    assert inputs(client, wb, s1, (4, 0, 4, 5)) == {}
    apply(client, wb, put(s1, (4, 0, "debajo"), (4, 4, "al lado")))
    on = apply(client, wb, update(s1, tid, totals=True))
    # La fila de abajo estaba ocupada: se insertan celdas solo en las columnas de la tabla.
    assert inputs(client, wb, s1, (4, 0, 5, 4)) == {
        (4, 0): "Total",
        (4, 1): "=SUBTOTALES(101,Tabla1[Cantidad])",
        (4, 2): "=MAX(C2:C4)",
        (5, 0): "debajo",
        (4, 4): "al lado",
    }
    undo(client, wb, on)
    assert inputs(client, wb, s1, (4, 0, 5, 4)) == {(4, 0): "debajo", (4, 4): "al lado"}

    # Con coma decimal el separador es «;»; en un libro en inglés, SUBTOTAL.
    wb2, t1 = new_book(client, "Otro")
    client.send("PATCH", f"/api/workbooks/{wb2['id']}", json={"settings": {"decimal": ",", "locale": "en-US"}})
    apply(client, wb2, put(t1, (0, 0, "Item"), (1, 0, "x")), add(t1, (0, 0, 1, 0)))
    apply(client, wb2, update(t1, tables(client, wb2, t1)[0]["id"], totals=True))
    assert inputs(client, wb2, t1, (2, 0, 2, 0)) == {(2, 0): "=SUBTOTAL(103;Table1[Item])"}


def test_header_row_can_be_hidden_and_shown_again(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    before = state(client, wb, s1)

    off = apply(client, wb, update(s1, tid, header=False))
    t = tables(client, wb, s1)[0]
    assert not t["header"] and t["range"] == [1, 0, 3, 2] and names(t) == ["Producto", "Cantidad", "Monto"]
    assert inputs(client, wb, s1, (0, 0, 0, 2)) == {}
    on = apply(client, wb, update(s1, tid, header=True))
    assert tables(client, wb, s1)[0]["range"] == [0, 0, 3, 2]
    assert state(client, wb, s1) == before
    undo(client, wb, on)
    undo(client, wb, off)
    assert state(client, wb, s1) == before

    # Sin lugar arriba (fila 1 de la hoja), la tabla baja una fila para sus encabezados.
    apply(client, wb, update(s1, tid, header=False))
    apply(client, wb, put(s1, (0, 0, "título")))
    shown = apply(client, wb, update(s1, tid, header=True))
    assert tables(client, wb, s1)[0]["range"] == [1, 0, 4, 2]
    assert inputs(client, wb, s1, (0, 0, 2, 2)) == {
        (0, 0): "título",
        (1, 0): "Producto",
        (1, 1): "Cantidad",
        (1, 2): "Monto",
        (2, 0): "Martillo",
        (2, 1): "2",
        (2, 2): "150",
    }
    undo(client, wb, shown)
    assert tables(client, wb, s1)[0]["range"] == [1, 0, 3, 2]


def test_tables_follow_inserted_and_deleted_rows_columns_and_cells(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1, 2, 1), add(s1, (2, 1, 5, 3)))  # B3:D6: con lugar arriba y a la izquierda
    tid = tables(client, wb, s1)[0]["id"]
    before = state(client, wb, s1)

    def rng():
        return tables(client, wb, s1)[0]["range"]

    def check(op, expect):
        out = apply(client, wb, op)
        got = tables(client, wb, s1)
        assert (got[0]["range"] if got else None) == expect, op
        undo(client, wb, out)
        assert state(client, wb, s1) == before, op
        return got

    check({"type": "insert_rows", "sheet": s1, "at": 0, "count": 2}, [4, 1, 7, 3])  # arriba: baja
    check({"type": "insert_rows", "sheet": s1, "at": 4, "count": 2}, [2, 1, 7, 3])  # dentro: crece
    check({"type": "insert_rows", "sheet": s1, "at": 6, "count": 2}, [2, 1, 5, 3])  # justo debajo: no cambia
    check({"type": "delete_rows", "sheet": s1, "at": 3, "count": 2}, [2, 1, 3, 3])
    headless = check({"type": "delete_rows", "sheet": s1, "at": 2, "count": 1}, [2, 1, 4, 3])
    assert not headless[0]["header"] and names(headless[0]) == ["Producto", "Cantidad", "Monto"]
    assert check({"type": "delete_rows", "sheet": s1, "at": 0, "count": 10}, None) == []
    added = check({"type": "insert_cols", "sheet": s1, "at": 2, "count": 1}, [2, 1, 5, 4])
    assert names(added[0]) == ["Producto", "Columna2", "Cantidad", "Monto"]
    gone = check({"type": "delete_cols", "sheet": s1, "at": 2, "count": 1}, [2, 1, 5, 2])
    assert names(gone[0]) == ["Producto", "Monto"]
    check({"type": "delete_cols", "sheet": s1, "at": 1, "count": 3}, None)

    # Insertar columnas dentro de la tabla también escribe el encabezado nuevo.
    out = apply(client, wb, {"type": "insert_cols", "sheet": s1, "at": 3, "count": 2})
    assert inputs(client, wb, s1, (2, 3, 2, 4)) == {(2, 3): "Columna3", (2, 4): "Columna4"}
    undo(client, wb, out)

    # Una tabla no se queda sin datos, ni se parte al desplazar solo unas celdas (como Excel).
    empty = apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 3, "count": 3}, status=422)
    assert empty["error"]["code"] == "sheet.table_empty"
    part = {"type": "insert_cells", "sheet": s1, "range": [3, 1, 3, 2], "shift": "down"}
    assert apply(client, wb, part, status=422)["error"]["code"] == "sheet.table_split"
    side = {"type": "insert_cells", "sheet": s1, "range": [3, 2, 4, 2], "shift": "right"}
    assert apply(client, wb, side, status=422)["error"]["code"] == "sheet.table_split"
    check({"type": "insert_cells", "sheet": s1, "range": [0, 1, 1, 3], "shift": "down"}, [4, 1, 7, 3])
    check({"type": "insert_cells", "sheet": s1, "range": [4, 0, 5, 4], "shift": "down"}, [2, 1, 7, 3])
    check({"type": "insert_cells", "sheet": s1, "range": [10, 1, 11, 3], "shift": "down"}, [2, 1, 5, 3])
    check({"type": "insert_cells", "sheet": s1, "range": [2, 0, 5, 0], "shift": "right"}, [2, 2, 5, 4])
    check({"type": "delete_cells", "sheet": s1, "range": [0, 0, 1, 5], "shift": "up"}, [0, 1, 3, 3])
    check({"type": "insert_cells", "sheet": s1, "range": [0, 5, 9, 5], "shift": "right"}, [2, 1, 5, 3])
    assert tables(client, wb, s1)[0]["id"] == tid and rng() == [2, 1, 5, 3]


def test_cutting_a_whole_table_moves_it_and_copying_part_leaves_it(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    before = state(client, wb, s1, s2)

    cut = {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [0, 0, 3, 2], "dst": [5, 4, 5, 4], "cut": True}
    out = apply(client, wb, cut)
    assert tables(client, wb, s1)[0]["range"] == [5, 4, 8, 6]
    undo(client, wb, out)
    assert state(client, wb, s1, s2) == before

    away = {"type": "copy", "sheet": s2, "src_sheet": s1, "src": [0, 0, 5, 3], "dst": [1, 1, 1, 1], "cut": True}
    out = apply(client, wb, away)
    assert tables(client, wb, s1) == [] and tables(client, wb, s2)[0]["range"] == [1, 1, 4, 3]
    assert tables(client, wb, s2)[0]["id"] == tid
    undo(client, wb, out)
    assert state(client, wb, s1, s2) == before

    # Mover solo una parte (o copiar) deja la tabla donde está; lo pegado encima de un encabezado le cambia el nombre.
    apply(client, wb, {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [1, 0, 1, 0], "dst": [0, 1, 0, 1]})
    t = tables(client, wb, s1)[0]
    assert t["range"] == [0, 0, 3, 2] and names(t) == ["Producto", "Martillo", "Monto"]
    apply(client, wb, put(s1, (6, 0, "x")), add(s1, (6, 0, 7, 0)))
    clash = {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [6, 0, 7, 0], "dst": [2, 2, 2, 2], "cut": True}
    assert apply(client, wb, clash, status=422)["error"]["code"] == "sheet.table_overlap"


def test_copies_and_restored_sheets_get_free_table_names(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2), name="Ventas"))

    out = apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    copy = out["new_sheet"]
    assert [t["name"] for t in tables(client, wb, copy)] == ["Ventas_2"]
    assert names(tables(client, wb, copy)[0]) == ["Producto", "Cantidad", "Monto"]

    apply(client, wb, {"type": "sheet_delete", "sheet": s1})
    apply(client, wb, put(s2, (0, 0, "a"), (1, 0, "1")), add(s2, (0, 0, 1, 0), name="Ventas"))
    apply(client, wb, {"type": "sheet_restore", "sheet": s1})
    assert [t["name"] for t in tables(client, wb, s1)] == ["Ventas_3"]

    # La copia del libro conserva sus tablas (es otro libro: mismos nombres).
    dup = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    found = sorted(t["name"] for s in dup["sheets"] for t in s["tables"])
    assert found == ["Ventas", "Ventas_2", "Ventas_3"]


def test_style_options_resize_and_convert_to_range(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), put(s1, (0, 3, "Extra")), add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    before = state(client, wb, s1)

    out = apply(
        client,
        wb,
        update(s1, tid, style=None, banded_rows=False, banded_cols=True, first_col=True, last_col=True),
        update(s1, tid, filter_button=False),
    )
    t = tables(client, wb, s1)[0]
    assert t["style"] is None and not t["banded_rows"] and t["banded_cols"] and t["first_col"] and t["last_col"]
    assert not t["filter_button"]
    assert out["revision"] > 0
    undo(client, wb, out)
    assert state(client, wb, s1) == before
    # Lo mismo que ya tenía no cuenta como cambio.
    same = apply(client, wb, update(s1, tid, banded_rows=True, style="TableStyleMedium2"))
    assert same["inverse"] == []

    grown = apply(client, wb, update(s1, tid, range=[0, 0, 5, 4]))
    t = tables(client, wb, s1)[0]
    assert t["range"] == [0, 0, 5, 4] and names(t) == ["Producto", "Cantidad", "Monto", "Extra", "Columna5"]
    assert inputs(client, wb, s1, (0, 4, 0, 4)) == {(0, 4): "Columna5"}
    undo(client, wb, grown)
    assert state(client, wb, s1) == before
    moved = apply(client, wb, update(s1, tid, range=[1, 0, 5, 2]), status=422)
    assert moved["error"]["code"] == "sheet.table_resize"
    apart = apply(client, wb, update(s1, tid, range=[0, 10, 3, 12]), status=422)
    assert apart["error"]["code"] == "sheet.table_resize"
    shrunk = apply(client, wb, update(s1, tid, range=[0, 0, 2, 1]))
    assert names(tables(client, wb, s1)[0]) == ["Producto", "Cantidad"]
    undo(client, wb, shrunk)
    apply(client, wb, update(s1, tid, totals=True))
    busy = apply(client, wb, update(s1, tid, range=[0, 0, 6, 2]), status=422)
    assert busy["error"]["code"] == "sheet.table_resize_totals"

    snap = snapshot(client, wb, s1)
    assert snap[1][(4, 2)][0] == "=SUBTOTALES(109,Tabla1[Monto])"
    assert values(client, wb, s1, (4, 2, 4, 2)) == {(4, 2): n(405.5)}
    gone = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    # Convertir en rango deja lo escrito igual (las celdas toman el aspecto de la tabla como formato: ver la prueba
    # siguiente); las fórmulas que nombraban la tabla pasan a direcciones normales.
    after = snapshot(client, wb, s1)
    written = {k: v[0] for k, v in after[1].items() if k != (4, 2) and v[0] is not None}
    assert tables(client, wb, s1) == [] and after[0] == snap[0]
    assert written == {k: v[0] for k, v in snap[1].items() if k != (4, 2) and v[0] is not None}
    assert after[1][(4, 2)][0] == "=SUBTOTALES(109,$C$2:$C$4)"
    assert values(client, wb, s1, (4, 2, 4, 2)) == {(4, 2): n(405.5)}
    undo(client, wb, gone)
    assert tables(client, wb, s1)[0]["id"] == tid and snapshot(client, wb, s1) == snap
    missing = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": "nada"}, status=404)
    assert missing["error"]["code"] == "sheet.table_not_found"


def test_converting_to_a_range_keeps_the_look_of_the_table_as_cell_formatting(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        sales(s1),
        {"type": "style", "sheet": s1, "ranges": [[2, 0, 2, 0]], "patch": {"i": True, "bg": "#FF0000"}},
    )
    apply(client, wb, add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    before = state(client, wb, s1)
    gone = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    assert "table_plain" not in gone["info"]
    got = {k: v[1] for k, v in snapshot(client, wb, s1)[1].items()}
    line = {"s": "thin", "c": "#8FAADC"}
    # Estilo medio 2, como lo dibuja la hoja: encabezados azules con letra blanca en negrita, bandas azul claro con
    # letra negra y líneas de un azul más claro (cada una una sola vez: abajo y a la derecha; arriba e izquierda en la orilla).
    assert got[(0, 0)] == {"b": True, "bg": "#4472C4", "fc": "#FFFFFF", "bt": line, "bb": line, "bl": line}
    assert got[(0, 2)] == {"b": True, "bg": "#4472C4", "fc": "#FFFFFF", "bt": line, "bb": line, "br": line}
    assert got[(1, 1)] == {"bg": "#DAE3F3", "fc": "#000000", "bb": line}
    # La fila sin banda no lleva relleno ni letra negra (en la hoja oscura queda la automática).
    assert got[(2, 1)] == {"bb": line}
    # Lo que la celda ya tenía va encima del estilo.
    assert got[(2, 0)] == {"i": True, "bg": "#FF0000", "bb": line, "bl": line}
    assert got[(3, 2)] == {"bg": "#DAE3F3", "fc": "#000000", "bb": line, "br": line}
    undo(client, wb, gone)
    assert state(client, wb, s1) == before

    # Sin estilo («Ninguno») no hay nada que conservar; las bandas siguen a las filas que se ven.
    apply(client, wb, update(s1, tid, style=None))
    plain = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    assert [op["type"] for op in plain["inverse"]] == ["table_restore"]
    undo(client, wb, plain)
    apply(
        client,
        wb,
        update(s1, tid, style="TableStyleLight1"),
        {"type": "hide", "sheet": s1, "axis": "row", "start": 1, "end": 1},
    )
    apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    got = {k: v[1] for k, v in snapshot(client, wb, s1)[1].items()}
    # Claro 1: la fila 3 es la primera que se ve, así que lleva la banda gris; las líneas negras se quedan negras.
    assert got[(2, 1)]["bg"] == "#D9D9D9" and got[(3, 1)].get("bg") is None
    assert got[(0, 1)] == {"b": True, "bt": {"s": "thin", "c": "#000000"}, "bb": {"s": "thin", "c": "#000000"}}


def test_a_huge_table_becomes_a_range_without_its_look(client, monkeypatch):
    from app.sheets import ops

    monkeypatch.setattr(ops, "MAX_STYLE_AREA", 6)
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    snap = snapshot(client, wb, s1)
    gone = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    assert gone["info"]["table_plain"] is True
    assert tables(client, wb, s1) == [] and snapshot(client, wb, s1) == snap


def test_table_restore_is_validated(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    good = {"id": "t1", "name": "T", "range": [0, 0, 2, 1], "columns": [{"name": "a"}, {"name": "b"}]}
    apply(client, wb, {"type": "table_restore", "sheet": s1, "tables": [good]})
    assert tables(client, wb, s1)[0]["style"] == "TableStyleMedium2"
    for bad in (
        good | {"columns": [{"name": "a"}, {"name": "A"}]},  # repetidos
        good | {"columns": [{"name": "a"}]},  # una columna de menos
        good | {"range": [0, 0, 0, 1]},  # sin filas de datos
        good | {"style": "Otro"},
        good | {"range": [0, 0, 2]},
    ):
        r = apply(client, wb, {"type": "table_restore", "sheet": s1, "tables": [bad]}, status=422)
        assert r["error"]["code"] == "request.invalid", bad


# ---- referencias a tablas en las fórmulas (Tabla1[Monto], [@Monto], SUBTOTALES) --------------------------------


def priced(client, wb, s1):
    """Ventas con una columna «Total» calculada en cada fila: =[@Cantidad]*[@Monto]."""
    apply(client, wb, sales(s1), put(s1, (0, 3, "Total")), add(s1, (0, 0, 3, 3)))
    apply(client, wb, put(s1, *[(r, 3, "=[@Cantidad]*[@Monto]") for r in (1, 2, 3)]))
    return tables(client, wb, s1)[0]["id"]


def name_put(name, formula):
    return {"type": "name_put", "name": name, "formula": formula}


def defined(client, wb):
    return {x["name"]: x["formula"] for x in client.get(f"/api/workbooks/{wb['id']}").json()["names"]}


def test_formulas_read_tables_and_follow_them_when_they_grow(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    tid = priced(client, wb, s1)
    apply(
        client,
        wb,
        put(
            s1,
            (0, 5, "=suma(tabla1[TOTAL])"),
            (0, 6, "=SUMA(Tabla1[[#Datos];[Cantidad]])"),
            (0, 7, "=FILAS(Tabla1)"),
            (0, 8, "=CONTARA(Tabla1[#Encabezados])"),
        ),
    )
    got = inputs(client, wb, s1, (0, 0, 9, 9))
    assert got[(0, 5)] == "=SUMA(Tabla1[Total])"  # con las mayúsculas de la tabla y de la columna
    assert got[(1, 3)] == "=[@Cantidad]*[@Monto]"
    vals = values(client, wb, s1, (0, 0, 9, 9))
    assert [vals[(r, 3)] for r in (1, 2, 3)] == [n(300), n(355), n(220)]
    assert [vals[(0, c)] for c in (5, 6, 7, 8)] == [n(875), n(13), n(3), n(4)]

    # Una fila nueva dentro de la tabla: las fórmulas que la nombran ya la cuentan.
    grown = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 2, "count": 1})
    assert tables(client, wb, s1)[0]["range"] == [0, 0, 4, 3]
    assert values(client, wb, s1, (0, 7, 0, 7)) == {(0, 7): n(4)}
    typed = apply(client, wb, put(s1, (2, 0, "Lija"), (2, 1, "4"), (2, 2, "25"), (2, 3, "=[@Cantidad]*[@Monto]")))
    vals = values(client, wb, s1, (0, 0, 9, 9))
    assert vals[(2, 3)] == n(100) and [vals[(0, c)] for c in (5, 6)] == [n(975), n(17)]

    # La fila de totales: SUBTOTALES de la columna, y las fórmulas de fuera siguen leyendo solo los datos.
    total = apply(client, wb, update(s1, tid, totals=True), put(s1, (1, 5, "=Tabla1[[#Totales];[Total]]")))
    assert inputs(client, wb, s1, (5, 3, 5, 3)) == {(5, 3): "=SUBTOTALES(109,Tabla1[Total])"}
    vals = values(client, wb, s1, (0, 0, 9, 9))
    assert vals[(5, 3)] == n(975) and vals[(0, 5)] == n(975) and vals[(1, 5)] == n(975)

    # Deshacer, de lo último a lo primero, deja todo como estaba.
    undo(client, wb, total)
    assert tables(client, wb, s1)[0]["range"] == [0, 0, 4, 3] and not tables(client, wb, s1)[0]["totals"]
    undo(client, wb, typed)
    undo(client, wb, grown)
    assert tables(client, wb, s1)[0]["range"] == [0, 0, 3, 3]
    assert values(client, wb, s1, (0, 5, 0, 8)) == {(0, 5): n(875), (0, 6): n(13), (0, 7): n(3), (0, 8): n(4)}


def test_renaming_a_table_or_a_column_rewrites_the_formulas_and_undo_restores_them(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)))
    tid = tables(client, wb, s1)[0]["id"]
    apply(
        client,
        wb,
        name_put("Montos", "=Tabla1[Monto]"),
        put(s1, (0, 5, "=SUMA(Tabla1[Monto])"), (1, 5, "=Tabla1[@Cantidad]*2"), (2, 5, "=SUMA(Montos)+SUMA(Tabla1)")),
    )
    before = (inputs(client, wb, s1, (0, 5, 3, 5)), defined(client, wb))
    vals = values(client, wb, s1, (0, 5, 3, 5))
    assert vals == {(0, 5): n(405.5), (1, 5): n(4), (2, 5): n(405.5 + 418.5)}

    renamed = apply(client, wb, update(s1, tid, name="Ventas"))
    assert inputs(client, wb, s1, (0, 5, 3, 5)) == {
        (0, 5): "=SUMA(Ventas[Monto])",
        (1, 5): "=Ventas[@Cantidad]*2",
        (2, 5): "=SUMA(Montos)+SUMA(Ventas)",
    }
    assert defined(client, wb)["Montos"] == "=Ventas[Monto]"
    assert values(client, wb, s1, (0, 5, 3, 5)) == vals
    undo(client, wb, renamed)
    assert (inputs(client, wb, s1, (0, 5, 3, 5)), defined(client, wb)) == before

    # Cambiar el encabezado cambia el nombre de la columna en las fórmulas que la nombran.
    header = apply(client, wb, put(s1, (0, 2, "Importe")))
    assert inputs(client, wb, s1, (0, 5, 0, 5)) == {(0, 5): "=SUMA(Tabla1[Importe])"}
    assert defined(client, wb)["Montos"] == "=Tabla1[Importe]"
    assert values(client, wb, s1, (0, 5, 3, 5)) == vals
    undo(client, wb, header)
    assert (inputs(client, wb, s1, (0, 5, 3, 5)), defined(client, wb)) == before
    # Un nombre de columna que necesita corchetes los lleva.
    apply(client, wb, put(s1, (0, 2, "Precio $")))
    assert inputs(client, wb, s1, (0, 5, 0, 5)) == {(0, 5): "=SUMA(Tabla1[[Precio $]])"}
    assert values(client, wb, s1, (0, 5, 0, 5)) == {(0, 5): n(405.5)}


def test_converting_to_a_range_writes_the_references_as_cells(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    tid = priced(client, wb, s1)
    apply(client, wb, name_put("Montos", "=Tabla1[Monto]"), put(s1, (0, 5, "=SUMA(Tabla1[Total])+SUMA(Tabla1)")))
    vals = values(client, wb, s1, (0, 0, 5, 5))
    before = (inputs(client, wb, s1, (0, 0, 5, 5)), defined(client, wb))
    gone = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    got = inputs(client, wb, s1, (0, 0, 5, 5))
    assert [got[(r, 3)] for r in (1, 2, 3)] == ["=$B2*$C2", "=$B3*$C3", "=$B4*$C4"]
    assert got[(0, 5)] == "=SUMA($D$2:$D$4)+SUMA($A$2:$D$4)"
    assert defined(client, wb)["Montos"] == "='Hoja 1'!$C$2:$C$4"
    assert values(client, wb, s1, (0, 0, 5, 5)) == vals
    undo(client, wb, gone)
    assert (inputs(client, wb, s1, (0, 0, 5, 5)), defined(client, wb)) == before


def test_copying_a_formula_out_of_its_table_names_the_table(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    priced(client, wb, s1)
    s2 = add_sheet(client, wb)

    def copy(dst, sheet=None):
        return {"type": "copy", "sheet": sheet or s1, "src_sheet": s1, "src": [1, 3, 1, 3], "dst": list(dst)}

    apply(client, wb, copy((1, 6, 1, 6)), copy((2, 0, 2, 0), s2), copy((8, 6, 8, 6)))
    # «Esta fila» depende solo de su fila: cambiar B3 recalcula D3 y la copia en la fila 3 de la otra hoja.
    deps = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=2&c=1").json()["dependents"]
    assert sorted((d["sheet"], d["r"], d["c"]) for d in deps) == sorted([(s1, 2, 3), (s2, 2, 0)])
    # Dentro de su tabla se queda como está; justo debajo ya no es de la tabla (no crece sola, a diferencia de Excel).
    apply(client, wb, put(s1, (3, 3, "")), copy((3, 3, 3, 3)), copy((4, 3, 4, 3)))
    assert inputs(client, wb, s1, (3, 3, 4, 3)) == {
        (3, 3): "=[@Cantidad]*[@Monto]",
        (4, 3): "=Tabla1[@Cantidad]*Tabla1[@Monto]",
    }
    assert values(client, wb, s1, (3, 3, 4, 3)) == {(3, 3): n(220), (4, 3): {"t": "e", "v": "#VALUE!"}}
    assert inputs(client, wb, s1, (1, 6, 8, 6)) == {
        (1, 6): "=Tabla1[@Cantidad]*Tabla1[@Monto]",
        (8, 6): "=Tabla1[@Cantidad]*Tabla1[@Monto]",
    }
    assert values(client, wb, s1, (1, 6, 8, 6)) == {(1, 6): n(300), (8, 6): {"t": "e", "v": "#VALUE!"}}
    assert inputs(client, wb, s2, (2, 0, 2, 0)) == {(2, 0): "=Tabla1[@Cantidad]*Tabla1[@Monto]"}
    assert values(client, wb, s2, (2, 0, 2, 0)) == {(2, 0): n(355)}  # la misma fila, en otra hoja


def test_duplicating_a_sheet_points_its_formulas_to_the_copied_tables(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), add(s1, (0, 0, 3, 2)), put(s1, (0, 5, "=SUMA(Tabla1[Monto])")))
    dup = apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    s2 = next(s["id"] for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] != s1)
    assert tables(client, wb, s2)[0]["name"] == "Tabla1_2"
    assert inputs(client, wb, s2, (0, 5, 0, 5)) == {(0, 5): "=SUMA(Tabla1_2[Monto])"}
    apply(client, wb, put(s2, (1, 2, "1000")))
    assert values(client, wb, s2, (0, 5, 0, 5)) == {(0, 5): n(1255.5)}
    assert values(client, wb, s1, (0, 5, 0, 5)) == {(0, 5): n(405.5)}
    undo(client, wb, dup)
    assert [s["id"] for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"]] == [s1]


def test_subtotals_leave_out_filtered_and_hidden_rows(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        sales(s1),
        put(s1, (5, 2, "=SUBTOTALES(9,C2:C4)"), (6, 2, "=SUBTOTALES(109,C2:C6)"), (7, 2, "=SUMA(C2:C4)")),
    )

    def totals():
        got = values(client, wb, s1, (5, 2, 7, 2))
        return [got[(r, 2)]["v"] for r in (5, 6, 7)]

    assert totals() == [405.5, 405.5, 405.5]  # el segundo no cuenta al primero
    apply(
        client,
        wb,
        {"type": "filter", "sheet": s1, "range": [0, 0, 3, 2]},
        {
            "type": "filter_column",
            "sheet": s1,
            "col": 0,
            "criteria": {"kind": "values", "items": ["Martillo", "Pinzas"]},
        },
    )
    assert totals() == [370, 370, 405.5]  # sin «Clavos», que oculta el filtro
    apply(client, wb, {"type": "filter", "sheet": s1, "range": None})
    hidden = apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 3, "end": 3})
    assert totals() == [405.5, 185.5, 405.5]  # 109 tampoco cuenta las filas ocultas a mano
    undo(client, wb, hidden)
    assert totals() == [405.5, 405.5, 405.5]


def test_rules_refuse_table_references_and_trace_lists_them(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    priced(client, wb, s1)
    dv = {
        "type": "validation",
        "sheet": s1,
        "ranges": [[1, 1, 3, 1]],
        "rule": {"kind": "custom", "f1": "=[@Cantidad]>0"},
    }
    assert apply(client, wb, dv, status=422)["error"]["code"] == "validation.structured_ref"
    cf = {
        "type": "cf_add",
        "sheet": s1,
        "ranges": [[1, 2, 3, 2]],
        "rule": {"type": "formula", "f1": "=Tabla1[@Monto]>100", "style": {"b": True}},
    }
    assert apply(client, wb, cf, status=422)["error"]["code"] == "cond_format.structured_ref"
    # Como en Excel, INDIRECTO sí puede leer la tabla desde una regla.
    cf["rule"]["f1"] = '=C2>PROMEDIO(INDIRECTO("Tabla1[Monto]"))'
    apply(client, wb, cf)

    apply(client, wb, name_put("Montos", "=Tabla1[Monto]"), put(s1, (0, 5, "=SUMA(Tabla1[Monto];Montos;Nada[X])")))
    got = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=0&c=5").json()["precedents"]
    assert [(p["label"], p["range"], p["sheet"] is not None) for p in got] == [
        ("Tabla1[Monto]", [1, 2, 3, 2], True),
        ("Nada[X]", None, False),
        ("Montos: Tabla1[Monto]", [1, 2, 3, 2], True),
    ]
    inside = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=2&c=3").json()["precedents"]
    assert [(p["label"], p["range"]) for p in inside] == [("[@Cantidad]", [2, 1, 2, 1]), ("[@Monto]", [2, 2, 2, 2])]
    assert client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=0&c=3").json()["precedents"] == []


def test_files_without_tables_write_table_references_as_cells(client):
    """ODS y XML de Excel 2003 no tienen tablas: sus referencias se escriben como celdas, con los mismos resultados (el
    XLSX sí guarda las tablas: ver test_spreadsheet_table_files.py)."""
    from tests.test_spreadsheet_files import export, upload

    client.register("ana@example.com")
    wb, s1 = new_book(client)
    priced(client, wb, s1)
    apply(client, wb, name_put("Montos", "=Tabla1[Monto]"), put(s1, (0, 5, "=SUMA(Tabla1[Total])")))
    for fmt in ("ods", "xml"):
        out = upload(client, f"Sin tablas.{fmt}", export(client, wb["id"], fmt).content)
        assert out["report"]["mismatch_count"] == 0, fmt
        sheet = client.get(f"/api/workbooks/{out['workbook']['id']}").json()["sheets"][0]
        assert sheet["tables"] == [], fmt
        got = inputs(client, out["workbook"], sheet["id"], (0, 0, 3, 5))
        assert (got[(1, 3)], got[(0, 5)]) == ("=$B2*$C2", "=SUM($D$2:$D$4)"), fmt
        assert values(client, out["workbook"], sheet["id"], (0, 5, 0, 5)) == values(client, wb, s1, (0, 5, 0, 5))
        assert defined(client, out["workbook"])["Montos"] == "='Hoja 1'!$C$2:$C$4", fmt
    # Lo que está guardado no cambia.
    assert inputs(client, wb, s1, (0, 5, 0, 5)) == {(0, 5): "=SUMA(Tabla1[Total])"}


def test_a_formula_written_before_its_table_exists_starts_working_with_it(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, sales(s1), put(s1, (0, 5, "=SUMA(Ventas[Monto])"), (1, 5, "=SUMA(Ventas)")))
    assert values(client, wb, s1, (0, 5, 1, 5)) == {
        (0, 5): {"t": "e", "v": "#REF!"},  # todavía no hay tabla con ese nombre
        (1, 5): {"t": "e", "v": "#NAME?"},
    }
    made = apply(client, wb, add(s1, (0, 0, 3, 2), name="Ventas"))
    assert values(client, wb, s1, (0, 5, 1, 5)) == {(0, 5): n(405.5), (1, 5): n(418.5)}
    undo(client, wb, made)
    assert values(client, wb, s1, (0, 5, 1, 5)) == {
        (0, 5): {"t": "e", "v": "#REF!"},
        (1, 5): {"t": "e", "v": "#NAME?"},
    }
