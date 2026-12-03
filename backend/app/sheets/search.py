"""Buscar y reemplazar (Inicio → Buscar y seleccionar), con los comodines de Excel.

`?` es un carácter cualquiera, `*` cualquier cantidad de caracteres (incluso ninguno) y `~` delante de `?`, `*` o `~`
los busca tal cual. Sin «coincidir con el contenido de toda la celda», el texto buscado puede estar en cualquier
parte de la celda.

La coincidencia no usa expresiones regulares con `.*` (con ciertos textos podrían tardar muchísimo): el patrón se
parte en tramos sin `*`, de largo fijo, y cada tramo se busca por separado.

Buscar mira el texto que se escribió en la celda («Fórmulas») o el que se ve («Valores»). Reemplazar, como en Excel,
cambia solo lo escrito (ver `ReplaceText` en ops.py).
"""

import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Workbook, WorkbookSheet
from app.sheets.display import display
from app.sheets.refs import Rect

MAX_QUERY = 255  # mismo largo máximo que el cuadro «Buscar» de Excel
MAX_RESULTS = 5_000  # coincidencias que devuelve una búsqueda
MAX_SCAN = 500_000  # celdas con contenido que revisa una búsqueda (libros enormes: buscar en una hoja o selección)
PREVIEW = 200  # caracteres de cada celda que se devuelven para la lista de resultados

_ANY = object()
_CELLS = (
    "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL "
    "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 "
)
_FIND_SQL = {"rows": _CELLS + "ORDER BY row, col", "cols": _CELLS + "ORDER BY col, row"}


class FindIn(BaseModel):
    """Una búsqueda. `sheet` es la hoja activa; `range` limita la búsqueda a la selección (solo con `scope` "sheet")."""

    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=MAX_QUERY)
    sheet: uuid.UUID
    scope: Literal["sheet", "workbook"] = "sheet"
    range: list[int] | None = None
    look_in: Literal["formulas", "values"] = "formulas"
    match_case: bool = False
    whole_cell: bool = False
    by: Literal["rows", "cols"] = "rows"


def _tokens(query: str) -> list[list[Any]]:
    """Tramos del patrón separados por `*` (varios `*` seguidos cuentan como uno). Cada tramo es una lista de
    caracteres y `_ANY` (`?`). Un `*` al principio o al final deja un tramo vacío en ese extremo."""
    segments: list[list[Any]] = [[]]
    i = 0
    while i < len(query):
        ch = query[i]
        if ch == "~" and i + 1 < len(query) and query[i + 1] in "*?~":
            segments[-1].append(query[i + 1])
            i += 2
            continue
        if ch == "*":
            if segments[-1] or len(segments) == 1:
                segments.append([])
        elif ch == "?":
            segments[-1].append(_ANY)
        else:
            segments[-1].append(ch)
        i += 1
    return segments


