"""Ventana Inspección (Fórmulas → Auditoría de fórmulas): las celdas que se vigilan en cada hoja.

Como Excel (`cellWatches` de cada hoja en XLSX), las inspecciones son del libro: se guardan con la hoja como
`[[fila, columna], …]` y se mueven con sus celdas al insertar o eliminar filas, columnas o celdas; la de una celda que
se elimina desaparece.
"""

from typing import Any

from app.sheets.refs import MAX_COLS, MAX_ROWS

MAX_WATCHES = 500  # por hoja


def load(raw: Any) -> list[tuple[int, int]]:
    """Las celdas guardadas, sin repetidas ni imposibles, en el orden en que se agregaron."""
    out: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for item in raw or []:
        if not isinstance(item, list | tuple) or len(item) != 2:
            continue
        r, c = item
        if not isinstance(r, int) or not isinstance(c, int) or isinstance(r, bool) or isinstance(c, bool):
            continue
        if 0 <= r < MAX_ROWS and 0 <= c < MAX_COLS and (r, c) not in seen:
            seen.add((r, c))
            out.append((r, c))
    return out[:MAX_WATCHES]


def dump(cells: list[tuple[int, int]]) -> list[list[int]]:
    return [[r, c] for r, c in cells]


def inside(raw: Any, rows: int, cols: int) -> list[list[int]]:
    """Las de dentro de una hoja de `rows` × `cols` (al importar un archivo)."""
    return dump([(r, c) for r, c in load(raw) if r < rows and c < cols])


def shift(
    raw: Any, axis: str, at: int, count: int, insert: bool, band: tuple[int, int] | None = None
) -> list[list[int]]:
    """Insertar o eliminar `count` filas (o columnas) desde `at`: las celdas de más abajo (o a la derecha) se mueven
    y las eliminadas se quitan. Con `band`, solo cambian las de esas columnas (o filas), como al insertar celdas."""
    top = MAX_ROWS if axis == "row" else MAX_COLS
    out: list[tuple[int, int]] = []
    for r, c in load(raw):
        i, j = (r, c) if axis == "row" else (c, r)
        if band is None or band[0] <= j <= band[1]:
            if insert:
                if i >= at:
                    i += count
                    if i >= top:
                        continue  # se sale de la hoja
            elif at <= i < at + count:
                continue
            elif i >= at + count:
                i -= count
        out.append((i, j) if axis == "row" else (j, i))
    return dump(out)
