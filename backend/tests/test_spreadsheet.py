"""REQUIEM Spreadsheet — Fase 1: libros, hojas, celdas, filas/columnas, formato, deshacer, conflictos y aislamiento."""

import pytest

from app.sheets import ops as sheet_ops
from tests.test_ai_gateway import org_id


def new_book(client, name="Ventas"):
    r = client.send("POST", "/api/workbooks", json={"name": name})
    assert r.status_code == 201, r.text
    wb = r.json()
    return wb, wb["sheets"][0]["id"]


def apply(client, wb, *ops, base=None, kind="edit", status=200):
    body = {"ops": list(ops), "kind": kind}
    if base is not None:
        body["base_revision"] = base
    r = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body)
    assert r.status_code == status, r.text
    return r.json()


def cells(client, wb, sheet, rect=(0, 0, 50, 20)):
    r0, c0, r1, c1 = rect
    r = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/cells?r0={r0}&c0={c0}&r1={r1}&c1={c1}")
    assert r.status_code == 200, r.text
    return {(x["r"], x["c"]): x for x in r.json()["cells"]}


def put(sheet, *entries):
    return {"type": "set_cells", "sheet": sheet, "cells": [{"r": r, "c": c, "input": v} for r, c, v in entries]}


def test_workbook_lifecycle_trash_and_isolation(client, make_client):
    client.register("ana@example.com")
    wb, sheet = new_book(client, "  Ventas   2026 ")
    assert wb["name"] == "Ventas 2026" and [s["name"] for s in wb["sheets"]] == ["Hoja 1"]
    assert wb["settings"]["locale"] == "es-MX" and wb["sheets"][0]["row_count"] == 1000
    apply(client, wb, put(sheet, (0, 0, "Producto"), (1, 0, "Martillo")))
    r = client.send(
        "PATCH", f"/api/workbooks/{wb['id']}", json={"name": "Ventas noviembre", "settings": {"decimal": ","}}
    )
    assert r.json()["name"] == "Ventas noviembre" and r.json()["settings"]["decimal"] == ","
    copy = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    assert copy["name"] == "Copia de Ventas noviembre"
    assert cells(client, copy, copy["sheets"][0]["id"])[(1, 0)]["i"] == "Martillo"
    assert {w["name"] for w in client.get("/api/workbooks").json()} == {"Ventas noviembre", "Copia de Ventas noviembre"}

    # Papelera: se puede restaurar; solo lo que está en la papelera se borra para siempre.
    assert client.send("DELETE", f"/api/workbooks/{copy['id']}?permanent=true").status_code == 404
    assert client.send("DELETE", f"/api/workbooks/{copy['id']}").status_code == 204
    assert [w["name"] for w in client.get("/api/workbooks").json()] == ["Ventas noviembre"]
    assert [w["name"] for w in client.get("/api/workbooks?trash=true").json()] == ["Copia de Ventas noviembre"]
    assert client.send("POST", f"/api/workbooks/{copy['id']}/restore").status_code == 200
    client.send("DELETE", f"/api/workbooks/{copy['id']}")
    assert client.send("DELETE", f"/api/workbooks/{copy['id']}?permanent=true").status_code == 204
    assert client.get(f"/api/workbooks/{copy['id']}").status_code == 404

    # Otra organización no ve nada; un Observador lee pero no edita.
    other = make_client()
    other.register("beto@example.com")
    assert other.get(f"/api/workbooks/{wb['id']}").status_code == 404
    assert other.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/cells?r0=0&c0=0&r1=5&c1=5").status_code == 404
    assert other.get("/api/workbooks").json() == []
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert viewer.get(f"/api/workbooks/{wb['id']}").status_code == 200
    assert (
        viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [put(sheet, (0, 0, "x"))]}).status_code
        == 403
    )
    assert viewer.send("POST", "/api/workbooks", json={}).status_code == 403


