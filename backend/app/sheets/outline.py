"""Agrupar filas y columnas (Datos → Agrupar, Desagrupar, Borrar esquema), como el esquema de Excel.

Cada fila (o columna) tiene un nivel de esquema de 0 a 7, que se guarda como tramos `[inicio, fin, nivel]` en
`workbook_sheets.outline` (solo los de nivel 1 o más). Un **grupo** de nivel N es un tramo seguido de filas con nivel
N o mayor; su fila de resumen (donde Excel pone el botón «−»/«+») es la de justo debajo (o la de arriba si los
resúmenes no van debajo), como en Excel. Contraer un grupo oculta sus filas y lo recuerda (`rows_closed`: el primer
índice del grupo y su nivel, como la marca `collapsed` de Excel), así que al expandir otro más grande los grupos de
adentro que estaban contraídos siguen así.

El estado de una hoja es un diccionario: `rows`, `cols` (tramos), `rows_closed`, `cols_closed` (grupos contraídos),
`below` y `right` (dónde van los resúmenes; por omisión, debajo y a la derecha). Uno vacío: la hoja no tiene esquema.
Las funciones de aquí no tocan la base de datos: devuelven el esquema nuevo y qué tramos ocultar o mostrar.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from app.sheets.refs import Steps

MAX_LEVEL = 7  # como Excel
MAX_SPANS = 20_000

Axis = Literal["row", "col"]
Span = tuple[int, int, int]  # inicio, fin, nivel
Group = tuple[int, int]


class OutlineError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Outline:
    rows: list[Span] = field(default_factory=list)
    cols: list[Span] = field(default_factory=list)
    rows_closed: list[tuple[int, int]] = field(default_factory=list)
    cols_closed: list[tuple[int, int]] = field(default_factory=list)
    below: bool = True
    right: bool = True

    def spans(self, axis: Axis) -> list[Span]:
        return self.rows if axis == "row" else self.cols

    def closed(self, axis: Axis) -> list[tuple[int, int]]:
        return self.rows_closed if axis == "row" else self.cols_closed

    def set(self, axis: Axis, spans: list[Span], closed: Iterable[tuple[int, int]]) -> None:
        spans = normalize(spans)
        kept = _closed(spans, closed)
        if axis == "row":
            self.rows, self.rows_closed = spans, kept
        else:
            self.cols, self.cols_closed = spans, kept

    def summary_after(self, axis: Axis) -> bool:
        """Si el resumen de cada grupo va después (debajo o a la derecha)."""
        return self.below if axis == "row" else self.right


def load(raw: dict[str, Any] | None) -> Outline:
    raw = raw or {}

    def spans(key: str) -> list[Span]:
        return normalize((int(a), int(b), int(n)) for a, b, n in raw.get(key) or [])

    out = Outline(rows=spans("rows"), cols=spans("cols"), below=raw.get("below", True) is not False)
    out.right = raw.get("right", True) is not False
    out.rows_closed = _closed(out.rows, ((int(i), int(n)) for i, n in raw.get("rows_closed") or []))
    out.cols_closed = _closed(out.cols, ((int(i), int(n)) for i, n in raw.get("cols_closed") or []))
    return out


def dump(o: Outline) -> dict[str, Any]:
    """El diccionario que se guarda (vacío si no hay esquema ni ajustes distintos de los de Excel)."""
    out: dict[str, Any] = {}
    for key, spans in (("rows", o.rows), ("cols", o.cols)):
        if spans:
            out[key] = [list(s) for s in spans]
    for key, closed in (("rows_closed", o.rows_closed), ("cols_closed", o.cols_closed)):
        if closed:
            out[key] = [list(c) for c in closed]
    if not o.below:
        out["below"] = False
    if not o.right:
        out["right"] = False
    return out


def normalize(spans: Iterable[Span]) -> list[Span]:
    """Tramos ordenados, sin nivel 0 y con los vecinos del mismo nivel unidos."""
    out: list[Span] = []
    for a, b, n in sorted(s for s in spans if s[2] > 0 and s[1] >= s[0]):
        n = min(n, MAX_LEVEL)
        if out and out[-1][2] == n and out[-1][1] + 1 >= a:
            out[-1] = (out[-1][0], max(out[-1][1], b), n)
        elif out and out[-1][1] >= a:  # (no debería pasar: los tramos no se enciman)
            raise OutlineError("sheet.outline_invalid", "El esquema de la hoja no es válido.")
        else:
            out.append((a, b, n))
    if len(out) > MAX_SPANS:
        raise OutlineError("sheet.outline_too_large", "El esquema tiene demasiados grupos.")
    return out


def level_at(spans: list[Span], i: int) -> int:
    for a, b, n in spans:
        if a <= i <= b:
            return n
        if a > i:
            break
    return 0


def max_level(spans: list[Span]) -> int:
    return max((n for _, _, n in spans), default=0)


def groups(spans: list[Span], level: int) -> list[Group]:
    """Los grupos de un nivel: tramos seguidos con ese nivel o más."""
    out: list[Group] = []
    for a, b, n in spans:
        if n < level:
            continue
        if out and out[-1][1] + 1 == a:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def group_at(spans: list[Span], i: int, level: int) -> Group | None:
    return next(((a, b) for a, b in groups(spans, level) if a <= i <= b), None)


def _closed(spans: list[Span], closed: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Las marcas de grupos contraídos que siguen siendo un grupo, una por grupo (con su primer índice)."""
    seen: set[tuple[int, int]] = set()
    for i, n in closed:
        g = group_at(spans, i, n) if 1 <= n <= MAX_LEVEL else None
        if g is not None:
            seen.add((g[0], n))
    return sorted(seen)


