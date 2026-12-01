"""REQUIEM Spreadsheet — fase 2: recálculo en el servidor con dependencias guardadas, ajuste de referencias al
cambiar la estructura (con deshacer exacto), volátiles, modo manual, duplicar libros y límites."""

from app.sheets.calc import engine
from tests.test_spreadsheet import apply, cells, new_book, put, snapshot


def values(client, wb, sheet, rect=(0, 0, 30, 10)):
    return {k: v["v"] for k, v in cells(client, wb, sheet, rect).items()}


def inputs(client, wb, sheet, rect=(0, 0, 30, 10)):
    return {k: v["i"] for k, v in cells(client, wb, sheet, rect).items()}


def n(x):
    return {"t": "n", "v": x}


def add_sheet(client, wb):
    return apply(client, wb, {"type": "sheet_add"})["new_sheet"]


def test_chains_cross_sheet_cycles_and_one_batch_updates_everything(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    out = apply(
        client,
        wb,
        put(s1, (0, 0, "10"), (1, 0, "=A1*2"), (2, 0, "=a2+1"), (0, 1, "=suma(A1:A3)"), (4, 0, "=A6"), (5, 0, "=A5")),
        put(s2, (0, 0, "='Hoja 1'!A1*10"), (1, 0, '=SI(\'Hoja 1\'!A3>20;"alto";"bajo")'), (2, 0, "=1+")),
    )
    got = values(client, wb, s1)
    assert got[(1, 0)] == n(20) and got[(2, 0)] == n(21) and got[(0, 1)] == n(51)
    assert inputs(client, wb, s1)[(2, 0)] == "=A2+1" and inputs(client, wb, s1)[(0, 1)] == "=SUMA(A1:A3)"  # como Excel
    assert got[(4, 0)] == {"t": "e", "v": "#REF!"} and got[(4, 0)] == got[(5, 0)]  # referencia circular
    other = values(client, wb, s2)
    assert (
        other[(0, 0)] == n(100)
        and other[(1, 0)] == {"t": "s", "v": "alto"}
        and other[(2, 0)] == {"t": "e", "v": "#ERROR!"}
    )
    assert any(c["sheet"] == s2 and c["v"] == n(100) for c in out["cells"])  # la respuesta trae lo recalculado

    # Un solo cambio actualiza toda la cadena, en las dos hojas, en la misma respuesta.
    out = apply(client, wb, put(s1, (0, 0, "1")))
    changed = {(c["sheet"], c["r"], c["c"]): c["v"] for c in out["cells"]}
    assert changed[(s1, 1, 0)] == n(2) and changed[(s1, 2, 0)] == n(3) and changed[(s1, 0, 1)] == n(6)
    assert changed[(s2, 0, 0)] == n(10) and changed[(s2, 1, 0)] == {"t": "s", "v": "bajo"}
    # Romper el ciclo lo arregla; deshacer lo vuelve a crear.
    fix = apply(client, wb, put(s1, (5, 0, "7")))
    assert values(client, wb, s1)[(4, 0)] == n(7)
    apply(client, wb, *fix["inverse"], kind="undo")
    assert values(client, wb, s1)[(4, 0)] == {"t": "e", "v": "#REF!"}
    # Dar formato a una celda que otras leen no recalcula nada más.
    out = apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 0]], "patch": {"b": True}})
    assert [(c["r"], c["c"]) for c in out["cells"]] == [(0, 0)]


