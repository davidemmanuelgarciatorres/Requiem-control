"""El aspecto de cada celda de una tabla con su estilo, para Diseño de tabla → Convertir en rango: como en Excel, las
celdas se quedan con el aspecto de la tabla como formato propio (lo que ya tenían va encima). También al descargar en
los formatos sin tablas (ODS, XML de Excel 2003, HTML), con los colores exactos (`exact`), como al imprimir.

Es el mismo cálculo con el que la hoja dibuja las tablas (`tableLook` en
frontend/src/features/spreadsheet/model/tables.ts): las partes del estilo se aplican en orden, las bandas alternan entre
las filas y columnas que se ven y cada línea se dibuja una sola vez (la de abajo y la de la derecha las pone la celda;
la de arriba y la de la izquierda, solo la primera fila y la primera columna de la tabla que se ven). Los rellenos y las
líneas quedan con los colores exactos del estilo; un color de letra que no se leería en la hoja oscura (como el negro
de «Texto 1» sin relleno) queda automático, igual que se veía la tabla.
"""

import bisect
import re
from collections.abc import Iterable
from functools import cache
from typing import Any

from app.sheets.table_style_data import STYLES
from app.sheets.tables import Table
from app.sheets.theme import OFFICE_THEME, contrast, tint

PARTS = ("whole", "colStripe1", "colStripe2", "rowStripe1", "rowStripe2", "lastCol", "firstCol", "header", "totals")
PAGE = "#0A0D13"  # fondo de la hoja (--rc-sheet-bg en frontend/src/styles/spreadsheet.css)

Box = tuple[int, int, int, int]
Cell = tuple[int, int]


@cache
def theme_color(code: str) -> str:
    """Código de color de un estilo («4», «4+0.8», «0-0.15») → «#RRGGBB»."""
    m = re.fullmatch(r"(\d+)([+-][\d.]+)?", code)
    index = int(m.group(1)) if m else -1
    base = OFFICE_THEME[index] if 0 <= index < len(OFFICE_THEME) else "000000"
    return "#" + (tint(base, float(m.group(2))) if m and m.group(2) else base).upper()


class Shown:
    """Las filas (o columnas) que se ven, a partir de los tramos ocultos [desde, hasta]."""

    def __init__(self, hidden: Iterable[Iterable[int]]):
        spans: list[list[int]] = []
        for a, b in sorted((int(x[0]), int(x[1])) for x in (list(h) for h in hidden) if len(x) == 2):
            if spans and a <= spans[-1][1] + 1:
                spans[-1][1] = max(spans[-1][1], b)
            else:
                spans.append([a, b])
        self.spans = spans
        self.starts = [a for a, _ in spans]
        self.before = [0]
        for a, b in spans:
            self.before.append(self.before[-1] + b - a + 1)

    def _last(self, i: int) -> int:
        """Índice del último tramo que empieza en `i` o antes (-1 si ninguno)."""
        return bisect.bisect_right(self.starts, i) - 1

    def _span(self, i: int) -> list[int] | None:
        k = self._last(i)
        return self.spans[k] if k >= 0 and self.spans[k][1] >= i else None

    def next(self, i: int) -> int:
        span = self._span(i + 1)
        return (span[1] if span else i) + 1

    def prev(self, i: int) -> int:
        span = self._span(i - 1)
        return (span[0] if span else i) - 1

    def hidden_before(self, i: int) -> int:
        k = self._last(i - 1)
        if k < 0:
            return 0
        a, b = self.spans[k]
        return self.before[k] + min(b, i - 1) - a + 1


