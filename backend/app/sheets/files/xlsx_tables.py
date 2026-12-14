"""Tablas de Excel en XLSX (las partes `xl/tables/tableN.xml`, los «ListObject» de Excel).

Al importar, cada tabla del archivo pasa al modelo de REQUIEM (`app.sheets.tables`): nombre, rango, filas de
encabezado y de totales, estilo con sus opciones y columnas con lo que muestra cada una en la fila de totales. Lo
revisa después el servicio con las mismas reglas que una tabla creada en REQUIEM (`Applier.adopt_tables`).

Excel guarda «esta fila» en el archivo como `Tabla1[[#This Row],[Monto]]`; en la hoja se ve como `[@Monto]` (dentro
de la tabla) o `Tabla1[@Monto]` (fuera). Al importar se escribe así, como lo muestra Excel.

El filtro de cada tabla (los botones de sus encabezados) se lee y se escribe como el de la hoja (`autofilter.py`):
los mismos criterios, en la parte de la tabla, y sus filas ocultas junto con las demás de la hoja.

Al exportar, cada tabla vuelve a ser una parte de tabla del archivo con su estilo, y las referencias de las fórmulas
se escriben como las guarda Excel: siempre con el nombre de la tabla y en inglés (`rewrite.file_form`).
"""

from collections.abc import Callable, Iterable
from typing import Any

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE as ILLEGAL_RE
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.table import Table, TableColumn, TableFormula, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

from app.sheets import tables as tbl
from app.sheets.calc import rewrite as rw
from app.sheets.calc.lexer import is_formula
from app.sheets.files import autofilter
from app.sheets.files.formulas import from_excel, to_excel
from app.sheets.files.model import Report, SheetData
from app.sheets.refs import MAX_COLS, MAX_ROWS

# Funciones de la fila de totales que guarda Excel (`totalsRowFunction`) y que REQUIEM conoce.
FILE_TOTALS = frozenset({"sum", "min", "max", "average", "count", "countNums", "stdDev", "var", "custom"})


def read(ws: Worksheet, out: SheetData, report: Report, dxfs: list[Any], color: Callable[[Any], str | None]) -> None:
    """Las tablas de la hoja, en `out.tables` (sin identificador: lo pone el servicio al guardarlas), y sus filtros,
    en `out.table_filters` (`dxfs` y `color`: para los filtros por color, como en el filtro de la hoja)."""
    for t in ws.tables.values():
        name = str(t.displayName or t.name or "")
        item = _table(t, name, out, report)
        if item is None:
            report.warn("tables_invalid", out.name, item=name[:40] or None)
            continue
        out.tables.append(item)
        if item["header"] and t.autoFilter is not None:
            columns = _filter_in(t.autoFilter, item, out, dxfs, color, report)
            if columns:
                out.table_filters.append({"range": item["range"], "columns": columns})
    if out.tables:
        _short_this_row(out)


def _filter_in(
    af: Any,
    item: dict[str, Any],
    out: SheetData,
    dxfs: list[Any],
    color: Callable[[Any], str | None],
    report: Report,
) -> dict[str, dict[str, Any]]:
    """Los criterios del filtro de una tabla (por columna de la hoja). El orden guardado (`sortState`) no hace falta:
    las filas ya están en ese orden."""
    r0, c0, r1, c1 = item["range"]
    last = r1 - int(item["totals"])  # el filtro no incluye la fila de totales
    columns: dict[str, dict[str, Any]] = {}
    for fc in af.filterColumn or []:
        col = c0 + int(fc.colId or 0)
        if not c0 <= col <= c1:
            continue
        criteria = autofilter.criteria_in(fc, out, col, r0, last, dxfs, color)
        if criteria is None:
            if autofilter.has_criteria(fc):
                report.warn("filter_criteria", out.name)
            continue
        columns[str(col)] = criteria
    return columns


