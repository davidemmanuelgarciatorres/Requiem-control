"""Vistas personalizadas (Vista → Vistas personalizadas): guardar cómo se ve el libro con un nombre y volver a eso."""

from app.sheets import views as vw
from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_drawings import undo
from tests.test_spreadsheet_filter import col, on, values


def add(sheet, name, cells=(), **kw):
    return {
        "type": "view_add", "name": name, "sheet": sheet, "zoom": kw.pop("zoom", 1), "gridlines": kw.pop("gridlines", True),
        "headings": True, "formulas": False, "cells": list(cells), **kw,
    }  # fmt: skip


def at(sheet, active, sel=None, top=(0, 0)):
    return {"sheet": sheet, "active": list(active), "sel": list(sel or (*active, *active)), "top": list(top)}


def book(client, wb):
    return client.get(f"/api/workbooks/{wb['id']}").json()


def sheet_of(res, sheet):
    return next(s for s in res["sheets"] if s["id"] == sheet)


def test_views_module():
    items = vw.load([
        {"name": "Ventas", "sheet": "a"},
        {"name": " ventas ", "sheet": "b"},  # repetida (sin distinguir mayúsculas): se omite
        {"name": "", "sheet": "a"},
        {"name": "Mal", "sheet": "a", "zoom": 9},
        {"name": "Resumen", "sheet": "a", "sheets": [{"sheet": "a", "sel": [5, 4, 1, 2]}]},
    ])  # fmt: skip
    assert [v.name for v in items] == ["Ventas", "Resumen"]
    assert items[1].sheets[0].sel == [1, 2, 5, 4]
    assert vw.find(items, "RESUMEN") == 1 and vw.find(items, "Otra") is None
    assert vw.clip_spans([[2, 4], [8, 20], [30, 31], [5]], 10) == [[2, 4], [8, 9]]


def test_add_show_replace_delete_and_undo(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Resumen"})["new_sheet"]
    apply(
        client, wb,
        put(s1, (0, 0, "Zona"), (0, 1, "Ventas"), (1, 0, "Norte"), (1, 1, "10"), (2, 0, "Sur"), (2, 1, "5"),
            (3, 0, "Norte"), (3, 1, "7")),
    )  # fmt: skip
    # Todo a la vista: la vista «Completa» lo guarda así (con la selección que manda la página).
    res = apply(client, wb, add(s1, "Completa", [at(s1, (2, 1), (1, 1, 3, 1), (1, 0))], zoom=1.25))
    assert res["views"][0]["name"] == "Completa" and res["views"][0]["zoom"] == 1.25
    full = res["views"][0]["sheets"]
    assert [x["sheet"] for x in full] == [s1, s2]
    assert full[0]["active"] == [2, 1] and full[0]["sel"] == [1, 1, 3, 1] and full[0]["top"] == [1, 0]
    assert full[1]["active"] == [0, 0]  # la hoja que la página no mandó empieza en A1
    assert full[0]["hidden_rows"] == [] and full[0]["auto_filter"] == {} and full[0]["page_setup"] == {}

    # Se cambia lo que se ve: filtro (solo Norte), una columna oculta, filas inmovilizadas e impresión horizontal.
    apply(client, wb, on(s1, (0, 0, 3, 1)))
    apply(client, wb, col(s1, 0, values("Norte")))
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "col", "start": 3, "end": 4})
    apply(client, wb, {"type": "freeze", "sheet": s1, "rows": 1, "cols": 0})
    apply(client, wb, {"type": "page_setup", "sheet": s1, "setup": {"orientation": "landscape"}})
    res = apply(client, wb, add(s1, "Solo Norte"))
    norte = sheet_of_view(res, "Solo Norte", s1)
    assert norte["frozen"] == [1, 0] and norte["hidden_cols"] == [[3, 4]]
    assert norte["auto_filter"]["columns"] and norte["page_setup"]["orientation"] == "landscape"
    assert book(client, wb)["views"][1]["name"] == "Solo Norte"

    # Mostrar «Completa»: sin filtro, sin columnas ocultas, sin inmovilizar y con la impresión de entonces.
    res = apply(client, wb, {"type": "view_show", "name": "completa"})
    sh = sheet_of(res, s1)
    assert sh["auto_filter"] == {} and sh["hidden_cols"] == [] and sh["frozen_rows"] == 0
    assert sh["page_setup"].get("orientation", "portrait") == "portrait"
    assert res["info"]["view"] == {
        "name": "Completa",
        "sheet": s1,
        "zoom": 1.25,
        "gridlines": True,
        "headings": True,
        "formulas": False,
    }
    # Deshacer vuelve a como estaba antes de mostrarla (con un solo paso).
    back = sheet_of(undo(client, wb, res), s1)
    assert back["frozen_rows"] == 1 and back["hidden_cols"] == [[3, 4]] and back["auto_filter"]["columns"]

    # Mostrar «Solo Norte» con datos nuevos: el filtro se vuelve a aplicar a lo de ahora (la fila nueva de Sur se oculta).
    apply(client, wb, {"type": "view_show", "name": "Completa"})
    apply(client, wb, put(s1, (4, 0, "Sur"), (4, 1, "1")))
    sh = sheet_of(apply(client, wb, {"type": "view_show", "name": "Solo Norte"}), s1)
    assert sh["auto_filter"]["range"] == [0, 0, 4, 1] and sh["auto_filter"]["hidden"] == [[2, 2], [4, 4]]
    assert sh["frozen_rows"] == 1 and sh["hidden_cols"] == [[3, 4]]

    # Agregar con un nombre que ya existe la reemplaza; eliminar la quita; los dos se deshacen.
    res = apply(client, wb, add(s2, "SOLO NORTE", print=False, hidden=False))
    assert [v["name"] for v in res["views"]] == ["Completa", "SOLO NORTE"]
    replaced = res["views"][1]
    assert (
        replaced["sheet"] == s2
        and replaced["sheets"][0]["hidden_rows"] is None
        and replaced["sheets"][0]["page_setup"] is None
    )
    assert [v["name"] for v in undo(client, wb, res)["views"]] == ["Completa", "Solo Norte"]
    res = apply(client, wb, {"type": "view_delete", "name": "Completa"})
    assert [v["name"] for v in res["views"]] == ["Solo Norte"]
    assert [v["name"] for v in undo(client, wb, res)["views"]] == ["Completa", "Solo Norte"]
    # La historia la llama «vistas».
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert any(h["kind"] == "views" for h in history)


