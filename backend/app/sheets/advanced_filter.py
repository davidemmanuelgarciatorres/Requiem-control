"""Filtro avanzado (Datos → Avanzadas), con las reglas que documenta Microsoft para Excel.

- **Rango de la lista**: su primera fila son los títulos de las columnas.
- **Rango de criterios**: su primera fila son títulos; cada fila de abajo es una alternativa (O) y las condiciones de
  una misma fila deben cumplirse todas (Y). Una celda vacía no pone condición; una fila sin ninguna deja pasar todo.
- **Condiciones** (las de las funciones BD): `>5`, `<=31/12/2026`, `<>Norte`; `=` solo, celdas vacías; `<>` solo, con
  algo. Un texto sin operador busca los que **empiezan** con él (`Dav` encuentra «Davolio» y «David»); para el valor
  exacto se escribe `="=Davolio"`. Comodines `*` `?` y `~`. Un número sin operador, los iguales.
- **Criterio calculado**: una fórmula bajo un título vacío o que no es columna de la lista; se escribe para la primera
  fila de datos (referencias relativas) y se evalúa en cada fila: pasan las que dan VERDADERO.
- **Solo registros únicos**: de las filas que pasan, solo la primera de cada grupo de filas iguales (sin distinguir
  mayúsculas). Al copiar a otro lugar, cuentan solo las columnas que se copian (así se sacan los valores únicos de una
  columna).

LibreOffice, con su configuración de siempre, compara un texto sin operador con la celda completa (no «empieza con»):
aquí se sigue la regla de Excel.

Este módulo solo decide qué filas pasan; ops.py oculta las demás (filtrar en el lugar) o copia las que pasan.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.sheets.calc import lexer as fx
from app.sheets.calc import xl
from app.sheets.calc.functions.base import BLANK, criteria

if TYPE_CHECKING:
    from app.models import WorkbookSheet
    from app.sheets.calc.engine import Recalc
    from app.sheets.calc.evaluator import Evaluator

_OPS = (">=", "<=", "<>", ">", "<", "=")

Box = tuple[int, int, int, int]


class CriteriaError(Exception):
    """Un rango de criterios que no se puede usar; `code` es la clave del mensaje (errors.sheet.*)."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


def label_key(v: xl.Value, settings: dict[str, Any]) -> str:
    """El título de una columna como se compara (sin mayúsculas ni espacios a los lados)."""
    return "" if v is BLANK else xl.to_text(v, settings).strip().casefold()


def condition(ev: Evaluator, cond: xl.Value) -> Callable[[xl.Value], bool]:
    """Una condición escrita en el rango de criterios. Como en Excel, un texto sin operador busca lo que empieza con
    él; lo demás es la sintaxis de CONTAR.SI. Un error (una fórmula que falla) solo deja pasar ese mismo error."""
    if isinstance(cond, xl.XlError):
        return lambda v: isinstance(v, xl.XlError) and str(v) == str(cond)
    if isinstance(cond, str) and cond and not cond.startswith(_OPS) and cond.upper() not in fx.BOOL_WORDS:
        try:
            xl.to_number(cond, ev.settings)
        except xl.XlError:
            return criteria(ev, "=" + cond + "*")
    return criteria(ev, cond)


def _truthy(v: xl.Value) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, float):
        return v != 0
    return False


def row_key(values: list[xl.Value]) -> tuple[Any, ...]:
    """Lo que hace iguales a dos filas para «Solo registros únicos»: el mismo valor en cada columna (el texto sin
    distinguir mayúsculas)."""
    out: list[Any] = []
    for v in values:
        if v is BLANK or v == "":
            out.append(("", ""))
        elif isinstance(v, bool):
            out.append(("b", v))
        elif isinstance(v, float):
            out.append(("n", 0.0 if v == 0 else v))
        elif isinstance(v, xl.XlError):
            out.append(("e", str(v)))
        else:
            out.append(("s", str(v).casefold()))
    return tuple(out)


@dataclass
class _Computed:
    """Un criterio calculado: la fórmula, escrita para la primera fila de datos, se evalúa en cada fila."""

    node: Any
    sheet_id: uuid.UUID
    r: int
    c: int


