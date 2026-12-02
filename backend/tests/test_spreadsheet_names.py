"""REQUIEM Spreadsheet — nombres definidos: crear, cambiar, renombrar y borrar (con deshacer exacto), alcance de hoja
y de libro, recálculo de las fórmulas que los usan y ajuste al cambiar la estructura del libro."""

import pytest

from app.sheets.calc.xl import XlError
from tests.sheet_book import MemoryBook
from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_formulas import add_sheet, inputs, n, values


def err(code):
    return {"t": "e", "v": code}


def define(name, formula, **kw):
    return {"type": "name_put", "name": name, "formula": formula, **kw}


def code(body):
    return body["error"]["code"]


def names(client, wb):
    return client.get(f"/api/workbooks/{wb['id']}").json()["names"]


def test_names_in_the_evaluator():
    book = MemoryBook({"Datos": {"A1": 10, "A2": 20, "A3": 30, "B1": 0.16}, "Otra": {"A1": 5}})
    book.define("Ventas", "=Datos!$A$1:$A$3")
    book.define("Tasa", "=Datos!$B$1")
    book.define("Total", "=SUMA(Ventas)*(1+Tasa)")
    book.define("Uno", "=Dos+1")
    book.define("Dos", "=Uno+1")
    book.define("Local", "=1", scope="Otra")
    book.define("Local", "=2")
    f = book.formula
    assert f("=SUMA(Ventas)") == 60.0 and f("=suma(ventas)") == 60.0  # sin distinguir mayúsculas
    assert f("=Total") == pytest.approx(69.6)  # un nombre que usa otros nombres
    assert f("=INDICE(Ventas;2)") == 20.0 and f("=FILAS(Ventas)") == 3.0  # un rango con nombre es una referencia
    assert f("=Uno") == XlError("#REF!")  # nombres que se usan entre sí: ciclo
    assert f("=NoExiste") == XlError("#NAME?")
    assert f("=Local", "Otra") == 1.0 and f("=Local") == 2.0  # primero el nombre de la hoja, luego el del libro
    assert f('=SUMA(INDIRECTO("Ventas"))') == 60.0  # INDIRECTO entiende un nombre que es un rango, como Excel
    assert f('=INDIRECTO("Tasa")') == 0.16 and f('=INDIRECTO("Total")') == XlError("#REF!")  # una fórmula no es rango
    assert f('=INDIRECTO("NoExiste")') == XlError("#REF!")


def test_define_change_rename_and_delete_names_with_exact_undo(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(s1, (0, 0, "10"), (1, 0, "20"), (2, 0, "30"), (0, 1, "0.16"), (5, 2, "=SUMA(Ventas)*(1+Tasa)")),
    )
    assert values(client, wb, s1)[(5, 2)] == err("#NAME?")

    # Definirlos recalcula las fórmulas que ya los usaban. Las referencias quedan con hoja y fijas ($).
    out = apply(client, wb, define("Ventas", "A1:A3", home=s1), define("tasa", "='Hoja 1'!B1", comment=" IVA "))
    assert out["names"] == [
        {"name": "tasa", "scope": None, "formula": "='Hoja 1'!$B$1", "comment": "IVA"},
        {"name": "Ventas", "scope": None, "formula": "='Hoja 1'!$A$1:$A$3", "comment": None},
    ]
    assert names(client, wb) == out["names"]  # se guardan con el libro
    assert any((c["r"], c["c"]) == (5, 2) for c in out["cells"])
    assert values(client, wb, s1)[(5, 2)] == n(pytest.approx(69.6))

    # Cambiar una celda del rango con nombre recalcula a quien usa el nombre.
    apply(client, wb, put(s1, (0, 0, "100")))
    assert values(client, wb, s1)[(5, 2)] == n(pytest.approx(174))

    # Cambiar la definición recalcula; deshacer la devuelve igual.
    change = apply(client, wb, define("Ventas", "A1:A2", home=s1, old_name="Ventas"))
    assert values(client, wb, s1)[(5, 2)] == n(pytest.approx(139.2))
    apply(client, wb, *change["inverse"], kind="undo")
    assert values(client, wb, s1)[(5, 2)] == n(pytest.approx(174))
    assert next(x for x in names(client, wb) if x["name"] == "Ventas")["formula"] == "='Hoja 1'!$A$1:$A$3"

    # Renombrar cambia el nombre también en las fórmulas (como Excel); deshacer y rehacer, exactos.
    before = names(client, wb)
    rename = apply(client, wb, define("Ingresos", "='Hoja 1'!$A$1:$A$3", old_name="Ventas"))
    assert inputs(client, wb, s1)[(5, 2)] == "=SUMA(Ingresos)*(1+Tasa)"
    assert values(client, wb, s1)[(5, 2)] == n(pytest.approx(174))
    undo = apply(client, wb, *rename["inverse"], kind="undo")
    assert inputs(client, wb, s1)[(5, 2)] == "=SUMA(Ventas)*(1+Tasa)" and names(client, wb) == before
    apply(client, wb, *undo["inverse"], kind="redo")
    assert inputs(client, wb, s1)[(5, 2)] == "=SUMA(Ingresos)*(1+Tasa)"
    assert [x["name"] for x in names(client, wb)] == ["Ingresos", "tasa"]

    # Rastrear precedentes muestra también los rangos a los que se llega por un nombre.
    trace = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=5&c=2").json()
    assert [(p["label"], p["range"]) for p in trace["precedents"]] == [
        ("Ingresos: 'Hoja 1'!$A$1:$A$3", [0, 0, 2, 0]),
        ("tasa: 'Hoja 1'!$B$1", [0, 1, 0, 1]),
    ]
    a1_users = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=0&c=0").json()["dependents"]
    assert [(d["r"], d["c"]) for d in a1_users] == [(5, 2)]  # A1 la lee C6, a través del nombre

    # Borrar deja #NAME? (como Excel); deshacer lo trae de vuelta.
    gone = apply(client, wb, {"type": "name_delete", "name": "TASA"})
    assert values(client, wb, s1)[(5, 2)] == err("#NAME?")
    apply(client, wb, *gone["inverse"], kind="undo")
    assert values(client, wb, s1)[(5, 2)] == n(pytest.approx(174))
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert (
        history[-1]["kind"] == "cells" and sum(h["kind"] == "names" for h in history) == 4
    )  # definir, cambiar, renombrar, borrar


