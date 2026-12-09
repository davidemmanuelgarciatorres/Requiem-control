"""REQUIEM Spreadsheet — fase 4: formato condicional (Inicio → Formato condicional), como Excel.

Reglas por rangos en orden de prioridad: valor de la celda, texto, fechas, celdas en blanco o con errores, duplicados,
superiores e inferiores, promedio, fórmula, escalas de color, barras de datos y conjuntos de iconos. Se aplican todas
las que se cumplen (en lo que chocan, gana la de más prioridad) y «Detener si es verdad» corta las siguientes. El
servidor calcula cómo se ve cada bloque (`cond-formats/marks`); las reglas se mueven con sus celdas y sus fórmulas se
ajustan como las de las celdas.
"""

from datetime import date

import pytest

from app.sheets import condformat
from app.sheets.calc import xl
from app.sheets.refs import MAX_ROWS
from tests.test_spreadsheet import apply, new_book, put


def add(sheet, ranges, type_="cell", at=None, **spec):
    out = {"type": "cf_add", "sheet": sheet, "ranges": [list(x) for x in ranges], "rule": {"type": type_, **spec}}
    if at is not None:
        out["at"] = list(at)
    return out


def rules_of(client, wb, sheet):
    book = client.get(f"/api/workbooks/{wb['id']}").json()
    return next(s for s in book["sheets"] if s["id"] == sheet)["cond_formats"]


def marks(client, wb, sheet, rect=(0, 0, 20, 10)):
    r0, c0, r1, c1 = rect
    res = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/cond-formats/marks?r0={r0}&c0={c0}&r1={r1}&c1={c1}")
    assert res.status_code == 200, res.text
    return {(x["r"], x["c"]): {k: v for k, v in x.items() if k not in ("r", "c")} for x in res.json()["marks"]}


def fills(client, wb, sheet, rect=(0, 0, 20, 10)):
    """Las celdas con relleno del formato condicional y su color."""
    return {k: v["s"]["bg"] for k, v in marks(client, wb, sheet, rect).items() if "bg" in v.get("s", {})}


def view(client, wb, sheet, r=0, c=0):
    res = client.get(f"/api/workbooks/{wb['id']}/sheets/{sheet}/cond-formats?r={r}&c={c}")
    assert res.status_code == 200, res.text
    return res.json()["rules"]


RED = {"bg": "#FFC7CE", "fc": "#9C0006"}


def column(sheet, col, *values, start=0):
    return put(sheet, *((start + i, col, v) for i, v in enumerate(values) if v is not None))


def test_cell_value_rules_compare_like_excel(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "5", "12", "abc", "=1/0", None, "10", "VERDADERO"))
    res = apply(client, wb, add(s1, [(0, 0, 6, 0)], "cell", op="gt", f1="10", style=RED))
    assert res["info"]["cf_id"] == res["sheets"][0]["cond_formats"][0]["id"]
    # 12 y el texto (como en Excel, un texto es mayor que cualquier número) y VERDADERO; el error y 10 no.
    assert set(fills(client, wb, s1)) == {(1, 0), (2, 0), (6, 0)}
    # Una celda vacía vale 0: «menor que 6» la marca (y también al 5), como Excel.
    apply(client, wb, add(s1, [(0, 1, 3, 1)], "cell", op="lt", f1="6", style={"bg": "#FFEB9C"}))
    apply(client, wb, put(s1, (0, 1, "7"), (1, 1, "-3")))
    assert {k for k in fills(client, wb, s1) if k[1] == 1} == {(1, 1), (2, 1), (3, 1)}
    # «Entre» con los límites al revés también vale (y con fórmulas que leen otras celdas).
    apply(client, wb, put(s1, (0, 5, "1"), (1, 5, "11")))
    apply(client, wb, add(s1, [(0, 2, 3, 2)], "cell", op="between", f1="=$F$2", f2="=$F$1", style={"b": True}))
    apply(client, wb, column(s1, 2, "1", "11", "12", "0"))
    bold = {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("b")}
    assert bold == {(0, 2), (1, 2)}
    # Igual a un texto, sin distinguir mayúsculas.
    apply(client, wb, column(s1, 3, "Norte", "norte", "Sur"))
    apply(client, wb, add(s1, [(0, 3, 2, 3)], "cell", op="eq", f1="NORTE", style={"i": True}))
    assert {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("i")} == {(0, 3), (1, 3)}


