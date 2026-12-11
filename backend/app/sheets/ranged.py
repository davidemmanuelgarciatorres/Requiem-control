"""Reglas que valen en rangos de una hoja: la validación de datos y el formato condicional.

Una regla guarda sus rangos ([fila, columna, fila final, columna final]) y sus fórmulas escritas como si estuvieran en
su «ancla»: la esquina superior izquierda de su primer rango (igual que en los archivos de Excel). En otra celda de la
regla, sus referencias relativas se mueven lo mismo que al copiar una fórmula, dando la vuelta a la hoja como Excel
(desde A1, «la celda de arriba» es la de la última fila).

Aquí está lo que comparten los dos: unir y recortar rangos, mover las fórmulas con el ancla y llevar las reglas con sus
celdas al insertar o eliminar filas y columnas. Cada tipo de regla dice cuáles de sus campos son fórmulas
(`map_formulas`).
"""

from collections.abc import Callable
from typing import Self

from pydantic import BaseModel, Field, field_validator

from app.sheets.calc import lexer as fx
from app.sheets.calc import rewrite as rw
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect

MAX_RANGES = 2_000  # rangos por hoja, sumando los de todas sus reglas (viajan con la hoja en cada respuesta)


class RangedRule(BaseModel):
    """Lo que tienen todas las reglas por rangos: las celdas donde valen."""

    ranges: list[list[int]] = Field(min_length=1, max_length=MAX_RANGES)

    @field_validator("ranges")
    @classmethod
    def _ranges(cls, v: list[list[int]]) -> list[list[int]]:
        for x in v:
            if len(x) != 4:
                raise ValueError("un rango son 4 números")
            r0, c0, r1, c1 = x
            if not (0 <= r0 <= r1 < MAX_ROWS and 0 <= c0 <= c1 < MAX_COLS):
                raise ValueError("rango inválido")
        return v

    def map_formulas(self, fn: Callable[[str], str]) -> Self:
        """La misma regla con `fn` aplicada a cada una de sus fórmulas (los textos que empiezan con «=»)."""
        return self


def formula_or_value(raw: str | None, fn: Callable[[str], str]) -> str | None:
    """`fn` aplicada a un campo que puede ser una fórmula o un valor escrito (los valores no cambian)."""
    return fn(raw) if raw is not None and fx.is_formula(raw) else raw


# --------------------------------------------------------------------------- rangos


def rects(rule: RangedRule) -> list[Rect]:
    return [Rect(*x) for x in rule.ranges]


def anchor(rule: RangedRule) -> tuple[int, int]:
    return rule.ranges[0][0], rule.ranges[0][1]


def subtract(a: Rect, hole: Rect) -> list[Rect]:
    """Lo que queda de `a` sin `hole` (hasta cuatro rectángulos)."""
    if not a.intersects(hole):
        return [a]
    out = []
    if a.r0 < hole.r0:
        out.append(Rect(a.r0, a.c0, hole.r0 - 1, a.c1))
    if a.r1 > hole.r1:
        out.append(Rect(hole.r1 + 1, a.c0, a.r1, a.c1))
    r0, r1 = max(a.r0, hole.r0), min(a.r1, hole.r1)
    if a.c0 < hole.c0:
        out.append(Rect(r0, a.c0, r1, hole.c0 - 1))
    if a.c1 > hole.c1:
        out.append(Rect(r0, hole.c1 + 1, r1, a.c1))
    return out


def coalesce(items: list[Rect]) -> list[Rect]:
    """Une los rangos que se tocan formando un rectángulo (A1:A5 + A6:A9 → A1:A9) y los ordena por su primera celda.
    Así la regla de una celda que se rellena hacia abajo sigue siendo un solo rango, como en Excel."""
    current = sorted(set(items), key=lambda x: (x.r0, x.c0, x.r1, x.c1))
    while True:
        down: list[Rect] = []
        for x in sorted(current, key=lambda x: (x.c0, x.c1, x.r0)):
            last = down[-1] if down else None
            if last is not None and (last.c0, last.c1) == (x.c0, x.c1) and x.r0 <= last.r1 + 1:
                down[-1] = Rect(last.r0, last.c0, max(last.r1, x.r1), last.c1)
            else:
                down.append(x)
        across: list[Rect] = []
        for x in sorted(down, key=lambda x: (x.r0, x.r1, x.c0)):
            last = across[-1] if across else None
            if last is not None and (last.r0, last.r1) == (x.r0, x.r1) and x.c0 <= last.c1 + 1:
                across[-1] = Rect(last.r0, last.c0, last.r1, max(last.c1, x.c1))
            else:
                across.append(x)
        if len(across) == len(current):
            return sorted(across, key=lambda x: (x.r0, x.c0))
        current = across


def shift_span(s: int, e: int, at: int, count: int, insert: bool) -> tuple[int, int] | None:
    """Dónde queda el tramo [s, e] de filas (o columnas) al insertar o eliminar `count` desde `at` (None si se
    eliminó entero)."""
    if insert:
        return (s + count if s >= at else s, e + count if e >= at else e)
    ns = s if s < at else (s - count if s >= at + count else at)
    ne = e if e < at else (e - count if e >= at + count else at - 1)
    return (ns, ne) if ne >= ns else None


# --------------------------------------------------------------------------- fórmulas de la regla


def rebase(formula: str | None, dr: int, dc: int, decimal: str) -> str | None:
    """La fórmula escrita `dr` filas y `dc` columnas más allá (los valores sin «=» no cambian)."""
    if formula is None or (dr == 0 and dc == 0) or not fx.is_formula(formula):
        return formula
    return rw.rewrite(formula, decimal, rw.wrap(dr, dc))


