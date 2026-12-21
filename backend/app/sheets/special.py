"""Ir a especial (Inicio → Buscar y seleccionar → Ir a especial), como Excel.

Devuelve las celdas que cumplen lo elegido como una lista de rectángulos (las «áreas» de una selección múltiple):
celdas en blanco, constantes y fórmulas (por tipo de resultado: números, textos, valores lógicos o errores), la región
actual, las diferencias entre filas o columnas, los precedentes y dependientes (directos o de todos los niveles), la
última celda, solo las celdas visibles, y las celdas con formato condicional o validación de datos (todas, o las que
tienen las mismas reglas que la celda activa).

Dónde busca, como Excel: con una sola celda elegida, en el rango usado de la hoja (formato condicional y validación,
en toda la hoja; precedentes y dependientes, de la celda activa; diferencias, en la región actual); con un rango (o
varias áreas), solo dentro de lo elegido. Los precedentes y dependientes son los de la misma hoja.

Las áreas se juntan: un tramo de columnas que sigue igual en la fila siguiente alarga su rectángulo. Con más de
`MAX_AREAS` áreas separadas, el servidor responde que la selección es demasiado grande (no se entrega una parte como
si fuera todo).
"""

from collections.abc import Iterable, Iterator
from itertools import pairwise
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Workbook, WorkbookSheet
from app.sheets import condformat, filtering, validation
from app.sheets.calc import rewrite as rw
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect
from app.sheets.sorting import current_region

MAX_AREAS = 2_000  # áreas separadas de una selección
MAX_SCAN = 500_000  # celdas que revisa una búsqueda (con contenido, o todas en las diferencias)
MAX_TRACE = 20_000  # fórmulas que se siguen en «todos los niveles»

Kind = Literal[
    "blanks",
    "constants",
    "formulas",
    "region",
    "row_diff",
    "col_diff",
    "precedents",
    "dependents",
    "last_cell",
    "visible",
    "cond_formats",
    "validation",
]
ValueType = Literal["n", "s", "b", "e"]
ALL_TYPES: tuple[ValueType, ...] = ("n", "s", "b", "e")  # números, textos, valores lógicos y errores


class SpecialIn(BaseModel):
    """Lo elegido en el cuadro. `ranges`: las áreas elegidas (None = una sola celda); `active`: la celda activa."""

    model_config = ConfigDict(extra="forbid")
    kind: Kind
    types: list[ValueType] = Field(default_factory=lambda: list(ALL_TYPES), max_length=4)
    ranges: list[list[int]] | None = Field(default=None, min_length=1, max_length=MAX_AREAS)
    active: list[int] = Field(min_length=2, max_length=2)
    levels: Literal["direct", "all"] = "direct"
    same: bool = False

    @field_validator("ranges")
    @classmethod
    def _ranges(cls, v: list[list[int]] | None) -> list[list[int]] | None:
        for x in v or []:
            Rect.from_list(x)
        return v

    @field_validator("active")
    @classmethod
    def _active(cls, v: list[int]) -> list[int]:
        if not (0 <= v[0] < MAX_ROWS and 0 <= v[1] < MAX_COLS):
            raise ValueError("celda fuera de la hoja")
        return v


def _too_many() -> ApiError:
    return ApiError(
        422,
        "sheet.special_too_large",
        "Se encontraron demasiadas áreas separadas para seleccionarlas. Elige un rango más pequeño.",
        {"limit": MAX_AREAS},
    )


def _too_much() -> ApiError:
    return ApiError(422, "sheet.special_too_large", "Hay demasiadas celdas que revisar. Elige un rango más pequeño.")


# --------------------------------------------------------------------------- juntar áreas


