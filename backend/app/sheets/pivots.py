"""Tablas dinámicas (Insertar → Tabla dinámica), como las de Excel: el modelo que se guarda con la hoja destino.

Una tabla dinámica resume un rango de origen (o una tabla) con títulos en la primera fila: cada columna es un campo.
Los campos van a cuatro áreas, como en la lista de campos de Excel: filtros, columnas, filas y valores. Cada campo de
valores resume otro campo con una función (suma, cuenta, promedio, máximo, mínimo, producto, contar números,
desviación estándar y varianza) y se puede mostrar como porcentaje del total general, de la columna, de la fila o del
total principal, como total acumulado (en número o en porcentaje) o como clasificación. Cada campo de filas o
columnas tiene sus elementos ocultos (el filtro de su botón), su orden (por etiqueta o por un valor), sus subtotales,
sus elementos contraídos y, si es de fechas o de números, su agrupación (años, trimestres, meses y días; o intervalos).

El resultado se escribe en las celdas de la hoja destino (valores, no fórmulas), como en Excel, en uno de los tres
diseños (compacto, esquema y tabular), con totales generales y uno de sus estilos. No cambia solo cuando cambian los
datos: se vuelve a calcular al «Actualizar» (o al cambiar su diseño). Mientras exista, sus celdas no se pueden escribir
a mano (sí darles formato), como en Excel. El cálculo está en `pivot_engine.py`; el rango de origen se guarda como
fórmula con la hoja (`='Ventas'!$A$1:$D$200`) y sigue a la hoja como los rangos de los gráficos.

Se guarda en `workbook_sheets.pivots` (la hoja donde está la tabla dinámica) y se mueve con sus celdas.
"""

import re
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.sheets.charts import ChartRefError, parse_ref
from app.sheets.drawings import ID
from app.sheets.ranged import shift_span
from app.sheets.refs import MAX_COLS, MAX_ROWS

MAX_PIVOTS = 50  # por hoja
MAX_AREA = 64  # campos por área
MAX_ITEMS_LIST = 10_000  # elementos ocultos o contraídos por campo (la lista de Excel también se corta en 10 000)
VALUES = "#values"  # el campo «Σ Valores» (dónde van los nombres de los campos de valores si hay más de uno)
FUNCS = ("sum", "count", "average", "max", "min", "product", "countNums", "stdDev", "stdDevp", "var", "varp")
SHOW = (
    "normal", "pct_grand", "pct_col", "pct_row", "pct_parent_row", "pct_parent_col", "running", "pct_running",
    "rank_asc", "rank_desc",
)  # fmt: skip
DATE_LEVELS = ("years", "quarters", "months", "days")
FORMS = ("compact", "outline", "tabular")
STYLES = ("PivotStyleLight16", "PivotStyleMedium9", "none")
DEFAULT_STYLE = "PivotStyleLight16"  # el de Excel al crear una tabla dinámica
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class PivotError(ValueError):
    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.extra = extra


class ValueField(BaseModel):
    """Un campo del área Valores (Configuración de campo de valor)."""

    model_config = ConfigDict(extra="forbid")
    field: str = Field(min_length=1, max_length=255)
    fn: Literal[FUNCS] = "sum"  # type: ignore[valid-type]
    show: Literal[SHOW] = "normal"  # type: ignore[valid-type]  # «Mostrar valores como»
    base: str | None = Field(default=None, max_length=300)  # campo base (acumulado y clasificación)
    name: str = Field(default="", max_length=255)  # nombre personalizado («Suma de Ventas» si está vacío)
    fmt: str | None = Field(default=None, max_length=64)  # formato de número (None = el de la columna de origen)

    @field_validator("name")
    @classmethod
    def _printable(cls, v: str) -> str:
        return _CONTROL.sub("", v).strip()


