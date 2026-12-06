"""REQUIEM Spreadsheet — fase 4: ordenar (Datos → Ordenar, Inicio → Ordenar y filtrar), como Excel.

Ordenar es una operación del libro con deshacer: las filas (o columnas) cambian de lugar completas, con su formato;
las fórmulas se ajustan como al copiar; lo oculto no se mueve. La inversa es otra permutación (ocupa poco).
"""

import pytest

from app.sheets.refs import MAX_ROWS
from app.sheets.sorting import Key, Line, order, text_key, value_key
from tests.test_billing import org_id
from tests.test_spreadsheet import apply, cells, new_book, put


def sort(sheet, rng, *keys, **opts):
    return {"type": "sort", "sheet": sheet, "range": rng, "keys": list(keys), **opts}


def key(index, **opts):
    return {"index": index, **opts}


def column(client, wb, sheet, c, r0=0, r1=30):
    got = cells(client, wb, sheet, (r0, c, r1, c))
    return [got[(r, c)]["i"] if (r, c) in got else None for r in range(r0, r1 + 1)]


def region(client, wb, sheet, rect, status=200, expand=True):
    r0, c0, r1, c1 = rect
    r = client.get(
        f"/api/workbooks/{wb['id']}/sheets/{sheet}/region?r0={r0}&c0={c0}&r1={r1}&c1={c1}"
        f"&expand={'true' if expand else 'false'}"
    )
    assert r.status_code == status, r.text
    return r.json()


def texts(items, **opts):
    return sorted(items, key=lambda s: text_key(s, **opts))


# --------------------------------------------------------------------------- el orden de Excel


def test_text_order_like_excel():
    # Carácter por carácter: «A100» va antes que «A11».
    assert texts(["A11", "A100", "A1", "a2"]) == ["A1", "A100", "A11", "a2"]
    # Signos y espacio, luego dígitos, luego letras.
    assert texts(["b", "1", "!", " a", "#"]) == [" a", "!", "#", "1", "b"]
    # La letra con acento va después de la misma sin acento y antes de la siguiente.
    assert texts(["ezra", "éclair", "eclair", "Éa"]) == ["Éa", "eclair", "éclair", "ezra"]
    # En español la ñ es una letra entre la n y la o; en inglés es una n con tilde.
    assert texts(["oso", "ñandú", "nz", "nube"]) == ["nube", "nz", "ñandú", "oso"]
    assert texts(["oso", "ñandú", "nz", "nube"], spanish=False) == ["ñandú", "nube", "nz", "oso"]
    # El guion y el apóstrofo no cuentan; si es lo único distinto, va primero el que no lo tiene.
    assert texts(["cop", "co-op", "coop"]) == ["coop", "co-op", "cop"]
    # Sin distinguir mayúsculas empatan (y conservan su orden); distinguiéndolas, la minúscula va primero.
    assert texts(["B", "a", "A", "b"]) == ["a", "A", "B", "b"]
    assert texts(["B", "a", "A", "b"], case_sensitive=True) == ["a", "A", "b", "B"]
    assert text_key("Árbol") != text_key("arbol") and text_key("ÁRBOL")[0] == text_key("arbol")[0]


def _lines(values):
    out = []
    for i, v in enumerate(values):
        line = Line(i)
        if v is not None:
            line.cells[0] = type("X", (), {"value": v, "style": None})()
        out.append(line)
    return out


MIXED = [
    {"t": "n", "v": 3},
    {"t": "s", "v": "b"},
    {"t": "b", "v": True},
    {"t": "e", "v": "#N/A"},
    None,
    {"t": "n", "v": 1},
    {"t": "s", "v": "a"},
    {"t": "b", "v": False},
    {"t": "e", "v": "#DIV/0!"},
]


def test_value_order_numbers_text_logical_errors_and_blanks_always_last():
    asc = [ln.index for ln in order(_lines(MIXED), [Key(0)])]
    assert asc == [5, 0, 6, 1, 7, 2, 3, 8, 4]  # 1, 3, a, b, FALSO, VERDADERO, errores (en su orden), vacía
    desc = [ln.index for ln in order(_lines(MIXED), [Key(0, descending=True)])]
    assert desc == [3, 8, 2, 7, 1, 6, 0, 5, 4]  # errores, VERDADERO, FALSO, b, a, 3, 1 y la vacía al final
    assert value_key(None) is None and value_key({"t": "s", "v": ""}) is not None  # ="" es texto, no vacía