class Areas:
    """Junta tramos de columnas, fila por fila (de arriba abajo), en rectángulos."""

    def __init__(self) -> None:
        self.done: list[Rect] = []
        self.open: dict[tuple[int, int], int] = {}  # (columna inicial, final) → fila donde empezó
        self.last = -2

    def add(self, r0: int, r1: int, runs: Iterable[tuple[int, int]]) -> None:
        """Las filas r0..r1 tienen estos tramos de columnas (r0 viene después de lo ya agregado)."""
        if r0 != self.last + 1:
            self._close(list(self.open))
        current = set(runs)
        self._close([k for k in self.open if k not in current])
        for key in current:
            self.open.setdefault(key, r0)
        self.last = r1

    def _close(self, keys: list[tuple[int, int]]) -> None:
        for key in keys:
            self.done.append(Rect(self.open.pop(key), key[0], self.last, key[1]))
        if len(self.done) > MAX_AREAS:
            raise _too_many()

    def finish(self) -> list[Rect]:
        self._close(list(self.open))
        return sorted(self.done, key=lambda x: (x.r0, x.c0))


def runs_of(cols: Iterable[int]) -> list[tuple[int, int]]:
    """Columnas (ordenadas, sin repetir) en tramos seguidos."""
    out: list[tuple[int, int]] = []
    for c in cols:
        if out and out[-1][1] == c - 1:
            out[-1] = (out[-1][0], c)
        else:
            out.append((c, c))
    return out


