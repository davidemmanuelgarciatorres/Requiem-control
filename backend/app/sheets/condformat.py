"""Formato condicional (Inicio → Formato condicional), como Excel.

Cada hoja guarda sus reglas en `workbook_sheets.cond_formats`, en orden de prioridad: la primera de la lista es la de
más prioridad. Como en Excel:

- Una celda puede tener varias reglas. Se aplican todas las que se cumplen; si dos dan formato a lo mismo (por ejemplo,
  el relleno), gana la de más prioridad. «Detener si es verdad» hace que, si esa regla se cumple, las de menos
  prioridad no se apliquen en esa celda.
- Las fórmulas de una regla (`f1`, `f2` y los valores de escalas, barras e iconos que empiezan con «=») están escritas
  desde su ancla, como en `ranged`.
- Las reglas que comparan con el resto de sus celdas (superiores e inferiores, promedio, duplicados, escalas de color,
  barras de datos y conjuntos de iconos) miran todas las celdas de la regla, también las que no se ven.
- El formato condicional no cambia los valores: solo cómo se ven. El servidor calcula lo que queda en cada celda que
  se ve (`Marker.marks`): el formato que se suma al de la celda, la barra de datos y el icono.
"""

import itertools
import math
import uuid
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from app.errors import ApiError
from app.sheets import filtering, values
from app.sheets.calc import lexer as fx
from app.sheets.calc import rewrite as rw
from app.sheets.calc import xl
from app.sheets.calc.evaluator import Evaluator
from app.sheets.calc.functions.base import wildcard_regex
from app.sheets.calc.parser import Node, ParseError, srefs_in
from app.sheets.calc.parser import parse as parse_strict
from app.sheets.calc.xl import BLANK, Value
from app.sheets.ranged import MAX_RANGES, RangedRule, anchor, clear, formula_or_value, rebase, rects, same, with_ranges
from app.sheets.refs import Rect
from app.sheets.styles import COLOR_PATTERN, Border

if TYPE_CHECKING:
    from app.models import WorkbookSheet
    from app.sheets.calc.engine import Recalc

RuleType = Literal[
    "cell",  # Valor de la celda (entre, igual a, mayor que…)
    "text",  # Texto que contiene, no contiene, comienza o termina con
    "date",  # Una fecha (hoy, la semana pasada, el mes próximo…)
    "blanks",
    "no_blanks",
    "errors",
    "no_errors",
    "duplicate",
    "unique",
    "top",  # Reglas superiores e inferiores (N elementos o N %)
    "average",  # Por encima o por debajo del promedio (y desviaciones estándar)
    "formula",  # Utilice una fórmula que determine las celdas para aplicar formato
    "scale",  # Escala de color de 2 o 3 colores
    "bar",  # Barra de datos
    "icons",  # Conjunto de iconos
]
CellOp = Literal["between", "not_between", "eq", "ne", "gt", "lt", "ge", "le"]
TextOp = Literal["contains", "not_contains", "begins", "ends"]
Period = Literal[
    "yesterday",
    "today",
    "tomorrow",
    "last_7_days",
    "last_week",
    "this_week",
    "next_week",
    "last_month",
    "this_month",
    "next_month",
]
PointKind = Literal["auto", "min", "max", "num", "percent", "percentile", "formula"]
IconSet = Literal[
    "3Arrows",
    "3ArrowsGray",
    "3Flags",
    "3TrafficLights1",
    "3TrafficLights2",
    "3Signs",
    "3Symbols",
    "3Symbols2",
    "3Stars",
    "3Triangles",
    "4Arrows",
    "4ArrowsGray",
    "4RedToBlack",
    "4Rating",
    "4TrafficLights",
    "5Arrows",
    "5ArrowsGray",
    "5Rating",
    "5Quarters",
    "5Boxes",
]

MAX_RULES = 500  # reglas por hoja
MAX_FORMULA = 8_192
MAX_RANK = 1_000  # «Diez superiores»: hasta 1000 elementos (o 100 %), como Excel
STYLE_TYPES = {"cell", "text", "date", "blanks", "no_blanks", "errors", "no_errors"}
STYLE_TYPES |= {"duplicate", "unique", "top", "average", "formula"}
VISUAL_TYPES = {"scale", "bar", "icons"}
RANGE_TYPES = {"duplicate", "unique", "top", "average", "scale", "bar", "icons"}  # comparan con el resto de celdas
_TWO = {"between", "not_between"}


class CondStyle(BaseModel):
    """El formato que aplica una regla. Como en Excel, sin fuente ni tamaño: negrita, cursiva, subrayado, tachado,
    color de fuente, relleno, formato de número y bordes."""

    model_config = ConfigDict(extra="forbid")
    b: bool | None = None
    i: bool | None = None
    u: Literal["single", "double"] | None = None
    s: bool | None = None
    fc: str | None = Field(default=None, pattern=COLOR_PATTERN)
    bg: str | None = Field(default=None, pattern=COLOR_PATTERN)
    nf: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[^\x00-\x1f]+$")
    bt: Border | None = None
    bb: Border | None = None
    bl: Border | None = None
    br: Border | None = None


class Point(BaseModel):
    """Un punto de una escala de color o un extremo de una barra de datos: el menor o el mayor valor, un número, un
    porcentaje, un percentil o una fórmula (`auto`: el automático de las barras, que incluye el cero)."""

    model_config = ConfigDict(extra="forbid")
    kind: PointKind
    value: str | None = Field(default=None, max_length=MAX_FORMULA)
    color: str | None = Field(default=None, pattern=COLOR_PATTERN)


