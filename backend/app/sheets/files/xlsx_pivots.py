"""Tablas dinámicas en XLSX, como las de Excel.

Escritura. Cada tabla dinámica de REQUIEM va con su propia caché: `pivotCacheDefinition` (el origen, una tabla o un
rango con su hoja, y cada campo con sus elementos) y `pivotCacheRecords` (los registros), marcada para actualizarse
al abrir (`refreshOnLoad`), y su definición `pivotTable`: las áreas, los elementos ocultos y contraídos, el orden,
los subtotales, la agrupación de fechas (con los campos «Años», «Trimestres»… que agrega Excel) y de números en
intervalos, el diseño (compacto, esquema o tabular), los totales generales, los encabezados, el texto de las celdas
vacías, los campos de valores (función, «Mostrar valores como», con las opciones de Excel 2010 en su extensión x14,
nombre y formato) y el estilo. Las celdas que calculó REQUIEM ya están en la hoja, así que se ven igual antes de
actualizar.

Lectura. Las tablas dinámicas de un archivo se pasan al modelo de `app.sheets.pivots` y el servicio de importación
las vuelve a calcular con los datos del libro (`Applier.adopt_pivots`). Lo que REQUIEM todavía no tiene (orígenes
externos, OLAP o de consolidación, campos y elementos calculados, subtotales personalizados, agrupación manual o por
horas, filtros de etiqueta o de valor, «Diferencia de», «% de»…) no se importa: esa tabla dinámica queda con los
valores del archivo, como celdas normales, y se informa.
"""

import io
import itertools
import math
import posixpath
import re
import zipfile
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

from openpyxl.pivot.cache import CacheDefinition
from openpyxl.pivot.record import RecordList
from openpyxl.pivot.table import TableDefinition
from openpyxl.styles.numbers import BUILTIN_FORMATS, BUILTIN_FORMATS_MAX_SIZE
from openpyxl.utils.cell import range_boundaries
from sqlalchemy.orm import Session

from app.models import WorkbookSheet
from app.sheets import pivot_engine as pve
from app.sheets import pivot_source as pvs
from app.sheets import pivots as pv
from app.sheets import slicers as slc
from app.sheets import tables as tbl
from app.sheets.calc import xl
from app.sheets.calc.lexer import Ref, quote_sheet, ref_text
from app.sheets.calc.xl import BLANK, Value, XlError
from app.sheets.charts import ChartRefError, parse_ref
from app.sheets.files.model import Report, SheetData
from app.sheets.files.validations import _sheet_parts
from app.sheets.refs import col_letters
from app.sheets.values import serial_to_datetime

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
_M = f"{{{_MAIN}}}"
_DATA_FIELD_EXT = "{E15A36E0-9728-4e99-A89B-3F7291B0FE68}"  # x14:dataField («Mostrar valores como» de Excel 2010)
_CACHE_EXT = "{725AE2AE-9491-48be-B2B4-4EB974FC3084}"  # x14:pivotCacheDefinition (su número, para segmentaciones)
_DATA = -2  # el campo «Σ Valores» en rowFields y colFields
_DATA_REF = 4294967294  # el mismo, en las referencias de un área (autoSortScope)
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_PARTS = ("days", "months", "quarters", "years")  # de lo más detallado a lo más general (el `par` de Excel)
_LEAP = 2000  # los 366 días de «Días» van en el calendario de un año bisiesto, como en Excel

# «Mostrar valores como»: el nombre de Excel 2007 (`showDataAs`) y, para las opciones de Excel 2010, el de su extensión.
_SHOW_OUT: dict[str, tuple[str | None, str | None]] = {
    "normal": (None, None),
    "pct_grand": ("percentOfTotal", None),
    "pct_col": ("percentOfCol", None),
    "pct_row": ("percentOfRow", None),
    "running": ("runTotal", None),
    "pct_parent_row": ("percentOfTotal", "percentOfParentRow"),
    "pct_parent_col": ("percentOfTotal", "percentOfParentCol"),
    "pct_running": ("runTotal", "percentOfRunningTotal"),
    "rank_asc": (None, "rankAscending"),
    "rank_desc": (None, "rankDescending"),
}
_SHOW_IN = {"normal": "normal", "percentOfTotal": "pct_grand", "percentOfCol": "pct_col", "percentOfRow": "pct_row"}
_SHOW_IN |= {"runTotal": "running"}
_SHOW_EXT_IN = {
    "percentOfParentRow": "pct_parent_row",
    "percentOfParentCol": "pct_parent_col",
    "percentOfRunningTotal": "pct_running",
    "rankAscending": "rank_asc",
    "rankDescending": "rank_desc",
}
_PCT_ID = 10  # «0.00%», el formato de Excel para los porcentajes
_CUSTOM_SUBTOTALS = (
    "sumSubtotal", "countASubtotal", "avgSubtotal", "maxSubtotal", "minSubtotal", "productSubtotal",
    "countSubtotal", "stdDevSubtotal", "stdDevPSubtotal", "varSubtotal", "varPSubtotal",
)  # fmt: skip


class Unsupported(ValueError):
    """Una tabla dinámica del archivo con algo que REQUIEM todavía no tiene: queda con sus valores."""


# --------------------------------------------------------------------------- escritura


@dataclass
class Entry:
    """Una tabla dinámica para el archivo, con lo que se leyó de su origen."""

    pivot: dict[str, Any]
    src: pve.Source
    sheet: str | None  # la hoja del origen, como se llama en el archivo (None si el origen es una tabla)
    ref: str | None  # «A1:D200» o «A:D»
    table: str | None
    slicers: tuple[str, ...] = ()  # los campos con una segmentación (filtran aunque no estén en ninguna área)


@dataclass
class Written:
    """Lo que necesita una segmentación de una tabla dinámica ya escrita (ver `xlsx_slicers`)."""

    entry: Entry
    sheet: str  # la hoja de la tabla dinámica, como se llama en el archivo
    cache_id: int  # su caché (también su `pivotCacheId` de Excel 2010)
    keys: dict[str, list[str]]  # campo con segmentación (en minúsculas) → la clave de cada elemento de la caché