def test_typed_values_auto_formats_and_undo_redo(client):
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    out = apply(
        client,
        wb,
        put(
            sheet,
            (0, 0, "1200"),
            (0, 1, "$1,200.50"),
            (0, 2, "15%"),
            (0, 3, "29/11/2026"),
            (0, 4, "VERDADERO"),
            (0, 5, "=A1*2"),
            (0, 6, "'00123"),
            (0, 7, "hola"),
            (0, 8, "9:30"),
            (0, 9, "#N/A"),
        ),
    )
    assert out["revision"] == 1 and len(out["cells"]) == 10 and out["inverse"][0]["type"] == "restore_cells"
    got = cells(client, wb, sheet)
    assert got[(0, 0)]["v"] == {"t": "n", "v": 1200} and got[(0, 0)]["s"] is None
    assert got[(0, 1)]["v"] == {"t": "n", "v": 1200.5} and got[(0, 1)]["s"] == {"nf": "$#,##0.00"}
    assert got[(0, 2)]["v"] == {"t": "n", "v": 0.15} and got[(0, 2)]["s"] == {"nf": "0%"}
    assert got[(0, 3)]["v"] == {"t": "n", "v": 46355} and got[(0, 3)]["s"] == {"nf": "dd/mm/yyyy"}
    assert got[(0, 4)]["v"] == {"t": "b", "v": True}
    assert got[(0, 5)]["i"] == "=A1*2" and got[(0, 5)]["v"] == {"t": "n", "v": 2400}  # calculada en el servidor
    assert got[(0, 6)]["v"] == {"t": "s", "v": "00123"} and got[(0, 6)]["i"] == "'00123"
    assert got[(0, 9)]["v"] == {"t": "e", "v": "#N/A"}

    # Deshacer = aplicar la inversa; su inversa es «rehacer».
    undo = apply(client, wb, *out["inverse"], kind="undo")
    assert cells(client, wb, sheet) == {}
    apply(client, wb, *undo["inverse"], kind="redo")
    assert cells(client, wb, sheet)[(0, 1)]["v"]["v"] == 1200.5
    kinds = [h["kind"] for h in client.get(f"/api/workbooks/{wb['id']}/history").json()]
    assert kinds == ["redo", "undo", "cells"]
    hist = client.get(f"/api/workbooks/{wb['id']}/history").json()[-1]
    assert hist["by"] == "Test User" and hist["summary"] == {"set_cells": 10}

    # Vaciar con "" o null y escribir con el separador decimal del libro.
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"decimal": ","}})
    apply(client, wb, put(sheet, (0, 0, ""), (0, 7, None), (1, 0, "1.234,5")))
    got = cells(client, wb, sheet)
    assert (0, 0) not in got and (0, 7) not in got and got[(1, 0)]["v"] == {"t": "n", "v": 1234.5}


def test_formats_merges_and_clearing_are_reversible(client):
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    apply(client, wb, put(sheet, (0, 0, "Total"), (0, 1, "100"), (1, 1, "200")))
    styled = apply(
        client,
        wb,
        {
            "type": "style",
            "sheet": sheet,
            "ranges": [[0, 0, 1, 1]],
            "patch": {"b": True, "bg": "#123456", "ha": "center", "nf": "#,##0.00"},
        },
    )
    got = cells(client, wb, sheet)
    assert (
        got[(1, 0)]["s"] == {"b": True, "bg": "#123456", "ha": "center", "nf": "#,##0.00"} and got[(1, 0)]["i"] is None
    )
    apply(
        client, wb, {"type": "style", "sheet": sheet, "ranges": [[0, 0, 0, 0]], "patch": {"b": None, "fc": "#FF0000"}}
    )
    assert cells(client, wb, sheet)[(0, 0)]["s"] == {"bg": "#123456", "ha": "center", "nf": "#,##0.00", "fc": "#FF0000"}
    bad = client.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [{"type": "style", "sheet": sheet, "ranges": [[0, 0, 0, 0]], "patch": {"bg": "red"}}]},
    )
    assert bad.status_code == 422

    merged = apply(client, wb, {"type": "merge", "sheet": sheet, "range": [0, 0, 1, 1]})
    after = cells(client, wb, sheet)
    assert after[(0, 1)]["i"] is None and after[(0, 0)]["i"] == "Total"  # solo queda la celda superior izquierda
    assert merged["sheets"][0]["merges"] == [[0, 0, 1, 1]]
    apply(client, wb, *merged["inverse"], kind="undo")
    restored = cells(client, wb, sheet)
    assert (
        restored[(0, 1)]["i"] == "100" and client.get(f"/api/workbooks/{wb['id']}").json()["sheets"][0]["merges"] == []
    )

    cleared = apply(client, wb, {"type": "clear", "sheet": sheet, "range": [0, 0, 5, 5], "what": "formats"})
    assert all(c["s"] is None for c in cells(client, wb, sheet).values())
    assert cells(client, wb, sheet)[(1, 1)]["v"] == {"t": "n", "v": 200}
    apply(client, wb, *cleared["inverse"])
    assert cells(client, wb, sheet)[(1, 1)]["s"]["b"] is True
    apply(client, wb, *styled["inverse"])
    assert cells(client, wb, sheet)[(1, 1)]["s"] is None


