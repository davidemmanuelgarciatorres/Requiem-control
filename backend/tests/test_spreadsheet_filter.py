"""REQUIEM Spreadsheet — fase 4: filtro automático (Datos → Filtrar), como Excel.

Un filtro por hoja: rango con fila de títulos y, por columna, un criterio (valores, condiciones, 10 mejores, promedio,
color o fechas relativas). Las filas que oculta se guardan aparte de las ocultas a mano. Poner, cambiar o quitar el
filtro son operaciones del libro con deshacer; cambiar los datos no vuelve a filtrar hasta «Volver a aplicar».
"""

from datetime import date

import pytest
from pydantic import ValidationError

from app.sheets import filtering
from tests.test_billing import org_id
from tests.test_spreadsheet import apply, cells, new_book, put

ROWS = [
    ("Producto", "Categoría", "Precio", "Fecha", "Nota"),
    ("Martillo", "Herramienta", "120", "15/01/2026", ""),
    ("Pinza", "Herramienta", "85", "03/02/2026", "urgente"),
    ("Clavos", "Material", "", "20/12/2025", ""),
    ("Ñandú", "Otro", "40", "01/01/2026 10:30", ""),
    ("nube", "Material", "300", "28/02/2026", ""),
    ("árbol", "Otro", "40", "02/01/2026", ""),
    ("Martillo", "herramienta", "95", "06/12/2026", ""),
]


def shop(client):
    """A1:E8 con títulos; Pinza y nube con relleno rojo; Martillo (fila 8) con fuente azul."""
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, *[(r, c, v) for r, row in enumerate(ROWS) for c, v in enumerate(row) if v]))
    apply(
        client,
        wb,
        {"type": "style", "sheet": s1, "ranges": [[2, 0, 2, 0], [5, 0, 5, 0]], "patch": {"bg": "#FF0000"}},
        {"type": "style", "sheet": s1, "ranges": [[7, 0, 7, 0]], "patch": {"fc": "#0000FF"}},
    )
    return wb, s1


def on(sheet, rng=(1, 1, 1, 1)):
    return {"type": "filter", "sheet": sheet, "range": list(rng)}


def col(sheet, c, criteria):
    return {"type": "filter_column", "sheet": sheet, "col": c, "criteria": criteria}


def values(*items, blanks=False):
    return {"kind": "values", "items": list(items), "blanks": blanks}


def custom(*rules, any_=False):
    return {"kind": "custom", "rules": [{"op": op, "value": v} for op, v in rules], "any": any_}


def state_of(client, wb, sheet):
    book = client.get(f"/api/workbooks/{wb['id']}").json()
    return next(s for s in book["sheets"] if s["id"] == sheet)["auto_filter"]


def shown(state):
    """Las filas de datos que se ven (las que deja pasar el filtro)."""
    r0, _, r1, _ = state["range"]
    hidden = {r for a, b in state["hidden"] for r in range(a, b + 1)}
    return [r for r in range(r0 + 1, r1 + 1) if r not in hidden]


def only(client, wb, sheet, c, criteria):
    """Filtra una sola columna (quita antes los demás criterios) y devuelve las filas que se ven."""
    apply(client, wb, {"type": "filter_apply", "sheet": sheet, "clear": True})
    return shown(apply(client, wb, col(sheet, c, criteria))["sheets"][0]["auto_filter"])


def listing(client, wb, sheet, c, status=200):
    r = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/filter/values?col={c}")
    assert r.status_code == status, r.text
    return r.json()


# --------------------------------------------------------------------------- poner y quitar