def entries(
    db: Session, sheets: list[WorkbookSheet], settings: dict[str, Any], titles: dict[str, str]
) -> dict[str, list[Entry]]:
    """Las tablas dinámicas de cada hoja (id de la hoja → las suyas) con su origen leído. La que ya no tiene origen
    (hoja o tabla eliminada) queda solo con sus valores en el archivo."""
    out: dict[str, list[Entry]] = {}
    for sheet in sheets:
        for p in pv.load(sheet.pivots):
            if not p.get("range"):
                continue
            try:
                origin, src = pvs.read(db, sheets, settings, p["source"])
            except pv.PivotError:
                continue
            sliced = tuple(slc.pivot_fields(sheets, p["id"]))
            if origin.table is not None:
                entry = Entry(p, src, None, None, origin.table.name, sliced)
            else:
                try:
                    ref = parse_ref(p["source"])
                except ChartRefError:
                    continue
                if ref is None:
                    continue
                plain = replace(ref, sheet=None, ar0=False, ac0=False, ar1=False, ac1=False, single=False)
                entry = Entry(p, src, titles.get(origin.sheet.name, origin.sheet.name), ref_text(plain), None, sliced)
            out.setdefault(str(sheet.id), []).append(entry)
    return out


def _q(v: Any) -> str:
    return quoteattr(_BAD_XML.sub("", str(v)))


def _tag(name: str, attrs: dict[str, Any] | None = None, body: str | None = None) -> str:
    a = "".join(f" {k}={_q(v)}" for k, v in (attrs or {}).items() if v is not None)
    return f"<{name}{a}/>" if body is None else f"<{name}{a}>{body}</{name}>"


def _num(x: float) -> str:
    x = float(x)
    if x.is_integer() and abs(x) < 1e15:
        return str(int(x))
    return repr(x)


def _iso(serial: float) -> str:
    return serial_to_datetime(float(serial)).strftime("%Y-%m-%dT%H:%M:%S")


def _date_text(serial: float) -> str:
    d = serial_to_datetime(float(serial))
    return f"{d.day}/{d.month}/{d.year}"


def _is_num(v: Value) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _item_xml(v: Value, kind: str) -> str:
    if v is BLANK or v is None or v == "":
        return "<m/>"
    if isinstance(v, bool):
        return _tag("b", {"v": "1" if v else "0"})
    if isinstance(v, XlError):
        return _tag("e", {"v": v.code})
    if _is_num(v):
        return _tag("d", {"v": _iso(float(v))}) if kind == "d" else _tag("n", {"v": _num(float(v))})  # type: ignore[arg-type]
    return _tag("s", {"v": str(v)})


def _shared_attrs(values: list[Value], kind: str) -> dict[str, Any]:
    has_s = has_n = has_d = has_b = has_e = has_m = long_text = False
    nums: list[float] = []
    for v in values:
        if v is BLANK or v is None or v == "":
            has_m = True
        elif isinstance(v, bool):
            has_b = True
        elif isinstance(v, XlError):
            has_e = True
        elif _is_num(v):
            nums.append(float(v))  # type: ignore[arg-type]
            if kind == "d":
                has_d = True
            else:
                has_n = True
        else:
            has_s = True
            long_text = long_text or len(str(v)) > 255
    kinds = sum((has_s, has_n or has_d, has_b, has_e))
    a: dict[str, Any] = {}
    if not (has_s or has_m or has_b or has_e):
        a["containsSemiMixedTypes"] = "0"
    if has_d and not (has_n or has_s or has_b or has_e):
        a["containsNonDate"] = "0"
    if has_d:
        a["containsDate"] = "1"
    if not has_s:
        a["containsString"] = "0"
    if has_m:
        a["containsBlank"] = "1"
    if kinds > 1:
        a["containsMixedTypes"] = "1"
    if has_n:
        a["containsNumber"] = "1"
        if all(x.is_integer() for x in nums):
            a["containsInteger"] = "1"
        a["minValue"], a["maxValue"] = _num(min(nums)), _num(max(nums))
    if has_d and nums:
        a["minDate"], a["maxDate"] = _iso(min(nums)), _iso(max(nums))
    if long_text:
        a["longText"] = "1"
    return a


@dataclass
class _Group:
    """Los elementos de un campo agrupado (o de una parte de un campo de fechas): sus etiquetas y la clave de REQUIEM
    de cada una."""

    labels: list[str]
    keys: list[str]
    xml: str  # el <fieldGroup> de su campo de la caché


def _date_bounds(src: pve.Source, j: int) -> tuple[float, float]:
    nums = [float(r[j]) for r in src.records if _is_num(r[j])]  # type: ignore[arg-type]
    lo = math.floor(min(nums)) if nums else 0.0
    hi = math.floor(max(nums)) + 1 if nums else 1.0
    return lo, hi