def change(spans: list[Span], start: int, end: int, delta: int) -> list[Span]:
    """Sube (agrupar) o baja (desagrupar) un nivel el tramo [start, end]."""
    out: list[Span] = []
    inside: list[Span] = []
    for a, b, n in spans:
        if b < start or a > end:
            out.append((a, b, n))
            continue
        if a < start:
            out.append((a, start - 1, n))
        if b > end:
            out.append((end + 1, b, n))
        inside.append((max(a, start), min(b, end), n))
    pos = start
    gaps: list[Span] = []
    for a, b, _ in inside:
        if pos < a:
            gaps.append((pos, a - 1, 0))
        pos = b + 1
    if pos <= end:
        gaps.append((pos, end, 0))
    for a, b, n in [*inside, *gaps]:
        if n + delta > MAX_LEVEL:
            raise OutlineError("sheet.outline_depth", f"No se pueden anidar más de {MAX_LEVEL} niveles de grupos.")
        if n + delta > 0:
            out.append((a, b, n + delta))
    return normalize(out)


@dataclass
class Visibility:
    """Lo que hay que ocultar y mostrar, en este orden (mostrar va primero)."""

    show: list[Group] = field(default_factory=list)
    hide: list[Group] = field(default_factory=list)


def _covered(groups_: Iterable[Group], a: int, b: int) -> list[Group]:
    """Las partes de [a, b] que no cubren los grupos dados."""
    out = [(a, b)]
    for ga, gb in groups_:
        nxt: list[Group] = []
        for x, y in out:
            if gb < x or ga > y:
                nxt.append((x, y))
                continue
            if x < ga:
                nxt.append((x, ga - 1))
            if y > gb:
                nxt.append((gb + 1, y))
        out = nxt
    return out


def closed_groups(o: Outline, axis: Axis) -> list[tuple[int, int, int]]:
    spans = o.spans(axis)
    out = []
    for i, n in o.closed(axis):
        g = group_at(spans, i, n)
        if g is not None:
            out.append((g[0], g[1], n))
    return out


def group(o: Outline, axis: Axis, start: int, end: int) -> None:
    o.set(axis, change(o.spans(axis), start, end, 1), o.closed(axis))


def ungroup(o: Outline, axis: Axis, start: int, end: int) -> Visibility:
    """Desagrupar: como Excel, las filas que ocultaba un grupo contraído que ya no existe vuelven a verse."""
    spans = o.spans(axis)
    if not any(a <= end and b >= start for a, b, _ in spans):
        raise OutlineError("sheet.outline_none", "Esas filas o columnas no están agrupadas.")
    before = closed_groups(o, axis)
    o.set(axis, change(spans, start, end, -1), o.closed(axis))
    after = [(a, b) for a, b, _ in closed_groups(o, axis)]
    vis = Visibility()
    for a, b, _ in before:
        lo, hi = max(a, start), min(b, end)
        if lo <= hi:
            vis.show += _covered(after, lo, hi)
    return vis


def toggle(o: Outline, axis: Axis, index: int, level: int, collapse: bool) -> Visibility:
    """Contraer (−) o expandir (+) el grupo de ese nivel que contiene `index`."""
    spans = o.spans(axis)
    g = group_at(spans, index, level)
    if g is None:
        raise OutlineError("sheet.outline_group", "Ese grupo ya no existe.")
    a, b = g
    closed = [(i, n) for i, n in o.closed(axis) if not (n == level and a <= i <= b)]
    vis = Visibility()
    if collapse:
        closed.append((a, level))
        vis.hide.append((a, b))
    else:
        vis.show.append((a, b))
        # los grupos de adentro que estaban contraídos siguen así
        vis.hide += [(x, y) for x, y, n in closed_groups(o, axis) if n > level and a <= x and y <= b]
    o.set(axis, spans, closed)
    return vis