def rebased[R: RangedRule](rule: R, dr: int, dc: int, decimal: str) -> R:
    """La regla con todas sus fórmulas escritas `dr` filas y `dc` columnas más allá."""
    if dr == 0 and dc == 0:
        return rule
    return rule.map_formulas(lambda f: rw.rewrite(f, decimal, rw.wrap(dr, dc)))


def at_cell(rule: RangedRule, formula: str | None, r: int, c: int, decimal: str) -> str | None:
    """Una fórmula de la regla escrita desde la celda (r, c), como la muestra Excel con esa celda activa."""
    ar, ac = anchor(rule)
    return rebase(formula, r - ar, c - ac, decimal)


def with_ranges[R: RangedRule](rule: R, items: list[Rect], decimal: str) -> R | None:
    """La misma regla en otras celdas (None si no le queda ninguna): sus fórmulas se reescriben desde su nueva ancla
    para que cada celda siga igual."""
    if not items:
        return None
    ordered = coalesce(items)
    (ar, ac), (nr, nc) = anchor(rule), (ordered[0].r0, ordered[0].c0)
    moved = rebased(rule, nr - ar, nc - ac, decimal)
    return moved.model_copy(update={"ranges": [x.to_list() for x in ordered]})


def rewrite[R: RangedRule](rules: list[R], adjust: rw.Adjust, decimal: str) -> list[R]:
    """Ajusta las referencias de las fórmulas de las reglas (hojas renombradas o eliminadas, filas insertadas…)."""
    return [rule.map_formulas(lambda f: rw.rewrite(f, decimal, adjust)) for rule in rules]


def same(a: RangedRule, b: RangedRule, decimal: str, ignore: frozenset[str] = frozenset()) -> bool:
    """Si dos reglas hacen lo mismo en cada celda: mismas opciones y mismas fórmulas, vistas desde la misma celda
    (`ignore`: campos que no cuentan, como un identificador)."""
    (ar, ac), (br, bc) = anchor(a), anchor(b)
    skip = {"ranges", *ignore}
    return a.model_dump(exclude=skip) == rebased(b, ar - br, ac - bc, decimal).model_dump(exclude=skip)


def clear[R: RangedRule](rules: list[R], holes: list[Rect], decimal: str) -> list[R]:
    """Quita esas celdas de las reglas (las que se quedan sin celdas desaparecen)."""
    out = []
    for rule in rules:
        pieces = rects(rule)
        if not any(p.intersects(h) for p in pieces for h in holes):
            out.append(rule)
            continue
        for hole in holes:
            pieces = [part for p in pieces for part in subtract(p, hole)]
        kept = with_ranges(rule, pieces, decimal)
        if kept is not None:
            out.append(kept)
    return out


def shift[R: RangedRule](
    rules: list[R],
    home: str,
    axis: str,
    at: int,
    count: int,
    insert: bool,
    decimal: str,
    band: rw.Band = None,
) -> list[R]:
    """Insertar o eliminar filas o columnas mueve las reglas con sus celdas (crecen si se inserta dentro, y una
    columna completa sigue completa) y ajusta sus fórmulas como las de las celdas. Las reglas que se quedan sin
    celdas desaparecen. Con `band` se insertan o eliminan celdas: solo se mueve lo que está en esas columnas (al
    mover filas) o filas (al mover columnas)."""
    adjust = (rw.insert if insert else rw.delete)(home, home, axis, at, count, band)
    top, cross = (MAX_ROWS, MAX_COLS) if axis == "row" else (MAX_COLS, MAX_ROWS)
    lo_b, hi_b = band if band is not None else (0, cross - 1)

    def before(i: int, j: int) -> int:  # dónde estaba una celda que sigue existiendo (j: su otra coordenada)
        if not lo_b <= j <= hi_b:
            return i
        if insert:
            return i - count if i >= at + count else i
        return i + count if i >= at else i

    def make(a: int, b: int, x0: int, x1: int) -> Rect:  # a-b en el eje que se mueve, x0-x1 en el otro
        return Rect(a, x0, b, x1) if axis == "row" else Rect(x0, a, x1, b)

    out = []
    for rule in rules:
        moved = []
        for r0, c0, r1, c1 in rule.ranges:
            lo, hi = (r0, r1) if axis == "row" else (c0, c1)
            x0, x1 = (c0, c1) if axis == "row" else (r0, r1)
            if x0 < lo_b:  # lo que queda fuera de las celdas que se mueven no cambia
                moved.append(make(lo, hi, x0, min(x1, lo_b - 1)))
            if x1 > hi_b:
                moved.append(make(lo, hi, max(x0, hi_b + 1), x1))
            x0, x1 = max(x0, lo_b), min(x1, hi_b)
            if x0 > x1:
                continue
            if (lo, hi) == (0, top - 1):  # una columna (o fila) completa sigue completa
                moved.append(make(lo, hi, x0, x1))
                continue
            span = shift_span(lo, hi, at, count, insert)
            if span is None or span[0] >= top:
                continue
            moved.append(make(span[0], min(span[1], top - 1), x0, x1))
        if not moved:
            continue
        ordered = coalesce(moved)
        nr, nc = ordered[0].r0, ordered[0].c0
        ar, ac = anchor(rule)
        dr, dc = (before(nr, nc) - ar, nc - ac) if axis == "row" else (nr - ar, before(nc, nr) - ac)
        placed = rebased(rule, dr, dc, decimal).map_formulas(lambda f: rw.rewrite(f, decimal, adjust))
        out.append(placed.model_copy(update={"ranges": [x.to_list() for x in ordered]}))
    return out
