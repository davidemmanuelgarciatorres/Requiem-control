"""REQUIEM Spreadsheet — fase 4: validación de datos (Datos → Validación de datos), como Excel.

Reglas por celda (número entero o decimal, lista, fecha, hora, longitud del texto o fórmula personalizada) con su
mensaje de entrada y su mensaje de error (detener, advertencia o información). Solo se revisa lo que se escribe
(`set_cells` con `check`); pegar o rellenar no revisan, y «Rodear con un círculo datos no válidos» encuentra después
lo que no cumple. Las reglas se mueven con sus celdas (insertar, eliminar, copiar, rellenar, mover) y sus fórmulas se
ajustan como las de las celdas.
"""

import pytest

from app.sheets import validation
from app.sheets.refs import MAX_ROWS, Rect
from tests.test_billing import org_id
from tests.test_spreadsheet import apply, cells, new_book, put


def rule(sheet, ranges, kind="any", at=None, **spec):
    out = {"type": "validation", "sheet": sheet, "ranges": [list(x) for x in ranges], "rule": {"kind": kind, **spec}}
    if at is not None:
        out["at"] = list(at)
    return out


def drop(sheet, *ranges):
    return {"type": "validation", "sheet": sheet, "ranges": [list(x) for x in ranges], "rule": None}


def typed(sheet, *entries, check="all"):
    return {**put(sheet, *entries), "check": check}


def rules_of(client, wb, sheet):
    book = client.get(f"/api/workbooks/{wb['id']}").json()
    return next(s for s in book["sheets"] if s["id"] == sheet)["validations"]


def rejected(client, wb, *ops):
    r = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": list(ops)})
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == "validation.rejected"
    return error


def choices(client, wb, sheet, r, c, inputs=False):
    res = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/validation/list?r={r}&c={c}")
    assert res.status_code == 200, res.text
    return [(x["text"], x["input"]) if inputs else x["text"] for x in res.json()["items"]]


def invalid(client, wb, sheet):
    res = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/validation/invalid")
    assert res.status_code == 200, res.text
    return res.json()


def rule_at(client, wb, sheet, r, c):
    res = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/validation?r={r}&c={c}")
    assert res.status_code == 200, res.text
    return res.json()["rule"]


