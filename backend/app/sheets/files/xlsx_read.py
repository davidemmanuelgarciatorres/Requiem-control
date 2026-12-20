"""Lectura de XLSX (y XLSM, sin sus macros) a `BookData`.

openpyxl lee el archivo sin ejecutar macros ni seguir vínculos externos. Antes se valida el paquete por su contenido
(OOXML real, sin cifrar, sin compresión desproporcionada). Se conservan valores, fórmulas, formatos, combinadas,
anchos y altos, filas y columnas ocultas, inmovilizado, color de pestaña, hojas ocultas, el filtro (`autofilter.py`),
la validación de datos (`validations.py`), el formato condicional (`condformats.py`), las tablas (`xlsx_tables.py`) y
las tablas dinámicas (`xlsx_pivots.py`); lo demás se cuenta en el informe para que la persona sepa qué no se importó.
"""

import io
import math
import re
import warnings
import zipfile
from datetime import date, datetime, time, timedelta
from typing import Any
from xml.etree import ElementTree

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell as XCell
from openpyxl.cell.cell import MergedCell
from openpyxl.styles.colors import COLOR_INDEX
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.utils.datetime import CALENDAR_MAC_1904
from openpyxl.workbook.workbook import Workbook as XWorkbook
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import ValidationError

from app.errors import ApiError
from app.sheets import cell_styles, links, page, values
from app.sheets import outline as ol
from app.sheets.calc import numfmt, xl
from app.sheets.calc.engine import parse_formula
from app.sheets.calc.functions import lookup
from app.sheets.calc.lexer import parse_ref
from app.sheets.calc.parser import calls_in
from app.sheets.files import (
    autofilter,
    cell_watches,
    condformats,
    validations,
    xlsx_cell_styles,
    xlsx_drawings,
    xlsx_pivots,
    xlsx_slicers,
    xlsx_tables,
)
from app.sheets.files.formulas import from_excel
from app.sheets.files.model import BookData, Key, NameData, Report, SheetData, ranges
from app.sheets.ops import MAX_SHEET_CELLS, MAX_SHEETS
from app.sheets.refs import MAX_COLS, MAX_ROWS, a1, col_index
from app.sheets.styles import FONTS, StylePatch, from_excel_rotation, validate_style
from app.sheets.theme import OFFICE_THEME, tint

