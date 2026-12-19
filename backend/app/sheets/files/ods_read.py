"""Lectura de ODS (LibreOffice, OpenOffice, Google Sheets al descargar ODS) a `BookData`.

El contenido se lee en streaming (fila por fila, liberando lo ya leído): un ODS puede declarar millones de filas o
columnas repetidas vacías, que no se expanden. Se conservan valores, fechas, fórmulas (OpenFormula → REQUIEM),
formatos (fuente, colores, relleno, alineación, ajuste, bordes, formatos numéricos), combinadas, anchos y altos,
ocultas, inmovilizado (settings.xml), color de pestaña, hojas ocultas, el filtro automático (`odf_filter.py`), la
validación de datos (`odf_validations.py`) y el formato condicional (`odf_condformats.py`). Las macros nunca se
ejecutan.
"""

import bisect
import io
import itertools
import math
import re
import zipfile
from datetime import date, datetime
from typing import Any
from xml.etree import ElementTree

from app.errors import ApiError
from app.sheets import cell_styles, values
from app.sheets import outline as ol
from app.sheets.calc import xl
from app.sheets.calc.engine import parse_formula
from app.sheets.calc.functions import lookup
from app.sheets.calc.parser import calls_in
from app.sheets.files import odf_cell_styles, odf_condformats, odf_drawings, odf_filter, odf_links, odf_validations
from app.sheets.files.condformats import Neutral
from app.sheets.files.model import BookData, Key, NameData, Report, SheetData
from app.sheets.files.odf_formulas import from_odf
from app.sheets.files.odf_numfmt import Unsupported as UnsupportedFormat
from app.sheets.files.odf_numfmt import excel_code
from app.sheets.files.validations import Unsupported
from app.sheets.files.xlsx_read import MAX_ROW_HEIGHTS, _overlaps, _px, _valid, input_for
from app.sheets.ops import MAX_SHEET_CELLS, MAX_SHEETS
from app.sheets.refs import MAX_COLS, MAX_ROWS, a1
from app.sheets.styles import FONTS

MIMETYPES = {
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.spreadsheet-template",
}
MAX_ZIP_ENTRIES = 5000
MAX_COMPRESSION_RATIO = 200
DEFAULT_COL_PX = 100
LO_DEFAULT_COL_PX = 85  # 2.258 cm, ancho predeterminado de LibreOffice
MAX_STYLE_ONLY_SPAN = 100  # celdas solo con formato repetidas más que esto (áreas enteras con formato) se omiten
MAX_VALIDATION_MARKS = 20_000  # tramos de celdas con una misma regla de validación, por hoja (un archivo normal: pocos)
_NS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    "number": "urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0",
    "calcext": "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0",
    "tableooo": "http://openoffice.org/2009/table",
    "config": "urn:oasis:names:tc:opendocument:xmlns:config:1.0",
    "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
    "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
    "manifest": "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0",
    "xlink": "http://www.w3.org/1999/xlink",
}
_UNITS = {"cm": 96 / 2.54, "mm": 96 / 25.4, "in": 96.0, "pt": 96 / 72, "pc": 16.0, "px": 1.0}
_LENGTH = re.compile(r"^\s*([0-9.]+)\s*(cm|mm|in|pt|pc|px)\s*$")
_DURATION = re.compile(r"^-?P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?$")
_BORDER = re.compile(r"([0-9.]+)(pt|cm|mm|in|px)?\s+(\S+)\s+(#[0-9A-Fa-f]{6})")


def q(name: str) -> str:
    prefix, _, local = name.partition(":")
    return f"{{{_NS[prefix]}}}{local}"


def _angle(value: str | None) -> float | None:
    """Un ángulo de ODF («45», «45deg», «0.785rad», «50grad») en grados entre 0 y 360, en sentido antihorario."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(deg|rad|grad)?\s*", value or "")
    if not m:
        return None
    degrees = float(m.group(1)) * {"deg": 1.0, "rad": 180 / math.pi, "grad": 0.9}[m.group(2) or "deg"]
    return degrees % 360 or None


def _text_position(value: str | None) -> str | None:
    """«super 58%», «sub 58%» o un desplazamiento con signo («33% 58%», «-33% 58%»): superíndice o subíndice."""
    first = (value or "").split()[:1]
    if not first:
        return None
    if first[0] in ("super", "sub"):
        return first[0]
    try:
        shift = float(first[0].rstrip("%"))
    except ValueError:
        return None
    return "super" if shift > 0 else "sub" if shift < 0 else None


def _px_length(value: str | None) -> float | None:
    m = _LENGTH.match(value or "")
    return float(m.group(1)) * _UNITS[m.group(2)] if m else None


def check_package(content: bytes, max_uncompressed: int) -> bool:
    """Valida el paquete ODS. Devuelve True si trae macros (no se importan ni se ejecutan)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ApiError(422, "import.suspicious", "El archivo tiene una estructura sospechosa.")
            names = {i.filename for i in infos}
            if "mimetype" not in names or "content.xml" not in names:
                raise ApiError(422, "import.unsupported_format", "No es una hoja de cálculo ODS válida.")
            uncompressed = sum(i.file_size for i in infos)
            compressed = max(1, sum(i.compress_size for i in infos))
            if uncompressed > max_uncompressed or uncompressed / compressed > MAX_COMPRESSION_RATIO:
                raise ApiError(422, "import.suspicious", "El archivo descomprimido es demasiado grande.")
            if zf.read("mimetype").decode("ascii", "replace").strip() not in MIMETYPES:
                raise ApiError(422, "import.unsupported_format", "No es una hoja de cálculo ODS válida.")
            if "META-INF/manifest.xml" in names and b"encryption-data" in zf.read("META-INF/manifest.xml"):
                raise ApiError(422, "import.encrypted", "El archivo está protegido con contraseña.")
            return any(n.startswith(("Basic/", "Scripts/")) for n in names)
    except zipfile.BadZipFile as e:
        raise ApiError(422, "import.corrupt", "El archivo está dañado o incompleto.") from e


