"""Calculadora segura: evalúa expresiones aritméticas sin ejecutar código."""

import ast
import math
import operator
from collections.abc import Callable
from typing import Any

OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}  # fmt: skip
FUNCS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos,
    "atan": math.atan, "ln": math.log, "log": math.log10, "log2": math.log2, "exp": math.exp, "abs": abs,
    "round": round, "floor": math.floor, "ceil": math.ceil, "radians": math.radians, "degrees": math.degrees,
    "min": min, "max": max,
}  # fmt: skip
NAMES = {"pi": math.pi, "e": math.e}


class CalcError(ValueError):
    pass


def _power(a: float, b: float) -> Any:
    if abs(b) > 1000 or (abs(a) > 1 and abs(b) * math.log10(abs(a)) > 300):
        raise CalcError("El resultado es demasiado grande.")
    return a**b


def _eval(node: ast.expr) -> Any:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name) and node.id in NAMES:
        return NAMES[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        v = _eval(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow):
            return _power(a, b)
        if type(node.op) in OPS:
            return OPS[type(node.op)](a, b)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS and not node.keywords:
        return FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise CalcError("Solo se admiten números, + - * / // % ^ y funciones matemáticas.")


def calculate(expression: str) -> float | int:
    if len(expression) > 500:
        raise CalcError("La expresión es demasiado larga.")
    clean = expression.replace("^", "**").replace("×", "*").replace("÷", "/").replace("−", "-").strip()
    try:
        result = _eval(ast.parse(clean, mode="eval").body)
        if isinstance(result, complex) or (isinstance(result, float) and not math.isfinite(result)):
            raise CalcError("El resultado no es un número real.")
    except ZeroDivisionError as e:
        raise CalcError("División entre cero.") from e
    except (SyntaxError, TypeError, ValueError, OverflowError, RecursionError, MemoryError) as e:
        if isinstance(e, CalcError):
            raise
        raise CalcError("No entiendo esa expresión.") from e
    if isinstance(result, float):
        result = float(f"{result:.12g}")
        return int(result) if result.is_integer() and abs(result) < 1e15 else result
    return int(result)