def test_custom_list_and_several_levels():
    months = ("enero", "febrero", "marzo", "abril")
    vals = [{"t": "s", "v": v} for v in ["Marzo", "otro", "enero", "abril", "Febrero", "alfa"]]
    got = [ln.index for ln in order(_lines(vals), [Key(0, order=months)])]
    assert got == [2, 4, 0, 3, 5, 1]  # enero, febrero, marzo, abril y luego lo que no está, en orden normal
    got = [ln.index for ln in order(_lines(vals), [Key(0, order=months, descending=True)])]
    assert got == [3, 0, 4, 2, 1, 5]  # la lista al revés; lo demás también al revés y después


# --------------------------------------------------------------------------- en el libro


def sales_book(client):
    """A1:E7 con encabezados: producto, categoría, precio, fecha y una fórmula de la misma fila."""
    wb, s1 = new_book(client)
    rows = [
        ("Producto", "Categoría", "Precio", "Fecha", "Doble"),
        ("Martillo", "Herramienta", "120", "15/01/2026", "=C2*2"),
        ("Pinza", "Herramienta", "85", "03/02/2026", "=C3*2"),
        ("Clavos", "Material", "", "20/12/2025", "=C4*2"),
        ("Ñandú", "Otro", "40", "01/01/2026", "=C5*2"),
        ("nube", "Material", "300", "28/02/2026", "=C6*2"),
        ("árbol", "Otro", "40", "02/01/2026", "=C7*2"),
    ]
    apply(client, wb, put(s1, *[(r, c, v) for r, row in enumerate(rows) for c, v in enumerate(row)]))
    apply(
        client,
        wb,
        {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 4]], "patch": {"b": True}},
        {"type": "style", "sheet": s1, "ranges": [[2, 0, 2, 0]], "patch": {"bg": "#FF0000"}},
        {"type": "style", "sheet": s1, "ranges": [[5, 0, 5, 0]], "patch": {"bg": "#FF0000"}},
        put(s1, (0, 6, "=C2"), (1, 6, "=SUMA(C2:C7)")),
    )
    return wb, s1


def snapshot(client, wb, sheet):
    return {k: (v["i"], v["s"]) for k, v in cells(client, wb, sheet).items()}


