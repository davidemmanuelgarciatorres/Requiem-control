"""Consolidar: juntar varios rangos en uno con una función, por posición o por sus rótulos, como Excel."""

import math
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

MAX_SOURCES = 64
MAX_OUT_CELLS = 200_000

FUNCTIONS: dict[str, Callable[[list[float]], float | None]] = {
    "sum": math.fsum,
    "average": lambda v: math.fsum(v) / len(v),
    "max": max,
    "min": min,
    "product": math.prod,
    "stdev": lambda v: statistics.stdev(v) if len(v) > 1 else None,
    "stdevp": statistics.pstdev,
    "var": lambda v: statistics.variance(v) if len(v) > 1 else None,
    "varp": statistics.pvariance,
}


@dataclass
class Block:
    """Un origen: su tamaño, sus valores y lo que se ve en su primera fila y su primera columna (los rótulos)."""

    rows: int
    cols: int
    values: dict[tuple[int, int], dict[str, Any]]
    labels: dict[tuple[int, int], str]


@dataclass
class Result:
    rows: int
    cols: int
    cells: dict[tuple[int, int], dict[str, Any]]  # los rótulos son textos


def _one(function: str, found: list[dict[str, Any]]) -> dict[str, Any] | None:
    if function == "count":  # Cuenta: todo lo que no está vacío (CONTARA)
        return {"t": "n", "v": len(found)}
    numbers = [float(x["v"]) for x in found if x["t"] == "n"]
    if function == "count_numbers":
        return {"t": "n", "v": len(numbers)}
    error = next((x for x in found if x["t"] == "e"), None)
    if error is not None:  # como las funciones de Excel: un error en los datos se ve en el resultado
        return error
    if not numbers:
        return None
    try:
        got = FUNCTIONS[function](numbers)
    except OverflowError:
        got = math.inf
    if got is None:
        return {"t": "e", "v": "#DIV/0!"}
    return {"t": "n", "v": got} if math.isfinite(got) else {"t": "e", "v": "#NUM!"}


def consolidate(blocks: list[Block], function: str, top: bool, left: bool) -> Result:
    """Con `top` o `left`, las columnas o filas se juntan por su rótulo (sin distinguir mayúsculas, en el orden en que
    aparecen); si no, por su posición. Las filas y columnas sin rótulo no entran."""
    col_pos: dict[Any, int] = {}
    row_pos: dict[Any, int] = {}
    names: dict[tuple[int, int], str] = {}
    found: dict[tuple[int, int], list[dict[str, Any]]] = {}
    top_off, left_off = int(top), int(left)
    for b in blocks:
        cols: dict[int, int] = {}
        for c in range(left_off, b.cols):
            label = b.labels.get((0, c), "").strip() if top else ""
            if top and not label:
                continue
            i = col_pos.setdefault(label.casefold() if top else c, len(col_pos) + left_off if top else c)
            cols[c] = i
            if top:
                names.setdefault((0, i), label)
        rows: dict[int, int] = {}
        for r in range(top_off, b.rows):
            label = b.labels.get((r, 0), "").strip() if left else ""
            if left and not label:
                continue
            i = row_pos.setdefault(label.casefold() if left else r, len(row_pos) + top_off if left else r)
            rows[r] = i
            if left:
                names.setdefault((i, 0), label)
        for (r, c), value in b.values.items():
            if r in rows and c in cols:
                found.setdefault((rows[r], cols[c]), []).append(value)
    cells: dict[tuple[int, int], dict[str, Any]] = {at: {"t": "s", "v": x} for at, x in names.items()}
    for at, items in found.items():
        value_out = _one(function, items)
        if value_out is not None:
            cells[at] = value_out
    height = max((r for r, _ in cells), default=-1) + 1
    width = max((c for _, c in cells), default=-1) + 1
    return Result(height, width, cells)
