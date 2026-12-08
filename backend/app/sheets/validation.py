"""Validación de datos (Datos → Validación de datos), como Excel.

Cada hoja guarda sus reglas en `workbook_sheets.validations`: una lista de reglas, cada una con los rangos donde vale.
Una celda tiene a lo sumo una regla: poner otra en una celda le quita la que tenía, como en Excel.

Las fórmulas de una regla (`f1` y `f2` cuando empiezan con «=») están escritas como si estuvieran en la primera celda
de la regla (el «ancla»: la esquina superior izquierda de su primer rango, igual que en los archivos de Excel). En otra
celda de la regla, sus referencias relativas se mueven lo mismo que al copiar una fórmula (dando la vuelta a la hoja,
como Excel: desde A1, «la celda de arriba» es la de la última fila). Sin «=», `f1` y `f2` son valores tal como se
escribieron: números, fechas u horas, o, en una lista, sus elementos separados por el separador de argumentos del
libro («,» o, con coma decimal, «;»).

Como en Excel, solo se revisa lo que se escribe en una celda (`set_cells` con `validate`): pegar, rellenar,
reemplazar, ordenar o importar no revisan, y «Rodear con un círculo datos no válidos» busca después las celdas con
datos que no cumplen su regla.
"""

from dataclasses import replace
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import text

from app.errors import ApiError
from app.sheets import display, filtering, values
from app.sheets.calc import lexer as fx
from app.sheets.calc import rewrite as rw
from app.sheets.calc import xl
from app.sheets.calc.evaluator import Evaluator, RefValue, Result
from app.sheets.calc.lexer import Ref
from app.sheets.calc.parser import ParseError
from app.sheets.calc.parser import parse as parse_strict
from app.sheets.calc.xl import BLANK, Area, Value
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect

if TYPE_CHECKING:
    from app.models import WorkbookSheet
    from app.sheets.calc.engine import Recalc

Kind = Literal["any", "whole", "decimal", "list", "date", "time", "length", "custom"]
Operator = Literal["between", "not_between", "eq", "ne", "gt", "lt", "ge", "le"]
Style = Literal["stop", "warning", "information"]

MAX_RULES = 500  # reglas por hoja
MAX_RANGES = 2_000  # rangos por hoja, sumando los de todas sus reglas (viajan con la hoja en cada respuesta)
MAX_FORMULA = 8_192
MAX_LIST_TEXT = 255  # lista escrita a mano: el mismo máximo que Excel (más larga, Excel no abre el archivo)
MAX_CHOICES = 10_000  # elementos que muestra la lista desplegable
MAX_SCAN = 50_000  # celdas con datos que revisa «Rodear con un círculo datos no válidos»
MAX_INVALID = 1_000  # celdas que marca (Excel marca 255)
DEFAULT_ERROR = "Este valor no coincide con las restricciones de validación de datos definidas para esta celda."


class Choice(NamedTuple):
    """Un elemento de la lista desplegable: lo que se ve y lo que se escribe en la celda al elegirlo."""

    text: str
    input: str


_BOUNDED = {"whole", "decimal", "date", "time", "length"}
_TWO = {"between", "not_between"}


class RuleSpec(BaseModel):
    """Lo que se elige en el cuadro de diálogo: Configuración, Mensaje de entrada y Mensaje de error."""

    model_config = ConfigDict(extra="forbid")
    kind: Kind = "any"
    op: Operator = "between"
    f1: str | None = Field(default=None, max_length=MAX_FORMULA)
    f2: str | None = Field(default=None, max_length=MAX_FORMULA)
    allow_blank: bool = True  # «Omitir blancos»
    dropdown: bool = True  # «Celda con lista desplegable» (solo listas)
    show_input: bool = True
    input_title: str | None = Field(default=None, max_length=32)
    input_message: str | None = Field(default=None, max_length=255)
    show_error: bool = True  # sin el mensaje de error, Excel acepta cualquier valor
    error_style: Style = "stop"
    error_title: str | None = Field(default=None, max_length=32)
    error_message: str | None = Field(default=None, max_length=225)


