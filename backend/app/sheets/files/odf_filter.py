"""El filtro automático en OpenDocument (ODS): leerlo al importar y escribirlo al exportar.

LibreOffice guarda el filtro de una hoja como un rango de base de datos con botones
(`table:database-range table:display-filter-buttons="true"`; el de la hoja se llama `__Anonymous_Sheet_DB__<n>`) y
sus condiciones como una lista unida con «y» y «o» (`table:filter-and`, `table:filter-or`; «y» va antes que «o»).
REQUIEM guarda un criterio por columna, unidos con «y»: al leer, la lista se pasa a suma de productos y de ella sale el
criterio de cada columna; al escribir se hace al revés (una columna con dos condiciones unidas con «o» se reparte entre
las demás, que es como LibreOffice lo entiende). A diferencia de XLSX, ODS dice qué filas oculta el filtro
(`table:visibility="filter"`) y cuáles están ocultas a mano (`"collapse"`): se respetan tal cual.

LibreOffice no tiene filtros por promedio ni por periodos («este mes», «el trimestre 2»): esos criterios no se
escriben y sus filas quedan ocultas igual, como filtradas.

El filtro avanzado (Datos → Más filtros → Filtro avanzado en LibreOffice) es un rango de base de datos sin botones cuyo
filtro dice dónde están los criterios (`table:condition-source-range-address`) y si muestra repetidos
(`table:display-duplicates="false"` = solo registros únicos). Sus condiciones son la traducción que hace LibreOffice de
los criterios (al volver a aplicarlo los lee otra vez del rango): REQUIEM las escribe igual, con el operador al inicio
de cada celda («>6000») o «=» si no tiene, y al leer usa el rango de criterios.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

from app.sheets import filtering, values
from app.sheets.files.autofilter import date_column, merge_spans, serial_text
from app.sheets.files.model import Report, SheetData
from app.sheets.files.odf_formulas import odf_sheet
from app.sheets.refs import MAX_COLS, MAX_ROWS, col_index, col_letters

_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_LOEXT = "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0"
MAX_PRODUCTS = 64  # productos de la suma (las «o» repartidas): más que esto no se lee ni se escribe
_ANONYMOUS = "__Anonymous_Sheet_DB__"
_TEXT_IN = {
    "contains": "contains",
    "does-not-contain": "not_contains",
    "begins-with": "begins",
    "does-not-begin-with": "not_begins",
    "ends-with": "ends",
    "does-not-end-with": "not_ends",
}
_CMP_IN = {"=": "eq", "!=": "ne", "<": "lt", ">": "gt", "<=": "le", ">=": "ge"}
_TEXT_OUT = {v: k for k, v in _TEXT_IN.items()}
_CMP_OUT = {v: k for k, v in _CMP_IN.items()}
_TOP_IN = {  # (por ciento, inferiores)
    "top values": (False, False),
    "bottom values": (False, True),
    "top percent": (True, False),
    "bottom percent": (True, True),
}
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_WILD = re.compile(r"[*?]")
_CELL = re.compile(r"^\$?(?:(?P<sheet>'(?:[^']|'')*'|[^'.]*)\.)?\$?(?P<col>[A-Za-z]{1,3})\$?(?P<row>[0-9]{1,7})$")


def _t(name: str) -> str:
    return f"{{{_TABLE}}}{name}"


_NODES = {_t("filter-and"), _t("filter-or"), _t("filter-condition")}


@dataclass(frozen=True)
class _Cond:
    """Una condición del archivo: `rule` (op, valor, ¿número?), `values` (los elegidos), `top` (n, por ciento,
    inferiores), `color` (relleno o fuente, color) u `other` (lo que REQUIEM no tiene, como expresiones regulares)."""

    col: int
    kind: str
    data: tuple[Any, ...] = ()


# ---- importar


def read_ranges(el: ElementTree.Element, sheets: list[SheetData], report: Report) -> None:
    """`table:database-ranges` → el filtro de cada hoja: su rango con botones o su filtro avanzado (si hay varios, el
    de la hoja)."""
    by_name = {s.name: s for s in sheets}
    chosen: dict[str, tuple[ElementTree.Element, tuple[int, int, int, int]]] = {}
    for db in el.findall(_t("database-range")):
        buttons = db.get(_t("display-filter-buttons")) == "true"
        flt = db.find(_t("filter"))
        target = _range(db.get(_t("target-range-address")) or "")
        if target is None or target[0] not in by_name:
            if buttons or flt is not None:
                report.warn("filters")
            continue
        name, rect = target[0], target[1]
        if not buttons:
            if flt is None:
                continue
            if flt.get(_t("target-range-address")):
                continue  # avanzado con «copiar a»: el resultado ya está en las celdas, la lista no queda filtrada
            if not _advanced(flt):  # filtro estándar sin botones: REQUIEM no lo tiene (sus filas siguen ocultas)
                report.warn("filters", name)
                continue
        if name in chosen:
            report.warn("filters", name)  # un filtro por hoja, como Excel: se queda el de la hoja
            if not (db.get(_t("name")) or "").startswith(_ANONYMOUS):
                continue
        chosen[name] = (db, rect)
    for name, (db, rect) in chosen.items():
        flt = db.find(_t("filter"))
        if db.get(_t("display-filter-buttons")) != "true" and flt is not None:
            _read_advanced(flt, rect, by_name[name], sheets, report)
        else:
            _read_one(db, rect, by_name[name], report)


def _advanced(flt: ElementTree.Element) -> bool:
    return bool(flt.get(_t("condition-source-range-address"))) or flt.get(_t("condition-source")) == "cell-range"


def _read_advanced(
    flt: ElementTree.Element,
    rect: tuple[int, int, int, int],
    sheet: SheetData,
    sheets: list[SheetData],
    report: Report,
) -> None:
    """Un filtro avanzado en el lugar: la lista y su rango de criterios (las condiciones del archivo no se usan: son la
    traducción de LibreOffice de esas celdas, y REQUIEM las lee del rango al volver a aplicarlo)."""
    r0, c0, r1, c1 = rect
    source = _range(flt.get(_t("condition-source-range-address")) or "")
    where = None if source is None else next((i for i, s in enumerate(sheets) if s.name == source[0]), None)
    if source is None or where is None:
        report.warn("filter_criteria", sheet.name)
    sheet.auto_filter = {
        "range": [r0, c0, r1, c1],
        "columns": {},
        "advanced": {
            "criteria": None if source is None or where is None else list(source[1]),
            "criteria_index": where,
            "unique": flt.get(_t("display-duplicates")) == "false",
            "lost": source is None or where is None,
        },
    }


def _read_one(db: ElementTree.Element, rect: tuple[int, int, int, int], sheet: SheetData, report: Report) -> None:
    r0, c0, r1, c1 = rect
    columns: dict[str, dict[str, Any]] = {}
    lost = False
    flt = db.find(_t("filter"))
    if flt is not None:
        if flt.get(_t("condition-source")) == "cell-range" or flt.get(_t("target-range-address")):
            lost = True  # filtro avanzado (criterios en celdas o resultado en otro lugar)
        else:
            products = _dnf(flt)
            if products is None:
                lost = True
            else:
                columns, lost = _columns(products, sheet, rect)
    if lost:
        report.warn("filter_criteria", sheet.name)
    sheet.auto_filter = {"range": [r0, c0, r1, c1], "columns": columns}


def settle(sheet: SheetData) -> None:
    """Reparte las filas que el archivo marca como filtradas: dentro del rango del filtro son suyas; fuera de él, o si
    la hoja no tiene filtro, quedan ocultas a mano (así se ve igual que en el archivo)."""
    rows, sheet.filter_rows = sheet.filter_rows, []
    af = sheet.auto_filter
    if not af:
        sheet.hidden_rows = merge_spans(sheet.hidden_rows, rows)
        return
    r0, _, r1, _ = af["range"]
    inside: list[list[int]] = []
    outside: list[list[int]] = []
    for a, b in rows:
        if a <= r0:
            outside.append([a, min(b, r0)])
        if b > r1:
            outside.append([max(a, r1 + 1), b])
        if max(a, r0 + 1) <= min(b, r1):
            inside.append([max(a, r0 + 1), min(b, r1)])
    af["hidden"] = merge_spans(inside)
    sheet.hidden_rows = merge_spans(sheet.hidden_rows, outside)


def _range(text: str) -> tuple[str, tuple[int, int, int, int]] | None:
    """`'Hoja 1'.A1:'Hoja 1'.E8` (también con `$` o sin la hoja en el segundo extremo) → (hoja, rango)."""
    parts: list[str] = []
    cur: list[str] = []
    quoted = False
    for ch in text.strip():
        if ch == "'":
            quoted = not quoted
        if ch == ":" and not quoted:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    if len(parts) != 2:
        return None
    a, b = (_CELL.match(p.strip()) for p in parts)
    if a is None or b is None or not a["sheet"]:
        return None
    sheet = a["sheet"]
    if sheet.startswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    try:
        c0, c1 = col_index(a["col"]), col_index(b["col"])
    except ValueError:
        return None
    r0, r1 = int(a["row"]) - 1, int(b["row"]) - 1
    if min(r0, r1) < 0 or min(r0, r1) >= MAX_ROWS:
        return None
    return sheet, (min(r0, r1), min(c0, c1), min(max(r0, r1), MAX_ROWS - 1), min(max(c0, c1), MAX_COLS - 1))


def _cond(el: ElementTree.Element) -> _Cond:
    try:
        col = int(el.get(_t("field-number")) or "0")
    except ValueError:
        return _Cond(-1, "other")
    op = (el.get(_t("operator")) or "=").strip()
    value = el.get(_t("value")) or ""
    numeric = el.get(_t("data-type")) == "number"
    color = el.get(f"{{{_LOEXT}}}data-type")
    items = tuple(i.get(_t("value")) or "" for i in el.findall(_t("filter-set-item")))
    if color in ("background-color", "text-color"):
        if op != "=":
            return _Cond(col, "other")
        by = "fill" if color == "background-color" else "font"
        return _Cond(col, "color", (by, value.upper() if _HEX.match(value) else None))  # sin relleno / automático
    if op in _TOP_IN:
        try:
            n = round(float(value))
        except (ValueError, OverflowError):
            return _Cond(col, "other")
        return _Cond(col, "top", (n, *_TOP_IN[op]))
    if op == "=" and items:
        return _Cond(col, "values", items)
    if op in ("empty", "!empty"):
        return _Cond(col, "rule", ("eq" if op == "empty" else "ne", "", False))
    rule = _TEXT_IN.get(op) or _CMP_IN.get(op)
    if rule is None:
        return _Cond(col, "other")  # expresiones regulares (match) y lo demás
    return _Cond(col, "rule", (rule, value, numeric))


def _dnf(el: ElementTree.Element) -> list[list[_Cond]] | None:
    """El árbol de «y» y «o» como suma de productos (None si crece demasiado)."""
    if el.tag == _t("filter-condition"):
        return [[_cond(el)]]
    parts = [_dnf(k) for k in el if k.tag in _NODES]
    if any(p is None for p in parts):
        return None
    if el.tag == _t("filter-or"):
        out = [prod for part in parts for prod in part or []]
    else:  # table:filter-and (y el propio table:filter)
        out = [[]]
        for part in parts:
            out = [a + b for a in out for b in part or []]
            if len(out) > MAX_PRODUCTS:
                return None
    return out if len(out) <= MAX_PRODUCTS else None


def _columns(
    products: list[list[_Cond]], sheet: SheetData, rect: tuple[int, int, int, int]
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Suma de productos → criterio de cada columna (y si algo no se pudo traer). Lo común a todos los productos va
    con «y»; lo demás tiene que ser cada combinación de una alternativa por columna (las «o» de una columna)."""
    r0, c0, r1, c1 = rect
    lost = False
    common = [c for c in products[0] if all(c in p for p in products[1:])] if products else []
    rest = [[c for c in p if c not in common] for p in products]
    alts: dict[int, list[tuple[_Cond, ...]]] = {}
    for c in common:
        alts[c.col] = [(*alts.get(c.col, [()])[0], c)]
    if any(rest):
        cols = sorted({c.col for p in rest for c in p})
        per: dict[int, list[tuple[_Cond, ...]]] = {col: [] for col in cols}
        combos: set[tuple[tuple[_Cond, ...], ...]] = set()
        ok = True
        for p in rest:
            key = []
            for col in cols:
                part = tuple(c for c in p if c.col == col)
                if not part:  # una «o» entre columnas distintas: REQUIEM une las columnas con «y»
                    ok = False
                    break
                if part not in per[col]:
                    per[col].append(part)
                key.append(part)
            if not ok:
                break
            combos.add(tuple(key))
        if ok and len(combos) == math.prod(len(v) for v in per.values()):
            for col, v in per.items():
                if col in alts:  # la misma columna con «y» y con «o»
                    lost = True
                    del alts[col]
                else:
                    alts[col] = v
        else:
            lost = True
    out: dict[str, dict[str, Any]] = {}
    for col, a in sorted(alts.items()):
        absolute = c0 + col
        crit = _criteria(a, sheet, absolute, r0, r1) if col >= 0 and absolute <= c1 else None
        if crit is None:
            lost = True
            continue
        out[str(absolute)] = crit
    return out, lost


