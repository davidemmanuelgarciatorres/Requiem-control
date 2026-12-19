"""El origen de una tabla dinámica: dónde está (una hoja y un rango, o una tabla del libro) y lo que tiene.

Como Excel, la primera fila del rango son los títulos de los campos (ninguno puede quedar vacío; los repetidos llevan
un número) y cada fila de abajo es un registro, también las ocultas o filtradas. Con una tabla, los campos son sus
columnas y los registros sus filas de datos (sin la de totales), así que la tabla dinámica crece con la tabla. De una
columna completa (`=Ventas!$A:$D`) se leen las filas hasta la última con datos.
"""

import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import WorkbookSheet
from app.sheets import tables as tbl
from app.sheets.calc import xl
from app.sheets.calc.xl import BLANK, Value
from app.sheets.charts import ChartRefError, parse_ref, ref_formula
from app.sheets.display import display
from app.sheets.pivot_engine import Source, unique_heads
from app.sheets.pivots import PivotError
from app.sheets.refs import MAX_ROWS, Rect, col_letters

MAX_SOURCE_CELLS = 200_000  # celdas con algo que se leen del origen (lo que cabe en una hoja)
MAX_RECORDS = 100_000
MAX_FIELDS = 1_000
_TABLE = re.compile(r"=([A-Za-z_\\][\w.\\]*)")
_CELLS = text(
    "SELECT row, col, value, style FROM sheet_cells WHERE sheet_id = :s "
    "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 LIMIT :lim"
)
_LAST = text("SELECT max(row) FROM sheet_cells WHERE sheet_id = :s AND col BETWEEN :c0 AND :c1 AND row >= :r0")


@dataclass
class Origin:
    sheet: WorkbookSheet
    rect: Rect  # los títulos y los registros
    table: tbl.Table | None = None


def _gone(message: str) -> PivotError:
    return PivotError("sheet.pivot_source", message)


def locate(db: Session, sheets: list[WorkbookSheet], source: str) -> Origin:
    """Dónde está el origen (con las hojas vivas del libro)."""
    m = _TABLE.fullmatch(source.strip())
    if m:
        for s in sheets:
            for t in tbl.load(s.tables):
                if t.name.casefold() == m.group(1).casefold():
                    r0, c0, _, c1 = t.range
                    return Origin(s, Rect(r0 if t.header else t.data.r0, c0, t.data.r1, c1), t)
        raise _gone("La tabla del origen ya no existe.")
    try:
        ref = parse_ref(source)
    except ChartRefError as e:
        raise _gone("El origen debe ser un rango con su hoja (=Ventas!$A$1:$D$200) o una tabla.") from e
    if ref is None:
        raise _gone("El rango del origen ya no existe (#REF!).")
    sheet = next((s for s in sheets if s.name.casefold() == (ref.sheet or "").casefold()), None)
    if sheet is None:
        raise _gone("La hoja del origen ya no existe.")
    if ref.c0 is None or ref.c1 is None:
        raise _gone("El origen debe ser un rango de columnas con títulos, no filas completas.")
    if ref.c1 - ref.c0 + 1 > MAX_FIELDS:
        raise PivotError("sheet.pivot_source_wide", "El origen tiene demasiadas columnas.", limit=MAX_FIELDS)
    r0 = ref.r0 if ref.r0 is not None else 0
    r1 = ref.r1 if ref.r1 is not None else MAX_ROWS - 1
    if ref.r1 is None or r1 - r0 > MAX_RECORDS:  # una columna completa: hasta la última fila con datos
        last = db.execute(_LAST, {"s": sheet.id, "c0": ref.c0, "c1": ref.c1, "r0": r0}).scalar()
        r1 = max(r0, min(r1, last if last is not None else r0))
    return Origin(sheet, Rect(r0, ref.c0, r1, ref.c1))


def as_range(origin: Origin) -> str:
    """El origen escrito como rango (cuando la tabla del origen se convierte en rango)."""
    r = origin.rect
    return ref_formula(origin.sheet.name, r.r0, r.c0, r.r1, r.c1)


def read(db: Session, sheets: list[WorkbookSheet], settings: dict[str, object], source: str) -> tuple[Origin, Source]:
    origin = locate(db, sheets, source)
    rect = origin.rect
    if rect.rows - 1 > MAX_RECORDS:
        raise PivotError("sheet.pivot_source_big", "El origen tiene demasiadas filas.", limit=MAX_RECORDS)
    found = db.execute(
        _CELLS,
        {"s": origin.sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1, "lim": MAX_SOURCE_CELLS + 1},
    ).all()
    if len(found) > MAX_SOURCE_CELLS:
        raise PivotError("sheet.pivot_source_big", "El origen tiene demasiadas celdas.", limit=MAX_SOURCE_CELLS)
    full = {"locale": "es-MX", "decimal": ".", **settings}
    width = rect.cols
    header = origin.table is None or origin.table.header
    records: list[list[Value]] = [[BLANK] * width for _ in range(rect.rows - (1 if header else 0))]
    fmts: list[str | None] = [None] * width
    raw_heads = [""] * width
    first = rect.r0 + (1 if header else 0)
    for x in found:
        j = x.col - rect.c0
        nf = (x.style or {}).get("nf")
        if header and x.row == rect.r0:
            raw_heads[j] = display(x.value, nf, full).strip()
            continue
        records[x.row - first][j] = xl.from_typed(x.value)
        if nf and fmts[j] is None:
            fmts[j] = nf
    if origin.table is not None:
        raw_heads = [c.name for c in origin.table.columns]
    for j, h in enumerate(raw_heads):
        if not h:
            raise PivotError(
                "sheet.pivot_header",
                "Cada columna del origen necesita un título en la primera fila.",
                column=col_letters(rect.c0 + j),
            )
    return origin, Source(unique_heads(raw_heads), records, fmts)