_NAMESPACE_PREFIX = re.compile(r"^(of|oooc|msoxl):", re.IGNORECASE)


def read_ods(content: bytes, *, max_uncompressed: int) -> BookData:
    macros = check_package(content, max_uncompressed)
    report = Report("ods")
    if macros:
        report.warn("macros")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            styles_xml = zf.read("styles.xml") if "styles.xml" in names else None
            settings_xml = zf.read("settings.xml") if "settings.xml" in names else None
            reader = _Reader(report)
            images: dict[str, bytes] = {}
            reader.pending = odf_drawings.Pending(zf, report, images)
            if styles_xml:
                reader.load_styles(ElementTree.fromstring(styles_xml))  # noqa: S314 - expat ≥ 2.4 (entidades limitadas)
            reader.frozen = _frozen_panes(settings_xml)
            with zf.open("content.xml") as stream:
                reader.read_content(stream)
            for i, sheet in enumerate(reader.sheets):
                odf_filter.settle(sheet)
                odf_validations.settle(sheet, reader.validation_defs, report)
                if not reader.saw_extension:  # sin la extensión de LibreOffice: las condiciones de ODF 1.2
                    sheet.cond_formats.extend(reader.map_rules.get(i, []))
    except ElementTree.ParseError as e:
        raise ApiError(422, "import.corrupt", "No se pudo leer la hoja de cálculo ODS.") from e
    if not reader.sheets:
        raise ApiError(422, "import.no_sheets", "El libro no tiene hojas con celdas.")
    return BookData(reader.sheets, report, names=reader.names, images=images)


def _frozen_panes(xml: bytes | None) -> dict[str, tuple[int, int]]:
    """Filas y columnas inmovilizadas por hoja (settings.xml de LibreOffice)."""
    if not xml:
        return {}
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 - expat ≥ 2.4 (entidades limitadas)
    except ElementTree.ParseError:
        return {}
    out: dict[str, tuple[int, int]] = {}
    for named in root.iter(q("config:config-item-map-named")):
        if named.get(q("config:name")) != "Tables":
            continue
        for entry in named.findall(q("config:config-item-map-entry")):
            items = {i.get(q("config:name")): (i.text or "") for i in entry.findall(q("config:config-item"))}
            rows = int(items.get("VerticalSplitPosition") or 0) if items.get("VerticalSplitMode") == "2" else 0
            cols = int(items.get("HorizontalSplitPosition") or 0) if items.get("HorizontalSplitMode") == "2" else 0
            out[entry.get(q("config:name")) or ""] = (rows, cols)
    return out