def snapshot(client, wb, sheet):
    meta = next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == sheet)
    keep = (
        "row_count",
        "col_count",
        "row_heights",
        "col_widths",
        "hidden_rows",
        "hidden_cols",
        "merges",
        "frozen_rows",
    )
    return {k: meta[k] for k in keep}, {
        k: (v["i"], v["s"]) for k, v in cells(client, wb, sheet, (0, 0, 60, 30)).items()
    }


def test_inserting_and_deleting_rows_and_columns_moves_everything_and_undoes_exactly(client):
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    apply(
        client,
        wb,
        put(sheet, *[(r, c, f"{r}-{c}") for r in range(6) for c in range(3)]),
        {"type": "resize", "sheet": sheet, "axis": "row", "start": 3, "end": 3, "size": 40},
        {"type": "resize", "sheet": sheet, "axis": "col", "start": 2, "end": 2, "size": 180},
        {"type": "hide", "sheet": sheet, "axis": "row", "start": 4, "end": 4},
        {"type": "merge", "sheet": sheet, "range": [4, 1, 5, 1]},
        {"type": "freeze", "sheet": sheet, "rows": 2, "cols": 1},
    )
    before = snapshot(client, wb, sheet)

    ins = apply(client, wb, {"type": "insert_rows", "sheet": sheet, "at": 1, "count": 2})
    meta, data = snapshot(client, wb, sheet)
    assert data[(0, 0)][0] == "0-0" and (1, 0) not in data and data[(3, 0)][0] == "1-0" and data[(7, 2)][0] == "5-2"
    assert meta["row_heights"] == {"5": 40} and meta["hidden_rows"] == [[6, 6]] and meta["merges"] == [[6, 1, 7, 1]]
    assert meta["row_count"] == 1002 and meta["frozen_rows"] == 4 and ins["refetch"] == [sheet]
    apply(client, wb, *ins["inverse"], kind="undo")
    assert snapshot(client, wb, sheet) == before

    dele = apply(client, wb, {"type": "delete_rows", "sheet": sheet, "at": 3, "count": 2})
    meta, data = snapshot(client, wb, sheet)
    assert data[(3, 0)][0] == "5-0" and (5, 0) not in data and meta["row_heights"] == {} and meta["hidden_rows"] == []
    assert meta["merges"] == []  # la combinación quedó en una sola celda
    apply(client, wb, *dele["inverse"], kind="undo")
    assert snapshot(client, wb, sheet) == before

    cols = apply(
        client,
        wb,
        {"type": "delete_cols", "sheet": sheet, "at": 0, "count": 1},
        {"type": "insert_cols", "sheet": sheet, "at": 1, "count": 3},
    )
    meta, data = snapshot(client, wb, sheet)
    assert data[(0, 0)][0] == "0-1" and data[(0, 4)][0] == "0-2" and meta["col_widths"] == {"4": 180}
    assert meta["frozen_rows"] == 2 and meta["col_count"] == 28
    apply(client, wb, *cols["inverse"], kind="undo")
    assert snapshot(client, wb, sheet) == before