def sheet_of_view(res, name, sheet):
    view = next(v for v in res["views"] if v["name"] == name)
    return next(x for x in view["sheets"] if x["sheet"] == sheet)


def test_a_view_without_hidden_or_print_settings_leaves_them_alone(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, add(s1, "Ligera", print=False, hidden=False))
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 5, "end": 6})
    apply(client, wb, {"type": "freeze", "sheet": s1, "rows": 2, "cols": 1})
    sh = sheet_of(apply(client, wb, {"type": "view_show", "name": "Ligera"}), s1)
    assert sh["hidden_rows"] == [[5, 6]]  # no la incluye: se queda como está
    assert sh["frozen_rows"] == 0 and sh["frozen_cols"] == 0  # lo inmovilizado sí


def test_views_follow_the_sheets_and_the_limits(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Otra"})["new_sheet"]
    apply(client, wb, {"type": "hide", "sheet": s2, "axis": "row", "start": 1, "end": 1})
    apply(client, wb, add(s2, "Con Otra"))
    # Una hoja eliminada se salta al mostrar; las demás sí cambian.
    apply(client, wb, {"type": "unhide", "sheet": s2, "axis": "row", "start": 1, "end": 1})
    apply(client, wb, {"type": "freeze", "sheet": s1, "rows": 3, "cols": 0})
    apply(client, wb, {"type": "sheet_delete", "sheet": s2})
    sh = sheet_of(apply(client, wb, {"type": "view_show", "name": "Con Otra"}), s1)
    assert sh["frozen_rows"] == 0
    # Duplicar el libro copia las vistas con sus hojas nuevas.
    copy = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    new_s1 = copy["sheets"][0]["id"]
    assert copy["views"][0]["name"] == "Con Otra"
    assert [x["sheet"] for x in copy["views"][0]["sheets"]] == [new_s1]
    # Errores: nombre en blanco, vista que no existe, demasiadas vistas.
    assert apply(client, wb, add(s1, "   "), status=422)["error"]["code"] == "sheet.view_name"
    assert apply(client, wb, {"type": "view_show", "name": "Nada"}, status=422)["error"]["code"] == "sheet.view_missing"
    for i in range(vw.MAX_VIEWS - 1):
        apply(client, wb, add(s1, f"V{i}"))
    assert apply(client, wb, add(s1, "Una más"), status=422)["error"]["code"] == "sheet.too_many_views"
    apply(client, wb, add(s1, "v0", zoom=2))  # reemplazar sí se puede
    # Otra organización no ve ni cambia las vistas.
    other = make_client()
    other.register("eve@example.com")
    r = other.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [{"type": "view_show", "name": "v0"}]})
    assert r.status_code == 404
