"""Evaluador: calcula el árbol de una fórmula con un contexto que entrega los valores de las celdas.

El contexto (`Context`) lo pone quien calcula: el motor del libro lee de PostgreSQL; las pruebas usan un
diccionario. Las referencias se evalúan a `RefValue` (coordenadas) y solo se leen cuando una función o una
operación necesita sus valores; así ROW(), COLUMNS() o INDEX() no leen celdas de más.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Protocol

from app.sheets.calc import rewrite as rw
from app.sheets.calc import structured as st
from app.sheets.calc import xl
from app.sheets.calc.lexer import Ref
from app.sheets.calc.parser import Binary, Bool, Call, Err, Missing, Name, Node, Num, Percent, RefN, SRefN, Str, Unary
from app.sheets.calc.xl import BLANK, Area, Value, XlError


class Context(Protocol):
    home: str  # hoja de la fórmula
    home_row: int  # celda de la fórmula (FILA() y COLUMNA() sin argumentos)
    home_col: int
    settings: dict[str, Any]

    def sheet_size(self, sheet: str) -> tuple[int, int] | None: ...  # (filas, columnas); None = no existe

    def cell(self, sheet: str, r: int, c: int) -> Value: ...

    def area(self, sheet: str, r0: int, c0: int, r1: int, c1: int) -> Area: ...

    def is_formula(self, sheet: str, r: int, c: int) -> bool: ...

    def now(self) -> datetime: ...

    # Opcionales (un contexto sin ellos no tiene tablas ni filas ocultas):
    # table(name) → st.TableGeom | None   la tabla con ese nombre (en mayúsculas); None = la tabla de la fórmula
    # hidden_rows(sheet) → (ocultas a mano, ocultas por un filtro), cada una como tramos [desde, hasta]
    # formulas(sheet, r0, c0, r1, c1) → {(fila, columna): fórmula} las fórmulas de un rango (para SUBTOTALES)


@dataclass(frozen=True)
class RefValue:
    """Una referencia ya resuelta a su hoja (nombre real) y coordenadas."""

    sheet: str
    r0: int
    c0: int
    r1: int
    c1: int

    @property
    def rows(self) -> int:
        return self.r1 - self.r0 + 1

    @property
    def cols(self) -> int:
        return self.c1 - self.c0 + 1


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"


MISSING = _Missing()
Result = Value | RefValue | Area | _Missing


class Arg:
    """Argumento de una función: se calcula solo si la función lo pide (SI no calcula la rama que no usa)."""

    __slots__ = ("_done", "_val", "ev", "node")

    def __init__(self, node: Node, ev: "Evaluator") -> None:
        self.node = node
        self.ev = ev
        self._done = False
        self._val: Result = BLANK

    @classmethod
    def given(cls, value: Result, ev: "Evaluator") -> "Arg":
        """Un argumento ya calculado (SUBTOTALES pasa a SUMA o PROMEDIO los rangos sin las filas ocultas)."""
        arg = cls(Num(0.0), ev)
        arg._val = value
        arg._done = True
        return arg

    @property
    def missing(self) -> bool:
        return isinstance(self.node, Missing)

    def raw(self) -> Result:
        if not self._done:
            self._val = self.ev.eval(self.node)
            self._done = True
        return self._val

    def value(self) -> Value:
        """Valor único (un rango de varias celdas da #VALUE!). Los errores se devuelven, no se lanzan."""
        return self.ev.scalar(self.raw())

    def is_ref(self) -> bool:
        return isinstance(self.raw(), RefValue)


FnImpl = Callable[["Evaluator", list[Arg]], Result]


@dataclass(frozen=True)
class Fn:
    name: str  # nombre canónico en inglés
    impl: FnImpl
    min_args: int
    max_args: int | None
    family: str
    es: str  # nombre en español (Excel en español)
    volatile: bool = False


class Evaluator:
    def __init__(self, ctx: Context, lookup: Callable[[str], Fn | None]) -> None:
        self.ctx = ctx
        self.settings = ctx.settings
        self.lookup = lookup
        self.depth = 0
        self.naming: set[str] = set()  # nombres definidos en evaluación (para detectar ciclos)
        # Fórmula escrita para otra celda (la validación de datos y el formato condicional guardan las de sus reglas
        # escritas desde su primera celda): sus referencias relativas se mueven estas filas y columnas, dando la
        # vuelta a la hoja como Excel. Las de los nombres definidos no se mueven.
        self.offset: tuple[int, int] | None = None

    # ---- referencias

    def resolve(self, ref: Ref) -> RefValue:
        sheet = ref.sheet or self.ctx.home
        size = self.ctx.sheet_size(sheet)
        if size is None:
            raise xl.REF
        rows, cols = size
        r0 = 0 if ref.r0 is None else ref.r0
        r1 = max(rows, 1) - 1 if ref.r1 is None else ref.r1
        c0 = 0 if ref.c0 is None else ref.c0
        c1 = max(cols, 1) - 1 if ref.c1 is None else ref.c1
        return RefValue(self.canonical_sheet(sheet), r0, c0, r1, c1)

    def canonical_sheet(self, sheet: str) -> str:
        fn = getattr(self.ctx, "canonical_sheet", None)
        return fn(sheet) if fn else sheet

    def load(self, ref: RefValue) -> Area:
        return self.ctx.area(ref.sheet, ref.r0, ref.c0, ref.r1, ref.c1)

    # ---- conversión de resultados

    def scalar(self, x: Result) -> Value:
        if isinstance(x, RefValue):
            if x.rows == 1 and x.cols == 1:
                return self.ctx.cell(x.sheet, x.r0, x.c0)
            return xl.VALUE  # sin matrices dinámicas todavía: un rango donde va un valor es #VALUE!
        if isinstance(x, Area):
            if x.rows == 1 and x.cols == 1:
                return x.get(0, 0)
            return xl.VALUE
        if isinstance(x, _Missing):
            return BLANK
        return x

    def area(self, x: Result) -> Area:
        if isinstance(x, RefValue):
            return self.load(x)
        if isinstance(x, Area):
            return x
        v = self.scalar(x)
        cells = {} if v is BLANK else {(0, 0): v}
        return Area("", 0, 0, 0, 0, cells)

    # ---- evaluación

    def calc(self, node: Node) -> Value:
        """Valor final de una fórmula."""
        try:
            v = self.scalar(self.eval(node))
            return 0.0 if v is BLANK else v  # =A1 con A1 vacía es 0, como en Excel
        except XlError as e:
            return e
        except RecursionError:
            return xl.NUM

    def eval(self, node: Node) -> Result:
        try:
            return self._eval(node)
        except XlError as e:
            return e

    def _eval(self, node: Node) -> Result:
        if isinstance(node, Num):
            return node.value
        if isinstance(node, Str):
            return node.value
        if isinstance(node, Bool):
            return node.value
        if isinstance(node, Err):
            return XlError(node.code)
        if isinstance(node, RefN):
            if self.offset is not None and not self.naming:
                return self.resolve(_moved(node.ref, *self.offset))
            return self.resolve(node.ref)
        if isinstance(node, SRefN):
            return self.structured(node.sref)
        if isinstance(node, Name):
            return self.name(node.name)
        if isinstance(node, Missing):
            return MISSING
        if isinstance(node, Unary):
            v = xl.to_number(self.scalar(self.eval(node.operand)), self.settings)
            return -v if node.op == "-" else v
        if isinstance(node, Percent):
            return xl.to_number(self.scalar(self.eval(node.operand)), self.settings) / 100
        if isinstance(node, Binary):
            return self.binary(node)
        if isinstance(node, Call):
            return self.call(node)
        raise xl.VALUE

    def table(self, name: str | None) -> st.TableGeom | None:
        find = getattr(self.ctx, "table", None)
        return find(name) if find else None

    def structured(self, s: st.SRef) -> RefValue:
        """Referencia a una tabla: sus celdas como están ahora."""
        geom = self.table(s.table.upper() if s.table else None)
        if geom is None:
            raise xl.REF
        r0, c0, r1, c1 = st.area(geom, s, self.ctx.home_row)
        return RefValue(self.canonical_sheet(geom.sheet), r0, c0, r1, c1)

    def name(self, name: str) -> Result:
        """Nombre definido: se evalúa su definición (un rango da una referencia, como en Excel). El nombre de una
        tabla, solo, son sus filas de datos."""
        find = getattr(self.ctx, "name", None)
        definition = find(name) if find else None
        if definition is None:
            geom = self.table(name)
            if geom is not None:
                return RefValue(self.canonical_sheet(geom.sheet), *st.data_area(geom))
            raise xl.NAME
        if name in self.naming or len(self.naming) > 32:
            raise xl.REF  # un nombre que se usa a sí mismo (directa o indirectamente)
        self.naming.add(name)
        try:
            return self._eval(definition)
        finally:
            self.naming.discard(name)

    def binary(self, node: Binary) -> Value:
        a = self.scalar(self.eval(node.left))
        if isinstance(a, XlError):
            raise a
        b = self.scalar(self.eval(node.right))
        if isinstance(b, XlError):
            raise b
        op = node.op
        if op == "&":
            return xl.to_text(a, self.settings) + xl.to_text(b, self.settings)
        if op in ("=", "<>", "<", ">", "<=", ">="):
            c = xl.compare(a, b)
            return {"=": c == 0, "<>": c != 0, "<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]
        x, y = xl.to_number(a, self.settings), xl.to_number(b, self.settings)
        if op == "+":
            return xl.check(x + y)
        if op == "-":
            return xl.check(x - y)
        if op == "*":
            return xl.check(x * y)
        if op == "/":
            if y == 0:
                raise xl.DIV0
            return xl.check(x / y)
        if op == "^":
            if x == 0 and y == 0:
                raise xl.NUM
            if x == 0 and y < 0:
                raise xl.DIV0
            if x < 0 and not float(y).is_integer():
                raise xl.NUM
            try:
                return xl.check(math.pow(x, y))
            except OverflowError as e:
                raise xl.NUM from e
        raise xl.VALUE

    def call(self, node: Call) -> Result:
        fn = self.lookup(node.name)
        if fn is None:
            return xl.NAME
        n = len(node.args)
        if n < fn.min_args or (fn.max_args is not None and n > fn.max_args):
            return xl.NA  # número de argumentos incorrecto (Google Sheets también da #N/A)
        self.depth += 1
        try:
            if self.depth > 200:
                return xl.NUM
            return fn.impl(self, [Arg(a, self) for a in node.args])
        except XlError as e:
            return e
        except (ValueError, OverflowError, ZeroDivisionError):
            return xl.NUM
        finally:
            self.depth -= 1


def _moved(ref: Ref, dr: int, dc: int) -> Ref:
    """La referencia vista desde `dr` filas y `dc` columnas más allá (como `rewrite.wrap`, y con los extremos en orden,
    como queda al volver a leer el texto: A1048576:A1 es A1:A1048576)."""
    moved = rw.wrap(dr, dc)(ref)
    assert moved is not None
    if moved.r0 is not None and moved.r1 is not None and moved.r0 > moved.r1:
        moved = replace(moved, r0=moved.r1, r1=moved.r0, ar0=moved.ar1, ar1=moved.ar0)
    if moved.c0 is not None and moved.c1 is not None and moved.c0 > moved.c1:
        moved = replace(moved, c0=moved.c1, c1=moved.c0, ac0=moved.ac1, ac1=moved.ac0)
    return moved
