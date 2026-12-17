"""REQUIEM Spreadsheet — fase 4: agrupar filas y columnas (el esquema de Excel).

Cada fila o columna tiene un nivel (0 a 7); un grupo es un tramo seguido de un nivel o más. Contraer oculta sus filas
y lo recuerda, así que al expandir uno más grande los de adentro siguen contraídos, como en Excel.
"""

import pytest

from app.sheets import outline as ol
from tests.test_ai_gateway import org_id
from tests.test_spreadsheet import apply, new_book


def meta(client, wb, sheet):
    return next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == sheet)


def grp(sheet, start, end, axis="row", ungroup=False):
    return {
        "type": "outline_ungroup" if ungroup else "outline_group",
        "sheet": sheet,
        "axis": axis,
        "start": start,
        "end": end,
    }


def toggle(sheet, index, level, collapse, axis="row"):
    return {
        "type": "outline_toggle",
        "sheet": sheet,
        "axis": axis,
        "index": index,
        "level": level,
        "collapse": collapse,
    }


# --------------------------------------------------------------------------- el modelo


def test_levels_groups_and_the_depth_limit():
    spans = ol.change([], 1, 6, 1)
    spans = ol.change(spans, 2, 3, 1)
    spans = ol.change(spans, 5, 5, 1)
    assert spans == [(1, 1, 1), (2, 3, 2), (4, 4, 1), (5, 5, 2), (6, 6, 1)]
    assert ol.groups(spans, 1) == [(1, 6)] and ol.groups(spans, 2) == [(2, 3), (5, 5)]
    assert [ol.level_at(spans, i) for i in range(8)] == [0, 1, 2, 2, 1, 2, 1, 0]
    assert ol.group_at(spans, 5, 2) == (5, 5) and ol.group_at(spans, 4, 2) is None
    # Desagrupar baja un nivel (y une los vecinos que quedan iguales).
    assert ol.change(spans, 2, 5, -1) == [(1, 3, 1), (5, 6, 1)]
    assert ol.change(ol.change(spans, 1, 6, -1), 1, 6, -1) == []
    deep: list[ol.Span] = []
    for _ in range(ol.MAX_LEVEL):
        deep = ol.change(deep, 0, 3, 1)
    with pytest.raises(ol.OutlineError) as e:
        ol.change(deep, 2, 2, 1)
    assert e.value.code == "sheet.outline_depth"


def test_collapse_expand_keeps_inner_groups_and_level_buttons():
    o = ol.Outline()
    ol.group(o, "row", 1, 8)
    ol.group(o, "row", 2, 4)
    ol.group(o, "row", 6, 7)
    # Contraer el de adentro y luego el de afuera; al expandir el de afuera, el de adentro sigue contraído.
    assert ol.toggle(o, "row", 3, 2, True).hide == [(2, 4)]
    assert ol.toggle(o, "row", 5, 1, True).hide == [(1, 8)]
    assert o.rows_closed == [(1, 1), (2, 2)]
    vis = ol.toggle(o, "row", 8, 1, False)
    assert vis.show == [(1, 8)] and vis.hide == [(2, 4)]
    assert o.rows_closed == [(2, 2)]
    # Botón «1»: solo el nivel 0; todos los grupos contraídos. Botón «3»: todo a la vista.
    vis = ol.show_level(o, "row", 1)
    assert vis.hide == [(1, 1), (2, 4), (5, 5), (6, 7), (8, 8)] and vis.show == []
    assert o.rows_closed == [(1, 1), (2, 2), (6, 2)]
    vis = ol.show_level(o, "row", 2)
    assert vis.show == [(1, 1), (5, 5), (8, 8)] and vis.hide == [(2, 4), (6, 7)]
    assert ol.show_level(o, "row", 3).show == [(1, 1), (2, 4), (5, 5), (6, 7), (8, 8)]
    assert o.rows_closed == []
    with pytest.raises(ol.OutlineError):
        ol.toggle(o, "row", 0, 1, True)


def test_ungroup_shows_what_a_collapsed_group_hid():
    o = ol.Outline()
    ol.group(o, "col", 2, 5)
    ol.toggle(o, "col", 2, 1, True)
    vis = ol.ungroup(o, "col", 2, 3)
    assert vis.show == [(2, 3)] and o.cols == [(4, 5, 1)]
    with pytest.raises(ol.OutlineError) as e:
        ol.ungroup(o, "col", 10, 12)
    assert e.value.code == "sheet.outline_none"


