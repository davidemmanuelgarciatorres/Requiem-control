"""Control de cifras: un modelo de lenguaje no puede inventar números.

Toda frase que redacta el modelo se compara con los hechos que calculó el motor. Una frase con una cifra que no está en
los hechos (tal cual, redondeada o como porcentaje) se quita completa, y se dice cuántas se quitaron.
"""

import re
from collections.abc import Iterable
from typing import Any

_NUMBER = re.compile(r"\d+(?:[.,  ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?")
_SENTENCES = re.compile(r"(?<=[.!?…])\s+|\n+")


def _readings(token: str) -> set[tuple[float, int]]:
    """Lo que puede significar una cifra escrita (1,234.5 · 1.234,5 · 12,5), con sus decimales."""
    token = token.replace(" ", "").replace(" ", "").rstrip(".,")
    out: set[tuple[float, int]] = set()
    for thousands, decimal in ((",", "."), (".", ",")):
        whole, _, part = token.replace(thousands, "").partition(decimal)
        grouped = re.fullmatch(rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+(?:{re.escape(decimal)}\d+)?", token)
        if thousands in token and not grouped:
            continue
        if whole.isdigit() and (not part or part.isdigit()):
            out.add((float(f"{whole}.{part or 0}"), len(part)))
    return out


def numbers_of(facts: Any) -> set[float]:
    """Todas las cifras de los hechos: los números y los escritos dentro de los textos."""
    out: set[float] = set()
    stack = [facts]
    while stack:
        x = stack.pop()
        if isinstance(x, bool) or x is None:
            continue
        if isinstance(x, int | float):
            out.add(abs(float(x)))
        elif isinstance(x, str):
            for m in _NUMBER.finditer(x):
                out |= {n for n, _ in _readings(m.group())}
        elif isinstance(x, dict):
            stack.extend(x.values())
            stack.extend(x.keys())
        elif isinstance(x, Iterable):
            stack.extend(x)
    return out


def supported(text: str, allowed: set[float]) -> bool:
    """¿Todas las cifras de la frase salen de los hechos?"""
    for m in _NUMBER.finditer(text):
        ok = any(
            abs(x - n) <= 0.5 * 10**-d + 1e-9 for n, d in _readings(m.group()) for a in allowed for x in (a, a * 100)
        )
        if not ok:
            return False
    return True


def keep_supported(text: str, facts: Any) -> tuple[str, int]:
    """El texto sin las frases con cifras que no están en los hechos, y cuántas se quitaron."""
    allowed = numbers_of(facts)
    kept, dropped = [], 0
    for sentence in (x.strip() for x in _SENTENCES.split(text)):
        if not sentence:
            continue
        if supported(sentence, allowed):
            kept.append(sentence)
        else:
            dropped += 1
    return " ".join(kept), dropped
