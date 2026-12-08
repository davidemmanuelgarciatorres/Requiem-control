"""Validación de datos en ODS: la condición de `table:content-validation` ↔ regla de REQUIEM.

LibreOffice guarda cada regla en `table:content-validations` (antes de las hojas) con un nombre, y cada celda donde
vale la nombra con `table:content-validation-name`. La condición es un texto como
`of:cell-content-is-whole-number() and cell-content-is-between(1,10)` (los dos límites separados por «,»; dentro de
cada límite va una fórmula de OpenFormula, con «;» entre argumentos), `of:cell-content-text-length()<=5`,
`of:cell-content-is-in-list("a";"b")`, `of:cell-content-is-in-list([$Hoja2.$A$1:.$A$3])` o
`of:is-true-formula(...)`. Las referencias relativas están escritas desde `table:base-cell-address`.

Aquí solo está la gramática de la condición; los elementos XML los leen y escriben `ods_read` y `ods_write`.
"""

import copy
import re
from typing import Any

from app.sheets import validation, values
from app.sheets.calc.engine import parse_formula
from app.sheets.calc.lexer import is_formula
from app.sheets.files.model import Report, SheetData
from app.sheets.files.odf_formulas import from_odf, to_odf
from app.sheets.files.validations import Unsupported, number
from app.sheets.refs import MAX_COLS, MAX_ROWS, col_index

_NAMESPACE = re.compile(r"^\s*(?:of|oooc):", re.IGNORECASE)
_TYPES = {
    "whole-number": "whole",
    "decimal-number": "decimal",
    "date": "date",
    "time": "time",
}
_TYPE_OUT = {v: k for k, v in _TYPES.items()}
_COMPARE = re.compile(r"^\s*(<=|>=|!=|<>|<|>|=)\s*(.+?)\s*$", re.DOTALL)
_OPS = {"=": "eq", "!=": "ne", "<>": "ne", ">": "gt", "<": "lt", ">=": "ge", "<=": "le"}
_OPS_OUT = {"eq": "=", "ne": "!=", "gt": ">", "lt": "<", "ge": ">=", "le": "<="}
_CELL = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d{1,7})$")
_BOUNDED = {"whole", "decimal", "date", "time", "length"}
_TWO = {"between", "not_between"}


def _strip_ns(text: str) -> str:
    return _NAMESPACE.sub("", text, count=1).strip()


def _closing(text: str, start: int) -> int:
    """Posición del «)» que cierra el «(» de `start` (sin contar los de textos entre comillas ni referencias)."""
    depth, i, n = 0, start, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            i += 1
            while i < n and not (text[i] == '"' and (i + 1 >= n or text[i + 1] != '"')):
                i += 2 if text[i] == '"' else 1
        elif ch == "'":
            i += 1
            while i < n and not (text[i] == "'" and (i + 1 >= n or text[i + 1] != "'")):
                i += 2 if text[i] == "'" else 1
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise Unsupported(text)


def _split(text: str, sep: str) -> list[str]:
    """Parte en `sep` fuera de comillas, corchetes y paréntesis."""
    parts: list[str] = []
    depth, start, i, n = 0, 0, 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "\"'":
            quote = ch
            i += 1
            while i < n and not (text[i] == quote and (i + 1 >= n or text[i + 1] != quote)):
                i += 2 if text[i] == quote else 1
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return [p.strip() for p in parts]


def _call(text: str, name: str) -> str | None:
    """Los argumentos de `name(...)` si el texto es exactamente esa llamada (con o sin prefijo `of:`)."""
    body = _strip_ns(text)
    if not body.lower().startswith(name + "("):
        return None
    start = len(name)
    end = _closing(body, start)
    if body[end + 1 :].strip():
        raise Unsupported(text)
    return body[start + 1 : end]


def _two(args: str) -> tuple[str, str]:
    """Los dos límites de «between»: LibreOffice los separa con «,»; otros programas, con «;»."""
    for sep in (",", ";"):
        parts = _split(args, sep)
        if len(parts) == 2 and all(parts):
            return parts[0], parts[1]
    raise Unsupported(args)


def _expr(text: str, *, as_number: bool) -> dict[str, Any]:
    """Un límite: número (si el tipo los admite) o fórmula de OpenFormula → fórmula de REQUIEM."""
    if as_number and (n := number(text)) is not None:
        return n
    out, external = from_odf("of:=" + text)
    if out is None or external or parse_formula(out, ".") is None:
        raise Unsupported(text)
    return {"formula": out}


def _content(text: str, kind: str, prefix: str) -> dict[str, Any]:
    """`cell-content()>5`, `cell-content-is-between(1,10)` o `…-is-not-between(…)` (prefix: `cell-content` o
    `cell-content-text-length`)."""
    body = _strip_ns(text)
    as_number = kind in _BOUNDED
    for suffix, op in (("-is-between", "between"), ("-is-not-between", "not_between")):
        args = _call(body, prefix + suffix) if body.lower().startswith(prefix + suffix + "(") else None
        if args is not None:
            a, b = _two(args)
            return {"kind": kind, "op": op, "f1": _expr(a, as_number=as_number), "f2": _expr(b, as_number=as_number)}
    head = prefix + "()"
    if body.lower().startswith(head):
        m = _COMPARE.match(body[len(head) :])
        if m is not None:
            return {"kind": kind, "op": _OPS[m.group(1)], "f1": _expr(m.group(2), as_number=as_number), "f2": None}
    raise Unsupported(text)


