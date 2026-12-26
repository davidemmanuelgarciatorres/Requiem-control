"""Herramientas de datos (Fase 5): quitar duplicados, texto en columnas, limpieza, estadísticas y consolidar."""

import uuid

import pytest

from app.sheets import cleanup, consolidate, textcols
from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_drawings import undo


def code(res):
    return res["error"]["code"]


def grid(client, wb, s, rect):
    """Lo que hay escrito en un rango, por filas ("" = vacía)."""
    got = cells(client, wb, s, rect)
    r0, c0, r1, c1 = rect
    return [[(got.get((r, c)) or {}).get("i") or "" for c in range(c0, c1 + 1)] for r in range(r0, r1 + 1)]


def rows_of(s, rows, r0=0, c0=0):
    return put(s, *((r0 + i, c0 + j, v) for i, row in enumerate(rows) for j, v in enumerate(row) if v != ""))


@pytest.fixture
def book(client):
    client.register("ana@example.com")
    return new_book(client)


# --------------------------------------------------------------------------- quitar duplicados


def test_remove_duplicates_keeps_the_first_and_undoes(client, book):
    wb, s = book
    data = [
        ["Nombre", "Ciudad", "N"],
        ["Ana", "León", "1"],
        ["Beto", "Lima", "2"],
        ["ana", "LEÓN", "3"],
        ["Ana", "Quito", "4"],
    ]
    apply(client, wb, rows_of(s, data), put(s, (4, 4, "fuera"), (6, 0, "=C2+C3")))
    op = {"type": "remove_duplicates", "sheet": s, "range": [0, 0, 4, 2], "columns": [0, 1], "header": True}
    res = apply(client, wb, op)
    assert res["info"]["removed"] == 1 and res["info"]["unique"] == 3
    assert grid(client, wb, s, (0, 0, 4, 2)) == [*data[:3], data[4], ["", "", ""]]
    assert cells(client, wb, s)[(4, 4)]["i"] == "fuera"  # lo de fuera del rango no se mueve
    undo(client, wb, res)
    assert grid(client, wb, s, (0, 0, 4, 2)) == data and cells(client, wb, s)[(6, 0)]["v"]["v"] == 3
    # Solo por nombre se van dos; el encabezado cuenta como dato si no se dice lo contrario.
    res = apply(client, wb, {**op, "columns": [0]})
    assert res["info"] == {**res["info"], "removed": 2, "unique": 2}
    undo(client, wb, res)
    assert apply(client, wb, {**op, "columns": [2], "header": False})["info"]["unique"] == 5
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "data"


def test_remove_duplicates_blank_rows_and_refusals(client, book):
    wb, s = book
    apply(client, wb, put(s, (0, 0, "a"), (3, 0, "a"), (4, 0, "=1/2"), (5, 0, "0.5")))
    op = {"type": "remove_duplicates", "sheet": s, "range": [0, 0, 999, 0], "columns": [0]}
    res = apply(client, wb, op)
    assert (res["info"]["removed"], res["info"]["unique"]) == (2, 2)  # las filas vacías se quedan
    assert grid(client, wb, s, (0, 0, 4, 0)) == [["a"], [""], [""], ["=1/2"], [""]]
    assert code(apply(client, wb, {**op, "columns": [1]}, status=422)) == "sheet.dedupe_column"
    assert code(apply(client, wb, {**op, "columns": [0, 0]}, status=422)) == "sheet.dedupe_column"
    hid = apply(client, wb, {"type": "hide", "sheet": s, "axis": "row", "start": 1, "end": 1})
    assert code(apply(client, wb, op, status=422)) == "sheet.dedupe_hidden"
    undo(client, wb, hid)
    apply(client, wb, {"type": "merge", "sheet": s, "range": [0, 0, 1, 0]})
    assert code(apply(client, wb, op, status=422)) == "sheet.dedupe_merged"


# --------------------------------------------------------------------------- texto en columnas


def test_split_rules():
    split = textcols.split_delimited
    assert split('a,"b, c",d', ",") == ["a", "b, c", "d"] and split('"di ""hola""",x', ",") == ['di "hola"', "x"]
    assert split("a,,b,", ",") == ["a", "", "b", ""] and split(" a   b ", " ", consecutive=True) == ["a", "b"]
    assert split("a;b c", "; ") == ["a", "b", "c"] and split("", ",") == [""] and split('5" x', " ") == ['5"', "x"]
    assert split("'a,b',c", ",", qualifier="'") == ["a,b", "c"] and split('"a,b"', ",", qualifier="") == ['"a', 'b"']
    assert textcols.split_fixed("ABC 123", [3, 3, 99]) == ["ABC", "123"]