def _criteria(alts: list[tuple[_Cond, ...]], sheet: SheetData, col: int, r0: int, r1: int) -> dict[str, Any] | None:
    if len(alts) == 1:
        both = alts[0]
        if len(both) == 1:
            return _single(both[0], sheet, col, r0, r1)
        if len(both) == 2 and all(c.kind == "rule" for c in both):
            return {"kind": "custom", "rules": [_rule(c, sheet, col, r0, r1) for c in both], "any": False}
        return None
    if any(len(a) != 1 for a in alts):
        return None
    conds = [a[0] for a in alts]
    if len(conds) == 2 and all(c.kind == "rule" for c in conds):
        return {"kind": "custom", "rules": [_rule(c, sheet, col, r0, r1) for c in conds], "any": True}
    # Varias «es igual a» (así guardaban LibreOffice y OpenOffice una lista de valores), con o sin «vacías».
    sets = [c for c in conds if c.kind == "values"]
    blanks = [c for c in conds if c.kind == "rule" and c.data[:2] == ("eq", "")]
    plain = [c for c in conds if c.kind == "rule" and c.data[0] == "eq" and c.data[1] and not _WILD.search(c.data[1])]
    if len(sets) <= 1 and len(blanks) <= 1 and len(sets) + len(blanks) + len(plain) == len(conds):
        items = [*(sets[0].data if sets else ()), *(c.data[1] for c in plain)]
        return _values(items, bool(blanks), sheet, col, r0, r1)
    return None