def test_a_whole_number_rule_checks_what_is_typed_but_not_what_is_pasted(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    res = apply(client, wb, rule(s1, [(1, 1, 9, 1)], "whole", op="between", f1="1", f2="10"))
    assert res["sheets"][0]["validations"][0]["ranges"] == [[1, 1, 9, 1]]
    apply(client, wb, typed(s1, (1, 1, "5"), (2, 1, "=2*3"), (3, 1, "")))  # una fórmula vale por su resultado
    for value in ("11", "3.5", "abc", "VERDADERO", "=4*3", "#N/A"):
        error = rejected(client, wb, typed(s1, (4, 1, value)))
        assert error["style"] == "stop" and error["title"] is None and error["text"] is None
        assert error["message"] == validation.DEFAULT_ERROR and (error["r"], error["c"]) == (4, 1)
    assert (4, 1) not in cells(client, wb, s1)  # el lote rechazado no se guardó
    # Pegar (sin revisar) sí lo deja, como Excel; «Rodear con un círculo» lo encuentra después.
    apply(client, wb, put(s1, (4, 1, "50"), (5, 1, "7"), (0, 1, "999")))
    assert invalid(client, wb, s1) == {"revision": 3, "cells": [[4, 1]], "truncated": False}
    # Fuera de la regla no se revisa nada; borrar con el editor (vacío) vale porque «Omitir blancos» está activo.
    apply(client, wb, typed(s1, (10, 1, "texto"), (5, 1, "")))
    # Sin el mensaje de error, Excel acepta cualquier valor.
    apply(client, wb, rule(s1, [(1, 1, 9, 1)], "whole", op="between", f1="1", f2="10", show_error=False))
    apply(client, wb, typed(s1, (6, 1, "500")))


def test_warning_and_information_wait_for_the_persons_ok(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        rule(
            s1,
            [(0, 0, 4, 0)],
            "decimal",
            op="gt",
            f1="0",
            error_style="warning",
            error_title="Ojo",
            error_message="Debe ser positivo",
        ),
        rule(s1, [(0, 1, 4, 1)], "decimal", op="le", f1="100", error_style="information"),
        rule(s1, [(0, 2, 4, 2)], "decimal", op="le", f1="100"),
    )
    error = rejected(client, wb, typed(s1, (0, 0, "-1")))
    assert (error["style"], error["title"], error["text"], error["message"]) == (
        "warning",
        "Ojo",
        "Debe ser positivo",
        "Debe ser positivo",
    )
    apply(client, wb, typed(s1, (0, 0, "-1"), check="stop"))  # la persona contestó «Sí»
    assert rejected(client, wb, typed(s1, (0, 1, "101")))["style"] == "information"
    apply(client, wb, typed(s1, (0, 1, "101"), check="stop"))  # «Aceptar»
    # Con varias celdas, el aviso más fuerte manda; «Detener» no se puede aceptar.
    error = rejected(client, wb, typed(s1, (1, 1, "500"), (1, 2, "500")))
    assert error["style"] == "stop" and error["c"] == 2
    assert rejected(client, wb, typed(s1, (1, 1, "500"), (1, 2, "500"), check="stop"))["style"] == "stop"


def test_lists_written_by_hand_or_read_from_cells_with_the_dropdown(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, rule(s1, [(0, 0, 9, 0)], "list", f1=" Sí , No,Tal vez,, "))
    assert choices(client, wb, s1, 3, 0) == ["Sí", "No", "Tal vez"]
    apply(client, wb, typed(s1, (0, 0, "sí"), (1, 0, "TAL VEZ")))  # sin distinguir mayúsculas, como Excel
    rejected(client, wb, typed(s1, (2, 0, "Quizá")))
    apply(client, wb, rule(s1, [(0, 1, 9, 1)], "list", f1="10,20,30"))
    apply(client, wb, typed(s1, (0, 1, "20"), (1, 1, "'30")))  # el texto «30» también está en la lista
    rejected(client, wb, typed(s1, (2, 1, "25")))
    # Desde celdas: lo que muestra la lista es lo que se ve en ellas (con su formato), con los vacíos de en medio.
    apply(
        client,
        wb,
        put(s1, (0, 4, "Rojo"), (1, 4, "0.5"), (3, 4, "15/01/2026"), (4, 4, '=E1&" claro"')),
        {"type": "style", "sheet": s1, "ranges": [[1, 4, 1, 4]], "patch": {"nf": "0%"}},
        rule(s1, [(0, 2, 9, 2)], "list", f1="=$E$1:$E$20"),
    )
    assert choices(client, wb, s1, 5, 2) == ["Rojo", "50%", "", "15/01/2026", "Rojo claro"]
    apply(client, wb, typed(s1, (0, 2, "rojo claro"), (1, 2, "0.5"), (2, 2, "50%"), (3, 2, "15/01/2026")))
    rejected(client, wb, typed(s1, (4, 2, "Azul")))
    # Si cambia el origen, cambia la lista (también para lo que ya está escrito, en «Rodear con un círculo»).
    apply(client, wb, put(s1, (0, 4, "Verde")))
    assert choices(client, wb, s1, 0, 2)[0] == "Verde"
    assert invalid(client, wb, s1)["cells"] == [[0, 2]]
    # Una fila también sirve de origen; un bloque de varias filas y columnas no (como en Excel).
    apply(client, wb, rule(s1, [(0, 3, 0, 3)], "list", f1="=$E$1:$G$1"))
    bad = apply(client, wb, rule(s1, [(0, 3, 0, 3)], "list", f1="=$E$1:$F$2"), status=422)
    assert bad["error"]["code"] == "validation.list_source"
    assert choices(client, wb, s1, 20, 20) == []  # sin regla de lista no hay lista


def test_picking_from_the_dropdown_always_writes_a_value_that_is_in_the_list(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(s1, (0, 4, "'001"), (1, 4, "3.14159"), (2, 4, "1500"), (3, 4, "'=no es fórmula"), (4, 4, "Sí")),
        {"type": "style", "sheet": s1, "ranges": [[1, 4, 1, 4]], "patch": {"nf": "0.00"}},
        {"type": "style", "sheet": s1, "ranges": [[2, 4, 2, 4]], "patch": {"nf": "#,##0"}},
        rule(s1, [(0, 0, 9, 0)], "list", f1="=$E$1:$E$5"),
    )
    items = choices(client, wb, s1, 0, 0, inputs=True)
    # Lo que se ve; y lo que se escribe: lo que se ve si da el mismo valor y, si no, el valor exacto.
    assert items == [
        ("001", "'001"),
        ("3.14", "3.14159"),
        ("1,500", "1,500"),
        ("=no es fórmula", "'=no es fórmula"),
        ("Sí", "Sí"),
    ]
    for i, (_, value) in enumerate(items):
        apply(client, wb, typed(s1, (i, 0, value)))
    cells = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/cells?r0=0&c0=0&r1=4&c1=0").json()["cells"]
    assert [x["v"] for x in cells] == [
        {"t": "s", "v": "001"},
        {"t": "n", "v": 3.14159},
        {"t": "n", "v": 1500},
        {"t": "s", "v": "=no es fórmula"},
        {"t": "s", "v": "Sí"},
    ]
    assert invalid(client, wb, s1)["cells"] == []


def test_dates_times_text_length_bounds_from_cells_and_custom_formulas(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        rule(s1, [(0, 0, 9, 0)], "date", op="between", f1="01/01/2026", f2="31/12/2026"),
        rule(s1, [(0, 1, 9, 1)], "time", op="between", f1="9:00", f2="17:00"),
        rule(s1, [(0, 2, 9, 2)], "length", op="le", f1="3"),
        rule(s1, [(0, 3, 9, 3)], "whole", op="ge", f1="=$H$1"),
        rule(s1, [(1, 5, 9, 5)], "custom", f1="F2>E2", at=(1, 5)),
    )
    apply(client, wb, typed(s1, (0, 0, "15/06/2026"), (0, 1, "10:30"), (0, 2, "abc"), (0, 3, "-3")))
    for r, c, value in ((1, 0, "01/01/2027"), (1, 1, "18:00"), (1, 2, "abcd"), (2, 2, "1234")):
        rejected(client, wb, typed(s1, (r, c, value)))
    # Un límite que lee una celda: si está vacía y se omiten los blancos, no limita (como Excel).
    apply(client, wb, put(s1, (0, 7, "5")))
    rejected(client, wb, typed(s1, (1, 3, "4")))
    apply(client, wb, typed(s1, (1, 3, "6")))
    apply(client, wb, put(s1, (0, 7, "")))
    apply(client, wb, typed(s1, (2, 3, "-100")))
    apply(client, wb, rule(s1, [(0, 3, 9, 3)], "whole", op="ge", f1="=$H$1", allow_blank=False))
    rejected(client, wb, typed(s1, (3, 3, "-100")))
    rejected(client, wb, typed(s1, (3, 3, "")))  # sin «Omitir blancos», borrar con el editor tampoco vale
    # Fórmula personalizada con referencias relativas: en cada celda, como si se copiara a ella.
    apply(client, wb, put(s1, (2, 4, "10")))
    rejected(client, wb, typed(s1, (2, 5, "5")))
    apply(client, wb, typed(s1, (2, 5, "20")))
    assert rule_at(client, wb, s1, 5, 5)["f1"] == "=F6>E6"
    assert rule_at(client, wb, s1, 0, 5) is None


def test_rules_are_written_from_the_active_cell_and_merge_when_they_are_the_same(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, rule(s1, [(1, 1, 2, 1)], "custom", f1="=B2>A2", at=(1, 1)))
    apply(client, wb, rule(s1, [(3, 1, 4, 1)], "custom", f1="=b5>a5", at=(4, 1)))  # misma regla, desde B5
    (only,) = rules_of(client, wb, s1)
    assert only["ranges"] == [[1, 1, 4, 1]] and only["f1"] == "=B2>A2"
    assert rule_at(client, wb, s1, 3, 1)["f1"] == "=B4>A4" and rule_at(client, wb, s1, 3, 1)["ranges"] == [[1, 1, 4, 1]]
    # Desde la primera fila, «la celda de arriba» da la vuelta a la hoja (como Excel) y la regla no se rompe.
    apply(client, wb, rule(s1, [(0, 3, 0, 3)], "custom", f1="=D1<>D2", at=(1, 3)))
    assert rules_of(client, wb, s1)[1]["f1"] == f"=D{MAX_ROWS}<>D1"
    assert rule_at(client, wb, s1, 0, 3)["f1"] == f"=D{MAX_ROWS}<>D1"


def test_a_new_rule_takes_its_cells_from_the_old_one_and_clear_all_with_undo(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, rule(s1, [(0, 0, 2, 2)], "whole", op="gt", f1="0", input_title="Cantidad"))
    res = apply(client, wb, rule(s1, [(1, 1, 1, 1)], "list", f1="a,b"))
    first, second = res["sheets"][0]["validations"]
    assert first["ranges"] == [[0, 0, 0, 2], [1, 0, 1, 0], [1, 2, 1, 2], [2, 0, 2, 2]]
    assert first["input_title"] == "Cantidad" and second["ranges"] == [[1, 1, 1, 1]]
    before = rules_of(client, wb, s1)
    cleared = apply(client, wb, drop(s1, (0, 0, 5, 5)))
    assert cleared["sheets"][0]["validations"] == []
    apply(client, wb, *cleared["inverse"], kind="undo")
    assert rules_of(client, wb, s1) == before
    # Quitar donde no hay reglas no es un cambio (no sube la revisión).
    revision = apply(client, wb, drop(s1, (20, 20, 21, 21)))["revision"]
    assert revision == apply(client, wb, drop(s1, (20, 20, 21, 21)))["revision"]


def test_rules_move_with_inserted_and_deleted_rows_and_columns(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Otra"})["new_sheet"]
    apply(
        client,
        wb,
        rule(s1, [(1, 1, 4, 1)], "list", f1="=$E$1:$E$3"),
        rule(s1, [(0, 3, MAX_ROWS - 1, 3)], "decimal", op="gt", f1="0"),  # la columna D completa
        rule(s1, [(1, 5, 2, 5)], "custom", f1="=F2>E2"),
        rule(s2, [(0, 0, 0, 0)], "list", f1="='Hoja 1'!$E$1:$E$3"),
    )
    res = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    listed, column, custom = rules_of(client, wb, s1)
    assert listed["ranges"] == [[3, 1, 6, 1]] and listed["f1"] == "=$E$3:$E$5"
    assert column["ranges"] == [[0, 3, MAX_ROWS - 1, 3]]
    assert custom["ranges"] == [[3, 5, 4, 5]] and custom["f1"] == "=F4>E4"
    assert rules_of(client, wb, s2)[0]["f1"] == "='Hoja 1'!$E$3:$E$5"
    apply(client, wb, *res["inverse"], kind="undo")
    assert rules_of(client, wb, s1)[0]["ranges"] == [[1, 1, 4, 1]]
    assert rules_of(client, wb, s2)[0]["f1"] == "='Hoja 1'!$E$1:$E$3"
    # Insertar dentro la agranda; eliminar su primera fila la encoge (y su fórmula sigue en su primera celda).
    apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 2, "count": 1})
    assert rules_of(client, wb, s1)[2]["ranges"] == [[1, 5, 3, 5]]
    apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 1, "count": 1})
    listed, _, custom = rules_of(client, wb, s1)
    assert listed["ranges"] == [[1, 1, 4, 1]] and listed["f1"] == "=$E$1:$E$3"
    assert custom["ranges"] == [[1, 5, 2, 5]] and custom["f1"] == "=F2>E2"
    # Una columna antes las mueve; eliminar sus celdas las quita.
    apply(client, wb, {"type": "insert_cols", "sheet": s1, "at": 0, "count": 1})
    listed, column, custom = rules_of(client, wb, s1)
    assert listed["ranges"] == [[1, 2, 4, 2]] and listed["f1"] == "=$F$1:$F$3" and column["ranges"][0][1] == 4
    assert custom["f1"] == "=G2>F2"
    res = apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 2, "count": 1})
    assert [x["ranges"] for x in rules_of(client, wb, s1)] == [[[0, 3, MAX_ROWS - 1, 3]], [[1, 5, 2, 5]]]
    apply(client, wb, *res["inverse"], kind="undo")
    assert len(rules_of(client, wb, s1)) == 3


