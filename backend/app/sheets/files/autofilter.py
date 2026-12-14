"""El filtro automático en los archivos de Excel (XLSX): leerlo al importar y escribirlo al exportar.

Excel guarda el rango (`<autoFilter ref>`), un criterio por columna (`<filterColumn>`) y, aparte, las filas ocultas
(las que ocultaba el filtro al guardar junto con las ocultas a mano, sin distinguirlas). Al importar, cada criterio
se traduce al de REQUIEM y, ya con las celdas guardadas y calculadas, se reparten las filas ocultas del archivo: las
que el criterio también oculta son del filtro y las demás quedan ocultas a mano. Así la hoja se ve igual que en
Excel, y quitar el filtro no muestra lo que alguien ocultó a mano. Un criterio que REQUIEM no puede traducir (por
ícono) se avisa: sus filas siguen ocultas, como en el archivo, y se pueden mostrar con «Mostrar filas».

Al exportar se escribe lo mismo que Excel: el rango, los criterios (las fechas de una condición como número de serie,
«comienza por» y «contiene» con comodines, los colores como formato diferencial) y las filas que oculta el filtro.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any

from openpyxl.styles import Font, PatternFill
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.utils import get_column_letter, range_boundaries
from openpyxl.worksheet.filters import (
    ColorFilter,
    CustomFilter,
    CustomFilters,
    DynamicFilter,
    FilterColumn,
    Filters,
    Top10,
)
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import WorkbookSheet
from app.sheets import filtering, values
from app.sheets import tables as tbl
from app.sheets.calc import numfmt, xl
from app.sheets.files.model import Report, SheetData, ranges
from app.sheets.refs import MAX_COLS, MAX_ROWS

# Condición de Excel ↔ de REQUIEM (las de texto son «es igual» o «no es igual» con comodines).
_OPS_IN = {
    "equal": "eq",
    "notEqual": "ne",
    "greaterThan": "gt",
    "greaterThanOrEqual": "ge",
    "lessThan": "lt",
    "lessThanOrEqual": "le",
}
# (openpyxl declara estos atributos con sus valores exactos; las tablas de abajo ya solo tienen esos valores)
_OPS_OUT: dict[str, Any] = {v: k for k, v in _OPS_IN.items()}
_WILD_OUT: dict[str, tuple[Any, str]] = {
    "begins": ("equal", "{}*"),
    "not_begins": ("notEqual", "{}*"),
    "ends": ("equal", "*{}"),
    "not_ends": ("notEqual", "*{}"),
    "contains": ("equal", "*{}*"),
    "not_contains": ("notEqual", "*{}*"),
}
_PERIODS_IN = {
    "today": "today",
    "yesterday": "yesterday",
    "tomorrow": "tomorrow",
    "thisWeek": "this_week",
    "lastWeek": "last_week",
    "nextWeek": "next_week",
    "thisMonth": "this_month",
    "lastMonth": "last_month",
    "nextMonth": "next_month",
    "thisQuarter": "this_quarter",
    "lastQuarter": "last_quarter",
    "nextQuarter": "next_quarter",
    "thisYear": "this_year",
    "lastYear": "last_year",
    "nextYear": "next_year",
    "yearToDate": "year_to_date",
    **{f"Q{i}": f"q{i}" for i in range(1, 5)},
    **{f"M{i}": f"m{i}" for i in range(1, 13)},
}
_PERIODS_OUT: dict[str, Any] = {v: k for k, v in _PERIODS_IN.items()}
_BLANK_OPS: dict[bool, Any] = {True: "notEqual", False: "equal"}
NUMBER = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")
_SCAN_ROWS = 200  # filas que se miran para saber si una columna tiene fechas


# ---- importar


def read_xlsx(ws: Any, out: SheetData, dxfs: list[Any], color: Callable[[Any], str | None], report: Report) -> None:
    """El filtro de la hoja (`ws.auto_filter`) en `out.auto_filter`, con los criterios ya traducidos. Las fechas
    agrupadas de «Filtrar por valores» quedan en `dates` y se convierten en valores al guardar la hoja (`place`)."""
    af = ws.auto_filter
    if af is None or not af.ref:
        return
    try:
        min_col, min_row, max_col, max_row = range_boundaries(str(af.ref))
    except (TypeError, ValueError):
        report.warn("filters", ws.title)
        return
    if min_col is None or min_row is None or max_col is None or max_row is None:
        report.warn("filters", ws.title)
        return
    r0, c0 = min_row - 1, min_col - 1
    r1, c1 = min(max_row, MAX_ROWS) - 1, min(max_col, MAX_COLS) - 1
    if r1 - r0 > filtering.MAX_LINES or c0 > c1:
        report.warn("filters", ws.title)
        return
    columns: dict[str, dict[str, Any]] = {}
    for fc in af.filterColumn or []:
        col = c0 + int(fc.colId or 0)
        if not c0 <= col <= c1:
            continue
        criteria = criteria_in(fc, out, col, r0, r1, dxfs, color)
        if criteria is None:
            if has_criteria(fc):
                report.warn("filter_criteria", ws.title)
            continue
        columns[str(col)] = criteria
    out.auto_filter = {"range": [r0, c0, r1, c1], "columns": columns}


def has_criteria(fc: Any) -> bool:
    return any(
        getattr(fc, k, None) is not None
        for k in ("filters", "customFilters", "top10", "dynamicFilter", "colorFilter", "iconFilter")
    )


def criteria_in(
    fc: Any, out: SheetData, col: int, r0: int, r1: int, dxfs: list[Any], color: Callable[[Any], str | None]
) -> dict[str, Any] | None:
    """El criterio de REQUIEM para una columna del filtro del archivo (`filterColumn`; `r0` es la fila de títulos y
    `r1` la última de datos), o None si REQUIEM no lo tiene."""
    if fc.filters is not None:
        f = fc.filters
        items = [str(x)[: filtering.MAX_ITEM_CHARS] for x in (f.filter or []) if x is not None]
        dates = [
            [int(g.year), int(g.month) if g.month else None, int(g.day) if g.day else None]
            for g in (f.dateGroupItem or [])
            if g.year
        ]
        crit: dict[str, Any] = {"kind": "values", "items": items[: filtering.MAX_ITEMS], "blanks": bool(f.blank)}
        if dates:
            crit["dates"] = dates
        return crit
    if fc.customFilters is not None:
        rules = [_rule_in(cf, out, col, r0, r1) for cf in (fc.customFilters.customFilter or [])[:2]]
        if not rules or any(r is None for r in rules):
            return None
        # Con una sola regla «y»/«o» da igual; Excel no escribe `and` y REQUIEM la guarda como «y».
        return {"kind": "custom", "rules": rules, "any": len(rules) > 1 and not bool(fc.customFilters._and)}
    if fc.top10 is not None:
        t = fc.top10
        try:
            n = int(float(t.val if t.val is not None else 10))
        except (TypeError, ValueError):
            return None
        return {"kind": "top", "n": n, "percent": bool(t.percent), "bottom": t.top is False}
    if fc.dynamicFilter is not None:
        kind = str(fc.dynamicFilter.type or "")
        if kind in ("aboveAverage", "belowAverage"):
            return {"kind": "average", "below": kind == "belowAverage"}
        period = _PERIODS_IN.get(kind)
        return {"kind": "dynamic", "period": period} if period else None
    if fc.colorFilter is not None:
        cf = fc.colorFilter
        idx = int(cf.dxfId) if cf.dxfId is not None else -1
        dxf = dxfs[idx] if 0 <= idx < len(dxfs) else None
        if dxf is None:
            return None
        if cf.cellColor is False:
            font = getattr(dxf, "font", None)
            return {"kind": "color", "by": "font", "color": color(font.color) if font is not None else None}
        fill = getattr(dxf, "fill", None)
        shown = None
        if fill is not None:
            shown = color(getattr(fill, "bgColor", None)) or color(getattr(fill, "fgColor", None))
        return {"kind": "color", "by": "fill", "color": shown}
    return None  # por ícono (formato condicional): todavía no


def _rule_in(cf: Any, out: SheetData, col: int, r0: int, r1: int) -> dict[str, str] | None:
    op = _OPS_IN.get(str(cf.operator or "equal"))
    if op is None:
        return None
    val = "" if cf.val is None else str(cf.val)
    if val == " ":  # Excel escribe así «vacías»
        return {"op": op if op in ("eq", "ne") else "eq", "value": ""}
    if op in ("eq", "ne"):
        neg = "not_" if op == "ne" else ""
        head = val.startswith("*")
        tail = val.endswith("*") and not val.endswith("~*")
        core = val[1 if head else 0 : len(val) - 1 if tail else len(val)]
        if core and "*" not in core and "?" not in core and (head or tail):
            kind = "contains" if head and tail else "ends" if head else "begins"
            return {"op": neg + kind, "value": core[: filtering.MAX_RULE_CHARS]}
    return {"op": op, "value": serial_text(out, col, r0, r1, val)[: filtering.MAX_RULE_CHARS]}


def serial_text(out: SheetData, col: int, r0: int, r1: int, val: str) -> str:
    """Un número de una condición sobre una columna de fechas es una fecha (número de serie): se guarda en ISO, que vale
    con cualquier orden de día y mes. Cualquier otro valor queda igual."""
    if NUMBER.match(val) and date_column(out, col, r0, r1):
        try:
            y, m, d = xl.serial_ymd(math.floor(float(val)))
            return f"{y:04d}-{m:02d}-{d:02d}"
        except (xl.XlError, ValueError, OverflowError):
            pass
    return val


def date_column(out: SheetData, col: int, r0: int, r1: int) -> bool:
    """¿La columna tiene fechas? (la primera celda con un número, como «Filtros de fecha» de Excel)."""
    for r in range(r0 + 1, min(r1, r0 + _SCAN_ROWS) + 1):
        cell = out.cells.get((r, col))
        if cell is None or cell[1] is None or cell[1].get("t") != "n":
            continue
        return numfmt.date_kind((cell[2] or {}).get("nf")) is not None
    return False


def place(db: Session, sheet: WorkbookSheet, data: SheetData, settings: dict[str, Any], report: Report) -> None:
    """Guarda el filtro leído en la hoja ya creada (con sus celdas calculadas). Si el archivo no dice qué filas oculta
    el filtro (XLSX), reparte sus filas ocultas entre el filtro y las ocultas a mano; si lo dice (ODS), se respeta.
    Después, lo mismo con los filtros de sus tablas (`place_tables`)."""
    settings = filtering.full(settings)
    _place_sheet(db, sheet, data, settings, report)
    place_tables(db, sheet, data, settings, report)


def _criteria(
    db: Session,
    sheet: WorkbookSheet,
    state: filtering.FilterState,
    raw: dict[str, dict[str, Any]],
    settings: dict[str, Any],
    report: Report,
    name: str,
) -> None:
    """Los criterios leídos del archivo (`raw`, por columna) en `state.columns`, ya revisados: los números de una
    condición con el separador decimal del libro y las fechas agrupadas de «Filtrar por valores» como los textos de
    las fechas de la columna. El que no es válido se avisa."""
    comma = settings["decimal"] == ","
    for key, crit in raw.items():
        crit = dict(crit)
        if comma and crit.get("kind") == "custom":  # Excel escribe los números con punto
            crit["rules"] = [
                {**r, "value": r["value"].replace(".", ",")} if NUMBER.match(r["value"]) else r for r in crit["rules"]
            ]
        dates = crit.pop("dates", None)
        if dates:
            groups = [(int(y), m, d) for y, m, d in dates]
            extra = filtering.date_texts(db, sheet, state, int(key), groups, settings)
            crit["items"] = list(dict.fromkeys([*crit["items"], *extra]))[: filtering.MAX_ITEMS]
        try:
            state.columns[key] = filtering.FilterState(range=state.range, columns={key: crit}).columns[key]
        except ValidationError:
            report.warn("filter_criteria", name)


def _place_sheet(db: Session, sheet: WorkbookSheet, data: SheetData, settings: dict[str, Any], report: Report) -> None:
    raw = data.auto_filter
    if not raw:
        return
    try:
        state = filtering.FilterState(range=raw["range"], columns={})
    except ValidationError:
        report.warn("filters", data.name)
        return
    _criteria(db, sheet, state, raw["columns"], settings, report, data.name)
    known = raw.get("hidden")
    if known is not None:  # ODS: las filas que el archivo marca como filtradas (las demás ya quedaron a mano)
        state.hidden = [list(x) for x in known]
        sheet.auto_filter = filtering.dump(state)
        return
    r0, _, r1, _ = state.range
    inside: set[int] = set()
    outside: list[list[int]] = []
    for a, b in data.hidden_rows:
        if b <= r0 or a > r1:
            outside.append([a, b])
            continue
        if a <= r0:
            outside.append([a, r0])
        if b > r1:
            outside.append([r1 + 1, b])
        inside.update(range(max(a, r0 + 1), min(b, r1) + 1))
    ours: set[int] = set()
    if inside:
        for a, b in filtering.hidden_rows(db, sheet, state, settings):
            ours.update(r for r in range(a, b + 1) if r in inside)
    state.hidden = ranges(sorted(ours))
    sheet.auto_filter = filtering.dump(state)
    sheet.hidden_rows = sorted([*outside, *ranges(sorted(inside - ours))])


def place_tables(db: Session, sheet: WorkbookSheet, data: SheetData, settings: dict[str, Any], report: Report) -> None:
    """Los filtros de las tablas del archivo (XLSX), en las tablas ya guardadas en la hoja: sus criterios y, de las
    filas ocultas del archivo dentro de los datos de cada tabla, las que su filtro oculta (las demás quedan ocultas a
    mano, como con el filtro de la hoja). Una tabla que no se pudo guardar ya se avisó."""
    if not data.table_filters:
        return
    items = tbl.load(sheet.tables)
    claimed: list[list[int]] = []
    for raw in data.table_filters:
        i = next((k for k, t in enumerate(items) if t.range == list(raw["range"])), None)
        if i is None or not items[i].filters:
            continue
        table = items[i]
        if table.data.rows > filtering.MAX_LINES:  # demasiado grande para filtrarla aquí: sus filas quedan ocultas
            report.warn("filter_criteria", data.name)
            continue
        state = table.filter_state()
        _criteria(db, sheet, state, raw["columns"], settings, report, data.name)
        if not state.columns:
            continue
        r0, r1 = state.range[0], state.range[2]
        inside = {r for a, b in data.hidden_rows for r in range(max(a, r0 + 1), min(b, r1) + 1)}
        ours: set[int] = set()
        if inside:
            for a, b in filtering.hidden_rows(db, sheet, state, settings):
                ours.update(r for r in range(a, b + 1) if r in inside)
        found = tbl.TableFilter(columns=state.columns, hidden=ranges(sorted(ours)))
        try:
            items[i] = tbl.Table.model_validate(
                {**table.model_dump(mode="json"), "autofilter": found.model_dump(mode="json")}
            )
            tbl.check_limits(items)
        except (ValidationError, ApiError):
            items[i] = table
            report.warn("filter_criteria", data.name)
            continue
        claimed.extend(found.hidden)
    sheet.tables = tbl.dump(items)
    if claimed:
        sheet.hidden_rows = subtract_spans(sheet.hidden_rows or [], claimed)


# ---- exportar


def write_xlsx(ws: Any, book: Any, state: filtering.FilterState, settings: dict[str, Any]) -> None:
    """El filtro de la hoja en `ws.auto_filter` (las filas que oculta las escribe quien llama, con las demás)."""
    r0, c0, r1, c1 = state.range
    ws.auto_filter.ref = f"{get_column_letter(c0 + 1)}{r0 + 1}:{get_column_letter(c1 + 1)}{r1 + 1}"
    ws.auto_filter.filterColumn.extend(columns_out(state.columns, c0, book, settings))


def columns_out(columns: dict[str, Any], c0: int, book: Any, settings: dict[str, Any]) -> list[FilterColumn]:
    """Los criterios de un filtro (el de la hoja o el de una tabla que empieza en la columna `c0`) como los guarda
    Excel (`filterColumn`, con la columna contada desde la primera del filtro)."""
    full = filtering.full(settings)
    out = []
    for key in sorted(columns, key=int):
        fc = _column_out(columns[key], int(key) - c0, book, full)
        if fc is not None:
            out.append(fc)
    return out


def _column_out(crit: Any, col_id: int, book: Any, settings: dict[str, Any]) -> FilterColumn | None:
    if isinstance(crit, filtering.ValuesFilter):
        return FilterColumn(colId=col_id, filters=Filters(blank=True if crit.blanks else None, filter=list(crit.items)))
    if isinstance(crit, filtering.CustomFilter):
        rules = crit.rules
        if len(rules) == 1 and rules[0].op == "eq" and rules[0].value == "":
            return FilterColumn(colId=col_id, filters=Filters(blank=True))
        out = [_rule_out(rule, settings) for rule in rules]
        return FilterColumn(
            colId=col_id,
            customFilters=CustomFilters(_and=True if len(out) > 1 and not crit.any else None, customFilter=out),
        )
    if isinstance(crit, filtering.TopFilter):
        return FilterColumn(
            colId=col_id, top10=Top10(top=None if not crit.bottom else False, percent=crit.percent or None, val=crit.n)
        )
    if isinstance(crit, filtering.AverageFilter):
        return FilterColumn(
            colId=col_id, dynamicFilter=DynamicFilter(type="belowAverage" if crit.below else "aboveAverage")
        )
    if isinstance(crit, filtering.DateFilter):
        return FilterColumn(colId=col_id, dynamicFilter=DynamicFilter(type=_PERIODS_OUT[crit.period]))
    if isinstance(crit, filtering.ColorFilter) and crit.color:
        argb = "FF" + crit.color[1:].upper()
        if crit.by == "fill":
            dxf = DifferentialStyle(fill=PatternFill(patternType="solid", fgColor=argb, bgColor=argb))
        else:
            dxf = DifferentialStyle(font=Font(color=argb))
        idx = book._differential_styles.add(dxf)
        return FilterColumn(
            colId=col_id, colorFilter=ColorFilter(dxfId=idx, cellColor=False if crit.by == "font" else None)
        )
    return None  # «sin relleno» o «automático»: Excel no tiene cómo escribirlo; las filas quedan ocultas


def _rule_out(rule: filtering.Rule, settings: dict[str, Any]) -> CustomFilter:
    if rule.value == "":
        return CustomFilter(operator=_BLANK_OPS[rule.op.startswith("n")], val=" ")
    if rule.op in _WILD_OUT:
        operator, pattern = _WILD_OUT[rule.op]
        return CustomFilter(operator=operator, val=pattern.format(rule.value))
    parsed = values.parse_input(rule.value, decimal=str(settings["decimal"]), dmy=bool(settings["dmy"]))
    v = parsed.value
    if v is not None and v.get("t") == "n":  # números y fechas: Excel compara con el número (de serie)
        n = float(v["v"])
        return CustomFilter(operator=_OPS_OUT[rule.op], val=str(int(n)) if n.is_integer() else repr(n))
    return CustomFilter(operator=_OPS_OUT[rule.op], val=rule.value)


def merged_hidden(sheet: Any) -> list[list[int]]:
    """Las filas ocultas a mano y las que ocultan los filtros (el de la hoja y los de sus tablas), unidas en tramos
    (Excel las guarda juntas)."""
    return merge_spans(sheet.hidden_rows or [], filtering.filtered_spans(sheet))


def subtract_spans(spans: list[list[int]], cut: list[list[int]]) -> list[list[int]]:
    """Los tramos de `spans` sin las filas de `cut` (los dos, listas de tramos [desde, hasta])."""
    cuts = merge_spans(cut)
    out: list[list[int]] = []
    j = 0
    for s, e in merge_spans(spans):
        while j < len(cuts) and cuts[j][1] < s:
            j += 1
        cur, k = s, j
        while k < len(cuts) and cuts[k][0] <= e:
            a, b = cuts[k]
            if a > cur:
                out.append([cur, a - 1])
            cur = max(cur, b + 1)
            k += 1
        if cur <= e:
            out.append([cur, e])
    return out


def merge_spans(*lists: Any) -> list[list[int]]:
    """Tramos [desde, hasta] de varias listas, ordenados y unidos donde se tocan o se pisan."""
    spans = sorted([int(a), int(b)] for group in lists for a, b in group)
    out: list[list[int]] = []
    for a, b in spans:
        if out and a <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out