class _Reader:
    def __init__(self, report: Report) -> None:
        self.report = report
        self.sheets: list[SheetData] = []
        self.frozen: dict[str, tuple[int, int]] = {}
        self.styles: dict[str, ElementTree.Element] = {}  # estilos de celda, columna, fila y tabla por nombre
        self.number_styles: dict[str, ElementTree.Element] = {}
        self.fonts: dict[str, str] = {}
        self.default_props: dict[str, str] = {}
        self.cell_cache: dict[str | None, dict[str, Any] | None] = {}
        self.sheet: SheetData | None = None
        self.names: list[NameData] = []
        # Reglas de validación de datos por nombre (None: una que REQUIEM no puede leer).
        self.validation_defs: dict[str, dict[str, Any] | None] = {}
        # Formato condicional: el nombre de cada estilo por su nombre visible (LibreOffice nombra así los de las
        # reglas), el formato de cada estilo de las reglas, las condiciones de ODF 1.2 (`style:map`) de los estilos de
        # celda y las reglas que salen de ellas por hoja (solo se usan si el libro no trae la extensión de LibreOffice).
        self.display_names: dict[str, str] = {}
        self.common: set[str] = set()  # estilos con nombre (styles.xml)
        self.cond_cache: dict[str | None, dict[str, Any] | None] = {}
        self.style_maps: dict[str, list[tuple[str, str, str]]] = {}
        self.map_rules: dict[int, list[Neutral]] = {}
        self.saw_extension = False
        self.pending: odf_drawings.Pending | None = None  # imágenes de la hoja que se está leyendo

    # ---- estilos

    def _collect(self, container: ElementTree.Element) -> None:
        for el in container:
            tag = el.tag
            name = el.get(q("style:name"))
            if tag == q("style:style") and name:
                self.styles[name] = el
                if display := el.get(q("style:display-name")):
                    self.display_names[display] = name
                maps = [
                    (
                        m.get(q("style:condition")) or "",
                        m.get(q("style:apply-style-name")) or "",
                        m.get(q("style:base-cell-address")) or "",
                    )
                    for m in el.findall(q("style:map"))
                ]
                if maps and el.get(q("style:family")) == "table-cell":
                    self.style_maps[name] = maps
            elif tag.startswith(f"{{{_NS['number']}}}") and name:
                self.number_styles[name] = el
            elif tag == q("style:default-style") and el.get(q("style:family")) == "table-cell":
                self.default_props = self._props(el)
            elif tag == q("style:font-face") and name:
                family = (el.get(q("svg:font-family")) or name).strip("'\"")
                self.fonts[name] = family

    def load_styles(self, root: ElementTree.Element) -> None:
        for section in ("office:font-face-decls", "office:styles", "office:automatic-styles"):
            for container in root.iter(q(section)):
                self._collect(container)
                if section == "office:styles":
                    self.common.update(el.get(q("style:name")) or "" for el in container)
        default = self.styles.get("Default")
        if default is not None:
            self.default_props = {**self.default_props, **self._resolve("Default")}

    def _props(self, el: ElementTree.Element) -> dict[str, str]:
        out: dict[str, str] = {}
        for child in el:
            out.update({k: v for k, v in child.attrib.items()})
        if el.get(q("style:data-style-name")):
            out["data-style"] = el.get(q("style:data-style-name")) or ""
        return out

    def _resolve(self, name: str | None, depth: int = 0) -> dict[str, str]:
        el = self.styles.get(name or "")
        if el is None or depth > 10:
            return {}
        parent = el.get(q("style:parent-style-name"))
        own = self._props(el)
        out = {**(self._resolve(parent, depth + 1) if parent else {}), **own}
        if own.get(q("style:use-window-font-color")) == "true" and q("fo:color") not in own:
            out.pop(q("fo:color"), None)  # color automático: anula el del estilo del que hereda
        return out

    def cell_style(self, name: str | None) -> dict[str, Any] | None:
        if name not in self.cell_cache:
            self.cell_cache[name] = self._cell_style(name)
        return self.cell_cache[name]

    def _cell_style(self, name: str | None) -> dict[str, Any] | None:
        if not name:
            return None
        p = self._resolve(name)
        base = self.default_props
        st: dict[str, Any] = {}

        def changed(key: str) -> str | None:
            value = p.get(q(key))
            return value if value is not None and value != base.get(q(key)) else None

        weight = p.get(q("fo:font-weight"), "normal")
        if weight == "bold" or (weight.isdigit() and int(weight) >= 600):
            st["b"] = True
        if p.get(q("fo:font-style")) in ("italic", "oblique"):
            st["i"] = True
        underline = p.get(q("style:text-underline-style"), "none")
        if underline != "none":
            st["u"] = "double" if p.get(q("style:text-underline-type")) == "double" else "single"
        if p.get(q("style:text-line-through-style"), "none") != "none":
            st["s"] = True
        font = p.get(q("style:font-name"))
        family = self.fonts.get(font or "", font) if font else p.get(q("fo:font-family"))
        base_font = base.get(q("style:font-name"))
        base_family = self.fonts.get(base_font or "", base_font) if base_font else base.get(q("fo:font-family"))
        if family and family.strip("'\"") != (base_family or "").strip("'\""):
            family = family.strip("'\"")
            if family in FONTS:
                st["ff"] = family
            else:
                self.report.warn("fonts", self.sheet.name if self.sheet else None, item=family)
        if size := changed("fo:font-size"):
            pt = _px_length(size)
            if pt is not None:
                st["fs"] = min(72, max(6, round(pt * 72 / 96)))
        bg = p.get(q("fo:background-color"))
        if bg and re.match(r"^#[0-9A-Fa-f]{6}$", bg):
            st["bg"] = bg.upper()
        color = p.get(q("fo:color"))
        if color and re.match(r"^#[0-9A-Fa-f]{6}$", color):
            color = color.upper()
            if color != "#000000" or "bg" in st:
                st["fc"] = color
        elif "bg" in st:
            st["fc"] = "#000000"  # texto automático sobre un relleno: negro, como en LibreOffice
        if p.get(q("style:text-align-source"), "fix") == "fix" and (align := p.get(q("fo:text-align"))):
            ha = {
                "start": "left",
                "left": "left",
                "center": "center",
                "end": "right",
                "right": "right",
                "justify": "justify",
            }
            if align in ha and changed("fo:text-align"):
                st["ha"] = ha[align]
        va = p.get(q("style:vertical-align"))
        if va in ("top", "middle"):
            st["va"] = va
        if p.get(q("fo:wrap-option")) == "wrap":
            st["wr"] = True
        if (margin := _px_length(p.get(q("fo:margin-left")))) and margin >= 6:
            st["ind"] = min(15, max(1, round(margin / 12)))
        angle = _angle(p.get(q("style:rotation-angle")))
        if angle is not None and 90 < angle < 270:
            self.report.warn("rotation", self.sheet.name if self.sheet else None)
        elif angle is not None and (rot := round(angle if angle <= 90 else angle - 360)):
            st["rot"] = rot
        if p.get(q("style:direction")) == "ttb":
            st["vt"] = True
            st.pop("rot", None)
        if p.get(q("style:shrink-to-fit")) == "true":
            st["sh"] = True
        if ts := _text_position(p.get(q("style:text-position"))):
            st["ts"] = ts
        all_sides = p.get(q("fo:border"))
        for side, key in (("top", "bt"), ("bottom", "bb"), ("left", "bl"), ("right", "br")):
            border = _border(p.get(q(f"fo:border-{side}")) or all_sides)
            if border:
                st[key] = border
        if ds := p.get("data-style"):
            try:
                code = excel_code(ds, self.number_styles)
            except UnsupportedFormat:
                code = None
                self.report.warn("number_formats", self.sheet.name if self.sheet else None)
            if code and code != "General":
                if len(code) <= 64:
                    st["nf"] = code
                else:
                    self.report.warn("number_formats", self.sheet.name if self.sheet else None, item=code[:40])
        if named := self._cell_style_name(name):
            cn, own_format = named
            st["cn"] = cn
            # El ODS no tiene los espacios («_-») ni el relleno («*») de los formatos de contabilidad: si la celda usa
            # el formato de número de su estilo sin cambiarlo, vale el código de Excel del estilo.
            if (code := cell_styles.BY_NAME[cn].look.get("nf")) and ds and ds == own_format:
                st["nf"] = code
        return _valid(st)

    def _cell_style_name(self, name: str) -> tuple[str, str | None] | None:
        """El estilo de celda integrado del que hereda (el primer estilo con nombre de la cadena, si es uno de los
        «Excel Built-in …») y su formato de número; con otro estilo con nombre, la celda conserva su formato y se
        avisa."""
        el = self.styles.get(name)
        for _ in range(10):
            if el is None:
                return None
            style = el.get(q("style:name")) or ""
            if style in self.common:
                if style == "Default":
                    return None
                display = el.get(q("style:display-name")) or style
                if (cn := odf_cell_styles.builtin_of(display)) is None:
                    self.report.warn("cell_styles", self.sheet.name if self.sheet else None, item=display[:40])
                    return None
                return cn, el.get(q("style:data-style-name"))
            el = self.styles.get(el.get(q("style:parent-style-name")) or "")
        return None

    def cond_style(self, name: str | None) -> dict[str, Any] | None:
        """El formato que aplica una regla de formato condicional: lo que pone su estilo con nombre, sin lo que hereda
        de «Default» (como en LibreOffice, el estilo se suma al de la celda). Un «no» explícito (sin negrita, sin
        cursiva, sin tachado) también cuenta."""
        if name not in self.cond_cache:
            self.cond_cache[name] = self._cond_style(name)
        return self.cond_cache[name]

    def _cond_style(self, name: str | None) -> dict[str, Any] | None:
        chain: list[ElementTree.Element] = []
        el = self.styles.get(self.display_names.get(name or "", name or ""))
        while el is not None and len(chain) < 10 and el.get(q("style:name")) != "Default":
            chain.append(el)
            el = self.styles.get(el.get(q("style:parent-style-name")) or "")
        p: dict[str, str] = {}
        for item in reversed(chain):
            p.update(self._props(item))
        st: dict[str, Any] = {}
        if (weight := p.get(q("fo:font-weight"))) is not None:
            st["b"] = weight == "bold" or (weight.isdigit() and int(weight) >= 600)
        if (posture := p.get(q("fo:font-style"))) is not None:
            st["i"] = posture in ("italic", "oblique")
        if p.get(q("style:text-underline-style"), "none") != "none":
            st["u"] = "double" if p.get(q("style:text-underline-type")) == "double" else "single"
        if (strike := p.get(q("style:text-line-through-style"))) is not None:
            st["s"] = strike != "none"
        for key, attr in (("fc", "fo:color"), ("bg", "fo:background-color")):
            value = p.get(q(attr))
            if value and re.match(r"^#[0-9A-Fa-f]{6}$", value):
                st[key] = value.upper()
        all_sides = p.get(q("fo:border"))
        for side, key in (("top", "bt"), ("bottom", "bb"), ("left", "bl"), ("right", "br")):
            if border := _border(p.get(q(f"fo:border-{side}")) or all_sides):
                st[key] = border
        if ds := p.get("data-style"):
            try:
                code = excel_code(ds, self.number_styles)
            except UnsupportedFormat:
                code = None
                self.report.warn("number_formats", self.sheet.name if self.sheet else None)
            if code and code != "General" and len(code) <= 64:
                st["nf"] = code
        return st or None

    # ---- contenido

    def read_content(self, stream: Any) -> None:
        cols: list[tuple[int, int, str | None]] = []  # (desde, hasta, estilo de celda predeterminado)
        col_starts: list[int] = []
        state: dict[str, Any] = {}
        for event, el in ElementTree.iterparse(stream, events=("start", "end")):  # noqa: S314 - expat ≥ 2.4
            tag = el.tag
            if event == "start":
                if tag == q("table:table"):
                    if len(self.sheets) >= MAX_SHEETS:
                        raise ApiError(
                            422, "import.too_many_sheets", "El libro tiene demasiadas hojas.", {"limit": MAX_SHEETS}
                        )
                    self._start_sheet(el, state)
                    cols, col_starts = [], []
                elif tag in (q("table:table-row-group"), q("table:table-column-group")) and self.sheet is not None:
                    axis = "row" if tag == q("table:table-row-group") else "col"
                    closed = el.get(q("table:display")) == "false"
                    state["open_groups"].append((axis, state["r" if axis == "row" else "col"], closed))
                continue
            if tag in (q("office:automatic-styles"), q("office:font-face-decls")):
                self._collect(el)
                self.cell_cache.clear()
                self.cond_cache.clear()
                el.clear()
            elif tag == q("table:table-column") and self.sheet is not None:
                self._column(el, state, cols, col_starts)
                el.clear()
            elif tag == q("table:table-row") and self.sheet is not None:
                self._row(el, state, cols, col_starts)
                el.clear()
            elif tag == q("table:table") and self.sheet is not None:
                self._finish_sheet(state)
                el.clear()
            elif tag == q("table:shapes") and self.sheet is not None:
                if self.pending is not None:
                    self.pending.shapes(el, self.sheet.name)
                el.clear()
            elif tag == q("table:named-expressions"):
                scope = len(self.sheets) if self.sheet is not None else None  # dentro de una hoja: solo de esa hoja
                for named in el:
                    self._named(named, scope)
                el.clear()
            elif tag == q("table:content-validations"):
                for item in el:
                    if item.tag == q("table:content-validation"):
                        self._content_validation(item)
                el.clear()
            elif tag == q("table:data-pilot-tables"):
                self.report.warn("pivots_ods", n=len(list(el)))  # sus valores quedan como celdas normales
                el.clear()
            elif tag == q("table:database-ranges"):
                odf_filter.read_ranges(el, self.sheets, self.report)
                el.clear()
            elif tag == q("calcext:conditional-formats") and self.sheet is not None:
                self.saw_extension = True
                self.sheet.cond_formats.extend(odf_condformats.read(el, self.sheet.name, self.cond_style, self.report))
                el.clear()
            elif tag in (q("table:table-row-group"), q("table:table-column-group")) and state.get("open_groups"):
                axis, start, closed = state["open_groups"].pop()
                end = state["r" if axis == "row" else "col"] - 1
                depth = 1 + sum(1 for g in state["open_groups"] if g[0] == axis)
                if end >= start:
                    state["groups"].append((axis, start, end, depth, closed))

    def _named(self, el: ElementTree.Element, scope: int | None) -> None:
        """`table:named-range` (un rango) o `table:named-expression` (una fórmula) → nombre definido."""
        name = el.get(q("table:name")) or ""
        if el.tag == q("table:named-range"):
            formula, external = from_odf(f"of:=[{el.get(q('table:cell-range-address')) or ''}]")
        elif el.tag == q("table:named-expression"):
            # LibreOffice la guarda sin «of:=» (`SUM(Ventas)*2`); otros programas, con prefijo y con «=».
            expr = el.get(q("table:expression")) or ""
            ns = _NAMESPACE_PREFIX.match(expr)
            prefix, body = (expr[: ns.end()], expr[ns.end() :]) if ns else ("of:", expr)
            formula, external = from_odf(prefix + (body if body.startswith("=") else "=" + body))
        else:
            return
        if formula is None or external:
            self.report.warn("defined_names", item=name[:40])
            return
        self.names.append(NameData(name, formula, scope))

    def _content_validation(self, el: ElementTree.Element) -> None:
        """Una regla de validación de datos (`table:content-validation`) en la forma neutra, sin sus celdas."""
        name = el.get(q("table:name")) or ""
        try:
            rule = odf_validations.read_condition(el.get(q("table:condition")))
            base = odf_validations.base_cell(el.get(q("table:base-cell-address")))
        except (Unsupported, ValueError):
            self.validation_defs[name] = None
            return
        help_el, error_el = el.find(q("table:help-message")), el.find(q("table:error-message"))

        def message(part: ElementTree.Element | None) -> tuple[bool, str | None, str | None]:
            if part is None:
                return False, None, None  # como LibreOffice: sin el elemento, el mensaje no se muestra
            text = "\n".join(_paragraph_text(p) for p in part.iter(q("text:p")))
            return part.get(q("table:display")) == "true", part.get(q("table:title")), text or None

        show_input, input_title, input_message = message(help_el)
        show_error, error_title, error_message = message(error_el)
        style = error_el.get(q("table:message-type")) if error_el is not None else None
        self.validation_defs[name] = {
            **rule,
            "allow_blank": el.get(q("table:allow-empty-cell"), "true") == "true",
            "dropdown": el.get(q("table:display-list"), "unsorted") not in ("no", "none"),
            "show_input": show_input,
            "input_title": input_title,
            "input_message": input_message,
            "show_error": show_error,
            "error_style": style if style in ("warning", "information") else "stop",
            "error_title": error_title,
            "error_message": error_message,
            "base": base,
        }

    def _mark(self, state: dict[str, Any], name: str, r0: int, c0: int, r1: int, c1: int) -> None:
        """Celdas con la regla `name`. Las de una columna (o tramo de columnas) en filas seguidas se juntan."""
        sheet = self.sheet
        assert sheet is not None
        key = (name, c0, c1)
        last = state["vlast"].get(key)
        if last is not None and last[2] + 1 == r0:
            last[2] = r1
            return
        marks = sheet.validation_marks.setdefault(name, [])
        if len(marks) >= MAX_VALIDATION_MARKS:
            state["vtoo_many"] = True
            return
        box = [r0, c0, r1, c1]
        marks.append(box)
        state["vlast"][key] = box

    def _map_mark(self, state: dict[str, Any], name: str, r0: int, c0: int, r1: int, c1: int) -> None:
        """Celdas con el estilo `name`, que trae condiciones de ODF 1.2 (se juntan como las de `_mark`)."""
        key = (name, c0, c1)
        last = state["mlast"].get(key)
        if last is not None and last[2] + 1 == r0:
            last[2] = r1
            return
        marks = state["maps"].setdefault(name, [])
        if len(marks) >= MAX_VALIDATION_MARKS:
            state["mtoo_many"] = True
            return
        box = [r0, c0, r1, c1]
        marks.append(box)
        state["mlast"][key] = box

    def _map_rules(self, state: dict[str, Any]) -> list[Neutral]:
        """Las reglas de las condiciones de ODF 1.2 de la hoja: las celdas con las mismas condiciones (aunque su
        estilo sea otro) forman una regla por condición, en el orden de las condiciones."""
        sheet = self.sheet
        assert sheet is not None
        groups: dict[tuple[tuple[str, str, str], ...], list[list[int]]] = {}
        for name, boxes in state["maps"].items():
            groups.setdefault(tuple(self.style_maps[name]), []).extend(boxes)
        out: list[Neutral] = []
        for maps, boxes in groups.items():
            for text, style, base in maps:
                try:
                    item = odf_condformats.map_condition(text)
                    item["base"] = odf_validations.base_cell(base)
                except (Unsupported, ValueError):
                    self.report.warn("conditional_formats", sheet.name)
                    continue
                item["style"] = self.cond_style(style)
                item.update(ranges=[list(b) for b in boxes], priority=len(out))
                out.append(item)
        if state.get("mtoo_many"):
            self.report.warn("conditional_formats", sheet.name)
        return out

    def _start_sheet(self, el: ElementTree.Element, state: dict[str, Any]) -> None:
        name = el.get(q("table:name")) or f"Hoja {len(self.sheets) + 1}"
        props = self._resolve(el.get(q("table:style-name")))
        color = props.get(q("tableooo:tab-color"))
        self.sheet = SheetData(
            name=name,
            hidden=props.get(q("table:display")) == "false",
            color=color.upper() if color and re.match(r"^#[0-9A-Fa-f]{6}$", color) else None,
        )
        if el.get(q("table:protected")) == "true":
            self.report.warn("protection", name)
        if el.get(q("table:print-ranges")):
            self.report.warn("print_settings", name)
        state.clear()
        state.update(
            r=0,
            max_r=0,
            max_c=0,
            widths={},
            hidden_cols=[],
            hidden_rows=[],
            filter_rows=[],
            col=0,
            vlast={},
            maps={},
            mlast={},
            open_groups=[],
            groups=[],
        )

    def _column(self, el: ElementTree.Element, state: dict[str, Any], cols: list[Any], starts: list[int]) -> None:
        repeat = int(el.get(q("table:number-columns-repeated")) or 1)
        start = state["col"]
        end = min(start + repeat, MAX_COLS)
        state["col"] = start + repeat
        if start >= MAX_COLS:
            return
        default_style = el.get(q("table:default-cell-style-name"))
        cols.append((start, end - 1, default_style if default_style != "Default" else None))
        starts.append(start)
        width = _px_length(self._resolve(el.get(q("table:style-name"))).get(q("style:column-width")))
        px = _px(width) if width else LO_DEFAULT_COL_PX
        if repeat <= MAX_STYLE_ONLY_SPAN:  # las corridas enormes son «el resto de la hoja»: solo se usan las usadas
            for c in range(start, end):
                state["widths"][c] = px
        else:
            state["tail_px"] = px
        if el.get(q("table:visibility")) in ("collapse", "filter"):
            state["hidden_cols"].append([start, end - 1])

    def _column_style(self, c: int, cols: list[Any], starts: list[int]) -> str | None:
        i = bisect.bisect_right(starts, c) - 1
        if i >= 0 and cols[i][0] <= c <= cols[i][1]:
            style: str | None = cols[i][2]
            return style
        return None

    def _row(self, el: ElementTree.Element, state: dict[str, Any], cols: list[Any], starts: list[int]) -> None:
        sheet = self.sheet
        assert sheet is not None
        repeat = int(el.get(q("table:number-rows-repeated")) or 1)
        r0 = state["r"]
        state["r"] = r0 + repeat
        if r0 >= MAX_ROWS:
            return
        repeat = min(repeat, MAX_ROWS - r0)
        visibility = el.get(q("table:visibility"))
        if visibility == "filter":  # oculta por el filtro (LibreOffice lo distingue de las ocultas a mano)
            state["filter_rows"].append([r0, r0 + repeat - 1])
        elif visibility == "collapse":
            state["hidden_rows"].append([r0, r0 + repeat - 1])
        props = self._resolve(el.get(q("table:style-name")))
        if props.get(q("style:use-optimal-row-height")) == "false" and repeat <= MAX_STYLE_ONLY_SPAN:
            height = _px_length(props.get(q("style:row-height")))
            if height:
                for r in range(r0, r0 + repeat):
                    if len(sheet.row_heights) >= MAX_ROW_HEIGHTS:
                        self.report.warn("row_heights", sheet.name)
                        break
                    sheet.row_heights[str(r)] = _px(height)
        c = 0
        for cell in el:
            crep = int(cell.get(q("table:number-columns-repeated")) or 1)
            if self.pending is not None and c < MAX_COLS and len(cell):
                self.pending.in_cell(cell, sheet.name, r0, c)  # imágenes ancladas a la celda
            if c < MAX_COLS and (vname := cell.get(q("table:content-validation-name"))):
                self._mark(state, vname, r0, c, r0 + repeat - 1, min(c + crep, MAX_COLS) - 1)
            if c < MAX_COLS and self.style_maps:
                sname = cell.get(q("table:style-name")) or self._column_style(c, cols, starts)
                if sname in self.style_maps:
                    self._map_mark(state, sname, r0, c, r0 + repeat - 1, min(c + crep, MAX_COLS) - 1)
            if cell.tag != q("table:table-cell") or c >= MAX_COLS:
                c += crep
                continue
            span_c = int(cell.get(q("table:number-columns-spanned")) or 1)
            span_r = int(cell.get(q("table:number-rows-spanned")) or 1)
            got = self._cell(cell, cols, starts, c, (r0, c))
            if got is None and (span_c > 1 or span_r > 1):
                got = (None, None, None, None, False)  # combinada vacía: no tiene contenido, pero sí su área
            if got is None:
                c += crep
                continue
            raw, value, style, cached, is_formula = got
            if raw is None and value is None and (crep > MAX_STYLE_ONLY_SPAN or repeat > MAX_STYLE_ONLY_SPAN):
                c += crep  # un área enorme solo con formato (filas o columnas enteras): no se copia celda por celda
                continue
            for rr in range(r0, r0 + repeat):
                for cc in range(c, min(c + crep, MAX_COLS)):
                    key = (rr, cc)
                    if raw is not None or value is not None or style is not None:
                        sheet.cells[key] = (raw, value, style)
                    if is_formula:
                        sheet.cached[key] = cached
                    if span_c > 1 or span_r > 1:
                        box = [rr, cc, min(rr + span_r - 1, MAX_ROWS - 1), min(cc + span_c - 1, MAX_COLS - 1)]
                        if not _overlaps(box, sheet.merges):
                            sheet.merges.append(box)
                            state["max_r"] = max(state["max_r"], box[2])
                            state["max_c"] = max(state["max_c"], box[3])
                    if len(sheet.cells) > MAX_SHEET_CELLS:
                        raise ApiError(
                            422,
                            "import.too_many_cells",
                            "Una hoja tiene demasiadas celdas.",
                            {"sheet": sheet.name, "limit": MAX_SHEET_CELLS},
                        )
            state["max_r"] = max(state["max_r"], r0 + repeat - 1)
            state["max_c"] = max(state["max_c"], min(c + crep, MAX_COLS) - 1)
            c += crep

    def _cell(
        self, cell: ElementTree.Element, cols: list[Any], starts: list[int], c: int, key: Key
    ) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None, bool] | None:
        sheet = self.sheet
        assert sheet is not None
        style = self.cell_style(cell.get(q("table:style-name")) or self._column_style(c, cols, starts))
        if cell.find(q("office:annotation")) is not None:
            self.report.warn("comments", sheet.name)
        if (anchor := cell.find(f".//{q('text:a')}")) is not None:
            lk = odf_links.read(anchor.get(q("xlink:href")), anchor.get(q("office:title")))
            if lk is None:
                self.report.warn("hyperlinks", sheet.name)  # un archivo de la computadora o un programa: queda el texto
            else:
                style = {**(style or {}), "lk": lk}
        typed = _typed(cell)
        formula = cell.get(q("table:formula"))
        if formula:
            raw, external = from_odf(formula)
            if raw is not None:
                if external:
                    self.report.warn("external_links", sheet.name, item=a1(*key))
                node = parse_formula(raw, ".")
                if node is None:
                    self.report.warn("formula_errors", sheet.name, item=a1(*key))
                else:
                    for name in sorted(calls_in(node)):
                        if lookup(name) is None:
                            self.report.warn("unknown_functions", sheet.name, item=name.upper())
                return raw, None, style, typed, True
        if typed is None:
            return (None, None, style, None, False) if style else None
        return input_for(typed, (style or {}).get("nf")), typed, style, None, False

    def _outline(self, sheet: SheetData, found: list[tuple[str, int, int, int, bool]]) -> None:
        """Datos → Agrupar: cada `table:table-row-group` (o de columnas) es un grupo; los anidados, un nivel más. Uno
        con `table:display="false"` está contraído (sus filas ya vienen ocultas)."""
        state = ol.Outline()
        try:
            for axis in ("row", "col"):
                top = MAX_ROWS if axis == "row" else MAX_COLS
                mine = [(a, min(b, top - 1), n, c) for x, a, b, n, c in found if x == axis and a < top]
                # nivel de cada tramo: cuántos grupos lo contienen (en el archivo van anidados)
                points = sorted({p for a, b, _, _ in mine for p in (a, b + 1)})
                spans = []
                for a, b in itertools.pairwise(points):
                    n = sum(1 for s, e, _, _ in mine if s <= a and b - 1 <= e)
                    if n > ol.MAX_LEVEL:
                        raise ol.OutlineError("sheet.outline_depth", "El esquema tiene más de 7 niveles.")
                    if n:
                        spans.append((a, b - 1, n))
                state.set(axis, spans, [(a, n) for a, _, n, c in mine if c])
        except ol.OutlineError:
            self.report.warn("groups", sheet.name)
            return
        sheet.outline = ol.dump(state)

    def _finish_sheet(self, state: dict[str, Any]) -> None:
        sheet = self.sheet
        assert sheet is not None
        max_r, max_c = state["max_r"], state["max_c"]
        tail = state.get("tail_px", LO_DEFAULT_COL_PX)
        for c in range(max_c + 1):
            px = state["widths"].get(c, tail)
            if px != DEFAULT_COL_PX:
                sheet.col_widths[str(c)] = px
        for c, px in state["widths"].items():
            if c > max_c and px not in (LO_DEFAULT_COL_PX, DEFAULT_COL_PX):
                sheet.col_widths[str(c)] = px  # columnas con ancho propio aunque estén vacías
        if state.get("vtoo_many"):
            self.report.warn("validations", sheet.name)  # demasiado repartida: el resto de sus celdas no se trae
        sheet.hidden_cols = _merge_ranges(state["hidden_cols"], MAX_COLS)
        sheet.hidden_rows = _merge_ranges(state["hidden_rows"], MAX_ROWS)
        sheet.filter_rows = _merge_ranges(state["filter_rows"], MAX_ROWS)
        rows, cols = self.frozen.get(sheet.name, (0, 0))
        if rows > 500 or cols > 100:
            self.report.warn("frozen_too_large", sheet.name)
        sheet.frozen_rows, sheet.frozen_cols = min(max(rows, 0), 500), min(max(cols, 0), 100)
        hidden_end = max([0] + [b for _, b in [*sheet.hidden_rows, *sheet.filter_rows] if b < 1_000_000])
        sheet.row_count = min(MAX_ROWS, max(1000, max_r + 1, sheet.frozen_rows + 1, min(hidden_end + 1, MAX_ROWS)))
        sheet.col_count = min(MAX_COLS, max(26, max_c + 1, sheet.frozen_cols + 1))
        if state["groups"]:
            self._outline(sheet, state["groups"])
        if self.pending is not None:
            self.pending.settle(sheet)
        if state["maps"]:
            self.map_rules[len(self.sheets)] = self._map_rules(state)
        self.sheets.append(sheet)
        self.sheet = None


