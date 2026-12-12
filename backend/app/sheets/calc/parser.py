"""Árbol de una fórmula con la precedencia de Excel.

De mayor a menor: negación (−) → porcentaje (%) → potencia (^) → * / → + − → concatenar (&) → comparaciones.
Como en Excel, `-2^2` es 4 y `2^3^2` es 64 (izquierda a derecha).
"""

from dataclasses import dataclass, field

from app.sheets.calc.lexer import BOOL_WORDS, Ref, Token, tokenize
from app.sheets.calc.structured import SRef


class ParseError(ValueError):
    """La fórmula no se puede leer; la celda muestra #ERROR!."""


@dataclass(frozen=True)
class Num:
    value: float


@dataclass(frozen=True)
class Str:
    value: str


@dataclass(frozen=True)
class Bool:
    value: bool


@dataclass(frozen=True)
class Err:
    code: str


@dataclass(frozen=True)
class RefN:
    ref: Ref


@dataclass(frozen=True)
class SRefN:
    """Referencia a una tabla (`Tabla1[Monto]`): se resuelve al calcular, con la tabla como esté."""

    sref: SRef


@dataclass(frozen=True)
class Name:
    name: str


@dataclass(frozen=True)
class Missing:
    """Argumento vacío, como en SI(A1;;"no")."""


@dataclass(frozen=True)
class Call:
    name: str  # en mayúsculas, tal como se escribió (SUMA o SUM)
    args: tuple["Node", ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Unary:
    op: str
    operand: "Node"


@dataclass(frozen=True)
class Binary:
    op: str
    left: "Node"
    right: "Node"


@dataclass(frozen=True)
class Percent:
    operand: "Node"


Node = Num | Str | Bool | Err | RefN | SRefN | Name | Missing | Call | Unary | Binary | Percent

_INFIX = {"=": 10, "<>": 10, "<": 10, ">": 10, "<=": 10, ">=": 10, "&": 20, "+": 30, "-": 30, "*": 40, "/": 40, "^": 50}
_PERCENT = 60
_PREFIX = 70  # la negación se aplica antes que % y ^


class _Parser:
    def __init__(self, tokens: list[Token], decimal: str) -> None:
        self.tokens = [t for t in tokens if t.kind != "ws"]
        self.i = 0
        self.decimal = decimal

    def peek(self) -> Token | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def next(self) -> Token:
        tok = self.peek()
        if tok is None:
            raise ParseError("la fórmula termina antes de tiempo")
        self.i += 1
        return tok

    def expr(self, rbp: int = 0) -> Node:
        left = self.nud(self.next())
        while True:
            tok = self.peek()
            if tok is None or tok.kind != "op":
                return left
            if tok.text == "%":
                if rbp >= _PERCENT:
                    return left
                self.i += 1
                left = Percent(left)
                continue
            lbp = _INFIX.get(tok.text, 0)
            if lbp <= rbp:
                return left
            self.i += 1
            left = Binary(tok.text, left, self.expr(lbp))

    def nud(self, tok: Token) -> Node:
        if tok.kind == "num":
            return Num(float(tok.text.replace(",", ".")) if self.decimal == "," else float(tok.text))
        if tok.kind == "str":
            return Str(tok.text[1:-1].replace('""', '"'))
        if tok.kind == "bool":
            return Bool(BOOL_WORDS[tok.text.upper()])
        if tok.kind == "err":
            return Err(tok.text.upper())
        if tok.kind == "ref" and tok.ref is not None:
            return RefN(tok.ref)
        if tok.kind == "sref" and tok.sref is not None:
            return SRefN(tok.sref)
        if tok.kind == "name":
            return Name(tok.text.upper())
        if tok.kind == "func":
            return self.call(tok)
        if tok.kind == "lparen":
            inner = self.expr()
            closing = self.next()
            if closing.kind != "rparen":
                raise ParseError("falta «)»")
            return inner
        if tok.kind == "op" and tok.text in ("-", "+"):
            return Unary(tok.text, self.expr(_PREFIX))
        raise ParseError(f"no se esperaba «{tok.text}»")

    def call(self, tok: Token) -> Call:
        if self.next().kind != "lparen":
            raise ParseError("falta «(»")
        args: list[Node] = []
        if (nxt := self.peek()) is not None and nxt.kind == "rparen":
            self.i += 1
            return Call(tok.text.upper(), ())
        while True:
            nxt = self.peek()
            if nxt is not None and nxt.kind in ("sep", "rparen"):
                args.append(Missing())
            else:
                args.append(self.expr())
            end = self.next()
            if end.kind == "rparen":
                return Call(tok.text.upper(), tuple(args))
            if end.kind != "sep":
                raise ParseError(f"no se esperaba «{end.text}»")


def parse(formula: str, decimal: str = ".") -> Node:
    """Lee una fórmula (con o sin el «=» inicial). Lanza ParseError si no es válida."""
    body = formula[1:] if formula.startswith("=") else formula
    tokens = tokenize(body, decimal)
    bad = next((t for t in tokens if t.kind == "bad"), None)
    if bad is not None:
        raise ParseError(f"carácter no válido «{bad.text}»")
    p = _Parser(tokens, decimal)
    if p.peek() is None:
        raise ParseError("fórmula vacía")
    node = p.expr()
    if p.peek() is not None:
        raise ParseError(f"sobra «{p.next().text}»")
    return node


def refs_in(node: Node) -> list[Ref]:
    """Todas las referencias de un árbol, en el orden del texto (para dependencias y rastreo)."""
    out: list[Ref] = []
    stack: list[Node] = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, RefN):
            out.append(n.ref)
        elif isinstance(n, Call):
            stack.extend(reversed(n.args))
        elif isinstance(n, Binary):
            stack.extend((n.right, n.left))
        elif isinstance(n, Unary | Percent):
            stack.append(n.operand)
    return out


def srefs_in(node: Node) -> list[SRef]:
    """Las referencias a tablas de un árbol, en el orden del texto."""
    out: list[SRef] = []
    stack: list[Node] = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, SRefN):
            out.append(n.sref)
        elif isinstance(n, Call):
            stack.extend(reversed(n.args))
        elif isinstance(n, Binary):
            stack.extend((n.right, n.left))
        elif isinstance(n, Unary | Percent):
            stack.append(n.operand)
    return out


def names_in(node: Node, tables: bool = True) -> set[str]:
    """Nombres que usa la fórmula (en mayúsculas): los definidos y los de las tablas (comparten el mismo espacio de
    nombres, como en Excel), escritos solos o en una referencia (`Tabla1[Monto]`). Con `tables=False`, solo los
    escritos solos."""
    out: set[str] = set()
    stack: list[Node] = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, Name):
            out.add(n.name)
        elif tables and isinstance(n, SRefN) and n.sref.table:
            out.add(n.sref.table.upper())
        elif isinstance(n, Call):
            stack.extend(n.args)
        elif isinstance(n, Binary):
            stack.extend((n.left, n.right))
        elif isinstance(n, Unary | Percent):
            stack.append(n.operand)
    return out


def calls_in(node: Node) -> set[str]:
    out: set[str] = set()
    stack: list[Node] = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, Call):
            out.add(n.name)
            stack.extend(n.args)
        elif isinstance(n, Binary):
            stack.extend((n.left, n.right))
        elif isinstance(n, Unary | Percent):
            stack.append(n.operand)
    return out
