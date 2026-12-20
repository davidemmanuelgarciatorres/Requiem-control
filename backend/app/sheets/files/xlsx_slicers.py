"""Segmentaciones de datos en XLSX, como las de Excel.

Escritura. Cada segmentación de REQUIEM (`drawings.SlicerObj`) va como la guarda Excel: su caché (`slicerCache`, con
el nombre definido `Slicer_…` que Excel le da), la parte `slicers` de su hoja (nombre, título, encabezado, columnas y
estilo) y su marco en el dibujo de la hoja (`sle:slicer`, dentro de `mc:AlternateContent` con un rectángulo de
respaldo para los programas que no tienen segmentaciones; lo escribe `xlsx_drawings`). La de una tabla dinámica
(Excel 2010) lleva en su caché los elementos del campo, con los elegidos y los que no tienen datos con los demás
filtros; el filtro mismo ya va en la tabla dinámica (los elementos ocultos del campo, también los de un campo que no
está en ninguna área, ver `xlsx_pivots`). La de una tabla (Excel 2013) solo dice la tabla y la columna: lo elegido es
el filtro de la tabla, que ya va en el archivo. openpyxl no tiene segmentaciones: sus partes se agregan al paquete ya
escrito (`inject`).

No se escribe la segmentación cuyo destino ya no está o cuyo campo está agrupado en la tabla dinámica (Excel guarda
de otro modo los elementos de un campo agrupado).

Lectura. Las segmentaciones del archivo vuelven a ser objetos de dibujo: el marco del dibujo (que `xlsx_drawings` lee
como un objeto provisional) se completa con su parte `slicers` y su caché: su tabla dinámica (por la hoja y el
nombre; lo elegido en un campo que no está en ninguna área se toma de la caché) o su tabla (por su número) y su
columna. Las que no se pueden completar (de una tabla dinámica que no se pudo leer, OLAP…) no se importan y se
informa. Los nombres definidos de sus cachés no se importan.
"""

import io
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree

from openpyxl.workbook.defined_name import DefinedName

from app.sheets import drawings as dw
from app.sheets import pivot_engine as pve
from app.sheets import pivots as pv
from app.sheets import slicers as slc
from app.sheets.files.model import Report, SheetData
from app.sheets.files.validations import _sheet_parts
from app.sheets.files.xlsx_pivots import Entry, Written, _cache_fields, _rels, _tag, _xml, _xml_bytes

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
X15 = "http://schemas.microsoft.com/office/spreadsheetml/2010/11/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A14 = "http://schemas.microsoft.com/office/drawing/2010/main"
SLE = "http://schemas.microsoft.com/office/drawing/2010/slicer"  # el marco del dibujo (y el `uri` de su graphicData)
SLE15 = "http://schemas.microsoft.com/office/drawing/2012/slicer"  # lo que pide el marco de una tabla (Excel 2013)
_REL_CACHE = "http://schemas.microsoft.com/office/2007/relationships/slicerCache"
_REL_SLICER = "http://schemas.microsoft.com/office/2007/relationships/slicer"
_MIME_CACHE = "application/vnd.ms-excel.slicerCache+xml"
_MIME_SLICER = "application/vnd.ms-excel.slicer+xml"
_EXT_BOOK_PIVOT = "{BBE1A952-AA13-448e-AADC-164F8A28A991}"  # x14:slicerCaches del libro
_EXT_BOOK_TABLE = "{46BE6895-7355-4a93-B00E-2C351335B9C9}"  # x15:slicerCaches del libro
_EXT_SHEET_PIVOT = "{A8765BA9-456A-4dab-B4F3-ACF838C121DE}"  # x14:slicerList de la hoja
_EXT_SHEET_TABLE = "{3A4CF648-6AED-40f4-86FF-DC5316D8AED3}"  # la de las segmentaciones de tablas
_EXT_TABLE_CACHE = "{2F2917AC-EB37-4324-AD4E-5DD8C200BD13}"  # x15:tableSlicerCache
_ROW_HEIGHT = 241300  # el alto de los botones de Excel (EMU, 0.25 pulgadas)
_MAX_COLS = 20  # columnas de botones (como `drawings.SlicerObj`)
_NOTE = {
    "es": "Esta forma representa una segmentación de datos. Las segmentaciones de {0} se pueden usar en Excel {1} o "
    "posterior.",
    "en": "This shape represents a {0} slicer. {0} slicers are supported in Excel {1} or later.",
}
_KIND = {"es": ("tablas dinámicas", "tablas"), "en": ("PivotTable", "table")}