def test_priority_merges_formats_and_stop_if_true(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "1", "50", "100"))
    apply(client, wb, add(s1, [(0, 0, 2, 0)], "cell", op="gt", f1="0", style={"bg": "#0000FF", "b": True}))
    # La nueva regla queda primero (como en Excel): su relleno gana; la negrita de la otra también se aplica.
    apply(client, wb, add(s1, [(0, 0, 2, 0)], "cell", op="ge", f1="50", style={"bg": "#FF0000"}))
    m = marks(client, wb, s1)
    assert m[(0, 0)]["s"] == {"bg": "#0000FF", "b": True}
    assert m[(1, 0)]["s"] == {"bg": "#FF0000", "b": True} and m[(2, 0)]["s"] == {"bg": "#FF0000", "b": True}
    # «Detener si es verdad»: las de menos prioridad ya no se aplican en esas celdas.
    first = rules_of(client, wb, s1)[0]["id"]
    rule = {"type": "cell", "op": "ge", "f1": "50", "style": {"bg": "#FF0000"}, "stop": True}
    apply(client, wb, {"type": "cf_edit", "sheet": s1, "id": first, "rule": rule})
    m = marks(client, wb, s1)
    assert m[(1, 0)]["s"] == {"bg": "#FF0000"} and m[(0, 0)]["s"] == {"bg": "#0000FF", "b": True}
    # Un «no» explícito (sin negrita) también es formato: quita la negrita que tenga la celda.
    apply(client, wb, add(s1, [(2, 0, 2, 0)], "cell", op="gt", f1="0", style={"b": False, "fc": "#00FF00"}))
    assert marks(client, wb, s1)[(2, 0)]["s"] == {"b": False, "fc": "#00FF00", "bg": "#FF0000"}


def test_text_rules_search_like_excel(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "Pago pendiente", "PAGADO", "otro", None, "=1/0", "1234", "pa*go"))
    apply(client, wb, add(s1, [(0, 0, 6, 0)], "text", op="contains", f1="pag", style={"b": True}))
    apply(client, wb, add(s1, [(0, 1, 6, 1)], "text", op="not_contains", f1="pag", style={"b": True}))
    apply(client, wb, column(s1, 1, "Pago pendiente", "PAGADO", "otro", None, "=1/0", "1234", "pa*go"))
    apply(client, wb, add(s1, [(0, 2, 6, 2)], "text", op="begins", f1="pa", style={"b": True}))
    apply(client, wb, column(s1, 2, "Pago pendiente", "PAGADO", "otro", None, "=1/0", "1234", "pa*go"))
    apply(client, wb, add(s1, [(0, 3, 6, 3)], "text", op="ends", f1="34", style={"b": True}))
    apply(client, wb, column(s1, 3, "Pago pendiente", "PAGADO", "otro", None, "=1/0", "1234", "pa*go"))
    apply(client, wb, add(s1, [(0, 4, 6, 4)], "text", op="contains", f1="p?g", style={"b": True}))
    apply(client, wb, column(s1, 4, "Pago pendiente", "PAGADO", "otro", None, "=1/0", "1234", "pa*go"))
    bold = {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("b")}
    assert {r for r, c in bold if c == 0} == {0, 1}  # sin distinguir mayúsculas («pa*go» no contiene «pag»)
    assert {r for r, c in bold if c == 1} == {2, 3, 4, 5, 6}  # como ESERROR(HALLAR(…)): vacías y errores también
    assert {r for r, c in bold if c == 2} == {0, 1, 6}
    assert {r for r, c in bold if c == 3} == {5}  # un número se mira como texto
    assert {r for r, c in bold if c == 4} == {0, 1}  # comodines como en HALLAR