def test_name_rules_and_errors(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    for bad in ("A1", "$B$2", "r1c1", "R", "c", "1abc", "con espacio", "VERDADERO", "true", "x-y", " "):
        assert code(apply(client, wb, define(bad, "=1"), status=422)) == "name.invalid", bad
    assert code(apply(client, wb, define("", "=1"), status=422)) == "request.invalid"
    assert code(apply(client, wb, define("Ok", "=SUMA(1;"), status=422)) == "name.invalid_formula"
    apply(client, wb, define("_Tasa.IVA", "=16%"), define("Año2026", "=2026"))
    assert code(apply(client, wb, define("_TASA.iva", "=1"), status=409)) == "name.taken"
    assert code(apply(client, wb, {"type": "name_delete", "name": "Nada"}, status=404)) == "name.not_found"
    assert code(apply(client, wb, define("Otro", "=1", old_name="Nada"), status=404)) == "name.not_found"
    # Un lote con un error no cambia nada.
    apply(client, wb, define("Bien", "=1"), define("A1", "=2"), status=422)
    assert [x["name"] for x in names(client, wb)] == ["Año2026", "_Tasa.IVA"]
    apply(client, wb, put(s1, (0, 0, "=_Tasa.IVA*100"), (1, 0, "=año2026+1")))
    assert values(client, wb, s1)[(0, 0)] == n(16) and values(client, wb, s1)[(1, 0)] == n(2027)


def test_sheet_scope_wins_over_workbook_scope(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(client, wb, define("Meta", "=100"), define("Meta", "=5", scope=s2))
    apply(client, wb, put(s1, (0, 0, "=Meta")), put(s2, (0, 0, "=Meta")))
    assert values(client, wb, s1)[(0, 0)] == n(100) and values(client, wb, s2)[(0, 0)] == n(5)
    # Renombrar el del libro no toca las fórmulas de la hoja que tiene su propio «Meta».
    apply(client, wb, define("Objetivo", "=100", old_name="Meta"))
    assert inputs(client, wb, s1)[(0, 0)] == "=Objetivo" and inputs(client, wb, s2)[(0, 0)] == "=Meta"
    # Borrar el de la hoja: esa fórmula queda sin nombre (no toma el del libro, que ahora se llama distinto).
    apply(client, wb, {"type": "name_delete", "name": "Meta", "scope": s2})
    assert values(client, wb, s2)[(0, 0)] == err("#NAME?") and values(client, wb, s1)[(0, 0)] == n(100)
    # Duplicar una hoja copia sus nombres de hoja, que apuntan a la copia (como Excel); deshacer los quita.
    apply(client, wb, put(s2, (2, 0, "7"), (3, 0, "=Fila3*2")), define("Fila3", "A3", scope=s2))
    dup = apply(client, wb, {"type": "sheet_duplicate", "sheet": s2})
    copy = dup["new_sheet"]
    copy_name = next(x["name"] for x in dup["sheets"] if x["id"] == copy)
    assert {(x["name"], x["scope"], x["formula"]) for x in dup["names"] if x["scope"] == copy} == {
        ("Fila3", copy, f"='{copy_name}'!$A$3")
    }
    apply(client, wb, put(copy, (2, 0, "8")))
    assert values(client, wb, copy)[(3, 0)] == n(16) and values(client, wb, s2)[(3, 0)] == n(14)
    apply(client, wb, *dup["inverse"], kind="undo")
    assert all(x["scope"] != copy for x in names(client, wb))
    apply(client, wb, {"type": "name_delete", "name": "Fila3", "scope": s2}, put(s2, (2, 0, ""), (3, 0, "")))

    # Eliminar una hoja quita sus nombres; deshacer los devuelve.
    s3 = add_sheet(client, wb)
    apply(client, wb, define("Solo", "=1", scope=s3))
    drop = apply(client, wb, {"type": "sheet_delete", "sheet": s3})
    assert [x["name"] for x in drop["names"]] == ["Objetivo"]
    apply(client, wb, *drop["inverse"], kind="undo")
    assert {(x["name"], x["scope"]) for x in names(client, wb)} == {("Objetivo", None), ("Solo", s3)}


def test_structure_changes_rewrite_name_definitions(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    s3 = add_sheet(client, wb)  # las fórmulas que usan los nombres, aparte
    apply(
        client,
        wb,
        put(s1, (0, 0, "1"), (1, 0, "2"), (2, 0, "3")),
        put(s2, (0, 1, "7")),
        put(s3, (0, 0, "=SUMA(Datos)"), (1, 0, "=Celda*10")),
        define("Datos", "A1:A3", home=s1),
        define("Celda", "B1", home=s2),
    )

    def total():
        return values(client, wb, s3)[(0, 0)]

    def celda():
        return values(client, wb, s3)[(1, 0)]

    def formula(name):
        return next(x["formula"] for x in names(client, wb) if x["name"] == name)

    assert total() == n(6) and celda() == n(70)

    # Insertar una fila dentro del rango lo agranda; deshacer lo deja como estaba.
    ins = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 1, "count": 1})
    assert formula("Datos") == "='Hoja 1'!$A$1:$A$4"
    apply(client, wb, put(s1, (1, 0, "10")))
    assert total() == n(16)
    apply(client, wb, put(s1, (1, 0, "")))
    apply(client, wb, *ins["inverse"], kind="undo")
    assert formula("Datos") == "='Hoja 1'!$A$1:$A$3" and total() == n(6)

    # Renombrar la hoja cambia la definición.
    apply(client, wb, {"type": "sheet_rename", "sheet": s2, "name": "Parámetros"})
    assert formula("Celda") == "=Parámetros!$B$1" and celda() == n(70)

    # Cortar y pegar la celda con nombre: el nombre la sigue.
    apply(
        client,
        wb,
        {"type": "copy", "sheet": s2, "src_sheet": s2, "src": [0, 1, 0, 1], "dst": [4, 4, 4, 4], "cut": True},
    )
    assert formula("Celda") == "=Parámetros!$E$5" and celda() == n(70)

    # Eliminar las filas del rango deja #REF! en el nombre y en lo que lo usa; deshacer lo devuelve todo.
    gone = apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 0, "count": 3})
    assert formula("Datos") == "=#REF!" and total() == err("#REF!")
    apply(client, wb, *gone["inverse"], kind="undo")
    assert formula("Datos") == "='Hoja 1'!$A$1:$A$3" and total() == n(6)

    # Eliminar la hoja a la que apunta un nombre del libro: #REF! (el nombre se queda, como en Excel).
    drop = apply(client, wb, {"type": "sheet_delete", "sheet": s2})
    assert formula("Celda") == "=#REF!" and celda() == err("#REF!")
    apply(client, wb, *drop["inverse"], kind="undo")
    assert formula("Celda") == "=Parámetros!$E$5" and celda() == n(70)


def test_names_survive_duplicate(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(client, wb, put(s2, (0, 0, "=Local+Global")), define("Global", "=1"), define("Local", "=2", scope=s2))
    copy = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    copy_s2 = copy["sheets"][1]["id"]
    assert {(x["name"], x["scope"]) for x in copy["names"]} == {("Global", None), ("Local", copy_s2)}
    assert values(client, copy, copy_s2)[(0, 0)] == n(3)