class WildcardPattern:
    """Un texto buscado con los comodines de Excel."""

    def __init__(self, query: str, *, match_case: bool = False, whole_cell: bool = False) -> None:
        if not query:
            raise ValueError("búsqueda vacía")
        self.whole_cell = whole_cell
        flags = re.DOTALL | (0 if match_case else re.IGNORECASE)
        self.segments = _tokens(query)
        self.lengths = [len(s) for s in self.segments]
        # Cada tramo tiene largo fijo: buscarlo (o todas sus apariciones, con la búsqueda hacia adelante) es lineal.
        sources = ["".join("." if t is _ANY else re.escape(t) for t in s) for s in self.segments]
        self.plain = [re.compile(src, flags) if src else None for src in sources]
        self.every = [re.compile(f"(?=(?:{src}))", flags) if src else None for src in sources]

    def _last(self, j: int, s: str, lo: int, hi: int) -> int | None:
        """Última posición p (lo ≤ p ≤ hi) donde empieza el tramo j."""
        if hi < lo:
            return None
        found = None
        for m in self.every[j].finditer(s, lo, hi + self.lengths[j]):  # type: ignore[union-attr]
            found = m.start()
        return found

    def search(self, s: str, pos: int = 0) -> tuple[int, int] | None:
        """La primera coincidencia desde `pos` (la que empieza más a la izquierda; cada `*` toma todo lo que puede,
        como en Excel). Devuelve (inicio, fin) o None."""
        k = len(self.segments) - 1
        if k == 0:
            m = self.plain[0].search(s, pos)  # type: ignore[union-attr]
            return (m.start(), m.end()) if m else None
        # Los tramos después del primero, de derecha a izquierda, en su última posición posible.
        limit = len(s)
        starts = [0] * (k + 1)
        for j in range(k, 0, -1):
            if self.lengths[j] == 0:  # `*` final: llega hasta el final del texto
                starts[j] = limit
                continue
            p = self._last(j, s, pos + self.lengths[0], limit - self.lengths[j])
            if p is None:
                return None
            starts[j] = limit = p
        if self.lengths[0] == 0:
            begin = pos
        else:
            m = self.plain[0].search(s, pos, starts[1])  # type: ignore[union-attr]
            if m is None:
                return None
            begin = m.start()
        return begin, starts[k] + self.lengths[k]

    def fullmatch(self, s: str) -> bool:
        k = len(self.segments) - 1
        if k == 0:
            return self.plain[0].fullmatch(s) is not None  # type: ignore[union-attr]
        first, last = self.lengths[0], self.lengths[k]
        if first + last > len(s):
            return False
        if first and not self.plain[0].match(s):  # type: ignore[union-attr]
            return False
        if last and not self.plain[k].fullmatch(s, len(s) - last):  # type: ignore[union-attr]
            return False
        pos, end = first, len(s) - last
        for j in range(1, k):
            if self.lengths[j] == 0:
                continue
            m = self.plain[j].search(s, pos, end)  # type: ignore[union-attr]
            if m is None:
                return False
            pos = m.end()
        return True

    def matches(self, s: str) -> bool:
        return self.fullmatch(s) if self.whole_cell else self.search(s) is not None

    def replace(self, s: str, replacement: str) -> tuple[str, int]:
        """Reemplaza todas las coincidencias (sin solaparse). Devuelve el texto nuevo y cuántas se reemplazaron."""
        if self.whole_cell:
            return (replacement, 1) if self.fullmatch(s) else (s, 0)
        out: list[str] = []
        pos = count = 0
        while pos <= len(s):
            found = self.search(s, pos)
            if found is None:
                break
            begin, end = found
            # Una coincidencia vacía solo es posible con un patrón de puros `*`, y solo al final del texto: después
            # de otra coincidencia ya no queda nada que reemplazar.
            if begin == end and count:
                break
            out.append(s[pos:begin])
            out.append(replacement)
            count += 1
            pos = end
            if begin == end:
                break
        if count == 0:
            return s, 0
        out.append(s[pos:])
        return "".join(out), count


def searchable_input(raw: str) -> tuple[str, str]:
    """El texto escrito en la celda sin el apóstrofo inicial (que solo indica «guardar como texto», como en Excel).
    Devuelve (prefijo, texto)."""
    return ("'", raw[1:]) if raw.startswith("'") else ("", raw)


# --------------------------------------------------------------------------- buscar


def _rect_of(sheet: WorkbookSheet, v: list[int] | None) -> Rect:
    if v is None:
        return Rect(0, 0, sheet.row_count - 1, sheet.col_count - 1)
    try:
        rect = Rect.from_list(v)
    except ValueError as e:
        raise ApiError(422, "sheet.invalid_range", str(e)) from e
    return Rect(rect.r0, rect.c0, min(rect.r1, sheet.row_count - 1), min(rect.c1, sheet.col_count - 1))


def find(
    db: Session, wb: Workbook, sheets: list[WorkbookSheet], body: FindIn, settings: dict[str, Any]
) -> dict[str, Any]:
    """Coincidencias en orden: por filas (A1, B1, …, A2) o por columnas (A1, A2, …, B1); con `scope` "workbook", hoja
    por hoja en el orden de las pestañas (las hojas ocultas no se revisan, como en Excel)."""
    active = next((s for s in sheets if s.id == body.sheet), None)
    if active is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    targets = [active] if body.scope == "sheet" else [s for s in sheets if not s.hidden or s.id == active.id]
    pattern = WildcardPattern(body.query, match_case=body.match_case, whole_cell=body.whole_cell)
    matches: list[dict[str, Any]] = []
    scanned = 0
    truncated = incomplete = False
    for sheet in targets:
        rect = _rect_of(sheet, body.range if body.scope == "sheet" else None)
        result = db.execute(
            text(_FIND_SQL[body.by]).execution_options(yield_per=2_000),
            {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1},
        )
        try:
            for x in result:
                scanned += 1
                if scanned > MAX_SCAN:
                    incomplete = True
                    break
                shown = None
                if body.look_in == "values":
                    shown = display(x.value, (x.style or {}).get("nf"), settings)
                    hit = pattern.matches(shown)
                else:
                    hit = pattern.matches(searchable_input(x.input)[1])
                if not hit:
                    continue
                if len(matches) == MAX_RESULTS:
                    truncated = True
                    break
                if shown is None:
                    shown = display(x.value, (x.style or {}).get("nf"), settings)
                matches.append(
                    {"sheet": str(sheet.id), "r": x.row, "c": x.col, "i": x.input[:PREVIEW], "d": shown[:PREVIEW]}
                )
        finally:
            result.close()
        if truncated or incomplete:
            break
    return {
        "revision": wb.revision,
        "matches": matches,
        "truncated": truncated,
        "incomplete": incomplete,
    }