def test_filter_from_one_cell_or_the_titles_and_off_with_undo(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    res = apply(client, wb, on(s1, (3, 2, 3, 2)))
    # Desde una celda: el bloque de datos que la rodea; sin criterios no oculta nada.
    assert res["sheets"][0]["auto_filter"] == {"range": [0, 0, 7, 4], "columns": {}, "hidden": []}
    assert res["inverse"] == [{"type": "filter_restore", "sheet": s1, "state": None}]
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert history[0]["kind"] == "filter"
    # Poner el mismo filtro otra vez no es un cambio.
    again = apply(client, wb, on(s1, (3, 2, 3, 2)))
    assert again["inverse"] == [] and again["revision"] == res["revision"]
    # Quitarlo y deshacer.
    off = apply(client, wb, {"type": "filter", "sheet": s1, "range": None})
    assert off["sheets"][0]["auto_filter"] == {}
    apply(client, wb, *off["inverse"], kind="undo")
    assert state_of(client, wb, s1)["range"] == [0, 0, 7, 4]
    # Solo la fila de títulos (de algunas columnas): baja hasta el final de los datos.
    apply(client, wb, on(s1, (0, 0, 0, 2)))
    assert state_of(client, wb, s1)["range"] == [0, 0, 7, 2]
    # Un rango de varias filas se usa tal cual (sin las filas y columnas vacías del final).
    apply(client, wb, on(s1, (0, 0, 40, 10)))
    assert state_of(client, wb, s1)["range"] == [0, 0, 7, 4]
    # Una celda sin datos alrededor no tiene qué filtrar.
    assert apply(client, wb, on(s1, (30, 10, 30, 10)), status=422)["error"]["code"] == "sheet.filter_empty"


# --------------------------------------------------------------------------- criterios


def test_values_ignore_case_blanks_and_the_list_of_each_column(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1))
    res = apply(client, wb, col(s1, 1, values("HERRAMIENTA")))
    state = res["sheets"][0]["auto_filter"]
    assert shown(state) == [1, 2, 7] and state["hidden"] == [[3, 6]]
    assert state["columns"] == {"1": {"kind": "values", "items": ["HERRAMIENTA"], "blanks": False}}
    assert res["inverse"][0]["state"] == {"range": [0, 0, 7, 4], "columns": {}, "hidden": []}
    # La lista de una columna sale de las filas que dejan pasar las OTRAS columnas, ordenada como al ordenar.
    names = listing(client, wb, s1, 0)
    assert names["items"] == [{"text": "Martillo", "count": 2}, {"text": "Pinza", "count": 1}]
    assert names["kind"] == "text" and names["blanks"] == 0 and names["rows"] == 7
    assert names["colors"] == {"fill": ["#FF0000"], "font": ["#0000FF"]}
    # La de la columna filtrada no se limita a sí misma; sin distinguir mayúsculas, gana el primero que aparece.
    cats = listing(client, wb, s1, 1)
    assert cats["items"] == [
        {"text": "Herramienta", "count": 3},
        {"text": "Material", "count": 2},
        {"text": "Otro", "count": 2},
    ]
    prices = listing(client, wb, s1, 2)
    assert [x["text"] for x in prices["items"]] == ["85", "95", "120"] and prices["kind"] == "number"
    assert listing(client, wb, s1, 3)["kind"] == "date"
    # Con las vacías.
    assert only(client, wb, s1, 2, values("85", blanks=True)) == [2, 3]
    assert listing(client, wb, s1, 2)["blanks"] == 1
    # El texto tal como se ve: con formato de moneda se elige «$120.00».
    apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[1, 2, 7, 2]], "patch": {"nf": "$#,##0.00"}})
    assert only(client, wb, s1, 2, values("$120.00")) == [1]


@pytest.mark.parametrize(
    ("c", "criteria", "rows"),
    [
        (2, custom(("gt", "90")), [1, 5, 7]),  # la celda vacía no es mayor que nada
        (2, custom(("ge", "40"), ("le", "100")), [2, 4, 6, 7]),
        (2, custom(("lt", "50"), ("gt", "200"), any_=True), [4, 5, 6]),
        (2, custom(("eq", "")), [3]),  # «es igual a» vacío: las vacías
        (2, custom(("ne", "")), [1, 2, 4, 5, 6, 7]),
        (2, custom(("ne", "40")), [1, 2, 3, 5, 7]),  # «no es igual a» deja pasar las vacías
        (0, custom(("begins", "m")), [1, 7]),
        (0, custom(("eq", "*o")), [1, 7]),  # comodines, como Excel
        (0, custom(("eq", "?ube")), [5]),
        (0, custom(("not_contains", "l")), [2, 4, 5]),
        (0, custom(("ends", "S")), [3]),
        (0, custom(("not_begins", "p"), ("not_ends", "o")), [3, 4, 5, 6]),
        (0, custom(("gt", "m")), [1, 2, 4, 5, 7]),  # en orden de Excel (la ñ después de la n)
        (0, custom(("contains", "~*")), []),
        (3, custom(("gt", "01/01/2026")), [1, 2, 5, 6, 7]),  # una fecha se compara por día
        (3, custom(("eq", "01/01/2026")), [4]),  # 01/01/2026 10:30 es ese día
        (3, custom(("le", "01/01/2026")), [3, 4]),
        (4, custom(("ne", "urgente")), [1, 3, 4, 5, 6, 7]),
    ],
)
def test_custom_conditions_like_excel(client, c, criteria, rows):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1))
    assert only(client, wb, s1, c, criteria) == rows