class Grouping(BaseModel):
    """Agrupar: fechas por años, trimestres, meses o días (uno o varios niveles), o números en intervalos."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["date", "number"]
    by: list[Literal[DATE_LEVELS]] = Field(default_factory=lambda: ["months"], max_length=4)  # type: ignore[valid-type]
    start: float | None = None  # números: desde, hasta y cada cuánto (None = el mínimo y el máximo de los datos)
    end: float | None = None
    step: float = Field(default=10, gt=0, le=1e12)

    @model_validator(mode="after")
    def _order(self) -> "Grouping":
        if self.kind == "date":
            if not self.by:
                raise ValueError("Elige al menos un nivel para agrupar las fechas.")
            self.by = [x for x in DATE_LEVELS if x in self.by]  # del más general al más detallado, sin repetir
        if self.start is not None and self.end is not None and self.start >= self.end:
            raise ValueError("El inicio del agrupamiento debe ser menor que el final.")
        return self


class FieldOptions(BaseModel):
    """Lo propio de un campo de filas, columnas o filtros (Configuración de campo y su botón de filtro). Las claves de
    elementos son las de `pivot_engine.item` (p. ej. «s:norte», «n:12», «m3»)."""

    model_config = ConfigDict(extra="forbid")
    hidden: list[str] = Field(default_factory=list, max_length=MAX_ITEMS_LIST)  # elementos que no se muestran
    collapsed: list[str] = Field(default_factory=list, max_length=MAX_ITEMS_LIST)  # «Contraer» (sin su detalle)
    sort: Literal["asc", "desc"] = "asc"
    sort_by: int | None = Field(default=None, ge=0)  # ordenar por el campo de valores n.º (None = por la etiqueta)
    subtotals: bool = True
    group: Grouping | None = None


class Pivot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=ID)
    name: str = Field(min_length=1, max_length=255)  # «TablaDinámica1»
    source: str = Field(min_length=2, max_length=600)  # ='Ventas'!$A$1:$D$200 (o =Tabla1, una tabla del libro)
    r: int = Field(ge=0, lt=MAX_ROWS)  # celda de arriba a la izquierda (con los filtros, si los hay)
    c: int = Field(ge=0, lt=MAX_COLS)
    rows: list[str] = Field(default_factory=list, max_length=MAX_AREA)
    cols: list[str] = Field(default_factory=list, max_length=MAX_AREA)
    values: list[ValueField] = Field(default_factory=list, max_length=MAX_AREA)
    filters: list[str] = Field(default_factory=list, max_length=MAX_AREA)
    fields: dict[str, FieldOptions] = Field(default_factory=dict, max_length=1_000)
    form: Literal[FORMS] = "compact"  # type: ignore[valid-type]
    grand_rows: bool = True  # fila de total general (abajo)
    grand_cols: bool = True  # columna de total general (a la derecha)
    subtotals_top: bool = True  # subtotales arriba de cada grupo (compacto y esquema; el tabular los pone abajo)
    headers: bool = True  # «Encabezados de campo» («Etiquetas de fila», «Etiquetas de columna»)
    empty: str = Field(default="", max_length=255)  # «Para celdas vacías, mostrar»
    style: Literal[STYLES] = DEFAULT_STYLE  # type: ignore[valid-type]
    autofit: bool = True  # «Autoajustar anchos de columnas al actualizar»
    # Lo que dejó el último cálculo (lo escribe el servidor): el rango que ocupa, los títulos del origen, si cada campo
    # es de números o de fechas, y dónde van los botones (contraer y expandir, filtros de las áreas).
    range: list[int] | None = Field(default=None, min_length=4, max_length=4)
    heads: list[str] = Field(default_factory=list, max_length=MAX_COLS)
    kinds: list[str] = Field(default_factory=list, max_length=MAX_COLS)  # «n» números, «d» fechas, «t» texto o mixto
    marks: list[list[Any]] = Field(default_factory=list, max_length=20_000)
    chart: dict[str, Any] = Field(default_factory=dict)  # lo que dibuja un gráfico dinámico (ver `chart_layout`)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        v = _CONTROL.sub("", v).strip()
        if not v:
            raise ValueError("La tabla dinámica necesita un nombre.")
        return v

    @field_validator("source")
    @classmethod
    def _clean_source(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith("="):
            v = "=" + v
        if re.fullmatch(r"=[A-Za-z_\\][\w.\\]*", v):  # el nombre de una tabla
            return v
        try:
            ref = parse_ref(v)
        except ChartRefError as e:
            raise ValueError("El origen debe ser un rango con su hoja (=Ventas!$A$1:$D$200) o una tabla.") from e
        if ref is None:
            return "=#REF!"
        from app.sheets.calc.lexer import ref_text

        return "=" + ref_text(ref)

    @model_validator(mode="after")
    def _areas(self) -> "Pivot":
        placed = [f for f in [*self.rows, *self.cols, *self.filters] if f != VALUES]
        if len({f.casefold() for f in placed}) != len(placed):
            raise ValueError("Un campo solo puede estar en una de las áreas Filtros, Columnas y Filas.")
        if VALUES in self.filters or (VALUES in self.rows and VALUES in self.cols):
            raise ValueError("«Σ Valores» va en Filas o en Columnas.")
        if self.rows.count(VALUES) > 1 or self.cols.count(VALUES) > 1:
            raise ValueError("«Σ Valores» va una sola vez.")
        # Con dos o más campos de valores, «Σ Valores» va en alguna área (en Columnas, como Excel, si no se dijo).
        if len(self.values) >= 2 and VALUES not in self.rows and VALUES not in self.cols:
            self.cols = [*self.cols, VALUES]
        if len(self.values) < 2:
            self.rows = [f for f in self.rows if f != VALUES]
            self.cols = [f for f in self.cols if f != VALUES]
        return self


def validate(raw: Any) -> dict[str, Any]:
    return Pivot.model_validate(raw).model_dump()


def load(raw: Any) -> list[dict[str, Any]]:
    """Las tablas dinámicas guardadas; las que ya no son válidas se descartan."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw or []:
        try:
            p = validate(item)
        except ValueError:
            continue
        if p["id"] not in seen:
            seen.add(p["id"])
            out.append(p)
    return out[:MAX_PIVOTS]


