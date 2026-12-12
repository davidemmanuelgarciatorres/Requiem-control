"""Búsqueda y referencia (BUSCARV, BUSCARH, BUSCAR, INDICE, COINCIDIR, BUSCARX, COINCIDIRX, ELEGIR, FILA…).

La coincidencia exacta de texto no distingue mayúsculas y acepta comodines (* ? ~), como Excel.
"""

import re

from app.sheets.calc import structured as st
from app.sheets.calc import xl
from app.sheets.calc.functions.base import (
    BLANK,
    MISSING,
    Area,
    Arg,
    Evaluator,
    RefValue,
    Result,
    XlError,
    area,
    boolean,
    integer,
    opt_int,
    present,
    register,
    text,
    value,
    wildcard_regex,
)
from app.sheets.calc.lexer import parse_ref, quote_sheet
from app.sheets.refs import MAX_COLS, MAX_ROWS, col_letters


def _equal(a: xl.Value, b: xl.Value, wildcards: bool) -> bool:
    if isinstance(b, str) and isinstance(a, str) and wildcards and any(ch in b for ch in "*?~"):
        return wildcard_regex(b).fullmatch(a) is not None
    if a is BLANK:
        return False
    try:
        return xl.compare(a, b) == 0
    except XlError:
        return False


def _same_kind(a: xl.Value, b: xl.Value) -> bool:
    return (isinstance(a, bool), isinstance(a, str), isinstance(a, float)) == (
        isinstance(b, bool),
        isinstance(b, str),
        isinstance(b, float),
    )


def _approx(values: list[xl.Value], target: xl.Value, descending: bool = False) -> int:
    """Último elemento ≤ objetivo en una lista ordenada (o ≥ si es descendente). -1 si no hay."""
    found = -1
    for i, v in enumerate(values):
        if v is BLANK or isinstance(v, XlError) or not _same_kind(v, target):
            continue
        c = xl.compare(v, target)
        if (c <= 0) if not descending else (c >= 0):
            found = i
            if c == 0 and not descending:
                continue
        else:
            break
    return found


def _vector(rng: Area, along_rows: bool, index: int = 0) -> list[xl.Value]:
    if along_rows:
        n = rng.rows if rng.rows <= 200_000 else rng.used_rows()
        return [rng.get(i, index) for i in range(n)]
    return [rng.get(index, j) for j in range(rng.cols)]


def _lookup_value(ev: Evaluator, arg: Arg) -> xl.Value:
    v = arg.value()
    if isinstance(v, XlError):
        raise v
    return v


def _vh_lookup(ev: Evaluator, a: list[Arg], vertical: bool) -> Result:
    target = _lookup_value(ev, a[0])
    table = area(ev, a[1])
    index = integer(ev, a[2])
    approximate = not present(a, 3) or boolean(ev, a[3])
    size = table.cols if vertical else table.rows
    if index < 1:
        raise xl.VALUE
    if index > size:
        raise xl.REF
    keys = _vector(table, vertical, 0)
    pos = _approx(keys, target) if approximate else next((i for i, k in enumerate(keys) if _equal(k, target, True)), -1)
    if pos < 0:
        raise xl.NA
    return table.get(pos, index - 1) if vertical else table.get(index - 1, pos)


@register("VLOOKUP", "BUSCARV", "lookup", 3, 4)
def VLOOKUP(ev: Evaluator, a: list[Arg]) -> Result:
    return _vh_lookup(ev, a, True)


@register("HLOOKUP", "BUSCARH", "lookup", 3, 4)
def HLOOKUP(ev: Evaluator, a: list[Arg]) -> Result:
    return _vh_lookup(ev, a, False)


def _one_dim(rng: Area) -> list[xl.Value]:
    if rng.rows == 1:
        return _vector(rng, False)
    if rng.cols == 1:
        return _vector(rng, True)
    raise xl.NA


@register("LOOKUP", "BUSCAR", "lookup", 2, 3)
def LOOKUP(ev: Evaluator, a: list[Arg]) -> Result:
    target = _lookup_value(ev, a[0])
    rng = area(ev, a[1])
    if present(a, 2):
        keys, results = _one_dim(rng), _one_dim(area(ev, a[2]))
    elif rng.rows == 1 or rng.cols == 1:
        keys = results = _one_dim(rng)
    else:  # forma matricial: busca en la primera fila o columna y devuelve la última
        vertical = rng.rows >= rng.cols
        keys = _vector(rng, vertical, 0)
        results = _vector(rng, vertical, (rng.cols if vertical else rng.rows) - 1)
    pos = _approx(keys, target)
    if pos < 0 or pos >= len(results):
        raise xl.NA
    return results[pos]