def test_date_blank_and_error_rules(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "=HOY()", "=HOY()-1", "=HOY()+1", "=HOY()-6", "=HOY()-7", "texto", None))
    for col, period in enumerate(("today", "yesterday", "tomorrow", "last_7_days"), start=1):
        apply(client, wb, add(s1, [(0, col, 6, col)], "date", period=period, style={"b": True}))
        apply(client, wb, put(s1, *((r, col, f"=A{r + 1}") for r in range(5))))
    bold = {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("b")}
    assert {r for r, c in bold if c == 1} == {0}
    assert {r for r, c in bold if c == 2} == {1}
    assert {r for r, c in bold if c == 3} == {2}
    assert {r for r, c in bold if c == 4} == {0, 1, 3}
    # En blanco (también solo espacios) y con errores.
    apply(client, wb, put(s1, (0, 6, "   "), (1, 6, "x"), (2, 6, "=1/0"), (3, 6, "0")))
    for col, kind in ((7, "blanks"), (8, "no_blanks"), (9, "errors"), (10, "no_errors")):
        apply(client, wb, add(s1, [(0, col, 4, col)], kind, style={"i": True}))
        apply(client, wb, put(s1, *((r, col, f"=G{r + 1}") for r in range(4)), (0, col, "   ")))
    italic = {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("i")}
    assert {r for r, c in italic if c == 7} == {0, 4}  # «   » y la vacía (las fórmulas =G2… dan valores)
    assert {r for r, c in italic if c == 8} == {1, 3}  # el error no es «sin espacios en blanco» ni «en blanco»
    assert {r for r, c in italic if c == 9} == {2}
    assert {r for r, c in italic if c == 10} == {0, 1, 3, 4}  # sin errores: también la vacía


@pytest.mark.parametrize(
    ("today", "period", "inside", "outside"),
    [
        (
            date(2026, 12, 9),
            "this_week",
            [date(2026, 12, 6), date(2026, 12, 12)],
            [date(2026, 12, 5), date(2026, 12, 13)],
        ),
        (
            date(2026, 12, 9),
            "last_week",
            [date(2026, 11, 29), date(2026, 12, 5)],
            [date(2026, 11, 28), date(2026, 12, 6)],
        ),
        (
            date(2026, 12, 9),
            "next_week",
            [date(2026, 12, 13), date(2026, 12, 19)],
            [date(2026, 12, 12), date(2026, 12, 20)],
        ),
        (date(2026, 12, 6), "this_week", [date(2026, 12, 6), date(2026, 12, 12)], [date(2026, 12, 5)]),  # domingo
        (date(2026, 12, 9), "this_month", [date(2026, 12, 1), date(2026, 12, 31)], [date(2026, 11, 30)]),
        (date(2027, 1, 15), "last_month", [date(2026, 12, 1), date(2026, 12, 31)], [date(2027, 1, 1)]),
        (date(2026, 12, 15), "next_month", [date(2027, 1, 1), date(2027, 1, 31)], [date(2026, 12, 31)]),
        (
            date(2026, 12, 9),
            "last_7_days",
            [date(2026, 12, 3), date(2026, 12, 9)],
            [date(2026, 12, 2), date(2026, 12, 10)],
        ),
    ],
)
def test_date_periods_are_the_formulas_excel_writes(today, period, inside, outside):
    check = condformat.date_check(period, today)
    assert all(check(xl.date_serial(d) + 0.75) for d in inside)  # la hora no cuenta
    assert not any(check(xl.date_serial(d)) for d in outside)


def test_formula_rules_are_relative_to_the_active_cell(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 1, "5", "20", "15", "1"))
    # Toda la fila según la columna B, escrita desde B3 (la celda activa) como en el cuadro de Excel.
    apply(client, wb, add(s1, [(0, 0, 3, 2)], "formula", at=(2, 1), f1="=$B3>10", style={"bg": "#C6EFCE"}))
    assert set(fills(client, wb, s1)) == {(r, c) for r in (1, 2) for c in range(3)}
    stored = rules_of(client, wb, s1)[0]
    assert stored["f1"] == "=$B1>10" and stored["ranges"] == [[0, 0, 3, 2]]  # guardada desde su primera celda
    assert view(client, wb, s1, 2, 1)[0]["f1"] == "=$B3>10"  # el administrador la muestra desde la celda activa
    # «La celda de arriba» desde la primera fila da la vuelta a la hoja, como Excel.
    apply(client, wb, put(s1, (MAX_ROWS - 1, 3, "9")))
    apply(client, wb, column(s1, 3, "1", "5", "3"))
    apply(client, wb, add(s1, [(0, 3, 2, 3)], "formula", at=(1, 3), f1="=D2>D1", style={"b": True}))
    assert rules_of(client, wb, s1)[0]["f1"] == f"=D1>D{MAX_ROWS}"
    bold = {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("b")}
    assert bold == {(1, 3)}  # 1 > 9 no; 5 > 1 sí; 3 > 5 no