class Rule(RuleSpec):
    """Una regla con las celdas donde vale (rangos [fila, columna, fila final, columna final])."""

    ranges: list[list[int]] = Field(min_length=1, max_length=MAX_RANGES)

    @field_validator("ranges")
    @classmethod
    def _ranges(cls, v: list[list[int]]) -> list[list[int]]:
        for x in v:
            if len(x) != 4:
                raise ValueError("un rango son 4 números")
            r0, c0, r1, c1 = x
            if not (0 <= r0 <= r1 < MAX_ROWS and 0 <= c0 <= c1 < MAX_COLS):
                raise ValueError("rango inválido")
        return v


SPEC_FIELDS = tuple(RuleSpec.model_fields)


def load(raw: list[dict[str, Any]] | None) -> list[Rule]:
    out = []
    for item in raw or []:
        try:
            out.append(Rule.model_validate(item))
        except ValidationError:
            continue  # lo guardado ya pasó por aquí; nunca debería ocurrir
    return out


def dump(rules: list[Rule]) -> list[dict[str, Any]]:
    return [r.model_dump(mode="json") for r in rules]


def _limit(code: str, message: str, **extra: Any) -> ApiError:
    return ApiError(422, code, message, extra or None)


def check_limits(rules: list[Rule]) -> None:
    if len(rules) > MAX_RULES or sum(len(r.ranges) for r in rules) > MAX_RANGES:
        raise _limit(
            "sheet.validation_too_complex",
            "La hoja tiene demasiadas reglas de validación de datos (o demasiado repartidas).",
            limit=MAX_RULES,
        )


def list_separator(decimal: str) -> str:
    return ";" if decimal == "," else ","


# --------------------------------------------------------------------------- rangos


def rects(rule: Rule) -> list[Rect]:
    return [Rect(*x) for x in rule.ranges]


def anchor(rule: Rule) -> tuple[int, int]:
    return rule.ranges[0][0], rule.ranges[0][1]


def subtract(a: Rect, hole: Rect) -> list[Rect]:
    """Lo que queda de `a` sin `hole` (hasta cuatro rectángulos)."""
    if not a.intersects(hole):
        return [a]
    out = []
    if a.r0 < hole.r0:
        out.append(Rect(a.r0, a.c0, hole.r0 - 1, a.c1))
    if a.r1 > hole.r1:
        out.append(Rect(hole.r1 + 1, a.c0, a.r1, a.c1))
    r0, r1 = max(a.r0, hole.r0), min(a.r1, hole.r1)
    if a.c0 < hole.c0:
        out.append(Rect(r0, a.c0, r1, hole.c0 - 1))
    if a.c1 > hole.c1:
        out.append(Rect(r0, hole.c1 + 1, r1, a.c1))
    return out


def coalesce(items: list[Rect]) -> list[Rect]:
    """Une los rangos que se tocan formando un rectángulo (A1:A5 + A6:A9 → A1:A9) y los ordena por su primera celda.
    Así la regla de una celda que se rellena hacia abajo sigue siendo un solo rango, como en Excel."""
    current = sorted(set(items), key=lambda x: (x.r0, x.c0, x.r1, x.c1))
    while True:
        down: list[Rect] = []
        for x in sorted(current, key=lambda x: (x.c0, x.c1, x.r0)):
            last = down[-1] if down else None
            if last is not None and (last.c0, last.c1) == (x.c0, x.c1) and x.r0 <= last.r1 + 1:
                down[-1] = Rect(last.r0, last.c0, max(last.r1, x.r1), last.c1)
            else:
                down.append(x)
        across: list[Rect] = []
        for x in sorted(down, key=lambda x: (x.r0, x.r1, x.c0)):
            last = across[-1] if across else None
            if last is not None and (last.r0, last.r1) == (x.r0, x.r1) and x.c0 <= last.c1 + 1:
                across[-1] = Rect(last.r0, last.c0, last.r1, max(last.c1, x.c1))
            else:
                across.append(x)
        if len(across) == len(current):
            return sorted(across, key=lambda x: (x.r0, x.c0))
        current = across


# --------------------------------------------------------------------------- fórmulas de la regla