def _list(args: str) -> dict[str, Any]:
    parts = _split(args, ";")
    items: list[Any] = []
    for part in parts:
        if len(part) >= 2 and part.startswith('"') and part.endswith('"'):
            items.append(part[1:-1].replace('""', '"'))
        elif (n := number(part)) is not None:
            items.append(n["number"])
        else:
            items = []
            break
    if items:
        return {"items": items}
    if len(parts) != 1:
        raise Unsupported(args)
    return _expr(parts[0], as_number=False)  # una referencia, un nombre o una fórmula


def read_condition(text: str | None) -> dict[str, Any]:
    """`table:condition` → tipo, operador y límites neutros (ver `validations.Neutral`). Sin condición: cualquier
    valor (solo el mensaje de entrada)."""
    if text is None or not text.strip():
        return {"kind": "any", "op": "between", "f1": None, "f2": None}
    body = _strip_ns(text)
    low = body.lower()
    m = re.match(r"^cell-content-is-(whole-number|decimal-number|date|time)\(\)\s+and\s+", low)
    if m is not None:
        return _content(body[m.end() :], _TYPES[m.group(1)], "cell-content")
    if low.startswith("cell-content-text-length"):
        return _content(body, "length", "cell-content-text-length")
    if low.startswith("cell-content-is-in-list("):
        args = _call(body, "cell-content-is-in-list")
        assert args is not None
        return {"kind": "list", "op": "between", "f1": _list(args), "f2": None}
    if low.startswith("is-true-formula("):
        args = _call(body, "is-true-formula")
        assert args is not None
        return {"kind": "custom", "op": "between", "f1": _expr(args, as_number=False), "f2": None}
    if low.startswith("cell-content"):  # sin el tipo (programas antiguos): cualquier número
        return _content(body, "decimal", "cell-content")
    raise Unsupported(text)


def base_cell(address: str | None) -> list[int]:
    """`'Hoja 1'.$B$2` → [1, 1] (la hoja no importa: LibreOffice a veces escribe otra). Sin dirección: A1."""
    if not address:
        return [0, 0]
    cell = _split(address, ".")[-1] if "." in address else address
    m = _CELL.match(cell.strip())
    if m is None:
        raise Unsupported(address)
    r, c = int(m.group(2)) - 1, col_index(m.group(1).upper())
    if not (0 <= r < MAX_ROWS and 0 <= c < MAX_COLS):
        raise Unsupported(address)
    return [r, c]


def settle(sheet: SheetData, defs: dict[str, dict[str, Any] | None], report: Report) -> None:
    """Al terminar de leer: las celdas marcadas con cada regla pasan a las reglas de la hoja (en la forma neutra)."""
    for name, marks in sheet.validation_marks.items():
        definition = defs.get(name)
        if definition is None:  # una condición que REQUIEM no puede leer (o una regla que el archivo no define)
            report.warn("validations", sheet.name)
            continue
        sheet.validations.append({**copy.deepcopy(definition), "ranges": [list(m) for m in marks]})
    sheet.validation_marks = {}


# --------------------------------------------------------------------------- escritura


def _odf_bound(raw: str | None, kind: str, decimal: str, dmy: bool, sheets: set[str]) -> str | None:
    """Un límite como va en la condición (sin «of:=»). None si no se puede escribir."""
    if raw is None:
        return None
    if is_formula(raw):
        out = to_odf(raw, decimal, sheets)
        return None if out is None else out[len("of:=") :]
    parsed = values.parse_input(raw, decimal=decimal, dmy=dmy).value
    if not parsed or parsed.get("t") != "n":
        return None
    return values.value_to_input(parsed, decimal=".")


def write_condition(rule: validation.Rule, decimal: str, dmy: bool, sheets: set[str]) -> str | None:
    """La condición de la regla para `table:condition` (None: cualquier valor). Lanza Unsupported si un límite no se
    puede escribir (la regla no se exporta)."""
    kind = rule.kind
    if kind == "any":
        return None
    if kind == "custom":
        expr = _odf_bound(rule.f1, kind, decimal, dmy, sheets)
        if expr is None:
            raise Unsupported(rule.f1 or "")
        return f"of:is-true-formula({expr})"
    if kind == "list":
        source = rule.f1 or ""
        if is_formula(source):
            expr = _odf_bound(source, kind, decimal, dmy, sheets)
            if expr is None:
                raise Unsupported(source)
            return f"of:cell-content-is-in-list({expr})"
        items = validation.split_list(source, decimal)
        if not items:
            raise Unsupported(source)
        quoted = ";".join('"' + x.replace('"', '""') + '"' for x in items)
        return f"of:cell-content-is-in-list({quoted})"
    a = _odf_bound(rule.f1, kind, decimal, dmy, sheets)
    b = _odf_bound(rule.f2, kind, decimal, dmy, sheets) if rule.op in _TWO else None
    if a is None or (rule.op in _TWO and b is None):
        raise Unsupported(rule.f1 or "")
    if kind == "length":
        head, prefix = "of:", "cell-content-text-length"
    else:
        head, prefix = f"of:cell-content-is-{_TYPE_OUT[kind]}() and ", "cell-content"
    if rule.op == "between":
        return f"{head}{prefix}-is-between({a},{b})"
    if rule.op == "not_between":
        return f"{head}{prefix}-is-not-between({a},{b})"
    return f"{head}{prefix}(){_OPS_OUT[rule.op]}{a}"
