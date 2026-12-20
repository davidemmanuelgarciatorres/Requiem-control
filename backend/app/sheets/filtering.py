"""Filtro automático (Datos → Filtrar), como en Excel.

Un filtro por hoja: un rango cuya primera fila son los títulos (con su botón) y, por columna, un criterio. Una fila
se ve si cumple el criterio de **todas** las columnas filtradas. Las filas que el filtro oculta se guardan aparte de
las ocultas a mano (`hidden` del filtro): quitar o cambiar el filtro nunca muestra lo que alguien ocultó a mano.

Criterios (uno por columna, como en Excel):

- `values`: la lista de valores que se ven (el texto tal como se muestra, sin distinguir mayúsculas) y las vacías.
- `custom`: una o dos condiciones unidas con «Y» u «O» (es igual, no es igual, mayor, menor, comienza por, termina
  con, contiene…). Con `?` y `*` como comodines (como Excel); si el valor es un número o una fecha se compara como
  número (una fecha, por día).
- `top`: los 10 mejores (o peores), por elementos o por porcentaje.
- `average`: por encima o por debajo del promedio.
- `color`: color de relleno o de fuente (o sin color).
- `dynamic`: fechas relativas a hoy (hoy, esta semana, el mes pasado, en lo que va del año…) o un mes o trimestre de
  cualquier año.

Como en Excel, cambiar los datos no vuelve a filtrar: el filtro se recalcula al cambiar un criterio o al «Volver a
aplicar», y entonces el rango crece si hay datos nuevos justo debajo.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import WorkbookSheet
from app.sheets import display, sorting, values
from app.sheets.calc import numfmt, xl
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect
from app.sheets.search import WildcardPattern
from app.sheets.styles import COLOR_PATTERN

MAX_ITEMS = 10_000  # elementos distintos en la lista de una columna (como Excel)
MAX_ITEM_CHARS = 1_024
MAX_RULE_CHARS = 255
MAX_LINES = 200_000  # filas de datos de un filtro
MAX_SPANS = 100_000

RuleOp = Literal[
    "eq", "ne", "gt", "ge", "lt", "le", "begins", "not_begins", "ends", "not_ends", "contains", "not_contains"
]
Period = Literal[
    "today", "yesterday", "tomorrow",
    "this_week", "last_week", "next_week",
    "this_month", "last_month", "next_month",
    "this_quarter", "last_quarter", "next_quarter",
    "this_year", "last_year", "next_year", "year_to_date",
    "m1", "m2", "m3", "m4", "m5", "m6", "m7", "m8", "m9", "m10", "m11", "m12",
    "q1", "q2", "q3", "q4",
]  # fmt: skip


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ValuesFilter(_Model):
    kind: Literal["values"]
    items: list[Annotated[str, Field(max_length=MAX_ITEM_CHARS)]] = Field(default_factory=list, max_length=MAX_ITEMS)
    blanks: bool = False


class Rule(_Model):
    op: RuleOp
    value: str = Field(default="", max_length=MAX_RULE_CHARS)


class CustomFilter(_Model):
    kind: Literal["custom"]
    rules: list[Rule] = Field(min_length=1, max_length=2)
    any: bool = False  # False: deben cumplirse todas («Y»); True: basta una («O»)


class TopFilter(_Model):
    kind: Literal["top"]
    n: int = Field(default=10, ge=1, le=500)
    percent: bool = False
    bottom: bool = False

    @model_validator(mode="after")
    def _percent(self) -> TopFilter:
        if self.percent and self.n > 100:
            raise ValueError("el porcentaje va de 1 a 100")
        return self


class AverageFilter(_Model):
    kind: Literal["average"]
    below: bool = False


class ColorFilter(_Model):
    kind: Literal["color"]
    by: Literal["fill", "font"] = "fill"
    color: str | None = Field(default=None, pattern=COLOR_PATTERN)  # None: sin relleno / color automático


class DateFilter(_Model):
    kind: Literal["dynamic"]
    period: Period


Criteria = Annotated[
    ValuesFilter | CustomFilter | TopFilter | AverageFilter | ColorFilter | DateFilter, Field(discriminator="kind")
]


MAX_CRITERIA_ROWS = 101  # títulos + 100 alternativas («O»)
MAX_CRITERIA_COLS = 100


class AdvancedSpec(_Model):
    """Lo que recuerda un filtro avanzado aplicado en el lugar (Datos → Avanzadas), para «Volver a aplicar»: dónde está
    su rango de criterios y si deja solo registros únicos. Sin criterios (`criteria` None) solo quita las filas
    repetidas. `lost`: el rango de criterios se eliminó (al borrar sus filas o columnas); las filas siguen ocultas,
    pero ya no se puede volver a aplicar."""

    criteria: list[int] | None = Field(default=None, min_length=4, max_length=4)
    criteria_sheet: str | None = Field(default=None, min_length=1, max_length=64)  # id; None: la hoja del filtro
    unique: bool = False
    lost: bool = False

    @field_validator("criteria")
    @classmethod
    def _criteria(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        r0, c0, r1, c1 = v
        if not (0 <= r0 <= r1 < MAX_ROWS and 0 <= c0 <= c1 < MAX_COLS):
            raise ValueError("rango inválido")
        if r1 - r0 + 1 > MAX_CRITERIA_ROWS or c1 - c0 + 1 > MAX_CRITERIA_COLS:
            raise ValueError("rango de criterios demasiado grande")
        return v


class FilterState(_Model):
    """El filtro de una hoja: rango (con la fila de títulos), criterios por columna y filas que oculta. Con `advanced`
    es un filtro avanzado: sin botones ni criterios por columna (los criterios están en celdas de la hoja)."""

    range: list[int] = Field(min_length=4, max_length=4)
    columns: dict[str, Criteria] = Field(default_factory=dict, max_length=MAX_COLS)
    hidden: list[list[int]] = Field(default_factory=list, max_length=MAX_SPANS)
    advanced: AdvancedSpec | None = None

    @field_validator("range")
    @classmethod
    def _range(cls, v: list[int]) -> list[int]:
        r0, c0, r1, c1 = v
        if not (0 <= r0 <= r1 < MAX_ROWS and 0 <= c0 <= c1 < MAX_COLS):
            raise ValueError("rango inválido")
        return v

    @model_validator(mode="after")
    def _inside(self) -> FilterState:
        r0, c0, r1, c1 = self.range
        for k in self.columns:
            if not k.isdigit() or not c0 <= int(k) <= c1:
                raise ValueError("columna fuera del filtro")
        for span in self.hidden:
            if len(span) != 2 or not r0 < span[0] <= span[1] <= r1:
                raise ValueError("fila oculta fuera del filtro")
        if self.advanced is not None and self.columns:
            raise ValueError("un filtro avanzado no tiene criterios por columna")
        return self

    @property
    def rect(self) -> Rect:
        return Rect(*self.range)


def full(settings: dict[str, Any] | None) -> dict[str, Any]:
    """La configuración del libro con lo que hace falta para leer y mostrar valores (libros de antes sin algún dato)."""
    return {"locale": "es-MX", "decimal": ".", "dmy": True, **(settings or {})}


def load(raw: dict[str, Any] | None) -> FilterState | None:
    return FilterState.model_validate(raw) if raw else None


def dump(state: FilterState | None) -> dict[str, Any]:
    if state is None:
        return {}
    return state.model_dump(mode="json", exclude={"advanced"} if state.advanced is None else None)


def hidden_set(raw: dict[str, Any] | None) -> set[int]:
    """Las filas que oculta el filtro de la hoja (para quien necesita saber qué no se ve, como ordenar)."""
    out: set[int] = set()
    for a, b in (raw or {}).get("hidden") or []:
        out.update(range(a, b + 1))
    return out


def table_spans(sheet: Any) -> list[list[int]]:
    """Las filas que ocultan los filtros de las tablas de la hoja (tramos [desde, hasta]; las tablas no se enciman,
    así que no se pisan)."""
    return [[int(a), int(b)] for t in sheet.tables or [] for a, b in (t.get("autofilter") or {}).get("hidden") or []]


def filtered_spans(sheet: Any) -> list[list[int]]:
    """Las filas que ocultan los filtros de la hoja: el de la hoja y los de sus tablas (tramos, sin unir). Son las que
    SUBTOTALES no cuenta y las que dejan fuera ordenar, borrar o dar formato a lo que se ve."""
    return [*([int(a), int(b)] for a, b in (sheet.auto_filter or {}).get("hidden") or []), *table_spans(sheet)]


def filtered(sheet: Any) -> set[int]:
    """`filtered_spans` como conjunto de filas."""
    out: set[int] = set()
    for a, b in filtered_spans(sheet):
        out.update(range(a, b + 1))
    return out


def today_in(settings: dict[str, Any]) -> date:
    tz = settings.get("timezone") or "America/Mexico_City"
    try:
        return datetime.now(ZoneInfo(str(tz))).date()
    except (KeyError, ValueError):
        return datetime.now(ZoneInfo("America/Mexico_City")).date()


# ---- lectura de celdas

_CELLS_SQL = (
    "SELECT row, col, value, style FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 "
    "AND col = ANY(CAST(:cols AS int[])) AND (value IS NOT NULL OR style IS NOT NULL) LIMIT :limit"
)
_BELOW_SQL = (
    "SELECT DISTINCT row FROM sheet_cells WHERE sheet_id = :s AND col BETWEEN :c0 AND :c1 AND row > :r1 "
    "AND row <= :last AND input IS NOT NULL ORDER BY row"
)


class _Cell:
    __slots__ = ("_text", "settings", "style", "value")

    def __init__(self, value: dict[str, Any] | None, style: dict[str, Any] | None, settings: dict[str, Any]) -> None:
        self.value = value
        self.style = style
        self.settings = settings
        self._text: str | None = None

    @property
    def text(self) -> str:
        if self._text is None:
            self._text = display.display(self.value, (self.style or {}).get("nf"), self.settings)
        return self._text

    @property
    def blank(self) -> bool:
        v = self.value
        return v is None or (v.get("t") == "s" and v.get("v") in ("", None))

    @property
    def number(self) -> float | None:
        v = self.value
        if v is not None and v.get("t") == "n":
            try:
                return float(v.get("v") or 0)
            except (TypeError, ValueError):
                return None
        return None


_EMPTY = _Cell(None, None, {})


def _load(
    db: Session, sheet: WorkbookSheet, r0: int, r1: int, cols: Iterable[int], settings: dict[str, Any]
) -> dict[int, dict[int, _Cell]]:
    by_col: dict[int, dict[int, _Cell]] = {c: {} for c in cols}
    if r1 < r0 or not by_col:
        return by_col
    rows = db.execute(
        text(_CELLS_SQL), {"s": sheet.id, "r0": r0, "r1": r1, "cols": list(by_col), "limit": MAX_LINES * len(by_col)}
    ).all()
    for row, col, value, style in rows:
        by_col[col][row] = _Cell(value, style, settings)
    return by_col


def extend_down(db: Session, sheet: WorkbookSheet, rect: Rect) -> Rect:
    """Como Excel: si hay datos justo debajo del rango del filtro (sin filas vacías de por medio), el rango crece."""
    last = min(sheet.row_count - 1, rect.r1 + MAX_LINES)
    found = db.execute(
        text(_BELOW_SQL), {"s": sheet.id, "c0": rect.c0, "c1": rect.c1, "r1": rect.r1, "last": last}
    ).scalars()
    r1 = rect.r1
    for row in found:
        if row != r1 + 1:
            break
        r1 = row
    return Rect(rect.r0, rect.c0, r1, rect.c1)


# ---- criterios


def _date_of(n: float) -> date | None:
    try:
        return xl.serial_date(math.floor(n))
    except (xl.XlError, ValueError, OverflowError):
        return None


def _shift_month(d: date, months: int) -> tuple[int, int]:
    k = d.year * 12 + d.month - 1 + months
    return k // 12, k % 12 + 1


def _period_check(period: str, today: date) -> Callable[[date], bool]:
    if period in ("today", "yesterday", "tomorrow"):
        day = today + timedelta(days={"today": 0, "yesterday": -1, "tomorrow": 1}[period])
        return lambda d: d == day
    if period.endswith("_week"):
        start = today - timedelta(days=(today.weekday() + 1) % 7)  # la semana empieza en domingo (como Excel)
        start += timedelta(days={"this_week": 0, "last_week": -7, "next_week": 7}[period])
        end = start + timedelta(days=6)
        return lambda d: start <= d <= end
    if period.endswith("_month"):
        ym = _shift_month(today, {"this_month": 0, "last_month": -1, "next_month": 1}[period])
        return lambda d: (d.year, d.month) == ym
    if period.endswith("_quarter"):
        k = today.year * 4 + (today.month - 1) // 3 + {"this_quarter": 0, "last_quarter": -1, "next_quarter": 1}[period]
        return lambda d: d.year * 4 + (d.month - 1) // 3 == k
    if period.endswith("_year"):
        year = today.year + {"this_year": 0, "last_year": -1, "next_year": 1}[period]
        return lambda d: d.year == year
    if period == "year_to_date":
        first = date(today.year, 1, 1)
        return lambda d: first <= d <= today
    if period.startswith("m"):
        month = int(period[1:])
        return lambda d: d.month == month
    quarter = int(period[1:])
    return lambda d: (d.month - 1) // 3 + 1 == quarter


def _compare(op: str, a: Any, b: Any) -> bool:
    return bool(a > b if op == "gt" else a >= b if op == "ge" else a < b if op == "lt" else a <= b)


_WRAP = {
    "begins": "{}*",
    "not_begins": "{}*",
    "ends": "*{}",
    "not_ends": "*{}",
    "contains": "*{}*",
    "not_contains": "*{}*",
}


class _RuleCheck:
    """Una condición de «Filtro personalizado», como la evalúa Excel."""

    def __init__(self, rule: Rule, settings: dict[str, Any]) -> None:
        self.op = rule.op
        self.raw = rule.value
        parsed = values.parse_input(
            rule.value, decimal=settings.get("decimal", "."), dmy=bool(settings.get("dmy", True))
        )
        v = parsed.value
        self.number = float(v["v"]) if v is not None and v.get("t") == "n" else None
        # Una fecha se compara por día (una celda con fecha y hora sigue siendo «ese día»).
        self.by_day = self.number is not None and numfmt.date_kind(parsed.numfmt) is not None
        if self.by_day and self.number is not None:
            self.number = float(math.floor(self.number))
        self.spanish = str(settings.get("locale", "es")).startswith("es")
        self.key = sorting.text_key(rule.value, spanish=self.spanish)
        pattern = _WRAP.get(self.op, "{}").format(rule.value)
        self.pattern = WildcardPattern(pattern, whole_cell=True) if pattern else None

    def _equal(self, cell: _Cell) -> bool:
        if self.raw == "":
            return cell.blank
        if cell.blank:
            return False
        n = cell.number
        if self.number is not None and n is not None:
            return (math.floor(n) if self.by_day else n) == self.number
        return self.pattern is not None and self.pattern.fullmatch(cell.text)

    def __call__(self, cell: _Cell) -> bool:
        op = self.op
        if op == "eq":
            return self._equal(cell)
        if op == "ne":
            return not self._equal(cell)
        if op in ("gt", "ge", "lt", "le"):
            if cell.blank:
                return False
            n = cell.number
            if self.number is not None:
                if n is None:  # número contra texto: Excel no los compara
                    return False
                return _compare(op, math.floor(n) if self.by_day else n, self.number)
            if n is not None:
                return False
            return _compare(op, sorting.text_key(cell.text, spanish=self.spanish), self.key)
        positive = op in ("begins", "ends", "contains")
        if cell.blank:
            return not positive
        hit = self.pattern is not None and self.pattern.fullmatch(cell.text)
        return hit if positive else not hit


def _passing(criteria: Any, rows: range, cells: dict[int, _Cell], settings: dict[str, Any], today: date) -> set[int]:
    """Las filas de `rows` que cumplen el criterio de una columna."""
    get = cells.get
    if isinstance(criteria, ValuesFilter):
        wanted = {x.casefold() for x in criteria.items}
        out = set()
        for r in rows:
            cell = get(r, _EMPTY)
            if criteria.blanks if cell.blank else cell.text[:MAX_ITEM_CHARS].casefold() in wanted:
                out.add(r)
        return out
    if isinstance(criteria, CustomFilter):
        checks = [_RuleCheck(rule, settings) for rule in criteria.rules]
        join = any if criteria.any else all
        return {r for r in rows if join(check(get(r, _EMPTY)) for check in checks)}
    if isinstance(criteria, ColorFilter):
        prop = "bg" if criteria.by == "fill" else "fc"
        color = (criteria.color or "").upper()
        return {r for r in rows if str((get(r, _EMPTY).style or {}).get(prop) or "").upper() == color}
    if isinstance(criteria, DateFilter):
        inside = _period_check(criteria.period, today)
        out = set()
        for r in rows:
            n = get(r, _EMPTY).number
            d = _date_of(n) if n is not None else None
            if d is not None and inside(d):
                out.add(r)
        return out
    nums = [(r, n) for r in rows if (n := get(r, _EMPTY).number) is not None]
    if not nums:
        return set()
    if isinstance(criteria, AverageFilter):
        avg = sum(n for _, n in nums) / len(nums)
        return {r for r, n in nums if (n < avg if criteria.below else n > avg)}
    ranked = sorted((n for _, n in nums), reverse=not criteria.bottom)
    k = max(1, len(ranked) * criteria.n // 100) if criteria.percent else min(criteria.n, len(ranked))
    edge = ranked[k - 1]
    return {r for r, n in nums if (n <= edge if criteria.bottom else n >= edge)}


def spans(rows: Iterable[int]) -> list[list[int]]:
    """Filas sueltas → tramos [desde, hasta] (ordenados, sin repetir)."""
    return _spans(set(rows))


def _spans(rows: Iterable[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for r in sorted(rows):
        if out and out[-1][1] == r - 1:
            out[-1][1] = r
        else:
            out.append([r, r])
    return out


def hidden_rows(db: Session, sheet: WorkbookSheet, state: FilterState, settings: dict[str, Any]) -> list[list[int]]:
    """Las filas de datos que el filtro oculta (las que no cumplen el criterio de alguna columna). Las de un filtro
    avanzado se calculan con el motor de fórmulas (advanced_filter.py); aquí se quedan como estaban."""
    if state.advanced is not None:
        return [list(x) for x in state.hidden]
    r0, _, r1, _ = state.range
    if r1 <= r0 or not state.columns:
        return []
    rows = range(r0 + 1, r1 + 1)
    cols = [int(k) for k in state.columns]
    cells = _load(db, sheet, r0 + 1, r1, cols, settings)
    today = today_in(settings)
    visible = set(rows)
    for k, criteria in state.columns.items():
        visible &= _passing(criteria, rows, cells[int(k)], settings, today)
        if not visible:
            break
    return _spans(r for r in rows if r not in visible)


def date_texts(
    db: Session,
    sheet: WorkbookSheet,
    state: FilterState,
    col: int,
    groups: Iterable[tuple[int, int | None, int | None]],
    settings: dict[str, Any],
) -> list[str]:
    """Los textos (como se ven) de las fechas de la columna que caen en algún grupo de Excel: un año, un mes de un año o
    un día (`dateGroupItem`, así guarda Excel las fechas marcadas en «Filtrar por valores»)."""
    wanted = list(groups)
    r0, _, r1, _ = state.range
    out: list[str] = []
    seen: set[str] = set()
    for cell in _load(db, sheet, r0 + 1, r1, [col], settings)[col].values():
        n = cell.number
        if n is None or numfmt.date_kind((cell.style or {}).get("nf")) is None:
            continue
        d = _date_of(n)
        if d is None or not any(
            d.year == y and (m is None or d.month == m) and (day is None or d.day == day) for y, m, day in wanted
        ):
            continue
        shown = cell.text[:MAX_ITEM_CHARS]
        if shown.casefold() not in seen and len(out) < MAX_ITEMS:
            seen.add(shown.casefold())
            out.append(shown)
    return out


def column_values(
    db: Session, sheet: WorkbookSheet, state: FilterState, col: int, settings: dict[str, Any]
) -> dict[str, Any]:
    """La lista del botón de una columna: los valores (como se ven) de las filas que dejan pasar los filtros de las
    **otras** columnas (como Excel), cuántas veces aparece cada uno, si hay vacías, el tipo de dato que más hay
    (para ofrecer filtros de texto, de número o de fecha) y los colores de relleno y de fuente que hay."""
    r0, _, r1, _ = state.range
    rows = range(r0 + 1, r1 + 1)
    others = [int(k) for k in state.columns if int(k) != col]
    cells = _load(db, sheet, r0 + 1, r1, {col, *others}, settings)
    today = today_in(settings)
    candidates: Iterable[int] = rows
    if others:
        keep = set(rows)
        for k in others:
            keep &= _passing(state.columns[str(k)], rows, cells[k], settings, today)
        candidates = sorted(keep)
    items: dict[str, list[Any]] = {}
    blanks = 0
    kinds = {"text": 0, "number": 0, "date": 0}
    fills: set[str] = set()
    fonts: set[str] = set()
    column = cells[col]
    truncated = False
    spanish = str(settings.get("locale", "es")).startswith("es")
    for r in candidates:
        cell = column.get(r, _EMPTY)
        style = cell.style or {}
        if style.get("bg"):
            fills.add(str(style["bg"]).upper())
        if style.get("fc"):
            fonts.add(str(style["fc"]).upper())
        if cell.blank:
            blanks += 1
            continue
        if cell.number is not None:
            kinds["date" if numfmt.date_kind(style.get("nf")) else "number"] += 1
        else:
            kinds["text"] += 1
        shown = cell.text[:MAX_ITEM_CHARS]  # (un texto larguísimo se elige por su principio)
        folded = shown.casefold()
        if folded in items:
            items[folded][1] += 1
        elif len(items) < MAX_ITEMS:
            items[folded] = [shown, 1, sorting.value_key(cell.value, spanish=spanish)]
        else:
            truncated = True
    ordered = sorted(items.values(), key=lambda x: (x[2] is None, x[2] or (9,)))
    kind = max(("date", "number", "text"), key=lambda name: (kinds[name], name == "text"))
    return {
        "items": [{"text": t, "count": n} for t, n, _ in ordered],
        "blanks": blanks,
        "kind": kind if any(kinds.values()) else "text",
        "colors": {"fill": sorted(fills)[:32], "font": sorted(fonts)[:32]},
        "truncated": truncated,
        "rows": len(rows),
    }


def slicer_values(
    db: Session,
    sheet: WorkbookSheet,
    first: int,
    last: int,
    columns: dict[str, Any],
    col: int,
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Los botones de una segmentación de una columna de una tabla (filas de datos `first`..`last`, criterios de sus
    columnas `columns`): cada valor distinto de la columna (como se ve, de la A a la Z; las vacías, con la clave «»,
    al final), si lo deja pasar el criterio de su propia columna (`selected`: lo elegido) y si hay filas con ese valor
    que dejan pasar los de las **otras** columnas (`data`; como Excel, los que no tienen se ven atenuados)."""
    rows = range(first, last + 1)
    own = columns.get(str(col))
    others = [int(k) for k in columns if int(k) != col]
    cells = _load(db, sheet, first, last, {col, *others}, settings)
    today = today_in(settings)
    keep = set(rows)
    for k in others:
        keep &= _passing(columns[str(k)], rows, cells[k], settings, today)
    chosen = _passing(own, rows, cells[col], settings, today) if own is not None else None
    spanish = str(settings.get("locale", "es")).startswith("es")
    items: dict[str, list[Any]] = {}  # sin mayúsculas → [como se ve, elegido, con datos, orden]
    truncated = False
    column = cells[col]
    for r in rows:
        cell = column.get(r, _EMPTY)
        shown = "" if cell.blank else cell.text[:MAX_ITEM_CHARS]
        folded = shown.casefold()
        entry = items.get(folded)
        if entry is None:
            if len(items) >= MAX_ITEMS:
                truncated = True
                continue
            order = None if cell.blank else sorting.value_key(cell.value, spanish=spanish)
            entry = items[folded] = [shown, False, False, order]
        if chosen is None or r in chosen:
            entry[1] = True
        if r in keep:
            entry[2] = True
    ordered = sorted(items.values(), key=lambda x: (x[3] is None, x[3] or (9,)))
    return {
        "items": [{"key": t, "selected": s, "data": d} for t, s, d, _ in ordered],
        "truncated": truncated,
    }