def _date_group(part: str, lo: float, hi: float, words: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Las etiquetas y claves de una parte de fecha, con «<inicio» y «>fin» al principio y al final, como Excel."""
    labels: list[str] = []
    keys: list[str] = []
    if part == "years":
        y0, y1 = serial_to_datetime(lo).year, serial_to_datetime(hi - 1).year
        labels, keys = [str(y) for y in range(y0, y1 + 1)], [f"y:{y}" for y in range(y0, y1 + 1)]
    elif part == "quarters":
        labels, keys = [words["quarter"].format(i) for i in range(1, 5)], [f"q:{i}" for i in range(1, 5)]
    elif part == "months":
        labels, keys = list(words["months"]), [f"m:{i}" for i in range(1, 13)]
    else:
        day = datetime(_LEAP, 1, 1)
        while day.year == _LEAP:
            labels.append(f"{day.day}-{words['months'][day.month - 1]}")
            keys.append(f"d:{day.month}-{day.day}")
            day += timedelta(days=1)
    return ["<" + _date_text(lo), *labels, ">" + _date_text(hi)], ["<", *keys, ">"]


def _group_items(labels: list[str]) -> str:
    return _tag("groupItems", {"count": len(labels)}, "".join(_tag("s", {"v": t}) for t in labels))


@dataclass
class _Layout:
    """Los campos de la caché (los del origen y los que agrega la agrupación de fechas) y dónde va cada nivel."""

    names: list[str]
    extra_parts: dict[int, tuple[int, str]]  # índice de un campo agregado → (campo base, parte)
    groups: dict[int, _Group]  # índice de un campo de la caché → sus grupos
    level_field: dict[str, int]  # id del nivel de REQUIEM → índice del campo de la caché
    axis_fields: dict[str, list[int]]  # nombre del campo en un área → los campos de la caché que ocupa (en orden)


def _layout(pvt: pve.Pivot, words: dict[str, Any]) -> _Layout:
    src = pvt.src
    names = list(src.heads)
    extra: dict[int, tuple[int, str]] = {}
    groups: dict[int, _Group] = {}
    level_field: dict[str, int] = {}
    axis_fields: dict[str, list[int]] = {}
    pars: dict[int, int] = {}
    levels = [*pvt.rl, *pvt.cl]
    by_field: dict[int, list[pve.Level]] = {}
    for lv in levels:
        by_field.setdefault(lv.col, []).append(lv)
    for lv in pvt.filters:
        level_field[lv.id] = lv.col
    for j, lvs in by_field.items():
        name = src.heads[j]
        if lvs[0].part == "num":
            lv = lvs[0]
            n = math.floor((lv.end - lv.start) / lv.step + 1e-9) + 1 if lv.end >= lv.start else 1
            keys = ["g:<", *[f"g:{k}" for k in range(n)], "g:>"]
            labels = [pvt.label(lv, k)[0] for k in keys]
            opts = (pvt.spec.get("fields") or {}).get(lv.id, {}).get("group") or {}
            rng = {
                "autoStart": "0" if opts.get("start") is not None else None,
                "autoEnd": "0" if opts.get("end") is not None else None,
                "startNum": _num(lv.start),
                "endNum": _num(lv.end),
                "groupInterval": _num(lv.step),
            }
            xml = _tag("fieldGroup", {"base": j}, _tag("rangePr", rng) + _group_items(labels))
            groups[j] = _Group(labels, keys, xml)
            level_field[lv.id] = j
            axis_fields[name.casefold()] = [j]
        elif lvs[0].part in _PARTS:
            lo, hi = _date_bounds(src, j)
            # La parte más detallada va en el campo del origen; las demás, en campos nuevos de la caché.
            ordered = sorted(lvs, key=lambda x: _PARTS.index(x.part or "days"))
            fields_of: list[int] = []
            for i, lv in enumerate(ordered):
                part = lv.part or "days"
                if i == 0:
                    f = j
                else:
                    f = len(names)
                    names.append(words["parts"][part])
                    extra[f] = (j, part)
                fields_of.append(f)
                labels, keys = _date_group(part, lo, hi, words)
                rng = {"groupBy": part, "startDate": _iso(lo), "endDate": _iso(hi)}
                groups[f] = _Group(labels, keys, _tag("rangePr", rng) + _group_items(labels))
                level_field[lv.id] = f
            for a, b in itertools.pairwise(fields_of):
                pars[a] = b  # cada parte apunta a la más general que sigue (meses → trimestres → años)
            for f in fields_of:
                g = groups[f]
                attrs = {"par": pars.get(f), "base": j}
                g.xml = _tag("fieldGroup", attrs, g.xml)
            axis_fields[name.casefold()] = list(reversed(fields_of))  # de lo general a lo detallado, como el área
        else:
            level_field[lvs[0].id] = j
            axis_fields[name.casefold()] = [j]
    return _Layout(names, extra, groups, level_field, axis_fields)


def _cache_xml(
    e: Entry, pvt: pve.Pivot, lay: _Layout, shared: dict[int, list[Value]], slicer_id: int | None = None
) -> str:
    """`slicer_id`: con segmentaciones, el número de la caché para ellas (en la extensión de Excel 2010)."""
    src = e.src
    fields = []
    for f, name in enumerate(lay.names):
        if f in lay.extra_parts:
            fields.append(_tag("cacheField", {"name": name, "numFmtId": 0, "databaseField": "0"}, lay.groups[f].xml))
            continue
        kind = src.kinds[f]
        column = [r[f] for r in src.records]
        attrs = _shared_attrs(column, kind)
        items = shared.get(f)
        if items is not None:
            attrs["count"] = len(items)
            body = "".join(_item_xml(v, kind) for v in items)
            shared_xml = _tag("sharedItems", attrs, body)
        else:
            shared_xml = _tag("sharedItems", attrs)
        group = lay.groups.get(f)
        num_fmt = 14 if kind == "d" else 0
        inner = shared_xml + (group.xml if group else "")
        fields.append(_tag("cacheField", {"name": name, "numFmtId": num_fmt}, inner))
    if e.table is not None:
        source = _tag("worksheetSource", {"name": e.table})
    else:
        source = _tag("worksheetSource", {"ref": e.ref, "sheet": e.sheet})
    attrs = {
        "xmlns": _MAIN,
        "xmlns:r": _R,
        "r:id": "rId1",
        "refreshOnLoad": "1",
        "refreshedBy": "REQUIEM Control",
        "createdVersion": 6,
        "refreshedVersion": 6,
        "minRefreshableVersion": 3,
        "recordCount": len(src.records),
    }
    body = _tag("cacheSource", {"type": "worksheet"}, source)
    body += _tag("cacheFields", {"count": len(fields)}, "".join(fields))
    if slicer_id is not None:
        x14 = _tag("x14:pivotCacheDefinition", {"pivotCacheId": slicer_id})
        body += _tag("extLst", None, _tag("ext", {"uri": _CACHE_EXT, "xmlns:x14": _X14}, x14))
    return _tag("pivotCacheDefinition", attrs, body)


def _records_xml(e: Entry, shared: dict[int, list[Value]], index: dict[int, dict[str, int]]) -> str:
    src = e.src
    rows = []
    for rec in src.records:
        parts = []
        for j, v in enumerate(rec):
            if j in shared:
                parts.append(_tag("x", {"v": index[j][pve.item(v)]}))
            else:
                parts.append(_item_xml(v, src.kinds[j]))
        rows.append("<r>" + "".join(parts) + "</r>")
    return _tag("pivotCacheRecords", {"xmlns": _MAIN, "xmlns:r": _R, "count": len(rows)}, "".join(rows))


def _order(keys: list[str], desc: bool) -> list[int]:
    """Las posiciones de los elementos en el orden en que se ven (los de «<» y «>» de un grupo, al principio y al
    final; «(en blanco)», al final)."""
    idx = list(range(len(keys)))
    edge = [i for i in idx if keys[i] in ("<", ">", "g:<", "g:>")]
    blank = [i for i in idx if keys[i] == ""]
    middle = (i for i in idx if i not in edge and i not in blank)
    rest = sorted(middle, key=lambda i: pve.natural(keys[i]), reverse=desc)
    first = [i for i in edge if keys[i] in ("<", "g:<")]
    last = [i for i in edge if keys[i] in (">", "g:>")]
    return first + rest + last + blank


def _table_xml(
    e: Entry,
    pvt: pve.Pivot,
    lay: _Layout,
    shared_keys: dict[int, list[str]],
    cache_id: int,
    num_fmt: Any,
    words: dict[str, Any],
    sliced: set[int] | frozenset[int] = frozenset(),
) -> str:
    """`sliced`: los campos del origen con una segmentación (los que no están en ninguna área también llevan sus
    elementos, con los ocultos marcados: filtran mientras tengan su segmentación)."""
    p = e.pivot
    spec_fields: dict[str, Any] = p.get("fields") or {}
    src = e.src
    index = src.index()
    form = p["form"]
    nf = len(pvt.filters)
    r0, c0, r1, c1 = p["range"]
    top = r0 + (nf + 1 if nf else 0)

    def axis_of(names: list[str]) -> list[int]:
        out: list[int] = []
        for n in names:
            if n == pv.VALUES:
                if len(pvt.values) >= 2:
                    out.append(_DATA)
                continue
            out.extend(lay.axis_fields.get(n.casefold(), []))
        return out

    rows, cols = axis_of(p["rows"]), axis_of(p["cols"])
    pages = [lay.level_field[lv.id] for lv in pvt.filters]
    data_cols = {index[v["field"].casefold()] for v in pvt.values}
    level_of: dict[int, str] = {f: lid for lid, f in lay.level_field.items()}

    pfs = []
    page_item: dict[int, int] = {}
    for f in range(len(lay.names)):
        attrs: dict[str, Any] = {}
        if f in rows:
            attrs["axis"] = "axisRow"
        elif f in cols:
            attrs["axis"] = "axisCol"
        elif f in pages:
            attrs["axis"] = "axisPage"
        if f in data_cols:
            attrs["dataField"] = "1"
        if form != "compact":
            attrs["compact"] = "0"
        if form == "tabular":
            attrs["outline"] = "0"
        attrs["showAll"] = "0"
        lid = level_of.get(f)
        opts = {**pv.FieldOptions().model_dump(), **spec_fields.get(lid or "", {})} if lid else None
        body = ""
        if "axis" in attrs and opts is not None:
            keys = lay.groups[f].keys if f in lay.groups else shared_keys.get(f, [])
            desc = opts["sort"] == "desc"
            attrs["sortType"] = "descending" if desc else "ascending"
            if not opts["subtotals"]:
                attrs["defaultSubtotal"] = "0"
            if f in rows and not p["subtotals_top"]:
                attrs["subtotalTop"] = "0"
            hidden, collapsed = set(opts["hidden"]), set(opts["collapsed"])
            order = _order(keys, desc)
            if f in pages and hidden:
                shown = [n for n, i in enumerate(order) if keys[i] not in hidden and keys[i] not in ("<", ">")]
                if len(shown) == 1:  # un solo elemento elegido: Excel lo guarda por su lugar en la lista
                    page_item[f] = shown[0]
                    hidden = set()
                else:
                    attrs["multipleItemSelectionAllowed"] = "1"
            items = []
            for i in order:
                k = keys[i]
                items.append(
                    _tag("item", {"x": i, "h": "1" if k in hidden else None, "sd": "0" if k in collapsed else None})
                )
            if opts["subtotals"]:
                items.append(_tag("item", {"t": "default"}))
            body = _tag("items", {"count": len(items)}, "".join(items))
            if opts["sort_by"] is not None and opts["sort_by"] < len(pvt.values):
                x = _tag("x", {"v": opts["sort_by"]})
                ref = _tag("reference", {"field": _DATA_REF, "count": 1, "selected": "0"}, x)
                refs = _tag("references", {"count": 1}, ref)
                area = _tag("pivotArea", {"dataOnly": "0", "outline": "0", "fieldPosition": 0}, refs)
                body += _tag("autoSortScope", None, area)
        elif "axis" not in attrs and f in sliced and f in shared_keys:
            keys = shared_keys[f]
            hidden = set((spec_fields.get(src.heads[f]) or {}).get("hidden") or [])  # como en `pve.Pivot`
            items = [_tag("item", {"x": i, "h": "1" if keys[i] in hidden else None}) for i in _order(keys, False)]
            items.append(_tag("item", {"t": "default"}))
            body = _tag("items", {"count": len(items)}, "".join(items))
        pfs.append(_tag("pivotField", attrs, body or None))

    has_cols = bool(cols)
    if not rows and not cols and not pvt.values:  # sin campos: el lugar que reserva, como Excel
        first_header, first_data, first_col = 1, 1, 0
    else:
        only_values = cols == [_DATA]
        first_header = 0 if only_values else 1
        first_data = 1 + (0 if only_values or not has_cols else len(cols))
        label_cols = (1 if rows else 0) if form == "compact" else len(rows)
        first_col = label_cols if rows else (1 if has_cols and pvt.values else 0)
    loc = {
        "ref": _a1(top, c0, r1, c1),
        "firstHeaderRow": first_header,
        "firstDataRow": first_data,
        "firstDataCol": first_col,
        "rowPageCount": nf or None,
        "colPageCount": 1 if nf else None,
    }
    body = _tag("location", loc)
    body += _tag("pivotFields", {"count": len(pfs)}, "".join(pfs))
    if rows:
        body += _tag("rowFields", {"count": len(rows)}, "".join(_tag("field", {"x": x}) for x in rows))
    if cols:
        body += _tag("colFields", {"count": len(cols)}, "".join(_tag("field", {"x": x}) for x in cols))
    if pages:
        page_xml = "".join(_tag("pageField", {"fld": f, "item": page_item.get(f), "hier": -1}) for f in pages)
        body += _tag("pageFields", {"count": len(pages)}, page_xml)
    if pvt.values:
        dfs = []
        taken = {h.casefold() for h in src.heads}
        for i, v in enumerate(pvt.values):
            name = pvt.captions[i]
            if name.casefold() in taken:
                name += " "  # Excel no deja que un campo de valores se llame como un campo del origen
            show, ext = _SHOW_OUT[v["show"]]
            base_field = lay.level_field.get(v.get("base") or "", 0)
            fmt_id = num_fmt(v["fmt"]) if v["fmt"] else (_PCT_ID if v["show"].startswith("pct") else None)
            attrs = {
                "name": name,
                "fld": index[v["field"].casefold()],
                "subtotal": v["fn"] if v["fn"] != "sum" else None,
                "showDataAs": show,
                "baseField": base_field,
                "baseItem": 0,
                "numFmtId": fmt_id,
            }
            inner = None
            if ext is not None:
                x14 = _tag("x14:dataField", {"pivotShowAs": ext})
                inner = _tag("extLst", None, _tag("ext", {"uri": _DATA_FIELD_EXT, "xmlns:x14": _X14}, x14))
            dfs.append(_tag("dataField", attrs, inner))
        body += _tag("dataFields", {"count": len(dfs)}, "".join(dfs))
    style = {
        "name": p["style"] if p["style"] != "none" else None,
        "showRowHeaders": "1",
        "showColHeaders": "1",
        "showRowStripes": "0",
        "showColStripes": "0",
        "showLastColumn": "1",
    }
    body += _tag("pivotTableStyleInfo", style)
    attrs = {
        "xmlns": _MAIN,
        "name": p["name"],
        "cacheId": cache_id,
        "applyNumberFormats": "0",
        "applyBorderFormats": "0",
        "applyFontFormats": "0",
        "applyPatternFormats": "0",
        "applyAlignmentFormats": "0",
        "applyWidthHeightFormats": "1",
        "dataCaption": words["values"],
        "dataOnRows": "1" if _DATA in rows else None,
        "updatedVersion": 6,
        "minRefreshableVersion": 3,
        "showMissing": "1" if p["empty"] else None,
        "missingCaption": p["empty"] or None,
        "useAutoFormatting": "1" if p["autofit"] else None,
        "itemPrintTitles": "1",
        "createdVersion": 6,
        "indent": 0,
        "compact": "0" if form != "compact" else None,
        "compactData": "0" if form != "compact" else None,
        "outline": "1",
        "outlineData": "1",
        "rowGrandTotals": "0" if not p["grand_cols"] else None,
        "colGrandTotals": "0" if not p["grand_rows"] else None,
        "showHeaders": "0" if not p["headers"] else None,
        "multipleFieldFilters": "0",
    }
    return _tag("pivotTableDefinition", attrs, body)


def _a1(r0: int, c0: int, r1: int, c1: int) -> str:
    return ref_text(Ref(None, r0, c0, r1, c1, single=r0 == r1 and c0 == c1))


class _Part:
    """Lo que necesita el escritor de openpyxl de una parte del paquete (su ruta y su tipo)."""

    _path = ""
    mime_type = ""
    rel_type = ""
    _id = 1

    @property
    def path(self) -> str:
        return self._path.format(self._id)


class _Records(_Part):
    _path = "/xl/pivotCache/pivotCacheRecords{0}.xml"
    mime_type = RecordList.mime_type
    rel_type = RecordList.rel_type


class _Cache(_Part):
    _path = "/xl/pivotCache/pivotCacheDefinition{0}.xml"
    mime_type = CacheDefinition.mime_type
    rel_type = CacheDefinition.rel_type

    def __init__(self, definition: str, records: str) -> None:
        self.definition = definition
        self.records = records

    def _write(self, archive: zipfile.ZipFile, manifest: Any) -> None:
        rec = _Records()
        rec._id = self._id
        archive.writestr(rec.path[1:], _xml_bytes(self.records))
        manifest.append(rec)
        rels = _tag(
            "Relationships",
            {"xmlns": _PKG},
            _tag("Relationship", {"Id": "rId1", "Type": rec.rel_type, "Target": posixpath.basename(rec.path)}),
        )
        archive.writestr(f"xl/pivotCache/_rels/{posixpath.basename(self.path)}.rels", _xml_bytes(rels))
        archive.writestr(self.path[1:], _xml_bytes(self.definition))
        manifest.append(self)


class _Table(_Part):
    _path = "/xl/pivotTables/pivotTable{0}.xml"
    mime_type = TableDefinition.mime_type
    rel_type = TableDefinition.rel_type

    def __init__(self, cache: _Cache, cache_id: int, xml: str) -> None:
        self.cache = cache
        self.cacheId = cache_id
        self.xml = xml

    def _write(self, archive: zipfile.ZipFile, manifest: Any) -> None:
        if self.cache.path[1:] not in archive.namelist():
            self.cache._write(archive, manifest)
        rels = _tag(
            "Relationships",
            {"xmlns": _PKG},
            _tag("Relationship", {"Id": "rId1", "Type": self.cache.rel_type, "Target": self.cache.path}),
        )
        archive.writestr(f"xl/pivotTables/_rels/{posixpath.basename(self.path)}.rels", _xml_bytes(rels))
        archive.writestr(self.path[1:], _xml_bytes(self.xml))
        manifest.append(self)


def _xml_bytes(xml: str) -> bytes:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + xml).encode("utf-8")


def write_xlsx(
    ws: Any, book: Any, items: list[Entry], settings: dict[str, Any], next_cache: list[int]
) -> list[Written]:
    """Agrega a la hoja `ws` las tablas dinámicas `items` (`next_cache`: el siguiente número de caché del libro); da
    lo que necesitan sus segmentaciones."""
    words = pve.words(settings)

    def num_fmt(code: str) -> int:
        for k, v in BUILTIN_FORMATS.items():
            if v == code:
                return int(k)
        return BUILTIN_FORMATS_MAX_SIZE + int(book._number_formats.add(code))

    out: list[Written] = []
    for e in items:
        pvt = pve.Pivot(e.src, e.pivot, settings, strict=False, slicers=e.slicers)
        lay = _layout(pvt, words)
        src = e.src
        heads = src.index()
        sliced = {heads[f.casefold()] for f in e.slicers if f.casefold() in heads}
        used = {f for f in lay.level_field.values() if f < len(src.heads)} | sliced
        shared: dict[int, list[Value]] = {}
        index: dict[int, dict[str, int]] = {}
        shared_keys: dict[int, list[str]] = {}
        for j in range(len(src.heads)):
            if j not in used and src.kinds[j] != "t":
                continue
            seen: dict[str, int] = {}
            values: list[Value] = []
            for rec in src.records:
                k = pve.item(rec[j])
                if k not in seen:
                    seen[k] = len(values)
                    values.append(rec[j])
            shared[j], index[j], shared_keys[j] = values, seen, list(seen)
        cache_id = next_cache[0]
        next_cache[0] += 1
        cache = _Cache(_cache_xml(e, pvt, lay, shared, cache_id if sliced else None), _records_xml(e, shared, index))
        xml = _table_xml(e, pvt, lay, shared_keys, cache_id, num_fmt, words, sliced)
        ws.add_pivot(_Table(cache, cache_id, xml))
        keys = {src.heads[j].casefold(): lay.groups[j].keys if j in lay.groups else shared_keys[j] for j in sliced}
        out.append(Written(e, ws.title, cache_id, keys))
    return out


# --------------------------------------------------------------------------- lectura


def _xml(zf: zipfile.ZipFile, part: str) -> ElementTree.Element:
    return ElementTree.fromstring(zf.read(part))  # noqa: S314 - expat ≥ 2.4 (entidades limitadas)


def _rels(zf: zipfile.ZipFile, part: str, names: set[str]) -> list[tuple[str, str]]:
    path = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if path not in names:
        return []
    out = []
    for r in _xml(zf, path).iter(f"{{{_PKG}}}Relationship"):
        if r.get("TargetMode") == "External":
            continue
        target = r.get("Target") or ""
        full = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(posixpath.dirname(part), target))
        )
        out.append((r.get("Type") or "", full))
    return out


def _num_formats(zf: zipfile.ZipFile, names: set[str]) -> dict[int, str]:
    out = {int(k): str(v) for k, v in BUILTIN_FORMATS.items()}
    if "xl/styles.xml" in names:
        for el in _xml(zf, "xl/styles.xml").iter(f"{_M}numFmt"):
            try:
                out[int(el.get("numFmtId") or "")] = el.get("formatCode") or "General"
            except ValueError:
                continue
    return out


_PIVOT_REL = re.compile(rb"<Relationship\b[^>]*?Type=\"[^\"]*/pivotTable\"[^>]*?/>")


def without_pivots(content: bytes) -> bytes:
    """El mismo paquete sin el vínculo de cada hoja con sus tablas dinámicas, para que openpyxl no las lea: REQUIEM
    las lee aquí, y así una que openpyxl no entiende (o dañada) no impide importar el libro."""
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        infos = zf.infolist()
        rels = [
            i for i in infos if i.filename.startswith("xl/worksheets/_rels/") and _PIVOT_REL.search(zf.read(i.filename))
        ]
        if not rels:
            return content
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in infos:
                data = zf.read(info.filename)
                if info in rels:
                    data = _PIVOT_REL.sub(b"", data)
                dst.writestr(info, data)
        return out.getvalue()


def read_xlsx(content: bytes, sheets: list[SheetData], report: Report) -> None:
    """Las tablas dinámicas de cada hoja en `SheetData.pivots` (las que no se pueden leer se informan y quedan con
    los valores del archivo), cada una con un identificador nuevo."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            fmts = _num_formats(zf, names)
            for sheet_name, part in _sheet_parts(zf).items():
                data = next((s for s in sheets if s.name == sheet_name), None)
                if data is None or part not in names:
                    continue
                for kind, target in _rels(zf, part, names):
                    if not kind.endswith("/pivotTable") or target not in names:
                        continue
                    name: str | None = None
                    try:
                        table = _xml(zf, target)
                        name = (table.get("name") or "")[:40] or None
                        links = _rels(zf, target, names)
                        cache_part = next((t for k, t in links if k.endswith("/pivotCacheDefinition")), None)
                        if cache_part is None or cache_part not in names:
                            raise Unsupported("sin caché")
                        notes: list[str] = []
                        # con su identificador desde ya: lo usan sus segmentaciones (`xlsx_slicers`)
                        data.pivots.append(
                            {**_model(table, _xml(zf, cache_part), sheet_name, fmts, notes), "id": tbl.new_id()}
                        )
                        if "order" in notes:
                            report.warn("pivots_order", sheet_name, item=name)
                    except (ValueError, KeyError, ElementTree.ParseError):
                        report.warn("pivots", sheet_name, item=name)
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile):
        report.warn("pivots")  # el libro se importa igual, con los valores de sus tablas dinámicas