def test_top_average_color_and_dates_relative_to_today(client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1))
    top = {"kind": "top", "n": 2, "percent": False, "bottom": False}
    assert only(client, wb, s1, 2, top) == [1, 5]
    assert only(client, wb, s1, 2, {**top, "bottom": True}) == [4, 6]  # los empates entran
    assert only(client, wb, s1, 2, {**top, "n": 3, "bottom": True}) == [2, 4, 6]
    assert only(client, wb, s1, 2, {**top, "n": 50, "percent": True}) == [1, 5, 7]  # la mitad de 6 números
    assert only(client, wb, s1, 2, {"kind": "average"}) == [1, 5]  # promedio 113.33
    assert only(client, wb, s1, 2, {"kind": "average", "below": True}) == [2, 4, 6, 7]
    assert only(client, wb, s1, 0, {"kind": "color", "by": "fill", "color": "#ff0000"}) == [2, 5]
    assert only(client, wb, s1, 0, {"kind": "color", "by": "fill", "color": None}) == [1, 3, 4, 6, 7]
    assert only(client, wb, s1, 0, {"kind": "color", "by": "font", "color": "#0000FF"}) == [7]
    # Fechas relativas a hoy en la zona horaria del libro: hoy es domingo 6 de diciembre de 2026.
    monkeypatch.setattr(filtering, "today_in", lambda settings: date(2026, 12, 6))
    expected = {
        "today": [7],
        "yesterday": [],
        "this_week": [7],  # la semana empieza en domingo
        "last_week": [],
        "this_month": [7],
        "last_year": [3],
        "this_year": [1, 2, 4, 5, 6, 7],
        "year_to_date": [1, 2, 4, 5, 6, 7],
        "q1": [1, 2, 4, 5, 6],  # de cualquier año
        "m2": [2, 5],
        "m12": [3, 7],
        "last_quarter": [],
        "this_quarter": [7],
    }
    for period, rows in expected.items():
        assert only(client, wb, s1, 3, {"kind": "dynamic", "period": period}) == rows, period
    monkeypatch.setattr(filtering, "today_in", lambda settings: date(2026, 1, 2))
    assert only(client, wb, s1, 3, {"kind": "dynamic", "period": "yesterday"}) == [4]
    assert only(client, wb, s1, 3, {"kind": "dynamic", "period": "last_month"}) == [3]
    assert only(client, wb, s1, 3, {"kind": "dynamic", "period": "next_month"}) == [2, 5]
    assert only(client, wb, s1, 3, {"kind": "dynamic", "period": "last_quarter"}) == [3]


def test_several_columns_reapply_takes_new_rows_below_and_clear(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1))
    apply(client, wb, col(s1, 1, values("Herramienta")), col(s1, 2, custom(("gt", "100"))))
    assert shown(state_of(client, wb, s1)) == [1]  # deben cumplirse las dos columnas
    # El mismo criterio otra vez no es un cambio.
    same = apply(client, wb, col(s1, 2, custom(("gt", "100"))))
    assert same["inverse"] == []
    apply(client, wb, col(s1, 2, None))  # «Borrar filtro de Precio»
    assert shown(state_of(client, wb, s1)) == [1, 2, 7]
    # Cambiar los datos no vuelve a filtrar (como Excel) …
    apply(client, wb, put(s1, (8, 0, "Serrucho"), (8, 1, "Herramienta"), (9, 0, "Cinta"), (9, 1, "Material")))
    apply(client, wb, put(s1, (2, 1, "Material")))
    assert state_of(client, wb, s1)["range"] == [0, 0, 7, 4] and shown(state_of(client, wb, s1)) == [1, 2, 7]
    # … hasta «Volver a aplicar», que además toma los datos nuevos de justo debajo.
    res = apply(client, wb, {"type": "filter_apply", "sheet": s1})
    state = res["sheets"][0]["auto_filter"]
    assert state["range"] == [0, 0, 9, 4] and shown(state) == [1, 7, 8]
    # «Borrar»: quita todos los criterios y el filtro se queda.
    cleared = apply(client, wb, {"type": "filter_apply", "sheet": s1, "clear": True})
    assert cleared["sheets"][0]["auto_filter"] == {"range": [0, 0, 9, 4], "columns": {}, "hidden": []}
    apply(client, wb, *cleared["inverse"], kind="undo")
    assert shown(state_of(client, wb, s1)) == [1, 7, 8]


