"""REQUIEM Spreadsheet — tablas (Insertar → Tabla, Inicio → Dar formato como tabla), como las de Excel: nombre único en
el libro, encabezados que son los nombres de las columnas, fila de totales, estilo y opciones, y una tabla que se mueve
con sus celdas. Deshacer deja todo exactamente como estaba."""

from tests.test_spreadsheet import apply, cells, new_book, put, snapshot
from tests.test_spreadsheet_formulas import add_sheet, inputs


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
    gone = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": tid})
    assert tables(client, wb, s1) == [] and snapshot(client, wb, s1) == snap
    undo(client, wb, gone)
    assert tables(client, wb, s1)[0]["id"] == tid
    missing = apply(client, wb, {"type": "table_delete", "sheet": s1, "id": "nada"}, status=404)
    assert missing["error"]["code"] == "sheet.table_not_found"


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