def _single(c: _Cond, sheet: SheetData, col: int, r0: int, r1: int) -> dict[str, Any] | None:
    if c.kind == "rule":
        return {"kind": "custom", "rules": [_rule(c, sheet, col, r0, r1)], "any": False}
    if c.kind == "values":
        return _values(list(c.data), False, sheet, col, r0, r1)
    if c.kind == "top":
        n, percent, bottom = c.data
        return {"kind": "top", "n": n, "percent": percent, "bottom": bottom}
    if c.kind == "color":
        by, color = c.data
        return {"kind": "color", "by": by, "color": color}
    return None


def _rule(c: _Cond, sheet: SheetData, col: int, r0: int, r1: int) -> dict[str, str]:
    op, value, _numeric = c.data
    if value and op in _CMP_OUT:
        value = serial_text(sheet, col, r0, r1, value)  # una fecha como número de serie → ISO
    return {"op": op, "value": value[: filtering.MAX_RULE_CHARS]}


def _values(items: list[str], blanks: bool, sheet: SheetData, col: int, r0: int, r1: int) -> dict[str, Any]:
    """Los valores elegidos. LibreOffice escribe las fechas en ISO: se vuelven las fechas de la columna (`dates`),
    que al guardar la hoja se cambian por el texto con que se ven."""
    is_date = date_column(sheet, col, r0, r1)
    texts: list[str] = []
    dates: list[list[int]] = []
    for item in items:
        if item == "":
            blanks = True
            continue
        m = _ISO.match(item) if is_date else None
        if m:
            dates.append([int(m[1]), int(m[2]), int(m[3])])
        else:
            texts.append(item[: filtering.MAX_ITEM_CHARS])
    crit: dict[str, Any] = {
        "kind": "values",
        "items": list(dict.fromkeys(texts))[: filtering.MAX_ITEMS],
        "blanks": blanks,
    }
    if dates:
        crit["dates"] = dates
    return crit