def _wrap(dr: int, dc: int) -> rw.Adjust:
    """Mueve las partes relativas dando la vuelta a la hoja (lo que hace Excel con las fórmulas de la validación)."""

    def fn(ref: Ref) -> Ref | None:
        return replace(
            ref,
            r0=ref.r0 if ref.r0 is None or ref.ar0 else (ref.r0 + dr) % MAX_ROWS,
            r1=ref.r1 if ref.r1 is None or ref.ar1 else (ref.r1 + dr) % MAX_ROWS,
            c0=ref.c0 if ref.c0 is None or ref.ac0 else (ref.c0 + dc) % MAX_COLS,
            c1=ref.c1 if ref.c1 is None or ref.ac1 else (ref.c1 + dc) % MAX_COLS,
        )

    return fn


def rebase(formula: str | None, dr: int, dc: int, decimal: str) -> str | None:
    """La fórmula escrita `dr` filas y `dc` columnas más allá (los valores sin «=» no cambian)."""
    if formula is None or (dr == 0 and dc == 0) or not fx.is_formula(formula):
        return formula
    return rw.rewrite(formula, decimal, _wrap(dr, dc))


def at_cell(rule: Rule, formula: str | None, r: int, c: int, decimal: str) -> str | None:
    """Una fórmula de la regla escrita desde la celda (r, c), como la muestra Excel con esa celda activa."""
    ar, ac = anchor(rule)
    return rebase(formula, r - ar, c - ac, decimal)


def with_ranges(rule: Rule, items: list[Rect], decimal: str) -> Rule | None:
    """La misma regla en otras celdas (None si no le queda ninguna): sus fórmulas se reescriben desde su nueva ancla
    para que cada celda siga validándose igual."""
    if not items:
        return None
    ordered = coalesce(items)
    (ar, ac), (nr, nc) = anchor(rule), (ordered[0].r0, ordered[0].c0)
    return rule.model_copy(
        update={
            "ranges": [x.to_list() for x in ordered],
            "f1": rebase(rule.f1, nr - ar, nc - ac, decimal),
            "f2": rebase(rule.f2, nr - ar, nc - ac, decimal),
        }
    )


def rewrite(rules: list[Rule], adjust: rw.Adjust, decimal: str) -> list[Rule]:
    """Ajusta las referencias de las fórmulas de las reglas (hojas renombradas o eliminadas, filas insertadas…)."""
    out = []
    for rule in rules:
        f1 = rw.rewrite(rule.f1, decimal, adjust) if rule.f1 and fx.is_formula(rule.f1) else rule.f1
        f2 = rw.rewrite(rule.f2, decimal, adjust) if rule.f2 and fx.is_formula(rule.f2) else rule.f2
        out.append(rule if (f1, f2) == (rule.f1, rule.f2) else rule.model_copy(update={"f1": f1, "f2": f2}))
    return out


# --------------------------------------------------------------------------- reglas de una hoja


def rule_at(rules: list[Rule], r: int, c: int) -> Rule | None:
    for rule in rules:
        if any(x[0] <= r <= x[2] and x[1] <= c <= x[3] for x in rule.ranges):
            return rule
    return None


def same(a: Rule, b: Rule, decimal: str) -> bool:
    """Si dos reglas validan igual (mismas opciones y mismas fórmulas, vistas desde la misma celda)."""
    if any(getattr(a, k) != getattr(b, k) for k in SPEC_FIELDS if k not in ("f1", "f2")):
        return False
    (ar, ac), (br, bc) = anchor(a), anchor(b)
    return rebase(b.f1, ar - br, ac - bc, decimal) == a.f1 and rebase(b.f2, ar - br, ac - bc, decimal) == a.f2


def clear(rules: list[Rule], holes: list[Rect], decimal: str) -> list[Rule]:
    """Quita esas celdas de las reglas (las que se quedan sin celdas desaparecen)."""
    out = []
    for rule in rules:
        pieces = rects(rule)
        if not any(p.intersects(h) for p in pieces for h in holes):
            out.append(rule)
            continue
        for hole in holes:
            pieces = [part for p in pieces for part in subtract(p, hole)]
        kept = with_ranges(rule, pieces, decimal)
        if kept is not None:
            out.append(kept)
    return out


def add(rules: list[Rule], rule: Rule, decimal: str) -> list[Rule]:
    """Agrega una regla en celdas que ya no tienen otra. Si ya hay una que valida igual, se le suman sus celdas (así
    rellenar o copiar una celda validada no crea una regla por celda)."""
    for i, other in enumerate(rules):
        if same(other, rule, decimal):
            merged = with_ranges(other, [*rects(other), *rects(rule)], decimal)
            assert merged is not None
            return [*rules[:i], merged, *rules[i + 1 :]]
    return [*rules, rule]