def test_inserting_and_deleting_rows_adjusts_formulas_everywhere_and_undoes_exactly(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(
        client,
        wb,
        put(
            s1,
            (0, 0, "1"),
            (1, 0, "2"),
            (2, 0, "3"),
            (3, 0, "4"),
            (5, 2, "=SUMA(A1:A4)"),
            (6, 2, "=A3*10"),
            (7, 2, "=SUMA(A:A)"),
        ),
        put(s2, (0, 0, "='Hoja 1'!A4"), (1, 0, "=SUMA('Hoja 1'!A2:A3)")),
    )
    before = snapshot(client, wb, s1), cells(client, wb, s2)
    # Insertar una fila arriba de la 2: todo lo que estaba debajo baja y las fórmulas lo siguen.
    out = apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 1, "count": 1})
    assert inputs(client, wb, s1)[(6, 2)] == "=SUMA(A1:A5)" and inputs(client, wb, s1)[(7, 2)] == "=A4*10"
    assert inputs(client, wb, s2) == {(0, 0): "='Hoja 1'!A5", (1, 0): "=SUMA('Hoja 1'!A3:A4)"}
    assert values(client, wb, s2) == {(0, 0): n(4), (1, 0): n(5)}
    apply(client, wb, *out["inverse"], kind="undo")
    assert (snapshot(client, wb, s1), cells(client, wb, s2)) == before

    # Eliminar las filas 2 y 3: lo que solo leía esas celdas queda #REF!; los rangos se encogen y se recalculan.
    out = apply(client, wb, {"type": "delete_rows", "sheet": s1, "at": 1, "count": 2})
    got_in, got_v = inputs(client, wb, s1), values(client, wb, s1)
    assert got_in[(3, 2)] == "=SUMA(A1:A2)" and got_v[(3, 2)] == n(5)
    assert got_in[(4, 2)] == "=#REF!*10" and got_v[(4, 2)] == {"t": "e", "v": "#REF!"}
    assert got_v[(5, 2)] == n(5)  # =SUMA(A:A) no cambia de texto pero sí de valor
    assert inputs(client, wb, s2) == {(0, 0): "='Hoja 1'!A2", (1, 0): "=SUMA(#REF!)"}
    apply(client, wb, *out["inverse"], kind="undo")
    assert (snapshot(client, wb, s1), cells(client, wb, s2)) == before  # incluso lo que había quedado en #REF!


def test_columns_rename_and_delete_sheets(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(client, wb, put(s1, (0, 0, "5"), (0, 2, "=A1+1")), put(s2, (0, 0, "='Hoja 1'!C1*2")))
    apply(client, wb, {"type": "insert_cols", "sheet": s1, "at": 1, "count": 2})
    assert inputs(client, wb, s1)[(0, 4)] == "=A1+1" and inputs(client, wb, s2)[(0, 0)] == "='Hoja 1'!E1*2"
    out = apply(client, wb, {"type": "sheet_rename", "sheet": s1, "name": "Ventas"})
    assert inputs(client, wb, s2)[(0, 0)] == "=Ventas!E1*2" and values(client, wb, s2)[(0, 0)] == n(12)
    apply(client, wb, *out["inverse"], kind="undo")
    assert inputs(client, wb, s2)[(0, 0)] == "='Hoja 1'!E1*2"
    # Eliminar la hoja deja #REF! (como Excel); deshacer la trae de vuelta con sus fórmulas.
    out = apply(client, wb, {"type": "sheet_delete", "sheet": s1})
    assert inputs(client, wb, s2)[(0, 0)] == "=#REF!*2" and values(client, wb, s2)[(0, 0)] == {"t": "e", "v": "#REF!"}
    apply(client, wb, *out["inverse"], kind="undo")
    assert inputs(client, wb, s2)[(0, 0)] == "='Hoja 1'!E1*2" and values(client, wb, s2)[(0, 0)] == n(12)


def test_fill_cut_and_paste_adjust_references(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "1"), (1, 0, "2"), (2, 0, "3"), (0, 1, "=A1*$A$1*10")))
    apply(
        client,
        wb,
        {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [0, 1, 0, 1], "dst": [1, 1, 2, 1], "fill": True},
    )
    assert [inputs(client, wb, s1)[(r, 1)] for r in range(3)] == ["=A1*$A$1*10", "=A2*$A$1*10", "=A3*$A$1*10"]
    assert [values(client, wb, s1)[(r, 1)] for r in range(3)] == [n(10), n(20), n(30)]
    # Cortar A1:A3 y pegarlo en D5: las fórmulas que leían esas celdas las siguen.
    before = snapshot(client, wb, s1)
    out = apply(
        client,
        wb,
        {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [0, 0, 2, 0], "dst": [4, 3, 4, 3], "cut": True},
    )
    assert inputs(client, wb, s1)[(1, 1)] == "=D6*$D$5*10" and values(client, wb, s1)[(1, 1)] == n(20)
    apply(client, wb, *out["inverse"], kind="undo")
    assert snapshot(client, wb, s1) == before
    # Pegar solo valores ahora sí copia el resultado de la fórmula.
    apply(
        client,
        wb,
        {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [2, 1, 2, 1], "dst": [9, 0, 9, 0], "what": "values"},
    )
    assert cells(client, wb, s1)[(9, 0)]["i"] == "30"