def show_level(o: Outline, axis: Axis, level: int) -> Visibility:
    """Los botones de nivel (1, 2, 3…): se ven las filas de nivel menor que `level`; los grupos de ese nivel y más
    quedan contraídos, los de menos, expandidos."""
    spans = o.spans(axis)
    if not spans:
        raise OutlineError("sheet.outline_none", "La hoja no tiene grupos.")
    vis = Visibility()
    closed: list[tuple[int, int]] = []
    for n in range(level, max_level(spans) + 1):
        closed += [(a, n) for a, _ in groups(spans, n)]
    vis.show = [(a, b) for a, b, n in spans if n < level]
    vis.hide = [(a, b) for a, b, n in spans if n >= level]
    o.set(axis, spans, closed)
    return vis


def shift(raw: dict[str, Any] | None, axis: Axis, at: int, count: int, insert: bool) -> dict[str, Any]:
    """El esquema al insertar o eliminar filas (o columnas): como Excel, insertar dentro de un grupo lo agranda."""
    return shift_steps(raw, axis, Steps([(at, count)], insert))


def shift_steps(raw: dict[str, Any] | None, axis: Axis, change: Steps) -> dict[str, Any]:
    """`shift` en varios lugares a la vez. Una marca de grupo contraído que se elimina queda en la fila que sigue."""
    o = load(raw)
    spans = o.spans(axis)
    if not spans:
        return dump(o)
    moved: list[Span] = []
    for a, b, n in spans:
        s = change.span(a, b)
        if s is not None:
            moved.append((s[0], s[1], n))
    closed = [(change.start(i), n) for i, n in o.closed(axis)]
    o.set(axis, _joined(moved), closed)
    return dump(o)


def _joined(spans: list[Span]) -> list[Span]:
    """Tramos que quedaron encimados al insertar dentro de dos grupos vecinos: cada fila con el nivel mayor."""
    out: list[Span] = []
    for a, b, n in sorted(spans):
        if out and out[-1][1] >= a:
            pa, pb, pn = out.pop()
            if pa < a:
                out.append((pa, a - 1, pn))
            out.append((a, min(pb, b), max(pn, n)))
            if pb > b:
                out.append((b + 1, pb, pn))
            elif b > pb:
                out.append((pb + 1, b, n))
        else:
            out.append((a, b, n))
    return out


# --------------------------------------------------------------------------- archivos (XLSX y ODS)


def from_levels(levels: dict[int, int]) -> list[Span]:
    """Los tramos a partir del nivel de cada fila (o columna), como vienen en XLSX. Más de 7 niveles: OutlineError."""
    out: list[Span] = []
    for i in sorted(k for k, n in levels.items() if n > 0):
        n = levels[i]
        if n > MAX_LEVEL:
            raise OutlineError("sheet.outline_depth", "El esquema tiene más de 7 niveles.")
        if out and out[-1][1] + 1 == i and out[-1][2] == n:
            out[-1] = (out[-1][0], i, n)
        else:
            out.append((i, i, n))
    return normalize(out)


def all_groups(spans: list[Span]) -> list[tuple[int, int, int]]:
    """Todos los grupos (inicio, fin, nivel): ordenados por inicio y, entre los que empiezan juntos, de afuera hacia
    adentro (así se anidan en ODS)."""
    found = [(a, b, n) for n in range(1, max_level(spans) + 1) for a, b in groups(spans, n)]
    return sorted(found, key=lambda g: (g[0], g[2]))


def summary_index(o: Outline, axis: Axis, start: int, end: int) -> int:
    """La fila (o columna) de resumen de un grupo: la de después o la de antes (−1 si no hay, al principio)."""
    return end + 1 if o.summary_after(axis) else start - 1


def closed_by_summary(o: Outline, axis: Axis, marks: Iterable[int]) -> list[tuple[int, int]]:
    """Grupos contraídos según las filas de resumen marcadas `collapsed` (XLSX): el grupo de nivel uno más que el
    resumen, junto a él."""
    spans = o.spans(axis)
    out = []
    for s in marks:
        n = level_at(spans, s) + 1
        g = group_at(spans, s - 1 if o.summary_after(axis) else s + 1, n) if n <= MAX_LEVEL else None
        if g is not None:
            out.append((g[0], n))
    return out