@register("MATCH", "COINCIDIR", "lookup", 2, 3)
def MATCH(ev: Evaluator, a: list[Arg]) -> Result:
    target = _lookup_value(ev, a[0])
    keys = _one_dim(area(ev, a[1]))
    kind = opt_int(ev, a, 2, 1)
    if kind == 0:
        pos = next((i for i, k in enumerate(keys) if _equal(k, target, True)), -1)
    else:
        pos = _approx(keys, target, descending=kind < 0)
    if pos < 0:
        raise xl.NA
    return float(pos + 1)


def _xmatch(keys: list[xl.Value], target: xl.Value, mode: int, search: int) -> int:
    order = range(len(keys)) if search >= 0 else range(len(keys) - 1, -1, -1)
    if mode in (0, 2):
        return next((i for i in order if _equal(keys[i], target, mode == 2)), -1)
    best, best_val = -1, None
    for i in order:
        k = keys[i]
        if k is BLANK or isinstance(k, XlError) or not _same_kind(k, target):
            continue
        c = xl.compare(k, target)
        if c == 0:
            return i
        closer = best_val is None or (xl.compare(k, best_val) > 0 if mode == -1 else xl.compare(k, best_val) < 0)
        if ((mode == -1 and c < 0) or (mode == 1 and c > 0)) and closer:
            best, best_val = i, k
    return best


@register("XMATCH", "COINCIDIRX", "lookup", 2, 4)
def XMATCH(ev: Evaluator, a: list[Arg]) -> Result:
    target = _lookup_value(ev, a[0])
    keys = _one_dim(area(ev, a[1]))
    pos = _xmatch(keys, target, opt_int(ev, a, 2, 0), opt_int(ev, a, 3, 1))
    if pos < 0:
        raise xl.NA
    return float(pos + 1)


@register("XLOOKUP", "BUSCARX", "lookup", 3, 6)
def XLOOKUP(ev: Evaluator, a: list[Arg]) -> Result:
    target = _lookup_value(ev, a[0])
    lookup_rng, result_rng = area(ev, a[1]), area(ev, a[2])
    keys = _one_dim(lookup_rng)
    mode, search = opt_int(ev, a, 4, 0), opt_int(ev, a, 5, 1)
    if mode not in (-1, 0, 1, 2) or search not in (-2, -1, 1, 2):
        raise xl.VALUE
    pos = _xmatch(keys, target, mode, search)
    if pos < 0:
        if present(a, 3):
            return a[3].raw()
        raise xl.NA
    vertical = lookup_rng.cols == 1 and lookup_rng.rows > 1
    if vertical:
        if result_rng.rows != lookup_rng.rows or result_rng.cols != 1:
            raise xl.VALUE  # devolver una fila completa requiere matrices dinámicas
        return result_rng.get(pos, 0)
    if result_rng.cols != lookup_rng.cols or result_rng.rows != 1:
        raise xl.VALUE
    return result_rng.get(0, pos)


@register("INDEX", "INDICE", "lookup", 2, 3)
def INDEX(ev: Evaluator, a: list[Arg]) -> Result:
    raw = a[0].raw()
    rng = ev.area(raw)
    r = integer(ev, a[1])
    c = opt_int(ev, a, 2, 0 if rng.rows > 1 and rng.cols > 1 else 1)
    if not present(a, 2) and rng.rows == 1:
        r, c = 1, r  # una sola fila: INDICE(A1:E1; 3) es la tercera columna
    if r < 0 or c < 0 or r > rng.rows or c > rng.cols:
        raise xl.REF
    if r == 0 or c == 0:
        if not isinstance(raw, RefValue):
            raise xl.VALUE
        r0, r1 = (raw.r0, raw.r1) if r == 0 else (raw.r0 + r - 1, raw.r0 + r - 1)
        c0, c1 = (raw.c0, raw.c1) if c == 0 else (raw.c0 + c - 1, raw.c0 + c - 1)
        return RefValue(raw.sheet, r0, c0, r1, c1)
    if isinstance(raw, RefValue):
        return RefValue(raw.sheet, raw.r0 + r - 1, raw.c0 + c - 1, raw.r0 + r - 1, raw.c0 + c - 1)
    return rng.get(r - 1, c - 1)


@register("CHOOSE", "ELEGIR", "lookup", 2)
def CHOOSE(ev: Evaluator, a: list[Arg]) -> Result:
    i = integer(ev, a[0])
    if i < 1 or i >= len(a):
        raise xl.VALUE
    raw = a[i].raw()
    return 0.0 if raw is MISSING else raw


def _ref_arg(ev: Evaluator, a: list[Arg], i: int) -> RefValue | None:
    if not present(a, i):
        return None
    raw = a[i].raw()
    if not isinstance(raw, RefValue):
        raise xl.VALUE
    return raw


