"""Tablas (Insertar → Tabla, Inicio → Dar formato como tabla), como las de Excel.

Una tabla es un rango con nombre de una hoja: la fila de encabezados (los nombres de sus columnas), las filas de datos
y, si se pide, la fila de totales. Tiene uno de los estilos de Excel (claros, medios y oscuros, o ninguno) con sus
opciones: filas y columnas con bandas, primera y última columna resaltadas y el botón de filtro de cada encabezado.

Reglas, las de Excel:
- el nombre es único en el libro (entre las tablas y los nombres definidos, sin distinguir mayúsculas), empieza con
  una letra o «_» y no puede parecer una celda;
- los nombres de las columnas son los textos de la fila de encabezados, siempre texto fijo: únicos en la tabla (sin
  distinguir mayúsculas) y nunca vacíos (un encabezado vacío se llama «Columna1», «Columna2»…, según su lugar; uno
  repetido lleva un número: «Ventas2»). Escribir en un encabezado cambia el nombre de su columna; una fórmula en un
  encabezado se convierte en su valor, como en Excel;
- una tabla no se encima con otra tabla, con el filtro de la hoja ni con celdas combinadas, y tiene al menos una fila
  de datos;
- con encabezados y botón de filtro, la tabla tiene su propio filtro (`autofilter`): un criterio por columna, los
  mismos que el filtro de la hoja (`app.sheets.filtering`), y las filas de datos que oculta. Sin encabezados o sin
  botón de filtro no hay filtro (y vuelven a verse sus filas), como en Excel.

Se guarda en `workbook_sheets.tables` y se mueve con sus celdas al insertar o eliminar filas, columnas o celdas.
"""

import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.errors import ApiError
from app.sheets import filtering
from app.sheets.ranged import shift_span
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect

MAX_TABLES = 200  # tablas por hoja
MAX_SHEET_COLUMNS = 5_000  # columnas de todas las tablas de una hoja (viajan con la hoja en cada respuesta)
MAX_NAME = 255
DEFAULT_STYLE = "TableStyleMedium2"  # el que Excel usa al crear una tabla
STYLES = frozenset(
    [f"TableStyleLight{i}" for i in range(1, 22)]
    + [f"TableStyleMedium{i}" for i in range(1, 29)]
    + [f"TableStyleDark{i}" for i in range(1, 12)]
)
TotalFn = Literal["sum", "average", "count", "countNums", "max", "min", "stdDev", "var", "custom"]
# Función de la fila de totales → número de SUBTOTALES (los de 101 en adelante no cuentan las filas ocultas).
SUBTOTAL_CODES: dict[str, int] = {
    "average": 101,
    "countNums": 102,
    "count": 103,
    "max": 104,
    "min": 105,
    "stdDev": 107,
    "sum": 109,
    "var": 110,
}
_CODE_FN = {v: k for k, v in SUBTOTAL_CODES.items()}