ElementTree.register_namespace("mc", MC)
ElementTree.register_namespace("sle", SLE)


# --------------------------------------------------------------------------- escritura


@dataclass
class Frame:
    """El marco de una segmentación en el dibujo de su hoja."""

    name: str  # el de la segmentación (único en el libro; también el del objeto en el dibujo)
    table: bool  # de una tabla (Excel 2013) o de una tabla dinámica (Excel 2010)
    note: str  # el texto del rectángulo de respaldo


@dataclass
class _Cache:
    obj: dict[str, Any]
    source: str  # el campo, como se llama en el origen de la tabla dinámica o en la tabla
    pivot: str | None = None
    items: list[tuple[str, bool, bool]] = field(default_factory=list)  # (clave, elegido, con datos), en su orden
    table: str | None = None
    column: int = 0  # su número en la tabla (desde 1)
    name: str = ""  # Slicer_… (también un nombre definido)
    sheet: str = ""  # id de la hoja de la segmentación
    slicer: str = ""  # nombre de la segmentación


@dataclass
class Plan:
    """Las segmentaciones que van en el archivo."""

    titles: dict[str, str]  # id de la hoja → su nombre en el archivo
    caches: list[_Cache] = field(default_factory=list)
    frames: dict[str, dict[str, Frame]] = field(default_factory=dict)  # id de la hoja → id del objeto → su marco
    pivots: dict[str, Written] = field(default_factory=dict)  # id de la tabla dinámica → lo escrito (`xlsx_pivots`)


def plan(
    sheets: list[Any],
    entries: dict[str, list[Entry]],
    titles: dict[str, str],
    defined: Iterable[str],
    settings: dict[str, Any],
) -> Plan:
    """Qué segmentaciones de `sheets` van en el archivo, con sus nombres (`defined`: los nombres definidos que se
    escriben; las cachés no los repiten). `entries`: las tablas dinámicas que se escriben (`xlsx_pivots.entries`)."""
    out = Plan(dict(titles))
    by_pivot = {e.pivot["id"]: e for items in entries.values() for e in items}
    taken = {str(n).upper() for n in defined}
    names: set[str] = set()
    lang = "en" if str(settings.get("locale", "")).startswith("en") else "es"
    for s in sheets:
        if str(s.id) not in titles:
            continue
        for o in slc.of_sheet(s):
            cache = _cache_for(o, by_pivot, sheets, settings)
            if cache is None:
                continue
            cache.name = _cache_name(cache.source, taken)
            cache.sheet = str(s.id)
            cache.slicer = _unique(o.get("name") or cache.source, names)
            out.caches.append(cache)
            table = cache.table is not None
            kind, version = _KIND[lang][int(table)], "2013" if table else "2010"
            note = _NOTE[lang].format(kind, version)
            out.frames.setdefault(str(s.id), {})[o["id"]] = Frame(cache.slicer, table, note)
    return out


def _cache_for(
    o: dict[str, Any], by_pivot: dict[str, Entry], sheets: list[Any], settings: dict[str, Any]
) -> _Cache | None:
    if o.get("pivot"):
        e = by_pivot.get(o["pivot"])
        col = e.src.index().get(o["field"].casefold()) if e is not None else None
        if e is None or col is None or _grouped(e.pivot, o["field"]):
            return None
        try:
            got = pve.slicer_items(e.src, e.pivot, o["field"], settings, e.slicers, o["sort"])
        except pv.PivotError:
            return None
        items = [(it["key"], bool(it["selected"]), bool(it["data"])) for it in got["items"]]
        return _Cache(o, e.src.heads[col], pivot=o["pivot"], items=items)
    found = slc.find_table(sheets, o.get("table") or "")
    if found is None:
        return None
    t = found[1]
    k = next((k for k, c in enumerate(t.columns) if c.name.casefold() == o["field"].casefold()), None)
    if k is None:
        return None
    return _Cache(o, t.columns[k].name, table=t.name, column=k + 1)


def _grouped(p: dict[str, Any], name: str) -> bool:
    """Si el campo está agrupado (por fechas o en intervalos) en un área de la tabla dinámica."""
    wanted = name.casefold()
    opts = p.get("fields") or {}
    return any(
        f.casefold() == wanted and (opts.get(f) or {}).get("group") for a in ("rows", "cols") for f in p.get(a) or []
    )


