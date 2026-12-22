"""Ir a especial (las celdas que cumplen lo elegido, como áreas), borrar varias áreas a la vez y Ctrl+Enter."""

from app.sheets import special
from app.sheets.refs import Rect
from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_cond_format import add as cf_add
from tests.test_spreadsheet_validation import rule as dv_rule


def go(client, wb, sheet, kind, active=(0, 0), ranges=None, status=200, **extra):
    body = {"kind": kind, "active": list(active), **extra}
    if ranges is not None:
        body["ranges"] = [list(x) for x in ranges]
    r = client.send("POST", f"/api/workbooks/{wb['id']}/sheets/{sheet}/special", json=body)
    assert r.status_code == status, r.text
    return r.json()


def areas(client, wb, sheet, kind, **kw):
    return [tuple(x) for x in go(client, wb, sheet, kind, **kw)["areas"]]


def test_joining_cells_into_areas():
    assert special.runs_of([0, 1, 2, 5, 7, 8]) == [(0, 2), (5, 5), (7, 8)]
    assert special.cells_to_areas([(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (3, 1)]) == [
        Rect(0, 0, 1, 1),
        Rect(2, 0, 2, 0),
        Rect(3, 1, 3, 1),
    ]
    # Rectángulos que se enciman: áreas que no se enciman y cubren lo mismo.
    out = special.union([Rect(0, 0, 3, 3), Rect(2, 2, 5, 5), Rect(10, 0, 10, 0)])
    covered = {rc for x in out for rc in x.cells()}
    assert covered == {rc for x in (Rect(0, 0, 3, 3), Rect(2, 2, 5, 5), Rect(10, 0, 10, 0)) for rc in x.cells()}
    assert sum(x.area for x in out) == len(covered)
    assert special.union([]) == []
    assert special.intersect([Rect(0, 0, 9, 9)], [Rect(5, 5, 20, 20)]) == [Rect(5, 5, 9, 9)]


def test_blanks_constants_and_formulas_by_type(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(
        client,
        wb,
        put(s, (0, 0, "Nombre"), (0, 1, "10"), (0, 2, "VERDADERO"), (1, 0, "Ana"), (2, 1, "=B1*2")),
        put(s, (2, 2, "=1/0"), (3, 0, '="x"'), (3, 2, "=B1>5")),
    )
    # Con una sola celda elegida busca en el rango usado (A1:C4).
    assert areas(client, wb, s, "blanks") == [(1, 1, 1, 2), (2, 0, 2, 0), (3, 1, 3, 1)]
    assert areas(client, wb, s, "constants") == [(0, 0, 0, 2), (1, 0, 1, 0)]
    assert areas(client, wb, s, "constants", types=["n"]) == [(0, 1, 0, 1)]
    assert areas(client, wb, s, "constants", types=["s", "b"]) == [(0, 0, 1, 0), (0, 2, 0, 2)]
    assert areas(client, wb, s, "formulas") == [(2, 1, 2, 2), (3, 0, 3, 0), (3, 2, 3, 2)]
    assert areas(client, wb, s, "formulas", types=["e"]) == [(2, 2, 2, 2)]
    assert areas(client, wb, s, "formulas", types=["s", "b"]) == [(3, 0, 3, 0), (3, 2, 3, 2)]
    # Con un rango elegido, solo dentro de él (también con varias áreas).
    assert areas(client, wb, s, "blanks", ranges=[(0, 0, 5, 1)]) == [
        (1, 1, 1, 1),
        (2, 0, 2, 0),
        (3, 1, 3, 1),
        (4, 0, 5, 1),
    ]
    assert areas(client, wb, s, "formulas", ranges=[(0, 0, 3, 0), (2, 2, 2, 2)]) == [(2, 2, 2, 2), (3, 0, 3, 0)]
    assert go(client, wb, s, "blanks")["cells"] == 4
    # Hoja vacía: nada.
    wb2, s2 = new_book(client, "Vacío")
    assert areas(client, wb2, s2, "blanks") == [] and areas(client, wb2, s2, "last_cell") == []


def test_region_last_cell_and_visible_cells(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(
        client,
        wb,
        put(s, (1, 1, "a"), (1, 2, "b"), (2, 1, "1"), (3, 2, "2"), (9, 5, "lejos")),
        {"type": "hide", "sheet": s, "axis": "row", "start": 2, "end": 2},
        {"type": "hide", "sheet": s, "axis": "col", "start": 4, "end": 4},
    )
    assert areas(client, wb, s, "region", active=(2, 1)) == [(1, 1, 3, 2)]
    assert areas(client, wb, s, "last_cell", active=(0, 0)) == [(9, 5, 9, 5)]
    # Solo celdas visibles: lo elegido sin la fila 3 ni la columna E.
    assert areas(client, wb, s, "visible", ranges=[(0, 0, 4, 5)]) == [
        (0, 0, 1, 3),
        (0, 5, 1, 5),
        (3, 0, 4, 3),
        (3, 5, 4, 5),
    ]
    # También sin las filas que oculta un filtro.
    apply(
        client,
        wb,
        {"type": "unhide", "sheet": s, "axis": "row", "start": 1, "end": 3},
        {"type": "filter", "sheet": s, "range": [1, 1, 3, 2]},
        {
            "type": "filter_column",
            "sheet": s,
            "col": 1,
            "criteria": {"kind": "values", "items": ["a"], "blanks": True},
        },
    )
    assert areas(client, wb, s, "visible", ranges=[(1, 1, 3, 2)]) == [(1, 1, 1, 2), (3, 1, 3, 2)]


def test_row_and_column_differences(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(
        client,
        wb,
        put(s, (0, 0, "1"), (0, 1, "1"), (0, 2, "2")),
        put(s, (1, 0, "hola"), (1, 1, "HOLA"), (1, 2, "adiós")),
        # Fórmulas: se comparan movidas como al copiarlas (=C1*2 en C es la misma que =A1*2 en A).
        put(s, (2, 0, "=A1*2"), (2, 1, "=B1*5"), (2, 2, "=C1*2")),
    )
    # Cada fila contra la celda de la columna activa (A): =C1*2 es igual a =A1*2; =B1*5 no.
    assert areas(client, wb, s, "row_diff", active=(0, 0), ranges=[(0, 0, 2, 2)]) == [(0, 2, 1, 2), (2, 1, 2, 1)]
    # Con la columna B activa (los textos, sin distinguir mayúsculas: «hola» = «HOLA»).
    assert areas(client, wb, s, "row_diff", active=(0, 1), ranges=[(0, 0, 2, 2)]) == [(0, 2, 2, 2), (2, 0, 2, 0)]
    # Cada columna contra la celda de la fila activa (1).
    assert areas(client, wb, s, "col_diff", active=(0, 0), ranges=[(0, 0, 2, 2)]) == [(1, 0, 2, 2)]
    # Con una sola celda, en la región actual.
    assert areas(client, wb, s, "row_diff", active=(0, 0)) == [(0, 2, 1, 2), (2, 1, 2, 1)]


def test_precedents_and_dependents_direct_and_all_levels(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(
        client,
        wb,
        put(s, (0, 0, "1"), (1, 0, "2"), (0, 1, "=A1+A2"), (0, 2, "=B1*2"), (0, 3, "=C1+10"), (5, 5, "=SUMA(A1:A2)")),
    )
    other = apply(client, wb, {"type": "sheet_add"})["new_sheet"]
    apply(client, wb, put(other, (0, 0, "='Hoja 1'!D1")))
    assert areas(client, wb, s, "precedents", active=(0, 3)) == [(0, 2, 0, 2)]
    assert areas(client, wb, s, "precedents", active=(0, 3), levels="all") == [(0, 0, 0, 2), (1, 0, 1, 0)]
    assert areas(client, wb, s, "dependents", active=(0, 0)) == [(0, 1, 0, 1), (5, 5, 5, 5)]
    # Todos los niveles, solo en la misma hoja (la de «Otra» no cuenta, como en Excel).
    assert areas(client, wb, s, "dependents", active=(0, 0), levels="all") == [(0, 1, 0, 3), (5, 5, 5, 5)]
    assert areas(client, wb, s, "dependents", active=(9, 9)) == []
    # Varias celdas elegidas: los precedentes de todas sus fórmulas.
    assert areas(client, wb, s, "precedents", ranges=[(0, 2, 0, 3)]) == [(0, 1, 0, 2)]


def test_cells_with_conditional_formats_or_validation(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    red = {"type": "cell", "op": "gt", "f1": "5", "style": {"bg": "#FF0000"}}
    apply(
        client,
        wb,
        {**cf_add(s, [(0, 0, 4, 0)]), "rule": red},
        {**cf_add(s, [(0, 3, 1, 4)]), "rule": red},
        dv_rule(s, [(10, 1, 12, 1)], kind="whole", op="between", f1="1", f2="9"),
    )
    assert areas(client, wb, s, "cond_formats") == [(0, 0, 4, 0), (0, 3, 1, 4)]
    assert areas(client, wb, s, "cond_formats", active=(0, 4), same=True) == [(0, 3, 1, 4)]
    assert areas(client, wb, s, "cond_formats", active=(7, 7), same=True) == []
    assert areas(client, wb, s, "cond_formats", ranges=[(3, 0, 9, 9)]) == [(3, 0, 4, 0)]
    assert areas(client, wb, s, "validation") == [(10, 1, 12, 1)]
    assert areas(client, wb, s, "validation", active=(11, 1), same=True) == [(10, 1, 12, 1)]


def test_too_many_areas_is_refused_and_input_is_checked(client, monkeypatch):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(client, wb, put(s, *((r, 0 if r % 2 else 1, "x") for r in range(12))))
    monkeypatch.setattr(special, "MAX_AREAS", 5)
    r = client.send("POST", f"/api/workbooks/{wb['id']}/sheets/{s}/special", json={"kind": "blanks", "active": [0, 0]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "sheet.special_too_large"
    monkeypatch.undo()
    go(client, wb, s, "nada", status=422)
    go(client, wb, s, "blanks", ranges=[(0, 0, 1)], status=422)
    go(client, wb, s, "blanks", active=(-1, 0), status=422)
    other, _ = new_book(client, "Otro")
    r = client.send(
        "POST", f"/api/workbooks/{other['id']}/sheets/{s}/special", json={"kind": "blanks", "active": [0, 0]}
    )
    assert r.status_code == 404


def test_another_organization_cannot_look(client, make_client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    stranger = make_client()
    stranger.register("otro@example.com", org="Otra")
    r = stranger.send(
        "POST", f"/api/workbooks/{wb['id']}/sheets/{s}/special", json={"kind": "blanks", "active": [0, 0]}
    )
    assert r.status_code == 404


def test_clearing_several_areas_with_one_undo(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(client, wb, put(s, (0, 0, "1"), (0, 1, "2"), (5, 5, "3"), (6, 6, "4")))
    res = apply(client, wb, {"type": "clear", "sheet": s, "ranges": [[0, 0, 0, 0], [5, 5, 6, 6]], "what": "contents"})
    assert set(cells(client, wb, s)) == {(0, 1)}
    apply(client, wb, *res["inverse"], kind="undo")
    assert {k: v["i"] for k, v in cells(client, wb, s).items()} == {(0, 0): "1", (0, 1): "2", (5, 5): "3", (6, 6): "4"}
    # Uno de los dos, no ambos ni ninguno.
    apply(client, wb, {"type": "clear", "sheet": s, "range": [0, 0, 0, 0], "ranges": [[1, 1, 1, 1]]}, status=422)
    apply(client, wb, {"type": "clear", "sheet": s}, status=422)


def test_formatting_many_areas_at_once_with_one_undo(client):
    """Una selección de «Ir a especial» puede tener cientos de áreas: el formato y los estilos de celda las cambian
    todas en una sola operación (el total de celdas sigue limitado)."""
    client.register("ana@example.com")
    wb, s = new_book(client)
    spots = [[r, c, r, c] for r in range(0, 30, 2) for c in range(0, 6, 2)]  # 45 celdas separadas
    res = apply(client, wb, {"type": "style", "sheet": s, "ranges": spots, "patch": {"b": True}})
    got = cells(client, wb, s)
    assert {k for k, v in got.items() if (v.get("s") or {}).get("b")} == {(r, c) for r, c, _, _ in spots}
    apply(client, wb, *res["inverse"], kind="undo")
    assert not any((v.get("s") or {}).get("b") for v in cells(client, wb, s).values())
    apply(client, wb, {"type": "cell_style", "sheet": s, "ranges": spots, "name": "Good"})
    assert all((cells(client, wb, s)[(r, c)].get("s") or {}).get("cn") == "Good" for r, c, _, _ in spots)
    too_many = [[r, 0, r, 0] for r in range(0, 2 * (special.MAX_AREAS + 1), 2)]
    apply(client, wb, {"type": "style", "sheet": s, "ranges": too_many, "patch": {"b": True}}, status=422)


def test_ctrl_enter_fills_every_chosen_cell(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(
        client,
        wb,
        put(s, (0, 0, "10"), (1, 0, "20"), (2, 0, "30")),
        {"type": "merge", "sheet": s, "range": [4, 1, 5, 2]},
    )
    # La fórmula queda tal cual en la celda activa (B1) y en las demás se mueve como al copiarla.
    res = apply(
        client,
        wb,
        {
            "type": "enter_all",
            "sheet": s,
            "ranges": [[0, 1, 1, 1], [2, 1, 2, 1], [4, 1, 5, 2]],
            "at": [0, 1],
            "input": "=a1*2",
        },
    )
    got = cells(client, wb, s)
    assert {k: got[k]["i"] for k in [(0, 1), (1, 1), (2, 1), (4, 1)]} == {
        (0, 1): "=A1*2",
        (1, 1): "=A2*2",
        (2, 1): "=A3*2",
        (4, 1): "=A5*2",
    }
    assert got[(0, 1)]["v"] == {"t": "n", "v": 20} and got[(2, 1)]["v"] == {"t": "n", "v": 60}
    # Las celdas tapadas por la combinación no cambian.
    assert (5, 1) not in got and (4, 2) not in got and (5, 2) not in got
    apply(client, wb, *res["inverse"], kind="undo")
    assert set(cells(client, wb, s)) == {(0, 0), (1, 0), (2, 0)}
    # Un texto va igual a todas.
    apply(client, wb, {"type": "enter_all", "sheet": s, "ranges": [[0, 3, 2, 3]], "at": [0, 3], "input": "sí"})
    assert [cells(client, wb, s)[(r, 3)]["i"] for r in range(3)] == ["sí", "sí", "sí"]


def test_ctrl_enter_skips_filtered_rows_and_respects_the_batch_limit(client, monkeypatch):
    client.register("ana@example.com")
    from app.sheets import ops as sheet_ops

    wb, s = new_book(client)
    apply(
        client,
        wb,
        put(s, (0, 0, "Zona"), (1, 0, "Norte"), (2, 0, "Sur"), (3, 0, "Norte")),
        {"type": "filter", "sheet": s, "range": [0, 0, 3, 1]},
        {
            "type": "filter_column",
            "sheet": s,
            "col": 0,
            "criteria": {"kind": "values", "items": ["Norte"], "blanks": False},
        },
    )
    apply(client, wb, {"type": "enter_all", "sheet": s, "ranges": [[1, 1, 3, 1]], "at": [1, 1], "input": "ok"})
    got = cells(client, wb, s)
    assert got[(1, 1)]["i"] == "ok" and got[(3, 1)]["i"] == "ok" and (2, 1) not in got
    monkeypatch.setattr(sheet_ops, "MAX_BATCH_CELLS", 10)
    r = client.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [{"type": "enter_all", "sheet": s, "ranges": [[0, 5, 10, 5]], "at": [0, 5], "input": "x"}]},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "sheet.batch_too_large"