# ---- valores


def _paragraph_text(p: ElementTree.Element) -> str:
    out = [p.text or ""]
    for child in p:
        tag = child.tag
        if tag == q("text:s"):
            out.append(" " * int(child.get(q("text:c")) or 1))
        elif tag == q("text:tab"):
            out.append("\t")
        elif tag == q("text:line-break"):
            out.append("\n")
        elif tag in (q("office:annotation"), q("office:annotation-end")):
            pass
        else:  # text:span, text:a…: su texto
            out.append(_paragraph_text(child))
        out.append(child.tail or "")
    return "".join(out)


def cell_text(cell: ElementTree.Element) -> str | None:
    paragraphs = [_paragraph_text(p) for p in cell.findall(q("text:p"))]
    return "\n".join(paragraphs) if paragraphs else None


def _serial_from_date(text: str) -> float | None:
    try:
        if "T" in text:
            return xl.datetime_serial(datetime.fromisoformat(text[:26]))
        return xl.date_serial(date.fromisoformat(text[:10]))
    except ValueError:
        return None


def _duration(text: str) -> float | None:
    m = _DURATION.match(text.strip())
    if not m:
        return None
    days, hours, minutes, seconds = (float(x) if x else 0.0 for x in m.groups())
    total = days + (hours * 3600 + minutes * 60 + seconds) / 86400
    return -total if text.strip().startswith("-") else total