def _cache_name(name: str, taken: set[str]) -> str:
    """El nombre de la caché como lo pone Excel («Slicer_Región», «Slicer_Región1»…): también es un nombre definido."""
    base = "Slicer_" + re.sub(r"[^\w.]", "_", name)[:200]
    out, n = base, 0
    while out.upper() in taken:
        n += 1
        out = f"{base}{n}"
    taken.add(out.upper())
    return out


def _unique(name: str, taken: set[str]) -> str:
    base = name.strip()[:100] or "Segmentación"
    out, n = base, 0
    while out.casefold() in taken:
        n += 1
        out = f"{base} {n}"
    taken.add(out.casefold())
    return out


def add_names(book: Any, p: Plan) -> None:
    """Los nombres definidos de las cachés («Slicer_…» = #N/A), como los escribe Excel."""
    for c in p.caches:
        book.defined_names[c.name] = DefinedName(c.name, attr_text="#N/A")


def inject(content: bytes, p: Plan) -> bytes:
    """El paquete que escribió openpyxl con las partes de las segmentaciones: sus cachés (y su lista en el libro),
    sus partes `slicers` (y su lista en cada hoja), sus relaciones y sus tipos de contenido."""
    if not p.caches:
        return content
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        infos = zf.infolist()
        files = {i.filename: zf.read(i.filename) for i in infos}
    book = ElementTree.fromstring(files["xl/workbook.xml"])  # noqa: S314 - el que acaba de escribir openpyxl
    book_rels = "xl/_rels/workbook.xml.rels"
    targets = {rid: target for rid, _kind, target in _rel_list(files.get(book_rels))}
    tab_ids: dict[str, str] = {}
    sheet_parts: dict[str, str] = {}
    for el in book.iter(f"{{{MAIN}}}sheet"):
        title = el.get("name") or ""
        tab_ids[title] = el.get("sheetId") or ""
        sheet_parts[title] = targets.get(el.get(f"{{{R}}}id") or "", "").lstrip("/")
    table_ids: dict[str, str] = {}
    for path, data in files.items():
        if path.startswith("xl/tables/") and path.endswith(".xml"):
            t = ElementTree.fromstring(data)  # noqa: S314
            table_ids[(t.get("displayName") or t.get("name") or "").casefold()] = t.get("id") or ""

    new: dict[str, bytes] = {}
    overrides: list[tuple[str, str]] = []
    links: dict[bool, list[str]] = {False: [], True: []}  # las cachés del libro (de tablas dinámicas y de tablas)
    by_sheet: dict[str, dict[bool, list[_Cache]]] = {}
    for n, c in enumerate(p.caches, 1):
        path = f"xl/slicerCaches/slicerCache{n}.xml"
        desc = c.obj.get("sort") == "desc"
        attrs = {"xmlns": X14, "xmlns:mc": MC, "mc:Ignorable": "x", "xmlns:x": MAIN, "name": c.name}
        attrs["sourceName"] = c.source
        if c.table is not None:
            ext = _tag(
                "x15:tableSlicerCache",
                {
                    "tableId": table_ids[c.table.casefold()],
                    "column": c.column,
                    "sortOrder": "descending" if desc else None,
                    "crossFilter": "showItemsWithNoData",
                },
            )
            body = _tag("extLst", None, _tag("x:ext", {"uri": _EXT_TABLE_CACHE, "xmlns:x15": X15}, ext))
        else:
            w = p.pivots[c.pivot or ""]
            body = _tag(
                "pivotTables", None, _tag("pivotTable", {"tabId": tab_ids[w.sheet], "name": w.entry.pivot["name"]})
            )
            body += _tag("data", None, _tabular(c, w, desc))
        new[path] = _xml_bytes(_tag("slicerCacheDefinition", attrs, body))
        overrides.append(("/" + path, _MIME_CACHE))
        files[book_rels], rid = _add_rel(files.get(book_rels), _REL_CACHE, "/" + path)
        links[c.table is not None].append(rid)
        by_sheet.setdefault(c.sheet, {}).setdefault(c.table is not None, []).append(c)

    n = 0
    for sheet_id, groups in by_sheet.items():
        part = sheet_parts[p.titles[sheet_id]]
        rels_path = part.rsplit("/", 1)[0] + "/_rels/" + part.rsplit("/", 1)[1] + ".rels"
        exts = []
        for table in (False, True):
            if table not in groups:
                continue
            n += 1
            path = f"xl/slicers/slicer{n}.xml"
            body = "".join(_slicer_xml(c) for c in groups[table])
            new[path] = _xml_bytes(
                _tag("slicers", {"xmlns": X14, "xmlns:mc": MC, "mc:Ignorable": "x", "xmlns:x": MAIN}, body)
            )
            overrides.append(("/" + path, _MIME_SLICER))
            files[rels_path], rid = _add_rel(files.get(rels_path), _REL_SLICER, "/" + path)
            item = _tag("x14:slicer", {"r:id": rid})
            if table:
                lst = _tag("x14:slicerList", {"xmlns:x14": X14}, item)
                exts.append(_tag("ext", {"uri": _EXT_SHEET_TABLE, "xmlns:x15": X15, "xmlns:r": R}, lst))
            else:
                lst = _tag("x14:slicerList", None, item)
                exts.append(_tag("ext", {"uri": _EXT_SHEET_PIVOT, "xmlns:x14": X14, "xmlns:r": R}, lst))
        files[part] = _with_ext(files[part], "worksheet", "".join(exts))

    exts = []
    if links[False]:
        caches = "".join(_tag("x14:slicerCache", {"r:id": rid}) for rid in links[False])
        lst = _tag("x14:slicerCaches", None, caches)
        exts.append(_tag("ext", {"uri": _EXT_BOOK_PIVOT, "xmlns:x14": X14, "xmlns:r": R}, lst))
    if links[True]:
        caches = "".join(_tag("x14:slicerCache", {"r:id": rid}) for rid in links[True])
        lst = _tag("x15:slicerCaches", {"xmlns:x14": X14}, caches)
        exts.append(_tag("ext", {"uri": _EXT_BOOK_TABLE, "xmlns:x15": X15, "xmlns:r": R}, lst))
    files["xl/workbook.xml"] = _with_ext(files["xl/workbook.xml"], "workbook", "".join(exts))
    types = "".join(_tag("Override", {"PartName": name, "ContentType": mime}) for name, mime in overrides)
    files["[Content_Types].xml"] = _insert(files["[Content_Types].xml"], "Types", types)

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        written = set()
        for info in infos:
            dst.writestr(info, files[info.filename])
            written.add(info.filename)
        for path, data in [*((k, v) for k, v in files.items() if k not in written), *new.items()]:
            dst.writestr(path, data)
    return out.getvalue()


