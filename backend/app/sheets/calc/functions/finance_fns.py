"""Financieras (mismas fórmulas y convención de signos que Excel: lo que se paga es negativo)."""

import math

from app.sheets.calc import xl
from app.sheets.calc.functions.base import Arg, Evaluator, Result, num, numbers, opt_num, register


def _fv(rate: float, nper: float, pmt: float, pv: float, kind: float) -> float:
    if rate == 0:
        return -(pv + pmt * nper)
    g = math.pow(1 + rate, nper)
    return -(pv * g + pmt * (1 + rate * kind) * (g - 1) / rate)


def _pmt(rate: float, nper: float, pv: float, fv: float, kind: float) -> float:
    if nper == 0:
        raise xl.NUM
    if rate == 0:
        return -(pv + fv) / nper
    g = math.pow(1 + rate, nper)
    return -(rate * (fv + pv * g)) / ((1 + rate * kind) * (g - 1))


def _args(ev: Evaluator, a: list[Arg], n: int) -> list[float]:
    return [num(ev, a[i]) for i in range(n)]


@register("PMT", "PAGO", "finance", 3, 5)
def PMT(ev: Evaluator, a: list[Arg]) -> Result:
    rate, nper, pv = _args(ev, a, 3)
    return xl.check(_pmt(rate, nper, pv, opt_num(ev, a, 3, 0), 1 if opt_num(ev, a, 4, 0) else 0))


@register("FV", "VF", "finance", 3, 5)
def FV(ev: Evaluator, a: list[Arg]) -> Result:
    rate, nper, pmt = _args(ev, a, 3)
    return xl.check(_fv(rate, nper, pmt, opt_num(ev, a, 3, 0), 1 if opt_num(ev, a, 4, 0) else 0))


@register("PV", "VA", "finance", 3, 5)
def PV(ev: Evaluator, a: list[Arg]) -> Result:
    rate, nper, pmt = _args(ev, a, 3)
    fv, kind = opt_num(ev, a, 3, 0), 1 if opt_num(ev, a, 4, 0) else 0
    if rate == 0:
        return -(fv + pmt * nper)
    g = math.pow(1 + rate, nper)
    return xl.check(-(fv + pmt * (1 + rate * kind) * (g - 1) / rate) / g)


@register("NPER", "NPER", "finance", 3, 5)
def NPER(ev: Evaluator, a: list[Arg]) -> Result:
    rate, pmt, pv = _args(ev, a, 3)
    fv, kind = opt_num(ev, a, 3, 0), 1 if opt_num(ev, a, 4, 0) else 0
    if rate == 0:
        if pmt == 0:
            raise xl.NUM
        return -(pv + fv) / pmt
    num_ = pmt * (1 + rate * kind) - fv * rate
    den = pmt * (1 + rate * kind) + pv * rate
    if den == 0 or num_ / den <= 0 or rate <= -1:
        raise xl.NUM
    return xl.check(math.log(num_ / den) / math.log(1 + rate))


@register("RATE", "TASA", "finance", 3, 6)
def RATE(ev: Evaluator, a: list[Arg]) -> Result:
    nper, pmt, pv = _args(ev, a, 3)
    fv, kind = opt_num(ev, a, 3, 0), 1 if opt_num(ev, a, 4, 0) else 0
    rate = opt_num(ev, a, 5, 0.1)

    def balance(r: float) -> float:  # valor que debe ser 0 en la tasa buscada
        growth = math.pow(1 + r, nper)
        annuity = (growth - 1) / r if r else nper
        return pv * growth + pmt * (1 + r * kind) * annuity + fv

    for _ in range(100):  # Newton con derivada numérica
        if rate <= -1:
            raise xl.NUM
        f = balance(rate)
        h = 1e-7
        d = (balance(rate + h) - f) / h
        if d == 0:
            raise xl.NUM
        new = rate - f / d
        if abs(new - rate) < 1e-10:
            return new
        rate = new
    raise xl.NUM


@register("NPV", "VNA", "finance", 2)
def NPV(ev: Evaluator, a: list[Arg]) -> Result:
    rate = num(ev, a[0])
    if rate == -1:
        raise xl.DIV0
    return xl.check(math.fsum(v / math.pow(1 + rate, i + 1) for i, v in enumerate(numbers(ev, a[1:]))))


@register("IRR", "TIR", "finance", 1, 2)
def IRR(ev: Evaluator, a: list[Arg]) -> Result:
    flows = numbers(ev, a[:1])
    if not (any(v > 0 for v in flows) and any(v < 0 for v in flows)):
        raise xl.NUM
    rate = opt_num(ev, a, 1, 0.1)
    for _ in range(100):
        if rate <= -1:
            raise xl.NUM
        f = math.fsum(v / math.pow(1 + rate, i) for i, v in enumerate(flows))
        d = math.fsum(-i * v / math.pow(1 + rate, i + 1) for i, v in enumerate(flows))
        if d == 0:
            raise xl.NUM
        new = rate - f / d
        if abs(new - rate) < 1e-12:
            return new
        rate = new
    raise xl.NUM


def _ipmt(rate: float, per: float, nper: float, pv: float, fv: float, kind: int) -> float:
    if per < 1 or per > nper:
        raise xl.NUM
    pmt = _pmt(rate, nper, pv, fv, kind)
    if per == 1:
        ipmt = 0.0 if kind else -pv
    elif kind:
        ipmt = _fv(rate, per - 2, pmt, pv, 1) - pmt
    else:
        ipmt = _fv(rate, per - 1, pmt, pv, 0)
    return ipmt * rate


@register("IPMT", "PAGOINT", "finance", 4, 6)
def IPMT(ev: Evaluator, a: list[Arg]) -> Result:
    rate, per, nper, pv = _args(ev, a, 4)
    return xl.check(_ipmt(rate, per, nper, pv, opt_num(ev, a, 4, 0), 1 if opt_num(ev, a, 5, 0) else 0))


@register("PPMT", "PAGOPRIN", "finance", 4, 6)
def PPMT(ev: Evaluator, a: list[Arg]) -> Result:
    rate, per, nper, pv = _args(ev, a, 4)
    fv, kind = opt_num(ev, a, 4, 0), 1 if opt_num(ev, a, 5, 0) else 0
    return xl.check(_pmt(rate, nper, pv, fv, kind) - _ipmt(rate, per, nper, pv, fv, kind))


@register("SLN", "SLN", "finance", 3, 3)
def SLN(ev: Evaluator, a: list[Arg]) -> Result:
    cost, salvage, life = _args(ev, a, 3)
    if life == 0:
        raise xl.DIV0
    return (cost - salvage) / life


@register("EFFECT", "INT.EFECTIVO", "finance", 2, 2)
def EFFECT(ev: Evaluator, a: list[Arg]) -> Result:
    nominal, n = num(ev, a[0]), math.trunc(num(ev, a[1]))
    if nominal <= 0 or n < 1:
        raise xl.NUM
    return math.pow(1 + nominal / n, n) - 1


@register("NOMINAL", "TASA.NOMINAL", "finance", 2, 2)
def NOMINAL(ev: Evaluator, a: list[Arg]) -> Result:
    effect, n = num(ev, a[0]), math.trunc(num(ev, a[1]))
    if effect <= 0 or n < 1:
        raise xl.NUM
    return n * (math.pow(1 + effect, 1 / n) - 1)