def test_top_bottom_and_average_compare_with_the_whole_range(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    data = ("10", "20", "30", "30", "5", None, "texto")
    for col in range(7):
        apply(client, wb, column(s1, col, *data))
    specs = [
        {"rank": 2},  # empates incluidos: las dos celdas con 30
        {"rank": 3},
        {"rank": 1, "bottom": True},
        {"rank": 20, "percent": True},  # 20 % de 5 números: 1 (y su empate)
    ]
    for col, spec in enumerate(specs):
        apply(client, wb, add(s1, [(0, col, 6, col)], "top", style={"b": True}, **spec))
    apply(client, wb, add(s1, [(0, 4, 6, 4)], "average", style={"b": True}))  # promedio 19
    apply(client, wb, add(s1, [(0, 5, 6, 5)], "average", below=True, style={"b": True}))
    apply(client, wb, add(s1, [(0, 6, 6, 6)], "average", below=True, std_dev=1, style={"b": True}))  # 19 − 11,4
    bold = {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("b")}
    expected = [{2, 3}, {1, 2, 3}, {4}, {2, 3}, {1, 2, 3}, {0, 4}, {4}]
    for col, rows in enumerate(expected):
        assert {r for r, c in bold if c == col} == rows, col
    # Lo que compara es todo el rango, también lo que no se ve en el bloque pedido.
    assert {k for k in marks(client, wb, s1, (2, 0, 3, 0))} == {(2, 0), (3, 0)}


def test_duplicate_and_unique_values(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    data = ("a", "A", "b", "1", "'1", "1", None, "=1/0", "=1/0")
    apply(client, wb, column(s1, 0, *data), column(s1, 1, *data))
    apply(client, wb, add(s1, [(0, 0, 8, 0)], "duplicate", style={"b": True}))
    apply(client, wb, add(s1, [(0, 1, 8, 1)], "unique", style={"b": True}))
    bold = {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("b")}
    # Sin distinguir mayúsculas; el número 1 y el texto «1» son distintos; las vacías no cuentan.
    assert {r for r, c in bold if c == 0} == {0, 1, 3, 5, 7, 8}
    assert {r for r, c in bold if c == 1} == {2, 4}


def test_color_scales_data_bars_and_icon_sets(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "0", "50", "100", "texto"))
    two = [{"kind": "min", "color": "#FF0000"}, {"kind": "max", "color": "#00FF00"}]
    apply(client, wb, add(s1, [(0, 0, 3, 0)], "scale", scale=two))
    assert fills(client, wb, s1) == {(0, 0): "#FF0000", (1, 0): "#808000", (2, 0): "#00FF00"}  # el texto, no
    apply(client, wb, column(s1, 1, "0", "10", "20", "100"))
    three = [
        {"kind": "min", "color": "#FF0000"},
        {"kind": "percentile", "value": "50", "color": "#FFFF00"},  # PERCENTIL.INC: 15
        {"kind": "max", "color": "#00FF00"},
    ]
    apply(client, wb, add(s1, [(0, 1, 3, 1)], "scale", scale=three))
    col = {r: v for (r, c), v in fills(client, wb, s1).items() if c == 1}
    assert col == {0: "#FF0000", 1: "#FFAA00", 2: "#F0FF00", 3: "#00FF00"}
    # Barras: automáticas (incluyen el cero), con el eje donde empiezan los negativos.
    apply(client, wb, column(s1, 2, "-50", "0", "50", "100"), column(s1, 3, "-50", "0", "50", "100"))
    apply(client, wb, add(s1, [(0, 2, 3, 2)], "bar", bar={"color": "#5B9BD5", "negative": "#C00000"}))
    apply(client, wb, add(s1, [(0, 3, 3, 3)], "bar", bar={"axis": "none", "gradient": False}))
    m = marks(client, wb, s1)
    assert m[(0, 2)]["bar"] == {"x0": 0.0, "x1": 0.3333, "c": "#C00000", "g": True, "ax": 0.3333}
    assert m[(2, 2)]["bar"] == {"x0": 0.3333, "x1": 0.6667, "c": "#5B9BD5", "g": True, "ax": 0.3333}
    assert m[(3, 2)]["bar"]["x1"] == 1.0
    assert [m[(r, 3)]["bar"]["x1"] for r in range(4)] == [0.0, 0.3333, 0.6667, 1.0]
    assert "ax" not in m[(0, 3)]["bar"] and m[(0, 3)]["bar"]["g"] is False
    # Solo la barra (sin el número) y números positivos: desde cero.
    apply(client, wb, column(s1, 4, "10", "20"))
    apply(client, wb, add(s1, [(0, 4, 1, 4)], "bar", bar={"show_value": False}))
    m = marks(client, wb, s1)
    assert m[(0, 4)]["bar"]["x1"] == 0.5 and m[(0, 4)]["hide"] is True
    # Iconos: umbrales en porcentaje del rango (33 y 67), al revés y con «>» en lugar de «>=».
    apply(client, wb, column(s1, 5, "0", "25", "50", "75", "100", "67"))
    points = [{"kind": "percent", "value": "33"}, {"kind": "percent", "value": "67", "gte": False}]
    apply(client, wb, add(s1, [(0, 5, 5, 5)], "icons", icons={"set": "3Arrows", "points": points}))
    m = marks(client, wb, s1)
    assert [m[(r, 5)]["icon"] for r in range(6)] == [{"set": "3Arrows", "i": i} for i in (0, 0, 1, 2, 2, 1)]
    rule_id = rules_of(client, wb, s1)[0]["id"]
    icons = {"set": "3Arrows", "points": points, "reverse": True, "show_value": False}
    apply(client, wb, {"type": "cf_edit", "sheet": s1, "id": rule_id, "rule": {"type": "icons", "icons": icons}})
    m = marks(client, wb, s1)
    assert [m[(r, 5)]["icon"]["i"] for r in range(6)] == [2, 2, 1, 0, 0, 1] and m[(0, 5)]["hide"] is True


def test_rules_follow_their_cells_when_rows_and_sheets_change(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, {"type": "sheet_add", "name": "Metas"})
    s2 = next(s["id"] for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["name"] == "Metas")
    apply(client, wb, put(s2, (0, 0, "10")), column(s1, 1, "5", "20", "15"))
    apply(client, wb, add(s1, [(0, 0, 3, 2)], "formula", f1="=$B1>Metas!$A$1", style={"bg": "#C6EFCE"}))
    apply(client, wb, add(s1, [(0, 5, MAX_ROWS - 1, 5)], "blanks", style={"b": True}))  # toda la columna F
    res = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 2})
    rules = rules_of(client, wb, s1)
    assert rules[1]["ranges"] == [[2, 0, 5, 2]] and rules[1]["f1"] == "=$B3>Metas!$A$1"
    assert rules[0]["ranges"] == [[0, 5, MAX_ROWS - 1, 5]]  # una columna completa sigue completa
    assert set(fills(client, wb, s1)) == {(r, c) for r in (3, 4) for c in range(3)}
    apply(client, wb, *res["inverse"], kind="undo")
    assert rules_of(client, wb, s1)[1]["ranges"] == [[0, 0, 3, 2]]
    # Renombrar la hoja que leen las fórmulas las sigue; eliminarla las deja en #REF!, y deshacer las devuelve.
    apply(client, wb, {"type": "sheet_rename", "sheet": s2, "name": "Objetivos"})
    assert rules_of(client, wb, s1)[1]["f1"] == "=$B1>Objetivos!$A$1"
    res = apply(client, wb, {"type": "sheet_delete", "sheet": s2})
    assert rules_of(client, wb, s1)[1]["f1"] == "=$B1>#REF!"
    apply(client, wb, *res["inverse"], kind="undo")
    assert rules_of(client, wb, s1)[1]["f1"] == "=$B1>Objetivos!$A$1"
    # Eliminar filas de la regla la achica; si se va entera, desaparece.
    apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 1, "count": 2})
    assert rules_of(client, wb, s1)[1]["ranges"] == [[0, 0, 1, 2]]
    apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 0, "count": 2})
    assert [r["type"] for r in rules_of(client, wb, s1)] == ["blanks"]


