"""Funciones de base de datos (BDSUMA, BDCONTAR…): una tabla con encabezados y una tabla de criterios.

En los criterios, cada fila es una alternativa (O) y las columnas de una fila deben cumplirse todas (Y),
con la misma sintaxis que CONTAR.SI («>5», "<>x", "a*").
"""

import math
from collections.abc import Callable

from app.sheets.calc import xl
from app.sheets.calc.functions.base import BLANK, Area, Arg, Evaluator, Result, XlError, area, criteria, register, value


def _field(ev: Evaluator, db: Area, arg: Arg) -> int:
    f = value(ev, arg)
    if isinstance(f, float) and not isinstance(f, bool):
        i = math.trunc(f)
        if not 1 <= i <= db.cols:
            raise xl.VALUE
        return i - 1
    name = xl.to_text(f, ev.settings).casefold()
    for j in range(db.cols):
        if xl.to_text(db.get(0, j), ev.settings).casefold() == name:
            return j
    raise xl.VALUE


def _rows(ev: Evaluator, db: Area, crit: Area) -> list[int]:
    headers = {xl.to_text(db.get(0, j), ev.settings).casefold(): j for j in range(db.cols)}
    alternatives: list[list[tuple[int, Callable[[xl.Value], bool]]]] = []
    for i in range(1, max(crit.used_rows(), 1)):
        tests = []
        for j in range(crit.cols):
            cond = crit.get(i, j)
            if cond is BLANK:
                continue
            col = headers.get(xl.to_text(crit.get(0, j), ev.settings).casefold())
            if col is None:
                raise xl.VALUE
            tests.append((col, criteria(ev, cond)))
        alternatives.append(tests)
    if not alternatives:
        alternatives = [[]]
    out = []
    for r in range(1, max(db.used_rows(), 1)):
        if any(all(test(db.get(r, col)) for col, test in alt) for alt in alternatives):
            out.append(r)
    return out


def _column(ev: Evaluator, a: list[Arg]) -> list[xl.Value]:
    db, crit = area(ev, a[0]), area(ev, a[2])
    j = _field(ev, db, a[1])
    return [db.get(r, j) for r in _rows(ev, db, crit)]


def _nums(vals: list[xl.Value]) -> list[float]:
    for v in vals:
        if isinstance(v, XlError):
            raise v
    return [v for v in vals if isinstance(v, float)]


@register("DSUM", "BDSUMA", "database", 3, 3)
def DSUM(ev: Evaluator, a: list[Arg]) -> Result:
    return math.fsum(_nums(_column(ev, a)))


@register("DAVERAGE", "BDPROMEDIO", "database", 3, 3)
def DAVERAGE(ev: Evaluator, a: list[Arg]) -> Result:
    vals = _nums(_column(ev, a))
    if not vals:
        raise xl.DIV0
    return math.fsum(vals) / len(vals)


@register("DCOUNT", "BDCONTAR", "database", 3, 3)
def DCOUNT(ev: Evaluator, a: list[Arg]) -> Result:
    return float(sum(1 for v in _column(ev, a) if isinstance(v, float)))


@register("DCOUNTA", "BDCONTARA", "database", 3, 3)
def DCOUNTA(ev: Evaluator, a: list[Arg]) -> Result:
    return float(sum(1 for v in _column(ev, a) if v is not BLANK))


@register("DMAX", "BDMAX", "database", 3, 3)
def DMAX(ev: Evaluator, a: list[Arg]) -> Result:
    return max(_nums(_column(ev, a)), default=0.0)


@register("DMIN", "BDMIN", "database", 3, 3)
def DMIN(ev: Evaluator, a: list[Arg]) -> Result:
    return min(_nums(_column(ev, a)), default=0.0)


@register("DGET", "BDEXTRAER", "database", 3, 3)
def DGET(ev: Evaluator, a: list[Arg]) -> Result:
    vals = _column(ev, a)
    if not vals:
        raise xl.VALUE
    if len(vals) > 1:
        raise xl.NUM
    return vals[0]