def dump(pivots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(p) for p in pivots]


def rect(p: dict[str, Any]) -> tuple[int, int, int, int] | None:
    if not p.get("range"):
        return None
    r0, c0, r1, c1 = p["range"]
    return r0, c0, r1, c1


def at(pivots: list[dict[str, Any]], r: int, c: int) -> dict[str, Any] | None:
    """La tabla dinámica que ocupa la celda (r, c), si hay una."""
    for p in pivots:
        box = rect(p)
        if box and box[0] <= r <= box[2] and box[1] <= c <= box[3]:
            return p
    return None


def shift(
    raw: Any, axis: str, at_: int, count: int, insert: bool, band: tuple[int, int] | None = None
) -> list[dict[str, Any]]:
    """Insertar o eliminar filas o columnas: la tabla dinámica se mueve con sus celdas (las operaciones que la
    cortarían se rechazan antes, ver `cut`)."""
    out = []
    for p in load(raw):
        box = rect(p)
        if box is None:
            out.append(p)
            continue
        r0, c0, r1, c1 = box
        lo, hi = (c0, c1) if axis == "row" else (r0, r1)
        if band is not None and (hi < band[0] or lo > band[1]):
            out.append(p)
            continue
        a, b = (r0, r1) if axis == "row" else (c0, c1)
        moved = shift_span(a, b, at_, count, insert)
        if moved is None:
            continue  # se eliminaron todas sus filas (o columnas): se va con ellas, como en Excel
        if axis == "row":
            p = {**p, "r": p["r"] + moved[0] - a, "range": [moved[0], c0, moved[1], c1]}
        else:
            p = {**p, "c": p["c"] + moved[0] - a, "range": [r0, moved[0], r1, moved[1]]}
        out.append(p)
    return out


def cut(
    raw: Any, axis: str, at_: int, count: int, insert: bool, band: tuple[int, int] | None = None
) -> dict[str, Any] | None:
    """La tabla dinámica que quedaría cortada, o None: filas (o columnas) insertadas en medio de ella, eliminadas solo
    en parte, o celdas desplazadas que la mueven solo en parte de su ancho. Excel tampoco lo permite."""
    end = at_ + count - 1
    for p in load(raw):
        box = rect(p)
        if box is None:
            continue
        r0, c0, r1, c1 = box
        a, b = (r0, r1) if axis == "row" else (c0, c1)
        lo, hi = (c0, c1) if axis == "row" else (r0, r1)
        if b < at_:
            continue  # está antes del cambio: no se mueve
        if band is not None:
            if hi < band[0] or lo > band[1]:
                continue  # fuera de las celdas que se desplazan
            if not (band[0] <= lo and hi <= band[1]):
                return p
        if insert and a < at_ <= b:
            return p
        if not insert and a <= end and not (at_ <= a and b <= end):
            return p
    return None


def rewrite(pivots: list[dict[str, Any]], fn: Callable[[str], str]) -> list[dict[str, Any]] | None:
    """Aplica `fn` al rango de origen de cada tabla dinámica (None si ninguno cambió)."""
    out, changed = [], False
    for p in pivots:
        src = fn(p["source"]) if p["source"].startswith("=") and "!" in p["source"] else p["source"]
        changed = changed or src != p["source"]
        out.append({**p, "source": src})
    return out if changed else None


def next_name(taken: set[str], spanish: bool) -> str:
    base = "TablaDinámica" if spanish else "PivotTable"
    n = 1
    while f"{base}{n}".casefold() in taken:
        n += 1
    return f"{base}{n}"