def _table(t: Any, name: str, out: SheetData, report: Report) -> dict[str, Any] | None:
    try:
        c0, r0, c1, r1 = range_boundaries(str(t.ref))
    except (TypeError, ValueError):
        return None
    if c0 is None or r0 is None or c1 is None or r1 is None or r1 > MAX_ROWS or c1 > MAX_COLS:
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
        # Sin encabezados el archivo no guarda el filtro: al volver a mostrarlos, Excel pone los botones.
        "filter_button": t.autoFilter is not None if header else True,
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


# --------------------------------------------------------------------------- escribir


class FileRefs:
    """Las tablas del libro, para escribir las fórmulas con referencias a tablas como las guarda Excel."""

    def __init__(self, sheets: Iterable[Any]) -> None:
        self.by_sheet = {s.id: tbl.load(s.tables) for s in sheets}
        self.known = {t.name.upper() for items in self.by_sheet.values() for t in items}

    def formula(self, raw: str, decimal: str, sheet_id: Any = None, r: int = -1, c: int = -1) -> str:
        """`raw` con sus referencias a tablas en la forma del archivo; la tabla de la celda (r, c) es la de las
        referencias sin nombre (`[@Monto]`)."""
        if not self.known or ("[" not in raw and not any(k in raw.upper() for k in self.known)):
            return raw
        home = tbl.at(self.by_sheet.get(sheet_id, []), r, c)
        return rw.file_form(raw, decimal, home.name if home else None, self.known)


def write(
    ws: Worksheet, book: Any, tables: list[tbl.Table], refs: FileRefs, settings: dict[str, Any], sheets: dict[str, str]
) -> None:
    """Las tablas de la hoja como partes de tabla de Excel (después de escribir las celdas: los encabezados ya tienen
    el nombre de su columna como texto), con su filtro (las filas que oculta las escribe quien llama, con las
    demás)."""
    decimal = str(settings.get("decimal", "."))
    for t in tables:
        r0, c0, r1, c1 = t.range
        x = Table(displayName=t.name, name=t.name, ref=_a1(r0, c0, r1, c1), headerRowCount=int(t.header))
        if t.totals:
            x.totalsRowCount = 1
        elif not any(col.total or col.label for col in t.columns):
            x.totalsRowShown = False  # como Excel: la fila de totales nunca se mostró
        x.tableStyleInfo = TableStyleInfo(
            name=t.style,
            showFirstColumn=t.first_col,
            showLastColumn=t.last_col,
            showRowStripes=t.banded_rows,
            showColumnStripes=t.banded_cols,
        )
        x.tableColumns = [_column_out(i + 1, col, t.name, refs, decimal, sheets) for i, col in enumerate(t.columns)]
        if t.filters:  # los botones van en los encabezados; el filtro no incluye los totales
            x.autoFilter = AutoFilter(ref=_a1(r0, c0, r1 - int(t.totals), c1))
            x.autoFilter.filterColumn.extend(autofilter.columns_out(t.autofilter.columns, c0, book, settings))
        ws.add_table(x)


def _column_out(idx: int, col: tbl.Column, table: str, refs: FileRefs, decimal: str, sheets: dict[str, str]) -> Any:
    x = TableColumn(id=idx, name=ILLEGAL_RE.sub("", col.name))
    if col.total == "custom":
        text = to_excel(rw.file_form(col.formula, decimal, table, refs.known), decimal, sheets) if col.formula else None
        if text is not None:
            x.totalsRowFunction = "custom"
            x.totalsRowFormula = TableFormula(attr_text=ILLEGAL_RE.sub("", text))
    elif col.total is not None:
        x.totalsRowFunction = col.total
    elif col.label:
        x.totalsRowLabel = ILLEGAL_RE.sub("", col.label)
    return x


def _a1(r0: int, c0: int, r1: int, c1: int) -> str:
    return f"{get_column_letter(c0 + 1)}{r0 + 1}:{get_column_letter(c1 + 1)}{r1 + 1}"
