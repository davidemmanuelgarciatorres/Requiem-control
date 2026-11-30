"""Información (ES.BLANCO, ESNUMERO, ESERROR, TIPO…). Nunca propagan el error que examinan."""

import math

from app.sheets.calc import xl
from app.sheets.calc.functions.base import BLANK, Arg, Evaluator, RefValue, Result, XlError, register, value


@register("ISBLANK", "ESBLANCO", "info", 1, 1)
def ISBLANK(ev: Evaluator, a: list[Arg]) -> Result:
    return a[0].value() is BLANK


@register("ISNUMBER", "ESNUMERO", "info", 1, 1)
def ISNUMBER(ev: Evaluator, a: list[Arg]) -> Result:
    return isinstance(a[0].value(), float)


@register("ISTEXT", "ESTEXTO", "info", 1, 1)
def ISTEXT(ev: Evaluator, a: list[Arg]) -> Result:
    return isinstance(a[0].value(), str)


@register("ISNONTEXT", "ESNOTEXTO", "info", 1, 1)
def ISNONTEXT(ev: Evaluator, a: list[Arg]) -> Result:
    return not isinstance(a[0].value(), str)


@register("ISLOGICAL", "ESLOGICO", "info", 1, 1)
def ISLOGICAL(ev: Evaluator, a: list[Arg]) -> Result:
    return isinstance(a[0].value(), bool)


@register("ISERROR", "ESERROR", "info", 1, 1)
def ISERROR(ev: Evaluator, a: list[Arg]) -> Result:
    return isinstance(a[0].value(), XlError)


@register("ISERR", "ESERR", "info", 1, 1)
def ISERR(ev: Evaluator, a: list[Arg]) -> Result:
    v = a[0].value()
    return isinstance(v, XlError) and v != xl.NA


@register("ISNA", "ESNOD", "info", 1, 1)
def ISNA(ev: Evaluator, a: list[Arg]) -> Result:
    return a[0].value() == xl.NA


@register("ISREF", "ESREF", "info", 1, 1)
def ISREF(ev: Evaluator, a: list[Arg]) -> Result:
    return isinstance(a[0].raw(), RefValue)


@register("ISFORMULA", "ESFORMULA", "info", 1, 1)
def ISFORMULA(ev: Evaluator, a: list[Arg]) -> Result:
    raw = a[0].raw()
    if not isinstance(raw, RefValue):
        raise xl.VALUE
    return ev.ctx.is_formula(raw.sheet, raw.r0, raw.c0)


def _parity(ev: Evaluator, a: list[Arg]) -> int:
    v = value(ev, a[0])
    if isinstance(v, bool):
        raise xl.VALUE
    return math.trunc(xl.to_number(v, ev.settings)) % 2


@register("ISEVEN", "ES.PAR", "info", 1, 1)
def ISEVEN(ev: Evaluator, a: list[Arg]) -> Result:
    return _parity(ev, a) == 0


@register("ISODD", "ES.IMPAR", "info", 1, 1)
def ISODD(ev: Evaluator, a: list[Arg]) -> Result:
    return _parity(ev, a) == 1


@register("NA", "NOD", "info", 0, 0)
def NA(ev: Evaluator, a: list[Arg]) -> Result:
    return xl.NA


@register("TYPE", "TIPO", "info", 1, 1)
def TYPE(ev: Evaluator, a: list[Arg]) -> Result:
    raw = a[0].raw()
    if isinstance(raw, RefValue) and (raw.rows > 1 or raw.cols > 1):
        return 64.0
    v = a[0].value()
    if isinstance(v, XlError):
        return 16.0
    if isinstance(v, bool):
        return 4.0
    if isinstance(v, str):
        return 2.0
    return 1.0


_ERROR_TYPES = {
    "#NULL!": 1,
    "#DIV/0!": 2,
    "#VALUE!": 3,
    "#REF!": 4,
    "#NAME?": 5,
    "#NUM!": 6,
    "#N/A": 7,
    "#SPILL!": 9,
    "#CALC!": 14,
}


@register("ERROR.TYPE", "TIPO.DE.ERROR", "info", 1, 1)
def ERROR_TYPE(ev: Evaluator, a: list[Arg]) -> Result:
    v = a[0].value()
    if isinstance(v, XlError) and v.code in _ERROR_TYPES:
        return float(_ERROR_TYPES[v.code])
    raise xl.NA


@register("N", "N", "info", 1, 1)
def N(ev: Evaluator, a: list[Arg]) -> Result:
    v = value(ev, a[0])
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    return v if isinstance(v, float) else 0.0