def assign(
    rules: list[Rule], cells: list[Rect], spec: RuleSpec | None, at: tuple[int, int], decimal: str
) -> list[Rule]:
    """Pone la regla `spec` (con sus fórmulas escritas desde la celda `at`) en esas celdas; None la quita."""
    out = clear(rules, cells, decimal)
    if spec is None:
        return out
    base = Rule(**spec.model_dump(), ranges=[[at[0], at[1], at[0], at[1]]])
    placed = with_ranges(base, cells, decimal)
    assert placed is not None
    return add(out, placed, decimal)


# --------------------------------------------------------------------------- lo que se escribe en el cuadro


def _parsed_number(raw: str, decimal: str, dmy: bool) -> float | None:
    parsed = values.parse_input(raw, decimal=decimal, dmy=dmy)
    if parsed.value and parsed.value.get("t") == "n":
        return float(parsed.value["v"])
    return None


def _formula(raw: str, decimal: str, field: str) -> str:
    out = fx.normalize(raw if raw.startswith("=") else "=" + raw, decimal)
    try:
        parse_strict(out, decimal)
    except ParseError as e:
        raise _limit("validation.invalid_formula", "La fórmula de la validación tiene un error.", field=field) from e
    return out


def clean(spec: RuleSpec, decimal: str, dmy: bool) -> RuleSpec:
    """Revisa y normaliza la regla del cuadro de diálogo (como Excel al pulsar «Aceptar»)."""
    data = spec.model_dump()
    for key in ("f1", "f2", "input_title", "input_message", "error_title", "error_message"):
        v = data[key]
        data[key] = v.strip() if isinstance(v, str) and v.strip() else None
    kind = spec.kind
    if kind == "any":
        data["f1"] = data["f2"] = None
        return RuleSpec(**data)
    if kind not in _BOUNDED or spec.op not in _TWO:
        data["f2"] = None
    fields = ["f1", "f2"] if kind in _BOUNDED and spec.op in _TWO else ["f1"]
    for field in fields:
        if data[field] is None:
            raise _limit("validation.missing_value", "Falta un valor de la validación.", field=field)
    if kind == "custom":
        data["f1"] = _formula(data["f1"], decimal, "f1")
    elif kind == "list":
        source = data["f1"]
        if fx.is_formula(source):
            data["f1"] = _formula(source, decimal, "f1")
            ref = _single_ref(data["f1"], decimal)
            many_rows = ref is not None and (ref.r0 is None or ref.r0 != ref.r1)
            many_cols = ref is not None and (ref.c0 is None or ref.c0 != ref.c1)
            if many_rows and many_cols:
                raise _limit(
                    "validation.list_source",
                    "El origen de la lista debe ser una lista delimitada o una referencia a una sola fila o columna.",
                    field="f1",
                )
        else:
            if len(source) > MAX_LIST_TEXT:
                raise _limit(
                    "validation.list_too_long",
                    "La lista escrita puede tener hasta 255 caracteres; para más, escribe los elementos en celdas.",
                    field="f1",
                    limit=MAX_LIST_TEXT,
                )
            if not split_list(source, decimal):
                raise _limit("validation.missing_value", "Falta un valor de la validación.", field="f1")
    else:
        numbers: dict[str, float] = {}
        for field in fields:
            raw = data[field]
            if fx.is_formula(raw):
                data[field] = _formula(raw, decimal, field)
                continue
            n = _parsed_number(raw, decimal, dmy)
            if n is None or (kind in ("whole", "length") and not n.is_integer()) or (kind == "length" and n < 0):
                raise _limit("validation.invalid_value", "El valor de la validación no es válido.", field=field)
            numbers[field] = n
        if len(numbers) == 2 and numbers["f1"] > numbers["f2"]:
            raise _limit("validation.min_max", "El máximo debe ser mayor o igual que el mínimo.", field="f2")
    return RuleSpec(**data)