def copy(sheet, src, dst, src_sheet=None, **extra):
    return {
        "type": "copy",
        "sheet": sheet,
        "src_sheet": src_sheet or sheet,
        "src": list(src),
        "dst": list(dst),
        **extra,
    }


def test_paste_fill_and_cut_carry_the_rules(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "1", "9", "3", "8", "2"))
    apply(client, wb, add(s1, [(0, 0, 0, 0)], "cell", op="gt", f1="=B1", style=RED))
    # Rellenar hacia abajo extiende la misma regla (no crea una por celda) y su fórmula sigue siendo relativa.
    apply(client, wb, copy(s1, (0, 0, 0, 0), (1, 0, 4, 0), fill=True, what="formats"))
    rules = rules_of(client, wb, s1)
    assert len(rules) == 1 and rules[0]["ranges"] == [[0, 0, 4, 0]] and rules[0]["f1"] == "=B1"
    apply(client, wb, column(s1, 1, "5", "5", "5", "5", "5"))
    assert set(fills(client, wb, s1)) == {(1, 0), (3, 0)}
    # Una regla que compara con su rango, copiada, es otra regla con su propio rango.
    apply(client, wb, add(s1, [(0, 2, 4, 2)], "top", rank=1, style={"b": True}))
    apply(client, wb, column(s1, 2, "1", "9", "3", "8", "2"))
    apply(client, wb, copy(s1, (0, 2, 4, 2), (0, 4, 4, 4)))
    tops = [r for r in rules_of(client, wb, s1) if r["type"] == "top"]
    assert sorted(r["ranges"][0][1] for r in tops) == [2, 4] and len({r["id"] for r in tops}) == 2
    # Pegar solo valores no toca el formato condicional; pegar formatos lo reemplaza en el destino.
    apply(client, wb, copy(s1, (0, 0, 4, 0), (0, 4, 4, 4), what="values"))
    assert any(r["ranges"] == [[0, 4, 4, 4]] for r in rules_of(client, wb, s1))
    apply(client, wb, copy(s1, (0, 0, 4, 0), (0, 4, 4, 4), what="formats"))
    # La regla pegada hace lo mismo que la de la columna A (fórmula relativa): se suma a esa regla.
    rules = rules_of(client, wb, s1)
    assert [r["ranges"] for r in rules if r["type"] == "cell"] == [[[0, 0, 4, 0], [0, 4, 4, 4]]]
    assert [r["ranges"] for r in rules if r["type"] == "top"] == [[[0, 2, 4, 2]]]

    def in_e():
        return any([0, 4, 4, 4] in r["ranges"] for r in rules_of(client, wb, s1))

    # Borrar contenido no lo quita; borrar formatos sí.
    apply(client, wb, {"type": "clear", "sheet": s1, "range": [0, 4, 4, 4], "what": "contents"})
    assert in_e()
    res = apply(client, wb, {"type": "clear", "sheet": s1, "range": [0, 4, 4, 4], "what": "formats"})
    assert not in_e()
    apply(client, wb, *res["inverse"], kind="undo")
    assert in_e()


