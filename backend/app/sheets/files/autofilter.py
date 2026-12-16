"""El filtro automático en los archivos de Excel (XLSX): leerlo al importar y escribirlo al exportar.

Excel guarda el rango (`<autoFilter ref>`), un criterio por columna (`<filterColumn>`) y, aparte, las filas ocultas
(las que ocultaba el filtro al guardar junto con las ocultas a mano, sin distinguirlas). Al importar, cada criterio
se traduce al de REQUIEM y, ya con las celdas guardadas y calculadas, se reparten las filas ocultas del archivo: las
que el criterio también oculta son del filtro y las demás quedan ocultas a mano. Así la hoja se ve igual que en
Excel, y quitar el filtro no muestra lo que alguien ocultó a mano. Un criterio que REQUIEM no puede traducir (por
ícono) se avisa: sus filas siguen ocultas, como en el archivo, y se pueden mostrar con «Mostrar filas».

Al exportar se escribe lo mismo que Excel: el rango, los criterios (las fechas de una condición como número de serie,
«comienza por» y «contiene» con comodines, los colores como formato diferencial) y las filas que oculta el filtro.

El filtro avanzado (Datos → Avanzadas) no lleva `<autoFilter>`: Excel pone la hoja «en modo filtro»
(`<sheetPr filterMode="1">`), guarda el rango de la lista en el nombre oculto `_xlnm._FilterDatabase` y el de criterios
en `_xlnm.Criteria` (los dos de la hoja) y oculta las filas. «Solo registros únicos» no se guarda en el archivo.
"""

from __future__ import annotations

import io
import math
import posixpath
import re
import uuid
import zipfile
from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree

from openpyxl.styles import Font, PatternFill
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.utils import absolute_coordinate, get_column_letter, quote_sheetname, range_boundaries
from openpyxl.workbook.defined_name import DefinedName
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


def place(
    db: Session,
    sheet: WorkbookSheet,
    data: SheetData,
    settings: dict[str, Any],
    report: Report,
    sheet_ids: list[uuid.UUID] | None = None,
) -> None:
    """Guarda el filtro leído en la hoja ya creada (con sus celdas calculadas). Si el archivo no dice qué filas oculta
    el filtro (XLSX), reparte sus filas ocultas entre el filtro y las ocultas a mano; si lo dice (ODS), se respeta.
    Después, lo mismo con los filtros de sus tablas (`place_tables`). `sheet_ids`: las hojas creadas, en el orden del
    archivo (los criterios de un filtro avanzado pueden estar en otra)."""
    settings = filtering.full(settings)
    if data.auto_filter.get("advanced") is not None:
        _place_advanced(sheet, data, sheet_ids or [], report)
    else:
        _place_sheet(db, sheet, data, settings, report)
    place_tables(db, sheet, data, settings, report)


def _place_advanced(sheet: WorkbookSheet, data: SheetData, sheet_ids: list[uuid.UUID], report: Report) -> None:
    """Un filtro avanzado leído del archivo: sus filas ocultas dentro de la lista son del filtro (las de fuera, a mano)
    y sus criterios se buscan en la hoja que dice el archivo (si no se puede, el filtro queda sin poder volver a
    aplicarse, con sus filas ocultas igual)."""
    raw = data.auto_filter
    adv = raw["advanced"]
    r0, _, r1, _ = raw["range"]
    known = raw.get("hidden")
    if known is not None:
        inside, outside = [list(x) for x in known], data.hidden_rows
    else:
        inside, outside = [], []
        for a, b in data.hidden_rows:
            if a <= r0:
                outside.append([a, min(b, r0)])
            if b > r1:
                outside.append([max(a, r1 + 1), b])
            if max(a, r0 + 1) <= min(b, r1):
                inside.append([max(a, r0 + 1), min(b, r1)])
    k = adv.get("criteria_index")
    target = sheet_ids[k] if isinstance(k, int) and 0 <= k < len(sheet_ids) else None
    crit = adv.get("criteria")
    lost = bool(adv.get("lost")) or (crit is not None and target is None)
    try:
        spec = filtering.AdvancedSpec(
            criteria=None if lost else crit,
            criteria_sheet=None if target is None or target == sheet.id else str(target),
            unique=bool(adv.get("unique")),
            lost=lost,
        )
        state = filtering.FilterState(range=raw["range"], hidden=merge_spans(inside), advanced=spec)
    except ValidationError:
        report.warn("filters", data.name)
        sheet.hidden_rows = merge_spans(data.hidden_rows)
        return
    if lost and not adv.get("lost"):  # (si el archivo no los tenía, ya se avisó al leerlo)
        report.warn("filter_criteria", data.name)
    sheet.auto_filter = filtering.dump(state)
    sheet.hidden_rows = merge_spans(outside)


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


