"""Vistas personalizadas (Vista → Vistas personalizadas), como Excel: cómo se ve el libro, guardado con un nombre.

Una vista guarda la hoja activa, el zoom y lo que se muestra (cuadrícula, títulos, fórmulas) y, de cada hoja, la celda
activa, lo elegido, la primera celda que se ve y las filas o columnas inmovilizadas. Si se pide (las dos casillas de
Excel), también las filas y columnas ocultas con el filtro de la hoja, y la configuración de impresión. Al mostrarla,
todo vuelve a como estaba; el filtro se vuelve a aplicar a los datos de ahora.

Las vistas son del libro (`workbooks.views`) y las ve todo el que lo abre. Guardan posiciones: si después se insertan
filas o columnas, la vista se aplica en las mismas posiciones (se recorta a lo que mide la hoja).
"""

from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

MAX_VIEWS = 50
NAME_MAX = 60


def _pair(v: list[int]) -> list[int]:
    if len(v) != 2 or any(x < 0 for x in v):
        raise ValueError("Se esperaban [fila, columna].")
    return v


def _quad(v: list[int]) -> list[int]:
    if len(v) != 4 or any(x < 0 for x in v):
        raise ValueError("Se esperaba un rango [fila, columna, fila, columna].")
    r0, c0, r1, c1 = v
    return [min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1)]


class SheetView(BaseModel):
    """Una hoja dentro de la vista. `None` en lo opcional: la vista no lo incluye."""

    sheet: str = Field(min_length=1, max_length=64)
    active: list[int] = Field(default_factory=lambda: [0, 0])
    sel: list[int] = Field(default_factory=lambda: [0, 0, 0, 0])
    top: list[int] = Field(default_factory=lambda: [0, 0])
    frozen: list[int] = Field(default_factory=lambda: [0, 0])
    hidden_rows: list[list[int]] | None = None
    hidden_cols: list[list[int]] | None = None
    auto_filter: dict[str, Any] | None = None  # {} = la hoja no tenía filtro
    page_setup: dict[str, Any] | None = None

    _p = field_validator("active", "top", "frozen")(_pair)
    _q = field_validator("sel")(_quad)


class View(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX)
    sheet: str = Field(min_length=1, max_length=64)  # la hoja activa
    zoom: float = Field(default=1, ge=0.1, le=4)
    gridlines: bool = True
    headings: bool = True
    formulas: bool = False
    print: bool = True  # «Configuración de impresión»
    hidden: bool = True  # «Configuración de filas ocultas, columnas y filtros»
    sheets: list[SheetView] = Field(default_factory=list, max_length=500)


def load(raw: Any) -> list[View]:
    """Las vistas guardadas (las que no se pueden leer se omiten), sin nombres repetidos."""
    out: list[View] = []
    seen: set[str] = set()
    for item in raw or []:
        try:
            view = View.model_validate(item)
        except ValidationError:
            continue
        key = view.name.strip().casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(view)
    return out[:MAX_VIEWS]


def dump(items: list[View]) -> list[dict[str, Any]]:
    return [v.model_dump() for v in items]


def find(items: list[View], name: str) -> int | None:
    """Dónde está la vista con ese nombre (sin distinguir mayúsculas, como Excel)."""
    key = name.strip().casefold()
    return next((i for i, v in enumerate(items) if v.name.strip().casefold() == key), None)


def clip_spans(spans: list[list[int]] | None, total: int) -> list[list[int]]:
    """Tramos [desde, hasta] dentro de una hoja de `total` filas (o columnas)."""
    out: list[list[int]] = []
    for item in spans or []:
        if len(item) != 2:
            continue
        a, b = sorted(int(x) for x in item)
        if a < 0 or a >= total:
            continue
        out.append([a, min(b, total - 1)])
    return out
