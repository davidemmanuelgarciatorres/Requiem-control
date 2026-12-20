"""Gráficos de una hoja (Insertar → Gráfico): el modelo que se guarda con los objetos de dibujo.

Un gráfico es un objeto de dibujo más (`kind: "chart"`, ver `drawings.py`): se ancla a una celda, se mueve, se ordena y
se elimina como los demás. Lo propio del gráfico es su tipo y sus series. Cada serie guarda sus rangos como Excel, con
la hoja escrita (`='Ventas 2026'!$B$2:$B$13`), así que se ajustan como las fórmulas cuando se insertan o eliminan filas
y columnas, se cambia el nombre de una hoja o se mueve un bloque (`rewrite`). Los valores no se guardan: se leen de las
celdas cada vez (`chart_data.py`), así el gráfico siempre muestra lo que dice la hoja.

Los tipos son los de Excel: columnas, barras, líneas, áreas, circular, anillo, dispersión, burbujas, radial,
histograma, Pareto, cascada y embudo. Un gráfico combinado es uno de columnas, líneas o áreas con series de otro de esos
tipos (y, si se quiere, en el eje secundario), como el «Cuadro combinado» de Excel.
"""

import re
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.sheets.calc.lexer import Ref, quote_sheet, ref_text, tokenize

CHART_TYPES = (
    "column", "bar", "line", "area", "pie", "doughnut", "scatter", "bubble", "radar", "histogram", "pareto",
    "waterfall", "funnel",
)  # fmt: skip
COMBO_TYPES = ("column", "line", "area")  # los que se pueden combinar en un mismo gráfico
GROUPINGS = ("clustered", "stacked", "percent")
LEGENDS = ("none", "right", "left", "top", "bottom")
TRENDS = ("linear", "exp", "log", "poly", "power", "movavg")
# Estilos de color de Excel (Diseño de gráfico → Cambiar colores): las paletas «Multicolor» y «Monocromático».
PALETTES = ("colorful1", "colorful2", "colorful3", "colorful4", "mono1", "mono2", "mono3", "mono4", "mono5", "mono6")
# Un gráfico dinámico solo puede ser de estos tipos, como en Excel (no dispersión, burbujas, histograma, Pareto, cascada
# ni embudo).
PIVOT_TYPES = ("column", "bar", "line", "area", "pie", "doughnut", "radar")
PIVOT_ID = r"^[A-Za-z0-9_-]{1,40}$"
MAX_SERIES = 255  # como Excel
MAX_POINTS = 4000  # por serie (lo que se dibuja; Excel permite más, pero más puntos no se distinguen)
COLOR = r"^#[0-9A-Fa-f]{6}$"

_ONE_D = "La serie debe ser una sola fila o una sola columna."


class ChartRefError(ValueError):
    pass


def parse_ref(text: str) -> Ref | None:
    """La referencia de un rango de serie (`='Hoja 1'!$B$2:$B$9`), o None si quedó en #REF! (se eliminó)."""
    body = text[1:] if text.startswith("=") else text
    tokens = [t for t in tokenize(body.strip(), ".") if t.kind != "ws"]
    if len(tokens) == 1 and tokens[0].kind == "err" and tokens[0].text.upper() == "#REF!":
        return None
    if len(tokens) != 1 or tokens[0].kind != "ref" or tokens[0].ref is None:
        raise ChartRefError("El rango del gráfico debe ser una referencia, como =Hoja1!$B$2:$B$9.")
    ref = tokens[0].ref
    if not ref.sheet:
        raise ChartRefError("El rango del gráfico debe decir de qué hoja es, como =Hoja1!$B$2:$B$9.")
    return ref


def ref_formula(sheet: str, r0: int, c0: int, r1: int, c1: int) -> str:
    """`='Hoja 1'!$B$2:$B$9` (una celda sin «:»), como escribe Excel los rangos de un gráfico."""
    single = r0 == r1 and c0 == c1
    return "=" + ref_text(Ref(sheet, r0, c0, r1, c1, True, True, True, True, single=single))


def _clean_ref(v: str | None, *, one_d: bool = False, cell: bool = False) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if not v.startswith("="):
        v = "=" + v
    ref = parse_ref(v)
    if ref is None:
        return "=#REF!"
    if cell and ref.kind != "cell":
        raise ChartRefError("El nombre de la serie debe ser una sola celda.")
    rows = None if ref.r0 is None or ref.r1 is None else ref.r1 - ref.r0 + 1
    cols = None if ref.c0 is None or ref.c1 is None else ref.c1 - ref.c0 + 1
    if one_d and rows != 1 and cols != 1:
        raise ChartRefError(_ONE_D)
    return "=" + ref_text(ref)