class _Looks:
    """El aspecto de las celdas de una tabla. Las celdas de la misma clase de fila y de columna (y con vecinos de la
    misma clase) se ven igual, así que cada aspecto se calcula una sola vez aunque la tabla tenga miles de filas."""

    def __init__(self, t: Table, rows: Shown, cols: Shown, exact: bool = False):
        self.t, self.rows, self.cols, self.exact = t, rows, cols, exact
        self.style = STYLES.get(t.style or "")
        r0, _, r1, _ = t.range
        self.dr0, self.dr1 = r0 + int(t.header), r1 - int(t.totals)
        self.cache: dict[Any, dict[str, Any] | None] = {}

    def inside(self, r: int, c: int) -> bool:
        r0, c0, r1, c1 = self.t.range
        return r0 <= r <= r1 and c0 <= c <= c1

    def box(self, part: str, r: int, c: int) -> Box | None:
        """El rectángulo de la parte del estilo que contiene la celda (o None si esa parte no la toca)."""
        t = self.t
        r0, c0, r1, c1 = t.range
        if not self.inside(r, c):
            return None
        data = self.dr0 <= r <= self.dr1
        if part == "whole":
            return (r0, c0, r1, c1)
        if part == "header":
            return (r0, c0, r0, c1) if t.header and r == r0 else None
        if part == "totals":
            return (r1, c0, r1, c1) if t.totals and r == r1 else None
        if part == "firstCol":
            return (r0, c0, r1, c0) if t.first_col and c == c0 else None
        if part == "lastCol":
            return (r0, c1, r1, c1) if t.last_col and c == c1 else None
        if part in ("rowStripe1", "rowStripe2"):
            if not t.banded_rows or not data:
                return None
            n = r - self.dr0 - (self.rows.hidden_before(r) - self.rows.hidden_before(self.dr0))
            return (r, c0, r, c1) if n % 2 == (0 if part == "rowStripe1" else 1) else None
        if not t.banded_cols or not data:
            return None
        n = c - c0 - (self.cols.hidden_before(c) - self.cols.hidden_before(c0))
        return (self.dr0, c, self.dr1, c) if n % 2 == (0 if part == "colStripe1" else 1) else None

    def edge(self, a: Cell | None, b: Cell | None, vertical: bool) -> str | None:
        """La línea entre dos celdas vecinas (`a` arriba o a la izquierda; una puede quedar fuera de la tabla): la de
        la última parte que la define. Dentro de una parte es su línea de adentro; en su orilla, la de esa orilla."""
        out = None
        for part in PARTS:
            look = (self.style or {}).get(part)
            if not look:
                continue
            box_a = self.box(part, *a) if a else None
            box_b = self.box(part, *b) if b else None
            if box_a and box_b and box_a == box_b:
                out = look.get("bv" if vertical else "bh", out)
                continue
            if box_a:
                out = look.get("br" if vertical else "bb", out)
            if box_b:
                out = look.get("bl" if vertical else "bt", out)
        return out if isinstance(out, str) else None

    def row_class(self, r: int) -> Any:
        r0, _, r1, _ = self.t.range
        if not r0 <= r <= r1:
            return None
        n = r - self.dr0 - (self.rows.hidden_before(r) - self.rows.hidden_before(self.dr0))
        return (r == r0, r == r1, self.dr0 <= r <= self.dr1, n % 2)

    def col_class(self, c: int) -> Any:
        _, c0, _, c1 = self.t.range
        if not c0 <= c <= c1:
            return None
        n = c - c0 - (self.cols.hidden_before(c) - self.cols.hidden_before(c0))
        return (c == c0, c == c1, n % 2)

    def look(self, r: int, c: int) -> dict[str, Any] | None:
        if not self.style:
            return None
        up, down = self.rows.prev(r), self.rows.next(r)
        left, right = self.cols.prev(c), self.cols.next(c)
        key = (
            self.row_class(r),
            self.row_class(down),
            self.row_class(up) is not None,
            self.col_class(c),
            self.col_class(right),
            self.col_class(left) is not None,
        )
        if key not in self.cache:
            self.cache[key] = self._compute(r, c, up, down, left, right)
        return self.cache[key]

    def _compute(self, r: int, c: int, up: int, down: int, left: int, right: int) -> dict[str, Any] | None:
        style = self.style or {}
        out: dict[str, Any] = {}
        fc = None
        for part in PARTS:
            look = style.get(part)
            if not look or self.box(part, r, c) is None:
                continue
            if look.get("b"):
                out["b"] = True
            fc = look.get("fc", fc)
            if "bg" in look:
                out["bg"] = theme_color(str(look["bg"]))
        if fc:
            color = theme_color(str(fc))
            if self.exact or contrast(color, out.get("bg", PAGE)) >= 3:
                out["fc"] = color
        lines = {
            "bb": self.edge((r, c), (down, c) if self.inside(down, c) else None, False),
            "br": self.edge((r, c), (r, right) if self.inside(r, right) else None, True),
            "bt": None if self.inside(up, c) else self.edge(None, (r, c), False),
            "bl": None if self.inside(r, left) else self.edge(None, (r, c), True),
        }
        for side, code in lines.items():
            if code:
                width, color = code.split(" ")
                out[side] = {"s": width, "c": theme_color(color)}
        return out or None


def looks(
    t: Table, hidden_rows: Iterable[Iterable[int]], hidden_cols: Iterable[Iterable[int]], exact: bool = False
) -> dict[Cell, dict[str, Any]]:
    """El aspecto de cada celda de la tabla con su estilo (solo las que tienen alguno; nada si no tiene estilo).
    `exact`: el color de letra del estilo siempre (en papel o en otro programa), no solo cuando se lee en la hoja."""
    calc = _Looks(t, Shown(hidden_rows), Shown(hidden_cols), exact)
    if not calc.style:
        return {}
    r0, c0, r1, c1 = t.range
    out: dict[Cell, dict[str, Any]] = {}
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            look = calc.look(r, c)
            if look:
                out[(r, c)] = look
    return out
