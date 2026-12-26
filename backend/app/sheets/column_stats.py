"""Estadísticas de columna: cuántas celdas hay de cada tipo, los valores más frecuentes y el resumen de los números."""

import math
import statistics
from collections import Counter
from typing import Any

from app.sheets import display

TOP = 10
KINDS = {"n": "number", "s": "text", "b": "logical", "e": "error"}


def stats(rows: int, cells: list[tuple[dict[str, Any] | None, str | None]], settings: dict[str, Any]) -> dict[str, Any]:
    """`rows` = filas del rango; `cells` = (valor, formato de número) de las celdas, de arriba a abajo. Dos valores son
    el mismo si se ven igual (sin distinguir mayúsculas), como en Quitar duplicados."""
    kinds: Counter[str] = Counter()
    seen: Counter[str] = Counter()
    names: dict[str, str] = {}
    numbers: list[float] = []
    for value, nf in cells:
        shown = display.display(value, nf, settings)
        if value is None or (value.get("t") == "s" and not shown):
            continue
        kinds[KINDS[value["t"]]] += 1
        if value["t"] == "n":
            numbers.append(float(value["v"]))
        key = shown.casefold()
        names.setdefault(key, shown)
        seen[key] += 1
    filled = kinds.total()
    return {
        "rows": rows,
        "filled": filled,
        "empty": rows - filled,
        "unique": len(seen),
        "kinds": {k: kinds[k] for k in KINDS.values()},
        "numbers": {
            "sum": math.fsum(numbers),
            "average": math.fsum(numbers) / len(numbers),
            "median": statistics.median(numbers),
            "min": min(numbers),
            "max": max(numbers),
        }
        if numbers
        else None,
        # most_common respeta el orden de aparición en los empates
        "top": [{"value": names[k], "count": n} for k, n in seen.most_common(TOP)],
    }