class Trend(BaseModel):
    """Línea de tendencia de una serie (Agregar elemento de gráfico → Línea de tendencia)."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal[TRENDS] = "linear"  # type: ignore[valid-type]
    order: int = Field(default=2, ge=2, le=6)  # polinómica
    period: int = Field(default=2, ge=2, le=255)  # media móvil
    forward: float = Field(default=0, ge=0, le=1_000_000)  # pronóstico hacia adelante (en unidades del eje X)
    backward: float = Field(default=0, ge=0, le=1_000_000)
    eq: bool = False  # mostrar la ecuación
    r2: bool = False  # mostrar el R cuadrado
    name: str = Field(default="", max_length=255)
    color: str | None = Field(default=None, pattern=COLOR)


class Series(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="", max_length=255)  # nombre escrito (si no viene de una celda)
    name_ref: str | None = None  # la celda con el nombre
    values: str  # valores (Y)
    cats: str | None = None  # categorías (o los valores X en dispersión y burbujas)
    sizes: str | None = None  # tamaño de las burbujas
    type: Literal[COMBO_TYPES] | None = None  # type: ignore[valid-type]  # en un gráfico combinado
    axis2: bool = False  # eje secundario
    color: str | None = Field(default=None, pattern=COLOR)  # None = el de la paleta
    lw: float = Field(default=2.25, ge=0, le=20)  # grosor de la línea (puntos)
    marker: bool = False  # líneas y radial con marcadores
    smooth: bool = False  # línea suavizada
    labels: bool | None = None  # etiquetas de datos de esta serie (None = las del gráfico)
    trend: Trend | None = None
    hide: bool = False  # Filtros de gráfico: la serie sigue en el gráfico pero no se dibuja

    @field_validator("name")
    @classmethod
    def _printable(cls, v: str) -> str:
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v).strip()

    @field_validator("values", "cats", "sizes")
    @classmethod
    def _range(cls, v: str | None) -> str | None:
        return _clean_ref(v, one_d=True)

    @field_validator("name_ref")
    @classmethod
    def _cell(cls, v: str | None) -> str | None:
        return _clean_ref(v, cell=True)

    @model_validator(mode="after")
    def _has_values(self) -> "Series":
        if not self.values:
            raise ChartRefError("Cada serie necesita sus valores.")
        return self


class Axis(BaseModel):
    """Un eje (Dar formato al eje): mínimo, máximo y unidad mayor (None = automático), escala logarítmica, orden
    inverso, líneas de cuadrícula principales y título."""

    model_config = ConfigDict(extra="forbid")
    show: bool = True
    title: str = Field(default="", max_length=255)
    min: float | None = None
    max: float | None = None
    major: float | None = Field(default=None, gt=0)
    log: bool = False
    reverse: bool = False
    grid: bool = False
    fmt: str | None = Field(default=None, max_length=255)  # formato de los números (None = el de las celdas)

    @model_validator(mode="after")
    def _order(self) -> "Axis":
        if self.min is not None and self.max is not None and self.min >= self.max:
            raise ValueError("El mínimo del eje debe ser menor que el máximo.")
        if self.log and ((self.min is not None and self.min <= 0) or (self.max is not None and self.max <= 0)):
            raise ValueError("Una escala logarítmica solo tiene valores mayores que cero.")
        return self


def _value_axis() -> Axis:
    return Axis(grid=True)


class Bins(BaseModel):
    """Histograma: ancho o número de intervalos (None = automático, como Excel), desbordamiento y subdesbordamiento."""

    model_config = ConfigDict(extra="forbid")
    width: float | None = Field(default=None, gt=0)
    count: int | None = Field(default=None, ge=1, le=1000)
    over: float | None = None  # «Intervalo de desbordamiento»: los valores mayores van juntos
    under: float | None = None  # «Intervalo de subdesbordamiento»: los valores menores o iguales van juntos


class ChartFields(BaseModel):
    """Lo propio de un gráfico (el objeto de dibujo agrega ancla, tamaño, nombre y texto alternativo)."""

    chart: Literal[CHART_TYPES] = "column"  # type: ignore[valid-type]
    grouping: Literal[GROUPINGS] = "clustered"  # type: ignore[valid-type]  # columnas, barras, líneas y áreas
    series: list[Series] = Field(default_factory=list, max_length=MAX_SERIES)  # (vacía solo en un gráfico dinámico)
    title: str | None = Field(default="", max_length=255)  # None = sin título; "" = automático (la serie, si es una)
    legend: Literal[LEGENDS] = "bottom"  # type: ignore[valid-type]
    labels: bool = False  # etiquetas de datos (valor; en circular y anillo, el porcentaje)
    # (x e y son el desplazamiento del objeto en su celda: los ejes se llaman axis_*)
    axis_x: Axis = Field(default_factory=Axis)  # eje de categorías (o X en dispersión)
    axis_y: Axis = Field(default_factory=_value_axis)  # eje de valores
    axis_y2: Axis = Field(default_factory=Axis)  # eje secundario
    palette: Literal[PALETTES] = "colorful1"  # type: ignore[valid-type]
    fill: str | None = Field(default="#FFFFFF", pattern=COLOR)  # fondo del área del gráfico (None = sin relleno)
    plot_fill: str | None = Field(default=None, pattern=COLOR)  # fondo del área de trazado
    border: str | None = Field(default="#D9D9D9", pattern=COLOR)  # borde del gráfico (None = sin borde)
    text_color: str = Field(default="#595959", pattern=COLOR)
    gap: int = Field(default=219, ge=0, le=500)  # ancho del intervalo entre columnas (%)
    overlap: int = Field(default=0, ge=-100, le=100)  # superposición de series (%)
    hole: int = Field(default=75, ge=10, le=90)  # tamaño del agujero del anillo (%)
    bins: Bins = Field(default_factory=Bins)
    totals: list[int] = Field(default_factory=list, max_length=MAX_POINTS)  # cascada: puntos que son un total
    hidden_data: bool = False  # «Mostrar datos en filas y columnas ocultas»
    blanks: Literal["gap", "zero", "span"] = "gap"  # celdas vacías: espacio, cero o unir los puntos con una línea
    src: str | None = None  # el rango de datos con el que se armaron las series (Seleccionar datos)
    by: Literal["col", "row"] = "col"  # las series están en columnas o en filas
    # Gráfico dinámico: el identificador de su tabla dinámica. Sus series las arma el servidor con lo que muestra la
    # tabla dinámica (`pivot_charts.py`) y cambian con ella.
    pivot: str | None = Field(default=None, pattern=PIVOT_ID)

    @model_validator(mode="after")
    def _pivot_or_series(self) -> "ChartFields":
        if self.pivot is None and not self.series:
            raise ChartRefError("Cada gráfico necesita al menos una serie.")
        if self.pivot is not None and self.chart not in PIVOT_TYPES:
            raise ValueError("Un gráfico dinámico no puede ser de ese tipo.")
        return self

    @field_validator("src")
    @classmethod
    def _src(cls, v: str | None) -> str | None:
        return _clean_ref(v)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return None if v is None else re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v).strip()

    @field_validator("totals")
    @classmethod
    def _totals(cls, v: list[int]) -> list[int]:
        return sorted({i for i in v if 0 <= i < MAX_POINTS})


def normalize(obj: dict[str, Any]) -> dict[str, Any]:
    """Lo que no tiene sentido en un gráfico se quita: no se gira ni se voltea (Excel tampoco), las series de otro tipo
    solo existen en columnas, líneas y áreas. Circular, histograma, Pareto, cascada y embudo dibujan solo la primera
    serie, pero las demás se conservan (como Excel) para que volver a otro tipo no las pierda."""
    obj = {**obj, "rot": 0, "fh": False, "fv": False}
    kind = obj["chart"]
    series = [dict(s) for s in obj["series"]]
    if kind not in COMBO_TYPES:
        series = [{**s, "type": None, "axis2": False} for s in series]
    obj["series"] = series
    return obj


# ---- referencias que siguen a la hoja


def refs_of(obj: dict[str, Any]) -> list[str]:
    out = [s[k] for s in obj["series"] for k in ("values", "cats", "sizes", "name_ref") if s.get(k)]
    return [*out, *([obj["src"]] if obj.get("src") else [])]


def rewrite(objs: list[dict[str, Any]], fn: Callable[[str], str]) -> list[dict[str, Any]] | None:
    """Aplica `fn` a cada rango de cada gráfico. Devuelve los objetos cambiados (None si ninguno cambió)."""
    out, changed = [], False
    for o in objs:
        if o.get("kind") != "chart":
            out.append(o)
            continue
        series = []
        for s in o["series"]:
            new = {k: (fn(s[k]) if k in ("values", "cats", "sizes", "name_ref") and s.get(k) else s[k]) for k in s}
            changed = changed or new != s
            series.append(new)
        src = fn(o["src"]) if o.get("src") else o.get("src")
        changed = changed or src != o.get("src")
        out.append({**o, "series": series, "src": src})
    return out if changed else None


def retarget(objs: list[dict[str, Any]], old: str, new: str) -> list[dict[str, Any]]:
    """Al duplicar una hoja, los gráficos de la copia muestran los datos de la copia (como Excel)."""

    def fn(text: str) -> str:
        ref = parse_ref(text)
        if ref is None or ref.sheet is None or ref.sheet.casefold() != old.casefold():
            return text
        return "=" + quote_sheet(new) + "!" + ref_text(Ref(None, *_parts(ref)))

    return rewrite(objs, fn) or objs


def _parts(ref: Ref) -> tuple[Any, ...]:
    return (ref.r0, ref.c0, ref.r1, ref.c1, ref.ar0, ref.ac0, ref.ar1, ref.ac1, ref.single)