def test_cut_moves_the_rule_with_its_cells(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "1", "9", "3", "8", "2"), column(s1, 1, "5", "5", "5", "5", "5"))
    apply(client, wb, add(s1, [(0, 0, 4, 0)], "top", rank=1, style={"b": True}))
    apply(client, wb, add(s1, [(0, 0, 4, 0)], "cell", op="gt", f1="=B1", style=RED))
    cell_id, top_id = (r["id"] for r in rules_of(client, wb, s1))
    # Mover A2:A3 a D2:D3: las reglas siguen con las celdas (y la de «superiores» sigue comparando las mismas).
    res = apply(client, wb, copy(s1, (1, 0, 2, 0), (1, 3, 2, 3), cut=True))
    rules = rules_of(client, wb, s1)
    top = next(r for r in rules if r["type"] == "top")
    assert top["id"] == top_id and top["ranges"] == [[0, 0, 0, 0], [1, 3, 2, 3], [3, 0, 4, 0]]
    assert {k for k, v in marks(client, wb, s1).items() if v.get("s", {}).get("b")} == {(1, 3)}  # el 9, ahora en D2
    # La fórmula de la parte movida sigue leyendo B2 y B3 (como una fórmula movida): ya no hace lo mismo que la que
    # queda en A, así que va aparte, justo después.
    assert rules[0]["id"] == cell_id and [r["type"] for r in rules] == ["cell", "cell", "top"]
    assert rules[1]["ranges"] == [[1, 3, 2, 3]] and rules[1]["f1"] == "=B2"
    assert set(fills(client, wb, s1)) == {(1, 3), (3, 0)}
    # Con la columna fija ($B1), la parte movida hace lo mismo que el resto: sigue siendo una sola regla.
    apply(client, wb, *res["inverse"], kind="undo")
    rule = {"type": "cell", "op": "gt", "f1": "=$B1", "style": RED}
    apply(client, wb, {"type": "cf_edit", "sheet": s1, "id": cell_id, "rule": rule})
    res = apply(client, wb, copy(s1, (1, 0, 2, 0), (1, 3, 2, 3), cut=True))
    assert [r["type"] for r in rules_of(client, wb, s1)] == ["cell", "top"]
    apply(client, wb, *res["inverse"], kind="undo")
    assert [r["ranges"] for r in rules_of(client, wb, s1)] == [[[0, 0, 4, 0]], [[0, 0, 4, 0]]]
    # A otra hoja: se van con las celdas como reglas de esa hoja.
    apply(client, wb, {"type": "sheet_add", "name": "Otra"})
    s2 = next(s["id"] for s in client.get(f"/api/workbooks/{wb['id']}").json()["sheets"] if s["name"] == "Otra")
    apply(client, wb, copy(s2, (0, 0, 1, 0), (0, 0, 1, 0), src_sheet=s1, cut=True))
    moved = rules_of(client, wb, s2)
    assert [r["type"] for r in moved] == ["cell", "top"] and moved[0]["f1"] == "='Hoja 1'!$B1"
    assert [r["ranges"] for r in rules_of(client, wb, s1)] == [[[2, 0, 4, 0]], [[2, 0, 4, 0]]]


