"""Recortar espacios y Limpieza automática: arreglos seguros de texto y el conteo de lo que se puede arreglar.

Solo se tocan textos escritos: nunca fórmulas, números, fechas, lógicos ni errores.
"""

import re
from collections.abc import Iterable
from typing import Literal

from app.sheets import values

Fix = Literal["trim", "nonprinting", "numbers"]
FIXES: tuple[Fix, ...] = ("trim", "nonprinting", "numbers")

SPACES = re.compile("[ \u00a0]+")
BREAKS = re.compile("[\t\r\n]+")
INVISIBLE = re.compile("[\x00-\x1f\x7f\u200b-\u200d\u2060\ufeff]")
# Códigos que parecen números y dejarían de servir como número: «00123» (código postal) o más de 15 cifras (tarjeta).
CODE = re.compile(r"^[-+]?0\d|\d{16,}")


def trim(text: str) -> str:
    """Como ESPACIOS de Excel (y también el espacio de no separación de las páginas web)."""
    return SPACES.sub(" ", text).strip(" ")


def strip_nonprinting(text: str) -> str:
    """Quita caracteres invisibles; un salto de línea o un tabulador pasa a ser un espacio para no juntar palabras."""
    return INVISIBLE.sub("", BREAKS.sub(" ", text))


def fixed_input(raw: str | None, fixes: Iterable[str], *, decimal: str = ".", dmy: bool = True) -> str | None:
    """Lo que habría que escribir en la celda para dejarla limpia, o None si no hay nada que arreglar."""
    if not raw or values.is_formula(raw):
        return None
    old = values.parse_input(raw, decimal=decimal, dmy=dmy).value
    if old is None or old["t"] != "s":
        return None
    text = str(old["v"])
    new = text
    if "nonprinting" in fixes:
        new = strip_nonprinting(new)
    if "trim" in fixes:
        new = trim(new)
    if "numbers" in fixes:
        plain = new.strip()
        got = values.parse_input(plain, decimal=decimal, dmy=dmy).value
        if got is not None and got["t"] == "n" and not CODE.search(plain):
            return plain
    if new == text:
        return None
    if not new:
        return ""
    # Lo limpio sigue siendo texto: «'  00123» no se vuelve el número 123 por quitarle espacios.
    return f"'{new}" if raw.startswith("'") else values.value_to_input({"t": "s", "v": new}, decimal=decimal, dmy=dmy)


def survey(cells: Iterable[tuple[int, int, str | None, str]], *, decimal: str, dmy: bool) -> dict[str, int]:
    """Cuántas celdas necesitan cada arreglo y cuántas filas repiten otra completa. Cada celda es (fila, columna,
    lo escrito, lo que se ve)."""
    counts: dict[str, int] = dict.fromkeys(FIXES, 0)
    rows: dict[int, list[tuple[int, str]]] = {}
    for r, c, raw, shown in cells:
        for fix in FIXES:
            if fixed_input(raw, (fix,), decimal=decimal, dmy=dmy) is not None:
                counts[fix] += 1
        if shown:
            rows.setdefault(r, []).append((c, shown.casefold()))
    unique: set[tuple[tuple[int, str], ...]] = {tuple(sorted(x)) for x in rows.values()}
    return {**counts, "duplicates": len(rows) - len(unique)}