def test_sort_with_header_moves_whole_rows_adjusts_formulas_and_undoes_exactly(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    before = snapshot(client, wb, s1)
    res = apply(client, wb, sort(s1, [0, 0, 6, 4], key(2), header=True))
    assert res["info"] == {"moved": 5}
    # Por precio de menor a mayor; los empates (40) conservan su orden y la celda vacía va al final.
    assert column(client, wb, s1, 0, 0, 6) == ["Producto", "Ñandú", "árbol", "Pinza", "Martillo", "nube", "Clavos"]
    assert column(client, wb, s1, 4, 0, 6) == ["Doble", "=C2*2", "=C3*2", "=C4*2", "=C5*2", "=C6*2", "=C7*2"]
    got = cells(client, wb, s1)
    assert got[(1, 4)]["v"] == {"t": "n", "v": 80} and got[(6, 4)]["v"] == {"t": "n", "v": 0}
    # El formato viaja con la celda (el relleno de Pinza); el encabezado no se mueve.
    assert got[(3, 0)]["s"] == {"bg": "#FF0000"} and got[(0, 0)]["s"] == {"b": True}
    assert got[(1, 3)]["s"]["nf"] == "dd/mm/yyyy" and got[(1, 3)]["v"] == {"t": "n", "v": 46023}
    # Las fórmulas de fuera no cambian, pero se recalculan con lo que ahora hay en esas celdas.
    assert got[(0, 6)]["i"] == "=C2" and got[(0, 6)]["v"] == {"t": "n", "v": 40}
    assert got[(1, 6)]["v"] == {"t": "n", "v": 585}
    # La inversa es otra permutación: deshacer y rehacer son exactos.
    assert [op["type"] for op in res["inverse"]] == ["permute"]
    undo = apply(client, wb, *res["inverse"], kind="undo")
    assert snapshot(client, wb, s1) == before
    apply(client, wb, *undo["inverse"], kind="redo")
    assert column(client, wb, s1, 0, 0, 6)[1:3] == ["Ñandú", "árbol"]
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert [h["kind"] for h in history[:3]] == ["redo", "undo", "cells"]


def test_several_levels_descending_dates_and_already_sorted(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    apply(client, wb, sort(s1, [0, 0, 6, 4], key(1), key(3, descending=True), header=True))
    assert column(client, wb, s1, 0, 1, 6) == ["Pinza", "Martillo", "nube", "Clavos", "árbol", "Ñandú"]
    # Ordenar lo que ya está en orden no es un cambio: misma revisión, nada que deshacer.
    rev = client.get(f"/api/workbooks/{wb['id']}").json()["revision"]
    res = apply(client, wb, sort(s1, [0, 0, 6, 4], key(1), key(3, descending=True), header=True))
    assert res["revision"] == rev and res["inverse"] == [] and res["info"] == {"moved": 0}
    # Texto con acentos y ñ (libro en español), y distinguiendo mayúsculas.
    apply(client, wb, sort(s1, [1, 0, 6, 4], key(0)))
    assert column(client, wb, s1, 0, 1, 6) == ["árbol", "Clavos", "Martillo", "nube", "Ñandú", "Pinza"]


def test_by_color_custom_list_case_and_left_to_right(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    apply(client, wb, sort(s1, [0, 0, 6, 4], key(0, by="fill", color="#ff0000"), header=True))
    assert column(client, wb, s1, 0, 1, 6) == ["Pinza", "nube", "Martillo", "Clavos", "Ñandú", "árbol"]
    apply(client, wb, sort(s1, [0, 0, 6, 4], key(0, by="fill", color="#FF0000", descending=True), header=True))
    assert column(client, wb, s1, 0, 1, 6) == ["Martillo", "Clavos", "Ñandú", "árbol", "Pinza", "nube"]
    apply(client, wb, sort(s1, [0, 0, 6, 4], key(1, order=["Otro", "Material", "Herramienta"]), header=True))
    assert column(client, wb, s1, 1, 1, 6) == ["Otro", "Otro", "Material", "Material", "Herramienta", "Herramienta"]
    # Distinguir mayúsculas: minúscula primero.
    wb2, s2 = new_book(client, "Letras")
    apply(client, wb2, put(s2, (0, 0, "B"), (1, 0, "a"), (2, 0, "A"), (3, 0, "b")))
    apply(client, wb2, sort(s2, [0, 0, 3, 0], key(0), case_sensitive=True))
    assert column(client, wb2, s2, 0, 0, 3) == ["a", "A", "b", "B"]
    # De izquierda a derecha: se mueven columnas completas según una fila.
    wb3, s3 = new_book(client, "Columnas")
    apply(client, wb3, put(s3, (0, 0, "3"), (0, 1, "1"), (0, 2, "2"), (1, 0, "c"), (1, 1, "a"), (1, 2, "=B1")))
    res = apply(client, wb3, sort(s3, [0, 0, 1, 2], key(0), orientation="cols"))
    got = cells(client, wb3, s3)
    assert [got[(1, c)]["i"] for c in range(3)] == ["a", "=A1", "c"]
    assert got[(1, 1)]["v"] == {"t": "n", "v": 1}
    assert res["inverse"][0]["orientation"] == "cols"


def test_formulas_move_like_a_copy_and_lost_references_come_back_on_undo(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    # B2 lee la fila de arriba: al subir a la primera fila esa referencia sale de la hoja (#REF!, como Excel).
    apply(client, wb, put(s1, (0, 0, "2"), (1, 0, "1"), (0, 1, "x"), (1, 1, "=A1")))
    before = snapshot(client, wb, s1)
    res = apply(client, wb, sort(s1, [0, 0, 1, 1], key(0)))
    assert column(client, wb, s1, 1, 0, 1) == ["=#REF!", "x"]
    assert res["inverse"][0]["exact"] == [{"r": 1, "c": 1, "input": "=A1"}]
    apply(client, wb, *res["inverse"], kind="undo")
    assert snapshot(client, wb, s1) == before


def test_hidden_rows_stay_and_whole_columns_are_trimmed(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, *[(r, 0, str(v)) for r, v in enumerate([5, 4, 3, 2, 1])]))
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 2, "end": 2})
    # Columna completa seleccionada (A:A): se ordena solo hasta donde hay datos; la fila oculta no se mueve.
    apply(client, wb, sort(s1, [0, 0, MAX_ROWS - 1, 0], key(0)))
    assert column(client, wb, s1, 0, 0, 5) == ["1", "2", "3", "4", "5", None]
    apply(client, wb, sort(s1, [0, 0, MAX_ROWS - 1, 0], key(0, descending=True)))
    assert column(client, wb, s1, 0, 0, 4) == ["5", "4", "3", "2", "1"]


def test_big_sort_is_compact(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    n = 12_000
    apply(client, wb, {"type": "grid_size", "sheet": s1, "rows": n + 10})
    apply(client, wb, put(s1, *[(r, 0, str(n - r)) for r in range(n)]))
    res = apply(client, wb, sort(s1, [0, 0, n - 1, 0], key(0)))
    # Tantas celdas no viajan en la respuesta: el navegador vuelve a leer lo que tiene a la vista.
    assert res["cells"] == [] and res["refetch"] == [s1]
    assert column(client, wb, s1, 0, 0, 2) == ["1", "2", "3"]
    assert len(res["inverse"]) == 1 and len(res["inverse"][0]["src"]) == n
    apply(client, wb, *res["inverse"], kind="undo")
    assert column(client, wb, s1, 0, 0, 2) == [str(n), str(n - 1), str(n - 2)]


@pytest.mark.parametrize(
    ("op", "code"),
    [
        (sort("S", [0, 0, 6, 4], key(7)), "sheet.sort_key"),
        (sort("S", [0, 0, 6, 4], key(2), key(2, descending=True)), "sheet.sort_duplicate"),
        (sort("S", [0, 0, 6, 4], key(2, color="#FF0000")), "sheet.sort_key"),
        (sort("S", [0, 0, 6, 4], key(2, by="fill", order=["a"])), "sheet.sort_key"),
        (sort("S", [0, 0, 6, 4], key(0), header=True, orientation="cols"), "sheet.sort_header"),
        (
            {"type": "permute", "sheet": "S", "range": [0, 0, 6, 4], "src": [1, 2], "dst": [2, 3]},
            "sheet.invalid_permutation",
        ),
        (
            {"type": "permute", "sheet": "S", "range": [0, 0, 6, 4], "src": [1, 9], "dst": [9, 1]},
            "sheet.invalid_permutation",
        ),
    ],
)
def test_invalid_sorts_are_rejected(client, op, code):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    op = {**op, "sheet": s1}
    assert apply(client, wb, op, status=422)["error"]["code"] == code


def test_merged_cells_permissions_and_isolation(client, make_client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    apply(client, wb, {"type": "merge", "sheet": s1, "range": [3, 0, 3, 1]})
    assert apply(client, wb, sort(s1, [0, 0, 6, 4], key(2)), status=422)["error"]["code"] == "sheet.sort_merged"
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert region(viewer, wb, s1, (2, 1, 2, 1))["range"] == [0, 0, 6, 4]  # ver el rango es leer
    body = {"ops": [sort(s1, [0, 0, 6, 4], key(2))]}
    assert viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body).status_code == 403
    other = make_client()
    other.register("beto@example.com")
    assert region(other, wb, s1, (2, 1, 2, 1), status=404)
    assert other.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body).status_code == 404


# --------------------------------------------------------------------------- el rango que se ordena


def test_region_finds_the_data_block_header_labels_kinds_and_colors(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    info = region(client, wb, s1, (2, 1, 2, 1))  # una celda: el bloque de datos que la rodea
    assert info["range"] == [0, 0, 6, 4] and info["header"] is True and info["empty"] is False
    assert info["labels"] == ["Producto", "Categoría", "Precio", "Fecha", "Doble"]
    assert info["kinds"] == ["text", "text", "number", "date", "number"]
    assert info["colors"] == {"0": {"fill": ["#FF0000"], "font": []}}
    # Una fila vacía separa otro bloque; una celda en diagonal sí lo une (y con ella la columna G).
    apply(client, wb, put(s1, (9, 0, "otro bloque"), (7, 5, "diagonal")))
    assert region(client, wb, s1, (2, 1, 2, 1))["range"] == [0, 0, 7, 6]
    # Sin ampliar: el rango tal cual (recortado a los datos); un relleno en los datos no lo vuelve encabezado.
    info = region(client, wb, s1, (1, 0, 3, 1), expand=False)
    assert info["range"] == [1, 0, 3, 1] and info["header"] is False
    # Una celda vacía y sola: no hay nada que ordenar.
    assert region(client, wb, s1, (20, 10, 20, 10))["empty"] is True
    assert region(client, wb, s1, (0, 0, 1, 0), status=200, expand=False)["range"] == [0, 0, 1, 0]
    missing = "00000000-0000-0000-0000-000000000000"
    assert region(client, wb, missing, (0, 0, 0, 0), status=404)


def test_header_guess_needs_text_titles_and_a_difference_below(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "Nombre"), (0, 1, "Ciudad"), (1, 0, "Ana"), (1, 1, "León"), (2, 0, "Beto")))
    assert region(client, wb, s1, (0, 0, 0, 0))["header"] is False  # todo es texto y no hay otro formato
    apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 1]], "patch": {"b": True}})
    assert region(client, wb, s1, (0, 0, 0, 0))["header"] is True  # títulos en negrita
    apply(client, wb, put(s1, (0, 1, "")))
    assert region(client, wb, s1, (0, 0, 0, 0))["header"] is False  # un título vacío
