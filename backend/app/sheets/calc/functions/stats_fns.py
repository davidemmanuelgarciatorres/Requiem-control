"""Estadísticas."""

import math
import statistics
from collections import Counter

from app.sheets.calc import xl
from app.sheets.calc.functions.base import (
    BLANK,
    Arg,
    Evaluator,
    RefValue,
    Result,
    XlError,
    all_values,
    area,
    criteria,
    num,
    numbers,
    present,
    register,
)
from app.sheets.calc.functions.math_fns import ifs_positions
from app.sheets.calc.xl import Area


@register("AVERAGE", "PROMEDIO", "stats", 1)
def AVERAGE(ev: Evaluator, a: list[Arg]) -> Result:
    vals = numbers(ev, a)
    if not vals:
        raise xl.DIV0
    return math.fsum(vals) / len(vals)


@register("AVERAGEA", "PROMEDIOA", "stats", 1)
def AVERAGEA(ev: Evaluator, a: list[Arg]) -> Result:
    vals: list[float] = []
    for v, from_range in all_values(ev, a):
        if isinstance(v, XlError):
            raise v
        if isinstance(v, bool):
            vals.append(1.0 if v else 0.0)
        elif isinstance(v, float):
            vals.append(v)
        elif isinstance(v, str):
            vals.append(0.0 if from_range else xl.to_number(v, ev.settings))
    if not vals:
        raise xl.DIV0
    return math.fsum(vals) / len(vals)


@register("COUNT", "CONTAR", "stats", 1)
def COUNT(ev: Evaluator, a: list[Arg]) -> Result:
    return float(len(numbers(ev, a, errors=False)))


@register("COUNTA", "CONTARA", "stats", 1)
def COUNTA(ev: Evaluator, a: list[Arg]) -> Result:
    return float(sum(1 for v, from_range in all_values(ev, a) if not (from_range and v is BLANK)))


@register("COUNTBLANK", "CONTAR.BLANCO", "stats", 1, 1)
def COUNTBLANK(ev: Evaluator, a: list[Arg]) -> Result:
    raw = a[0].raw()
    if not isinstance(raw, RefValue | Area):
        raise xl.VALUE
    rng = ev.area(raw)
    filled = sum(1 for v in rng.values() if not (v is BLANK or v == ""))
    return float(rng.rows * rng.cols - filled)


def _count_positions(ev: Evaluator, rng: Area, crit: xl.Value) -> int:
    test = criteria(ev, crit)
    if test(BLANK):  # el criterio acepta vacías: hay que recorrer todas las posiciones
        return sum(1 for i in range(rng.rows) for j in range(rng.cols) if test(rng.get(i, j)))
    return sum(1 for v in rng.values() if test(v))


@register("COUNTIF", "CONTAR.SI", "stats", 2, 2)
def COUNTIF(ev: Evaluator, a: list[Arg]) -> Result:
    return float(_count_positions(ev, area(ev, a[0]), a[1].value()))


@register("COUNTIFS", "CONTAR.SI.CONJUNTO", "stats", 2)
def COUNTIFS(ev: Evaluator, a: list[Arg]) -> Result:
    return float(len(ifs_positions(ev, a, 0)))


@register("AVERAGEIF", "PROMEDIO.SI", "stats", 2, 3)
def AVERAGEIF(ev: Evaluator, a: list[Arg]) -> Result:
    rng = area(ev, a[0])
    target = area(ev, a[2]) if present(a, 2) else rng
    test = criteria(ev, a[1].value())
    vals = []
    for i in range(rng.rows):
        for j in range(rng.cols):
            if test(rng.get(i, j)):
                v = target.cells.get((target.r0 + i, target.c0 + j), BLANK)
                if isinstance(v, XlError):
                    raise v
                if isinstance(v, float):
                    vals.append(v)
    if not vals:
        raise xl.DIV0
    return math.fsum(vals) / len(vals)


def _ifs_values(ev: Evaluator, a: list[Arg]) -> list[float]:
    target = area(ev, a[0])
    vals = []
    for i, j in ifs_positions(ev, a, 1, target):
        v = target.get(i, j)
        if isinstance(v, XlError):
            raise v
        if isinstance(v, float):
            vals.append(v)
    return vals


@register("AVERAGEIFS", "PROMEDIO.SI.CONJUNTO", "stats", 3)
def AVERAGEIFS(ev: Evaluator, a: list[Arg]) -> Result:
    vals = _ifs_values(ev, a)
    if not vals:
        raise xl.DIV0
    return math.fsum(vals) / len(vals)


@register("MAXIFS", "MAX.SI.CONJUNTO", "stats", 3)
def MAXIFS(ev: Evaluator, a: list[Arg]) -> Result:
    return max(_ifs_values(ev, a), default=0.0)


@register("MINIFS", "MIN.SI.CONJUNTO", "stats", 3)
def MINIFS(ev: Evaluator, a: list[Arg]) -> Result:
    return min(_ifs_values(ev, a), default=0.0)


@register("MAX", "MAX", "stats", 1)
def MAX(ev: Evaluator, a: list[Arg]) -> Result:
    return max(numbers(ev, a), default=0.0)


@register("MIN", "MIN", "stats", 1)
def MIN(ev: Evaluator, a: list[Arg]) -> Result:
    return min(numbers(ev, a), default=0.0)


