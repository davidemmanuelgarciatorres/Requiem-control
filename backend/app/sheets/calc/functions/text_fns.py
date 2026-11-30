"""Texto."""

import re

from app.sheets.calc import numfmt, xl
from app.sheets.calc.functions.base import (
    Area,
    Arg,
    Evaluator,
    RefValue,
    Result,
    XlError,
    all_values,
    boolean,
    integer,
    opt_int,
    present,
    register,
    result_text,
    text,
    value,
    wildcard_regex,
)


@register("CONCATENATE", "CONCATENAR", "text", 1)
def CONCATENATE(ev: Evaluator, a: list[Arg]) -> Result:
    return result_text("".join(text(ev, x) for x in a))


@register("CONCAT", "CONCAT", "text", 1)
def CONCAT(ev: Evaluator, a: list[Arg]) -> Result:
    parts = []
    for v, _ in all_values(ev, a):
        parts.append(xl.to_text(v, ev.settings))
    return result_text("".join(parts))


@register("TEXTJOIN", "UNIRCADENAS", "text", 3)
def TEXTJOIN(ev: Evaluator, a: list[Arg]) -> Result:
    delimiter = text(ev, a[0])
    skip_empty = boolean(ev, a[1])
    parts: list[str] = []
    for arg in a[2:]:
        raw = arg.raw()
        if isinstance(raw, RefValue | Area):
            rng = ev.area(raw)
            rows = rng.rows if rng.rows * rng.cols <= 100_000 else rng.used_rows()
            vals = [rng.get(i, j) for i in range(rows) for j in range(rng.cols)]
        else:
            vals = [ev.scalar(raw)]
        for v in vals:
            s = xl.to_text(v, ev.settings)
            if s or not skip_empty:
                parts.append(s)
    return result_text(delimiter.join(parts))


@register("LEFT", "IZQUIERDA", "text", 1, 2)
def LEFT(ev: Evaluator, a: list[Arg]) -> Result:
    n = opt_int(ev, a, 1, 1)
    if n < 0:
        raise xl.VALUE
    return text(ev, a[0])[:n]


@register("RIGHT", "DERECHA", "text", 1, 2)
def RIGHT(ev: Evaluator, a: list[Arg]) -> Result:
    n = opt_int(ev, a, 1, 1)
    if n < 0:
        raise xl.VALUE
    s = text(ev, a[0])
    return s[len(s) - n :] if n else ""


@register("MID", "EXTRAE", "text", 3, 3)
def MID(ev: Evaluator, a: list[Arg]) -> Result:
    start, n = integer(ev, a[1]), integer(ev, a[2])
    if start < 1 or n < 0:
        raise xl.VALUE
    return text(ev, a[0])[start - 1 : start - 1 + n]


@register("LEN", "LARGO", "text", 1, 1)
def LEN(ev: Evaluator, a: list[Arg]) -> Result:
    return float(len(text(ev, a[0])))


@register("UPPER", "MAYUSC", "text", 1, 1)
def UPPER(ev: Evaluator, a: list[Arg]) -> Result:
    return text(ev, a[0]).upper()


@register("LOWER", "MINUSC", "text", 1, 1)
def LOWER(ev: Evaluator, a: list[Arg]) -> Result:
    return text(ev, a[0]).lower()


@register("PROPER", "NOMPROPIO", "text", 1, 1)
def PROPER(ev: Evaluator, a: list[Arg]) -> Result:
    out, prev_letter = [], False
    for ch in text(ev, a[0]):
        out.append(ch.lower() if prev_letter else ch.upper())
        prev_letter = ch.isalpha()
    return "".join(out)


@register("TRIM", "ESPACIOS", "text", 1, 1)
def TRIM(ev: Evaluator, a: list[Arg]) -> Result:
    return re.sub(" +", " ", text(ev, a[0]).strip(" "))


@register("CLEAN", "LIMPIAR", "text", 1, 1)
def CLEAN(ev: Evaluator, a: list[Arg]) -> Result:
    return "".join(ch for ch in text(ev, a[0]) if ord(ch) >= 32)