def test_manage_rules_edit_move_delete_and_clear(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, column(s1, 0, "1", "2", "3"))
    for value in ("1", "2", "3"):
        apply(client, wb, add(s1, [(0, 0, 2, 0)], "cell", op="eq", f1=value, style={"b": True}))
    ids = [r["id"] for r in rules_of(client, wb, s1)]
    assert [r["f1"] for r in rules_of(client, wb, s1)] == ["3", "2", "1"]  # la nueva, primero
    res = apply(client, wb, {"type": "cf_move", "sheet": s1, "id": ids[0], "position": 2})
    assert [r["id"] for r in rules_of(client, wb, s1)] == [ids[1], ids[2], ids[0]]
    assert res["op_id"] > 0 and client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "cond_format"
    apply(client, wb, *res["inverse"], kind="undo")
    assert [r["id"] for r in rules_of(client, wb, s1)] == ids
    # «Se aplica a»: otra celda; sin cambiar la regla, sus fórmulas se mueven con su ancla.
    apply(client, wb, {"type": "cf_edit", "sheet": s1, "id": ids[1], "ranges": [[1, 0, 1, 0]]})
    assert rules_of(client, wb, s1)[1]["ranges"] == [[1, 0, 1, 0]]
    apply(client, wb, {"type": "cf_delete", "sheet": s1, "ids": [ids[2]]})
    assert [r["id"] for r in rules_of(client, wb, s1)] == ids[:2]
    # Borrar reglas de las celdas seleccionadas recorta; de toda la hoja, las quita todas.
    apply(client, wb, {"type": "cf_clear", "sheet": s1, "ranges": [[0, 0, 0, 0]]})
    assert [r["ranges"] for r in rules_of(client, wb, s1)] == [[[1, 0, 2, 0]], [[1, 0, 1, 0]]]
    res = apply(client, wb, {"type": "cf_clear", "sheet": s1})
    assert rules_of(client, wb, s1) == []
    apply(client, wb, *res["inverse"], kind="undo")
    assert len(rules_of(client, wb, s1)) == 2
    # Lo que no cambia nada no sube la revisión; una regla que ya no existe es un error claro.
    same = apply(client, wb, {"type": "cf_move", "sheet": s1, "id": ids[0], "position": 0})
    assert same["op_id"] == 0
    gone = apply(client, wb, {"type": "cf_delete", "sheet": s1, "ids": ["nada"]}, status=404)
    assert gone["error"]["code"] == "cond_format.not_found"


