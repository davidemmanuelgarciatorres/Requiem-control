"""REQUIEM Spreadsheet — fase 4: filtro avanzado (Datos → Avanzadas), con las reglas que documenta Microsoft.

Rango de criterios con títulos; filas = «O», celdas de una fila = «Y»; texto sin operador = «empieza con»; `="=x"` =
exacto; criterio calculado (fórmula bajo un título que no es de la lista); solo registros únicos; filtrar en el lugar
(queda como el filtro de la hoja, sin botones) o copiar a otro lugar (valores y formato).
"""

from tests.test_spreadsheet import apply, cells, new_book, put

LIST = [
    ("Tipo", "Vendedor", "Ventas"),
    ("Bebidas", "Suyama", "5122"),
    ("Carne", "Davolio", "450"),
    ("Alimentos", "Buchanan", "6328"),
    ("Alimentos", "Davolio", "6544"),
    ("Bebidas", "David", "300"),
    ("Carne", "davolio", "450"),
]
TOP = 5  # la lista empieza en A6 (fila 5): los criterios van arriba, en A1:C3 (como en los ejemplos de Excel)
LIST_RANGE = [TOP, 0, TOP + len(LIST) - 1, 2]


def book(client):
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, *[(TOP + r, c, v) for r, row in enumerate(LIST) for c, v in enumerate(row)]))
    return wb, s1


def criteria(sheet, *rows):
    """Escribe el rango de criterios desde A1 (la primera fila son los títulos)."""
    return put(sheet, *[(r, c, v) for r, row in enumerate(rows) for c, v in enumerate(row) if v != ""])


def adv(sheet, crit=None, **extra):
    return {"type": "advanced_filter", "sheet": sheet, "range": LIST_RANGE, "criteria": crit, **extra}


def shown(state):
    r0, _, r1, _ = state["range"]
    hidden = {r for a, b in state["hidden"] for r in range(a, b + 1)}
    return [r for r in range(r0 + 1, r1 + 1) if r not in hidden]


def state_of(client, wb, sheet):
    book_ = client.get(f"/api/workbooks/{wb['id']}").json()
    return next(s for s in book_["sheets"] if s["id"] == sheet)["auto_filter"]


def text_at(client, wb, sheet, rect):
    got = cells(client, wb, sheet, rect)
    r0, c0, r1, c1 = rect
    return [[(got.get((r, c)) or {}).get("i") for c in range(c0, c1 + 1)] for r in range(r0, r1 + 1)]


# --------------------------------------------------------------------------- en el lugar