def _single_ref(formula: str, decimal: str) -> Ref | None:
    """La referencia, si la fórmula es solo eso (=$A$1:$A$9 o =Hoja2!A1:F1)."""
    tokens = [t for t in fx.tokenize(formula[1:], decimal) if t.kind != "ws"]
    return tokens[0].ref if len(tokens) == 1 and tokens[0].kind == "ref" else None


def split_list(source: str, decimal: str) -> list[str]:
    """Los elementos de una lista escrita a mano (sin los espacios de los lados ni los vacíos)."""
    return [x.strip() for x in source.split(list_separator(decimal)) if x.strip()]


# --------------------------------------------------------------------------- revisar valores


def _same_value(a: Value, b: Value, settings: dict[str, Any]) -> bool:
    """Si un valor está en la lista: igual con las reglas de Excel (sin distinguir mayúsculas) o, entre un número y un
    texto, si se escriben igual («10» escrito como texto está en la lista 10, 20, 30)."""
    if isinstance(a, xl.XlError) or isinstance(b, xl.XlError) or a is BLANK or b is BLANK:
        return False
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, str) == isinstance(b, str):
        return xl.compare(a, b) == 0
    return xl.to_text(a, settings).casefold() == xl.to_text(b, settings).casefold()


def _compare(op: str, n: float, lo: float, hi: float | None) -> bool:
    a = xl.compare(n, lo)
    if op in _TWO:
        assert hi is not None
        inside = a >= 0 and xl.compare(n, hi) <= 0
        return inside if op == "between" else not inside
    return {"eq": a == 0, "ne": a != 0, "gt": a > 0, "lt": a < 0, "ge": a >= 0, "le": a <= 0}[op]