@register("ROW", "FILA", "lookup", 0, 1)
def ROW(ev: Evaluator, a: list[Arg]) -> Result:
    ref = _ref_arg(ev, a, 0)
    return float((ref.r0 if ref else ev.ctx.home_row) + 1)


@register("COLUMN", "COLUMNA", "lookup", 0, 1)
def COLUMN(ev: Evaluator, a: list[Arg]) -> Result:
    ref = _ref_arg(ev, a, 0)
    return float((ref.c0 if ref else ev.ctx.home_col) + 1)


@register("ROWS", "FILAS", "lookup", 1, 1)
def ROWS(ev: Evaluator, a: list[Arg]) -> Result:
    raw = a[0].raw()
    if isinstance(raw, RefValue | Area):
        return float(raw.rows)
    if isinstance(raw, XlError):
        raise raw
    return 1.0


@register("COLUMNS", "COLUMNAS", "lookup", 1, 1)
def COLUMNS(ev: Evaluator, a: list[Arg]) -> Result:
    raw = a[0].raw()
    if isinstance(raw, RefValue | Area):
        return float(raw.cols)
    if isinstance(raw, XlError):
        raise raw
    return 1.0


@register("ADDRESS", "DIRECCION", "lookup", 2, 5)
def ADDRESS(ev: Evaluator, a: list[Arg]) -> Result:
    r, c = integer(ev, a[0]), integer(ev, a[1])
    kind = opt_int(ev, a, 2, 1)
    a1_style = not present(a, 3) or boolean(ev, a[3])
    if not 1 <= r <= MAX_ROWS or not 1 <= c <= MAX_COLS or kind not in (1, 2, 3, 4):
        raise xl.VALUE
    abs_row, abs_col = kind in (1, 2), kind in (1, 3)
    if a1_style:
        out = f"{'$' if abs_col else ''}{col_letters(c - 1)}{'$' if abs_row else ''}{r}"
    else:
        out = f"R{r if abs_row else f'[{r}]'}C{c if abs_col else f'[{c}]'}"
    if present(a, 4):
        out = f"{quote_sheet(text(ev, a[4]))}!{out}"
    return out


_NAME_TEXT = re.compile(r"^[A-Za-z_À-ɏ][\w.À-ɏ]*$")


@register("INDIRECT", "INDIRECTO", "lookup", 1, 2, volatile=True)
def INDIRECT(ev: Evaluator, a: list[Arg]) -> Result:
    if present(a, 1) and not boolean(ev, a[1]):
        raise xl.REF  # estilo F1C1: pendiente
    ref_text = text(ev, a[0]).strip()
    if "[" in ref_text:  # INDIRECTO("Tabla1[Monto]"): una referencia a una tabla escrita como texto
        return _table_ref(ev, ref_text)
    sheet, _, body = ref_text.rpartition("!")
    try:
        ref = parse_ref(sheet or None, body)
    except ValueError as e:
        if not sheet and _NAME_TEXT.match(ref_text):  # INDIRECTO("Ventas"): un nombre definido que es un rango
            try:
                target = ev.name(ref_text.upper())
            except XlError:
                target = None
            if isinstance(target, RefValue):
                return target
        raise xl.REF from e
    return ev.resolve(ref)


def _table_ref(ev: Evaluator, ref_text: str) -> RefValue:
    j = ref_text.find("[")
    got = st.read(ref_text, 0, j) if j == 0 or _NAME_TEXT.match(ref_text[:j]) else None
    if got is None or got[1] != len(ref_text):
        raise xl.REF
    return ev.structured(got[0])


@register("OFFSET", "DESREF", "lookup", 3, 5, volatile=True)
def OFFSET(ev: Evaluator, a: list[Arg]) -> Result:
    base = a[0].raw()
    if not isinstance(base, RefValue):
        raise xl.VALUE
    dr, dc = integer(ev, a[1]), integer(ev, a[2])
    h = opt_int(ev, a, 3, base.rows)
    w = opt_int(ev, a, 4, base.cols)
    if h < 1 or w < 1:
        raise xl.REF
    r0, c0 = base.r0 + dr, base.c0 + dc
    if r0 < 0 or c0 < 0 or r0 + h > MAX_ROWS or c0 + w > MAX_COLS:
        raise xl.REF
    return RefValue(base.sheet, r0, c0, r0 + h - 1, c0 + w - 1)


@register("HYPERLINK", "HIPERVINCULO", "lookup", 1, 2)
def HYPERLINK(ev: Evaluator, a: list[Arg]) -> Result:
    label = value(ev, a[1]) if present(a, 1) else text(ev, a[0])
    return label