# ---- exportar


def table_range(name: str, table: Any) -> str:
    """Una tabla como rango de base de datos con su nombre (en LibreOffice, Datos → Seleccionar rango; al guardarlo
    como XLSX, LibreOffice lo escribe como tabla): encabezados y datos, sin la fila de totales (un rango de base de
    datos no la tiene) y sin botones de filtro (en un ODS esos botones son el filtro de la hoja). Su aspecto va en el
    formato de las celdas."""
    r0, c0, r1, c1 = table.range
    r1 -= int(table.totals)
    sheet = odf_sheet(name).removeprefix("$")
    address = f"{sheet}.{col_letters(c0)}{r0 + 1}:{sheet}.{col_letters(c1)}{r1 + 1}"
    header = "true" if table.header else "false"
    return (
        f"<table:database-range table:name={quoteattr(table.name)} table:target-range-address={quoteattr(address)} "
        f'table:contains-header="{header}"/>'
    )


def write_range(name: str, index: int, state: filtering.FilterState, settings: dict[str, Any]) -> str:
    """El filtro de una hoja como `table:database-range` (las filas que oculta van en las filas, como «filter»)."""
    r0, c0, r1, c1 = state.range
    sheet = odf_sheet(name).removeprefix("$")
    address = f"{sheet}.{col_letters(c0)}{r0 + 1}:{sheet}.{col_letters(c1)}{r1 + 1}"
    full = filtering.full(settings)
    products: list[list[str]] = [[]]
    for key in sorted(state.columns, key=int):
        alts = _alternatives(state.columns[key], int(key) - c0, full)
        if not alts:
            continue
        grown = [p + a for p in products for a in alts]
        if len(grown) > MAX_PRODUCTS:
            continue  # demasiadas «o» repartidas: ese criterio no se escribe (sus filas siguen como filtradas)
        products = grown
    attrs = (
        f'table:name="{_ANONYMOUS}{index}" table:target-range-address={quoteattr(address)} '
        'table:display-filter-buttons="true"'
    )
    if products == [[]]:
        return f"<table:database-range {attrs}/>"
    if len(products) == 1:
        tree = f"<table:filter-and>{''.join(products[0])}</table:filter-and>"
    else:
        tree = (
            "<table:filter-or>"
            + "".join(p[0] if len(p) == 1 else f"<table:filter-and>{''.join(p)}</table:filter-and>" for p in products)
            + "</table:filter-or>"
        )
    return f"<table:database-range {attrs}><table:filter>{tree}</table:filter></table:database-range>"