@register("MEDIAN", "MEDIANA", "stats", 1)
def MEDIAN(ev: Evaluator, a: list[Arg]) -> Result:
    vals = numbers(ev, a)
    if not vals:
        raise xl.NUM
    return float(statistics.median(vals))


def _mode(ev: Evaluator, a: list[Arg]) -> Result:
    vals = numbers(ev, a)
    counts = Counter(vals)
    best = max(counts.values(), default=0)
    if best < 2:
        raise xl.NA
    return next(v for v in vals if counts[v] == best)  # el primero que aparece, como Excel


register("MODE", "MODA", "stats", 1)(_mode)
register("MODE.SNGL", "MODA.UNO", "stats", 1)(_mode)


def _kth(ev: Evaluator, a: list[Arg], largest: bool) -> Result:
    vals = sorted(numbers(ev, a[:1]), reverse=largest)
    k = math.ceil(num(ev, a[1]))
    if k < 1 or k > len(vals):
        raise xl.NUM
    return vals[k - 1]


@register("LARGE", "K.ESIMO.MAYOR", "stats", 2, 2)
def LARGE(ev: Evaluator, a: list[Arg]) -> Result:
    return _kth(ev, a, True)


@register("SMALL", "K.ESIMO.MENOR", "stats", 2, 2)
def SMALL(ev: Evaluator, a: list[Arg]) -> Result:
    return _kth(ev, a, False)


def _rank(ev: Evaluator, a: list[Arg]) -> Result:
    x = num(ev, a[0])
    vals = numbers(ev, a[1:2])
    ascending = present(a, 2) and num(ev, a[2]) != 0
    if not any(xl.compare(v, x) == 0 for v in vals):
        raise xl.NA
    better = sum(1 for v in vals if (v < x if ascending else v > x) and xl.compare(v, x) != 0)
    return float(better + 1)


register("RANK", "JERARQUIA", "stats", 2, 3)(_rank)
register("RANK.EQ", "JERARQUIA.EQV", "stats", 2, 3)(_rank)


def _var(vals: list[float], sample: bool) -> float:
    n = len(vals)
    if n < (2 if sample else 1):
        raise xl.DIV0
    mean = math.fsum(vals) / n
    return math.fsum((v - mean) ** 2 for v in vals) / (n - 1 if sample else n)


def _stat(name: str, es: str, sample: bool, root: bool) -> None:
    def impl(ev: Evaluator, a: list[Arg]) -> Result:
        v = _var(numbers(ev, a), sample)
        return math.sqrt(v) if root else v

    register(name, es, "stats", 1)(impl)


_stat("STDEV", "DESVEST", True, True)
_stat("STDEV.S", "DESVEST.M", True, True)
_stat("STDEV.P", "DESVEST.P", False, True)
_stat("STDEVP", "DESVESTP", False, True)
_stat("VAR", "VAR", True, False)
_stat("VAR.S", "VAR.S", True, False)
_stat("VAR.P", "VAR.P", False, False)
_stat("VARP", "VARP", False, False)


def _percentile(vals: list[float], k: float) -> float:
    if not vals or k < 0 or k > 1:
        raise xl.NUM
    s = sorted(vals)
    pos = k * (len(s) - 1)
    lo = math.floor(pos)
    if lo + 1 >= len(s):
        return s[lo]
    return s[lo] + (pos - lo) * (s[lo + 1] - s[lo])


def _percentile_fn(ev: Evaluator, a: list[Arg]) -> Result:
    return _percentile(numbers(ev, a[:1]), num(ev, a[1]))


register("PERCENTILE", "PERCENTIL", "stats", 2, 2)(_percentile_fn)
register("PERCENTILE.INC", "PERCENTIL.INC", "stats", 2, 2)(_percentile_fn)


def _quartile(ev: Evaluator, a: list[Arg]) -> Result:
    q = math.trunc(num(ev, a[1]))
    if q < 0 or q > 4:
        raise xl.NUM
    return _percentile(numbers(ev, a[:1]), q / 4)


register("QUARTILE", "CUARTIL", "stats", 2, 2)(_quartile)
register("QUARTILE.INC", "CUARTIL.INC", "stats", 2, 2)(_quartile)


@register("CORREL", "COEF.DE.CORREL", "stats", 2, 2)
def CORREL(ev: Evaluator, a: list[Arg]) -> Result:
    x, y = area(ev, a[0]), area(ev, a[1])
    if x.rows * x.cols != y.rows * y.cols:
        raise xl.NA
    pairs = []
    for i in range(max(x.used_rows(), y.used_rows(), 0)):
        for j in range(x.cols):
            u, v = x.get(i, j), y.get(i, j) if y.cols == x.cols else BLANK
            if isinstance(u, XlError):
                raise u
            if isinstance(v, XlError):
                raise v
            if isinstance(u, float) and isinstance(v, float):
                pairs.append((u, v))
    if len(pairs) < 2:
        raise xl.DIV0
    mx = math.fsum(p[0] for p in pairs) / len(pairs)
    my = math.fsum(p[1] for p in pairs) / len(pairs)
    sxy = math.fsum((p[0] - mx) * (p[1] - my) for p in pairs)
    sxx = math.fsum((p[0] - mx) ** 2 for p in pairs)
    syy = math.fsum((p[1] - my) ** 2 for p in pairs)
    if sxx == 0 or syy == 0:
        raise xl.DIV0
    return sxy / math.sqrt(sxx * syy)