def _local(el: ElementTree.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _shared_key(el: ElementTree.Element) -> str:
    tag, v = _local(el), el.get("v")
    if tag == "m":
        return ""
    if tag == "s":
        return pve.item(v or "")
    if tag == "n":
        return pve.item(float(v or 0))
    if tag == "b":
        return pve.item(v in ("1", "true"))
    if tag == "e":
        return "e:" + (v or "#N/A")
    if tag == "d":
        stamp = datetime.fromisoformat((v or "").replace("Z", ""))
        return pve.item(xl.datetime_serial(stamp))
    raise Unsupported(f"elemento {tag}")


@dataclass
class _CacheField:
    name: str
    keys: list[str]  # la clave de REQUIEM de cada elemento compartido (o de cada grupo, si está agrupado)
    calc: bool
    database: bool
    part: str | None = None  # years, quarters, months, days o «num» (intervalos)
    base: int | None = None
    group: dict[str, Any] | None = None  # para Grouping («num»)


def _cache_fields(cache: ElementTree.Element) -> list[_CacheField]:
    out = []
    for cf in cache.iterfind(f"{_M}cacheFields/{_M}cacheField"):
        name = cf.get("name") or ""
        shared = cf.find(f"{_M}sharedItems")
        keys = [_shared_key(x) for x in shared] if shared is not None else []
        field = _CacheField(name, keys, bool(cf.get("formula")), cf.get("databaseField", "1") not in ("0", "false"))
        fg = cf.find(f"{_M}fieldGroup")
        if fg is not None:
            if fg.find(f"{_M}discretePr") is not None:
                field.part = "discrete"
            rng = fg.find(f"{_M}rangePr")
            labels = [x.get("v") or "" for x in fg.iterfind(f"{_M}groupItems/*")]
            if rng is not None:
                by = rng.get("groupBy") or "range"
                base = fg.get("base")
                field.base = int(base) if base is not None else None
                if by == "range":
                    field.part = "num"
                    auto0 = rng.get("autoStart", "1") not in ("0", "false")
                    auto1 = rng.get("autoEnd", "1") not in ("0", "false")
                    field.group = {
                        "kind": "number",
                        "start": None if auto0 else float(rng.get("startNum") or 0),
                        "end": None if auto1 else float(rng.get("endNum") or 0),
                        "step": float(rng.get("groupInterval") or 1),
                    }
                    n = len(labels)
                    field.keys = ["g:<", *[f"g:{k}" for k in range(n - 2)], "g:>"] if n >= 2 else []
                elif by in _PARTS:
                    if rng.get("autoStart", "1") in ("0", "false") or rng.get("autoEnd", "1") in ("0", "false"):
                        field.part = "bounded"  # fechas con inicio o fin propios: REQUIEM agrupa todas
                    else:
                        field.part = by
                        field.keys = _date_keys(by, labels)
                else:
                    field.part = "time"  # horas, minutos o segundos
        out.append(field)
    return out


def _date_keys(part: str, labels: list[str]) -> list[str]:
    inner = labels[1:-1]
    if part == "years":
        keys = [f"y:{t.strip()}" for t in inner]
    elif part == "quarters":
        keys = [f"q:{i}" for i in range(1, len(inner) + 1)]
    elif part == "months":
        keys = [f"m:{i}" for i in range(1, len(inner) + 1)]
    else:
        keys = []
        day = datetime(_LEAP, 1, 1)
        for _ in inner:
            keys.append(f"d:{day.month}-{day.day}")
            day += timedelta(days=1)
    return ["<", *keys, ">"]


def _source(cache: ElementTree.Element, home: str) -> str:
    cs = cache.find(f"{_M}cacheSource")
    if cs is None or cs.get("type", "worksheet") != "worksheet" or cs.get("connectionId"):
        raise Unsupported("origen externo")
    ws = cs.find(f"{_M}worksheetSource")
    if ws is None or ws.get(f"{{{_R}}}id"):
        raise Unsupported("otro libro")
    if ws.get("name"):
        return "=" + (ws.get("name") or "")
    ref = ws.get("ref") or ""
    c0, r0, c1, r1 = range_boundaries(ref)
    sheet = ws.get("sheet") or home
    if c0 is None or c1 is None:
        raise Unsupported("filas completas")
    if r0 is None or r1 is None:
        cols = f"{quote_sheet(sheet)}!${_col(c0)}:${_col(c1)}"
        return "=" + cols
    return "=" + ref_text(Ref(sheet, r0 - 1, c0 - 1, r1 - 1, c1 - 1, True, True, True, True))


def _col(n: int) -> str:
    return col_letters(n - 1)


def _flag(el: ElementTree.Element, name: str, default: bool) -> bool:
    v = el.get(name)
    return default if v is None else v not in ("0", "false")


def _model(
    table: ElementTree.Element, cache: ElementTree.Element, home: str, fmts: dict[int, str], notes: list[str]
) -> dict[str, Any]:
    """La tabla dinámica del archivo en el modelo de REQUIEM (sin identificador ni resultado). En `notes` queda
    "order" si un campo tenía un orden manual de sus elementos (REQUIEM los ordena de la A a la Z o de la Z a la A)."""
    if cache.find(f"{_M}calculatedItems") is not None or table.find(f"{_M}filters") is not None:
        raise Unsupported("elementos calculados o filtros de etiqueta y valor")
    source = _source(cache, home)
    cfs = _cache_fields(cache)
    pfs = list(table.iterfind(f"{_M}pivotFields/{_M}pivotField"))
    if len(pfs) != len(cfs):
        raise Unsupported("campos")

    def field_ids(tag: str) -> list[int]:
        return [int(x.get("x") or 0) for x in table.iterfind(f"{_M}{tag}/{_M}field")]

    row_ids, col_ids = field_ids("rowFields"), field_ids("colFields")
    page_els = list(table.iterfind(f"{_M}pageFields/{_M}pageField"))
    data_els = list(table.iterfind(f"{_M}dataFields/{_M}dataField"))
    used = [*row_ids, *col_ids, *(int(x.get("fld") or 0) for x in [*page_els, *data_els])]
    for f in used:
        if f != _DATA and not 0 <= f < len(cfs):
            raise Unsupported("campo inexistente")

    def base_of(f: int) -> int:
        cf = cfs[f]
        return cf.base if cf.part in _PARTS and cf.base is not None else f

    # Las partes de cada campo de fechas agrupado (la del campo y las de los campos que agregó Excel).
    date_parts: dict[int, dict[str, int]] = {}
    for f, cf in enumerate(cfs):
        if cf.part in _PARTS:
            date_parts.setdefault(base_of(f), {})[cf.part or ""] = f
    fields: dict[str, dict[str, Any]] = {}

    def level_id(f: int) -> str:
        b = base_of(f)
        name = cfs[b].name
        parts = date_parts.get(b)
        if not parts:
            return name
        detailed = min(parts, key=_PARTS.index)
        return name if cfs[f].part == detailed else f"{name}|{cfs[f].part}"

    def area(ids: list[int], where: str) -> list[str]:
        out: list[str] = []
        i = 0
        while i < len(ids):
            f = ids[i]
            if f == _DATA:
                out.append(pv.VALUES)
                i += 1
                continue
            cf = cfs[f]
            if cf.calc or not cfs[base_of(f)].database or cf.part in ("discrete", "time", "bounded"):
                raise Unsupported("campo calculado o agrupación")
            if cf.part in _PARTS:
                b = base_of(f)
                parts = date_parts[b]
                want = [parts[x] for x in reversed(_PARTS) if x in parts]  # de lo general a lo detallado
                if ids[i : i + len(want)] != want:
                    raise Unsupported("partes de fecha")
                out.append(cfs[b].name)
                fields.setdefault(cfs[b].name, {})["group"] = {"kind": "date", "by": [cfs[x].part for x in want]}
                i += len(want)
                continue
            if cf.part == "num":
                if where == "filters":
                    raise Unsupported("filtro agrupado")
                fields.setdefault(cf.name, {})["group"] = cf.group
            out.append(cf.name)
            i += 1
        return out

    rows, cols = area(row_ids, "rows"), area(col_ids, "cols")
    page_ids = [int(x.get("fld") or 0) for x in page_els]
    for f in page_ids:
        if cfs[f].part is not None:
            raise Unsupported("filtro agrupado")
    filters = area(page_ids, "filters")
    top = None
    for f in [*row_ids, *col_ids, *page_ids]:
        if f == _DATA:
            continue
        pf, cf = pfs[f], cfs[f]
        if any(_flag(pf, a, False) for a in _CUSTOM_SUBTOTALS):
            raise Unsupported("subtotales personalizados")
        opts = fields.setdefault(level_id(f), {})
        hidden: list[str] = []
        collapsed: list[str] = []
        order: list[str] = []
        listed: list[str | None] = []  # la clave de cada elemento de la lista, en su lugar (None: un subtotal)
        for it in pf.iterfind(f"{_M}items/{_M}item"):
            t = it.get("t")
            listed.append(None)
            if t == "default":
                continue
            if t not in (None, "data") or _flag(it, "f", False):
                raise Unsupported("elemento calculado o subtotal")
            x = it.get("x")
            if x is None or not 0 <= int(x) < len(cf.keys):
                continue
            key = cf.keys[int(x)]
            listed[-1] = key
            if key in ("<", ">"):
                continue
            order.append(key)
            if _flag(it, "h", False):
                hidden.append(key)
            if not _flag(it, "sd", True):
                collapsed.append(key)
        page = next((x for x in page_els if int(x.get("fld") or -1) == f), None)
        if page is not None and page.get("item") is not None:
            sel = int(page.get("item") or 0)  # su lugar en la lista de elementos del campo
            chosen = listed[sel] if 0 <= sel < len(listed) else None
            if chosen is not None:
                hidden = [k for k in dict.fromkeys(cf.keys) if k != chosen and k not in ("<", ">")]
        if hidden:
            opts["hidden"] = list(dict.fromkeys(hidden))[: pv.MAX_ITEMS_LIST]
        if collapsed:
            opts["collapsed"] = list(dict.fromkeys(collapsed))[: pv.MAX_ITEMS_LIST]
        if pf.get("sortType") == "descending":
            opts["sort"] = "desc"
        elif pf.get("sortType") in (None, "manual"):
            # Excel y LibreOffice guardan el orden de los elementos en la lista; sin «Ordenar» es un orden manual
            # que casi siempre es el de la A a la Z (o el de la Z a la A, que LibreOffice guarda así).
            plain = [k for k in dict.fromkeys(order) if k not in ("", "g:<", "g:>")]
            asc = sorted(plain, key=pve.natural)
            if plain != asc and plain == asc[::-1]:
                opts["sort"] = "desc"
            elif plain != asc:
                notes.append("order")
        ref = pf.find(f"{_M}autoSortScope/{_M}pivotArea/{_M}references/{_M}reference")
        if ref is not None and ref.get("field") in (str(_DATA_REF), str(_DATA)):
            x_el = ref.find(f"{_M}x")
            if x_el is not None:
                opts["sort_by"] = int(x_el.get("v") or 0)
        if not _flag(pf, "defaultSubtotal", True):
            opts["subtotals"] = False
        if f in row_ids and top is None:
            top = _flag(pf, "subtotalTop", True)

    values = []
    for df in data_els:
        f = int(df.get("fld") or 0)
        cf = cfs[f]
        if cf.calc or not cf.database:
            raise Unsupported("campo calculado en valores")
        fn = df.get("subtotal") or "sum"
        if fn not in pv.FUNCS:
            raise Unsupported("función")
        show = _SHOW_IN.get(df.get("showDataAs") or "normal")
        ext = next((x for x in df.iter(f"{{{_X14}}}dataField") if x.get("pivotShowAs")), None)
        if ext is not None:
            show = _SHOW_EXT_IN.get(ext.get("pivotShowAs") or "")
        if show is None:
            raise Unsupported("mostrar valores como")
        base = None
        if show in ("running", "pct_running", "rank_asc", "rank_desc"):
            b = int(df.get("baseField") or 0)
            base = level_id(b) if 0 <= b < len(cfs) else None
        fmt_id = int(df.get("numFmtId") or 0)
        fmt = fmts.get(fmt_id) if fmt_id else None
        if fmt == "General" or (fmt_id == _PCT_ID and show.startswith("pct")):
            fmt = None
        name = (df.get("name") or "").strip()
        if any(name.casefold() == f"{w['fn'][fn]} {cf.name}".casefold() for w in pve.WORDS.values()):
            name = ""  # el nombre de siempre: sigue el idioma del libro
        values.append({"field": cf.name, "fn": fn, "show": show, "base": base, "name": name, "fmt": fmt})

    if len(values) >= 2 and pv.VALUES not in rows and pv.VALUES not in cols:
        (rows if _flag(table, "dataOnRows", False) else cols).append(pv.VALUES)
    loc = table.find(f"{_M}location")
    if loc is None:
        raise Unsupported("sin lugar")
    lc0, lr0, _, _ = range_boundaries(loc.get("ref") or "A1")
    if lc0 is None or lr0 is None:
        raise Unsupported("lugar")
    r, c = lr0 - 1, lc0 - 1
    if filters:
        r = max(0, r - len(filters) - 1)
    form = "compact"
    first = next((pfs[f] for f in [*row_ids, *col_ids] if f != _DATA), None)
    probe = first if first is not None else table
    if not _flag(probe, "outline", True):
        form = "tabular"
    elif not _flag(probe, "compact", True):
        form = "outline"
    info = table.find(f"{_M}pivotTableStyleInfo")
    style_name = info.get("name") if info is not None else None
    style = (
        "none"
        if not style_name
        else style_name
        if style_name in pv.STYLES
        else "PivotStyleMedium9"
        if style_name.startswith(("PivotStyleMedium", "PivotStyleDark"))
        else pv.DEFAULT_STYLE
    )
    return {
        "name": (table.get("name") or "").strip() or "PivotTable1",
        "source": source,
        "r": r,
        "c": c,
        "rows": rows,
        "cols": cols,
        "filters": filters,
        "values": values,
        "fields": {k: v for k, v in fields.items() if v},
        "form": form,
        "grand_rows": _flag(table, "colGrandTotals", True),
        "grand_cols": _flag(table, "rowGrandTotals", True),
        "subtotals_top": top if top is not None else True,
        "headers": _flag(table, "showHeaders", True),
        "empty": (table.get("missingCaption") or "") if _flag(table, "showMissing", True) else "",
        "style": style,
        "autofit": _flag(table, "useAutoFormatting", False),
    }