def test_text_to_columns(client, book):
    wb, s = book
    data = [["Ana,007,12"], ["Beto,010,=1+1"], [""], ["Sola"]]
    apply(client, wb, rows_of(s, data))
    op = {
        "type": "text_to_columns",
        "sheet": s,
        "range": [0, 0, 999, 0],
        "delimiters": ",",
        "formats": ["general", "text"],
    }
    res = apply(client, wb, op)
    assert (res["info"]["split_rows"], res["info"]["split_cols"]) == (3, 3)
    got = cells(client, wb, s)
    assert got[(0, 1)]["v"] == {"t": "s", "v": "007"} and got[(0, 2)]["v"] == {"t": "n", "v": 12}
    assert got[(1, 2)]["v"] == {"t": "s", "v": "=1+1"}  # partir datos no crea fórmulas
    assert got[(3, 0)]["i"] == "Sola" and (3, 1) not in got
    undo(client, wb, res)
    assert grid(client, wb, s, (0, 0, 3, 1)) == [[r[0], ""] for r in data]
    # Otro destino, saltando una columna; avisa antes de escribir encima.
    apply(client, wb, put(s, (1, 4, "ocupada")))
    there = {**op, "dest": [0, 4], "formats": ["general", "skip"]}
    assert code(apply(client, wb, there, status=422)) == "sheet.split_overwrite"
    apply(client, wb, {**there, "replace": True})
    assert grid(client, wb, s, (0, 4, 1, 5)) == [["Ana", "12"], ["Beto", "'=1+1"]] and grid(
        client, wb, s, (0, 0, 0, 0)
    ) == [["Ana,007,12"]]
    # Ancho fijo sobre un número con formato: se parte como se ve.
    apply(client, wb, put(s, (8, 0, "$1,250.00")))
    apply(client, wb, {"type": "text_to_columns", "sheet": s, "range": [8, 0, 8, 0], "mode": "fixed", "widths": [1]})
    assert cells(client, wb, s)[(8, 0)]["v"]["v"] == "$" and cells(client, wb, s)[(8, 1)]["v"]["v"] == 1250
    assert code(apply(client, wb, {**op, "range": [0, 0, 3, 1]}, status=422)) == "sheet.split_one_column"
    assert code(apply(client, wb, {**op, "delimiters": ""}, status=422)) == "sheet.split_no_delimiter"


# --------------------------------------------------------------------------- limpieza


def test_cleanup_rules():
    def fix(raw, *fixes):
        return cleanup.fixed_input(raw, fixes)

    assert fix("  Ana\u00a0  López ", "trim") == "Ana López" and fix("Ana López", "trim") is None
    assert fix("a\nb\u200b", "nonprinting") == "a b" and fix("   ", "trim") == ""
    assert fix("'12.5", "numbers") == "12.5" and fix("'$1,200 ", "numbers") == "$1,200"
    assert fix("'00123", "numbers") is None and fix("'4111111111111111", "numbers") is None  # códigos, no números
    assert fix("' 00123", "trim") == "'00123" and fix('=A1&" "', "trim", "nonprinting", "numbers") is None
    assert (
        fix("12", "numbers") is None
        and fix("'  =x", "trim") == "'=x"
        and fix("29/11/2026 x ", "trim") == "29/11/2026 x"
    )


def test_cleanup_survey_and_fix(client, book, make_client):
    wb, s = book
    apply(client, wb, rows_of(s, [[" Ana ", "'12"], ["Beto\u200b", "3"], ["Caro", "4"], ["caro", "4"]]))
    url = f"/api/workbooks/{wb['id']}/sheets/{s}/cleanup?r0=0&c0=0&r1=99&c1=5"
    got = client.get(url).json()
    assert {k: got[k] for k in ("trim", "nonprinting", "numbers", "duplicates", "cells", "truncated")} == {
        "trim": 1, "nonprinting": 1, "numbers": 1, "duplicates": 1, "cells": 8, "truncated": False,
    }  # fmt: skip
    res = apply(
        client,
        wb,
        {
            "type": "clean_text",
            "sheet": s,
            "ranges": [[0, 0, 99, 5], [0, 0, 1, 0]],
            "fixes": ["trim", "nonprinting", "numbers"],
        },
    )
    assert res["info"]["cleaned"] == 3
    assert grid(client, wb, s, (0, 0, 1, 1)) == [["Ana", "12"], ["Beto", "3"]]
    assert cells(client, wb, s)[(0, 1)]["v"] == {"t": "n", "v": 12}
    undo(client, wb, res)
    assert grid(client, wb, s, (0, 0, 0, 1)) == [[" Ana ", "'12"]]
    assert client.get(url.replace(s, str(uuid.uuid4()))).status_code == 404
    other = make_client()
    other.register("otro@example.com")
    assert other.get(url).status_code == 404