# Cómo lee LibreOffice cada celda del rango de criterios: el operador al inicio («>6000», «<>x»); sin él, «=».
_PREFIXES = ("<=", ">=", "<>", "<", ">", "=")
_PREFIX_OUT = {"<=": "<=", ">=": ">=", "<>": "!=", "<": "<", ">": ">", "=": "="}
# Una condición que cumple toda fila (vacía o no): para criterios que no tienen traducción (calculados o una fila de
# criterios en blanco, que en Excel deja pasar todo); LibreOffice necesita al menos una para conservar el filtro.
_ANY_ROW = [
    ['<table:filter-condition table:field-number="0" table:operator="empty" table:value="" table:data-type="number"/>'],
    ['<table:filter-condition table:field-number="0" table:operator="!=" table:value=""/>'],
]  # vacía «o» no vacía


def _shown(value: Any) -> str | None:
    """El texto de un valor de celda para comparar títulos y leer criterios (None: error o lógico)."""
    if not isinstance(value, dict):
        return None
    if value.get("t") == "s":
        return str(value.get("v") or "")
    if value.get("t") == "n":
        n = float(value["v"])
        return str(int(n)) if n.is_integer() else repr(n)
    return None


def _values_in(cells: Any, rect: tuple[int, int, int, int] | list[int]) -> dict[tuple[int, int], Any]:
    r0, c0, r1, c1 = rect
    return {(r, c): v for r, c, _i, v, _st in cells if r0 <= r <= r1 and c0 <= c <= c1}