def test_volatile_functions_manual_mode_recalc_and_duplicates(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    assert client.get(f"/api/workbooks/{wb['id']}").json()["needs_recalc"] is None
    apply(client, wb, put(s1, (0, 0, "=HOY()"), (0, 1, "=A1+1"), (1, 0, "2"), (1, 1, "=A2*3")))
    got = cells(client, wb, s1)
    assert (
        got[(0, 0)]["s"] == {"nf": "dd/mm/yyyy"}
        and got[(0, 0)]["v"]["t"] == "n"
        and got[(0, 1)]["v"]["v"] == got[(0, 0)]["v"]["v"] + 1
    )
    assert client.get(f"/api/workbooks/{wb['id']}").json()["needs_recalc"] == "volatile"
    # Recalcular sin que cambie nada no ensucia el historial ni sube la revisión.
    revision = client.get(f"/api/workbooks/{wb['id']}").json()["revision"]
    out = apply(client, wb, {"type": "recalc", "scope": "volatile"})
    assert out["revision"] == revision and out["cells"] == [] and out["inverse"] == []
    # Modo manual: lo que se escribe se calcula, lo que depende de ello espera a «Calcular ahora».
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"calc": "manual"}})
    apply(client, wb, put(s1, (1, 0, "5")))
    assert values(client, wb, s1)[(1, 1)] == n(6)
    apply(client, wb, {"type": "recalc"})
    assert values(client, wb, s1)[(1, 1)] == n(15)
    # Duplicar el libro: la copia tiene sus propias dependencias.
    client.send("PATCH", f"/api/workbooks/{wb['id']}", json={"settings": {"calc": "auto"}})
    copy = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    cs = copy["sheets"][0]["id"]
    assert values(client, copy, cs)[(1, 1)] == n(15)
    apply(client, copy, put(cs, (1, 0, "10")))
    assert values(client, copy, cs)[(1, 1)] == n(30) and values(client, wb, s1)[(1, 1)] == n(15)


def test_recalc_limit_rejects_the_whole_batch(client, monkeypatch):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, *[(r, 1, f"=A{r + 1}*2") for r in range(5)]))
    monkeypatch.setattr(engine, "MAX_EVALUATIONS", 3)
    r = client.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [put(s1, (0, 0, "1"), (1, 0, "1"), (2, 0, "1"), (3, 0, "1"))]},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "sheet.recalc_too_large"
    assert 0 not in [k[1] for k in cells(client, wb, s1)]  # el lote rechazado no dejó nada a medias


def test_function_catalog_and_trace(client):
    from app.sheets.calc.functions.catalog import missing_help

    client.register("ana@example.com")
    assert missing_help() == []  # toda función calculable tiene su ayuda
    fns = client.get("/api/workbooks/functions").json()
    vlookup = next(f for f in fns if f["name"] == "VLOOKUP")
    assert vlookup["es"] == "BUSCARV" and vlookup["family"] == "lookup" and "valor_buscado" in vlookup["args"]["es"]
    assert len(fns) >= 190 and {f["name"] for f in fns if f["volatile"]} >= {"TODAY", "NOW", "RAND"}
    wb, s1 = new_book(client)
    s2 = add_sheet(client, wb)
    apply(
        client,
        wb,
        put(s1, (0, 0, "1"), (0, 1, "=A1*2"), (0, 2, "=SUMA(A1:B1;Nada!A1)")),
        put(s2, (0, 0, "='Hoja 1'!A1")),
    )
    got = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=0&c=2").json()
    assert got["formula"] == "=SUMA(A1:B1;Nada!A1)"
    assert [p["label"] for p in got["precedents"]] == ["A1:B1", "Nada!A1"] and got["precedents"][1]["sheet"] is None
    deps = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/trace?r=0&c=0").json()["dependents"]
    assert {(d["name"], d["r"], d["c"]) for d in deps} == {("Hoja 1", 0, 1), ("Hoja 1", 0, 2), ("Hoja 2", 0, 0)}
    errs = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/errors").json()
    assert [(e["r"], e["c"], e["error"]) for e in errs] == [(0, 2, "#REF!")]  # «Nada» no es una hoja
    apply(client, wb, put(s1, (3, 0, "=1/0"), (4, 0, "=NOEXISTE()")))
    errs = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/errors").json()
    assert [(e["r"], e["c"], e["error"]) for e in errs] == [(0, 2, "#REF!"), (3, 0, "#DIV/0!"), (4, 0, "#NAME?")]
