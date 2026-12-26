"""La tabla de datos con la que trabaja la IA: el bloque que rodea a la celda activa (o el rango elegido)."""

import re
import unicodedata
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import WorkbookSheet
from app.sheets import display, sorting
from app.sheets import tables as tbl
from app.sheets.calc import numfmt, xl
from app.sheets.calc.lexer import quote_sheet
from app.sheets.refs import Rect, col_letters

MAX_CELLS = 100_000
MAX_CATEGORIES = 50  # una columna de texto con más valores distintos (nombres, correos) no se resume por valor


def fold(s: str) -> str:
    """Para comparar palabras: sin mayúsculas, acentos ni signos."""
    plain = unicodedata.normalize("NFD", s.casefold())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[^\W_]+", plain))


@dataclass
class Item:
    r: int
    value: dict[str, Any]
    raw: str | None
    shown: str
    nf: str | None

    @property
    def number(self) -> float | None:
        return float(self.value["v"]) if self.value.get("t") == "n" else None


@dataclass
class Column:
    c: int
    name: str
    kind: str = "empty"  # number | date | text | logical | empty
    nf: str | None = None
    items: list[Item] = field(default_factory=list)
    errors: int = 0

    @property
    def letter(self) -> str:
        return col_letters(self.c)

    @cached_property
    def numbers(self) -> list[tuple[int, float]]:
        return [(x.r, n) for x in self.items if (n := x.number) is not None]

    @cached_property
    def by_row(self) -> dict[int, Item]:
        return {x.r: x for x in self.items}

    @cached_property
    def counts(self) -> Counter[str]:
        return Counter(x.shown.casefold() for x in self.items if x.shown)

    @cached_property
    def surface(self) -> dict[str, str]:
        """Cómo se escribe cada valor (la primera vez que aparece)."""
        out: dict[str, str] = {}
        for x in self.items:
            out.setdefault(x.shown.casefold(), x.shown)
        return out

    @property
    def is_category(self) -> bool:
        """Una columna que agrupa (zona, producto…): pocos valores y alguno se repite."""
        return self.kind == "text" and 2 <= len(self.counts) <= MAX_CATEGORIES and len(self.counts) < len(self.items)

    def date_of(self, r: int) -> date | None:
        x = self.by_row.get(r)
        try:
            return xl.serial_date(x.number) if x is not None and x.number is not None else None
        except (xl.XlError, ValueError, OverflowError):
            return None


@dataclass
class TableData:
    sheet: WorkbookSheet
    settings: dict[str, Any]
    region: Rect  # con los encabezados
    header: bool
    columns: list[Column]
    truncated: bool

    @property
    def r0(self) -> int:
        return self.region.r0 + (1 if self.header else 0)

    @property
    def r1(self) -> int:
        return self.region.r1

    @property
    def rows(self) -> int:
        return max(0, self.r1 - self.r0 + 1)

    @property
    def decimal(self) -> str:
        return str(self.settings["decimal"])

    def of(self, *kinds: str) -> list[Column]:
        return [x for x in self.columns if x.kind in kinds]

    @property
    def measures(self) -> list[Column]:
        """Las columnas de números que se pueden sumar: no los códigos ni los años."""
        return [x for x in self.of("number") if not is_code(x)]

    @property
    def label(self) -> str:
        return f"{quote_sheet(self.sheet.name)}!{self.region.label()}"

    def span(self, col: Column, *, sheet: bool = False) -> str:
        where = f"{quote_sheet(self.sheet.name)}!" if sheet else ""
        return f"{where}${col.letter}${self.r0 + 1}:${col.letter}${self.r1 + 1}"

    def fmt(self, n: float, nf: str | None = None) -> str:
        code = nf or ("#,##0.##" if n != int(n) else "#,##0")
        return display.display({"t": "n", "v": n}, code, self.settings).rstrip(self.decimal)

    def pct(self, x: float) -> str:
        return display.display({"t": "n", "v": x}, "0.0%", self.settings)


_CODE_NAMES = {"id", "folio", "codigo", "clave", "code", "sku", "cp", "telefono", "phone", "ano", "year", "zip"}


def is_code(col: Column) -> bool:
    return bool(set(fold(col.name).split()) & _CODE_NAMES)


def settle_header(labels: list[str], rows: list[list[str]]) -> bool:
    """Con todo de texto, Excel no distingue encabezados. Aquí cuentan como títulos si son distintos entre sí y
    ninguno se repite en su columna."""
    names = [fold(x) for x in labels]
    if not rows or not all(names) or len(set(names)) != len(names):
        return False
    return all(names[k] not in {fold(row[k]) for row in rows if row[k]} for k in range(len(names)))


