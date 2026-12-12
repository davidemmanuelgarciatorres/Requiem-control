"""Matemáticas y trigonometría."""

import bisect
import math
import random
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal
from functools import lru_cache
from typing import Any

from app.sheets.calc import xl
from app.sheets.calc.functions.base import (
    BLANK,
    Arg,
    Evaluator,
    RefValue,
    Result,
    XlError,
    area,
    criteria,
    integer,
    lookup,
    num,
    numbers,
    opt_int,
    opt_num,
    present,
    register,
    same_shape,
)
from app.sheets.calc.parser import ParseError, calls_in, parse
from app.sheets.calc.xl import Area, Value


def _round(x: float, digits: int, mode: str) -> float:
    """Redondeo decimal sobre las 15 cifras que guarda Excel (2.675 → 2.68, no 2.67 por el binario)."""
    q = Decimal(1).scaleb(-digits)
    d = Decimal(f"{x:.15g}").quantize(q, rounding=mode) if digits >= -15 else Decimal(0)
    return float(d)


@register("SUM", "SUMA", "math", 1)
def SUM(ev: Evaluator, a: list[Arg]) -> Result:
    return xl.check(math.fsum(numbers(ev, a)))


@register("PRODUCT", "PRODUCTO", "math", 1)
def PRODUCT(ev: Evaluator, a: list[Arg]) -> Result:
    vals = numbers(ev, a)
    return xl.check(math.prod(vals)) if vals else 0.0


# SUBTOTALES: número de función → la función que aplica (1 a 11; 101 a 111 también saltan las filas ocultas a mano).
_SUBTOTAL_FNS = {
    1: "AVERAGE",
    2: "COUNT",
    3: "COUNTA",
    4: "MAX",
    5: "MIN",
    6: "PRODUCT",
    7: "STDEV",
    8: "STDEVP",
    9: "SUM",
    10: "VAR",
    11: "VARP",
}
_NESTED = frozenset({"SUBTOTAL", "AGGREGATE"})


@lru_cache(maxsize=4096)
def _has_subtotal(raw: str, decimal: str) -> bool:
    """Si la fórmula usa SUBTOTALES (o AGREGAR): Excel no la cuenta para no sumar dos veces."""
    upper = raw.upper()
    if "SUBTOTAL" not in upper and "AGREGAR" not in upper and "AGGREGATE" not in upper:
        return False
    try:
        node = parse(raw, decimal)
    except ParseError:
        return False
    return any((fn := lookup(name)) is not None and fn.name in _NESTED for name in calls_in(node))


def _spans(raw: Any) -> list[tuple[int, int]]:
    return sorted((int(a), int(b)) for a, b in raw or [])


def _hidden(spans: list[tuple[int, int]], starts: list[int], r: int) -> bool:
    i = bisect.bisect_right(starts, r) - 1
    return i >= 0 and spans[i][0] <= r <= spans[i][1]


def _visible(ev: Evaluator, ref: RefValue, by_hand: bool) -> Area:
    """El rango sin las filas que oculta un filtro (con `by_hand`, tampoco las ocultas a mano) ni las celdas con
    otro SUBTOTALES. Las columnas ocultas sí cuentan, como en Excel."""
    data = ev.load(ref)
    rows = getattr(ev.ctx, "hidden_rows", None)
    manual, filtered = rows(ref.sheet) if rows else ([], [])
    spans = _spans([*filtered, *(manual if by_hand else [])])
    starts = [a for a, _ in spans]
    formulas = getattr(ev.ctx, "formulas", None)
    decimal = str(ev.settings.get("decimal", "."))
    found = formulas(ref.sheet, ref.r0, ref.c0, ref.r1, ref.c1) if formulas else {}
    nested = {k for k, raw in found.items() if _has_subtotal(raw, decimal)}
    if not spans and not nested:
        return data
    cells = {k: v for k, v in data.cells.items() if k not in nested and not (spans and _hidden(spans, starts, k[0]))}
    return Area(data.sheet, data.r0, data.c0, data.r1, data.c1, cells)


@register("SUBTOTAL", "SUBTOTALES", "math", 2, volatile=True)
def SUBTOTAL(ev: Evaluator, a: list[Arg]) -> Result:
    """Como Excel: no cuenta las filas que oculta un filtro ni otros SUBTOTALES; con 101 a 111, tampoco las filas
    ocultas a mano. Es volátil: se vuelve a calcular al ocultar o filtrar filas, que no cambian ninguna celda."""
    code = integer(ev, a[0])
    base = code - 100 if code > 100 else code
    if base not in _SUBTOTAL_FNS:
        raise xl.VALUE
    fn = lookup(_SUBTOTAL_FNS[base])
    assert fn is not None
    args: list[Arg] = []
    for arg in a[1:]:
        raw = arg.raw()
        if isinstance(raw, XlError):
            raise raw
        if not isinstance(raw, RefValue):
            raise xl.VALUE  # solo referencias, como en Excel
        args.append(Arg.given(_visible(ev, raw, code > 100), ev))
    return fn.impl(ev, args)