# --------------------------------------------------------------------------- estadísticas de columna


def test_column_stats(client, book):
    wb, s = book
    apply(
        client,
        wb,
        put(
            s,
            (0, 0, "Monto"),
            *((i, 0, v) for i, v in enumerate(["10", "20", "20", "abc", "ABC", "VERDADERO", "=1/0"], 2)),
        ),
    )
    url = f"/api/workbooks/{wb['id']}/sheets/{s}/column-stats?c=0&r0=1&r1=999"
    got = client.get(url).json()
    assert got["range"] == [1, 0, 8, 0] and (got["rows"], got["filled"], got["empty"], got["unique"]) == (8, 7, 1, 5)
    assert got["kinds"] == {"number": 3, "text": 2, "logical": 1, "error": 1}
    assert got["numbers"] == {"sum": 50, "average": 50 / 3, "median": 20, "min": 10, "max": 20}
    assert [(t["value"], t["count"]) for t in got["top"][:2]] == [("20", 2), ("abc", 2)]
    empty = client.get(url.replace("c=0", "c=7")).json()
    assert empty["rows"] == 0 and empty["numbers"] is None and empty["top"] == []


# --------------------------------------------------------------------------- consolidar


def test_consolidate_rules():
    def block(rows):
        vals = {
            (r, c): v if isinstance(v, dict) else {"t": "s" if isinstance(v, str) else "n", "v": v}
            for r, row in enumerate(rows)
            for c, v in enumerate(row)
            if v is not None
        }
        return consolidate.Block(len(rows), len(rows[0]), vals, {k: str(v["v"]) for k, v in vals.items()})

    a, b = (
        block([[None, "Ene", "Feb"], ["Norte", 1, 2], ["Sur", 3, 4]]),
        block([[None, "FEB", "Mar"], ["sur", 10, 20], ["", 5, 5]]),
    )
    got = consolidate.consolidate([a, b], "sum", True, True)
    val = {k: v["v"] for k, v in got.cells.items()}
    assert (got.rows, got.cols) == (3, 4) and [val[(0, c)] for c in (1, 2, 3)] == ["Ene", "Feb", "Mar"]
    assert [val.get((2, c)) for c in range(4)] == ["Sur", 3, 14, 20] and (1, 3) not in val and (0, 0) not in val
    c = block([[1, "x"], [4, None]])
    one = lambda fn: consolidate.consolidate([c, block([[3]])], fn, False, False).cells.get((0, 0), {}).get("v")  # noqa: E731
    assert (one("sum"), one("average"), one("max"), one("min"), one("product"), one("count")) == (4, 2, 3, 1, 3, 2)
    assert one("var") == 2 and one("varp") == 1 and one("stdevp") == 1 and one("count_numbers") == 2
    assert consolidate.consolidate([block([[3]])], "stdev", False, False).cells[(0, 0)]["v"] == "#DIV/0!"
    bad = block([[{"t": "e", "v": "#N/A"}]])
    assert consolidate.consolidate([c, bad], "sum", False, False).cells[(0, 0)] == {"t": "e", "v": "#N/A"}


def test_consolidate(client, book):
    wb, s = book
    second = apply(client, wb, {"type": "sheet_add", "name": "Hoja 2"})["sheets"][-1]["id"]
    apply(
        client,
        wb,
        rows_of(s, [["", "Ene"], ["Norte", "1"], ["Sur", "2"]]),
        rows_of(second, [["", "Ene"], ["Sur", "10"], ['="Este"', "5"]]),
    )
    op = {
        "type": "consolidate", "sheet": s, "at": [0, 4], "top": True, "left": True,
        "sources": [{"sheet": s, "range": [0, 0, 2, 1]}, {"sheet": second, "range": [0, 0, 999, 1]}],
    }  # fmt: skip
    res = apply(client, wb, op)
    assert res["info"]["consolidated"] == [4, 2]
    assert grid(client, wb, s, (0, 4, 3, 5)) == [["", "Ene"], ["Norte", "1"], ["Sur", "12"], ["Este", "5"]]
    assert code(apply(client, wb, op, status=422)) == "sheet.consolidate_overwrite"
    again = apply(client, wb, {**op, "replace": True, "function": "max"})
    assert grid(client, wb, s, (2, 5, 2, 5)) == [["10"]]
    undo(client, wb, again)
    undo(client, wb, res)
    assert grid(client, wb, s, (0, 4, 3, 5)) == [["", ""]] * 4
    assert code(apply(client, wb, {**op, "at": [1, 1]}, status=422)) == "sheet.consolidate_overlap"
    assert code(apply(client, wb, {**op, "at": [0, 16383]}, status=422)) == "sheet.consolidate_too_big"