def write_xlsx(
    ws: Any, book: Any, state: filtering.FilterState, settings: dict[str, Any], titles: dict[str, str] | None = None
) -> None:
    """El filtro de la hoja en `ws.auto_filter` (las filas que oculta las escribe quien llama, con las demás). Un filtro
    avanzado va como lo guarda Excel (`titles`: id de cada hoja → su nombre en el archivo, para sus criterios)."""
    if state.advanced is not None:
        return _write_advanced(ws, state, titles or {})
    r0, c0, r1, c1 = state.range
    ws.auto_filter.ref = f"{get_column_letter(c0 + 1)}{r0 + 1}:{get_column_letter(c1 + 1)}{r1 + 1}"
    ws.auto_filter.filterColumn.extend(columns_out(state.columns, c0, book, settings))


def _box(r0: int, c0: int, r1: int, c1: int) -> str:
    return absolute_coordinate(f"{get_column_letter(c0 + 1)}{r0 + 1}:{get_column_letter(c1 + 1)}{r1 + 1}")


def _write_advanced(ws: Any, state: filtering.FilterState, titles: dict[str, str]) -> None:
    spec = state.advanced
    assert spec is not None
    ws.sheet_properties.filterMode = True
    own = quote_sheetname(ws.title)
    ws.defined_names["_xlnm._FilterDatabase"] = DefinedName(
        "_xlnm._FilterDatabase", attr_text=f"{own}!{_box(*state.range)}", hidden=True
    )
    if spec.criteria is None or spec.lost:
        return
    title = ws.title if spec.criteria_sheet is None else titles.get(spec.criteria_sheet)
    if title is not None:
        ws.defined_names["_xlnm.Criteria"] = DefinedName(
            "_xlnm.Criteria", attr_text=f"{quote_sheetname(title)}!{_box(*spec.criteria)}"
        )


# Nombres internos de Excel para el filtro avanzado (en workbook.xml, de una hoja: `localSheetId`).
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_REF = re.compile(r"^(?:'((?:[^']|'')+)'|([^'!]+))!\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?$")


def _sheet_ref(text: str) -> tuple[str, list[int]] | None:
    """`'Hoja 1'!$A$1:$C$3` → ("Hoja 1", [r0, c0, r1, c1]); None si no es un rango de una hoja (p. ej. #REF!)."""
    m = _REF.match(text.strip())
    if m is None:
        return None
    sheet = (m[1] or "").replace("''", "'") if m[1] is not None else (m[2] or "")
    try:
        min_col, min_row, max_col, max_row = range_boundaries(f"{m[3]}{m[4]}:{m[5] or m[3]}{m[6] or m[4]}")
    except (TypeError, ValueError):
        return None
    if min_col is None or min_row is None or max_col is None or max_row is None:
        return None
    if max_row > MAX_ROWS or max_col > MAX_COLS:
        return None
    return sheet, [min_row - 1, min_col - 1, max_row - 1, max_col - 1]


def read_advanced_xlsx(content: bytes, sheets: list[SheetData], report: Report) -> None:
    """Los filtros avanzados del libro: una hoja sin `<autoFilter>` con `_xlnm._FilterDatabase` y `_xlnm.Criteria`
    (de esa hoja) tiene un filtro avanzado en el lugar. Sus filas ocultas se reparten al guardar (`place`)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            root = ElementTree.fromstring(zf.read("_rels/.rels"))  # noqa: S314 - expat ≥ 2.4 (entidades limitadas)
            part = next(
                (
                    r.get("Target") or ""
                    for r in root.iter(f"{{{_PKG}}}Relationship")
                    if (r.get("Type") or "").endswith("/officeDocument")
                ),
                "xl/workbook.xml",
            ).lstrip("/")
            book = ElementTree.fromstring(zf.read(posixpath.normpath(part)))  # noqa: S314
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile):
        return
    titles = [s.get("name") or "" for s in book.iter(f"{{{_MAIN}}}sheet")]
    index = {s.name: i for i, s in enumerate(sheets)}
    found: dict[int, dict[str, str]] = {}
    for dn in book.iter(f"{{{_MAIN}}}definedName"):
        name, where_id = (dn.get("name") or ""), dn.get("localSheetId") or ""
        if name in ("_xlnm._FilterDatabase", "_xlnm.Criteria") and where_id.isdigit():
            found.setdefault(int(where_id), {})[name] = dn.text or ""
    for local, names in found.items():
        if "_xlnm.Criteria" not in names or local >= len(titles):
            continue
        k = index.get(titles[local])
        if k is None or sheets[k].auto_filter:
            continue  # con <autoFilter> es un filtro automático (Excel también le pone _FilterDatabase)
        lst = _sheet_ref(names.get("_xlnm._FilterDatabase", ""))
        if lst is None or lst[0].casefold() != titles[local].casefold():
            report.warn("filters", titles[local])
            continue
        r0, c0, r1, c1 = lst[1]
        if r1 - r0 > filtering.MAX_LINES:
            report.warn("filters", titles[local])
            continue
        crit = _sheet_ref(names["_xlnm.Criteria"])
        where = next((i for i, s in enumerate(sheets) if crit and s.name.casefold() == crit[0].casefold()), None)
        sheets[k].auto_filter = {
            "range": [r0, c0, r1, c1],
            "columns": {},
            "advanced": {
                "criteria": crit[1] if crit else None,
                "criteria_index": where,
                "unique": False,
                "lost": crit is None,
            },
        }
        if crit is None:
            report.warn("filter_criteria", titles[local])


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
