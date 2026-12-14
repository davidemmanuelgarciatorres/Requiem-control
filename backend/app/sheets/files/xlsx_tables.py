"""Tablas de Excel en XLSX (las partes `xl/tables/tableN.xml`, los «ListObject» de Excel).

Al importar, cada tabla del archivo pasa al modelo de REQUIEM (`app.sheets.tables`): nombre, rango, filas de
encabezado y de totales, estilo con sus opciones y columnas con lo que muestra cada una en la fila de totales. Lo
revisa después el servicio con las mismas reglas que una tabla creada en REQUIEM (`Applier.adopt_tables`).

Excel guarda «esta fila» en el archivo como `Tabla1[[#This Row],[Monto]]`; en la hoja se ve como `[@Monto]` (dentro
de la tabla) o `Tabla1[@Monto]` (fuera). Al importar se escribe así, como lo muestra Excel.
"""

from typing import Any

from openpyxl.utils.cell import range_boundaries
from openpyxl.worksheet.worksheet import Worksheet

from app.sheets import tables as tbl
from app.sheets.calc import rewrite as rw
from app.sheets.calc.lexer import is_formula
from app.sheets.files.formulas import from_excel
from app.sheets.files.model import Report, SheetData
from app.sheets.refs import MAX_COLS, MAX_ROWS

# Funciones de la fila de totales que guarda Excel (`totalsRowFunction`) y que REQUIEM conoce.
FILE_TOTALS = frozenset({"sum", "min", "max", "average", "count", "countNums", "stdDev", "var", "custom"})


def read(ws: Worksheet, out: SheetData, report: Report) -> None:
    """Las tablas de la hoja, en `out.tables` (sin identificador: lo pone el servicio al guardarlas)."""
    for t in ws.tables.values():
        name = str(t.displayName or t.name or "")
        item = _table(t, name, out, report)
        if item is None:
            report.warn("tables_invalid", out.name, item=name[:40] or None)
            continue
        out.tables.append(item)
    if out.tables:
        _short_this_row(out)


def _table(t: Any, name: str, out: SheetData, report: Report) -> dict[str, Any] | None:
    try:
        c0, r0, c1, r1 = range_boundaries(str(t.ref))
    except (TypeError, ValueError):
        return None
    if None in (c0, r0, c1, r1) or r1 > MAX_ROWS or c1 > MAX_COLS:
        return None
    header = t.headerRowCount is None or int(t.headerRowCount) != 0
    totals = bool(t.totalsRowCount)
    columns = list(t.tableColumns or [])
    if len(columns) != c1 - c0 + 1:
        return None
    info = t.tableStyleInfo
    style = str(info.name) if info is not None and info.name else None
    if style is not None and style not in tbl.STYLES:
        report.warn("table_styles", out.name, item=style[:40])  # un estilo propio del libro: REQUIEM no lo tiene
        style = None
    if t.autoFilter is not None and (t.autoFilter.filterColumn or t.autoFilter.sortState is not None):
        report.warn("table_filters", out.name, item=name[:40] or None)
    return {
        "name": name,
        "range": [r0 - 1, c0 - 1, r1 - 1, c1 - 1],
        "header": header,
        "totals": totals,
        "style": style,
        "banded_rows": bool(info is not None and info.showRowStripes),
        "banded_cols": bool(info is not None and info.showColumnStripes),
        "first_col": bool(info is not None and info.showFirstColumn),
        "last_col": bool(info is not None and info.showLastColumn),
        "filter_button": header and t.autoFilter is not None,
        "columns": [_column(col) for col in columns],
    }


def _column(col: Any) -> dict[str, Any]:
    """Una columna como la guarda Excel. Lo que muestra la fila de totales visible se vuelve a leer de sus celdas al
    guardar la tabla; esto sirve sobre todo cuando la fila de totales está oculta (Excel la recuerda)."""
    fn = str(col.totalsRowFunction) if col.totalsRowFunction in FILE_TOTALS else None
    formula = None
    if fn == "custom":
        text = getattr(col.totalsRowFormula, "attr_text", None) or (
            col.totalsRowFormula if isinstance(col.totalsRowFormula, str) else None
        )
        formula = from_excel("=" + str(text).lstrip("=")) if text else None
        if formula is None:
            fn = None
    label = str(col.totalsRowLabel)[: tbl.MAX_NAME] if col.totalsRowLabel and fn is None else None
    return {"name": str(col.name or ""), "total": fn, "label": label, "formula": formula}


def _short_this_row(out: SheetData) -> None:
    """`Tabla1[[#This Row],[Monto]]` → `[@Monto]` en las fórmulas de su tabla y `Tabla1[@Monto]` en las demás."""
    boxes = [(str(t["name"]), t["range"]) for t in out.tables]
    for (r, c), (raw, value, style) in list(out.cells.items()):
        if raw is None or "#" not in raw or not is_formula(raw):
            continue
        home = next((name for name, (r0, c0, r1, c1) in boxes if r0 <= r <= r1 and c0 <= c <= c1), None)
        new = rw.short_this_row(raw, ".", home)
        if new != raw:
            out.cells[(r, c)] = (new, value, style)
