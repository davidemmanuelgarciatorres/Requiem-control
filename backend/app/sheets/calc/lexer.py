"""Lector de fórmulas: divide el texto en piezas (tokens) conservando cada carácter original.

Acepta lo que aceptan Excel y Google Sheets en español y en inglés:
- referencias `A1`, `$A$1`, `A1:B2`, `A:C`, `3:5`, `Hoja2!A1`, `'Mi hoja'!A1:B2`;
- referencias a tablas (`Tabla1[Monto]`, `Tabla1[[#Totales];[Monto]]`, `[@Monto]`; ver `structured`);
- números con el separador decimal del libro (`1.5` o `1,5`), texto entre comillas (`""` es una comilla),
  VERDADERO/FALSO (TRUE/FALSE) y errores (`#N/A`, `#¡DIV/0!` se escribe `#DIV/0!`);
- separador de argumentos `;` siempre, y `,` cuando la coma no es el separador decimal.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.sheets.calc import structured as st
from app.sheets.refs import MAX_COLS, MAX_ROWS, col_index, col_letters
from app.sheets.values import ERRORS

PARSE_ERROR = "#ERROR!"  # fórmula que no se puede leer (igual que Google Sheets)
ALL_ERRORS = frozenset({*ERRORS, PARSE_ERROR})
BOOL_WORDS = {"TRUE": True, "VERDADERO": True, "FALSE": False, "FALSO": False}

Kind = Literal["num", "str", "bool", "err", "ref", "sref", "func", "name", "op", "lparen", "rparen", "sep", "ws", "bad"]

_SHEET_U = r"[A-Za-z_À-ɏ][\w.À-ɏ]*"
_SHEET_Q = r"'(?:[^']|'')+'"
_COL = r"\$?[A-Za-z]{1,3}"
_ROW = r"\$?[0-9]{1,7}"
_CELL = rf"{_COL}{_ROW}"
_REF = re.compile(
    rf"(?:(?P<sheet>{_SHEET_Q}|{_SHEET_U})!)?(?P<body>{_CELL}(?::{_CELL})?|{_COL}:{_COL}|{_ROW}:{_ROW})(?![\w(.!À-ɏ])"
)
_IDENT = re.compile(r"[A-Za-z_À-ɏ][\w.À-ɏ]*")
_CELL_PART = re.compile(r"(\$?)([A-Za-z]{1,3})(\$?)([0-9]{1,7})")
_COL_PART = re.compile(r"(\$?)([A-Za-z]{1,3})")
_ROW_PART = re.compile(r"(\$?)([0-9]{1,7})")
_NUMBERS = {
    ".": re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"),
    ",": re.compile(r"(?:[0-9]+(?:,[0-9]*)?|,[0-9]+)(?:[eE][+-]?[0-9]+)?"),
}
_OPS = ("<=", ">=", "<>", "+", "-", "*", "/", "^", "&", "=", "<", ">", "%")


@dataclass(frozen=True)
class Ref:
    """Referencia A1. Filas y columnas empiezan en 0; `None` = columna(s) o fila(s) completas."""

    sheet: str | None  # nombre tal como se escribió (sin comillas); None = la hoja de la fórmula
    r0: int | None
    c0: int | None
    r1: int | None
    c1: int | None
    ar0: bool = False  # $ en cada parte
    ac0: bool = False
    ar1: bool = False
    ac1: bool = False
    single: bool = False  # se escribió como una celda («A1», no «A1:A1»)

    @property
    def kind(self) -> Literal["cell", "range", "cols", "rows"]:
        if self.single:
            return "cell"
        if self.r0 is None:
            return "cols"
        if self.c0 is None:
            return "rows"
        return "range"


@dataclass(frozen=True)
class Token:
    kind: Kind
    text: str
    pos: int
    ref: Ref | None = None
    sref: st.SRef | None = None  # referencia a una tabla


def _cell(text: str) -> tuple[int, int, bool, bool]:
    m = _CELL_PART.fullmatch(text)
    if not m:
        raise ValueError(text)
    row = int(m.group(4)) - 1
    if not 0 <= row < MAX_ROWS:
        raise ValueError(text)
    return row, col_index(m.group(2)), bool(m.group(3)), bool(m.group(1))


def unquote_sheet(name: str) -> str:
    return name[1:-1].replace("''", "'") if name.startswith("'") else name


def parse_ref(sheet: str | None, body: str) -> Ref:
    """Convierte el texto de una referencia (sin la hoja) en `Ref`. Lanza ValueError si sale de la cuadrícula."""
    sheet_name = unquote_sheet(sheet) if sheet else None
    left, _, right = body.partition(":")
    if not right:
        r, c, ar, ac = _cell(left)
        return Ref(sheet_name, r, c, r, c, ar, ac, ar, ac, single=True)
    if _CELL_PART.fullmatch(left):
        r0, c0, ar0, ac0 = _cell(left)
        r1, c1, ar1, ac1 = _cell(right)
        if (r0, c0) > (r1, c1) or c0 > c1 or r0 > r1:  # se normaliza como Excel (B2:A1 → A1:B2)
            r0, r1, ar0, ar1 = (r0, r1, ar0, ar1) if r0 <= r1 else (r1, r0, ar1, ar0)
            c0, c1, ac0, ac1 = (c0, c1, ac0, ac1) if c0 <= c1 else (c1, c0, ac1, ac0)
        return Ref(sheet_name, r0, c0, r1, c1, ar0, ac0, ar1, ac1)
    m0, m1 = _COL_PART.fullmatch(left), _COL_PART.fullmatch(right)
    if m0 and m1:
        c0, c1 = sorted((col_index(m0.group(2)), col_index(m1.group(2))))
        return Ref(sheet_name, None, c0, None, c1, False, bool(m0.group(1)), False, bool(m1.group(1)))
    n0, n1 = _ROW_PART.fullmatch(left), _ROW_PART.fullmatch(right)
    if n0 and n1:
        r0, r1 = sorted((int(n0.group(2)) - 1, int(n1.group(2)) - 1))
        if r0 < 0 or r1 >= MAX_ROWS:
            raise ValueError(body)
        return Ref(sheet_name, r0, None, r1, None, bool(n0.group(1)), False, bool(n1.group(1)), False)
    raise ValueError(body)


def quote_sheet(name: str) -> str:
    """Pone comillas al nombre de hoja si hace falta (espacios, signos, o si parece una celda)."""
    if re.fullmatch(_SHEET_U, name) and not _CELL_PART.fullmatch(name) and name.upper() not in BOOL_WORDS:
        return name
    return "'" + name.replace("'", "''") + "'"


def ref_text(ref: Ref) -> str:
    def cell(r: int, c: int, ar: bool, ac: bool) -> str:
        return f"{'$' if ac else ''}{col_letters(c)}{'$' if ar else ''}{r + 1}"

    prefix = f"{quote_sheet(ref.sheet)}!" if ref.sheet else ""
    if ref.kind == "cell":
        assert ref.r0 is not None and ref.c0 is not None
        return prefix + cell(ref.r0, ref.c0, ref.ar0, ref.ac0)
    if ref.kind == "cols":
        assert ref.c0 is not None and ref.c1 is not None
        return f"{prefix}{'$' if ref.ac0 else ''}{col_letters(ref.c0)}:{'$' if ref.ac1 else ''}{col_letters(ref.c1)}"
    if ref.kind == "rows":
        assert ref.r0 is not None and ref.r1 is not None
        return f"{prefix}{'$' if ref.ar0 else ''}{ref.r0 + 1}:{'$' if ref.ar1 else ''}{ref.r1 + 1}"
    assert ref.r0 is not None and ref.c0 is not None and ref.r1 is not None and ref.c1 is not None
    return prefix + cell(ref.r0, ref.c0, ref.ar0, ref.ac0) + ":" + cell(ref.r1, ref.c1, ref.ar1, ref.ac1)


def tokenize(body: str, decimal: str = ".") -> list[Token]:
    """Divide el cuerpo de una fórmula (sin el «=» inicial). Nunca falla: lo desconocido queda como `bad`."""
    out: list[Token] = []
    number = _NUMBERS[decimal]
    i, n = 0, len(body)
    while i < n:
        ch = body[i]
        if ch.isspace():
            j = i
            while j < n and body[j].isspace():
                j += 1
            out.append(Token("ws", body[i:j], i))
            i = j
            continue
        if ch == '"':
            j = i + 1
            while j < n:
                if body[j] == '"':
                    if j + 1 < n and body[j + 1] == '"':
                        j += 2
                        continue
                    break
                j += 1
            if j >= n:
                out.append(Token("bad", body[i:], i))
                break
            out.append(Token("str", body[i : j + 1], i))
            i = j + 1
            continue
        if ch == "#":
            upper = body[i:].upper()
            hit = next((e for e in sorted(ALL_ERRORS, key=len, reverse=True) if upper.startswith(e)), None)
            if hit:
                out.append(Token("err", body[i : i + len(hit)], i))
                i += len(hit)
            else:
                out.append(Token("bad", ch, i))
                i += 1
            continue
        if ch.isdigit() or ch == "$" or ch == "'" or _IDENT.match(body, i):
            m = _REF.match(body, i)
            if m:
                try:
                    ref = parse_ref(m.group("sheet"), m.group("body"))
                    out.append(Token("ref", m.group(0), i, ref))
                    i = m.end()
                    continue
                except ValueError:
                    pass
        if ch.isdigit() or (ch == decimal and i + 1 < n and body[i + 1].isdigit()):
            m = number.match(body, i)
            if m:
                out.append(Token("num", m.group(0), i))
                i = m.end()
                continue
        if ch == "[":  # [@Monto]: una columna de la tabla donde está la fórmula
            got = st.read(body, i, i)
            if got is not None:
                out.append(Token("sref", body[i : got[1]], i, sref=got[0]))
                i = got[1]
            else:
                out.append(Token("bad", ch, i))
                i += 1
            continue
        m = _IDENT.match(body, i)
        if m:
            word = m.group(0)
            j = m.end()
            if j < n and body[j] == "[" and (got := st.read(body, i, j)) is not None:
                out.append(Token("sref", body[i : got[1]], i, sref=got[0]))
                i = got[1]
                continue
            if j < n and body[j] == "(":
                out.append(Token("func", word, i))
            elif word.upper() in BOOL_WORDS:
                out.append(Token("bool", word, i))
            else:
                out.append(Token("name", word, i))
            i = j
            continue
        op = next((o for o in _OPS if body.startswith(o, i)), None)
        if op:
            out.append(Token("op", op, i))
            i += len(op)
            continue
        if ch == "(":
            out.append(Token("lparen", ch, i))
        elif ch == ")":
            out.append(Token("rparen", ch, i))
        elif ch in ";,":  # con coma decimal, la coma que no es parte de un número también separa (como Sheets)
            out.append(Token("sep", ch, i))
        else:
            out.append(Token("bad", ch, i))
        i += 1
    return out


def is_formula(raw: str | None) -> bool:
    return bool(raw) and raw is not None and raw.startswith("=") and len(raw) > 1


def normalize(formula: str, decimal: str = ".") -> str:
    """Como Excel: funciones, referencias y lógicos en mayúsculas; textos, nombres de hoja y espacios intactos."""
    if not is_formula(formula):
        return formula
    parts = ["="]
    for t in tokenize(formula[1:], decimal):
        if t.kind in ("func", "bool", "err"):
            parts.append(t.text.upper())
        elif t.kind == "ref" and t.ref is not None:
            sheet_part, bang, body = t.text.rpartition("!")
            parts.append(f"{sheet_part}{bang}{body.upper()}")
        else:
            parts.append(t.text)
    return "".join(parts)


__all__ = [
    "ALL_ERRORS",
    "BOOL_WORDS",
    "MAX_COLS",
    "PARSE_ERROR",
    "Ref",
    "Token",
    "is_formula",
    "normalize",
    "parse_ref",
    "quote_sheet",
    "ref_text",
    "tokenize",
    "unquote_sheet",
]