def _typed(cell: ElementTree.Element) -> dict[str, Any] | None:
    """Valor tipado de la celda (o el resultado guardado de una fórmula)."""
    kind = cell.get(q("calcext:value-type")) or cell.get(q("office:value-type"))
    if kind == "error":
        code = (cell_text(cell) or "").strip().upper()
        return {"t": "e", "v": code} if code in values.ERRORS else None
    kind = cell.get(q("office:value-type")) or kind
    if kind in ("float", "percentage", "currency"):
        try:
            n = float(cell.get(q("office:value")) or "")
        except ValueError:
            return None
        return {"t": "n", "v": n} if math.isfinite(n) else {"t": "e", "v": "#NUM!"}
    if kind == "date":
        serial = _serial_from_date(cell.get(q("office:date-value")) or "")
        return {"t": "n", "v": serial} if serial is not None else None
    if kind == "time":
        frac = _duration(cell.get(q("office:time-value")) or "")
        return {"t": "n", "v": frac} if frac is not None else None
    if kind == "boolean":
        return {"t": "b", "v": (cell.get(q("office:boolean-value")) or "").lower() == "true"}
    text = cell.get(q("office:string-value"))
    if text is None:
        text = cell_text(cell)
    if text is None or (kind is None and text == ""):
        return None
    return {"t": "s", "v": text[: values.MAX_INPUT]}


def _border(value: str | None) -> dict[str, str] | None:
    if not value or value == "none":
        return None
    m = _BORDER.search(value)
    if not m:
        return None
    width = (_px_length(m.group(1) + (m.group(2) or "pt")) or 1) * 72 / 96
    kind = m.group(3)
    if kind.startswith("double") or kind in ("thick-thin", "thin-thick"):  # LibreOffice: double, double-thin…
        style = "double"
    elif kind in ("dashed", "fine-dashed", "dash-dot", "dash-dot-dot"):
        style = "dashed"
    elif kind == "dotted":
        style = "dotted"
    else:
        # LibreOffice (y el ODS de REQUIEM): delgada 0.74 pt, mediana 1.76 pt y gruesa 2.49 pt.
        style = "thin" if width < 1.5 else "medium" if width < 2.1 else "thick"
    return {"s": style, "c": m.group(4).upper()}


def _merge_ranges(items: list[list[int]], limit: int) -> list[list[int]]:
    out: list[list[int]] = []
    for a, b in sorted([max(0, a), min(b, limit - 1)] for a, b in items):
        if out and a <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out