def load(
    db: Session, sheet: WorkbookSheet, settings: dict[str, Any], r: int, c: int, chosen: Rect | None = None
) -> TableData | None:
    """La tabla de la celda (r, c): la tabla con formato que la contiene, el rango elegido, el bloque de datos que la
    rodea o, si la celda está sola, el primer bloque de la hoja. None si la hoja no tiene datos."""
    header: bool | None = None
    box = next((t for t in tbl.load(sheet.tables) if chosen is None and Rect.from_list(t.range).contains(r, c)), None)
    if box is not None:
        region = Rect.from_list(box.range)
        region = Rect(region.r0, region.c0, region.r1 - (1 if box.totals else 0), region.c1)
        header = box.header
    elif chosen is not None and chosen.area > 1:
        found = sorting.trim(db, sheet, chosen)
        if found is None:
            return None
        region = found
    else:
        region = sorting.current_region(db, sheet, Rect(r, c, r, c))
        if _count(db, sheet, region, but=(r, c)) == 0:
            first = db.execute(
                text(
                    "SELECT row, col FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL "
                    "AND NOT (row = :r AND col = :c) ORDER BY row, col LIMIT 1"
                ),
                {"s": sheet.id, "r": r, "c": c},
            ).first()
            if first is None:
                return None
            region = sorting.current_region(db, sheet, Rect(first.row, first.col, first.row, first.col))
        trimmed = sorting.trim(db, sheet, region)
        if trimmed is None:
            return None
        region = trimmed
    return _read(db, sheet, settings, region, header)


def _count(db: Session, sheet: WorkbookSheet, rect: Rect, but: tuple[int, int]) -> int:
    return int(
        db.execute(
            text(
                "SELECT count(*) FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 "
                "AND :c1 AND input IS NOT NULL AND NOT (row = :r AND col = :c)"
            ),
            {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1, "r": but[0], "c": but[1]},
        ).scalar_one()
    )


def _read(db: Session, sheet: WorkbookSheet, settings: dict[str, Any], region: Rect, header: bool | None) -> TableData:
    rows = db.execute(
        text(
            "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 "
            "AND col BETWEEN :c0 AND :c1 AND value IS NOT NULL ORDER BY row, col LIMIT :lim"
        ),
        {"s": sheet.id, "r0": region.r0, "r1": region.r1, "c0": region.c0, "c1": region.c1, "lim": MAX_CELLS + 1},
    ).all()
    truncated = len(rows) > MAX_CELLS
    items: dict[int, list[Item]] = {}
    for x in rows[:MAX_CELLS]:
        nf = (x.style or {}).get("nf")
        shown = display.display(x.value, nf, settings)
        items.setdefault(x.col, []).append(Item(x.row, x.value, x.input, shown, nf))
    cols = sorted(items)
    if header is None:
        seen = sorting.describe(db, sheet, region, settings, expand=False)
        header = bool(seen["header"])
        if not header and region.r1 > region.r0:
            first = {c: next((i.shown for i in items[c] if i.r == region.r0 and i.value["t"] == "s"), "") for c in cols}
            grid: dict[int, dict[int, str]] = {}
            for c in cols:
                for i in items[c]:
                    if region.r0 < i.r <= region.r0 + 200:
                        grid.setdefault(i.r, {})[c] = i.shown
            header = settle_header([first[c] for c in cols], [[g.get(c, "") for c in cols] for g in grid.values()])
    columns = []
    for c in cols:
        title = next((i.shown for i in items[c] if header and i.r == region.r0), "")
        body = [i for i in items[c] if not (header and i.r == region.r0)]
        columns.append(_column(c, title, body))
    return TableData(sheet, settings, region, header, columns, truncated)


def _column(c: int, title: str, body: list[Item]) -> Column:
    kinds = Counter(x.value["t"] for x in body if x.value["t"] != "e" and (x.value["t"] != "s" or x.shown))
    col = Column(c, title.strip() or col_letters(c), items=[x for x in body if x.value["t"] != "e"])
    col.errors = len(body) - len(col.items)
    if kinds:
        main = kinds.most_common(1)[0][0]
        col.kind = {"n": "number", "s": "text", "b": "logical"}[main]
        if main == "n":
            col.nf = next((x.nf for x in body if x.value["t"] == "n" and x.nf), None)
            if numfmt.date_kind(col.nf) in ("date", "datetime"):
                col.kind = "date"
    return col


def require(table: TableData | None) -> TableData:
    if table is None or not table.columns or table.rows == 0:
        raise ApiError(422, "sheet.ai_no_data", "No hay datos aquí. Elige una celda dentro de tus datos.")
    return table


def sheet_of(sheets: list[WorkbookSheet], sheet_id: uuid.UUID) -> WorkbookSheet:
    found = next((s for s in sheets if s.id == sheet_id), None)
    if found is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    return found
