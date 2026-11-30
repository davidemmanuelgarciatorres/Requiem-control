"""Registro de funciones y utilidades compartidas (conversión de argumentos y criterios de SUMAR.SI/CONTAR.SI)."""

import contextlib
import math
import re
import unicodedata
from collections.abc import Callable, Iterator

from app.sheets.calc import xl
from app.sheets.calc.evaluator import MISSING, Arg, Evaluator, Fn, FnImpl, RefValue, Result
from app.sheets.calc.xl import BLANK, Area, Value, XlError

REGISTRY: dict[str, Fn] = {}
_ALIASES: dict[str, str] = {}


def _norm(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return plain.upper().removeprefix("_XLFN.")


def register(
    name: str, es: str, family: str, min_args: int = 0, max_args: int | None = None, *, volatile: bool = False
) -> Callable[[FnImpl], FnImpl]:
    def deco(impl: FnImpl) -> FnImpl:
        REGISTRY[name] = Fn(name, impl, min_args, max_args, family, es, volatile)
        for alias in (name, es):
            key = _norm(alias)
            if key in _ALIASES and _ALIASES[key] != name:
                raise RuntimeError(f"nombre repetido: {alias}")
            _ALIASES[key] = name
        return impl

    return deco


def lookup(name: str) -> Fn | None:
    return REGISTRY.get(_ALIASES.get(_norm(name), ""))


# ---- argumentos


def present(a: list[Arg], i: int) -> bool:
    return i < len(a) and not a[i].missing


def value(ev: Evaluator, arg: Arg) -> Value:
    v = arg.value()
    if isinstance(v, XlError):
        raise v
    return v


def num(ev: Evaluator, arg: Arg) -> float:
    return xl.to_number(value(ev, arg), ev.settings)


def opt_num(ev: Evaluator, a: list[Arg], i: int, default: float) -> float:
    return num(ev, a[i]) if present(a, i) else default


def integer(ev: Evaluator, arg: Arg) -> int:
    return math.trunc(num(ev, arg))


def opt_int(ev: Evaluator, a: list[Arg], i: int, default: int) -> int:
    return integer(ev, a[i]) if present(a, i) else default


def text(ev: Evaluator, arg: Arg) -> str:
    return xl.to_text(value(ev, arg), ev.settings)


def boolean(ev: Evaluator, arg: Arg) -> bool:
    return xl.to_bool(value(ev, arg))


def opt_bool(ev: Evaluator, a: list[Arg], i: int, default: bool) -> bool:
    return boolean(ev, a[i]) if present(a, i) else default


def area(ev: Evaluator, arg: Arg) -> Area:
    return ev.area(arg.raw())


def is_range(arg: Arg) -> bool:
    return isinstance(arg.raw(), RefValue | Area)


def result_text(s: str) -> str:
    if len(s) > 32767:  # máximo de Excel por celda
        raise xl.VALUE
    return s


def numbers(ev: Evaluator, args: list[Arg], *, errors: bool = True) -> list[float]:
    """Números como los toma SUMA: en rangos solo cuentan los números; directos, también lógicos y texto numérico."""
    out: list[float] = []
    for arg in args:
        if arg.missing:
            continue
        raw = arg.raw()
        if isinstance(raw, RefValue | Area):
            for v in ev.area(raw).values():
                if isinstance(v, XlError):
                    if errors:
                        raise v
                    continue
                if isinstance(v, float):
                    out.append(v)
            continue
        v = ev.scalar(raw)
        if isinstance(v, XlError):
            if errors:
                raise v
            continue
        if v is BLANK:
            continue
        if not errors:  # CONTAR: lo que no es número se ignora sin error
            with contextlib.suppress(XlError):
                out.append(xl.to_number(v, ev.settings))
            continue
        out.append(xl.to_number(v, ev.settings))
    return out


def all_values(ev: Evaluator, args: list[Arg]) -> Iterator[tuple[Value, bool]]:
    """Cada valor no vacío y si venía de un rango (para CONTARA, PROMEDIOA, Y, O…)."""
    for arg in args:
        if arg.missing:
            continue
        raw = arg.raw()
        if isinstance(raw, RefValue | Area):
            for v in ev.area(raw).values():
                yield v, True
        else:
            yield ev.scalar(raw), False


def same_shape(*areas: Area) -> bool:
    return all(a.rows == areas[0].rows and a.cols == areas[0].cols for a in areas)


# ---- criterios («>5», "<>x", "a*", 10, VERDADERO)

_OPS = ("<=", ">=", "<>", "<", ">", "=")


def wildcard_regex(pattern: str) -> re.Pattern[str]:
    out, i = "", 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "~" and i + 1 < len(pattern) and pattern[i + 1] in "*?~":
            out += re.escape(pattern[i + 1])
            i += 2
            continue
        out += ".*" if ch == "*" else "." if ch == "?" else re.escape(ch)
        i += 1
    return re.compile(out, re.IGNORECASE | re.DOTALL)


def wildcard_match(pattern: str, s: str) -> bool:
    return wildcard_regex(pattern).fullmatch(s) is not None


def _as_number(v: Value, ev: Evaluator) -> float | None:
    if isinstance(v, float):
        return v
    if isinstance(v, str) and v.strip():
        try:
            return xl.to_number(v, ev.settings)
        except XlError:
            return None
    return None


def criteria(ev: Evaluator, crit: Value) -> Callable[[Value], bool]:
    """Condición de SUMAR.SI, CONTAR.SI y las funciones BD, con las reglas de Excel."""
    if isinstance(crit, XlError):
        raise crit
    if isinstance(crit, bool):
        return lambda v: isinstance(v, bool) and v == crit
    if isinstance(crit, float):
        target = crit
        return lambda v: (n := _as_number(v, ev)) is not None and not isinstance(v, bool) and xl.compare(n, target) == 0
    if crit is BLANK:
        crit = ""
    s = str(crit)
    op = next((o for o in _OPS if s.startswith(o)), "")
    operand = s[len(op) :]
    if not op:
        op = "="
    if operand == "":
        if op == "=":
            return lambda v: v is BLANK or v == ""
        if op == "<>":
            return lambda v: not (v is BLANK or v == "")
        return lambda v: False
    target_num = _as_number(operand, ev)
    if target_num is not None:

        def numeric(v: Value) -> bool:
            n = _as_number(v, ev) if not isinstance(v, bool) else None
            if n is None:
                return op == "<>"
            c = xl.compare(n, target_num)
            return {"=": c == 0, "<>": c != 0, "<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]

        return numeric
    upper = operand.upper()
    if upper in ("TRUE", "FALSE", "VERDADERO", "FALSO"):
        b = upper in ("TRUE", "VERDADERO")
        if op in ("=", "<>"):
            return lambda v: (isinstance(v, bool) and v == b) == (op == "=")
    if op in ("=", "<>"):
        pattern = wildcard_regex(operand)

        def textual(v: Value) -> bool:
            hit = isinstance(v, str) and pattern.fullmatch(v) is not None
            return hit if op == "=" else not hit

        return textual

    def ordered(v: Value) -> bool:
        if not isinstance(v, str):
            return False
        c = xl.compare(v, operand)
        return {"<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]

    return ordered


__all__ = ["BLANK", "MISSING", "Area", "Arg", "Evaluator", "RefValue", "Result", "Value", "XlError", "register"]
