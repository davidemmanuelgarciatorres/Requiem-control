"""Libro en memoria para probar el Calculation Engine sin base de datos."""

from datetime import UTC, datetime
from typing import Any

from app.sheets import values as typed
from app.sheets.calc import structured as st
from app.sheets.calc import xl
from app.sheets.calc.evaluator import Evaluator
from app.sheets.calc.functions import lookup
from app.sheets.calc.lexer import PARSE_ERROR, is_formula
from app.sheets.calc.parser import Node, ParseError, parse
from app.sheets.calc.xl import BLANK, Area, Value
from app.sheets.refs import parse_a1


class MemoryBook:
    def __init__(
        self, sheets: dict[str, dict[str, Any]], settings: dict[str, Any] | None = None, now: datetime | None = None
    ) -> None:
        self.cells = {name: {parse_a1(k): v for k, v in cells.items()} for name, cells in sheets.items()}
        self.settings = {
            "locale": "es-MX",
            "decimal": ".",
            "dmy": True,
            "timezone": "America/Mexico_City",
            **(settings or {}),
        }
        self.clock = now or datetime(2026, 11, 30, 18, 0, tzinfo=UTC)
        self.cache: dict[tuple[str, int, int], Value] = {}
        self.visiting: set[tuple[str, int, int]] = set()
        self.names: dict[tuple[str | None, str], str] = {}  # (hoja de alcance o None, NOMBRE) → definición
        self.tables: list[st.TableGeom] = []
        self.hidden: dict[str, tuple[list[list[int]], list[list[int]]]] = {}  # hoja → (a mano, por un filtro)

    def define(self, name: str, formula: str, scope: str | None = None) -> None:
        self.names[(scope, name.upper())] = formula

    def table(self, name: str, sheet: str, first: str, last: str, header: bool = True, totals: bool = False) -> None:
        """Una tabla de `first` a `last` (sus columnas se llaman como sus encabezados)."""
        (r0, c0), (r1, c1) = parse_a1(first), parse_a1(last)
        columns = tuple(
            str(self.cells[sheet].get((r0, c), "")) if header else f"Columna{c - c0 + 1}" for c in range(c0, c1 + 1)
        )
        self.tables.append(st.TableGeom(name, sheet, (r0, c0, r1, c1), header, totals, columns))

    def sheet(self, name: str) -> str | None:
        return next((s for s in self.cells if s.casefold() == name.casefold()), None)

    def value(self, sheet: str, r: int, c: int) -> Value:
        key = (sheet, r, c)
        if key in self.cache:
            return self.cache[key]
        raw = self.cells[sheet].get((r, c))
        if raw is None:
            return BLANK
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, int | float):
            return float(raw)
        if is_formula(raw):
            if key in self.visiting:
                return xl.REF  # referencia circular
            self.visiting.add(key)
            try:
                out = self.formula(raw, sheet, r, c)
            finally:
                self.visiting.discard(key)
            self.cache[key] = out
            return out
        return xl.from_typed(typed.parse_input(raw, decimal=self.settings["decimal"], dmy=self.settings["dmy"]).value)

    def formula(self, text: str, sheet: str = "Datos", r: int = 99, c: int = 25) -> Value:
        try:
            node = parse(text, self.settings["decimal"])
        except ParseError:
            return xl.XlError(PARSE_ERROR)
        return Evaluator(_Ctx(self, sheet, r, c), lookup).calc(node)


class _Ctx:
    def __init__(self, book: MemoryBook, home: str, r: int, c: int) -> None:
        self.book = book
        self.home = home
        self.home_row = r
        self.home_col = c
        self.settings = book.settings

    def canonical_sheet(self, sheet: str) -> str:
        return self.book.sheet(sheet) or sheet

    def name(self, name: str) -> Node | None:
        raw = self.book.names.get((self.home, name)) or self.book.names.get((None, name))
        if raw is None:
            return None
        try:
            return parse(raw, self.settings["decimal"])
        except ParseError:
            return None

    def table(self, name: str | None) -> st.TableGeom | None:
        if name is None:  # la tabla donde está la fórmula
            mine = (t for t in self.book.tables if t.sheet == self.home and t.contains(self.home_row, self.home_col))
            return next(mine, None)
        return next((t for t in self.book.tables if t.name.upper() == name), None)

    def hidden_rows(self, sheet: str) -> tuple[list[list[int]], list[list[int]]]:
        return self.book.hidden.get(self.book.sheet(sheet) or sheet, ([], []))

    def formulas(self, sheet: str, r0: int, c0: int, r1: int, c1: int) -> dict[tuple[int, int], str]:
        cells = self.book.cells.get(self.book.sheet(sheet) or "", {})
        return {
            (r, c): v
            for (r, c), v in cells.items()
            if isinstance(v, str) and is_formula(v) and r0 <= r <= r1 and c0 <= c <= c1
        }

    def sheet_size(self, sheet: str) -> tuple[int, int] | None:
        return (1000, 26) if self.book.sheet(sheet) else None

    def cell(self, sheet: str, r: int, c: int) -> Value:
        name = self.book.sheet(sheet)
        return BLANK if name is None else self.book.value(name, r, c)

    def area(self, sheet: str, r0: int, c0: int, r1: int, c1: int) -> Area:
        name = self.book.sheet(sheet) or sheet
        cells = {}
        for r, c in list(self.book.cells.get(name, {})):
            if r0 <= r <= r1 and c0 <= c <= c1:
                v = self.book.value(name, r, c)
                if v is not BLANK:
                    cells[(r, c)] = v
        return Area(name, r0, c0, r1, c1, cells)

    def is_formula(self, sheet: str, r: int, c: int) -> bool:
        name = self.book.sheet(sheet)
        raw = self.book.cells.get(name or "", {}).get((r, c))
        return isinstance(raw, str) and is_formula(raw)

    def now(self) -> datetime:
        return self.book.clock