def test_inserting_inside_a_group_makes_it_bigger_like_excel():
    raw = ol.dump(ol.load({"rows": [[2, 4, 1], [5, 6, 2]], "rows_closed": [[5, 2]], "below": False}))
    assert ol.shift(raw, "row", 3, 2, True) == {"rows": [[2, 6, 1], [7, 8, 2]], "rows_closed": [[7, 2]], "below": False}
    assert ol.shift(raw, "row", 2, 1, True)["rows"] == [[3, 5, 1], [6, 7, 2]]  # justo en el inicio: se corre
    assert ol.shift(raw, "row", 4, 2, False) == {
        "rows": [[2, 3, 1], [4, 4, 2]],
        "rows_closed": [[4, 2]],
        "below": False,
    }
    assert ol.shift(raw, "row", 0, 10, False) == {"below": False}
    assert ol.shift(raw, "col", 0, 3, True) == raw


# --------------------------------------------------------------------------- en el libro


def test_group_collapse_levels_ungroup_clear_and_undo(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, grp(s1, 6, 1), grp(s1, 2, 3))
    m = meta(client, wb, s1)
    assert m["outline"] == {"rows": [[1, 1, 1], [2, 3, 2], [4, 6, 1]]}
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "outline"

    apply(client, wb, toggle(s1, 2, 2, True))
    res = apply(client, wb, toggle(s1, 5, 1, True))
    m = meta(client, wb, s1)
    assert m["hidden_rows"] == [[1, 6]] and m["outline"]["rows_closed"] == [[1, 1], [2, 2]]
    apply(client, wb, *res["inverse"], kind="undo")
    assert meta(client, wb, s1)["hidden_rows"] == [[2, 3]]
    apply(client, wb, toggle(s1, 1, 1, True), toggle(s1, 1, 1, False))
    assert meta(client, wb, s1)["hidden_rows"] == [[2, 3]]  # el grupo de adentro sigue contraído

    # Botones de nivel.
    apply(client, wb, {"type": "outline_show", "sheet": s1, "axis": "row", "level": 1})
    assert meta(client, wb, s1)["hidden_rows"] == [[1, 6]]
    apply(client, wb, {"type": "outline_show", "sheet": s1, "axis": "row", "level": 3})
    assert meta(client, wb, s1)["hidden_rows"] == []

    # Columnas, la configuración de los resúmenes y Borrar esquema (lo oculto sigue oculto, como Excel).
    apply(client, wb, grp(s1, 1, 2, axis="col"), toggle(s1, 1, 1, True, axis="col"))
    apply(client, wb, {"type": "outline_settings", "sheet": s1, "below": False, "right": True})
    m = meta(client, wb, s1)
    assert m["hidden_cols"] == [[1, 2]] and m["outline"]["below"] is False and m["outline"]["cols"] == [[1, 2, 1]]
    res = apply(client, wb, {"type": "outline_clear", "sheet": s1})
    m = meta(client, wb, s1)
    assert m["outline"] == {"below": False} and m["hidden_cols"] == [[1, 2]]
    apply(client, wb, *res["inverse"], kind="undo")
    assert meta(client, wb, s1)["outline"]["rows"] == [[1, 1, 1], [2, 3, 2], [4, 6, 1]]

    # Desagrupar el de adentro (y lo que ocultaba se ve); sin grupos o más de 7 niveles, error claro.
    apply(client, wb, toggle(s1, 2, 2, True), grp(s1, 2, 3, ungroup=True))
    m = meta(client, wb, s1)
    assert m["outline"]["rows"] == [[1, 6, 1]] and m["hidden_rows"] == []
    r = apply(client, wb, grp(s1, 20, 22, ungroup=True), status=422)
    assert r["error"]["code"] == "sheet.outline_none"
    r = apply(client, wb, *[grp(s1, 30, 31) for _ in range(8)], status=422)
    assert r["error"]["code"] == "sheet.outline_depth"
    r = apply(client, wb, toggle(s1, 40, 1, True), status=422)
    assert r["error"]["code"] == "sheet.outline_group"
    r = apply(client, wb, grp(s1, 5000, 5001), status=422)
    assert r["error"]["code"] == "sheet.invalid_position"


def test_rows_inserted_inside_a_group_join_it_and_a_copy_keeps_the_outline(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, grp(s1, 2, 4), grp(s1, 1, 2, axis="col"))
    apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 3, "count": 2})
    assert meta(client, wb, s1)["outline"]["rows"] == [[2, 6, 1]]
    res = apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 0, "count": 2})
    assert meta(client, wb, s1)["outline"]["cols"] == [[0, 0, 1]]
    apply(client, wb, *res["inverse"], kind="undo")
    assert meta(client, wb, s1)["outline"]["cols"] == [[1, 2, 1]]
    apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    copy = client.get(f"/api/workbooks/{wb['id']}").json()["sheets"][1]
    assert copy["outline"] == {"rows": [[2, 6, 1]], "cols": [[1, 2, 1]]}


def test_the_viewer_cannot_group(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    r = viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [grp(s1, 1, 2)]})
    assert r.status_code == 403
    assert meta(client, wb, s1)["outline"] == {}
