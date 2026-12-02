"""La hoja como tabla con tipos: la base para exportar a JSON, SQL y HTML.

Cada celda conserva lo que guarda REQUIEM (entrada, valor y formato). `typed` da el valor con su tipo real: un número
con formato de fecha es una fecha (como la ve la persona), un error es su código (`#DIV/0!`) y una celda vacía, None.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any

from app.sheets.calc import numfmt
from app.sheets.refs import col_letters
from app.sheets.values import serial_to_datetime

CellData = tuple[str | None, dict[str, Any] | None, dict[str, Any] | None]  # entrada, valor, formato


@dataclass
class SheetTable:
    """Celdas de A1 a la última con contenido (`rows` × `cols`)."""

    name: str
    rows: int
    cols: int
    cells: dict[tuple[int, int], CellData] = field(default_factory=dict)

    def value(self, r: int, c: int) -> Any:
        _raw, value, style = self.cells.get((r, c), (None, None, None))
        return typed(value, (style or {}).get("nf"))

    def empty_row(self, r: int) -> bool:
        return all(self.value(r, c) is None for c in range(self.cols))


@dataclass(frozen=True)
class CellError:
    """Un error de Excel como valor (para distinguirlo de un texto igual)."""

    code: str

    def __str__(self) -> str:
        return self.code


def typed(value: dict[str, Any] | None, nf: str | None) -> Any:
    if value is None:
        return None
    t, v = value.get("t"), value.get("v")
    if t == "b":
        return bool(v)
    if t == "e":
        return CellError(str(v))
    if t == "s":
        text = str(v if v is not None else "")
        return text if text != "" else None
    n = float(v or 0)
    kind = numfmt.date_kind(nf)
    if kind in ("date", "datetime") and math.isfinite(n) and 1 <= n < 2958466:  # 01/01/1900 a 31/12/9999
        moment = serial_to_datetime(n)
        return moment.date() if kind == "date" else moment  # lo que se ve: solo la fecha, o fecha y hora
    if kind == "time" and math.isfinite(n) and 0 <= n < 1:
        return serial_to_datetime(n).time()
    # Horas acumuladas ([h]:mm de más de un día) y números: el número tal cual.
    return int(n) if n.is_integer() and abs(n) < 2**53 else n


def header(table: SheetTable) -> tuple[list[str], int]:
    """Nombres de columna y primera fila de datos. Si la primera fila es solo texto (encabezados), se usa; si no, las
    letras de las columnas. Encabezados repetidos o vacíos se completan para que cada columna tenga uno único."""
    first = [table.value(0, c) for c in range(table.cols)]
    texts = [x for x in first if x is not None]
    use = table.rows > 1 and bool(texts) and all(isinstance(x, str) for x in texts)
    names: list[str] = []
    seen: set[str] = set()
    for c in range(table.cols):
        base = str(first[c]).strip() if use and first[c] is not None and str(first[c]).strip() else col_letters(c)
        name, n = base, 1
        while name.casefold() in seen:
            n += 1
            name = f"{base} ({n})"
        seen.add(name.casefold())
        names.append(name)
    return names, (1 if use else 0)


def iso(value: date | datetime | time) -> str:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, time):
        return value.isoformat(timespec="seconds")
    return value.isoformat()