MAX_ZIP_ENTRIES = 5000
MAX_COMPRESSION_RATIO = 200
DEFAULT_COL_PX = 100  # ancho de columna predeterminado de REQUIEM (frontend/src/features/spreadsheet/layout.ts)
MIN_PX, MAX_PX = 4, 2000
MAX_ROW_HEIGHTS = 20_000  # altos propios por hoja (viajan al navegador cada vez que se abre el libro)
# openpyxl descarta (y avisa) la extensión x14 de la validación de datos; `validations.py` la lee del XML.
warnings.filterwarnings("ignore", message="Data Validation extension is not supported", module="openpyxl")
_EXTERNAL = re.compile(r"\[\d+\]")  # [1]Hoja!A1: vínculo a otro libro (las referencias de tabla son Tabla[Col])
_HEX = re.compile(r"^[0-9A-Fa-f]{6}$")
_BORDERS = {
    "thin": "thin",
    "hair": "thin",
    "medium": "medium",
    "thick": "thick",
    "double": "double",
    "dotted": "dotted",
    "dashDotDot": "dotted",
    "mediumDashDotDot": "dotted",
    "dashed": "dashed",
    "mediumDashed": "dashed",
    "dashDot": "dashed",
    "mediumDashDot": "dashed",
    "slantDashDot": "dashed",
}
_H_ALIGN = {
    "left": "left",
    "center": "center",
    "centerContinuous": "center",
    "right": "right",
    "justify": "justify",
    "distributed": "justify",
    "fill": "left",
}
_V_ALIGN = {"top": "top", "center": "middle"}  # «bottom» es la predeterminada en Excel y en REQUIEM
# Tema de Office cuando el archivo no trae el suyo. Orden de los índices de tema de Excel: lt1, dk1, lt2, dk2,
# acentos 1–6, hipervínculo, hipervínculo visitado (Excel invierte claro/oscuro respecto del XML del tema).
_THEME_ORDER = (
    "lt1",
    "dk1",
    "lt2",
    "dk2",
    "accent1",
    "accent2",
    "accent3",
    "accent4",
    "accent5",
    "accent6",
    "hlink",
    "folHlink",
)
_DEFAULT_THEME = OFFICE_THEME
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def check_package(content: bytes, max_uncompressed: int) -> bool:
    """Valida el paquete OOXML. Devuelve True si trae macros (no se importan ni se ejecutan)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ApiError(422, "import.suspicious", "El archivo tiene una estructura sospechosa.")
            names = {i.filename for i in infos}
            if "xl/workbook.bin" in names:
                raise ApiError(422, "import.unsupported_format", "Los libros binarios (.xlsb) no se pueden importar.")
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise ApiError(422, "import.unsupported_format", "No es un libro de Excel válido.")
            if any(i.flag_bits & 0x1 for i in infos):
                raise ApiError(422, "import.encrypted", "El libro está protegido con contraseña.")
            uncompressed = sum(i.file_size for i in infos)
            compressed = max(1, sum(i.compress_size for i in infos))
            if uncompressed > max_uncompressed or uncompressed / compressed > MAX_COMPRESSION_RATIO:
                raise ApiError(422, "import.suspicious", "El archivo descomprimido es demasiado grande.")
            return any(n.lower().endswith("vbaproject.bin") for n in names)
    except zipfile.BadZipFile as e:
        raise ApiError(422, "import.corrupt", "El archivo está dañado o incompleto.") from e


def read_xlsx(content: bytes, *, max_uncompressed: int) -> BookData:
    macros = check_package(content, max_uncompressed)
    report = Report("xlsx")
    if macros:
        report.warn("macros")
    try:
        package = xlsx_pivots.without_pivots(content)  # las tablas dinámicas se leen en xlsx_pivots
        wb = load_workbook(io.BytesIO(package), data_only=False, keep_links=False, keep_vba=False)
    except Exception as e:  # openpyxl lanza distintos errores según el daño del archivo
        raise ApiError(422, "import.corrupt", "No se pudo leer el libro de Excel.") from e
    if not wb.worksheets:
        raise ApiError(422, "import.no_sheets", "El libro no tiene hojas con celdas.")
    if len(wb.worksheets) > MAX_SHEETS:
        raise ApiError(422, "import.too_many_sheets", "El libro tiene demasiadas hojas.", {"limit": MAX_SHEETS})
    reader = _Reader(wb, report, xlsx_cell_styles.read_names(content))
    sheets = [reader.sheet(ws) for ws in wb.worksheets]
    reader.workbook_warnings()
    validations.read_xlsx(content, sheets, report, date1904=wb.epoch == CALENDAR_MAC_1904)
    condformats.read_xlsx(content, sheets, report, reader.dxfs, reader.color)
    autofilter.read_advanced_xlsx(content, sheets, report)
    cell_watches.read_xlsx(content, sheets, report)
    images: dict[str, bytes] = {}
    xlsx_drawings.read_xlsx(content, sheets, report, images)
    xlsx_pivots.read_xlsx(content, sheets, report)
    slicer_caches = xlsx_slicers.read_xlsx(content, sheets, report)
    _attach_cached(content, sheets, reader.from_cache)
    names = [n for n in reader.names() if n.name.casefold() not in slicer_caches]  # los de las segmentaciones
    return BookData(sheets, report, names=names, images=images)


class _Reader:
    def __init__(self, wb: XWorkbook, report: Report, style_names: xlsx_cell_styles.StyleNames) -> None:
        self.style_names = style_names
        self.wb = wb
        self.report = report
        internals: Any = wb  # listas de fuentes y colores que openpyxl no expone en su interfaz pública
        base = internals._fonts[0] if internals._fonts else None
        self.base_name = base.name if base is not None else "Calibri"
        self.base_size = float(base.sz) if base is not None and base.sz else 11.0
        self.theme = _theme_colors(wb.loaded_theme)
        self.indexed = [c[-6:] for c in (internals._colors or COLOR_INDEX)]
        dxfs = getattr(internals, "_differential_styles", None)  # formatos diferenciales (colores del filtro)
        self.dxfs: list[Any] = list(getattr(dxfs, "styles", None) or [])
        self.styles: dict[tuple[int, ...], dict[str, Any] | None] = {}
        self.sheet_name = ""
        # Celdas de tablas de datos (análisis Y si…): se importan con el valor que guardó Excel.
        self.from_cache: dict[int, set[Key]] = {}

    # ---- hojas

    def sheet(self, ws: Worksheet) -> SheetData:
        self.sheet_name = name = ws.title
        out = SheetData(name=name, hidden=ws.sheet_state != "visible", color=self.color(ws.sheet_properties.tabColor))
        index = len(self.from_cache)
        self.from_cache[index] = set()
        max_r = max_c = 0
        comments = unsafe = 0
        for (row, col), cell in ws._cells.items():
            if isinstance(cell, MergedCell) or row > MAX_ROWS or col > MAX_COLS:
                continue
            key = (row - 1, col - 1)
            comments += cell.comment is not None
            style = self.style(cell)
            if (link := cell.hyperlink) is not None:
                if (lk := links.from_file(link.target, link.location, link.tooltip)) is not None:
                    style = {**(style or {}), "lk": lk}  # el vínculo de cada celda, encima del formato compartido
                else:
                    unsafe += 1  # un archivo de la computadora o un programa: queda el texto
            raw, value = self.content(cell, out, key, index)
            if raw is None and style is None and key not in self.from_cache[index]:
                continue
            out.cells[key] = (raw, value, style)
            if len(out.cells) > MAX_SHEET_CELLS:
                raise ApiError(
                    422,
                    "import.too_many_cells",
                    "Una hoja tiene demasiadas celdas.",
                    {"sheet": name, "limit": MAX_SHEET_CELLS},
                )
            max_r, max_c = max(max_r, key[0]), max(max_c, key[1])
        for rng in ws.merged_cells.ranges:
            box = [rng.min_row - 1, rng.min_col - 1, rng.max_row - 1, rng.max_col - 1]
            if rng.max_row > MAX_ROWS or rng.max_col > MAX_COLS or box[:2] == box[2:] or _overlaps(box, out.merges):
                continue  # combinadas imposibles (un archivo dañado o manipulado) se descartan
            out.merges.append(box)
            max_r, max_c = max(max_r, rng.max_row - 1), max(max_c, rng.max_col - 1)
        max_c = self.columns(ws, out, max_c)
        max_r = self.rows(ws, out, max_r)
        self.panes(ws, out)
        self.outline(ws, out)
        out.page_setup = self.page_setup(ws)
        autofilter.read_xlsx(ws, out, self.dxfs, self.color, self.report)
        xlsx_tables.read(ws, out, self.report, self.dxfs, self.color)
        out.row_count = min(MAX_ROWS, max(1000, max_r + 1, out.frozen_rows + 1))
        out.col_count = min(MAX_COLS, max(26, max_c + 1, out.frozen_cols + 1))
        self.sheet_warnings(ws, comments, unsafe)
        return out

    def page_setup(self, ws: Worksheet) -> dict[str, Any]:
        """Configuración de página de la hoja (Diseño de página) en el formato de `app.sheets.page`."""
        st: dict[str, Any] = {}
        ps = ws.page_setup
        if ps.orientation == "landscape":
            st["orientation"] = "landscape"
        if ps.paperSize:
            paper = page.PAPER_FROM_EXCEL.get(int(ps.paperSize))
            if paper:
                st["paper"] = paper
            else:
                self.report.warn("paper_size", self.sheet_name)
        props = ws.sheet_properties.pageSetUpPr
        if props is not None and props.fitToPage:
            st["fit"] = True
            st["fit_width"] = int(ps.fitToWidth) if ps.fitToWidth is not None else 1
            st["fit_height"] = int(ps.fitToHeight) if ps.fitToHeight is not None else 1
        elif ps.scale:
            st["scale"] = min(max(int(ps.scale), 10), 400)
        m = ws.page_margins
        st["margins"] = {k: float(getattr(m, k)) for k in ("top", "bottom", "left", "right", "header", "footer")}
        po = ws.print_options
        st |= {"gridlines": bool(po.gridLines), "headings": bool(po.headings)}
        st |= {"center_h": bool(po.horizontalCentered), "center_v": bool(po.verticalCentered)}
        area = _print_area(ws.print_area)
        if area is not None:
            st["print_area"] = area[0]
            if area[1]:
                self.report.warn("print_areas", self.sheet_name)  # varias áreas: se usa la primera
        rows, cols = _title_span(ws.print_title_rows, "row"), _title_span(ws.print_title_cols, "col")
        if rows:
            st["title_rows"] = rows
        if cols:
            st["title_cols"] = cols
        for key, hf in (("header", ws.oddHeader), ("footer", ws.oddFooter)):
            parts = {p: (getattr(hf, p).text or "")[:255] for p in ("left", "center", "right")}
            if any(parts.values()):
                st[key] = parts
        if ws.HeaderFooter.differentFirst or ws.HeaderFooter.differentOddEven:
            self.report.warn("header_variants", self.sheet_name)
        st["row_breaks"] = [int(b.id) for b in ws.row_breaks.brk if b.id]
        st["col_breaks"] = [int(b.id) for b in ws.col_breaks.brk if b.id]
        try:
            return page.dump(page.PageSetup.model_validate(st))
        except ValidationError:
            self.report.warn("print_settings", self.sheet_name)
            return {}

    def columns(self, ws: Worksheet, out: SheetData, max_c: int) -> int:
        fmt = ws.sheet_format
        if fmt.defaultColWidth:
            default_px = round(7 * fmt.defaultColWidth)
        else:  # ancho base en caracteres + relleno, redondeado a múltiplos de 8 píxeles como Excel
            default_px = math.ceil((7 * (fmt.baseColWidth or 8) + 5) / 8) * 8
        widths: dict[int, int] = {}
        hidden: list[int] = []
        for dim in ws.column_dimensions.values():
            if not dim.min:
                continue
            for c in range(dim.min - 1, min(dim.max or dim.min, MAX_COLS)):
                if dim.hidden:
                    hidden.append(c)
                if dim.width:
                    widths[c] = _px(7 * dim.width)
        used = max([max_c, *widths]) if widths else max_c
        for c in range(used + 1):
            px = widths.get(c, _px(default_px))
            if px != DEFAULT_COL_PX:
                out.col_widths[str(c)] = px
        out.hidden_cols = ranges(hidden)
        return max([used, *hidden]) if hidden else used

    def rows(self, ws: Worksheet, out: SheetData, max_r: int) -> int:
        default_pt = float(ws.sheet_format.defaultRowHeight or 15)
        hidden: list[int] = []
        for idx, dim in ws.row_dimensions.items():
            r = idx - 1
            if r >= MAX_ROWS:
                continue
            if dim.hidden:
                hidden.append(r)
            # openpyxl no conserva la marca «alto personalizado»: se guarda el alto si difiere del de la hoja.
            if dim.ht is not None and abs(float(dim.ht) - default_pt) > 0.01:
                if len(out.row_heights) >= MAX_ROW_HEIGHTS:
                    self.report.warn("row_heights", self.sheet_name)
                    continue
                out.row_heights[str(r)] = _px(float(dim.ht) * 4 / 3)
                max_r = max(max_r, r)
        out.hidden_rows = ranges(hidden)
        return max([max_r, *hidden]) if hidden else max_r

    def outline(self, ws: Worksheet, out: SheetData) -> None:
        """Datos → Agrupar: el nivel de cada fila y columna (`outlineLevel`), los resúmenes marcados `collapsed` (su
        grupo está contraído; lo oculto ya viene en las filas ocultas) y dónde van los resúmenes (`outlinePr`)."""
        rows: dict[int, int] = {}
        cols: dict[int, int] = {}
        row_marks: list[int] = []
        col_marks: list[int] = []
        for idx, dim in ws.row_dimensions.items():
            if idx - 1 < MAX_ROWS:
                if dim.outlineLevel:
                    rows[idx - 1] = int(dim.outlineLevel)
                if dim.collapsed:
                    row_marks.append(idx - 1)
        for col in ws.column_dimensions.values():
            if not col.min:
                continue
            for c in range(col.min - 1, min(col.max or col.min, MAX_COLS)):
                if col.outlineLevel:
                    cols[c] = int(col.outlineLevel)
                if col.collapsed:
                    col_marks.append(c)
        if not rows and not cols:
            return
        props = ws.sheet_properties.outlinePr
        state = ol.Outline(below=props is None or props.summaryBelow is not False)
        state.right = props is None or props.summaryRight is not False
        try:
            state.set("row", ol.from_levels(rows), [])
            state.set("col", ol.from_levels(cols), [])
        except ol.OutlineError:
            self.report.warn("groups", self.sheet_name)
            return
        state.set("row", state.rows, ol.closed_by_summary(state, "row", row_marks))
        state.set("col", state.cols, ol.closed_by_summary(state, "col", col_marks))
        out.outline = ol.dump(state)

    def panes(self, ws: Worksheet, out: SheetData) -> None:
        pane = ws.sheet_view.pane
        if pane is None or pane.state not in ("frozen", "frozenSplit") or not pane.topLeftCell:
            return
        try:
            row, col = coordinate_to_tuple(pane.topLeftCell)
        except (ValueError, TypeError):
            return
        rows = int(pane.ySplit or 0) or row - 1
        cols = int(pane.xSplit or 0) or col - 1
        if rows > 500 or cols > 100:
            self.report.warn("frozen_too_large", self.sheet_name)
        out.frozen_rows, out.frozen_cols = min(max(rows, 0), 500), min(max(cols, 0), 100)

    def sheet_warnings(self, ws: Worksheet, comments: int, unsafe_links: int) -> None:
        name, warn = ws.title, self.report.warn
        warn("comments", name, comments)
        warn("hyperlinks", name, unsafe_links)
        warn("protection", name, int(bool(ws.protection and ws.protection.sheet)))

    def workbook_warnings(self) -> None:
        wb, warn = self.wb, self.report.warn
        warn("external_links", n=len(getattr(wb, "_external_links", [])))
        warn("chartsheets", n=len(wb.chartsheets))  # los gráficos en una hoja propia (los de las hojas, sí)
        if wb.security is not None and wb.security.lockStructure:
            warn("protection")
        if wb.epoch == CALENDAR_MAC_1904:
            self.report.details["date1904"] = True

    def names(self) -> list[NameData]:
        """Nombres definidos del libro y de cada hoja. Los internos de Excel (_xlnm.Print_Area, _xlfn.…) no son
        nombres de la persona; los ocultos o con vínculos a otros libros se informan y no se importan."""
        out: list[NameData] = []

        def take(dn: Any, sheet: int | None) -> None:
            name, text = str(dn.name or ""), str(dn.attr_text or "")
            if name.lower().startswith("_xl"):
                return
            if dn.hidden or not text or _EXTERNAL.search(text):
                self.report.warn("defined_names", item=name[:40])
                return
            out.append(NameData(name, from_excel("=" + text), sheet, dn.comment))

        for dn in self.wb.defined_names.values():
            take(dn, None)
        for i, ws in enumerate(self.wb.worksheets):
            for dn in ws.defined_names.values():
                take(dn, i)
        return out

    # ---- contenido

    def content(self, cell: XCell, out: SheetData, key: Key, index: int) -> tuple[str | None, dict[str, Any] | None]:
        v = cell.value
        if isinstance(v, DataTableFormula):
            self.report.warn("data_tables", self.sheet_name, item=a1(*key))
            self.from_cache[index].add(key)
            return None, None
        if isinstance(v, ArrayFormula):
            self.report.warn("array_formulas", self.sheet_name, item=a1(*key))
            v = v.text
        if cell.data_type == "f" and isinstance(v, str):
            return self.formula(v, out, key), None
        value = _typed(v, error=cell.data_type == "e")
        return (input_for(value, self.number_format(cell)) if value is not None else None), value

    def formula(self, text: str, out: SheetData, key: Key) -> str:
        if _EXTERNAL.search(text):  # vínculo a otro libro ([1]Hoja!A1; las referencias a tablas son Tabla1[Monto])
            self.report.warn("external_links", self.sheet_name, item=a1(*key))
        raw = from_excel(text)
        node = parse_formula(raw, ".")
        if node is None:
            self.report.warn("formula_errors", self.sheet_name, item=a1(*key))
        else:
            for name in sorted(calls_in(node)):
                if lookup(name) is None:
                    self.report.warn("unknown_functions", self.sheet_name, item=name.upper())
        out.cached[key] = None  # se llena con el resultado que guardó Excel
        return raw

    # ---- formato

    def style(self, cell: XCell) -> dict[str, Any] | None:
        key = tuple(_style_array(cell))
        if key not in self.styles:
            self.styles[key] = self._style(cell)
        return self.styles[key]

    def _style(self, cell: XCell) -> dict[str, Any] | None:
        st: dict[str, Any] = {}
        f = cell.font
        if f.b:
            st["b"] = True
        if f.i:
            st["i"] = True
        xf = _style_array(cell).xfId
        if (named := self.style_names.known.get(xf)) is not None:
            st["cn"] = named  # Inicio → Estilos de celda
        elif xf in self.style_names.custom:
            self.report.warn("cell_styles", self.sheet_name, item=self.style_names.custom[xf][:40])
        if f.u in ("single", "singleAccounting"):
            st["u"] = "single"
        elif f.u in ("double", "doubleAccounting"):
            st["u"] = "double"
        if f.strike:
            st["s"] = True
        if f.vertAlign in ("superscript", "subscript"):
            st["ts"] = "super" if f.vertAlign == "superscript" else "sub"
        if f.name and f.name != self.base_name:
            if f.name in FONTS:
                st["ff"] = f.name
            else:
                self.report.warn("fonts", self.sheet_name, item=f.name)
        if f.sz and abs(float(f.sz) - self.base_size) > 0.01:
            st["fs"] = min(72, max(6, round(float(f.sz))))
        fill = cell.fill
        bg = None
        if getattr(fill, "tagname", "") == "gradientFill":
            self.report.warn("gradients", self.sheet_name)
        elif fill.fill_type == "solid":
            bg = self.color(fill.fgColor)
        elif fill.fill_type not in (None, "none"):  # tramas: se usa su color principal
            bg = self.color(fill.fgColor)
            self.report.warn("patterns", self.sheet_name)
        if bg:
            st["bg"] = bg
        fc = self.color(f.color)
        # La hoja de REQUIEM es oscura: el texto negro (el automático de Excel) solo se guarda sobre un relleno.
        if fc is not None and (fc != "#000000" or bg):
            st["fc"] = fc
        elif fc is None and bg:
            st["fc"] = "#000000"
        al = cell.alignment
        if (ha := _H_ALIGN.get(al.horizontal or "")) is not None:
            st["ha"] = ha
        if (va := _V_ALIGN.get(al.vertical or "")) is not None:
            st["va"] = va
        if al.wrap_text:
            st["wr"] = True
        if al.indent:
            st["ind"] = min(15, int(al.indent))
        st.update(from_excel_rotation(al.text_rotation))
        if al.shrink_to_fit:
            st["sh"] = True
        if nf := self.number_format(cell):
            st["nf"] = nf
        named_nf = cell_styles.BY_NAME[st["cn"]].look.get("nf") if "cn" in st else None
        if named_nf and cell.number_format == self.style_names.formats.get(xf):
            st["nf"] = named_nf  # el formato de su estilo, sin cambiar (LibreOffice lo reescribe con otras comillas)
        b = cell.border
        for side, key in ((b.top, "bt"), (b.bottom, "bb"), (b.left, "bl"), (b.right, "br")):
            if side is not None and side.style:
                st[key] = {"s": _BORDERS.get(side.style, "thin"), "c": self.color(side.color) or "#000000"}
        return _valid(st)

    def number_format(self, cell: XCell) -> str | None:
        fid = _style_array(cell).numFmtId
        if fid == 14:  # fecha corta regional de Excel: se muestra como en México
            return "dd/mm/yyyy"
        if fid == 22:
            return "dd/mm/yyyy hh:mm"
        code = cell.number_format
        if not code or code == "General":
            return None
        if len(code) > 64 or any(ord(ch) < 32 for ch in code):
            self.report.warn("number_formats", self.sheet_name, item=code[:40])
            return None
        return code

    def color(self, c: Any) -> str | None:
        if c is None:
            return None
        try:
            kind = c.type
            if kind == "rgb":
                hexv = c.rgb[-6:] if isinstance(c.rgb, str) else ""
            elif kind == "indexed":
                hexv = self.indexed[c.indexed] if 0 <= c.indexed < len(self.indexed) else ""
            elif kind == "theme":
                hexv = self.theme[c.theme] if 0 <= c.theme < len(self.theme) else ""
            else:  # automático
                return None
            if not _HEX.match(hexv):
                return None
            return "#" + tint(hexv, float(c.tint or 0)).upper()
        except (AttributeError, TypeError, ValueError, IndexError):
            return None


# ---- funciones auxiliares


def _overlaps(box: list[int], merges: list[list[int]]) -> bool:
    return any(box[0] <= m[2] and m[0] <= box[2] and box[1] <= m[3] and m[1] <= box[3] for m in merges)


def _style_array(cell: XCell) -> Any:
    """Índices de fuente, relleno, bordes, formato y alineación de la celda (openpyxl no los expone en su tipo)."""
    internals: Any = cell
    return internals._style


def _print_area(raw: Any) -> tuple[list[int], bool] | None:
    """`'Hoja'!$A$1:$D$20` (o varias, separadas por comas) → ([r0, c0, r1, c1], hay_más_de_una)."""
    if not raw:
        return None
    parts = raw if isinstance(raw, list | tuple) else str(raw).split(",")
    first = str(parts[0]).rpartition("!")[2].replace("$", "")
    try:
        ref = parse_ref(None, first)
    except ValueError:
        return None
    if None in (ref.r0, ref.c0, ref.r1, ref.c1):
        return None
    assert ref.r0 is not None and ref.c0 is not None and ref.r1 is not None and ref.c1 is not None
    return [ref.r0, ref.c0, ref.r1, ref.c1], len(parts) > 1


def _title_span(raw: Any, axis: str) -> list[int] | None:
    """Filas (`$1:$2`) o columnas (`$A:$B`) que se repiten en cada página."""
    if not raw:
        return None
    text = str(raw).rpartition("!")[2].replace("$", "")
    a, _, b = text.partition(":")
    b = b or a
    try:
        if axis == "row":
            return [int(a) - 1, int(b) - 1]
        return [col_index(a), col_index(b)]
    except ValueError:
        return None


def _px(px: float) -> int:
    return min(MAX_PX, max(MIN_PX, round(px)))


def _valid(st: dict[str, Any]) -> dict[str, Any] | None:
    try:
        return validate_style(st)
    except ValidationError:  # se descarta solo la propiedad que no es válida
        ok = {}
        for k, v in st.items():
            try:
                StylePatch.model_validate({k: v})
                ok[k] = v
            except ValidationError:
                continue
        return validate_style(ok)


def _theme_colors(xml: bytes | str | None) -> list[str]:
    if not xml:
        return list(_DEFAULT_THEME)
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 - expat ≥ 2.4 limita la expansión de entidades
    except ElementTree.ParseError:
        return list(_DEFAULT_THEME)
    scheme = root.find(f".//{_A}clrScheme")
    if scheme is None:
        return list(_DEFAULT_THEME)
    out = []
    for tag, fallback in zip(_THEME_ORDER, _DEFAULT_THEME, strict=True):
        el = scheme.find(f"{_A}{tag}")
        hexv = None
        if el is not None and len(el):
            child = el[0]
            hexv = child.get("val") if child.tag == f"{_A}srgbClr" else child.get("lastClr")
        out.append(hexv if hexv and _HEX.match(hexv) else fallback)
    return out


def _typed(v: Any, *, error: bool = False) -> dict[str, Any] | None:
    """Valor de openpyxl → valor tipado de REQUIEM (las fechas y horas pasan a número de serie de Excel)."""
    if v is None:
        return None
    if isinstance(v, bool):
        return {"t": "b", "v": v}
    if isinstance(v, int | float):
        return {"t": "n", "v": float(v)} if math.isfinite(v) else {"t": "e", "v": "#NUM!"}
    if isinstance(v, datetime):
        return {"t": "n", "v": xl.datetime_serial(v)}
    if isinstance(v, date):
        return {"t": "n", "v": xl.date_serial(v)}
    if isinstance(v, time):
        return {"t": "n", "v": (v.hour * 3600 + v.minute * 60 + v.second + v.microsecond / 1e6) / 86400}
    if isinstance(v, timedelta):
        return {"t": "n", "v": v.total_seconds() / 86400}
    text = str(v)
    if error or text in values.ERRORS:
        return {"t": "e", "v": text.upper()} if text.upper() in values.ERRORS else {"t": "s", "v": text}
    return {"t": "s", "v": text[: values.MAX_INPUT]}


def _is_date_format(code: str | None) -> bool:
    if not code or code == "General":
        return False
    return any(kind == "date" for kind, _ in numfmt.tokenize(numfmt.split_sections(code)[0]))


def input_for(value: dict[str, Any], nf: str | None, decimal: str = ".", dmy: bool = True) -> str | None:
    """Lo que se ve al editar la celda: una fecha se escribe como fecha (no como su número de serie), con el separador
    decimal y el orden de día y mes del libro."""
    if value["t"] == "n" and _is_date_format(nf):
        text = _date_text(float(value["v"]), dmy)
        if text is not None:
            parsed = values.parse_input(text, decimal=decimal, dmy=dmy)
            got = parsed.value
            if got is not None and got.get("t") == "n" and math.isclose(got["v"], value["v"], abs_tol=1e-9):
                return text
    return values.value_to_input(value, decimal=decimal, dmy=dmy)


def _date_text(serial: float, dmy: bool = True) -> str | None:
    try:
        if serial < 1:
            h, m, s = xl.time_parts(serial)
            return f"{h:02d}:{m:02d}:{s:02d}"
        y, mo, d = xl.serial_ymd(serial)
        text = f"{d:02d}/{mo:02d}/{y:04d}" if dmy else f"{mo:02d}/{d:02d}/{y:04d}"
        if serial - math.floor(serial) > 1e-9:
            h, m, s = xl.time_parts(serial)
            text += f" {h:02d}:{m:02d}" + (f":{s:02d}" if s else "")
        return text
    except xl.XlError:
        return None


def _attach_cached(content: bytes, sheets: list[SheetData], from_cache: dict[int, set[Key]]) -> None:
    """Segunda lectura (solo valores): el resultado que guardó Excel en cada fórmula, para compararlo."""
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True, keep_links=False)
    except Exception:  # sin la segunda lectura no se compara, pero el libro se importa igual
        return
    try:
        for index, (ws, sheet) in enumerate(zip(wb.worksheets, sheets, strict=False)):
            wanted = set(sheet.cached) | from_cache.get(index, set())
            if not wanted:
                continue
            max_r = max(r for r, _ in wanted) + 1
            max_c = max(c for _, c in wanted) + 1
            for r, row in enumerate(ws.iter_rows(min_row=1, max_row=max_r, min_col=1, max_col=max_c, values_only=True)):
                for c, v in enumerate(row):
                    key = (r, c)
                    if key not in wanted:
                        continue
                    typed = _typed(v)
                    if key in sheet.cached:
                        sheet.cached[key] = typed
                    elif typed is not None:  # celda de una tabla de datos: se importa su valor
                        _raw, _value, style = sheet.cells[key]
                        sheet.cells[key] = (input_for(typed, (style or {}).get("nf")), typed, style)
    finally:
        wb.close()
