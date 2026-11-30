"""Ingeniería: conversiones entre bases (con complemento a dos de 10 dígitos para negativos, como Excel)."""

import math

from app.sheets.calc import xl
from app.sheets.calc.functions.base import Arg, Evaluator, Result, num, opt_num, present, register, text


def _from_base(s: str, base: int) -> float:
    s = s.strip()
    if not s or len(s) > 10:
        raise xl.NUM
    try:
        n = int(s, base)
    except ValueError as e:
        raise xl.NUM from e
    if len(s) == 10 and n >= base**10 // 2:  # complemento a dos
        n -= base**10
    return float(n)


def _to_base(ev: Evaluator, a: list[Arg], base: int, limit: int) -> Result:
    n = math.trunc(num(ev, a[0]))
    if not -limit <= n < limit:
        raise xl.NUM
    digits = {2: "b", 8: "o", 16: "X"}[base]
    if n < 0:
        return format(base**10 + n, digits)
    out = format(n, digits)
    if present(a, 1):
        places = math.trunc(num(ev, a[1]))
        if places < len(out) or places > 10:
            raise xl.NUM
        out = out.zfill(places)
    return out


@register("DEC2BIN", "DEC.A.BIN", "engineering", 1, 2)
def DEC2BIN(ev: Evaluator, a: list[Arg]) -> Result:
    return _to_base(ev, a, 2, 512)


@register("DEC2OCT", "DEC.A.OCT", "engineering", 1, 2)
def DEC2OCT(ev: Evaluator, a: list[Arg]) -> Result:
    return _to_base(ev, a, 8, 536870912)


@register("DEC2HEX", "DEC.A.HEX", "engineering", 1, 2)
def DEC2HEX(ev: Evaluator, a: list[Arg]) -> Result:
    return _to_base(ev, a, 16, 549755813888)


@register("BIN2DEC", "BIN.A.DEC", "engineering", 1, 1)
def BIN2DEC(ev: Evaluator, a: list[Arg]) -> Result:
    return _from_base(text(ev, a[0]), 2)


@register("OCT2DEC", "OCT.A.DEC", "engineering", 1, 1)
def OCT2DEC(ev: Evaluator, a: list[Arg]) -> Result:
    return _from_base(text(ev, a[0]), 8)


@register("HEX2DEC", "HEX.A.DEC", "engineering", 1, 1)
def HEX2DEC(ev: Evaluator, a: list[Arg]) -> Result:
    return _from_base(text(ev, a[0]), 16)


@register("DELTA", "DELTA", "engineering", 1, 2)
def DELTA(ev: Evaluator, a: list[Arg]) -> Result:
    return 1.0 if num(ev, a[0]) == opt_num(ev, a, 1, 0.0) else 0.0