class Bar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    color: str = Field(default="#638EC6", pattern=COLOR_PATTERN)
    gradient: bool = True  # relleno degradado (o sólido)
    negative: str = Field(default="#FF0000", pattern=COLOR_PATTERN)  # color de las barras de valores negativos
    axis: Literal["auto", "middle", "none"] = "auto"  # dónde va el eje cuando hay valores negativos
    show_value: bool = True  # sin él, «Mostrar solo la barra»
    low: Point = Field(default_factory=lambda: Point(kind="auto"))
    high: Point = Field(default_factory=lambda: Point(kind="auto"))


class Threshold(BaseModel):
    """Desde dónde se muestra un icono (el primero se muestra por debajo del primer umbral)."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["num", "percent", "percentile", "formula"] = "percent"
    value: str = Field(min_length=1, max_length=MAX_FORMULA)
    gte: bool = True  # «>=» (o «>»)


class Icons(BaseModel):
    model_config = ConfigDict(extra="forbid")
    set: IconSet = "3TrafficLights1"
    points: list[Threshold] = Field(min_length=1, max_length=4)  # uno menos que iconos, de menor a mayor
    reverse: bool = False  # «Invertir criterio de ordenación de icono»
    show_value: bool = True  # sin él, «Mostrar icono únicamente»


class RuleSpec(BaseModel):
    """Lo que se elige en el cuadro «Nueva regla de formato»."""

    model_config = ConfigDict(extra="forbid")
    type: RuleType
    op: CellOp | TextOp | None = None
    f1: str | None = Field(default=None, max_length=MAX_FORMULA)
    f2: str | None = Field(default=None, max_length=MAX_FORMULA)
    period: Period | None = None
    rank: int | None = Field(default=None, ge=1, le=MAX_RANK)
    percent: bool = False  # «% del rango seleccionado»
    bottom: bool = False  # inferiores (o superiores)
    below: bool = False  # por debajo del promedio (o por encima)
    equal: bool = False  # «igual o por encima/debajo»
    std_dev: int = Field(default=0, ge=0, le=3)
    style: CondStyle | None = None
    stop: bool = False  # «Detener si es verdad»
    scale: list[Point] | None = Field(default=None, min_length=2, max_length=3)
    bar: Bar | None = None
    icons: Icons | None = None


class Rule(RuleSpec, RangedRule):
    """Una regla de la hoja: su identificador (para el administrador de reglas), lo que hace y dónde vale."""

    id: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")

    def map_formulas(self, fn: Callable[[str], str]) -> Self:
        update: dict[str, Any] = {}
        for key in ("f1", "f2"):
            old = getattr(self, key)
            new = formula_or_value(old, fn)
            if new != old:
                update[key] = new
        if self.scale:
            points = [p.model_copy(update={"value": formula_or_value(p.value, fn)}) for p in self.scale]
            if points != self.scale:
                update["scale"] = points
        if self.bar:
            low = self.bar.low.model_copy(update={"value": formula_or_value(self.bar.low.value, fn)})
            high = self.bar.high.model_copy(update={"value": formula_or_value(self.bar.high.value, fn)})
            if (low, high) != (self.bar.low, self.bar.high):
                update["bar"] = self.bar.model_copy(update={"low": low, "high": high})
        if self.icons:
            marks = [t.model_copy(update={"value": formula_or_value(t.value, fn) or ""}) for t in self.icons.points]
            if marks != self.icons.points:
                update["icons"] = self.icons.model_copy(update={"points": marks})
        return self.model_copy(update=update) if update else self


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def load(raw: list[dict[str, Any]] | None) -> list[Rule]:
    out = []
    for item in raw or []:
        try:
            out.append(Rule.model_validate(item))
        except ValidationError:
            continue  # lo guardado ya pasó por aquí; nunca debería ocurrir
    return out


def dump(rules: list[Rule]) -> list[dict[str, Any]]:
    return [r.model_dump(mode="json", exclude_none=True) for r in rules]


def _limit(code: str, message: str, **extra: Any) -> ApiError:
    return ApiError(422, code, message, extra or None)


def check_limits(rules: list[Rule]) -> None:
    if len(rules) > MAX_RULES or sum(len(r.ranges) for r in rules) > MAX_RANGES:
        raise _limit(
            "sheet.cond_format_too_complex",
            "La hoja tiene demasiadas reglas de formato condicional (o demasiado repartidas).",
            limit=MAX_RULES,
        )


def icon_count(name: str) -> int:
    return int(name[0])


def same_effect(a: Rule, b: Rule, decimal: str) -> bool:
    """Si dos reglas dan el mismo formato a cada celda (sin contar su identificador). Las que comparan con el resto
    de sus celdas nunca son «la misma»: juntarlas cambiaría lo que comparan."""
    return a.type not in RANGE_TYPES and same(a, b, decimal, frozenset({"id"}))


# --------------------------------------------------------------------------- lo que se escribe en el cuadro


def _formula(raw: str, decimal: str, field: str) -> str:
    out = fx.normalize(raw if raw.startswith("=") else "=" + raw, decimal)
    try:
        node = parse_strict(out, decimal)
    except ParseError as e:
        raise _limit("cond_format.invalid_formula", "La fórmula de la regla tiene un error.", field=field) from e
    if srefs_in(node):
        # Como Excel: las reglas no admiten referencias a tablas (`Tabla1[Monto]`); INDIRECTO("Tabla1[Monto]") sí.
        raise _limit("cond_format.structured_ref", "Las reglas no admiten referencias a tablas.", field=field)
    return out


def _number(raw: str, decimal: str, dmy: bool) -> float | None:
    parsed = values.parse_input(raw, decimal=decimal, dmy=dmy)
    if parsed.value and parsed.value.get("t") == "n":
        return float(parsed.value["v"])
    return None


def _missing(field: str) -> ApiError:
    return _limit("cond_format.missing_value", "Falta un valor de la regla.", field=field)


def _clean_point(p: Point, allowed: set[str], decimal: str, dmy: bool, field: str, color: bool) -> Point:
    if p.kind not in allowed:
        raise _limit("cond_format.invalid_point", "Ese tipo de valor no se puede usar ahí.", field=field)
    if color and p.color is None:
        raise _limit("cond_format.missing_color", "Falta el color.", field=field)
    if p.kind in ("auto", "min", "max"):
        return Point(kind=p.kind, color=p.color if color else None)
    raw = (p.value or "").strip()
    if not raw:
        raise _missing(field)
    if p.kind == "formula" or fx.is_formula(raw):
        return Point(kind=p.kind, value=_formula(raw, decimal, field), color=p.color if color else None)
    n = _number(raw, decimal, dmy)
    if n is None or (p.kind in ("percent", "percentile") and not 0 <= n <= 100):
        raise _limit("cond_format.invalid_value", "El valor de la regla no es válido.", field=field)
    return Point(
        kind=p.kind,
        value=values.value_to_input({"t": "n", "v": n}, decimal=decimal, dmy=dmy) or raw,
        color=p.color if color else None,
    )


def _point_number(p: Point | Threshold, decimal: str, dmy: bool) -> float | None:
    raw = p.value
    if raw is None or fx.is_formula(raw):
        return None
    return _number(raw, decimal, dmy)


def _increasing(points: Sequence[Point | Threshold], decimal: str, dmy: bool, field: str) -> None:
    """Como Excel: dos puntos del mismo tipo escritos como números deben ir de menor a mayor."""
    for a, b in itertools.pairwise(points):
        if a.kind == b.kind and a.kind in ("num", "percent", "percentile"):
            x, y = _point_number(a, decimal, dmy), _point_number(b, decimal, dmy)
            if x is not None and y is not None and x > y:
                raise _limit("cond_format.min_max", "Los valores deben ir de menor a mayor.", field=field)


def clean(spec: RuleSpec, decimal: str, dmy: bool) -> RuleSpec:
    """Revisa y normaliza la regla del cuadro de diálogo (como Excel al pulsar «Aceptar»). Solo se guardan los datos
    que usa su tipo."""
    t = spec.type
    base: dict[str, Any] = {"type": t}
    if t in STYLE_TYPES:
        # Un «no» explícito (sin negrita, por ejemplo) también es formato: quita lo que tenga la celda.
        style = spec.style.model_dump(exclude_none=True) if spec.style else {}
        base["style"] = CondStyle(**style) if style else None
        base["stop"] = spec.stop
    if t == "cell":
        op = spec.op or "gt"
        if op not in ("between", "not_between", "eq", "ne", "gt", "lt", "ge", "le"):
            raise _limit("cond_format.invalid_operator", "Esa comparación no existe.", field="op")
        base["op"] = op
        for key in ("f1", "f2") if op in _TWO else ("f1",):
            raw = (getattr(spec, key) or "").strip()
            if not raw:
                raise _missing(key)
            base[key] = _formula(raw, decimal, key) if fx.is_formula(raw) else raw
    elif t == "text":
        op = spec.op or "contains"
        if op not in ("contains", "not_contains", "begins", "ends"):
            raise _limit("cond_format.invalid_operator", "Esa comparación no existe.", field="op")
        raw = spec.f1 or ""
        if not raw.strip():
            raise _missing("f1")
        base["op"] = op
        base["f1"] = _formula(raw.strip(), decimal, "f1") if fx.is_formula(raw.strip()) else raw
    elif t == "date":
        if spec.period is None:
            raise _missing("period")
        base["period"] = spec.period
    elif t == "top":
        if spec.rank is None:
            raise _missing("rank")
        if spec.percent and spec.rank > 100:
            raise _limit("cond_format.invalid_value", "El porcentaje va de 1 a 100.", field="rank")
        base.update(rank=spec.rank, percent=spec.percent, bottom=spec.bottom)
    elif t == "average":
        base.update(below=spec.below, equal=spec.equal and spec.std_dev == 0, std_dev=spec.std_dev)
    elif t == "formula":
        raw = (spec.f1 or "").strip()
        if not raw:
            raise _missing("f1")
        base["f1"] = _formula(raw, decimal, "f1")
    elif t == "scale":
        points = spec.scale or []
        if len(points) not in (2, 3):
            raise _missing("scale")
        first = _clean_point(points[0], {"min", "num", "percent", "percentile", "formula"}, decimal, dmy, "scale", True)
        last = _clean_point(points[-1], {"max", "num", "percent", "percentile", "formula"}, decimal, dmy, "scale", True)
        middle = (
            [_clean_point(points[1], {"num", "percent", "percentile", "formula"}, decimal, dmy, "scale", True)]
            if len(points) == 3
            else []
        )
        cleaned = [first, *middle, last]
        _increasing(cleaned, decimal, dmy, "scale")
        base["scale"] = cleaned
    elif t == "bar":
        bar = spec.bar or Bar()
        low = _clean_point(
            bar.low, {"auto", "min", "num", "percent", "percentile", "formula"}, decimal, dmy, "bar", False
        )
        high = _clean_point(
            bar.high, {"auto", "max", "num", "percent", "percentile", "formula"}, decimal, dmy, "bar", False
        )
        _increasing([low, high], decimal, dmy, "bar")
        base["bar"] = bar.model_copy(update={"low": low, "high": high})
    elif t == "icons":
        icons = spec.icons
        if icons is None:
            raise _missing("icons")
        if len(icons.points) != icon_count(icons.set) - 1:
            raise _limit("cond_format.icon_points", "Faltan umbrales de los iconos.", field="icons")
        marks = []
        for p in icons.points:
            raw = p.value.strip()
            if p.kind == "formula" or fx.is_formula(raw):
                marks.append(Threshold(kind=p.kind, value=_formula(raw, decimal, "icons"), gte=p.gte))
                continue
            n = _number(raw, decimal, dmy)
            if n is None or (p.kind in ("percent", "percentile") and not 0 <= n <= 100):
                raise _limit("cond_format.invalid_value", "El valor de la regla no es válido.", field="icons")
            shown = values.value_to_input({"t": "n", "v": n}, decimal=decimal, dmy=dmy) or raw
            marks.append(Threshold(kind=p.kind, value=shown, gte=p.gte))
        _increasing(marks, decimal, dmy, "icons")
        base["icons"] = icons.model_copy(update={"points": marks})
    return RuleSpec(**base)


def view(rule: Rule, r: int, c: int, decimal: str) -> dict[str, Any]:
    """La regla como la muestra Excel con la celda (r, c) activa: sus fórmulas escritas desde esa celda."""
    ar, ac = anchor(rule)
    seen = rule.map_formulas(lambda f: rebase(f, r - ar, c - ac, decimal) or f)
    return seen.model_dump(mode="json") | {"ranges": [list(x) for x in rule.ranges]}


# --------------------------------------------------------------------------- calcular lo que se ve


def _true(v: Value) -> bool:
    """Si el resultado de una fórmula aplica la regla (VERDADERO o un número distinto de 0, como en Excel)."""
    return v is True or (isinstance(v, float | int) and not isinstance(v, bool) and v != 0)


def _num(v: Value) -> float | None:
    return float(v) if isinstance(v, float | int) and not isinstance(v, bool) else None


def _key(v: Value) -> tuple[str, Any] | None:
    """Con qué se compara un valor para buscar duplicados (sin distinguir mayúsculas; un número y un texto que se
    escriben igual son distintos). Las celdas vacías no cuentan."""
    if v is BLANK:
        return None
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, xl.XlError):
        return ("e", v.code)
    if isinstance(v, float | int):
        return ("n", float(f"{float(v):.15g}"))
    return ("s", str(v).casefold())


def percentile(sorted_values: list[float], p: float) -> float:
    """PERCENTIL.INC: interpolando entre los valores ordenados."""
    if not sorted_values:
        raise ValueError("sin valores")
    pos = (len(sorted_values) - 1) * min(max(p, 0.0), 1.0)
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


@dataclass
class Domain:
    """Los valores de todas las celdas de una regla (para las que comparan con el resto)."""

    values: list[Value]
    _numbers: list[float] | None = None
    _counts: Counter[tuple[str, Any]] | None = None

    @property
    def numbers(self) -> list[float]:
        if self._numbers is None:
            self._numbers = sorted(n for v in self.values if (n := _num(v)) is not None)
        return self._numbers

    @property
    def counts(self) -> Counter[tuple[str, Any]]:
        if self._counts is None:
            self._counts = Counter(k for v in self.values if (k := _key(v)) is not None)
        return self._counts


_DOMAINS: OrderedDict[tuple[Any, ...], Domain] = OrderedDict()
_DOMAIN_CACHE = 8  # dominios guardados en memoria (mismo libro y misma revisión: los bloques de una pantalla)


def domain(rc: "Recalc", sheet: "WorkbookSheet", rule: Rule, revision: int) -> Domain:
    """Los valores guardados en las celdas de la regla. Se guardan unos pocos en memoria por revisión del libro: los
    bloques de una misma pantalla piden lo mismo."""
    key = (sheet.id, revision, tuple(tuple(x) for x in rule.ranges))
    found = _DOMAINS.get(key)
    if found is not None:
        _DOMAINS.move_to_end(key)
        return found
    rows = rc.db.execute(
        text(
            "SELECT value FROM sheet_cells sc WHERE sc.sheet_id = :s AND sc.value IS NOT NULL AND EXISTS ("
            "SELECT 1 FROM unnest(CAST(:r0 AS int[]), CAST(:c0 AS int[]), CAST(:r1 AS int[]), CAST(:c1 AS int[])) "
            "AS t(r0, c0, r1, c1) WHERE sc.row BETWEEN t.r0 AND t.r1 AND sc.col BETWEEN t.c0 AND t.c1)"
        ),
        {
            "s": sheet.id,
            "r0": [x[0] for x in rule.ranges],
            "c0": [x[1] for x in rule.ranges],
            "r1": [x[2] for x in rule.ranges],
            "c1": [x[3] for x in rule.ranges],
        },
    ).scalars()
    found = Domain([xl.from_typed(v) for v in rows])
    _DOMAINS[key] = found
    while len(_DOMAINS) > _DOMAIN_CACHE:
        _DOMAINS.popitem(last=False)
    return found


def _weekday(d: date) -> int:
    """DIASEM(…) de Excel: domingo 1 … sábado 7."""
    return (d.weekday() + 1) % 7 + 1


def _shift_month(d: date, months: int) -> tuple[int, int]:
    k = d.year * 12 + d.month - 1 + months
    return k // 12, k % 12 + 1


def date_check(period: str, today: date) -> Callable[[float], bool]:
    """Lo mismo que las fórmulas que Excel guarda para «Una fecha que ocurre…» (las semanas empiezan en domingo)."""
    t = int(xl.date_serial(today))
    wd = _weekday(today)
    if period in ("today", "yesterday", "tomorrow"):
        day = t + {"today": 0, "yesterday": -1, "tomorrow": 1}[period]
        return lambda n: math.floor(n) == day
    if period == "last_7_days":
        return lambda n: t - 6 <= math.floor(n) <= t
    if period.endswith("_week"):
        start = t - (wd - 1) + {"this_week": 0, "last_week": -7, "next_week": 7}[period]
        return lambda n: start <= math.trunc(n) <= start + 6
    ym = _shift_month(today, {"this_month": 0, "last_month": -1, "next_month": 1}[period])

    def month(n: float) -> bool:
        try:
            y, m, _ = xl.serial_ymd(n)
        except xl.XlError:
            return False
        return (y, m) == ym

    return month


def _mix(a: str, b: str, f: float) -> str:
    """El color entre `a` y `b` (f = 0 → a, f = 1 → b)."""
    pa = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02X}" for x, y in zip(pa, pb, strict=True))


@dataclass
class _Cell:
    style: dict[str, Any] = field(default_factory=dict)
    bar: dict[str, Any] | None = None
    icon: dict[str, Any] | None = None
    hide: bool = False
    stopped: bool = False


class Marker:
    """Calcula el formato condicional de las celdas que se ven, con el motor de cálculo para las fórmulas."""

    def __init__(self, rc: "Recalc", sheet: "WorkbookSheet", revision: int) -> None:
        self.rc = rc
        self.sheet = sheet
        self.revision = revision
        self.settings = filtering.full(rc.settings)
        self.decimal = str(self.settings["decimal"])
        self.dmy = bool(self.settings["dmy"])
        self.today = filtering.today_in(self.settings)
        rc.prepare()

    # ---- fórmulas de la regla

    def _node(self, formula: str) -> Node | None:
        return self.rc.parse(formula)

    def _eval(self, rule: Rule, formula: str, r: int, c: int) -> Value:
        """Una fórmula de la regla evaluada en la celda (r, c)."""
        node = self._node(formula)
        if node is None:
            return xl.XlError(fx.PARSE_ERROR)
        ar, ac = anchor(rule)
        ev: Evaluator = self.rc.evaluator(self.sheet.id, r, c)
        ev.offset = (r - ar, c - ac)
        try:
            return ev.scalar(ev.eval(node))
        except xl.XlError as e:
            return e
        except RecursionError:
            return xl.NUM

    def _constant(self, raw: str) -> Value:
        typed = values.parse_input(raw, decimal=self.decimal, dmy=self.dmy).value
        return xl.from_typed(typed) if typed else raw

    def _operand(self, rule: Rule, raw: str | None) -> Callable[[int, int], Value]:
        """Un valor de la regla: fijo o, si es una fórmula, el de cada celda."""
        if raw is None:
            return lambda r, c: BLANK
        if fx.is_formula(raw):
            return lambda r, c: self._eval(rule, raw, r, c)
        fixed = self._constant(raw)
        return lambda r, c: fixed

    def _point(self, rule: Rule, kind: str, raw: str | None, dom: Domain) -> float | None:
        """El número de un punto (escala, barra o umbral de icono), o None si no se puede calcular."""
        nums = dom.numbers
        if kind == "min":
            return nums[0] if nums else None
        if kind == "max":
            return nums[-1] if nums else None
        if raw is None or kind == "auto" or (not nums and kind in ("percent", "percentile")):
            return None
        if fx.is_formula(raw):
            ar, ac = anchor(rule)
            n = _num(self._eval(rule, raw, ar, ac))
        else:
            n = _number(raw, self.decimal, self.dmy)
        if n is None:
            return None
        if kind == "percent":
            return nums[0] + (nums[-1] - nums[0]) * n / 100
        if kind == "percentile":
            return percentile(nums, n / 100)
        return n

    # ---- cada tipo de regla: una función (fila, columna, valor) → resultado

    def _style_test(self, rule: Rule) -> Callable[[int, int, Value], bool]:
        t = rule.type
        if t == "cell":
            op = rule.op or "gt"
            first, second = self._operand(rule, rule.f1), self._operand(rule, rule.f2)

            def cell(r: int, c: int, v: Value) -> bool:
                if isinstance(v, xl.XlError):
                    return False
                a = first(r, c)
                if isinstance(a, xl.XlError):
                    return False
                if op in _TWO:
                    b = second(r, c)
                    if isinstance(b, xl.XlError):
                        return False
                    lo, hi = (a, b) if xl.compare(a, b) <= 0 else (b, a)
                    inside = xl.compare(v, lo) >= 0 and xl.compare(v, hi) <= 0
                    return inside if op == "between" else not inside
                k = xl.compare(v, a)
                return {"eq": k == 0, "ne": k != 0, "gt": k > 0, "lt": k < 0, "ge": k >= 0, "le": k <= 0}[op]

            return cell
        if t == "text":
            op = rule.op or "contains"
            needle_of = self._operand(rule, rule.f1) if fx.is_formula(rule.f1 or "") else None
            fixed = rule.f1 or ""

            def text_rule(r: int, c: int, v: Value) -> bool:
                needle: Value = needle_of(r, c) if needle_of else fixed
                if isinstance(v, xl.XlError) or isinstance(needle, xl.XlError):
                    return op == "not_contains"  # ESNOD(HALLAR(…)) es VERDADERO con un error
                hay = xl.to_text(v, self.settings)
                word = xl.to_text(needle, self.settings)
                if op in ("contains", "not_contains"):  # HALLAR: sin distinguir mayúsculas, con comodines * y ?
                    found = wildcard_regex(word).search(hay) is not None if word else True
                    return found if op == "contains" else not found
                if len(word) > len(hay):
                    return False
                part = hay[: len(word)] if op == "begins" else hay[len(hay) - len(word) :]
                return part.casefold() == word.casefold()

            return text_rule
        if t == "date":
            inside = date_check(rule.period or "today", self.today)

            def date_rule(r: int, c: int, v: Value) -> bool:
                if isinstance(v, bool | xl.XlError):
                    return False
                try:
                    n = xl.to_number(v, self.settings)
                except xl.XlError:
                    return False
                return inside(n)

            return date_rule
        if t in ("blanks", "no_blanks"):
            want = t == "blanks"

            def blank_rule(r: int, c: int, v: Value) -> bool:
                if isinstance(v, xl.XlError):
                    return False  # LARGO(ESPACIOS(#N/A)) es un error: no se aplica
                empty = v is BLANK or (isinstance(v, str) and not v.strip(" "))
                return empty == want

            return blank_rule
        if t == "errors":
            return lambda r, c, v: isinstance(v, xl.XlError)
        if t == "no_errors":
            return lambda r, c, v: not isinstance(v, xl.XlError)
        if t == "formula":
            formula = rule.f1 or "=FALSE"
            return lambda r, c, v: _true(self._eval(rule, formula, r, c))
        dom = domain(self.rc, self.sheet, rule, self.revision)
        if t in ("duplicate", "unique"):
            counts = dom.counts
            dup = t == "duplicate"

            def dup_rule(r: int, c: int, v: Value) -> bool:
                k = _key(v)
                if k is None:
                    return False
                return (counts.get(k, 0) > 1) == dup

            return dup_rule
        nums = dom.numbers
        if not nums:
            return lambda r, c, v: False
        if t == "top":
            n = rule.rank or 10
            k = max(1, len(nums) * n // 100) if rule.percent else min(n, len(nums))
            edge = nums[k - 1] if rule.bottom else nums[-k]
            if rule.bottom:
                return lambda r, c, v: (x := _num(v)) is not None and x <= edge
            return lambda r, c, v: (x := _num(v)) is not None and x >= edge
        # promedio (con desviaciones estándar: la de una muestra, como DESVEST.M)
        mean = math.fsum(nums) / len(nums)
        sd = math.sqrt(math.fsum((x - mean) ** 2 for x in nums) / (len(nums) - 1)) if len(nums) > 1 else 0.0
        edge = mean - rule.std_dev * sd if rule.below else mean + rule.std_dev * sd
        if rule.below:
            return lambda r, c, v: (x := _num(v)) is not None and (x <= edge if rule.equal else x < edge)
        return lambda r, c, v: (x := _num(v)) is not None and (x >= edge if rule.equal else x > edge)

    def _scale(self, rule: Rule) -> Callable[[float], str] | None:
        dom = domain(self.rc, self.sheet, rule, self.revision)
        if not dom.numbers or not rule.scale:
            return None
        stops: list[tuple[float, str]] = []
        for p in rule.scale:
            n = self._point(rule, p.kind, p.value, dom)
            if n is None:
                return None
            stops.append((n, p.color or "#FFFFFF"))
        for i in range(1, len(stops)):  # como Excel: un punto menor que el anterior se queda en el anterior
            if stops[i][0] < stops[i - 1][0]:
                stops[i] = (stops[i - 1][0], stops[i][1])

        def color(x: float) -> str:
            if x <= stops[0][0]:
                return stops[0][1]
            if x >= stops[-1][0]:
                return stops[-1][1]
            for (a, ca), (b, cb) in itertools.pairwise(stops):
                if a <= x <= b:
                    return ca if b == a else _mix(ca, cb, (x - a) / (b - a))
            return stops[-1][1]

        return color

    def _bar(self, rule: Rule) -> Callable[[float], dict[str, Any]] | None:
        dom = domain(self.rc, self.sheet, rule, self.revision)
        bar = rule.bar or Bar()
        nums = dom.numbers
        if not nums:
            return None
        lo = min(0.0, nums[0]) if bar.low.kind == "auto" else self._point(rule, bar.low.kind, bar.low.value, dom)
        hi = max(0.0, nums[-1]) if bar.high.kind == "auto" else self._point(rule, bar.high.kind, bar.high.value, dom)
        if lo is None or hi is None:
            return None
        if hi < lo:
            hi = lo

        def shape(x0: float, x1: float, x: float, ax: float | None) -> dict[str, Any]:
            out: dict[str, Any] = {
                "x0": round(max(0.0, min(1.0, x0)), 4),
                "x1": round(max(0.0, min(1.0, x1)), 4),
                "c": bar.negative if x < 0 else bar.color,
                "g": bar.gradient,
            }
            if ax is not None:
                out["ax"] = round(ax, 4)
            return out

        if bar.axis == "none" or lo >= 0:

            def linear(x: float) -> dict[str, Any]:
                f = (1.0 if x >= hi else 0.0) if hi == lo else (x - lo) / (hi - lo)
                return shape(0.0, f, x, None)

            return linear
        if bar.axis == "middle":
            span = max(-lo, hi, 1e-300)

            def middle(x: float) -> dict[str, Any]:
                part = 0.5 * min(abs(x), span) / span
                return shape(0.5, 0.5 + part, x, 0.5) if x >= 0 else shape(0.5 - part, 0.5, x, 0.5)

            return middle
        top = max(hi, 0.0)
        total = top - lo
        axis = -lo / total

        def automatic(x: float) -> dict[str, Any]:
            if x >= 0:
                return shape(axis, axis + min(x, top) / total, x, axis)
            return shape(axis - min(-x, -lo) / total, axis, x, axis)

        return automatic

    def _icon(self, rule: Rule) -> Callable[[float], int] | None:
        icons = rule.icons
        if icons is None:
            return None
        dom = domain(self.rc, self.sheet, rule, self.revision)
        if not dom.numbers:
            return None
        edges: list[tuple[float, bool]] = []
        for p in icons.points:
            n = self._point(rule, p.kind, p.value, dom)
            if n is None:
                return None
            edges.append((n, p.gte))
        n_icons = icon_count(icons.set)

        def pick(x: float) -> int:
            level = 0
            for i in range(len(edges) - 1, -1, -1):  # como Excel: desde el umbral más alto
                edge, gte = edges[i]
                if x >= edge if gte else x > edge:
                    level = i + 1
                    break
            return n_icons - 1 - level if icons.reverse else level

        return pick

    # ---- todas las reglas en las celdas que se ven

    def marks(self, rect: Rect) -> list[dict[str, Any]]:
        rules = [x for x in load(self.sheet.cond_formats) if any(p.intersects(rect) for p in rects(x))]
        cells: dict[tuple[int, int], _Cell] = {}
        for rule in rules:
            spots = sorted(
                {
                    (r, c)
                    for p in rects(rule)
                    if p.intersects(rect)
                    for r in range(max(p.r0, rect.r0), min(p.r1, rect.r1) + 1)
                    for c in range(max(p.c0, rect.c0), min(p.c1, rect.c1) + 1)
                }
            )
            live = [(r, c) for r, c in spots if not ((x := cells.get((r, c))) is not None and x.stopped)]
            if not live:
                continue
            self._apply(rule, live, cells)
        out = []
        for (r, c), cell in sorted(cells.items()):
            item: dict[str, Any] = {"r": r, "c": c}
            if cell.style:
                item["s"] = cell.style
            if cell.bar:
                item["bar"] = cell.bar
            if cell.icon:
                item["icon"] = cell.icon
            if cell.hide:
                item["hide"] = True
            if len(item) > 2:
                out.append(item)
        return out

    def _value(self, r: int, c: int) -> Value:
        return self.rc.value(self.sheet.id, r, c)

    def _apply(self, rule: Rule, spots: Iterable[tuple[int, int]], cells: dict[tuple[int, int], _Cell]) -> None:
        t = rule.type
        if t in STYLE_TYPES:
            test = self._style_test(rule)
            style = rule.style.model_dump(exclude_none=True) if rule.style else {}
            for r, c in spots:
                if not test(r, c, self._value(r, c)):
                    continue
                cell = cells.setdefault((r, c), _Cell())
                for k, v in style.items():
                    cell.style.setdefault(k, v)  # gana la regla de más prioridad
                if rule.stop:
                    cell.stopped = True
            return
        if t == "scale":
            color = self._scale(rule)
            if color is None:
                return
            for r, c in spots:
                x = _num(self._value(r, c))
                if x is not None:
                    cells.setdefault((r, c), _Cell()).style.setdefault("bg", color(x))
            return
        if t == "bar":
            draw = self._bar(rule)
            if draw is None:
                return
            for r, c in spots:
                x = _num(self._value(r, c))
                if x is None:
                    continue
                cell = cells.setdefault((r, c), _Cell())
                if cell.bar is None:
                    cell.bar = draw(x)
                    cell.hide = cell.hide or not (rule.bar or Bar()).show_value
            return
        pick = self._icon(rule)
        if pick is None or rule.icons is None:
            return
        for r, c in spots:
            x = _num(self._value(r, c))
            if x is None:
                continue
            cell = cells.setdefault((r, c), _Cell())
            if cell.icon is None:
                cell.icon = {"set": rule.icons.set, "i": pick(x)}
                cell.hide = cell.hide or not rule.icons.show_value


# --------------------------------------------------------------------------- reglas de una hoja


def _find(rules: list[Rule], rule_id: str) -> int:
    for i, rule in enumerate(rules):
        if rule.id == rule_id:
            return i
    raise ApiError(404, "cond_format.not_found", "Esa regla ya no existe (quizá alguien la cambió).")


def _placed(spec: RuleSpec, cells: list[Rect], at: tuple[int, int], rule_id: str, decimal: str) -> Rule:
    """La regla `spec` (con sus fórmulas escritas desde la celda `at`) en esas celdas."""
    base = Rule(**spec.model_dump(), id=rule_id, ranges=[[at[0], at[1], at[0], at[1]]])
    placed = with_ranges(base, cells, decimal)
    assert placed is not None
    return placed


def add(rules: list[Rule], spec: RuleSpec, cells: list[Rect], at: tuple[int, int], decimal: str) -> list[Rule]:
    """Nueva regla: como en Excel, con la prioridad más alta (la primera de la lista)."""
    return [_placed(spec, cells, at, new_id(), decimal), *rules]


def edit(
    rules: list[Rule],
    rule_id: str,
    spec: RuleSpec | None,
    cells: list[Rect] | None,
    at: tuple[int, int] | None,
    decimal: str,
) -> list[Rule]:
    """Cambia lo que hace una regla (`spec`, con sus fórmulas escritas desde `at`) o sus celdas («Se aplica a»).
    Sin `spec`, la regla sigue haciendo lo mismo en sus nuevas celdas (sus fórmulas se mueven con su ancla)."""
    i = _find(rules, rule_id)
    old = rules[i]
    if spec is not None:
        where = cells or rects(old)
        new = _placed(spec, where, at or (where[0].r0, where[0].c0), rule_id, decimal)
    else:
        moved = with_ranges(old, cells or rects(old), decimal)
        assert moved is not None
        new = moved
    return [*rules[:i], new, *rules[i + 1 :]]


def delete(rules: list[Rule], ids: list[str]) -> list[Rule]:
    for rule_id in ids:
        _find(rules, rule_id)
    gone = set(ids)
    return [r for r in rules if r.id not in gone]


def move(rules: list[Rule], rule_id: str, position: int) -> list[Rule]:
    """Sube o baja la prioridad de una regla (`position`: su lugar en la lista, 0 = la primera)."""
    i = _find(rules, rule_id)
    rest = [*rules[:i], *rules[i + 1 :]]
    k = max(0, min(position, len(rest)))
    return [*rest[:k], rules[i], *rest[k:]]


def _clip(x: Rect, box: Rect) -> Rect:
    return Rect(max(x.r0, box.r0), max(x.c0, box.c0), min(x.r1, box.r1), min(x.c1, box.c1))


def _insert_in_order(target: list[Rule], new_rules: list[Rule], decimal: str, mergeable: bool) -> list[Rule]:
    """Pone las reglas nuevas en la lista sin cambiar su orden entre ellas: cada una se suma a una regla igual que esté
    después de la anterior (así rellenar una celda no crea una regla por celda) o se pone justo después."""
    out = list(target)
    pointer = -1
    for rule in new_rules:
        idx = (
            next((i for i in range(pointer + 1, len(out)) if same_effect(out[i], rule, decimal)), None)
            if mergeable
            else None
        )
        if idx is not None:
            joined = with_ranges(out[idx], [*rects(out[idx]), *rects(rule)], decimal)
            assert joined is not None
            out[idx] = joined
            pointer = idx
        else:
            out.insert(pointer + 1, rule)
            pointer += 1
    return out


def paste_copy(
    target: list[Rule],
    source: list[Rule],
    src: Rect,
    dst: Rect,
    h: int,
    w: int,
    transpose: bool,
    decimal: str,
) -> list[Rule]:
    """Pegar (todo o formatos), el pincel de formato y rellenar: las celdas pegadas pierden su formato condicional y
    reciben el de las copiadas, como en Excel. Cada regla copiada vale en todas las celdas pegadas (también al repetir
    el patrón), y si ya había una igual, se le suman."""
    out = clear(target, [dst], decimal)
    copies: list[Rule] = []
    for rule in source:
        cells: list[Rect] = []
        for x in (_clip(p, src) for p in rects(rule) if p.intersects(src)):
            for tr in range(0, dst.rows, h):
                for tc in range(0, dst.cols, w):
                    a0, b0, a1, b1 = x.r0 - src.r0, x.c0 - src.c0, x.r1 - src.r0, x.c1 - src.c0
                    if transpose:
                        a0, b0, a1, b1 = b0, a0, b1, a1
                    r0, c0 = dst.r0 + tr + a0, dst.c0 + tc + b0
                    if r0 > dst.r1 or c0 > dst.c1:
                        continue
                    cells.append(Rect(r0, c0, min(dst.r0 + tr + a1, dst.r1), min(dst.c0 + tc + b1, dst.c1)))
        if cells:
            copied = with_ranges(rule, cells, decimal)
            assert copied is not None
            copies.append(copied.model_copy(update={"id": new_id()}))
    return _insert_in_order(out, copies, decimal, mergeable=True)


def _moved_parts(rule: Rule, src: Rect, dst: Rect, follow: rw.Adjust, decimal: str) -> list[Rule]:
    """Las partes de una regla que se mueven con el bloque cortado: cada una vista desde su lugar de antes, con las
    referencias de una fórmula movida, y puesta en su nuevo lugar. Las partes iguales quedan en una sola regla."""
    dr, dc = dst.r0 - src.r0, dst.c0 - src.c0
    out: list[Rule] = []
    for x in (_clip(p, src) for p in rects(rule) if p.intersects(src)):
        here = with_ranges(rule, [x], decimal)
        assert here is not None
        placed = here.map_formulas(lambda f: rw.rewrite(f, decimal, follow))
        placed = placed.model_copy(update={"ranges": [[x.r0 + dr, x.c0 + dc, x.r1 + dr, x.c1 + dc]]})
        for i, prev in enumerate(out):
            if same(prev, placed, decimal, frozenset({"id"})):
                joined = with_ranges(prev, [*rects(prev), *rects(placed)], decimal)
                assert joined is not None
                out[i] = joined
                break
        else:
            out.append(placed)
    return out


def cut_within(
    current: list[Rule], original: list[Rule], src: Rect, dst: Rect, follow: rw.Adjust, decimal: str
) -> list[Rule]:
    """Cortar y pegar en la misma hoja: cada regla sigue a sus celdas y conserva su lugar en la lista (y las que
    comparan con el resto de sus celdas siguen comparando con las mismas). Las celdas de destino pierden su formato
    condicional. `current`: las reglas ya con las fórmulas que leían el bloque siguiéndolo; `original`: como estaban
    (de ahí salen las partes que se mueven)."""
    before = {r.id: r for r in original}
    out: list[Rule] = []
    for rule in current:
        rest = clear([rule], [src, dst], decimal)
        old = before.get(rule.id)
        parts = _moved_parts(old, src, dst, follow, decimal) if old is not None else []
        if rest:
            keep, extra = rest[0], []
            for part in parts:
                if same(keep, part, decimal, frozenset({"id"})):
                    joined = with_ranges(keep, [*rects(keep), *rects(part)], decimal)
                    assert joined is not None
                    keep = joined
                else:
                    extra.append(part.model_copy(update={"id": new_id()}))
            out += [keep, *extra]
        elif parts:
            first, *others = parts
            out += [first.model_copy(update={"id": rule.id}), *(x.model_copy(update={"id": new_id()}) for x in others)]
    return out


def paste_moved(
    target: list[Rule], original: list[Rule], src: Rect, dst: Rect, follow: rw.Adjust, decimal: str
) -> list[Rule]:
    """Cortar y pegar en otra hoja: las celdas de destino pierden su formato condicional y reciben las reglas de las
    celdas movidas (como reglas nuevas de esa hoja, en el mismo orden)."""
    out = clear(target, [dst], decimal)
    moved = [
        part.model_copy(update={"id": new_id()})
        for rule in original
        for part in _moved_parts(rule, src, dst, follow, decimal)
    ]
    return _insert_in_order(out, moved, decimal, mergeable=False)
