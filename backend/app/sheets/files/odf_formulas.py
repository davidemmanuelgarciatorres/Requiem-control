"""Fórmulas de ODS (OpenFormula, el formato de LibreOffice) ↔ fórmulas de REQUIEM.

En el archivo: `of:=SUM([.A1:.A3];[$'Hoja 2'.B1])` — prefijo `of:`, referencias entre corchetes (`.` = la misma
hoja, `$` = hoja absoluta), separador `;`, punto decimal, VERDADERO/FALSO como funciones `TRUE()`/`FALSE()` y las
funciones de Excel que no son de OpenFormula con el prefijo `COM.MICROSOFT.` (lista tomada de cómo las guarda
LibreOffice al convertir los casos de prueba de las 190 funciones).
"""

import re

from app.sheets.calc.functions import lookup
from app.sheets.calc.lexer import BOOL_WORDS, is_formula, normalize, tokenize
from app.sheets.calc.parser import ParseError, parse

# Nombre en el archivo ODS de las funciones de REQUIEM que en OpenFormula llevan el prefijo de Excel.
ODF_NAMES = {
    name: f"COM.MICROSOFT.{name}"
    for name in (
        "CEILING",
        "CEILING.MATH",
        "CONCAT",
        "FLOOR",
        "FLOOR.MATH",
        "IFS",
        "MAXIFS",
        "MINIFS",
        "MODE.SNGL",
        "PERCENTILE.INC",
        "QUARTILE.INC",
        "RANK.EQ",
        "STDEV.P",
        "STDEV.S",
        "SWITCH",
        "TEXTJOIN",
        "VAR.P",
        "VAR.S",
        "XLOOKUP",
        "XMATCH",
    )
}
_PREFIXES = re.compile(r"^(?:COM\.MICROSOFT\.|_XLFN\.|_XLWS\.)+", re.IGNORECASE)
_NAMESPACE = re.compile(r"^(of|oooc|msoxl):", re.IGNORECASE)
_PLAIN_SHEET = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ExternalRef(ValueError):
    """La fórmula apunta a otro archivo."""


def _split_unquoted(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    quoted = False
    for ch in text:
        if ch == "'":
            quoted = not quoted  # '' dentro de un nombre: dos cambios seguidos, queda igual
        if ch == sep and not quoted:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def _ref_part(part: str) -> tuple[str | None, str]:
    """`$'Mi hoja'.$A$1` → ("Mi hoja", "$A$1"); `.A1` → (None, "A1")."""
    if "#" in part and not part.endswith("#REF!") and "'#" in part:
        raise ExternalRef(part)
    quoted = False
    for i in range(len(part) - 1, -1, -1):  # el último punto fuera de comillas separa la hoja de la celda
        ch = part[i]
        if ch == "'":
            quoted = not quoted
        elif ch == "." and not quoted:
            sheet, cell = part[:i], part[i + 1 :]
            sheet = sheet.lstrip("$")
            if sheet.startswith("'") and sheet.endswith("'") and len(sheet) >= 2:
                sheet = sheet[1:-1].replace("''", "'")
            return (sheet or None), cell
    return None, part


def _quote_a1(name: str) -> str:
    return name if _PLAIN_SHEET.match(name) else "'" + name.replace("'", "''") + "'"


def _ref_to_a1(inner: str) -> str:
    parts = _split_unquoted(inner, ":")
    if len(parts) > 2:
        return "#REF!"
    sheet, first = _ref_part(parts[0])
    if "#REF!" in first:
        return "#REF!"
    out = f"{_quote_a1(sheet)}!{first}" if sheet else first
    if len(parts) == 2:
        sheet2, second = _ref_part(parts[1])
        if "#REF!" in second or (sheet2 is not None and sheet2 != sheet):
            return "#REF!"  # rango entre hojas distintas (3D): REQUIEM no lo tiene
        out += f":{second}"
    return out


def from_odf(text: str) -> tuple[str | None, bool]:
    """`of:=SUM([.A1:.A3])` → (`=SUM(A1:A3)`, vínculo_externo). (None, False) si no es una fórmula de hoja."""
    m = _NAMESPACE.match(text)
    ns = m.group(1).lower() if m else ""
    body = text[m.end() :] if m else text
    if not body.startswith("="):
        return None, False
    if ns == "msoxl":  # sintaxis de Excel guardada tal cual
        from app.sheets.files.formulas import from_excel

        return from_excel(body), False
    out: list[str] = []
    external = False
    i, n = 0, len(body)
    while i < n:
        ch = body[i]
        if ch == '"':  # texto: se copia tal cual ("" es una comilla)
            j = i + 1
            while j < n and not (body[j] == '"' and (j + 1 >= n or body[j + 1] != '"')):
                j += 2 if body[j] == '"' else 1
            out.append(body[i : j + 1])
            i = j + 1
            continue
        if ch == "[":
            j, quoted = i + 1, False
            while j < n and (body[j] != "]" or quoted):
                if body[j] == "'":
                    quoted = not quoted
                j += 1
            try:
                out.append(_ref_to_a1(body[i + 1 : j]))
            except ExternalRef:
                external = True
                out.append("#REF!")
            i = j + 1
            continue
        out.append(ch)
        i += 1
    parts = ["="]
    for t in tokenize("".join(out)[1:], "."):
        if t.kind == "func":
            parts.append(_PREFIXES.sub("", t.text))
        elif t.kind == "sep":
            parts.append(",")
        else:
            parts.append(t.text)
    return normalize("".join(parts), "."), external


def _odf_sheet(name: str) -> str:
    return "$" + (name if _PLAIN_SHEET.match(name) else "'" + name.replace("'", "''") + "'")


def to_odf(formula: str, decimal: str, sheets: set[str]) -> str | None:
    """Fórmula de REQUIEM → `of:=…` para el archivo. None si REQUIEM no la puede leer (se guarda como texto)."""
    if not is_formula(formula):
        return None
    try:
        parse(formula, decimal)
    except ParseError:
        return None
    known = {name.casefold(): name for name in sheets}
    parts = ["of:="]
    for t in tokenize(formula[1:], decimal):
        if t.kind == "func":
            fn = lookup(t.text)
            name = fn.name if fn else t.text.upper()
            parts.append(ODF_NAMES.get(name, name))
        elif t.kind == "sep":
            parts.append(";")
        elif t.kind == "num":
            parts.append(t.text.replace(",", ".") if decimal == "," else t.text)
        elif t.kind == "bool":
            parts.append("TRUE()" if BOOL_WORDS[t.text.upper()] else "FALSE()")
        elif t.kind == "ref" and t.ref is not None:
            body = t.text.rpartition("!")[2]
            if t.ref.sheet is not None:
                real = known.get(t.ref.sheet.casefold())
                if real is None:
                    parts.append("#REF!")
                    continue
                first, _, second = body.partition(":")
                parts.append(f"[{_odf_sheet(real)}.{first}" + (f":.{second}]" if second else "]"))
            else:
                first, _, second = body.partition(":")
                parts.append(f"[.{first}" + (f":.{second}]" if second else "]"))
        else:
            parts.append(t.text)
    return "".join(parts)
