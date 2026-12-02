"""Traducción de fórmulas entre REQUIEM y el formato de archivo de Excel (OOXML).

En el archivo, Excel guarda las fórmulas en inglés, con la coma como separador de argumentos y el punto decimal, y
antepone `_xlfn.` a las funciones posteriores a Excel 2007 (sin el prefijo, Excel las muestra como #NAME? al abrir).
REQUIEM guarda cada fórmula como se escribió (en español o en inglés, con `;` o `,`): al exportar se traduce y al
importar se quitan los prefijos.
"""

import re

from app.sheets.calc.functions import lookup
from app.sheets.calc.lexer import BOOL_WORDS, is_formula, normalize, quote_sheet, tokenize
from app.sheets.calc.parser import ParseError, parse

# Funciones que REQUIEM conoce y que Excel agregó en 2010 o después: en el archivo van con `_xlfn.`.
FUTURE_FUNCTIONS = frozenset(
    {
        "CEILING.MATH",
        "CONCAT",
        "DAYS",
        "FLOOR.MATH",
        "IFNA",
        "IFS",
        "ISFORMULA",
        "ISOWEEKNUM",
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
        "XOR",
    }
)
_PREFIX = re.compile(r"^(?:_xlfn\.|_xlws\.)+", re.IGNORECASE)


def from_excel(formula: str) -> str:
    """Fórmula guardada por Excel (`=_xlfn.XLOOKUP(A1,B:B,C:C)`) → fórmula de REQUIEM (`=XLOOKUP(A1,B:B,C:C)`)."""
    if not is_formula(formula):
        return formula
    parts = ["="]
    for t in tokenize(formula[1:], "."):
        parts.append(_PREFIX.sub("", t.text) if t.kind in ("func", "name") else t.text)
    return normalize("".join(parts), ".")


def convert_decimal(formula: str, src: str, dst: str) -> str:
    """Fórmula escrita con un separador decimal (`src`) → la del libro destino: números y separador de argumentos."""
    if src == dst or not is_formula(formula):
        return formula
    parts = ["="]
    for t in tokenize(formula[1:], src):
        if t.kind == "num":
            parts.append(t.text.replace(src, dst))
        elif t.kind == "sep":
            parts.append(";" if dst == "," else ",")
        else:
            parts.append(t.text)
    return "".join(parts)


def excel_sheet_names(names: list[str]) -> dict[str, str]:
    """Nombre de cada hoja en el archivo. Excel admite hasta 31 caracteres (REQUIEM, 100), sin apóstrofo al inicio
    ni al final y nunca «History»; los nombres deben seguir siendo únicos sin distinguir mayúsculas."""
    out: dict[str, str] = {}
    used: set[str] = set()
    for name in names:
        base = name.strip("'").strip()[:31] or "Hoja"
        candidate, n = base, 1
        while candidate.casefold() in used or candidate.casefold() == "history":
            n += 1
            suffix = f" ({n})"
            candidate = base[: 31 - len(suffix)] + suffix
        used.add(candidate.casefold())
        out[name] = candidate
    return out


def to_excel(formula: str, decimal: str, sheets: dict[str, str]) -> str | None:
    """Fórmula de REQUIEM → texto que va en el archivo (sin «=»): `=SUMA(A1;B1)` → `SUM(A1,B1)`.

    `sheets` da el nombre en el archivo de cada hoja del libro (ver `excel_sheet_names`). Devuelve None si REQUIEM
    no puede leer la fórmula: se exporta como texto, porque una fórmula inválida hace que Excel «repare» el archivo
    y borre contenido. Una referencia a una hoja que no existe se escribe `#REF!`.
    """
    try:
        parse(formula, decimal)
    except ParseError:
        return None
    known = {name.casefold(): new for name, new in sheets.items()}
    parts: list[str] = []
    for t in tokenize(formula[1:], decimal):
        if t.kind == "func":
            fn = lookup(t.text)
            name = fn.name if fn else t.text.upper()
            parts.append(f"_xlfn.{name}" if name in FUTURE_FUNCTIONS else name)
        elif t.kind == "sep":
            parts.append(",")
        elif t.kind == "num":
            parts.append(t.text.replace(",", ".") if decimal == "," else t.text)
        elif t.kind == "bool":
            parts.append("TRUE" if BOOL_WORDS[t.text.upper()] else "FALSE")
        elif t.kind == "ref" and t.ref is not None and t.ref.sheet is not None:
            new = known.get(t.ref.sheet.casefold())
            parts.append("#REF!" if new is None else f"{quote_sheet(new)}!{t.text.rpartition('!')[2]}")
        else:
            parts.append(t.text)
    return "".join(parts)