def test_copy_fill_and_cut_carry_the_validation_like_excel(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Otra"})["new_sheet"]
    apply(
        client, wb, rule(s1, [(1, 0, 1, 0)], "list", f1="=$E$1:$E$3"), rule(s1, [(1, 1, 1, 1)], "custom", f1="=B2>A2")
    )
    fill = {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [1, 0, 1, 1], "dst": [2, 0, 5, 1], "fill": True}
    res = apply(client, wb, fill)
    listed, custom = rules_of(client, wb, s1)
    assert listed["ranges"] == [[1, 0, 5, 0]] and custom["ranges"] == [[1, 1, 5, 1]]  # rellenar extiende la regla
    assert rule_at(client, wb, s1, 4, 1)["f1"] == "=B5>A5"
    apply(client, wb, *res["inverse"], kind="undo")
    assert [x["ranges"] for x in rules_of(client, wb, s1)] == [[[1, 0, 1, 0]], [[1, 1, 1, 1]]]
    apply(client, wb, fill)
    # Pegar solo valores no toca la validación; pegar todo una celda sin regla se la quita (como Excel).
    copy = {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [10, 10, 10, 10], "dst": [3, 0, 3, 0]}
    apply(client, wb, {**copy, "what": "values"})
    assert rules_of(client, wb, s1)[0]["ranges"] == [[1, 0, 5, 0]]
    apply(client, wb, copy)
    assert rules_of(client, wb, s1)[0]["ranges"] == [[1, 0, 2, 0], [4, 0, 5, 0]]
    # A otra hoja: la misma regla (sus referencias sin hoja son de la hoja nueva, como al copiar fórmulas).
    apply(client, wb, {"type": "copy", "sheet": s2, "src_sheet": s1, "src": [1, 0, 1, 1], "dst": [0, 0, 0, 0]})
    other = rules_of(client, wb, s2)
    assert [x["ranges"] for x in other] == [[[0, 0, 0, 0]], [[0, 1, 0, 1]]] and other[1]["f1"] == "=B1>A1"
    # Mover: el origen la pierde y la fórmula sigue apuntando a las mismas celdas (las del bloque movido lo siguen).
    apply(client, wb, rule(s1, [(8, 1, 8, 1)], "custom", f1="=B9>$A$20"))
    cut = {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [8, 1, 8, 1], "dst": [8, 3, 8, 3], "cut": True}
    res = apply(client, wb, cut)
    moved = rule_at(client, wb, s1, 8, 3)
    assert rule_at(client, wb, s1, 8, 1) is None and moved["f1"] == "=D9>$A$20"
    apply(client, wb, *res["inverse"], kind="undo")
    assert rule_at(client, wb, s1, 8, 1)["f1"] == "=B9>$A$20" and rule_at(client, wb, s1, 8, 3) is None


def test_clear_all_also_removes_the_validation_but_clear_contents_does_not(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    clear = {"type": "clear", "sheet": s1}
    apply(client, wb, rule(s1, [(0, 0, MAX_ROWS - 1, 0)], "whole", op="gt", f1="0"), put(s1, (0, 0, "5"), (1, 0, "6")))
    # Borrar contenido (Supr) y borrar formatos no tocan la regla.
    apply(
        client,
        wb,
        {**clear, "range": [0, 0, 1, 0], "what": "contents"},
        {**clear, "range": [0, 0, 1, 0], "what": "formats"},
    )
    assert rules_of(client, wb, s1)[0]["ranges"] == [[0, 0, MAX_ROWS - 1, 0]]
    # Borrar todo sí la quita (Range.Clear de Excel), también de celdas vacías, con deshacer exacto.
    res = apply(client, wb, {**clear, "range": [2, 0, 4, 0], "what": "all"})
    assert rules_of(client, wb, s1)[0]["ranges"] == [[0, 0, 1, 0], [5, 0, MAX_ROWS - 1, 0]]
    apply(client, wb, *res["inverse"], kind="undo")
    assert rules_of(client, wb, s1)[0]["ranges"] == [[0, 0, MAX_ROWS - 1, 0]]
    # Con el filtro, solo de las filas que se ven; la columna entera de la cuadrícula vale por la columna completa.
    apply(
        client,
        wb,
        put(s1, (0, 1, "Clave"), *[(r, 1, "x" if r % 2 else "y") for r in range(1, 7)]),
        {"type": "filter", "sheet": s1, "range": [0, 1, 0, 1]},
        {
            "type": "filter_column",
            "sheet": s1,
            "col": 1,
            "criteria": {"kind": "values", "items": ["x"], "blanks": False},
        },
    )
    apply(client, wb, {**clear, "range": [0, 0, 999, 0], "what": "all", "visible": True})
    assert rules_of(client, wb, s1)[0]["ranges"] == [[2, 0, 2, 0], [4, 0, 4, 0], [6, 0, 6, 0]]
    apply(client, wb, {**clear, "range": [0, 0, 999, 0], "what": "all"})
    assert rules_of(client, wb, s1) == []


def test_renaming_deleting_and_copying_sheets_and_workbooks(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Otra"})["new_sheet"]
    apply(
        client,
        wb,
        put(s1, (0, 0, "a"), (1, 0, "b")),
        rule(s2, [(0, 0, 3, 0)], "list", f1="='Hoja 1'!$A$1:$A$3", input_message="Elige uno"),
    )
    apply(client, wb, {"type": "sheet_rename", "sheet": s1, "name": "Datos"})
    assert rules_of(client, wb, s2)[0]["f1"] == "=Datos!$A$1:$A$3"
    assert choices(client, wb, s2, 0, 0) == ["a", "b"]
    res = apply(client, wb, {"type": "sheet_delete", "sheet": s1})
    assert rules_of(client, wb, s2)[0]["f1"] == "=#REF!"
    assert choices(client, wb, s2, 0, 0) == []
    rejected(client, wb, typed(s2, (0, 0, "a")))
    apply(client, wb, *res["inverse"], kind="undo")
    assert rules_of(client, wb, s2)[0]["f1"] == "=Datos!$A$1:$A$3"
    copy_id = apply(client, wb, {"type": "sheet_duplicate", "sheet": s2})["new_sheet"]
    assert rules_of(client, wb, copy_id) == rules_of(client, wb, s2)
    book = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    copied = next(s for s in book["sheets"] if s["name"] == "Otra")
    assert copied["validations"][0]["input_message"] == "Elige uno"


def test_circles_are_capped(client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, rule(s1, [(0, 0, 9, 0)], "whole", op="lt", f1="0"), put(s1, *[(r, 0, str(r)) for r in range(8)]))
    assert len(invalid(client, wb, s1)["cells"]) == 8  # ninguno de 0 a 7 es menor que 0
    monkeypatch.setattr(validation, "MAX_INVALID", 3)
    out = invalid(client, wb, s1)
    assert out["cells"] == [[0, 0], [1, 0], [2, 0]] and out["truncated"] is True


@pytest.mark.parametrize(
    ("spec", "code", "field"),
    [
        ({"kind": "whole", "op": "gt", "f1": "1.5"}, "validation.invalid_value", "f1"),
        ({"kind": "length", "op": "gt", "f1": "-1"}, "validation.invalid_value", "f1"),
        ({"kind": "date", "op": "gt", "f1": "mañana"}, "validation.invalid_value", "f1"),
        ({"kind": "decimal", "op": "between", "f1": "10", "f2": "1"}, "validation.min_max", "f2"),
        ({"kind": "decimal", "op": "between", "f1": "1"}, "validation.missing_value", "f2"),
        ({"kind": "list", "f1": " , "}, "validation.missing_value", "f1"),
        ({"kind": "list", "f1": "x" * 256}, "validation.list_too_long", "f1"),
        ({"kind": "custom", "f1": "=SUMA(A1"}, "validation.invalid_formula", "f1"),
        ({"kind": "custom"}, "validation.missing_value", "f1"),
    ],
)
def test_rules_that_excel_would_not_accept_are_rejected(client, spec, code, field):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    error = apply(client, wb, rule(s1, [(0, 0, 0, 0)], **spec), status=422)["error"]
    assert (error["code"], error["field"]) == (code, field)


def test_limits_and_what_the_dialog_cleans(client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    res = apply(
        client,
        wb,
        rule(s1, [(0, 0, 0, 0)], "custom", f1="  a1>0 ", f2="sobra", input_title="  ", error_message=" ¡No! "),
        rule(s1, [(0, 1, 0, 1)], "any", f1="1", input_message="Solo un aviso"),
    )
    custom, anything = res["sheets"][0]["validations"]
    assert (custom["f1"], custom["f2"], custom["input_title"], custom["error_message"]) == ("=A1>0", None, None, "¡No!")
    assert anything["f1"] is None and anything["input_message"] == "Solo un aviso"
    apply(client, wb, typed(s1, (0, 1, "lo que sea")))
    monkeypatch.setattr(validation, "MAX_RULES", 2)
    error = apply(client, wb, rule(s1, [(5, 5, 5, 5)], "list", f1="a"), status=422)["error"]
    assert error["code"] == "sheet.validation_too_complex"
    assert apply(client, wb, rule(s1, [(0, 0, 0, 0)], "custom", f1="=A1>1"), status=200)


def test_viewers_read_rules_but_cannot_change_them_and_other_orgs_see_nothing(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, rule(s1, [(0, 0, 3, 0)], "list", f1="a,b"))
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert choices(viewer, wb, s1, 0, 0) == ["a", "b"] and rule_at(viewer, wb, s1, 0, 0)["kind"] == "list"
    body = {"ops": [drop(s1, (0, 0, 3, 0))]}
    assert viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body).status_code == 403
    other = make_client()
    other.register("beto@example.com")
    for path in ("validation?r=0&c=0", "validation/list?r=0&c=0", "validation/invalid"):
        assert other.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/{path}").status_code == 404
    assert other.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body).status_code == 404


def test_geometry_subtract_and_coalesce():
    hole = Rect(1, 1, 1, 1)
    assert validation.subtract(Rect(0, 0, 2, 2), hole) == [
        Rect(0, 0, 0, 2),
        Rect(2, 0, 2, 2),
        Rect(1, 0, 1, 0),
        Rect(1, 2, 1, 2),
    ]
    assert validation.subtract(Rect(5, 5, 6, 6), hole) == [Rect(5, 5, 6, 6)]
    assert validation.coalesce([Rect(3, 0, 5, 0), Rect(0, 0, 2, 0), Rect(0, 1, 5, 1)]) == [Rect(0, 0, 5, 1)]
    assert validation.coalesce([Rect(0, 0, 0, 0), Rect(2, 0, 2, 0)]) == [Rect(0, 0, 0, 0), Rect(2, 0, 2, 0)]
    assert validation.rebase("=A1+$B$1", -1, 0, ".") == f"=A{MAX_ROWS}+$B$1"
    assert validation.rebase(f"=A{MAX_ROWS}+$B$1", 1, 0, ".") == "=A1+$B$1"
    assert validation.rebase("10", 5, 5, ".") == "10"
