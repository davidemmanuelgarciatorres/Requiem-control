"""«Evaluar fórmula» (Fórmulas → Auditoría de fórmulas): los pasos con los que se calcula una fórmula.

Cada paso subraya la parte que se calcula a continuación y trae su valor; el texto del paso siguiente ya la lleva
sustituida, como el cuadro de Excel. El orden es el de Excel: de izquierda a derecha y de dentro hacia fuera.
- Una referencia a una celda se cambia por su valor (una celda vacía muestra 0, como en Excel). Un rango de varias
  celdas se queda escrito hasta que lo usa su función.
- Los argumentos que una función lee como referencia (FILA(A5), el rango de SUMAR.SI, la tabla de BUSCARV…) se quedan
  escritos: su valor no es lo que la función usa.
- SI, SI.ERROR, SI.ND y ELEGIR solo muestran la rama que se usa; SI.CONJUNTO y CAMBIAR, su primer argumento.
Cada parte se calcula con el mismo evaluador que la celda, así que su valor es el que usa la fórmula (salvo ALEATORIO y
ALEATORIO.ENTRE, que cambian cada vez que se calculan).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.sheets.calc import xl
from app.sheets.calc.evaluator import MISSING, Evaluator, RefValue, Result
from app.sheets.calc.functions import lookup
from app.sheets.calc.lexer import PARSE_ERROR, quote_sheet
from app.sheets.calc.parser import (
    Binary,
    Call,
    Missing,
    Name,
    Node,
    Num,
    ParseError,
    Percent,
    RefN,
    Spans,
    SRefN,
    Unary,
    calls_in,
    parse,
)
from app.sheets.calc.xl import BLANK, Area, Value, XlError
from app.sheets.refs import col_letters

MAX_STEPS = 500
MAX_ARRAY_SHOWN = 20  # valores que se muestran de una matriz intermedia
RANDOM = frozenset({"RAND", "RANDBETWEEN"})


def _every(i: int) -> bool:
    return True


def _first(i: int) -> bool:
    return i == 0


def _second(i: int) -> bool:
    return i == 1


def _ranges_ifs(i: int) -> bool:  # SUMAR.SI.CONJUNTO(rango_suma; rango1; criterio1; rango2; criterio2…)
    return i == 0 or i % 2 == 1


def _ranges_countifs(i: int) -> bool:  # CONTAR.SI.CONJUNTO(rango1; criterio1; rango2; criterio2…)
    return i % 2 == 0


# Argumentos que la función lee como referencia (por su posición, desde 0).
REF_ARGS: dict[str, Callable[[int], bool]] = {
    "ROW": _every,
    "COLUMN": _every,
    "ROWS": _every,
    "COLUMNS": _every,
    "ISREF": _every,
    "ISFORMULA": _every,
    "COUNTBLANK": _every,
    "OFFSET": _first,
    "INDEX": _first,
    "SUBTOTAL": lambda i: i >= 1,
    "SUMIF": lambda i: i in (0, 2),
    "AVERAGEIF": lambda i: i in (0, 2),
    "COUNTIF": _first,
    "SUMIFS": _ranges_ifs,
    "AVERAGEIFS": _ranges_ifs,
    "MAXIFS": _ranges_ifs,
    "MINIFS": _ranges_ifs,
    "COUNTIFS": _ranges_countifs,
    "VLOOKUP": _second,
    "HLOOKUP": _second,
    "MATCH": _second,
    "XMATCH": _second,
    "XLOOKUP": lambda i: i in (1, 2),
    "LOOKUP": lambda i: i in (1, 2),
    **{name: (lambda i: i in (0, 2)) for name in ("DSUM", "DAVERAGE", "DCOUNT", "DCOUNTA", "DMAX", "DMIN", "DGET")},
}


@dataclass(frozen=True)
class Shown:
    text: str  # como se escribiría en la fórmula: 5, "abc", VERDADERO, #DIV/0!, B2:B9
    kind: str  # number | text | bool | error | blank | ref | array


@dataclass(frozen=True)
class Step:
    text: str  # la fórmula como va, con «=»
    start: int  # la parte que se calcula ahora: text[start:end]
    end: int
    value: Shown
    cell: tuple[str, int, int] | None  # la celda (hoja, fila, columna) con fórmula a la que se puede entrar

    def out(self, sheet_id: Callable[[str], str | None]) -> dict[str, Any]:
        cell = None
        if self.cell is not None and (sid := sheet_id(self.cell[0])) is not None:
            cell = {"sheet": sid, "name": self.cell[0], "r": self.cell[1], "c": self.cell[2]}
        return {
            "text": self.text,
            "start": self.start,
            "end": self.end,
            "value": self.value.text,
            "kind": self.value.kind,
            "cell": cell,
        }


@dataclass(frozen=True)
class Evaluation:
    formula: str
    steps: list[Step]
    result: Shown
    truncated: bool  # más de MAX_STEPS pasos (el resultado sí es el de la fórmula)
    random: bool  # usa ALEATORIO o ALEATORIO.ENTRE: los pasos y la celda pueden no coincidir
    invalid: bool  # la fórmula no se puede leer (la celda muestra #ERROR!)


class _Full(Exception):
    pass


def _children(n: Node) -> tuple[Node, ...]:
    if isinstance(n, Binary):
        return (n.left, n.right)
    if isinstance(n, Unary | Percent):
        return (n.operand,)
    if isinstance(n, Call):
        return n.args
    return ()


class Stepper:
    def __init__(self, ev: Evaluator, formula: str, decimal: str) -> None:
        self.ev = ev
        self.formula = formula
        self.decimal = decimal
        self.body = formula[1:] if formula.startswith("=") else formula
        self.spans = Spans()
        self.root = parse(formula, decimal, self.spans)
        self.done: dict[int, str] = {}  # id del nodo → su valor ya escrito
        self.values: dict[int, Result] = {}
        self.steps: list[Step] = []
        self.entered: set[tuple[str, int, int]] = set()

    # ---- valores

    def value_of(self, n: Node) -> Result:
        key = id(n)
        if key not in self.values:
            self.values[key] = self.ev.eval(n)
        return self.values[key]

    def address(self, ref: RefValue) -> str:
        def cell(r: int, c: int) -> str:
            return f"{col_letters(c)}{r + 1}"

        text = cell(ref.r0, ref.c0)
        if ref.rows > 1 or ref.cols > 1:
            text += ":" + cell(ref.r1, ref.c1)
        return text if ref.sheet.casefold() == self.ev.ctx.home.casefold() else f"{quote_sheet(ref.sheet)}!{text}"

    def scalar_text(self, v: Value) -> Shown:
        if isinstance(v, XlError):
            return Shown(v.code, "error")
        if isinstance(v, bool):
            return Shown(xl.bool_text(v, self.ev.settings), "bool")
        if isinstance(v, float | int):
            return Shown(xl.general(float(v), self.decimal), "number")
        if v is BLANK:
            return Shown("0", "blank")
        return Shown('"' + str(v).replace('"', '""') + '"', "text")

    def show(self, raw: Result, as_ref: bool = False) -> Shown:
        if isinstance(raw, RefValue):
            if as_ref or raw.rows > 1 or raw.cols > 1:
                return Shown(self.address(raw), "ref")
            return self.scalar_text(self.ev.scalar(raw))
        if isinstance(raw, Area):
            if raw.rows == 1 and raw.cols == 1:
                return self.scalar_text(raw.get(0, 0))
            return Shown(self.array(raw), "array")
        if raw is MISSING:
            return self.scalar_text(BLANK)
        assert not isinstance(raw, RefValue | Area)
        return self.scalar_text(raw)  # type: ignore[arg-type]

    def array(self, a: Area) -> str:
        col_sep, row_sep = (";", "|") if self.decimal == "," else (",", ";")
        shown, rows = 0, []
        for i in range(a.rows):
            items = []
            for j in range(a.cols):
                if shown >= MAX_ARRAY_SHOWN:
                    items.append("…")
                    break
                items.append(self.scalar_text(a.get(i, j)).text)
                shown += 1
            rows.append(col_sep.join(items))
            if shown >= MAX_ARRAY_SHOWN:
                break
        return "{" + row_sep.join(rows) + "}"

    # ---- recorrido

    def visit(self, n: Node, as_ref: bool = False) -> None:
        if isinstance(n, Call):
            self.visit_call(n)
            self.step(n, as_ref)
        elif isinstance(n, Binary):
            self.visit(n.left)
            self.visit(n.right)
            self.step(n)
        elif isinstance(n, Unary | Percent):
            if isinstance(n.operand, Num):  # −5 y 5% se escriben así: no hay nada que calcular
                return
            self.visit(n.operand)
            self.step(n)
        elif isinstance(n, RefN | Name | SRefN):
            if as_ref:
                return
            raw = self.value_of(n)
            if isinstance(raw, RefValue) and (raw.rows > 1 or raw.cols > 1):
                return  # un rango se queda escrito hasta que lo usa su función
            self.step(n)

    def visit_call(self, n: Call) -> None:
        fn = lookup(n.name)
        args = n.args
        if fn is None or not args:
            return
        name = fn.name
        if name == "IF":
            self.visit(args[0])
            try:
                taken = 1 if xl.to_bool(self.ev.scalar(self.value_of(args[0]))) else 2
            except XlError:
                return
            self.branch(args, taken)
        elif name in ("IFERROR", "IFNA"):
            self.visit(args[0])
            v = self.ev.scalar(self.value_of(args[0]))
            if (isinstance(v, XlError) and name == "IFERROR") or v == xl.NA:
                self.branch(args, 1)
        elif name == "CHOOSE":
            self.visit(args[0])
            try:
                index = int(xl.to_number(self.ev.scalar(self.value_of(args[0])), self.ev.settings))
            except XlError:
                return
            if 1 <= index < len(args):
                self.branch(args, index)
        elif name in ("IFS", "SWITCH"):
            self.visit(args[0])
        else:
            keep = REF_ARGS.get(name)
            for i, a in enumerate(args):
                self.visit(a, as_ref=keep is not None and keep(i))

    def branch(self, args: tuple[Node, ...], i: int) -> None:
        if i < len(args) and not isinstance(args[i], Missing):
            self.visit(args[i])

    def step(self, n: Node, as_ref: bool = False) -> None:
        if len(self.steps) >= MAX_STEPS:
            raise _Full
        raw = self.value_of(n)
        shown = self.show(raw, as_ref)
        text, start, end = self.render(n)
        cell = None
        if isinstance(n, RefN | Name | SRefN) and isinstance(raw, RefValue) and raw.rows == 1 and raw.cols == 1:
            key = (raw.sheet, raw.r0, raw.c0)
            # Como Excel: se puede entrar en una celda con fórmula, y solo la primera vez que aparece.
            if key not in self.entered and self.ev.ctx.is_formula(*key):
                cell = key
                self.entered.add(key)
        self.steps.append(Step(text, start, end, shown, cell))
        self.done[id(n)] = shown.text

    # ---- texto

    def render(self, target: Node) -> tuple[str, int, int]:
        """La fórmula con lo ya calculado sustituido, y dónde queda `target` en ese texto."""
        parts: list[str] = ["="]
        size = [1]
        found = [0, 0]

        def emit(s: str) -> None:
            parts.append(s)
            size[0] += len(s)

        def walk(n: Node) -> None:
            key = id(n)
            start = size[0]
            if key in self.done:
                text = self.done[key]
                emit(f"({text})" if key in self.spans.wrapped and text.startswith("-") else text)
            else:
                s, e = self.spans.at[key]
                cursor = s
                for child in _children(n):
                    span = self.spans.at.get(id(child))
                    if span is None:  # argumento vacío: queda como está en el texto
                        continue
                    emit(self.body[cursor : span[0]])
                    walk(child)
                    cursor = span[1]
                emit(self.body[cursor:e])
            if n is target:
                found[0], found[1] = start, size[0]

        s0, e0 = self.spans.at[id(self.root)]
        emit(self.body[:s0])
        walk(self.root)
        emit(self.body[e0:])
        return "".join(parts), found[0], found[1]

    def run(self) -> Evaluation:
        truncated = False
        try:
            self.visit(self.root)
        except _Full:
            truncated = True
        except RecursionError:
            truncated = True
        random = any((fn := lookup(name)) is not None and fn.name in RANDOM for name in calls_in(self.root))
        return Evaluation(self.formula, self.steps, self.scalar_text(self.ev.calc(self.root)), truncated, random, False)


def evaluate(ev: Evaluator, formula: str, decimal: str) -> Evaluation:
    """Los pasos de una fórmula escrita en la celda del evaluador."""
    try:
        stepper = Stepper(ev, formula, decimal)
    except (ParseError, RecursionError):
        return Evaluation(formula, [], Shown(PARSE_ERROR, "error"), False, False, True)
    return stepper.run()