class Column(BaseModel):
    """Una columna: su nombre (el texto de su encabezado) y lo que muestra en la fila de totales (se recuerda aunque
    la fila de totales esté oculta, para volver a mostrarla igual)."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=MAX_NAME)
    total: TotalFn | None = None  # función de la fila de totales («custom»: una fórmula propia, en `formula`)
    label: str | None = Field(default=None, max_length=MAX_NAME)  # texto de la fila de totales (p. ej. «Total»)
    formula: str | None = Field(default=None, max_length=8_192)


class TableFilter(BaseModel):
    """El filtro de una tabla (los botones de sus encabezados): el criterio de cada columna (por su número de columna
    en la hoja, como el filtro de la hoja) y las filas de datos que oculta. Como en Excel, cambiar los datos no vuelve
    a filtrar: se recalcula al cambiar un criterio o al «Volver a aplicar»."""

    model_config = ConfigDict(extra="forbid")
    columns: dict[str, filtering.Criteria] = Field(default_factory=dict, max_length=MAX_COLS)
    hidden: list[list[int]] = Field(default_factory=list, max_length=filtering.MAX_SPANS)

    @property
    def empty(self) -> bool:
        return not self.columns and not self.hidden


class Table(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=MAX_NAME)
    range: list[int]  # [fila, columna, fila final, columna final]: toda la tabla (encabezados, datos y totales)
    header: bool = True
    totals: bool = False
    style: str | None = DEFAULT_STYLE  # None: sin estilo («Ninguno»)
    banded_rows: bool = True
    banded_cols: bool = False
    first_col: bool = False
    last_col: bool = False
    filter_button: bool = True
    columns: list[Column] = Field(min_length=1, max_length=MAX_COLS)
    autofilter: TableFilter = Field(default_factory=TableFilter)

    @field_validator("range")
    @classmethod
    def _range(cls, v: list[int]) -> list[int]:
        if len(v) != 4:
            raise ValueError("un rango son 4 números")
        r0, c0, r1, c1 = v
        if not (0 <= r0 <= r1 < MAX_ROWS and 0 <= c0 <= c1 < MAX_COLS):
            raise ValueError("rango inválido")
        return v

    @field_validator("style")
    @classmethod
    def _style(cls, v: str | None) -> str | None:
        if v is not None and v not in STYLES:
            raise ValueError("estilo de tabla desconocido")
        return v

    @model_validator(mode="after")
    def _shape(self) -> "Table":
        r0, c0, r1, c1 = self.range
        if len(self.columns) != c1 - c0 + 1:
            raise ValueError("una columna por cada columna del rango")
        if r1 - r0 + 1 - int(self.header) - int(self.totals) < 1:
            raise ValueError("la tabla necesita al menos una fila de datos")
        seen = {c.name.casefold() for c in self.columns}
        if len(seen) != len(self.columns):
            raise ValueError("nombres de columna repetidos")
        if not self.autofilter.empty:
            if not self.filters:
                raise ValueError("el filtro de una tabla necesita sus encabezados y el botón de filtro")
            data = self.data
            for k in self.autofilter.columns:
                if not k.isdigit() or not c0 <= int(k) <= c1:
                    raise ValueError("columna fuera de la tabla")
            for span in self.autofilter.hidden:
                if len(span) != 2 or not data.r0 <= span[0] <= span[1] <= data.r1:
                    raise ValueError("fila oculta fuera de los datos de la tabla")
        return self

    # ---- partes de la tabla

    @property
    def rect(self) -> Rect:
        return Rect(*self.range)

    @property
    def header_row(self) -> int | None:
        return self.range[0] if self.header else None

    @property
    def totals_row(self) -> int | None:
        return self.range[2] if self.totals else None

    @property
    def data(self) -> Rect:
        """Las filas de datos (sin encabezados ni totales)."""
        r0, c0, r1, c1 = self.range
        return Rect(r0 + int(self.header), c0, r1 - int(self.totals), c1)

    @property
    def filters(self) -> bool:
        """Si la tabla tiene los botones de filtro en sus encabezados (y con ellos, su filtro)."""
        return self.header and self.filter_button

    def filter_state(self) -> filtering.FilterState:
        """El filtro de la tabla como el de una hoja (la fila de encabezados y los datos, sin la de totales), para
        calcularlo con `app.sheets.filtering`."""
        r0, c0, _, c1 = self.range
        f = self.autofilter
        return filtering.FilterState(range=[r0, c0, self.data.r1, c1], columns=dict(f.columns), hidden=f.hidden)

    def unfiltered(self) -> "Table":
        """La tabla sin su filtro (vuelven a verse las filas que ocultaba)."""
        return self.model_copy(update={"autofilter": TableFilter()}) if not self.autofilter.empty else self


def _limit(code: str, message: str, **extra: Any) -> ApiError:
    return ApiError(422, code, message, extra or None)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def load(raw: list[dict[str, Any]] | None) -> list[Table]:
    return [Table.model_validate(x) for x in raw or []]


def dump(tables: list[Table]) -> list[dict[str, Any]]:
    return [t.model_dump() for t in tables]


def check_limits(tables: list[Table]) -> None:
    if len(tables) > MAX_TABLES:
        raise _limit("sheet.too_many_tables", "La hoja llegó al máximo de tablas.", limit=MAX_TABLES)
    if sum(len(t.columns) for t in tables) > MAX_SHEET_COLUMNS:
        raise _limit(
            "sheet.too_many_tables", "Las tablas de la hoja tienen demasiadas columnas.", limit=MAX_SHEET_COLUMNS
        )
    if sum(len(t.autofilter.hidden) for t in tables) > filtering.MAX_SPANS:
        raise _limit(
            "sheet.range_too_large", "Los filtros de las tablas ocultan demasiados tramos.", limit=filtering.MAX_SPANS
        )


def find(tables: list[Table], table_id: str) -> int:
    for i, t in enumerate(tables):
        if t.id == table_id:
            return i
    raise ApiError(404, "sheet.table_not_found", "La tabla ya no existe.")


def at(tables: list[Table], r: int, c: int) -> Table | None:
    """La tabla que tiene esa celda (o None)."""
    return next((t for t in tables if t.rect.contains(r, c)), None)


def words(settings: dict[str, Any] | None) -> tuple[str, str]:
    """Las palabras para los nombres que pone REQUIEM («Tabla1», «Columna1»), en el idioma del libro."""
    locale = str((settings or {}).get("locale") or "es")
    return ("Tabla", "Columna") if locale.lower().startswith("es") else ("Table", "Column")


# --------------------------------------------------------------------------- nombres


def unique_column(wanted: str, taken: set[str]) -> str:
    """`wanted`, o con un número al final si ya hay una columna con ese nombre («Ventas» → «Ventas2»), como Excel.
    `taken` son los nombres ya usados, en minúsculas (`casefold`)."""
    if wanted.casefold() not in taken:
        return wanted
    n = 2
    while f"{wanted}{n}".casefold() in taken:
        n += 1
    return f"{wanted}{n}"


def column_names(texts: list[str | None], word: str, keep: dict[int, str] | None = None) -> list[str]:
    """Los nombres de las columnas a partir de los textos de los encabezados. `keep`: las columnas que no cambiaron y
    conservan su nombre (así, al repetir un nombre, el número lo lleva la columna que se acaba de escribir)."""
    keep = keep or {}
    taken = {name.casefold() for name in keep.values()}
    out: list[str] = []
    for i, raw in enumerate(texts):
        if i in keep:
            out.append(keep[i])
            continue
        name = unique_column((raw or "")[:MAX_NAME] or f"{word}{i + 1}", taken)
        taken.add(name.casefold())
        out.append(name)
    return out


def default_name(word: str, taken: set[str]) -> str:
    """El primer «Tabla1», «Tabla2»… libre. `taken`: nombres usados en el libro, en mayúsculas."""
    n = 1
    while f"{word}{n}".upper() in taken:
        n += 1
    return f"{word}{n}"


def copy_name(name: str, taken: set[str]) -> str:
    """Nombre de la copia de una tabla (al duplicar la hoja): «Ventas_2», «Ventas_3»…"""
    base = name[: MAX_NAME - 6]
    n = 2
    while f"{base}_{n}".upper() in taken:
        n += 1
    return f"{base}_{n}"


# --------------------------------------------------------------------------- fila de totales


def subtotal_formula(table: str, column: str, fn: str, spanish: bool, separator: str) -> str:
    """La fórmula que Excel pone en la fila de totales: =SUBTOTALES(109,Tabla1[Ventas])."""
    name = "SUBTOTALES" if spanish else "SUBTOTAL"
    return f"={name}({SUBTOTAL_CODES[fn]}{separator}{table}[{escape_column(column)}])"


def escape_column(name: str) -> str:
    """Un nombre de columna dentro de una referencia de tabla: los caracteres especiales llevan «'» antes, como en
    Excel (Tabla1[Precio '[MXN']])."""
    return re.sub(r"(['\[\]#@])", r"'\1", name)


_SUBTOTAL = re.compile(
    r"^=\s*(?:SUBTOTAL|SUBTOTALES)\s*\(\s*(?P<code>\d{3})\s*[,;]\s*(?P<table>[^\[\]]*)\[(?P<col>(?:[^\[\]']|'.)+)\]\s*\)\s*$",
    re.IGNORECASE,
)


def total_of(raw: str | None, table: str, column: str) -> tuple[str | None, str | None, str | None]:
    """Lo que muestra una celda de la fila de totales, como lo guarda la columna: (función, texto, fórmula propia)."""
    if raw is None or raw == "":
        return None, None, None
    if not raw.startswith("=") or raw == "=":
        return None, (raw[1:] if raw.startswith("'") else raw), None
    m = _SUBTOTAL.match(raw)
    if m and m.group("table").strip().casefold() in ("", table.casefold()):
        col = re.sub(r"'(.)", r"\1", m.group("col"))
        fn = _CODE_FN.get(int(m.group("code")))
        if fn is not None and col.casefold() == column.casefold():
            return fn, None, None
    return "custom", None, raw


# --------------------------------------------------------------------------- mover con las celdas


def _in_band(t: Table, axis: str, band: tuple[int, int] | None) -> bool | None:
    """Con `band` (insertar o eliminar celdas): True si la tabla está entera en las columnas (o filas) que se mueven,
    False si está fuera y None si una parte está dentro y otra fuera."""
    if band is None:
        return True
    r0, c0, r1, c1 = t.range
    lo, hi = (c0, c1) if axis == "row" else (r0, r1)
    if hi < band[0] or lo > band[1]:
        return False
    return True if band[0] <= lo and hi <= band[1] else None


def shift(
    tables: list[Table], axis: str, at: int, count: int, insert: bool, word: str, band: tuple[int, int] | None = None
) -> tuple[list[Table], list[tuple[Table, list[int]]], list[str]]:
    """Las tablas después de insertar o eliminar `count` filas o columnas en `at` (con `band`, solo las celdas de
    esas columnas o filas). Una tabla que pierde todas sus filas o columnas desaparece; la que pierde su fila de
    encabezados o de totales se queda sin ella (y sin encabezados, sin su filtro). Las columnas insertadas dentro de
    una tabla son columnas nuevas, con su nombre («Columna3»…). El filtro de cada tabla se mueve con ella. Devuelve
    también las tablas que ganaron columnas y cuáles, para escribir sus encabezados, y las que perdieron el criterio
    de alguna columna (hay que volver a ver qué filas ocultan). Quien llama ya comprobó que ninguna tabla se parte
    (`splits`) ni se queda sin datos (`emptied`)."""
    out: list[Table] = []
    fresh: list[tuple[Table, list[int]]] = []
    lost: list[str] = []
    for t in tables:
        if _in_band(t, axis, band) is False:
            out.append(t)
            continue
        r0, c0, r1, c1 = t.range
        if axis == "row":
            span = shift_span(r0, r1, at, count, insert)
            if span is not None:
                header = t.header and (insert or not at <= r0 < at + count)
                totals = t.totals and (insert or not at <= r1 < at + count)
                f = t.autofilter
                if not header:
                    f = TableFilter()
                elif f.hidden:
                    spans = (shift_span(a, b, at, count, insert) for a, b in f.hidden)
                    f = f.model_copy(update={"hidden": [list(x) for x in spans if x]})
                update = {"range": [span[0], c0, span[1], c1], "header": header, "totals": totals, "autofilter": f}
                out.append(t.model_copy(update=update))
            continue
        span = shift_span(c0, c1, at, count, insert)
        if span is None:
            continue
        columns = list(t.columns)
        if insert and c0 < at <= c1:
            k = at - c0
            keep = {(i if i < k else i + count): col.name for i, col in enumerate(t.columns)}
            names = column_names([None] * (len(columns) + count), word, keep)
            columns[k:k] = [Column(name=names[k + i]) for i in range(count)]
        elif not insert:
            columns = [col for i, col in enumerate(t.columns) if not at <= c0 + i < at + count]
        criteria = {}
        for key, crit in t.autofilter.columns.items():
            moved_to = shift_span(int(key), int(key), at, count, insert)
            if moved_to is not None:
                criteria[str(moved_to[0])] = crit
        f = t.autofilter.model_copy(update={"columns": criteria})
        moved = t.model_copy(update={"range": [r0, span[0], r1, span[1]], "columns": columns, "autofilter": f})
        out.append(moved)
        if len(columns) > len(t.columns):
            fresh.append((moved, list(range(at, at + count))))
        if len(criteria) < len(t.autofilter.columns):
            lost.append(t.id)
    return out, fresh, lost


def moved(t: Table, dr: int, dc: int) -> Table:
    """La tabla `dr` filas y `dc` columnas más allá (al cortar y pegar), con su filtro: oculta las mismas filas de
    datos, ahora en su lugar nuevo."""
    r0, c0, r1, c1 = t.range
    f = t.autofilter
    if not f.empty:
        f = TableFilter(
            columns={str(int(k) + dc): crit for k, crit in f.columns.items()},
            hidden=[[a + dr, b + dr] for a, b in f.hidden],
        )
    return t.model_copy(update={"range": [r0 + dr, c0 + dc, r1 + dr, c1 + dc], "autofilter": f})


def splits(tables: list[Table], axis: str, at: int, band: tuple[int, int]) -> Table | None:
    """La tabla que se partiría al mover solo las celdas de `band` (insertar o eliminar celdas): la que tiene unas
    columnas (o filas) dentro y otras fuera, y está en el camino del desplazamiento."""
    for t in tables:
        end = t.range[2] if axis == "row" else t.range[3]
        if _in_band(t, axis, band) is None and end >= at:
            return t
    return None


def emptied(tables: list[Table], axis: str, at: int, count: int, band: tuple[int, int] | None = None) -> Table | None:
    """La tabla que, al eliminar esas filas, se quedaría sin filas de datos pero con su fila de encabezados o de
    totales (Excel tampoco deja una tabla sin datos)."""
    if axis != "row":
        return None
    for t in tables:
        if _in_band(t, axis, band) is False:
            continue
        r0, _, r1, _ = t.range
        span = shift_span(r0, r1, at, count, False)
        if span is None:
            continue
        header = t.header and not at <= r0 < at + count
        totals = t.totals and not at <= r1 < at + count
        if span[1] - span[0] + 1 - int(header) - int(totals) < 1:
            return t
    return None