class Checker:
    """Revisa valores contra las reglas de una hoja, con el motor de cálculo para las fórmulas de las reglas."""

    def __init__(self, rc: "Recalc", sheet: "WorkbookSheet") -> None:
        self.rc = rc
        self.sheet = sheet
        self.settings = filtering.full(rc.settings)
        self.decimal = str(self.settings["decimal"])
        self.dmy = bool(self.settings["dmy"])
        self._lists: dict[str, list[Value]] = {}
        rc.prepare()

    def _result(self, rule: Rule, formula: str, r: int, c: int) -> tuple[Evaluator, Result]:
        """Evalúa una fórmula de la regla en la celda (r, c): el evaluador y el resultado (una referencia queda como
        referencia, para las listas)."""
        node = self.rc.parse(at_cell(rule, formula, r, c, self.decimal) or "")
        ev = self.rc.evaluator(self.sheet.id, r, c)
        if node is None:
            return ev, xl.XlError(fx.PARSE_ERROR)
        try:
            return ev, ev.eval(node)
        except RecursionError:
            return ev, xl.NUM

    def _scalar(self, rule: Rule, formula: str, r: int, c: int) -> Value:
        ev, res = self._result(rule, formula, r, c)
        try:
            return ev.scalar(res)
        except xl.XlError as e:
            return e

    def _bound(self, rule: Rule, raw: str | None, r: int, c: int) -> float | Any:
        """Un límite: número, BLANK (la fórmula lee una celda vacía) o None si no sirve (texto o error)."""
        if raw is None:
            return None
        if fx.is_formula(raw):
            v = self._scalar(rule, raw, r, c)
            if v is BLANK:
                return BLANK
            return float(v) if isinstance(v, float | int) and not isinstance(v, bool) else None
        return _parsed_number(raw, self.decimal, self.dmy)

    def items(self, rule: Rule, r: int, c: int) -> list[Value]:
        """Los valores de la lista (los vacíos no cuentan)."""
        source = rule.f1 or ""
        if not fx.is_formula(source):
            out: list[Value] = []
            for item in split_list(source, self.decimal):
                typed = values.parse_input(item, decimal=self.decimal, dmy=self.dmy).value
                out.append(xl.from_typed(typed) if typed else item)
            return out
        key = at_cell(rule, source, r, c, self.decimal) or ""
        if key not in self._lists:
            ev, res = self._result(rule, source, r, c)
            if isinstance(res, xl.XlError):
                found: list[Value] = []
            elif isinstance(res, RefValue | Area):
                try:
                    found = list(ev.area(res).values())
                except xl.XlError:
                    found = []
            else:
                one = ev.scalar(res)
                found = [] if one is BLANK else [one]
            self._lists[key] = found
        return self._lists[key]

    def valid(self, rule: Rule, value: Value, r: int, c: int) -> bool:
        if rule.kind == "any":
            return True
        if value is BLANK or value == "":
            return rule.allow_blank
        if isinstance(value, xl.XlError):
            return False
        if rule.kind == "custom":
            res = self._scalar(rule, rule.f1 or "", r, c)
            return res is True or (isinstance(res, float | int) and not isinstance(res, bool) and res != 0)
        if rule.kind == "list":
            return any(_same_value(value, item, self.settings) for item in self.items(rule, r, c))
        if rule.kind == "length":
            n = float(len(xl.to_text(value, self.settings)))
        elif isinstance(value, bool) or not isinstance(value, float | int):
            return False
        else:
            n = float(value)
            if rule.kind == "whole" and not n.is_integer():
                return False
        lo = self._bound(rule, rule.f1, r, c)
        hi = self._bound(rule, rule.f2, r, c) if rule.op in _TWO else 0.0
        if lo is BLANK or hi is BLANK:  # como Excel: con «Omitir blancos», un límite que lee una celda vacía no limita
            if rule.allow_blank:
                return True
            lo, hi = (0.0 if lo is BLANK else lo), (0.0 if hi is BLANK else hi)
        if lo is None or hi is None:
            return False
        return _compare(rule.op, n, lo, hi if rule.op in _TWO else None)

    def choices(self, rule: Rule, r: int, c: int) -> tuple[list[Choice], bool]:
        """Lo que muestra la lista desplegable, tal como se ve en las celdas de origen (con su formato). Como en Excel,
        las celdas vacías del origen también aparecen (salvo las del final). Cada elemento trae lo que se escribe en
        la celda al elegirlo: lo que se ve si al escribirlo da el mismo valor y, si no (un texto como «001», un número
        con menos decimales a la vista), el valor exacto, para que lo elegido siempre esté en la lista."""
        source = rule.f1 or ""
        if not fx.is_formula(source):
            return [Choice(x, x) for x in split_list(source, self.decimal)], False
        ev, res = self._result(rule, source, r, c)
        if isinstance(res, RefValue):
            return self._ref_choices(res)
        if isinstance(res, Area):
            out = [self._choice(xl.to_typed(v), None) for v in res.values()]
            return out[:MAX_CHOICES], len(out) > MAX_CHOICES
        if isinstance(res, xl.XlError) or res is BLANK:
            return [], False
        try:
            v = ev.scalar(res)
        except xl.XlError:
            return [], False
        return ([self._choice(xl.to_typed(v), None)] if v is not BLANK else []), False

    def _choice(self, value: dict[str, Any] | None, nf: str | None) -> Choice:
        shown = display.display(value, nf, self.settings)
        if value is None or values.parse_input(shown, decimal=self.decimal, dmy=self.dmy).value == value:
            return Choice(shown, shown)
        return Choice(shown, values.value_to_input(value, decimal=self.decimal, dmy=self.dmy) or "")

    def _ref_choices(self, ref: RefValue) -> tuple[list[Choice], bool]:
        sheet = self.rc.sheet_named(ref.sheet)
        if sheet is None:
            return [], False
        rows = self.rc.db.execute(
            text(
                "SELECT row, col, value, style FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 "
                "AND col BETWEEN :c0 AND :c1 AND value IS NOT NULL ORDER BY row, col LIMIT :lim"
            ),
            {"s": sheet.id, "r0": ref.r0, "r1": ref.r1, "c0": ref.c0, "c1": ref.c1, "lim": MAX_CHOICES + 1},
        ).all()
        shown = {(x.row, x.col): self._choice(x.value, (x.style or {}).get("nf")) for x in rows}
        if not shown:
            return [], False
        last_r = max(r for r, _ in shown)
        last_c = max(c for _, c in shown)
        empty = Choice("", "")
        out: list[Choice] = []
        for i in range(ref.r0, last_r + 1):
            for j in range(ref.c0, (last_c if i == last_r else ref.c1) + 1):
                out.append(shown.get((i, j), empty))
                if len(out) > MAX_CHOICES:
                    return out[:MAX_CHOICES], True
        return out, len(rows) > MAX_CHOICES