@pytest.mark.parametrize(
    ("spec", "code", "field"),
    [
        ({"type": "cell", "op": "between", "f1": "1"}, "cond_format.missing_value", "f2"),
        ({"type": "cell", "op": "contains", "f1": "1"}, "cond_format.invalid_operator", "op"),
        ({"type": "formula", "f1": "=SUMA(A1"}, "cond_format.invalid_formula", "f1"),
        ({"type": "text", "op": "contains", "f1": "  "}, "cond_format.missing_value", "f1"),
        ({"type": "date"}, "cond_format.missing_value", "period"),
        ({"type": "top", "rank": 101, "percent": True}, "cond_format.invalid_value", "rank"),
        (
            {"type": "scale", "scale": [{"kind": "max", "color": "#FF0000"}, {"kind": "min", "color": "#00FF00"}]},
            "cond_format.invalid_point",
            "scale",
        ),
        (
            {
                "type": "scale",
                "scale": [
                    {"kind": "num", "value": "9", "color": "#FF0000"},
                    {"kind": "num", "value": "1", "color": "#00FF00"},
                ],
            },
            "cond_format.min_max",
            "scale",
        ),
        (
            {"type": "scale", "scale": [{"kind": "min"}, {"kind": "max", "color": "#00FF00"}]},
            "cond_format.missing_color",
            "scale",
        ),
        ({"type": "bar", "bar": {"low": {"kind": "percent", "value": "150"}}}, "cond_format.invalid_value", "bar"),
        (
            {"type": "icons", "icons": {"set": "4Rating", "points": [{"value": "50"}]}},
            "cond_format.icon_points",
            "icons",
        ),
    ],
)
def test_the_dialog_rejects_incomplete_rules(client, spec, code, field):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    res = client.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [add(s1, [(0, 0, 0, 0)], **{"type_": spec.pop("type")}, **spec)]},
    )
    assert res.status_code == 422, res.text
    error = res.json()["error"]
    assert (error["code"], error.get("field")) == (code, field)


def test_limits_permissions_and_copies(client, make_client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, add(s1, [(0, 0, 0, 0)], "errors", style={"b": True}))
    monkeypatch.setattr(condformat, "MAX_RULES", 1)
    res = apply(client, wb, add(s1, [(0, 1, 0, 1)], "errors", style={"b": True}), status=422)
    assert res["error"]["code"] == "sheet.cond_format_too_complex"
    monkeypatch.undo()
    big = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/cond-formats/marks?r0=0&c0=0&r1=999&c1=25")
    assert big.status_code == 422
    # Otra organización no ve ni el formato ni las reglas.
    other = make_client()
    other.register("eva@example.com", org="Otra")
    assert other.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/cond-formats/marks?r0=0&c0=0&r1=9&c1=9").status_code == 404
    assert other.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/cond-formats").status_code == 404
    # Duplicar la hoja o el libro conserva las reglas.
    dup = apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    assert [s["cond_formats"][0]["type"] for s in dup["sheets"]] == ["errors", "errors"]
    copy_ = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    assert copy_["sheets"][0]["cond_formats"][0]["type"] == "errors"