@register("SUBSTITUTE", "SUSTITUIR", "text", 3, 4)
def SUBSTITUTE(ev: Evaluator, a: list[Arg]) -> Result:
    s, old, new = text(ev, a[0]), text(ev, a[1]), text(ev, a[2])
    if not old:
        return s
    if not present(a, 3):
        return result_text(s.replace(old, new))
    nth = integer(ev, a[3])
    if nth < 1:
        raise xl.VALUE
    pos = -1
    for _ in range(nth):
        pos = s.find(old, pos + 1)
        if pos < 0:
            return s
    return result_text(s[:pos] + new + s[pos + len(old) :])


@register("REPLACE", "REEMPLAZAR", "text", 4, 4)
def REPLACE(ev: Evaluator, a: list[Arg]) -> Result:
    s, start, n, new = text(ev, a[0]), integer(ev, a[1]), integer(ev, a[2]), text(ev, a[3])
    if start < 1 or n < 0:
        raise xl.VALUE
    return result_text(s[: start - 1] + new + s[start - 1 + n :])


def _find(ev: Evaluator, a: list[Arg], case: bool) -> Result:
    needle, hay = text(ev, a[0]), text(ev, a[1])
    start = opt_int(ev, a, 2, 1)
    if start < 1 or start > len(hay) + 1:
        raise xl.VALUE
    if case:
        pos = hay.find(needle, start - 1)
    else:
        pattern = wildcard_regex(needle) if needle else re.compile("")
        m = pattern.search(hay, start - 1)
        pos = m.start() if m else -1
    if pos < 0:
        raise xl.VALUE
    return float(pos + 1)


@register("FIND", "ENCONTRAR", "text", 2, 3)
def FIND(ev: Evaluator, a: list[Arg]) -> Result:
    return _find(ev, a, True)


@register("SEARCH", "HALLAR", "text", 2, 3)
def SEARCH(ev: Evaluator, a: list[Arg]) -> Result:
    return _find(ev, a, False)


@register("REPT", "REPETIR", "text", 2, 2)
def REPT(ev: Evaluator, a: list[Arg]) -> Result:
    s, n = text(ev, a[0]), integer(ev, a[1])
    if n < 0 or len(s) * n > 32767:
        raise xl.VALUE
    return s * n


@register("EXACT", "IGUAL", "text", 2, 2)
def EXACT(ev: Evaluator, a: list[Arg]) -> Result:
    return text(ev, a[0]) == text(ev, a[1])


@register("TEXT", "TEXTO", "text", 2, 2)
def TEXT(ev: Evaluator, a: list[Arg]) -> Result:
    v, fmt = value(ev, a[0]), text(ev, a[1])
    s = ev.settings
    if s.get("decimal") == ",":
        fmt = numfmt.canonical_code(fmt)  # con coma decimal, TEXTO recibe «#.##0,00» como en Excel en español
    if isinstance(v, str):
        try:
            n = xl.to_number(v, s)
        except XlError:
            return numfmt.format_text(v, fmt)
    else:
        n = xl.to_number(v, s)
    return numfmt.format_number(n, fmt, s.get("locale", "es-MX"), s.get("decimal", "."))


@register("VALUE", "VALOR", "text", 1, 1)
def VALUE(ev: Evaluator, a: list[Arg]) -> Result:
    v = value(ev, a[0])
    if isinstance(v, bool):
        raise xl.VALUE
    return xl.to_number(v, ev.settings)


@register("CHAR", "CARACTER", "text", 1, 1)
def CHAR(ev: Evaluator, a: list[Arg]) -> Result:
    n = integer(ev, a[0])
    if not 1 <= n <= 255:
        raise xl.VALUE
    return bytes([n]).decode("cp1252", errors="replace")


@register("CODE", "CODIGO", "text", 1, 1)
def CODE(ev: Evaluator, a: list[Arg]) -> Result:
    s = text(ev, a[0])
    if not s:
        raise xl.VALUE
    try:
        return float(s[0].encode("cp1252")[0])
    except UnicodeEncodeError:
        return float(ord(s[0]))


@register("T", "T", "text", 1, 1)
def T(ev: Evaluator, a: list[Arg]) -> Result:
    v = value(ev, a[0])
    return v if isinstance(v, str) else ""
