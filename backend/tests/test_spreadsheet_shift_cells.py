"""REQUIEM Spreadsheet — Insertar y Eliminar celdas desplazando las demás (Inicio → Insertar/Eliminar → celdas), como
Excel: solo se mueven las celdas de las columnas (o filas) elegidas, y las fórmulas, los nombres, las combinaciones, el
filtro y las reglas las siguen. Deshacer deja todo exactamente como estaba."""

from tests.test_spreadsheet import apply, cells, new_book, put, snapshot
from tests.test_spreadsheet_formulas import add_sheet, inputs, n, values


def book_names(client, wb):
    return client.get(f"/api/workbooks/{wb['id']}").json()["names"]


def sheet_meta(client, wb, sheet):
    return next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == sheet)


def shift(sheet, kind, rng, direction):
    return {"type": f"{kind}_cells", "sheet": sheet, "range": list(rng), "shift": direction}


def everything(client, wb, *sheets):
    """Lo que debe quedar igual al deshacer: celdas, estructura, reglas y nombres de cada hoja."""
    out = []
    for s in sheets:
        meta = sheet_meta(client, wb, s)
        rules = {k: meta[k] for k in ("validations", "cond_formats", "auto_filter", "page_setup")}
        out.append((snapshot(client, wb, s), rules))
    return out, book_names(client, wb)


def grid(sheet):
    """Datos de A1:D6 con el número fila*10+columna, y fórmulas que leen dentro y fuera de las celdas que se mueven."""
    return put(
        sheet,
        *[(r, c, str(r * 10 + c)) for r in range(6) for c in range(4)],
        (0, 5, "=B5"),
        (1, 5, "=SUMA(B1:C6)"),
        (2, 5, "=SUMA(A1:D6)"),
        (3, 5, "=A5"),
        (4, 5, "=B1"),
        (5, 5, "=SUMA(B2:B3)"),
        (6, 1, "=SUMA(B1:B6)"),  # una fórmula que también se mueve
    )