def _tabular(c: _Cache, w: Written, desc: bool) -> str:
    """Los elementos de la caché de la tabla dinámica (en el orden de los botones; `x`: su lugar en la caché de la
    tabla dinámica), los elegidos (`s`) y los que no tienen datos con los demás filtros (`nd`)."""
    keys = w.keys.get(c.source.casefold(), [])
    where = {k: x for x, k in enumerate(keys)}
    listed = [(where[k], sel, data) for k, sel, data in c.items if k in where]
    seen = {x for x, _, _ in listed}
    listed += [(x, True, False) for x in range(len(keys)) if x not in seen]  # sin registros: sin datos
    items = "".join(
        _tag("i", {"x": x, "s": "1" if sel else None, "nd": None if data else "1"}) for x, sel, data in listed
    )
    attrs = {
        "pivotCacheId": w.cache_id,
        "sortOrder": "descending" if desc else None,
        "crossFilter": "showItemsWithNoData",
    }
    return _tag("tabular", attrs, _tag("items", {"count": len(listed)}, items))


def _slicer_xml(c: _Cache) -> str:
    o = c.obj
    return _tag(
        "slicer",
        {
            "name": c.slicer,
            "cache": c.name,
            "caption": o.get("caption") or c.source,
            "columnCount": o["cols"] if o.get("cols", 1) != 1 else None,
            "showCaption": None if o.get("header", True) else "0",
            "style": o.get("style") or None,
            "rowHeight": _ROW_HEIGHT,
        },
    )


def _rel_list(data: bytes | None) -> list[tuple[str, str, str]]:
    """(Id, Type, Target) de un archivo de relaciones."""
    if not data:
        return []
    root = ElementTree.fromstring(data)  # noqa: S314
    return [(r.get("Id") or "", r.get("Type") or "", r.get("Target") or "") for r in root]