def test_manual_hidden_rows_stay_apart_and_unhide_shows_filtered_rows(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, {"type": "hide", "sheet": s1, "axis": "row", "start": 2, "end": 2})
    apply(client, wb, on(s1))
    res = apply(client, wb, col(s1, 1, values("Material")))
    assert res["sheets"][0]["auto_filter"]["hidden"] == [[1, 2], [4, 4], [6, 7]]
    assert res["sheets"][0]["hidden_rows"] == [[2, 2]]
    # Quitar el filtro no muestra lo que se ocultó a mano.
    off = apply(client, wb, {"type": "filter", "sheet": s1, "range": None})
    assert off["sheets"][0]["hidden_rows"] == [[2, 2]] and off["sheets"][0]["auto_filter"] == {}
    apply(client, wb, *off["inverse"], kind="undo")
    # Mostrar filas también muestra las que ocultaba el filtro (como Excel); deshacer vuelve a ocultar todo.
    shown_all = apply(client, wb, {"type": "unhide", "sheet": s1, "axis": "row", "start": 1, "end": 4})
    sheet = shown_all["sheets"][0]
    assert sheet["hidden_rows"] == [] and sheet["auto_filter"]["hidden"] == [[6, 7]]
    apply(client, wb, *shown_all["inverse"], kind="undo")
    sheet = next(s for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["id"] == s1)
    assert sheet["hidden_rows"] == [[2, 2]] and sheet["auto_filter"]["hidden"] == [[1, 2], [4, 4], [6, 7]]


def test_sort_moves_only_the_rows_the_filter_shows(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1), col(s1, 1, values("Herramienta")))
    sort = {"type": "sort", "sheet": s1, "range": [0, 0, 7, 4], "keys": [{"index": 2}], "header": True}
    apply(client, wb, sort)
    got = cells(client, wb, s1, (0, 0, 7, 2))
    assert [got[(r, 0)]["i"] for r in range(8)] == [
        "Producto", "Pinza", "Martillo", "Clavos", "Ñandú", "nube", "árbol", "Martillo",
    ]  # fmt: skip
    assert [got[(r, 2)]["i"] for r in (1, 2, 7)] == ["85", "95", "120"]


def test_inserting_and_deleting_rows_and_columns_moves_the_filter(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1), col(s1, 1, values("Herramienta")), col(s1, 2, custom(("gt", "90"))))
    assert state_of(client, wb, s1)["hidden"] == [[2, 6]]
    # Filas arriba de los títulos: todo baja.
    res = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    state = res["sheets"][0]["auto_filter"]
    assert state["range"] == [2, 0, 9, 4] and state["hidden"] == [[4, 8]]
    apply(client, wb, *res["inverse"], kind="undo")
    assert state_of(client, wb, s1)["range"] == [0, 0, 7, 4]
    # Una fila dentro de los datos: el filtro crece.
    res = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 7, "count": 1})
    assert res["sheets"][0]["auto_filter"]["range"] == [0, 0, 8, 4]
    apply(client, wb, *res["inverse"], kind="undo")
    # Columnas: los criterios se mueven con su columna.
    res = apply(client, wb, {"type": "insert_cols", "sheet": s1, "at": 0, "count": 1})
    state = res["sheets"][0]["auto_filter"]
    assert state["range"] == [0, 1, 7, 5] and set(state["columns"]) == {"2", "3"}
    apply(client, wb, *res["inverse"], kind="undo")
    # Eliminar una columna filtrada quita su criterio y vuelve a ver qué filas se ocultan.
    res = apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 1, "count": 1})
    state = res["sheets"][0]["auto_filter"]
    assert state["range"] == [0, 0, 7, 3] and set(state["columns"]) == {"1"} and shown(state) == [1, 5, 7]
    apply(client, wb, *res["inverse"], kind="undo")
    assert state_of(client, wb, s1)["columns"].keys() == {"1", "2"}
    # Sin su fila de títulos la hoja se queda sin filtro.
    res = apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 0, "count": 1})
    assert res["sheets"][0]["auto_filter"] == {}
    apply(client, wb, *res["inverse"], kind="undo")
    assert state_of(client, wb, s1)["hidden"] == [[2, 6]]