def test_insert_cells_shifting_down_moves_only_those_columns_and_undoes_exactly(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(
        client,
        wb,
        grid(s1),
        put(s2, (0, 0, "='Hoja 1'!C4"), (0, 1, "='Hoja 1'!D4"), (0, 2, "=SUMA('Hoja 1'!B2:C6)")),
        {"type": "name_put", "name": "Tramo", "formula": "='Hoja 1'!$B$2:$C$6"},
    )
    before = everything(client, wb, s1, s2)

    # Insertar B2:C3 desplazando hacia abajo: B y C bajan dos filas desde la fila 2; A y D no se mueven.
    out = apply(client, wb, shift(s1, "insert", (1, 1, 2, 2), "down"))
    got = inputs(client, wb, s1)
    assert got[(0, 1)] == "1" and (1, 1) not in got and (2, 2) not in got and got[(3, 1)] == "11"
    assert got[(7, 2)] == "52" and got[(1, 0)] == "10" and got[(1, 3)] == "13" and got[(5, 3)] == "53"
    assert [got[(r, 5)] for r in range(6)] == ["=B7", "=SUMA(B1:C8)", "=SUMA(A1:D6)", "=A5", "=B1", "=SUMA(B4:B5)"]
    assert got[(8, 1)] == "=SUMA(B1:B8)" and got[(6, 1)] == "41"
    assert values(client, wb, s1)[(0, 5)] == n(41) and values(client, wb, s1)[(8, 1)] == n(1 + 11 + 21 + 31 + 41 + 51)
    assert inputs(client, wb, s2) == {(0, 0): "='Hoja 1'!C6", (0, 1): "='Hoja 1'!D4", (0, 2): "=SUMA('Hoja 1'!B4:C8)"}
    assert values(client, wb, s2)[(0, 0)] == n(32)
    assert book_names(client, wb)[0]["formula"] == "='Hoja 1'!$B$4:$C$8"
    meta = sheet_meta(client, wb, s1)
    assert meta["row_count"] == 1000 and meta["row_heights"] == {} and out["refetch"] == [s1]
    assert out["inverse"][0] == shift(s1, "delete", (1, 1, 2, 2), "up")
    apply(client, wb, *out["inverse"], kind="undo")
    assert everything(client, wb, s1, s2) == before

    # Eliminar B2:C3 desplazando hacia arriba: lo que solo leía esas celdas queda #REF! y los rangos se encogen.
    out = apply(client, wb, shift(s1, "delete", (1, 1, 2, 2), "up"))
    got = inputs(client, wb, s1)
    assert got[(1, 1)] == "31" and got[(3, 2)] == "52" and (4, 2) not in got and got[(1, 0)] == "10"
    assert [got[(r, 5)] for r in range(6)] == ["=B3", "=SUMA(B1:C4)", "=SUMA(A1:D6)", "=A5", "=B1", "=SUMA(#REF!)"]
    assert got[(4, 1)] == "=SUMA(B1:B4)"
    assert values(client, wb, s1)[(5, 5)] == {"t": "e", "v": "#REF!"}
    assert inputs(client, wb, s2) == {(0, 0): "='Hoja 1'!C2", (0, 1): "='Hoja 1'!D4", (0, 2): "=SUMA('Hoja 1'!B2:C4)"}
    assert book_names(client, wb)[0]["formula"] == "='Hoja 1'!$B$2:$C$4"
    apply(client, wb, *out["inverse"], kind="undo")
    assert everything(client, wb, s1, s2) == before  # incluso lo que había quedado en #REF!


def test_insert_and_delete_cells_shifting_right_and_left(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(
            s1,
            *[(r, c, str(r * 10 + c)) for r in range(4) for c in range(4)],
            (6, 0, "=C2"),
            (6, 1, "=C1"),
            (6, 2, "=SUMA(B2:D3)"),
            (6, 3, "=SUMA(B1:D3)"),
        ),
    )
    before = everything(client, wb, s1)
    out = apply(client, wb, shift(s1, "insert", (1, 1, 2, 1), "right"))
    got = inputs(client, wb, s1)
    assert got[(1, 0)] == "10" and (1, 1) not in got and got[(1, 2)] == "11" and got[(2, 4)] == "23"
    assert got[(0, 1)] == "1" and got[(3, 1)] == "31"  # las filas 1 y 4 no se mueven
    assert [got[(6, c)] for c in range(4)] == ["=D2", "=C1", "=SUMA(C2:E3)", "=SUMA(B1:D3)"]
    assert sheet_meta(client, wb, s1)["col_count"] == 26
    apply(client, wb, *out["inverse"], kind="undo")
    assert everything(client, wb, s1) == before

    out = apply(client, wb, shift(s1, "delete", (1, 1, 2, 1), "left"))
    got = inputs(client, wb, s1)
    assert got[(1, 1)] == "12" and got[(2, 2)] == "23" and (1, 3) not in got and got[(0, 1)] == "1"
    assert [got[(6, c)] for c in range(4)] == ["=B2", "=C1", "=SUMA(B2:C3)", "=SUMA(B1:D3)"]
    apply(client, wb, *out["inverse"], kind="undo")
    assert everything(client, wb, s1) == before


def test_merges_rules_and_filter_follow_the_cells_or_block_a_split(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(s1, *[(r, c, str(r * 10 + c)) for r in range(10) for c in range(6)]),
        {"type": "merge", "sheet": s1, "range": [4, 1, 4, 2]},  # B5:C5, dentro de las columnas que bajan
        {"type": "merge", "sheet": s1, "range": [0, 0, 0, 1]},  # A1:B1, a medias pero arriba: no se mueve
        {
            "type": "validation",
            "sheet": s1,
            "ranges": [[0, 0, 5, 3]],
            "rule": {"kind": "decimal", "op": "gt", "f1": "0"},
        },
        {
            "type": "cf_add",
            "sheet": s1,
            "ranges": [[1, 1, 3, 1]],
            "rule": {"type": "formula", "f1": "=B2>C2", "style": {"b": True}},
        },
        {"type": "filter", "sheet": s1, "range": [0, 1, 9, 2]},  # B1:C10
    )
    before = everything(client, wb, s1)
    out = apply(client, wb, shift(s1, "insert", (1, 1, 2, 2), "down"))
    meta = sheet_meta(client, wb, s1)
    assert meta["merges"] == [[6, 1, 6, 2], [0, 0, 0, 1]]
    # La regla de A1:D6 crece donde se insertó (B y C) y sigue igual en A y D.
    assert meta["validations"][0]["ranges"] == [[0, 0, 5, 0], [0, 1, 7, 2], [0, 3, 5, 3]]
    cf = meta["cond_formats"][0]
    assert cf["ranges"] == [[3, 1, 5, 1]] and cf["f1"] == "=B4>C4"
    assert meta["auto_filter"]["range"] == [0, 1, 11, 2]
    apply(client, wb, *out["inverse"], kind="undo")
    assert everything(client, wb, s1) == before

    # Partir una combinación o el rango del filtro no se permite (como Excel); no cambia nada.
    split = apply(client, wb, shift(s1, "insert", (1, 2, 1, 3), "down"), status=422)
    assert split["error"]["code"] == "sheet.merge_split"
    apply(client, wb, {"type": "unmerge", "sheet": s1, "range": [4, 1, 4, 2]})
    split = apply(client, wb, shift(s1, "delete", (1, 2, 1, 3), "up"), status=422)
    assert split["error"]["code"] == "sheet.filter_split"
    assert inputs(client, wb, s1)[(1, 2)] == "12"
    # Lejos del filtro y de las combinaciones, sí.
    out = apply(client, wb, shift(s1, "delete", (1, 4, 1, 5), "up"))
    assert inputs(client, wb, s1)[(1, 4)] == "24" and sheet_meta(client, wb, s1)["auto_filter"]["range"] == [0, 1, 9, 2]


def test_the_sheet_grows_just_enough_and_bad_requests_change_nothing(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (999, 1, "último"), (0, 0, "=B1000")))
    before = everything(client, wb, s1)
    out = apply(client, wb, shift(s1, "insert", (0, 1, 0, 1), "down"))
    assert sheet_meta(client, wb, s1)["row_count"] == 1001
    assert cells(client, wb, s1, (995, 0, 1000, 2))[(1000, 1)]["i"] == "último"
    assert inputs(client, wb, s1, (0, 0, 0, 0))[(0, 0)] == "=B1001"
    apply(client, wb, *out["inverse"], kind="undo")
    assert everything(client, wb, s1) == before

    bad = apply(client, wb, shift(s1, "insert", (0, 0, 0, 0), "up"), status=422)
    assert bad["error"]["code"] == "request.invalid"
    far = apply(client, wb, shift(s1, "delete", (5000, 0, 5000, 0), "up"), status=422)
    assert far["error"]["code"] == "sheet.invalid_position"
    # Es un cambio de estructura: si el libro cambió mientras tanto, no se aplica sobre celdas que ya se movieron.
    rev = client.get(f"/api/workbooks/{wb['id']}").json()["revision"]
    apply(client, wb, put(s1, (3, 3, "x")))
    stale = apply(client, wb, shift(s1, "insert", (0, 0, 0, 0), "down"), base=rev, status=409)
    assert stale["error"]["code"] == "workbook.conflict"
    assert (
        inputs(client, wb, s1, (0, 0, 0, 0)) == {(0, 0): "=B1000"} and sheet_meta(client, wb, s1)["row_count"] == 1000
    )