def test_in_place_and_within_a_row_or_between_rows_with_undo(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    # «Y»: Alimentos con ventas > 6000.
    apply(client, wb, criteria(s1, ("Tipo", "Vendedor", "Ventas"), ("Alimentos", "", ">6000")))
    res = apply(client, wb, adv(s1, [0, 0, 1, 2]))
    state = res["sheets"][0]["auto_filter"]
    assert shown(state) == [8, 9]
    assert state["advanced"] == {"criteria": [0, 0, 1, 2], "criteria_sheet": None, "unique": False, "lost": False}
    assert state["columns"] == {} and state["range"] == LIST_RANGE
    assert res["info"]["advanced"] == {"shown": 2, "total": 6}
    assert res["inverse"] == [{"type": "filter_restore", "sheet": s1, "state": None}]
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "filter"
    # «O»: Bebidas, o el vendedor empieza con «Davolio» (sin distinguir mayúsculas).
    apply(client, wb, criteria(s1, ("Tipo", "Vendedor", "Ventas"), ("Bebidas", "", ""), ("", "Davolio", "")))
    apply(client, wb, put(s1, (1, 2, "")))
    res = apply(client, wb, adv(s1, [0, 0, 2, 2]))
    assert shown(res["sheets"][0]["auto_filter"]) == [6, 7, 9, 10, 11]
    # Deshacer vuelve al filtro anterior.
    apply(client, wb, *res["inverse"], kind="undo")
    assert shown(state_of(client, wb, s1)) == [8, 9]
    # Un filtro avanzado no tiene botones: no acepta criterios por columna.
    bad = apply(
        client, wb, {"type": "filter_column", "sheet": s1, "col": 0, "criteria": {"kind": "values"}}, status=422
    )
    assert bad["error"]["code"] == "sheet.filter_advanced"
    # Poner el filtro automático lo reemplaza (vuelven a verse todas las filas).
    res = apply(client, wb, {"type": "filter", "sheet": s1, "range": [TOP, 0, TOP, 0]})
    assert res["sheets"][0]["auto_filter"] == {"range": LIST_RANGE, "columns": {}, "hidden": []}


def test_begins_with_exact_operators_blanks_and_wildcards(client):
    client.register("ana@example.com")
    wb, s1 = book(client)

    def only(*rows):
        apply(client, wb, {"type": "clear", "sheet": s1, "range": [0, 0, 3, 3], "what": "all"})
        apply(client, wb, criteria(s1, *rows))
        n = len(rows) - 1
        return shown(apply(client, wb, adv(s1, [0, 0, n, len(rows[0]) - 1]))["sheets"][0]["auto_filter"])

    assert only(("Vendedor",), ("Dav",)) == [7, 9, 10, 11]  # empieza con
    assert only(("Vendedor",), ('="=David"',)) == [10]  # exacto (la fórmula da el texto «=David»)
    assert only(("Vendedor",), ("'=davolio",)) == [7, 9, 11]  # «=» con texto: igual (sin distinguir mayúsculas)
    assert only(("Vendedor",), ("=Davolio",)) == []  # una fórmula con error (#¿NOMBRE?) no deja pasar ninguna
    assert only(("Vendedor",), ("<>Davolio",)) == [6, 8, 10]
    assert only(("Vendedor",), ("?u*",)) == [6, 8]  # comodines: segunda letra «u»
    assert only(("Ventas",), ("450",)) == [7, 11]  # un número: los iguales
    assert only(("Ventas", "Ventas"), (">=450", "<5200")) == [6, 7, 11]  # dos condiciones en la misma columna
    assert only(("tipo",), ("carne",)) == [7, 11]  # los títulos se comparan sin mayúsculas
    # «=» solo: celdas vacías; «<>» solo: con algo.
    apply(client, wb, put(s1, (TOP + 2, 1, "")))
    assert only(("Vendedor",), ("=",)) == [7]
    assert only(("Vendedor",), ("<>",)) == [6, 8, 9, 10, 11]
    # Una fila de condiciones vacía deja pasar todo (como en Excel).
    assert only(("Tipo",), ("Carne",), ("",)) == [6, 7, 8, 9, 10, 11]


def test_computed_criteria_and_label_errors(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    # Fórmula bajo un título que no es de la lista, escrita para la primera fila de datos (C7).
    apply(client, wb, put(s1, (0, 4, "Arriba del promedio"), (1, 4, "=C7>AVERAGE($C$7:$C$12)")))
    res = apply(client, wb, adv(s1, [0, 4, 1, 4]))
    assert shown(res["sheets"][0]["auto_filter"]) == [6, 8, 9]
    # Bajo un título vacío también, y se combina («Y») con condiciones normales.
    apply(client, wb, put(s1, (0, 4, ""), (0, 3, "Tipo"), (1, 3, "Alimentos")))
    res = apply(client, wb, adv(s1, [0, 3, 1, 4]))
    assert shown(res["sheets"][0]["auto_filter"]) == [8, 9]
    # Un título que no es de la lista con un valor (no una fórmula) es un error, sin cambiar nada.
    apply(client, wb, put(s1, (0, 4, "Región"), (1, 4, "Norte")))
    bad = apply(client, wb, adv(s1, [0, 3, 1, 4]), status=422)
    assert bad["error"]["code"] == "sheet.criteria_label" and bad["error"]["label"] == "Región"
    assert shown(state_of(client, wb, s1)) == [8, 9]
    # Los criterios no pueden encimarse con la lista.
    bad = apply(client, wb, adv(s1, [TOP, 0, TOP + 1, 2]), status=422)
    assert bad["error"]["code"] == "sheet.criteria_overlap"


def test_unique_records_and_no_criteria(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    # Sin criterios y sin únicos no oculta nada; con únicos, la fila 12 repite la 8 (sin distinguir mayúsculas).
    res = apply(client, wb, adv(s1, None))
    assert shown(res["sheets"][0]["auto_filter"]) == [6, 7, 8, 9, 10, 11]
    res = apply(client, wb, adv(s1, None, unique=True))
    state = res["sheets"][0]["auto_filter"]
    assert shown(state) == [6, 7, 8, 9, 10] and state["advanced"]["unique"] is True
    # Con criterios: los únicos de las filas que pasan.
    apply(client, wb, criteria(s1, ("Tipo",), ("Carne",)))
    assert shown(apply(client, wb, adv(s1, [0, 0, 1, 0], unique=True))["sheets"][0]["auto_filter"]) == [7]


def test_reapply_clear_and_structure_changes(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    apply(client, wb, criteria(s1, ("Ventas",), (">6000",)))
    apply(client, wb, adv(s1, [0, 0, 1, 0]))
    # Cambiar los datos no vuelve a filtrar; «Volver a aplicar» sí (y toma las filas nuevas de justo debajo).
    apply(client, wb, put(s1, (TOP + 2, 2, "7000"), (TOP + 7, 0, "Carne"), (TOP + 7, 2, "9000")))
    assert shown(state_of(client, wb, s1)) == [8, 9]
    res = apply(client, wb, {"type": "filter_apply", "sheet": s1})
    state = res["sheets"][0]["auto_filter"]
    assert state["range"] == [TOP, 0, TOP + 7, 2] and shown(state) == [7, 8, 9, 12]
    assert res["info"]["advanced"] == {"shown": 4, "total": 7}
    # Insertar filas arriba mueve la lista y los criterios.
    apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    state = state_of(client, wb, s1)
    assert state["advanced"]["criteria"] == [2, 0, 3, 0] and shown(state) == [9, 10, 11, 14]
    apply(client, wb, put(s1, (3, 0, ">8000")))
    assert shown(apply(client, wb, {"type": "filter_apply", "sheet": s1})["sheets"][0]["auto_filter"]) == [14]
    # Eliminar los títulos de los criterios los pierde: las filas siguen ocultas, pero ya no se puede volver a aplicar.
    res = apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 2, "count": 1})
    state = res["sheets"][0]["auto_filter"]
    assert state["advanced"]["lost"] is True and state["advanced"]["criteria"] is None and shown(state) == [13]
    bad = apply(client, wb, {"type": "filter_apply", "sheet": s1}, status=422)
    assert bad["error"]["code"] == "sheet.criteria_lost"
    apply(client, wb, *res["inverse"], kind="undo")
    assert state_of(client, wb, s1)["advanced"]["criteria"] == [2, 0, 3, 0]
    # «Borrar» quita el filtro avanzado (se ve todo); deshacer lo devuelve.
    res = apply(client, wb, {"type": "filter_apply", "sheet": s1, "clear": True})
    assert res["sheets"][0]["auto_filter"] == {}
    apply(client, wb, *res["inverse"], kind="undo")
    assert shown(state_of(client, wb, s1)) == [14]


def test_criteria_on_another_sheet_follow_its_rows(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Criterios"})["new_sheet"]
    apply(client, wb, criteria(s2, ("Vendedor",), ("Davolio",)))
    res = apply(client, wb, adv(s1, [0, 0, 1, 0], criteria_sheet=s2))
    state = state_of(client, wb, s1)
    assert state["advanced"]["criteria_sheet"] == s2 and shown(state) == [7, 9, 11]
    # Insertar filas en la hoja de los criterios los mueve (y deshacer los devuelve).
    res = apply(client, wb, {"type": "insert_rows", "sheet": s2, "at": 0, "count": 3})
    assert state_of(client, wb, s1)["advanced"]["criteria"] == [3, 0, 4, 0]
    assert s1 in res["refetch"] or any(s["id"] == s1 for s in res["sheets"])
    assert shown(apply(client, wb, {"type": "filter_apply", "sheet": s1})["sheets"][0]["auto_filter"]) == [7, 9, 11]
    apply(client, wb, *res["inverse"], kind="undo")
    assert state_of(client, wb, s1)["advanced"]["criteria"] == [0, 0, 1, 0]
    # Si se elimina la hoja de los criterios, ya no se puede volver a aplicar.
    apply(client, wb, {"type": "sheet_delete", "sheet": s2})
    bad = apply(client, wb, {"type": "filter_apply", "sheet": s1}, status=422)
    assert bad["error"]["code"] == "sheet.criteria_lost"


# --------------------------------------------------------------------------- copiar a otro lugar


def test_copy_all_columns_values_and_formats_with_undo(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    apply(
        client,
        wb,
        put(s1, (TOP + 4, 2, "=6000+544")),
        {"type": "style", "sheet": s1, "ranges": [[TOP + 4, 2, TOP + 4, 2]], "patch": {"b": True}},
        criteria(s1, ("Tipo",), ("Alimentos",)),
    )
    res = apply(client, wb, adv(s1, [0, 0, 1, 0], action="copy", copy_to=[0, 5, 0, 5]))
    assert res["info"]["advanced"] == {"shown": 2, "total": 6, "range": [0, 5, 2, 7]}
    assert text_at(client, wb, s1, (0, 5, 3, 7)) == [
        ["Tipo", "Vendedor", "Ventas"],
        ["Alimentos", "Buchanan", "6328"],
        ["Alimentos", "Davolio", "6544"],  # la fórmula se copia como su resultado
        [None, None, None],
    ]
    got = cells(client, wb, s1, (2, 7, 2, 7))[(2, 7)]
    assert got["s"]["b"] is True and got["v"] == {"t": "n", "v": 6544}
    assert state_of(client, wb, s1) == {}  # copiar no filtra la lista
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "cells"
    apply(client, wb, *res["inverse"], kind="undo")
    assert text_at(client, wb, s1, (0, 5, 2, 7)) == [[None] * 3] * 3


def test_copy_chosen_columns_unique_values_overwrite_and_limits(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    # Solo las columnas de los títulos del destino, en ese orden; únicos según esas columnas.
    apply(client, wb, put(s1, (0, 5, "Ventas"), (0, 6, "tipo")))
    apply(client, wb, adv(s1, None, action="copy", copy_to=[0, 5, 0, 6], unique=True))
    assert text_at(client, wb, s1, (0, 5, 6, 6)) == [
        ["Ventas", "tipo"],
        ["5122", "Bebidas"],
        ["450", "Carne"],
        ["6328", "Alimentos"],
        ["6544", "Alimentos"],
        ["300", "Bebidas"],
        [None, None],
    ]
    # Otra vez: el destino ya tiene datos debajo → hay que confirmar; con menos filas, las de antes se borran.
    apply(client, wb, criteria(s1, ("Ventas",), (">6000",)))
    again = adv(s1, [0, 0, 1, 0], action="copy", copy_to=[0, 5, 0, 5])
    bad = apply(client, wb, again, status=422)
    assert bad["error"]["code"] == "sheet.extract_not_empty"
    apply(client, wb, {**again, "overwrite": True})
    assert text_at(client, wb, s1, (0, 5, 5, 6)) == [
        ["Ventas", "tipo"],  # una celda con título: los títulos seguidos a su derecha
        ["6328", "Alimentos"],
        ["6544", "Alimentos"],
        [None, None],
        [None, None],
        [None, None],
    ]
    # Un título del destino que no es de la lista.
    apply(client, wb, put(s1, (0, 9, "Región")))
    bad = apply(client, wb, adv(s1, None, action="copy", copy_to=[0, 9, 0, 9]), status=422)
    assert bad["error"]["code"] == "sheet.extract_label"
    # Un destino de varias filas tiene que alcanzar.
    bad = apply(client, wb, adv(s1, None, action="copy", copy_to=[20, 0, 22, 2]), status=422)
    assert bad["error"]["code"] == "sheet.extract_full" and bad["error"]["needed"] == 7
    # El destino no puede encimarse con la lista.
    bad = apply(client, wb, adv(s1, None, action="copy", copy_to=[TOP + 1, 1, TOP + 1, 1]), status=422)
    assert bad["error"]["code"] == "sheet.extract_overlap"
    # Filtrar en el lugar no lleva destino.
    assert apply(client, wb, adv(s1, None, copy_to=[0, 9, 0, 9]), status=422)["error"]["code"]


def test_copy_from_another_sheet_into_the_active_one(client):
    client.register("ana@example.com")
    wb, s1 = book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Resumen"})["new_sheet"]
    apply(client, wb, criteria(s2, ("Vendedor",), ("Dav",)))
    op = {
        "type": "advanced_filter",
        "sheet": s2,
        "list_sheet": s1,
        "range": [TOP + 2, 1, TOP + 2, 1],  # una celda: el bloque de datos que la rodea
        "criteria": [0, 0, 1, 0],
        "action": "copy",
        "copy_to": [3, 0, 3, 0],
    }
    apply(client, wb, op)
    assert text_at(client, wb, s2, (3, 0, 8, 1)) == [
        ["Tipo", "Vendedor"],
        ["Carne", "Davolio"],
        ["Alimentos", "Davolio"],
        ["Bebidas", "David"],
        ["Carne", "davolio"],
        [None, None],
    ]
    assert state_of(client, wb, s1) == {} and state_of(client, wb, s2) == {}