Test = tuple[int, Callable[[xl.Value], bool]] | _Computed


def headers_of(rc: Recalc, sheet: WorkbookSheet, lst: Box) -> list[xl.Value]:
    """Los títulos de la lista (su primera fila)."""
    r0, c0, _, c1 = lst
    area = rc.area(sheet, r0, c0, r0, c1)
    return [area.get(0, j) for j in range(area.cols)]


def _alternatives(rc: Recalc, headers: dict[str, int], crit_sheet: WorkbookSheet, crit: Box) -> list[list[Test]]:
    cr0, cc0, cr1, cc1 = crit
    cond_area = rc.area(crit_sheet, cr0, cc0, cr1, cc1)
    settings = rc.settings
    formulas = rc.formulas_in(crit_sheet, cr0 + 1, cc0, cr1, cc1) if cr1 > cr0 else {}
    ev0 = rc.evaluator(crit_sheet.id, cr0, cc0)
    out: list[list[Test]] = []
    for i in range(1, cond_area.rows):
        tests: list[Test] = []
        for j in range(cond_area.cols):
            r, c = cr0 + i, cc0 + j
            raw = formulas.get((r, c))
            cond = cond_area.get(i, j)
            if raw is None and cond is BLANK:
                continue
            label = label_key(cond_area.get(0, j), settings)
            col = headers.get(label) if label else None
            if col is not None:
                tests.append((col, condition(ev0, cond)))
                continue
            if raw is None:
                raise CriteriaError(
                    "sheet.criteria_label",
                    "Un título del rango de criterios no es una columna de la lista. Escríbelo igual que en la lista "
                    "(o, para un criterio calculado, deja el título vacío y escribe una fórmula).",
                    label=xl.to_text(cond_area.get(0, j), settings)[:60],
                )
            node = rc.parse(raw)
            if node is None:
                raise CriteriaError("sheet.criteria_formula", "Una fórmula de los criterios no es válida.")
            tests.append(_Computed(node, crit_sheet.id, r, c))
        out.append(tests)
    return out or [[]]  # solo títulos: pasa todo


def passing_rows(
    rc: Recalc,
    sheet: WorkbookSheet,
    lst: Box,
    crit_sheet: WorkbookSheet | None,
    crit: Box | None,
    unique: bool,
    unique_cols: list[int] | None = None,
) -> list[int]:
    """Las filas de datos (índices de la hoja) de la lista que cumplen los criterios y, con `unique`, sin repetidas
    (comparando las columnas `unique_cols` de la lista, o todas). Sin rango de criterios pasan todas."""
    rc.prepare()
    lr0, lc0, lr1, lc1 = lst
    data = rc.area(sheet, lr0, lc0, lr1, lc1)
    headers: dict[str, int] = {}
    for j in range(data.cols):
        headers.setdefault(label_key(data.get(0, j), rc.settings), j)
    headers.pop("", None)
    alternatives = _alternatives(rc, headers, crit_sheet, crit) if crit is not None and crit_sheet else [[]]

    def computed(t: _Computed, k: int) -> bool:
        ev = rc.evaluator(t.sheet_id, t.r, t.c)
        ev.offset = (k, 0)  # la fórmula se escribió para la primera fila de datos
        try:
            return _truthy(ev.scalar(ev.eval(t.node)))
        except (xl.XlError, RecursionError):
            return False

    def passes(k: int) -> bool:
        for alt in alternatives:
            for t in alt:
                ok = computed(t, k) if isinstance(t, _Computed) else t[1](data.get(k + 1, t[0]))
                if not ok:
                    break
            else:
                return True
        return False

    cols = list(range(data.cols)) if unique_cols is None else unique_cols
    out: list[int] = []
    seen: set[tuple[Any, ...]] = set()
    for k in range(lr1 - lr0):
        if not passes(k):
            continue
        if unique:
            key = row_key([data.get(k + 1, j) for j in cols])
            if key in seen:
                continue
            seen.add(key)
        out.append(lr0 + 1 + k)
    return out