def _add_rel(data: bytes | None, kind: str, target: str) -> tuple[bytes, str]:
    """El archivo de relaciones con una más (y su Id, uno que no usa ninguna otra)."""
    used = {rid for rid, _, _ in _rel_list(data)}
    n = len(used) + 1
    while f"rId{n}" in used:
        n += 1
    rid = f"rId{n}"
    rel = _tag("Relationship", {"Id": rid, "Type": kind, "Target": target})
    if not data:
        pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
        return _xml_bytes(_tag("Relationships", {"xmlns": pkg}, rel)), rid
    return _insert(data, "Relationships", rel), rid


def _insert(data: bytes, root: str, xml: str) -> bytes:
    """`xml` al final del elemento raíz `root` (que openpyxl escribe sin prefijo; puede estar vacío: `<root … />`)."""
    text = data.decode("utf-8")
    close = f"</{root}>"
    at = text.rfind(close)
    if at >= 0:
        return (text[:at] + xml + text[at:]).encode("utf-8")
    m = re.search(rf"<{root}\b[^>]*?\s*/>", text)
    if m is None:
        raise ValueError(f"sin <{root}>")
    opening = re.sub(r"\s*/>$", ">", m.group(0))
    return (text[: m.start()] + opening + xml + close + text[m.end() :]).encode("utf-8")


def _with_ext(data: bytes, root: str, exts: str) -> bytes:
    """La parte con estas extensiones al final de su `extLst` (el último hijo de la raíz; se crea si no lo tiene)."""
    text = data.decode("utf-8")
    close = f"</{root}>"
    at = text.rfind(close)
    if at < 0:
        raise ValueError(f"sin </{root}>")
    head = text[:at].rstrip()
    if head.endswith("</extLst>"):
        head = head[: -len("</extLst>")] + exts + "</extLst>"
    else:
        head += f"<extLst>{exts}</extLst>"
    return (head + text[at:]).encode("utf-8")


# --------------------------------------------------------------------------- lectura


def read_xlsx(content: bytes, sheets: list[SheetData], report: Report) -> set[str]:
    """Completa las segmentaciones que dejó `xlsx_drawings` en `SheetData.objects` (las que no se pueden completar se
    quitan y se informan). Da los nombres de las cachés del archivo (en minúsculas): sus nombres definidos no son de la
    persona y no se importan."""
    caches: dict[str, ElementTree.Element] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            for kind, target in _rels(zf, "xl/workbook.xml", names):
                if kind.endswith("/slicerCache") and target in names:
                    el = _xml(zf, target)
                    caches[(el.get("name") or "").casefold()] = el
            if any(s.slicers for s in sheets):
                _complete_all(zf, names, sheets, caches, report)
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile, ValueError):
        for s in sheets:
            if s.slicers:
                report.warn("objects", s.name, item="slicer")
                s.objects = [o for o in s.objects if o["id"] not in s.slicers]
    for s in sheets:
        s.slicers = {}
    return set(caches)


@dataclass
class _Book:
    zf: zipfile.ZipFile
    names: set[str]
    sheets: list[SheetData]
    parts: dict[str, str]  # hoja → su parte
    tabs: dict[str, str]  # sheetId → hoja
    tables: dict[str, tuple[str, dict[str, str]]]  # número de tabla → (nombre, número de columna → nombre)


def _complete_all(
    zf: zipfile.ZipFile,
    names: set[str],
    sheets: list[SheetData],
    caches: dict[str, ElementTree.Element],
    report: Report,
) -> None:
    parts = _sheet_parts(zf)
    tabs = {
        el.get("sheetId") or "": el.get("name") or "" for el in _xml(zf, "xl/workbook.xml").iter(f"{{{MAIN}}}sheet")
    }
    tables: dict[str, tuple[str, dict[str, str]]] = {}
    for part in parts.values():
        for kind, target in _rels(zf, part, names) if part in names else []:
            if kind.endswith("/table") and target in names:
                t = _xml(zf, target)
                cols = {c.get("id") or "": c.get("name") or "" for c in t.iter(f"{{{MAIN}}}tableColumn")}
                tables[t.get("id") or ""] = (t.get("displayName") or t.get("name") or "", cols)
    book = _Book(zf, names, sheets, parts, tabs, tables)
    for data in sheets:
        if not data.slicers:
            continue
        defs: dict[str, ElementTree.Element] = {}
        part = parts.get(data.name, "")
        for kind, target in _rels(zf, part, names) if part in names else []:
            if kind.endswith("/slicer") and target in names:
                for el in _xml(zf, target).iter(f"{{{X14}}}slicer"):
                    defs[(el.get("name") or "").casefold()] = el
        out = []
        for o in data.objects:
            name = data.slicers.get(o["id"])
            if name is None:
                out.append(o)
                continue
            found = defs.get(name.casefold())
            cache = caches.get((found.get("cache") or "").casefold()) if found is not None else None
            try:
                done = _complete(book, o, found, cache) if found is not None and cache is not None else None
            except (ValueError, KeyError, ElementTree.ParseError):
                done = None
            if done is None:
                report.warn("objects", data.name, item="slicer")
                continue
            out.append(done)
        data.objects = out


