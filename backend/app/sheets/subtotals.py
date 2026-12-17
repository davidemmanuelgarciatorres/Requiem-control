"""Datos → Subtotal, como Excel: en cada cambio de una columna agrega una fila con `SUBTOTAL` para las columnas
elegidas, un total general y el esquema (detalle en el nivel 2, subtotales en el 1, total general en el 0).

Aquí está lo que no toca la base de datos: las funciones y sus etiquetas, reconocer filas de subtotales, partir la
lista en grupos y los niveles del esquema. La operación (`subtotals` en `app/sheets/ops.py`) inserta las filas con el
mismo motor que «Insertar filas», así las fórmulas, tablas, formatos y nombres de la hoja las siguen.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.sheets import outline as ol

MAX_GROUPS = 1_000

# Código de SUBTOTAL → etiqueta de cada grupo y del total general (español, inglés), como las escribe Excel.
FUNCTIONS: dict[int, tuple[str, str, str, str]] = {
    9: ("Total {v}", "Total general", "{v} Total", "Grand Total"),
    3: ("Cuenta {v}", "Cuenta general", "{v} Count", "Grand Count"),
    1: ("Promedio {v}", "Promedio general", "{v} Average", "Grand Average"),
    4: ("Máx. {v}", "Máx. general", "{v} Max", "Grand Max"),
    5: ("Mín. {v}", "Mín. general", "{v} Min", "Grand Min"),
    6: ("Producto {v}", "Producto general", "{v} Product", "Grand Product"),
    2: ("Cuenta {v}", "Cuenta general", "{v} Count", "Grand Count"),
    7: ("Desvest {v}", "Desvest general", "{v} StdDev", "Grand StdDev"),
    8: ("Desvestp {v}", "Desvestp general", "{v} StdDevp", "Grand StdDevp"),
    10: ("Var {v}", "Var general", "{v} Var", "Grand Var"),
    11: ("Varp {v}", "Varp general", "{v} Varp", "Grand Varp"),
}

_SUBTOTAL = re.compile(r"^=\s*(?:SUBTOTAL|SUBTOTALES)\s*\(", re.IGNORECASE)


def is_subtotal(raw: str | None) -> bool:
    """Si la celda tiene una fórmula SUBTOTAL: así reconoce Excel las filas de subtotales al reemplazarlas o
    quitarlas."""
    return bool(raw) and bool(_SUBTOTAL.match(raw or ""))


def label(fn: int, value_text: str, spanish: bool) -> str:
    es, _, en, _ = FUNCTIONS[fn]
    return (es if spanish else en).replace("{v}", value_text).strip()


def grand_label(fn: int, spanish: bool) -> str:
    _, es, _, en = FUNCTIONS[fn]
    return es if spanish else en


def key(value: dict[str, Any] | None) -> tuple[str, Any] | None:
    """Lo que se compara para saber si cambió el grupo: el valor (el texto sin distinguir mayúsculas, como Excel)."""
    if value is None or value.get("v") in (None, ""):
        return None
    t, v = value.get("t"), value.get("v")
    return ("s", str(v).casefold()) if t == "s" else (str(t), v)


@dataclass
class Group:
    a: int  # primera y última fila de datos
    b: int
    value: dict[str, Any] | None  # el valor de la columna (el de su primera fila)


def split(rows: Iterable[int], values: dict[int, dict[str, Any] | None]) -> list[Group]:
    """Tramos seguidos de filas con el mismo valor en la columna elegida."""
    out: list[Group] = []
    prev: Any = object()
    last = -2
    for r in rows:
        k = key(values.get(r))
        if out and r == last + 1 and k == prev:
            out[-1].b = r
        else:
            out.append(Group(r, r, values.get(r)))
        prev, last = k, r
    return out


def segments(first: int, last: int, subtotal_rows: set[int]) -> list[tuple[int, int]]:
    """Las filas de datos entre filas de subtotales (para agregar subtotales dentro de los que ya hay)."""
    out: list[tuple[int, int]] = []
    start = None
    for r in range(first, last + 1):
        if r in subtotal_rows:
            if start is not None:
                out.append((start, r - 1))
            start = None
        elif start is None:
            start = r
    if start is not None:
        out.append((start, last))
    return out


def layout(
    first: int, last: int, groups: list[Group], below: bool, levels: dict[int, int] | None
) -> tuple[list[int], list[int]]:
    """Los niveles del esquema de las filas de la lista tal como quedan (con las filas nuevas) y dónde va el resumen
    de cada grupo. Sin `levels` (subtotales nuevos): detalle 2, subtotales 1, total general 0. Con `levels` (dentro de
    subtotales que ya había): el detalle baja un nivel y los subtotales nuevos quedan en el nivel que tenía."""
    starts = {g.a: g for g in groups}
    ends = {g.b: g for g in groups}
    out: list[int] = []
    summaries: list[int] = []
    rows = range(first, last + 1)
    in_group = {r for g in groups for r in range(g.a, g.b + 1)}
    for r in rows:
        g = starts.get(r)
        base = (levels or {}).get(r, 0)
        if g is not None and not below:
            summaries.append(first + len(out))
            out.append(1 if levels is None else base)
        if r in in_group:
            out.append(2 if levels is None else base + 1)
        else:
            out.append(0 if levels is None else base)
        if r in ends and below:
            summaries.append(first + len(out))
            out.append(1 if levels is None else base)
    return out, summaries


def with_levels(spans: list[ol.Span], start: int, levels: list[int]) -> list[ol.Span]:
    """Los tramos del esquema con los niveles de [start, start + len(levels) - 1] reemplazados."""
    end = start + len(levels) - 1
    kept: list[ol.Span] = []
    for a, b, n in spans:
        if b < start or a > end:
            kept.append((a, b, n))
            continue
        if a < start:
            kept.append((a, start - 1, n))
        if b > end:
            kept.append((end + 1, b, n))
    for i, n in enumerate(levels):
        if n > ol.MAX_LEVEL:
            too_deep = f"No se pueden anidar más de {ol.MAX_LEVEL} niveles de grupos."
            raise ol.OutlineError("sheet.outline_depth", too_deep)
        if n > 0:
            kept.append((start + i, start + i, n))
    return ol.normalize(kept)