def test_sheets_add_rename_move_hide_delete_and_duplicate(client):
    client.register("ana@example.com")
    wb, first = new_book(client)
    apply(client, wb, put(first, (0, 0, "dato")))
    added = apply(client, wb, {"type": "sheet_add"})
    second = added["new_sheet"]
    assert [s["name"] for s in added["sheets"]] == ["Hoja 1", "Hoja 2"]
    for name, status in (("Ventas/2026", 422), ("hoja 1", 409), ("   ", 422)):
        apply(client, wb, {"type": "sheet_rename", "sheet": second, "name": name}, status=status)
    renamed = apply(client, wb, {"type": "sheet_rename", "sheet": second, "name": "Resumen"})
    moved = apply(client, wb, {"type": "sheet_move", "sheet": second, "position": 0})
    assert [s["name"] for s in moved["sheets"]] == ["Resumen", "Hoja 1"]
    apply(client, wb, {"type": "sheet_update", "sheet": first, "color": "#B8F0CC", "hidden": True})
    apply(client, wb, {"type": "sheet_update", "sheet": second, "hidden": True}, status=422)  # siempre una visible
    apply(client, wb, {"type": "sheet_update", "sheet": first, "hidden": False})
    dup = apply(client, wb, {"type": "sheet_duplicate", "sheet": first})
    assert [s["name"] for s in dup["sheets"]] == ["Resumen", "Hoja 1", "Copia de Hoja 1"]
    assert cells(client, wb, dup["new_sheet"])[(0, 0)]["i"] == "dato"
    gone = apply(client, wb, {"type": "sheet_delete", "sheet": first})
    assert [s["name"] for s in gone["sheets"]] == ["Resumen", "Copia de Hoja 1"]
    assert client.get(f"/api/workbooks/{wb['id']}/sheets/{first}/cells?r0=0&c0=0&r1=1&c1=1").status_code == 404
    back = apply(client, wb, *gone["inverse"], kind="undo")
    assert [s["name"] for s in back["sheets"]] == ["Resumen", "Hoja 1", "Copia de Hoja 1"]
    assert cells(client, wb, first)[(0, 0)]["i"] == "dato"
    apply(client, wb, *renamed["inverse"])
    assert (
        next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == second)["name"]
        == "Hoja 2"
    )


def test_parallel_edits_merge_cells_but_refuse_stale_structure(client, make_client):
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    other = make_client()
    other.login("ana@example.com")
    first = apply(client, wb, put(sheet, (0, 0, "A")), base=0)
    late = apply(other, wb, put(sheet, (1, 0, "B")), base=0)  # otra pestaña aún en la revisión 0
    assert first["revision"] == 1 and late["revision"] == 2 and late["stale"] is True and late["refetch"] == [sheet]
    apply(client, wb, {"type": "insert_rows", "sheet": sheet, "at": 0, "count": 1}, base=2)
    r = other.send(
        "POST", f"/api/workbooks/{wb['id']}/ops", json={"base_revision": 2, "ops": [put(sheet, (5, 5, "x"))]}
    )
    assert (
        r.status_code == 409 and r.json()["error"]["code"] == "workbook.conflict" and r.json()["error"]["revision"] == 3
    )


def test_limits_and_validation(client, monkeypatch):
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    too_long = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [put(sheet, (0, 0, "x" * 32_768))]})
    assert too_long.status_code == 422
    monkeypatch.setattr(sheet_ops, "MAX_BATCH_CELLS", 3)
    r = client.send(
        "POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [put(sheet, *[(i, 0, "1") for i in range(4)])]}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "sheet.batch_too_large"
    monkeypatch.setattr(sheet_ops, "MAX_STYLE_AREA", 10)
    r = client.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [{"type": "style", "sheet": sheet, "ranges": [[0, 0, 9, 9]], "patch": {"b": True}}]},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "sheet.style_area"
    monkeypatch.setattr(sheet_ops, "MAX_SHEET_CELLS", 2)
    monkeypatch.setattr(sheet_ops, "MAX_BATCH_CELLS", 100)
    r = client.send(
        "POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [put(sheet, *[(i, 0, "1") for i in range(3)])]}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "sheet.too_many_cells"
    assert cells(client, wb, sheet) == {}  # el lote rechazado no dejó nada a medias
    # Escribir fuera de la cuadrícula la agranda, como en Google Sheets.
    out = apply(client, wb, put(sheet, (1500, 30, "lejos")))
    assert out["sheets"][0]["row_count"] == 1501 and out["sheets"][0]["col_count"] == 31


@pytest.mark.parametrize(
    "op",
    [
        {"type": "clear", "range": [0, 0, 1]},
        {"type": "insert_rows", "at": 5000, "count": 1},
        {"type": "merge", "range": [0, 0, 0, 0]},
        {"type": "nope"},
        {"type": "set_cells", "cells": [{"r": -1, "c": 0, "input": "x"}]},
    ],
)
def test_invalid_operations_are_rejected_without_changes(client, op):
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    r = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [{**op, "sheet": sheet}]})
    assert r.status_code == 422, r.text
    assert client.get(f"/api/workbooks/{wb['id']}").json()["revision"] == 0