def _complete(
    book: _Book, o: dict[str, Any], el: ElementTree.Element, cache: ElementTree.Element
) -> dict[str, Any] | None:
    name = cache.get("sourceName") or ""
    caption = el.get("caption") or ""
    style = el.get("style") or ""
    fields: dict[str, Any] = {
        "caption": caption if caption.casefold() != name.casefold() else "",
        "header": (el.get("showCaption") or "1") not in ("0", "false"),
        "cols": min(max(int(el.get("columnCount") or 1), 1), _MAX_COLS),
        "style": style if style in dw.SLICER_STYLES else "SlicerStyleLight1",
    }
    pt = cache.find(f"{{{X14}}}pivotTables/{{{X14}}}pivotTable")
    tab = cache.find(f"{{{X14}}}data/{{{X14}}}tabular")
    tsc = next(cache.iter(f"{{{X15}}}tableSlicerCache"), None)
    if pt is not None and tab is not None:
        home_name = book.tabs.get(pt.get("tabId") or "")
        home = next((s for s in book.sheets if s.name == home_name), None)
        wanted = (pt.get("name") or "").casefold()
        p = next((x for x in home.pivots if str(x.get("name", "")).casefold() == wanted), None) if home else None
        if home is None or p is None or not p.get("id"):
            return None
        if slc.unplaced(p, name):
            hidden = _unselected(book, home.name, p["name"], name, tab)
            opts = p.setdefault("fields", {}).setdefault(name, {})
            if hidden and not opts.get("hidden"):
                opts["hidden"] = hidden[: pv.MAX_ITEMS_LIST]
        sort = "desc" if tab.get("sortOrder") == "descending" else "asc"
        return dw.validate({**o, **fields, "pivot": p["id"], "table": None, "field": name, "sort": sort})
    if tsc is not None:
        table, cols = book.tables[tsc.get("tableId") or ""]
        column = cols[tsc.get("column") or ""]
        sort = "desc" if tsc.get("sortOrder") == "descending" else "asc"
        return dw.validate({**o, **fields, "pivot": None, "table": table, "field": column, "sort": sort})
    return None  # OLAP u otra que REQUIEM no tiene


def _unselected(book: _Book, sheet: str, pivot: str, name: str, tab: ElementTree.Element) -> list[str]:
    """Los elementos sin elegir de la caché de la segmentación, como claves de REQUIEM (por su lugar en la caché de
    la tabla dinámica)."""
    part = book.parts.get(sheet, "")
    for kind, target in _rels(book.zf, part, book.names) if part in book.names else []:
        if not kind.endswith("/pivotTable") or target not in book.names:
            continue
        if (_xml(book.zf, target).get("name") or "").casefold() != pivot.casefold():
            continue
        cache_part = next(
            (t for k, t in _rels(book.zf, target, book.names) if k.endswith("/pivotCacheDefinition")), None
        )
        if cache_part is None or cache_part not in book.names:
            return []
        cf = next((f for f in _cache_fields(_xml(book.zf, cache_part)) if f.name.casefold() == name.casefold()), None)
        if cf is None or cf.part is not None:
            return []
        out = []
        for i in tab.iterfind(f"{{{X14}}}items/{{{X14}}}i"):
            x = int(i.get("x") or -1)
            if 0 <= x < len(cf.keys) and (i.get("s") or "0") in ("0", "false"):
                out.append(cf.keys[x])
        return list(dict.fromkeys(out))
    return []