def test_clearing_and_formatting_only_what_the_filter_shows(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1), col(s1, 1, values("Material")))  # se ven las filas 3 y 5
    res = apply(
        client,
        wb,
        {"type": "clear", "sheet": s1, "range": [1, 2, 7, 2], "what": "contents", "visible": True},
        {"type": "style", "sheet": s1, "ranges": [[1, 0, 7, 0]], "patch": {"b": True}, "visible": True},
    )
    got = cells(client, wb, s1, (0, 0, 7, 2))
    assert [r for r in range(1, 8) if (r, 2) in got and got[(r, 2)]["i"]] == [1, 2, 4, 6, 7]  # 300 se borró
    assert [r for r in range(1, 8) if (got[(r, 0)]["s"] or {}).get("b")] == [3, 5]
    apply(client, wb, *res["inverse"], kind="undo")
    assert cells(client, wb, s1, (5, 2, 5, 2))[(5, 2)]["i"] == "300"
    # Sin `visible` (o sin filtro) se borra todo el rango, como siempre.
    apply(client, wb, {"type": "clear", "sheet": s1, "range": [1, 2, 7, 2], "what": "contents"})
    assert not any(x["i"] for x in cells(client, wb, s1, (1, 2, 7, 2)).values())


def test_copies_of_the_sheet_and_the_workbook_keep_the_filter(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1), col(s1, 1, values("Otro")))
    dup = apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    copy = next(s for s in dup["sheets"] if s["id"] != s1)
    assert copy["auto_filter"] == state_of(client, wb, s1)
    book = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    assert book["sheets"][0]["auto_filter"]["columns"] == {"1": {"kind": "values", "items": ["Otro"], "blanks": False}}


def test_values_list_is_capped(client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1))
    monkeypatch.setattr(filtering, "MAX_ITEMS", 2)
    got = listing(client, wb, s1, 0)
    assert len(got["items"]) == 2 and got["truncated"] is True
    # Un texto larguísimo se lista y se elige por su principio.
    monkeypatch.setattr(filtering, "MAX_ITEM_CHARS", 5)
    assert only(client, wb, s1, 0, values("Marti")) == [1, 7]
    assert listing(client, wb, s1, 0)["items"][0]["text"] == "Marti"


# --------------------------------------------------------------------------- validación y permisos


@pytest.mark.parametrize(
    ("op", "code"),
    [
        ({"type": "filter_column", "col": 1, "criteria": None}, "sheet.no_filter"),
        ({"type": "filter_apply"}, "sheet.no_filter"),
    ],
)
def test_filter_changes_need_a_filter(client, op, code):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    assert apply(client, wb, {**op, "sheet": s1}, status=422)["error"]["code"] == code
    assert listing(client, wb, s1, 0, status=422)["error"]["code"] == "sheet.no_filter"


@pytest.mark.parametrize(
    "criteria",
    [
        {"kind": "custom", "rules": []},
        {"kind": "custom", "rules": [{"op": "eq", "value": "a"}] * 3},
        {"kind": "custom", "rules": [{"op": "like", "value": "a"}]},
        {"kind": "top", "n": 501},
        {"kind": "top", "n": 150, "percent": True},
        {"kind": "color", "color": "red"},
        {"kind": "dynamic", "period": "m13"},
        {"kind": "values", "items": ["x" * 1025]},
        {"kind": "regex", "pattern": ".*"},
    ],
)
def test_invalid_criteria_are_rejected(client, criteria):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1))
    apply(client, wb, col(s1, 1, criteria), status=422)


def test_column_outside_restore_outside_and_bad_states(client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1, (0, 0, 7, 2)))
    assert apply(client, wb, col(s1, 3, None), status=422)["error"]["code"] == "sheet.filter_column"
    assert listing(client, wb, s1, 3, status=422)["error"]["code"] == "sheet.filter_column"
    restore = {"type": "filter_restore", "sheet": s1, "state": {"range": [0, 0, 5000, 2]}}
    assert apply(client, wb, restore, status=422)["error"]["code"] == "sheet.invalid_range"
    with pytest.raises(ValidationError):
        filtering.FilterState(range=[0, 0, 7, 2], columns={"5": {"kind": "average"}})
    with pytest.raises(ValidationError):
        filtering.FilterState(range=[0, 0, 7, 2], hidden=[[0, 3]])  # la fila de títulos nunca se oculta


def test_viewers_read_the_lists_but_cannot_filter_and_other_orgs_see_nothing(client, make_client):
    client.register("ana@example.com")
    wb, s1 = shop(client)
    apply(client, wb, on(s1))
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert listing(viewer, wb, s1, 1)["items"][0]["text"] == "Herramienta"
    body = {"ops": [col(s1, 1, values("Otro"))]}
    assert viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body).status_code == 403
    other = make_client()
    other.register("beto@example.com")
    assert listing(other, wb, s1, 1, status=404)
    assert other.send("POST", f"/api/workbooks/{wb['id']}/ops", json=body).status_code == 404