def _criteria_products(
    headers: list[str | None], crit: dict[tuple[int, int], Any], rect: list[int], settings: dict[str, Any]
) -> list[list[str]]:
    """Los criterios como condiciones de LibreOffice: cada fila una «o», cada celda una «y» sobre la columna de la
    lista con el mismo título."""
    r0, c0, r1, c1 = rect
    labels = {c: (_shown(crit.get((r0, c))) or "").strip().casefold() for c in range(c0, c1 + 1)}
    fields = {h.strip().casefold(): k for k, h in enumerate(headers) if h is not None and h.strip()}
    products: list[list[str]] = []
    for r in range(r0 + 1, r1 + 1):
        conds: list[str] = []
        for c in range(c0, c1 + 1):
            raw = crit.get((r, c))
            if raw is None or labels[c] not in fields:
                continue
            text = _shown(raw)
            if text is None or text == "":
                continue
            field = fields[labels[c]]
            if raw.get("t") == "n":
                conds.append(_condition(field, "=", text, ' table:data-type="number"'))
                continue
            op = next((p for p in _PREFIXES if text.startswith(p)), "")
            rest = text[len(op) :]
            if rest == "" and op in ("=", "<>"):
                conds.append(
                    _condition(field, "empty", "", ' table:data-type="number"')
                    if op == "="
                    else _condition(field, "!=", "")
                )
                continue
            v = values.parse_input(rest, decimal=str(settings["decimal"]), dmy=bool(settings["dmy"])).value
            if v is not None and v.get("t") == "n":
                n = float(v["v"])
                number = str(int(n)) if n.is_integer() else repr(n)
                conds.append(_condition(field, _PREFIX_OUT[op or "="], number, ' table:data-type="number"'))
            else:
                conds.append(_condition(field, _PREFIX_OUT[op or "="], rest))
        if not conds:
            return _ANY_ROW  # una fila sin condiciones que traducir: pasa todo
        products.append(conds)
    return products or _ANY_ROW


def write_advanced(
    name: str,
    index: int,
    state: filtering.FilterState,
    list_cells: Any,
    criteria: tuple[str, Any] | None,
    settings: dict[str, Any],
) -> str:
    """Un filtro avanzado en el lugar como lo guarda LibreOffice: rango sin botones con el rango de criterios en su
    filtro (`criteria`: el nombre de la hoja de los criterios y sus celdas; None si ya no hay criterios)."""
    spec = state.advanced
    assert spec is not None
    r0, c0, r1, c1 = state.range
    sheet = odf_sheet(name).removeprefix("$")
    address = f"{sheet}.{col_letters(c0)}{r0 + 1}:{sheet}.{col_letters(c1)}{r1 + 1}"
    attrs = f'table:name="{_ANONYMOUS}{index}" table:target-range-address={quoteattr(address)}'
    if spec.criteria is None or spec.lost or criteria is None:
        return f"<table:database-range {attrs}/>"  # sin criterios: las filas siguen ocultas como filtradas
    first = _values_in(list_cells, [r0, c0, r0, c1])
    headers = [_shown(first.get((r0, c))) for c in range(c0, c1 + 1)]
    cr0, cc0, cr1, cc1 = spec.criteria
    products = _criteria_products(
        headers, _values_in(criteria[1], spec.criteria), spec.criteria, filtering.full(settings)
    )
    csheet = odf_sheet(criteria[0]).removeprefix("$")
    source = f"{csheet}.{col_letters(cc0)}{cr0 + 1}:{csheet}.{col_letters(cc1)}{cr1 + 1}"
    flt = f"table:condition-source-range-address={quoteattr(source)}"
    if spec.unique:
        flt += ' table:display-duplicates="false"'
    if len(products) == 1:
        tree = f"<table:filter-and>{''.join(products[0])}</table:filter-and>"
    else:
        tree = (
            "<table:filter-or>"
            + "".join(p[0] if len(p) == 1 else f"<table:filter-and>{''.join(p)}</table:filter-and>" for p in products)
            + "</table:filter-or>"
        )
    return f"<table:database-range {attrs}><table:filter {flt}>{tree}</table:filter></table:database-range>"