def _merge_intervals(items: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(items):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def union(rects: Iterable[Rect]) -> list[Rect]:
    """Los rectángulos (que pueden encimarse) como áreas que no se enciman."""
    items = sorted(rects, key=lambda x: x.r0)
    if not items:
        return []
    bounds = sorted({x.r0 for x in items} | {x.r1 + 1 for x in items})
    areas = Areas()
    active: list[Rect] = []
    i = 0
    for y0, y1 in pairwise(bounds):
        while i < len(items) and items[i].r0 == y0:
            active.append(items[i])
            i += 1
        active = [x for x in active if x.r1 >= y0]
        if active:
            areas.add(y0, y1 - 1, _merge_intervals((x.c0, x.c1) for x in active))
    return areas.finish()


def cells_to_areas(cells: Iterable[tuple[int, int]]) -> list[Rect]:
    """Celdas (en orden de filas y columnas) como áreas."""
    areas = Areas()
    row: int | None = None
    cols: list[int] = []
    for r, c in cells:
        if r != row:
            if row is not None:
                areas.add(row, row, runs_of(cols))
            row, cols = r, []
        cols.append(c)
    if row is not None:
        areas.add(row, row, runs_of(cols))
    return areas.finish()


def intersect(areas: list[Rect], scope: list[Rect]) -> list[Rect]:
    out = []
    for a in areas:
        for s in scope:
            if a.intersects(s):
                out.append(Rect(max(a.r0, s.r0), max(a.c0, s.c0), min(a.r1, s.r1), min(a.c1, s.c1)))
    return union(out)


# --------------------------------------------------------------------------- dónde se busca


def _clip(sheet: WorkbookSheet, x: Rect) -> Rect | None:
    r1, c1 = min(x.r1, sheet.row_count - 1), min(x.c1, sheet.col_count - 1)
    return Rect(x.r0, x.c0, r1, c1) if x.r0 <= r1 and x.c0 <= c1 else None


def used_range(db: Session, sheet: WorkbookSheet) -> Rect | None:
    """Del primer al último renglón y columna con algo (contenido o formato), como el rango usado de Excel."""
    x = db.execute(
        text(
            "SELECT min(row) AS r0, min(col) AS c0, max(row) AS r1, max(col) AS c1 FROM sheet_cells WHERE sheet_id = :s"
        ),
        {"s": sheet.id},
    ).one()
    return None if x.r0 is None else _clip(sheet, Rect(x.r0, x.c0, x.r1, x.c1))


def _scope(db: Session, sheet: WorkbookSheet, body: SpecialIn) -> list[Rect]:
    r, c = body.active
    if body.ranges:
        return union(x for x in (_clip(sheet, Rect.from_list(v)) for v in body.ranges) if x is not None)
    if body.kind in ("cond_formats", "validation"):
        return [Rect(0, 0, sheet.row_count - 1, sheet.col_count - 1)]
    if body.kind in ("precedents", "dependents"):
        return [Rect(r, c, r, c)]
    if body.kind in ("region", "row_diff", "col_diff"):
        return [current_region(db, sheet, Rect(r, c, r, c))]
    used = used_range(db, sheet)
    return [used] if used else []


# --------------------------------------------------------------------------- cada opción


_FILLED_SQL = (
    "SELECT row, col, input, value FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL "
    "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 ORDER BY row, col"
)


def _filled(db: Session, sheet: WorkbookSheet, rect: Rect) -> Iterator[Any]:
    yield from db.execute(
        text(_FILLED_SQL), {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1}
    )


def _scan(db: Session, sheet: WorkbookSheet, scope: list[Rect]) -> Iterator[Any]:
    seen = 0
    for rect in scope:
        for x in _filled(db, sheet, rect):
            seen += 1
            if seen > MAX_SCAN:
                raise _too_much()
            yield x


def _blanks(db: Session, sheet: WorkbookSheet, scope: list[Rect]) -> list[Rect]:
    out: list[Rect] = []
    for rect in scope:
        filled: dict[int, set[int]] = {}
        for x in _scan(db, sheet, [rect]):
            filled.setdefault(x.row, set()).add(x.col)
        areas = Areas()
        full = [(rect.c0, rect.c1)]
        row = rect.r0
        for r in sorted(filled):
            if r > row:
                areas.add(row, r - 1, full)
            cols = filled[r]
            areas.add(r, r, runs_of(c for c in range(rect.c0, rect.c1 + 1) if c not in cols))
            row = r + 1
        if row <= rect.r1:
            areas.add(row, rect.r1, full)
        out += areas.finish()
        if len(out) > MAX_AREAS:
            raise _too_many()
    return out


def _of_type(db: Session, sheet: WorkbookSheet, scope: list[Rect], formulas: bool, types: set[str]) -> list[Rect]:
    cells: list[tuple[int, int]] = []
    for x in _scan(db, sheet, scope):
        if x.input.startswith("=") and len(x.input) > 1:
            if not formulas:
                continue
        elif formulas:
            continue
        kind = (x.value or {}).get("t")
        if kind in types:
            cells.append((x.row, x.col))
    return cells_to_areas(sorted(cells))


def _key(input_: str | None, value: dict[str, Any] | None, move: tuple[int, int], decimal: str) -> tuple[Any, ...]:
    """Lo que se compara en las diferencias: la fórmula movida a la celda de comparación (como al copiarla), o el
    valor (los textos sin distinguir mayúsculas, como Excel)."""
    if not input_:
        return ("",)
    if input_.startswith("=") and len(input_) > 1:
        return ("f", rw.rewrite(input_, decimal, rw.shift(*move)).casefold())
    v = (value or {}).get("v")
    return ("v", (value or {}).get("t"), v.casefold() if isinstance(v, str) else v)


def _differences(
    db: Session, sheet: WorkbookSheet, scope: list[Rect], active: tuple[int, int], rows: bool, decimal: str
) -> list[Rect]:
    """Diferencias entre filas (cada fila contra la celda de la columna activa) o entre columnas (cada columna contra
    la celda de la fila activa)."""
    ar, ac = active
    found: list[tuple[int, int]] = []
    total = 0
    for rect in scope:
        total += rect.area
        if total > MAX_SCAN:
            raise _too_much()
        line = Rect(rect.r0, ac, rect.r1, ac) if rows else Rect(ar, rect.c0, ar, rect.c1)
        cells = {(x.row, x.col): x for box in (rect, line) for x in _filled(db, sheet, box)}

        def key_at(r: int, c: int, move: tuple[int, int], cells: dict[tuple[int, int], Any] = cells) -> tuple[Any, ...]:
            x = cells.get((r, c))
            return _key(x.input if x else None, x.value if x else None, move, decimal)

        for r, c in rect.cells():
            if (rows and c == ac) or (not rows and r == ar):
                continue
            cmp_at = (r, ac) if rows else (ar, c)
            move = (0, ac - c) if rows else (ar - r, 0)
            if key_at(r, c, move) != key_at(*cmp_at, (0, 0)):
                found.append((r, c))
    return union(cells_to_areas(sorted(found)))


_REFS_FROM_SQL = (
    "SELECT DISTINCT f.r0, f.c0, f.r1, f.c1 FROM sheet_formula_refs f JOIN unnest(CAST(:r0 AS int[]), "
    "CAST(:c0 AS int[]), CAST(:r1 AS int[]), CAST(:c1 AS int[])) AS t(r0, c0, r1, c1) ON f.row BETWEEN t.r0 AND t.r1 "
    "AND f.col BETWEEN t.c0 AND t.c1 WHERE f.sheet_id = :s AND f.ref_sheet_id = :s"
)
_FORMULAS_IN_SQL = (
    "SELECT row, col FROM sheet_formulas WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1"
)
_DEPENDENTS_SQL = (
    "SELECT DISTINCT f.row, f.col FROM sheet_formula_refs f JOIN unnest(CAST(:r0 AS int[]), CAST(:c0 AS int[]), "
    "CAST(:r1 AS int[]), CAST(:c1 AS int[])) AS t(r0, c0, r1, c1) ON f.r0 <= t.r1 AND f.r1 >= t.r0 "
    "AND f.c0 <= t.c1 AND f.c1 >= t.c0 WHERE f.sheet_id = :s AND f.ref_sheet_id = :s"
)


def _bounds(rect: Rect) -> dict[str, int]:
    return {"r0": rect.r0, "c0": rect.c0, "r1": rect.r1, "c1": rect.c1}


def _many(rects: list[Rect]) -> dict[str, list[int]]:
    return {
        "r0": [x.r0 for x in rects],
        "c0": [x.c0 for x in rects],
        "r1": [x.r1 for x in rects],
        "c1": [x.c1 for x in rects],
    }


def _precedents(db: Session, sheet: WorkbookSheet, scope: list[Rect], all_levels: bool) -> list[Rect]:
    """Lo que leen las fórmulas de lo elegido (en la misma hoja); con todos los niveles, también lo que leen las
    fórmulas de esos precedentes, hasta el final."""
    found: list[Rect] = []
    frontier = scope
    seen: set[tuple[int, int]] = set()
    while frontier:
        new: list[Rect] = []
        for x in db.execute(text(_REFS_FROM_SQL), {"s": sheet.id, **_many(frontier)}):
            clipped = _clip(sheet, Rect(x.r0, x.c0, x.r1, x.c1))
            if clipped is not None:
                new.append(clipped)
        found += new
        if not all_levels:
            break
        cells: list[tuple[int, int]] = []
        for rect in union(new):
            for x in db.execute(text(_FORMULAS_IN_SQL), {"s": sheet.id, **_bounds(rect)}):
                if (x.row, x.col) in seen:
                    continue
                seen.add((x.row, x.col))
                if len(seen) > MAX_TRACE:
                    raise _too_much()
                cells.append((x.row, x.col))
        frontier = [Rect(r, c, r, c) for r, c in cells]
    return union(found)


def _dependents(db: Session, sheet: WorkbookSheet, scope: list[Rect], all_levels: bool) -> list[Rect]:
    """Las fórmulas (de la misma hoja) que leen lo elegido; con todos los niveles, también las que leen esas, hasta el
    final."""
    found: set[tuple[int, int]] = set()
    frontier = scope
    while frontier:
        rows = db.execute(text(_DEPENDENTS_SQL), {"s": sheet.id, **_many(frontier)}).all()
        new = [(x.row, x.col) for x in rows if (x.row, x.col) not in found]
        found.update(new)
        if len(found) > MAX_TRACE:
            raise _too_much()
        if not all_levels:
            break
        frontier = [Rect(r, c, r, c) for r, c in new]
    return union(cells_to_areas(sorted(found)))


def _last_cell(db: Session, sheet: WorkbookSheet) -> list[Rect]:
    used = used_range(db, sheet)
    return [Rect(used.r1, used.c1, used.r1, used.c1)] if used else []


def _spans(raw: list[list[int]]) -> list[tuple[int, int]]:
    return _merge_intervals((int(a), int(b)) for a, b in raw)


def _visible_runs(lo: int, hi: int, hidden: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out, start = [], lo
    for a, b in hidden:
        if b < start or a > hi:
            continue
        if a > start:
            out.append((start, a - 1))
        start = max(start, b + 1)
    if start <= hi:
        out.append((start, hi))
    return out


def _visible(sheet: WorkbookSheet, scope: list[Rect]) -> list[Rect]:
    """Lo elegido sin las filas ni columnas ocultas (también las que oculta un filtro)."""
    hidden_rows = _spans([*(sheet.hidden_rows or []), *filtering.filtered_spans(sheet)])
    hidden_cols = _spans(sheet.hidden_cols or [])
    out: list[Rect] = []
    for rect in scope:
        cols = _visible_runs(rect.c0, rect.c1, hidden_cols)
        for a, b in _visible_runs(rect.r0, rect.r1, hidden_rows):
            out += [Rect(a, c0, b, c1) for c0, c1 in cols]
            if len(out) > MAX_AREAS:
                raise _too_many()
    return union(out)


def _ruled(rules: list[Any], scope: list[Rect], active: tuple[int, int], same: bool) -> list[Rect]:
    """Las celdas de las reglas (formato condicional o validación); con `same`, solo las de las reglas de la celda
    activa."""
    r, c = active
    chosen = [x for x in rules if not same or any(Rect.from_list(v).contains(r, c) for v in x.ranges)]
    return intersect(union(Rect.from_list(v) for x in chosen for v in x.ranges), scope)


# --------------------------------------------------------------------------- la búsqueda


def find(db: Session, wb: Workbook, sheet: WorkbookSheet, body: SpecialIn, settings: dict[str, Any]) -> dict[str, Any]:
    active = (body.active[0], body.active[1])
    scope = _scope(db, sheet, body)
    types: set[str] = set(body.types)
    decimal = str(settings.get("decimal", "."))
    areas: list[Rect]
    if body.kind == "last_cell":
        areas = _last_cell(db, sheet)
    elif not scope:
        areas = []
    elif body.kind == "blanks":
        areas = _blanks(db, sheet, scope)
    elif body.kind in ("constants", "formulas"):
        areas = _of_type(db, sheet, scope, body.kind == "formulas", types)
    elif body.kind == "region":
        areas = scope
    elif body.kind in ("row_diff", "col_diff"):
        areas = _differences(db, sheet, scope, active, body.kind == "row_diff", decimal)
    elif body.kind == "precedents":
        areas = _precedents(db, sheet, scope, body.levels == "all")
    elif body.kind == "dependents":
        areas = _dependents(db, sheet, scope, body.levels == "all")
    elif body.kind == "visible":
        areas = _visible(sheet, scope)
    elif body.kind == "cond_formats":
        areas = _ruled(condformat.load(sheet.cond_formats), scope, active, body.same)
    else:
        areas = _ruled(validation.load(sheet.validations), scope, active, body.same)
    if len(areas) > MAX_AREAS:
        raise _too_many()
    return {"revision": wb.revision, "areas": [x.to_list() for x in areas], "cells": sum(x.area for x in areas)}