def test_copy_paste_values_formats_transpose_cut_fill_and_exact_undo(client):
    """Pegar, pegar especial, mover, pincel y rellenar son una sola operación del servidor (sin bajar la hoja)."""
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    out = apply(
        client,
        wb,
        put(
            sheet, (0, 0, "Producto"), (0, 1, "$1,200.50"), (1, 0, "001"), (1, 1, "15%"), (2, 0, "=A1"), (2, 1, "TRUE")
        ),
        {"type": "style", "sheet": sheet, "ranges": [[0, 0, 0, 1]], "patch": {"b": True, "bg": "#22C55E"}},
        {"type": "merge", "sheet": sheet, "range": [3, 0, 3, 1]},
    )
    original = snapshot(client, wb, sheet)
    src = [0, 0, 2, 1]

    # Completo: valores, fórmulas (con sus referencias ajustadas, como Excel) y formato.
    out = apply(client, wb, {"type": "copy", "sheet": sheet, "src_sheet": sheet, "src": src, "dst": [10, 5, 10, 5]})
    got = cells(client, wb, sheet)
    assert got[(10, 5)]["i"] == "Producto" and got[(10, 5)]["s"] == {"b": True, "bg": "#22C55E"}
    assert got[(10, 6)]["v"] == {"t": "n", "v": 1200.5} and got[(10, 6)]["s"]["nf"] == "$#,##0.00"
    assert got[(11, 5)]["i"] == "001" and got[(11, 5)]["v"] == {"t": "n", "v": 1}
    assert got[(12, 5)]["i"] == "=F11" and got[(12, 5)]["v"] == {"t": "s", "v": "Producto"}
    inverse = out["inverse"]
    apply(client, wb, *inverse, kind="undo")
    assert snapshot(client, wb, sheet) == original

    # Solo valores: conserva el formato del destino y guarda texto que parece número como texto.
    apply(client, wb, {"type": "style", "sheet": sheet, "ranges": [[20, 0, 20, 0]], "patch": {"i": True}})
    apply(
        client,
        wb,
        put(sheet, (5, 0, "'001")),
        {
            "type": "copy",
            "sheet": sheet,
            "src_sheet": sheet,
            "src": [5, 0, 5, 0],
            "dst": [20, 0, 20, 0],
            "what": "values",
        },
        {
            "type": "copy",
            "sheet": sheet,
            "src_sheet": sheet,
            "src": [0, 1, 1, 1],
            "dst": [21, 0, 21, 0],
            "what": "values",
        },
    )
    got = cells(client, wb, sheet)
    assert (
        got[(20, 0)]["i"] == "'001" and got[(20, 0)]["v"] == {"t": "s", "v": "001"} and got[(20, 0)]["s"] == {"i": True}
    )
    assert got[(21, 0)]["i"] == "1200.5" and got[(22, 0)]["i"] == "0.15" and got[(21, 0)]["s"] is None

    # Solo formato (pincel) cubriendo toda la selección; el contenido del destino no cambia.
    apply(client, wb, put(sheet, (30, 0, "uno"), (30, 1, "dos"), (30, 2, "tres")))
    apply(
        client,
        wb,
        {
            "type": "copy",
            "sheet": sheet,
            "src_sheet": sheet,
            "src": [0, 0, 0, 0],
            "dst": [30, 0, 30, 2],
            "what": "formats",
            "fill": True,
        },
    )
    got = cells(client, wb, sheet)
    assert [got[(30, c)]["i"] for c in range(3)] == ["uno", "dos", "tres"]
    assert all(got[(30, c)]["s"] == {"b": True, "bg": "#22C55E"} for c in range(3))

    # Transpuesto: 3×2 → 2×3, con la combinación girada.
    apply(
        client,
        wb,
        {
            "type": "copy",
            "sheet": sheet,
            "src_sheet": sheet,
            "src": [0, 0, 3, 1],
            "dst": [40, 0, 40, 0],
            "transpose": True,
        },
    )
    got = cells(client, wb, sheet)
    assert [got[(40, c)]["i"] for c in range(3)] == ["Producto", "001", "=C39"]  # referencia ajustada
    assert got[(41, 0)]["i"] == "$1,200.50" and got[(41, 2)]["i"] == "TRUE"
    meta = next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == sheet)
    assert [40, 3, 41, 3] in meta["merges"]

    # El patrón se repite si la selección es un múltiplo exacto; si no, se pega una vez.
    apply(client, wb, {"type": "copy", "sheet": sheet, "src_sheet": sheet, "src": [0, 0, 0, 1], "dst": [50, 0, 51, 3]})
    got = cells(client, wb, sheet, (50, 0, 52, 5))
    assert {k for k in got} == {(r, c) for r in (50, 51) for c in range(4)}
    apply(client, wb, {"type": "copy", "sheet": sheet, "src_sheet": sheet, "src": [0, 0, 1, 0], "dst": [60, 0, 62, 0]})
    assert {k for k in cells(client, wb, sheet, (60, 0, 63, 1))} == {(60, 0), (61, 0)}

    # Mover (cortar) a otra hoja: el origen queda vacío, la combinación viaja y deshacer deja todo igual.
    before = snapshot(client, wb, sheet)
    other = apply(client, wb, {"type": "sheet_add"})["new_sheet"]
    out = apply(
        client,
        wb,
        {"type": "copy", "sheet": other, "src_sheet": sheet, "src": [0, 0, 3, 1], "dst": [2, 2, 2, 2], "cut": True},
    )
    assert all(k[0] > 3 for k in cells(client, wb, sheet))
    moved = cells(client, wb, other)
    assert (
        moved[(2, 2)]["i"] == "Producto"
        and moved[(4, 2)]["i"] == "=C3"
        and moved[(4, 2)]["v"] == {"t": "s", "v": "Producto"}
    )
    sheets = {s["id"]: s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"]}
    assert [5, 2, 5, 3] in sheets[other]["merges"] and [3, 0, 3, 1] not in sheets[sheet]["merges"]
    apply(client, wb, *out["inverse"], kind="undo")
    assert snapshot(client, wb, sheet) == before and cells(client, wb, other) == {}


@pytest.mark.parametrize(
    "extra",
    [
        {"cut": True, "what": "values"},
        {"cut": True, "fill": True},
        {"dst": [0, 0, 0]},
        {"dst": [1_048_575, 0, 1_048_575, 0]},
        {"what": "everything"},
    ],
)
def test_invalid_copies_are_rejected(client, extra):
    client.register("ana@example.com")
    wb, sheet = new_book(client)
    apply(client, wb, put(sheet, (0, 0, "a"), (1, 0, "b")))
    op = {"type": "copy", "sheet": sheet, "src_sheet": sheet, "src": [0, 0, 1, 0], "dst": [5, 5, 5, 5], **extra}
    r = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [op]})
    assert r.status_code == 422, r.text
    assert client.get(f"/api/workbooks/{wb['id']}").json()["revision"] == 1


def test_value_to_input_round_trips():
    from app.sheets.values import parse_input, value_to_input

    for decimal in (".", ","):
        for v in (
            {"t": "n", "v": 1200.5},
            {"t": "n", "v": -3},
            {"t": "n", "v": 1e-7},
            {"t": "b", "v": False},
            {"t": "e", "v": "#N/A"},
            {"t": "s", "v": "001"},
            {"t": "s", "v": "=no"},
            {"t": "s", "v": "'x"},
            {"t": "s", "v": "Hola"},
            {"t": "s", "v": "TRUE"},
            {"t": "s", "v": "12/05/2026"},
        ):
            raw = value_to_input(v, decimal=decimal)
            assert parse_input(raw, decimal=decimal).value == v, (decimal, v, raw)
    assert value_to_input(None) is None
