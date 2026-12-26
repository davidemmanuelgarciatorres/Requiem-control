"""Explicar una celda: qué hace su fórmula, qué lee, cómo se calcula y qué significa su resultado o su error."""

import uuid
from typing import Any

from app.sheets import display
from app.sheets.ai.table import Column, TableData
from app.sheets.calc import steps, xl
from app.sheets.calc.engine import Recalc
from app.sheets.calc.functions.base import lookup
from app.sheets.calc.functions.catalog import catalog
from app.sheets.calc.lexer import ref_text
from app.sheets.calc.parser import Node, ParseError, calls_in, parse, refs_in
from app.sheets.refs import Rect, a1

MAX_STEPS_SHOWN = 8
_ERRORS: dict[str, tuple[str, str]] = {
    "#DIV/0!": ("Divide entre cero o entre una celda vacía.", "It divides by zero or by an empty cell."),
    "#N/A": ("Lo que se busca no está en los datos.", "What it looks for is not in the data."),
    "#NAME?": ("Usa un nombre o una función que no existe.", "It uses a name or function that does not exist."),
    "#NULL!": ("Dos rangos no tienen celdas en común.", "Two ranges have no cells in common."),
    "#NUM!": ("El resultado no es un número posible.", "The result is not a possible number."),
    "#REF!": (
        "Lee una celda que se eliminó, o la fórmula se lee a sí misma.",
        "It reads a deleted cell, or the formula reads itself.",
    ),
    "#VALUE!": ("Hace cuentas con un texto donde va un número.", "It does math with text where a number belongs."),
    "#ERROR!": ("La fórmula está mal escrita.", "The formula is not written correctly."),
}


def _part(kind: str, es: str, en: str, spanish: bool) -> dict[str, str]:
    return {"kind": kind, "text": es if spanish else en}


def _name_of(box: Rect, table: TableData | None) -> str | None:
    if table is None:
        return None
    hits = [c for c in table.columns if box.c0 <= c.c <= box.c1 and box.r0 <= table.r1 and box.r1 >= table.r0]
    return ", ".join(f"«{c.name}»" for c in hits[:4]) if hits and all(c.name != c.letter for c in hits) else None


def formula(
    rc: Recalc, sheet_id: uuid.UUID, r: int, c: int, raw: str, shown: str, table: TableData | None, spanish: bool
) -> list[dict[str, str]]:
    cell = a1(r, c)
    out = [
        _part("verified", f"{cell} contiene {raw} y da {shown}.", f"{cell} contains {raw} and gives {shown}.", spanish)
    ]
    node: Node | None
    try:
        node = parse(raw, rc.decimal)
    except ParseError:
        node = None
    if node is not None:
        info = {x["name"]: x for x in catalog()}
        for name in sorted(calls_in(node)):
            fn = lookup(name)
            if fn is None:
                out.append(
                    _part("verified", f"{name}: esa función no existe aquí.", f"{name}: unknown function.", spanish)
                )
                continue
            help_ = info[fn.name]["description"]
            out.append(_part("verified", f"{fn.es}: {help_['es']}", f"{fn.name}: {help_['en']}", spanish))
        reads = []
        for ref in refs_in(node)[:8]:
            label = ref_text(ref)
            box = Rect(
                ref.r0 or 0, ref.c0 or 0, 10**7 if ref.r1 is None else ref.r1, 10**5 if ref.c1 is None else ref.c1
            )
            name_ = (
                _name_of(box, table)
                if table and (not ref.sheet or ref.sheet.casefold() == table.sheet.name.casefold())
                else None
            )
            reads.append(f"{label} ({name_})" if name_ else label)
        if reads:
            listed = ", ".join(dict.fromkeys(reads))
            out.append(_part("verified", f"Lee {listed}.", f"It reads {listed}.", spanish))
        got = steps.evaluate(rc.evaluator(sheet_id, r, c), raw, rc.decimal)
        shown_steps = [f"{x.text[x.start : x.end]} → {x.value.text}" for x in got.steps[:MAX_STEPS_SHOWN]]
        if len(shown_steps) > 1:
            more = len(got.steps) - len(shown_steps)
            line = " · ".join(shown_steps)
            tail = (f" (y {more} pasos más)", f" (and {more} more steps)") if more > 0 else ("", "")
            out.append(_part("verified", f"Paso a paso: {line}{tail[0]}.", f"Step by step: {line}{tail[1]}.", spanish))
    value = rc.value(sheet_id, r, c)
    if isinstance(value, xl.XlError):
        es, en = _ERRORS.get(value.code, ("La fórmula da un error.", "The formula gives an error."))
        out.append(_part("suggestion", f"{value.code}: {es}", f"{value.code}: {en}", spanish))
    return out


def value(table: TableData | None, r: int, c: int, shown: str, spanish: bool) -> list[dict[str, str]]:
    cell = a1(r, c)
    col: Column | None = next((x for x in table.columns if x.c == c), None) if table else None
    if table is None or col is None or not table.r0 <= r <= table.r1:
        return [_part("verified", f"{cell} contiene {shown}.", f"{cell} contains {shown}.", spanish)]
    first = table.columns[0]
    who = first.by_row.get(r)
    of = f" de «{who.shown}»" if who is not None and first is not col and who.shown else ""
    of_en = f" for «{who.shown}»" if of and who is not None else ""
    out = [
        _part(
            "verified",
            f"{cell} es «{col.name}»{of}: {shown}.",
            f"{cell} is «{col.name}»{of_en}: {shown}.",
            spanish,
        )
    ]
    item = col.by_row.get(r)
    if item is not None and item.number is not None and col.kind == "number" and len(col.numbers) > 1:
        n = item.number
        values = [x for _, x in col.numbers]
        rank = 1 + sum(1 for x in values if x > n)
        avg = sum(values) / len(values)
        shown_avg = table.fmt(avg, col.nf)
        side = ("arriba", "above") if n > avg else ("abajo", "below") if n < avg else ("igual", "equal to")
        out.append(
            _part(
                "verified",
                f"Es el lugar {rank} de {len(values)}, de mayor a menor. Está {side[0]} del promedio ({shown_avg})."
                if side[0] != "igual"
                else f"Es el lugar {rank} de {len(values)}, de mayor a menor. Es igual al promedio ({shown_avg}).",
                f"It ranks {rank} of {len(values)}, from highest to lowest. It is {side[1]} the average ({shown_avg}).",
                spanish,
            )
        )
    elif item is not None and col.kind == "text":
        times = col.counts[item.shown.casefold()]
        out.append(
            _part(
                "verified",
                f"Aparece {times} de {len(col.items)} veces en la columna.",
                f"It appears {times} of {len(col.items)} times in the column.",
                spanish,
            )
        )
    return out


def shown_value(v: Any, nf: str | None, settings: dict[str, Any]) -> str:
    return display.display(xl.to_typed(v), nf, settings)