def _condition(field: int, op: str, value: str, extra: str = "", body: str = "") -> str:
    attrs = f'table:field-number="{field}" table:operator={quoteattr(op)} table:value={quoteattr(value)}{extra}'
    if body:
        return f"<table:filter-condition {attrs}>{body}</table:filter-condition>"
    return f"<table:filter-condition {attrs}/>"


def _alternatives(crit: Any, field: int, settings: dict[str, Any]) -> list[list[str]] | None:
    """Las condiciones de una columna: alternativas unidas con «o», cada una con sus condiciones unidas con «y»."""
    if isinstance(crit, filtering.ValuesFilter):
        alts: list[list[str]] = []
        if crit.items:
            body = "".join(f"<table:filter-set-item table:value={quoteattr(x)}/>" for x in crit.items)
            alts.append([_condition(field, "=", crit.items[0], body=body)])
        if crit.blanks:
            alts.append([_condition(field, "empty", "", ' table:data-type="number"')])
        return alts or None
    if isinstance(crit, filtering.CustomFilter):
        conds = [_rule_out(rule, field, settings) for rule in crit.rules]
        return [[c] for c in conds] if crit.any and len(conds) > 1 else [conds]
    if isinstance(crit, filtering.TopFilter):
        op = ("bottom" if crit.bottom else "top") + (" percent" if crit.percent else " values")
        return [[_condition(field, op, str(crit.n), ' table:data-type="number"')]]
    if isinstance(crit, filtering.ColorFilter):
        kind = "background-color" if crit.by == "fill" else "text-color"
        value = crit.color.lower() if crit.color else ("transparent" if crit.by == "fill" else "window-font-color")
        return [[_condition(field, "=", value, f' loext:data-type="{kind}"')]]
    return None  # por promedio y por periodo: LibreOffice no los tiene


def _rule_out(rule: filtering.Rule, field: int, settings: dict[str, Any]) -> str:
    """Una condición como la escribe LibreOffice al abrir un libro de Excel. «No vacías» va como «no es igual a» nada y
    los números sin `table:data-type`: LibreOffice 24.2 lee bien `!empty` y los números con tipo, pero al volver a
    guardar pierde su valor (también en sus propios archivos); así lo conserva."""
    if rule.value == "":
        if rule.op.startswith("n"):
            return _condition(field, "!=", "")
        return _condition(field, "empty", "", ' table:data-type="number"')
    if rule.op in _TEXT_OUT:
        return _condition(field, _TEXT_OUT[rule.op], rule.value)
    parsed = values.parse_input(rule.value, decimal=str(settings["decimal"]), dmy=bool(settings["dmy"]))
    v = parsed.value
    if v is not None and v.get("t") == "n":  # números y fechas: LibreOffice compara con el número (de serie)
        n = float(v["v"])
        return _condition(field, _CMP_OUT[rule.op], str(int(n)) if n.is_integer() else repr(n))
    return _condition(field, _CMP_OUT[rule.op], rule.value)
