"""Biblioteca de funciones del Calculation Engine. Cada módulo registra su familia al importarse."""

from app.sheets.calc.functions import (  # noqa: F401  (registran sus funciones)
    database_fns,
    date_fns,
    engineering_fns,
    finance_fns,
    info_fns,
    logic_fns,
    lookup_fns,
    math_fns,
    stats_fns,
    text_fns,
)
from app.sheets.calc.functions.base import REGISTRY, lookup

VOLATILE = frozenset(name for name, fn in REGISTRY.items() if fn.volatile)

__all__ = ["REGISTRY", "VOLATILE", "lookup"]
