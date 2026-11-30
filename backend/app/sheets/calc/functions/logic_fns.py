"""Lógicas. SI, SI.ERROR, SI.CONJUNTO, CAMBIAR y ELEGIR solo calculan la parte que usan (como Excel)."""

from app.sheets.calc import xl
from app.sheets.calc.functions.base import (
    BLANK,
    MISSING,
    Arg,
    Evaluator,
    Result,
    XlError,
    all_values,
    boolean,
    register,
)


def _branch(arg: Arg) -> Result:
    raw = arg.raw()
    return 0.0 if raw is MISSING else raw  # SI(VERDADERO;) da 0


@register("IF", "SI", "logic", 1, 3)
def IF(ev: Evaluator, a: list[Arg]) -> Result:
    if boolean(ev, a[0]):
        return _branch(a[1]) if len(a) > 1 else True
    return _branch(a[2]) if len(a) > 2 else False


def _logicals(ev: Evaluator, a: list[Arg]) -> list[bool]:
    out: list[bool] = []
    for v, from_range in all_values(ev, a):
        if isinstance(v, XlError):
            raise v
        if isinstance(v, bool):
            out.append(v)
        elif isinstance(v, float):
            out.append(v != 0)
        elif isinstance(v, str) and not from_range:
            out.append(xl.to_bool(v))
    if not out:
        raise xl.VALUE
    return out


@register("AND", "Y", "logic", 1)
def AND(ev: Evaluator, a: list[Arg]) -> Result:
    return all(_logicals(ev, a))


@register("OR", "O", "logic", 1)
def OR(ev: Evaluator, a: list[Arg]) -> Result:
    return any(_logicals(ev, a))


@register("XOR", "XO", "logic", 1)
def XOR(ev: Evaluator, a: list[Arg]) -> Result:
    return sum(_logicals(ev, a)) % 2 == 1


@register("NOT", "NO", "logic", 1, 1)
def NOT(ev: Evaluator, a: list[Arg]) -> Result:
    return not boolean(ev, a[0])


@register("TRUE", "VERDADERO", "logic", 0, 0)
def TRUE(ev: Evaluator, a: list[Arg]) -> Result:
    return True


@register("FALSE", "FALSO", "logic", 0, 0)
def FALSE(ev: Evaluator, a: list[Arg]) -> Result:
    return False


@register("IFERROR", "SI.ERROR", "logic", 2, 2)
def IFERROR(ev: Evaluator, a: list[Arg]) -> Result:
    v = a[0].value()
    return _branch(a[1]) if isinstance(v, XlError) else a[0].raw()


@register("IFNA", "SI.ND", "logic", 2, 2)
def IFNA(ev: Evaluator, a: list[Arg]) -> Result:
    v = a[0].value()
    return _branch(a[1]) if v == xl.NA else a[0].raw()


@register("IFS", "SI.CONJUNTO", "logic", 2)
def IFS(ev: Evaluator, a: list[Arg]) -> Result:
    if len(a) % 2:
        raise xl.NA
    for i in range(0, len(a), 2):
        if boolean(ev, a[i]):
            return _branch(a[i + 1])
    raise xl.NA


@register("SWITCH", "CAMBIAR", "logic", 3)
def SWITCH(ev: Evaluator, a: list[Arg]) -> Result:
    target = a[0].value()
    if isinstance(target, XlError):
        raise target
    pairs = len(a) - 1
    for i in range(1, 1 + pairs - pairs % 2, 2):
        candidate = a[i].value()
        if isinstance(candidate, XlError):
            raise candidate
        if xl.compare(target if target is not BLANK else 0.0, candidate) == 0:
            return _branch(a[i + 1])
    if pairs % 2:
        return _branch(a[-1])
    raise xl.NA