@register("SUMSQ", "SUMA.CUADRADOS", "math", 1)
def SUMSQ(ev: Evaluator, a: list[Arg]) -> Result:
    return xl.check(math.fsum(v * v for v in numbers(ev, a)))


@register("ABS", "ABS", "math", 1, 1)
def ABS(ev: Evaluator, a: list[Arg]) -> Result:
    return abs(num(ev, a[0]))


@register("SIGN", "SIGNO", "math", 1, 1)
def SIGN(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    return float((x > 0) - (x < 0))


@register("INT", "ENTERO", "math", 1, 1)
def INT(ev: Evaluator, a: list[Arg]) -> Result:
    return float(math.floor(num(ev, a[0])))


@register("TRUNC", "TRUNCAR", "math", 1, 2)
def TRUNC(ev: Evaluator, a: list[Arg]) -> Result:
    return _round(num(ev, a[0]), opt_int(ev, a, 1, 0), ROUND_DOWN)


@register("ROUND", "REDONDEAR", "math", 2, 2)
def ROUND(ev: Evaluator, a: list[Arg]) -> Result:
    return _round(num(ev, a[0]), integer(ev, a[1]), ROUND_HALF_UP)


@register("ROUNDUP", "REDONDEAR.MAS", "math", 2, 2)
def ROUNDUP(ev: Evaluator, a: list[Arg]) -> Result:
    return _round(num(ev, a[0]), integer(ev, a[1]), ROUND_UP)


@register("ROUNDDOWN", "REDONDEAR.MENOS", "math", 2, 2)
def ROUNDDOWN(ev: Evaluator, a: list[Arg]) -> Result:
    return _round(num(ev, a[0]), integer(ev, a[1]), ROUND_DOWN)


@register("MROUND", "REDOND.MULT", "math", 2, 2)
def MROUND(ev: Evaluator, a: list[Arg]) -> Result:
    x, m = num(ev, a[0]), num(ev, a[1])
    if m == 0:
        return 0.0
    if (x > 0 > m) or (x < 0 < m):
        raise xl.NUM
    return _round(x / m, 0, ROUND_HALF_UP) * m


@register("CEILING", "MULTIPLO.SUPERIOR", "math", 2, 2)
def CEILING(ev: Evaluator, a: list[Arg]) -> Result:
    x, s = num(ev, a[0]), num(ev, a[1])
    if s == 0 or x == 0:
        return 0.0
    if x > 0 > s:
        raise xl.NUM
    if x < 0 and s < 0:
        return -math.ceil(_clean(abs(x) / abs(s))) * abs(s)
    return math.ceil(_clean(x / s)) * s


@register("FLOOR", "MULTIPLO.INFERIOR", "math", 2, 2)
def FLOOR(ev: Evaluator, a: list[Arg]) -> Result:
    x, s = num(ev, a[0]), num(ev, a[1])
    if x == 0:
        return 0.0
    if s == 0:
        raise xl.DIV0
    if x > 0 > s:
        raise xl.NUM
    if x < 0 and s < 0:
        return -math.floor(_clean(abs(x) / abs(s))) * abs(s)
    return math.floor(_clean(x / s)) * s


def _clean(q: float) -> float:
    """3.0000000000000004 → 3 (evita que 0.3/0.1 suba un múltiplo de más)."""
    return float(f"{q:.12g}")


@register("CEILING.MATH", "MULTIPLO.SUPERIOR.MAT", "math", 1, 3)
def CEILING_MATH(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    s = abs(opt_num(ev, a, 1, 1.0)) or 1.0
    mode = opt_num(ev, a, 2, 0.0)
    if x < 0 and mode != 0:
        return -math.ceil(_clean(abs(x) / s)) * s
    return math.ceil(_clean(x / s)) * s


@register("FLOOR.MATH", "MULTIPLO.INFERIOR.MAT", "math", 1, 3)
def FLOOR_MATH(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    s = abs(opt_num(ev, a, 1, 1.0)) or 1.0
    mode = opt_num(ev, a, 2, 0.0)
    if x < 0 and mode != 0:
        return -math.floor(_clean(abs(x) / s)) * s
    return math.floor(_clean(x / s)) * s


@register("EVEN", "REDONDEA.PAR", "math", 1, 1)
def EVEN(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    n = math.ceil(abs(x))
    n += n % 2
    return float(math.copysign(n, x)) if x else 0.0


@register("ODD", "REDONDEA.IMPAR", "math", 1, 1)
def ODD(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    n = math.ceil(abs(x))
    if n % 2 == 0:
        n += 1
    return float(math.copysign(n, x)) if x else 1.0


@register("MOD", "RESIDUO", "math", 2, 2)
def MOD(ev: Evaluator, a: list[Arg]) -> Result:
    x, d = num(ev, a[0]), num(ev, a[1])
    if d == 0:
        raise xl.DIV0
    return xl.check(x - d * math.floor(x / d))


@register("QUOTIENT", "COCIENTE", "math", 2, 2)
def QUOTIENT(ev: Evaluator, a: list[Arg]) -> Result:
    x, d = num(ev, a[0]), num(ev, a[1])
    if d == 0:
        raise xl.DIV0
    return float(math.trunc(x / d))


@register("POWER", "POTENCIA", "math", 2, 2)
def POWER(ev: Evaluator, a: list[Arg]) -> Result:
    x, y = num(ev, a[0]), num(ev, a[1])
    if x == 0 and y == 0:
        raise xl.NUM
    if x == 0 and y < 0:
        raise xl.DIV0
    if x < 0 and not y.is_integer():
        raise xl.NUM
    return xl.check(math.pow(x, y))


@register("SQRT", "RAIZ", "math", 1, 1)
def SQRT(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    if x < 0:
        raise xl.NUM
    return math.sqrt(x)


@register("EXP", "EXP", "math", 1, 1)
def EXP(ev: Evaluator, a: list[Arg]) -> Result:
    return xl.check(math.exp(num(ev, a[0])))


@register("LN", "LN", "math", 1, 1)
def LN(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    if x <= 0:
        raise xl.NUM
    return math.log(x)


@register("LOG", "LOG", "math", 1, 2)
def LOG(ev: Evaluator, a: list[Arg]) -> Result:
    x, base = num(ev, a[0]), opt_num(ev, a, 1, 10.0)
    if x <= 0 or base <= 0:
        raise xl.NUM
    if base == 1:
        raise xl.DIV0
    return math.log(x, base)


@register("LOG10", "LOG10", "math", 1, 1)
def LOG10(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    if x <= 0:
        raise xl.NUM
    return math.log10(x)


@register("PI", "PI", "math", 0, 0)
def PI(ev: Evaluator, a: list[Arg]) -> Result:
    return math.pi


@register("FACT", "FACT", "math", 1, 1)
def FACT(ev: Evaluator, a: list[Arg]) -> Result:
    n = math.trunc(num(ev, a[0]))
    if n < 0 or n > 170:
        raise xl.NUM
    return float(math.factorial(n))


@register("COMBIN", "COMBINAT", "math", 2, 2)
def COMBIN(ev: Evaluator, a: list[Arg]) -> Result:
    n, k = math.trunc(num(ev, a[0])), math.trunc(num(ev, a[1]))
    if n < 0 or k < 0 or k > n:
        raise xl.NUM
    return xl.check(float(math.comb(n, k)))


def _ints(ev: Evaluator, a: list[Arg]) -> list[int]:
    vals = [math.trunc(v) for v in numbers(ev, a)]
    if any(v < 0 for v in vals):
        raise xl.NUM
    return vals


@register("GCD", "M.C.D", "math", 1)
def GCD(ev: Evaluator, a: list[Arg]) -> Result:
    return float(math.gcd(*_ints(ev, a)))


@register("LCM", "M.C.M", "math", 1)
def LCM(ev: Evaluator, a: list[Arg]) -> Result:
    vals = _ints(ev, a)
    return 0.0 if 0 in vals else xl.check(float(math.lcm(*vals)))


@register("RAND", "ALEATORIO", "math", 0, 0, volatile=True)
def RAND(ev: Evaluator, a: list[Arg]) -> Result:
    return random.random()  # noqa: S311 (no es criptográfico: es la función ALEATORIO de una hoja)


@register("RANDBETWEEN", "ALEATORIO.ENTRE", "math", 2, 2, volatile=True)
def RANDBETWEEN(ev: Evaluator, a: list[Arg]) -> Result:
    lo, hi = math.ceil(num(ev, a[0])), math.floor(num(ev, a[1]))
    if lo > hi:
        raise xl.NUM
    return float(random.randint(lo, hi))  # noqa: S311


def _cells(ev: Evaluator, arg: Arg) -> Area:
    return area(ev, arg)


@register("SUMPRODUCT", "SUMAPRODUCTO", "math", 1)
def SUMPRODUCT(ev: Evaluator, a: list[Arg]) -> Result:
    arrays = [_cells(ev, x) for x in a]
    if not same_shape(*arrays):
        raise xl.VALUE
    total = 0.0
    rows = max(x.used_rows() for x in arrays)
    cols = max(x.used_cols() for x in arrays)
    for i in range(max(rows, 0)):
        for j in range(max(cols, 0)):
            prod = 1.0
            for arr in arrays:
                v = arr.get(i, j)
                if isinstance(v, XlError):
                    raise v
                prod *= v if isinstance(v, float) else 0.0
            total += prod
    return xl.check(total)


def _matches(ev: Evaluator, crit_area: Area, crit: Value) -> list[tuple[int, int]]:
    test = criteria(ev, crit)
    out = []
    for i in range(crit_area.rows if crit_area.rows <= 100_000 else crit_area.used_rows()):
        for j in range(crit_area.cols):
            if test(crit_area.get(i, j)):
                out.append((i, j))
    return out


def ifs_positions(ev: Evaluator, a: list[Arg], start: int, size: Area | None = None) -> list[tuple[int, int]]:
    """Posiciones que cumplen todas las parejas (rango, criterio) desde el argumento `start`."""
    if (len(a) - start) % 2 or len(a) - start < 2:
        raise xl.VALUE
    pairs = [(_cells(ev, a[i]), a[i + 1].value()) for i in range(start, len(a), 2)]
    if size is not None and not same_shape(size, *[p[0] for p in pairs]):
        raise xl.VALUE
    if not same_shape(*[p[0] for p in pairs]):
        raise xl.VALUE
    hits: set[tuple[int, int]] | None = None
    for rng, crit in pairs:
        found = set(_matches(ev, rng, crit))
        hits = found if hits is None else hits & found
    return sorted(hits or set())


@register("SUMIF", "SUMAR.SI", "math", 2, 3)
def SUMIF(ev: Evaluator, a: list[Arg]) -> Result:
    rng = _cells(ev, a[0])
    target = _cells(ev, a[2]) if present(a, 2) else rng
    total = 0.0
    for i, j in _matches(ev, rng, a[1].value()):
        v = target.cells.get((target.r0 + i, target.c0 + j), BLANK)  # Excel usa el tamaño del primer rango
        if isinstance(v, XlError):
            raise v
        if isinstance(v, float):
            total += v
    return xl.check(total)


@register("SUMIFS", "SUMAR.SI.CONJUNTO", "math", 3)
def SUMIFS(ev: Evaluator, a: list[Arg]) -> Result:
    target = _cells(ev, a[0])
    total = 0.0
    for i, j in ifs_positions(ev, a, 1, target):
        v = target.get(i, j)
        if isinstance(v, XlError):
            raise v
        if isinstance(v, float):
            total += v
    return xl.check(total)


@register("SIN", "SENO", "math", 1, 1)
def SIN(ev: Evaluator, a: list[Arg]) -> Result:
    return math.sin(num(ev, a[0]))


@register("COS", "COS", "math", 1, 1)
def COS(ev: Evaluator, a: list[Arg]) -> Result:
    return math.cos(num(ev, a[0]))


@register("TAN", "TAN", "math", 1, 1)
def TAN(ev: Evaluator, a: list[Arg]) -> Result:
    return math.tan(num(ev, a[0]))


@register("ASIN", "ASENO", "math", 1, 1)
def ASIN(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    if not -1 <= x <= 1:
        raise xl.NUM
    return math.asin(x)


@register("ACOS", "ACOS", "math", 1, 1)
def ACOS(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    if not -1 <= x <= 1:
        raise xl.NUM
    return math.acos(x)


@register("ATAN", "ATAN", "math", 1, 1)
def ATAN(ev: Evaluator, a: list[Arg]) -> Result:
    return math.atan(num(ev, a[0]))


@register("ATAN2", "ATAN2", "math", 2, 2)
def ATAN2(ev: Evaluator, a: list[Arg]) -> Result:
    x, y = num(ev, a[0]), num(ev, a[1])  # Excel: ATAN2(x; y), al revés que math.atan2
    if x == 0 and y == 0:
        raise xl.DIV0
    return math.atan2(y, x)


@register("DEGREES", "GRADOS", "math", 1, 1)
def DEGREES(ev: Evaluator, a: list[Arg]) -> Result:
    return math.degrees(num(ev, a[0]))


@register("RADIANS", "RADIANES", "math", 1, 1)
def RADIANS(ev: Evaluator, a: list[Arg]) -> Result:
    return math.radians(num(ev, a[0]))


__all__ = ["ifs_positions"]
