"""Libros de Excel 97-2003 (`.xls`, formato binario BIFF) con xlrd (licencia BSD, sin dependencias).

xlrd lee valores, formatos numéricos, fuentes, rellenos, bordes, alineación, combinadas, anchos, altos, ocultas,
inmovilizado, hojas ocultas y nombres; **no lee las fórmulas** (solo su último resultado), así que el informe lo dice
siempre: para conservarlas hay que guardar el libro como .xlsx en Excel. Las macros nunca se leen.
"""

import math
from typing import Any

import xlrd
from xlrd.biffh import XLRDError

from app.errors import ApiError
from app.sheets import links
from app.sheets import outline as ol
from app.sheets.files.model import BookData, NameData, Report, SheetData, ranges
from app.sheets.files.xlsx_read import MAX_ROW_HEIGHTS, _overlaps, _px, _valid, input_for
from app.sheets.ops import MAX_SHEET_CELLS, MAX_SHEETS
from app.sheets.refs import MAX_COLS, MAX_ROWS, col_letters
from app.sheets.styles import FONTS, from_excel_rotation

DEFAULT_COL_PX = 100
DEFAULT_ROW_PX = 24
_HALIGN = {1: "left", 2: "center", 3: "right", 5: "justify", 6: "center", 7: "justify"}
_VALIGN = {0: "top", 1: "middle", 2: "bottom"}
_BORDER = {1: "thin", 2: "medium", 3: "dashed", 4: "dotted", 5: "thick", 6: "double", 7: "thin", 8: "dashed"}
_BORDER |= {9: "dashed", 10: "dashed", 11: "dotted", 12: "dotted", 13: "dashed"}
_ERRORS = {0x00: "#NULL!", 0x07: "#DIV/0!", 0x0F: "#VALUE!", 0x17: "#REF!", 0x1D: "#NAME?", 0x24: "#NUM!", 0x2A: "#N/A"}


def read_xls(content: bytes) -> BookData:
    try:
        book = xlrd.open_workbook(file_contents=content, formatting_info=True, on_demand=True, ragged_rows=True)
    except XLRDError as e:
        if "encrypt" in str(e).lower() or "password" in str(e).lower():
            raise ApiError(422, "import.encrypted", "El libro está protegido con contraseña.") from e
        raise ApiError(422, "import.corrupt", "No se pudo leer el libro .xls.") from e
    except Exception as e:
        raise ApiError(422, "import.corrupt", "No se pudo leer el libro .xls.") from e
    try:
        if book.nsheets == 0:
            raise ApiError(422, "import.no_sheets", "El libro no tiene hojas con celdas.")
        if book.nsheets > MAX_SHEETS:
            raise ApiError(422, "import.too_many_sheets", "El libro tiene demasiadas hojas.", {"limit": MAX_SHEETS})
        report = Report("xls")
        report.warn("xls_values")  # xlrd no lee fórmulas: siempre se avisa
        if book.datemode == 1:
            report.details["date1904"] = True
        reader = _Reader(book, report)
        sheets = [reader.sheet(book.sheet_by_index(i)) for i in range(book.nsheets)]
        names = reader.names()
    except ApiError:
        raise
    except Exception as e:
        raise ApiError(422, "import.corrupt", "No se pudo leer el libro .xls.") from e
    finally:
        book.release_resources()
    return BookData(sheets, report, names=names)


class _Reader:
    def __init__(self, book: Any, report: Report) -> None:
        self.book = book
        self.report = report
        base = book.font_list[0] if book.font_list else None
        self.base_name = (base.name if base is not None else "Arial") or "Arial"
        self.base_size = round(base.height / 20) if base is not None and base.height else 10
        self.styles: dict[int, dict[str, Any] | None] = {}
        self.sheet_name = ""

    def color(self, index: int | None) -> str | None:
        rgb = self.book.colour_map.get(index) if index is not None else None
        return "#{:02X}{:02X}{:02X}".format(*rgb) if rgb else None

    def style(self, xf_index: int) -> dict[str, Any] | None:
        if xf_index not in self.styles:
            self.styles[xf_index] = self._style(self.book.xf_list[xf_index])
        return self.styles[xf_index]

    def _style(self, xf: Any) -> dict[str, Any] | None:
        st: dict[str, Any] = {}
        font = self.book.font_list[xf.font_index] if xf.font_index < len(self.book.font_list) else None
        if font is not None:
            if font.bold or (font.weight or 0) >= 700:  # en BIFF8 la negrita es el peso de la fuente
                st["b"] = True
            if font.italic:
                st["i"] = True
            if font.underline_type in (1, 0x21):
                st["u"] = "single"
            elif font.underline_type in (2, 0x22):
                st["u"] = "double"
            if font.struck_out:
                st["s"] = True
            if font.escapement in (1, 2):  # 1 superíndice, 2 subíndice
                st["ts"] = "super" if font.escapement == 1 else "sub"
            if font.name and font.name != self.base_name:
                match = next((f for f in FONTS if f.lower() == font.name.lower()), None)
                if match:
                    st["ff"] = match
                else:
                    self.report.warn("fonts", item=font.name[:40])
            size = round(font.height / 20) if font.height else self.base_size
            if size != self.base_size:
                st["fs"] = min(max(size, 6), 72)
            color = self.color(font.colour_index)
            if color and color != "#000000":
                st["fc"] = color
        bg = xf.background
        if bg.fill_pattern and (color := self.color(bg.pattern_colour_index)):
            st["bg"] = color
        al = xf.alignment
        if al.hor_align in _HALIGN:
            st["ha"] = _HALIGN[al.hor_align]
        if al.vert_align in _VALIGN and al.vert_align != 2:
            st["va"] = _VALIGN[al.vert_align]
        if al.text_wrapped:
            st["wr"] = True
        if al.indent_level:
            st["ind"] = min(int(al.indent_level), 15)
        st.update(from_excel_rotation(al.rotation))  # el mismo número que en XLSX
        if al.shrink_to_fit:
            st["sh"] = True
        b = xf.border
        for key, line, color_index in (
            ("bt", b.top_line_style, b.top_colour_index),
            ("bb", b.bottom_line_style, b.bottom_colour_index),
            ("bl", b.left_line_style, b.left_colour_index),
            ("br", b.right_line_style, b.right_colour_index),
        ):
            if line in _BORDER:
                st[key] = {"s": _BORDER[line], "c": self.color(color_index) or "#000000"}
        fmt = self.book.format_map.get(xf.format_key)
        code = fmt.format_str if fmt is not None else ""
        if code and code.lower() != "general" and len(code) <= 64:
            st["nf"] = code
        return _valid(st) if st else None

    def sheet(self, sh: Any) -> SheetData:
        self.sheet_name = name = sh.name
        out = SheetData(name=name, hidden=sh.visibility != 0)
        if sh.nrows > MAX_ROWS:
            raise ApiError(422, "import.too_many_rows", "El archivo tiene demasiadas filas.", {"limit": MAX_ROWS})
        max_r = max_c = -1
        for rlo, rhi, clo, chi in sh.merged_cells:
            box = [rlo, clo, min(rhi, MAX_ROWS) - 1, min(chi, MAX_COLS) - 1]
            if box[2] >= box[0] and box[3] >= box[1] and (box[2] > box[0] or box[3] > box[1]):
                if _overlaps(box, out.merges):
                    continue
                out.merges.append(box)
        unsafe = 0
        for r in range(sh.nrows):
            for c in range(min(sh.row_len(r), MAX_COLS)):
                ctype = sh.cell_type(r, c)
                if ctype == xlrd.XL_CELL_EMPTY:
                    continue
                style = self.style(sh.cell_xf_index(r, c))
                if (link := sh.hyperlink_map.get((r, c))) is not None:
                    lk = _link(link)
                    if lk is None:
                        unsafe += 1  # un archivo de la computadora o un programa: queda el texto
                    else:
                        style = {**(style or {}), "lk": lk}
                value = self._value(ctype, sh.cell_value(r, c))
                if value is None:
                    if style:
                        out.cells[(r, c)] = (None, None, style)
                    continue
                out.cells[(r, c)] = (input_for(value, (style or {}).get("nf")), value, style)
                max_r, max_c = max(max_r, r), max(max_c, c)
                if len(out.cells) > MAX_SHEET_CELLS:
                    raise ApiError(
                        422, "import.too_many_cells", "Una hoja tiene demasiadas celdas.", {"limit": MAX_SHEET_CELLS}
                    )
        self.columns(sh, out, max_c)
        self.rows(sh, out)
        self.outline(sh, out)
        if getattr(sh, "panes_are_frozen", 0):
            out.frozen_rows = min(max(int(sh.horz_split_pos or 0), 0), 500)
            out.frozen_cols = min(max(int(sh.vert_split_pos or 0), 0), 100)
        self.report.warn("comments", name, len(sh.cell_note_map))
        self.report.warn("hyperlinks", name, unsafe)
        out.row_count = min(MAX_ROWS, max(1000, max_r + 1, out.frozen_rows + 1))
        out.col_count = min(MAX_COLS, max(26, max_c + 1, out.frozen_cols + 1))
        return out

    def _value(self, ctype: int, v: Any) -> dict[str, Any] | None:
        if ctype == xlrd.XL_CELL_TEXT:
            return {"t": "s", "v": str(v)[:32767]} if v != "" else None
        if ctype == xlrd.XL_CELL_NUMBER:
            return {"t": "n", "v": float(v)} if math.isfinite(v) else {"t": "e", "v": "#NUM!"}
        if ctype == xlrd.XL_CELL_DATE:  # número de serie; en libros con fechas desde 1904 se pasa al sistema 1900
            return {"t": "n", "v": float(v) + (1462 if self.book.datemode == 1 else 0)}
        if ctype == xlrd.XL_CELL_BOOLEAN:
            return {"t": "b", "v": bool(v)}
        if ctype == xlrd.XL_CELL_ERROR:
            return {"t": "e", "v": _ERRORS.get(int(v), "#VALUE!")}
        return None  # celda en blanco (solo formato)

    def columns(self, sh: Any, out: SheetData, max_c: int) -> None:
        # Ancho predeterminado de la hoja (en caracteres) y los propios de cada columna, como en XLSX.
        default_chars = (sh.standardwidth / 256) if sh.standardwidth else None
        default_px = round(7 * default_chars) if default_chars else math.ceil((7 * (sh.defcolwidth or 8) + 5) / 8) * 8
        widths: dict[int, int] = {}
        hidden: list[int] = []
        for c, info in sh.colinfo_map.items():
            if c >= MAX_COLS:
                continue
            if info.hidden:
                hidden.append(c)
            if info.width:
                widths[c] = _px(7 * info.width / 256)
        used = max([max_c, *widths]) if widths else max_c
        for c in range(used + 1):
            px = widths.get(c, _px(default_px))
            if px != DEFAULT_COL_PX:
                out.col_widths[str(c)] = px
        out.hidden_cols = ranges(hidden)

    def rows(self, sh: Any, out: SheetData) -> None:
        hidden: list[int] = []
        for r, info in sh.rowinfo_map.items():
            if r >= MAX_ROWS:
                continue
            if info.hidden:
                hidden.append(r)
            if info.height_mismatch and info.height:
                if len(out.row_heights) >= MAX_ROW_HEIGHTS:
                    self.report.warn("row_heights", self.sheet_name)
                    continue
                px = _px(info.height / 20 * 4 / 3)
                if px != DEFAULT_ROW_PX:
                    out.row_heights[str(r)] = px
        out.hidden_rows = ranges(hidden)

    def outline(self, sh: Any, out: SheetData) -> None:
        """Datos → Agrupar: el nivel de cada fila y columna. XLS marca `collapsed` en las columnas de resumen; de las
        filas no lo dice, así que un grupo con todas sus filas ocultas se toma como contraído (así lo deja Excel; si
        hay varios anidados, el de afuera)."""
        rows = {r: int(i.outline_level) for r, i in sh.rowinfo_map.items() if r < MAX_ROWS and i.outline_level}
        cols = {c: int(i.outline_level) for c, i in sh.colinfo_map.items() if c < MAX_COLS and i.outline_level}
        if not rows and not cols:
            return
        state = ol.Outline()
        try:
            state.set("row", ol.from_levels(rows), [])
            state.set("col", ol.from_levels(cols), [])
        except ol.OutlineError:
            self.report.warn("groups", self.sheet_name)
            return
        closed: list[tuple[int, int, int]] = []
        for a, b, n in ol.all_groups(state.rows):  # de afuera hacia adentro
            inside = any(x <= a and b <= y for x, y, _ in closed)
            if not inside and any(x <= a and b <= y for x, y in out.hidden_rows):
                closed.append((a, b, n))
        state.set("row", state.rows, [(a, n) for a, _, n in closed])
        marks = [c for c, i in sh.colinfo_map.items() if c < MAX_COLS and getattr(i, "collapsed", 0)]
        state.set("col", state.cols, ol.closed_by_summary(state, "col", marks))
        out.outline = ol.dump(state)

    def names(self) -> list[NameData]:
        out: list[NameData] = []
        sheet_names = self.book.sheet_names()
        for n in self.book.name_obj_list:
            if n.builtin or n.name.lower().startswith("_xl"):
                continue  # área de impresión, filtros… y los internos de Excel
            try:
                if n.hidden or n.macro or n.func:
                    raise ValueError(n.name)
                sh, rlo, rhi, clo, chi = n.area2d(clipped=False)
            except Exception:
                self.report.warn("defined_names", item=str(n.name)[:40])
                continue
            sheet = sheet_names[sh.number] if hasattr(sh, "number") else sh.name
            quoted = "'" + sheet.replace("'", "''") + "'"
            first = f"${col_letters(clo)}${rlo + 1}"
            last = f"${col_letters(chi - 1)}${rhi}"
            ref = first if (rhi - rlo, chi - clo) == (1, 1) else f"{first}:{last}"
            out.append(NameData(n.name, f"={quoted}!{ref}", None if n.scope < 0 else n.scope))
        return out


def _link(link: Any) -> dict[str, Any] | None:
    """Un hipervínculo de xlrd: una dirección (`url`) o un lugar del libro (`workbook`, en `textmark`)."""
    if link.type == "url":
        return links.from_file(link.url_or_path, link.textmark, link.quicktip)
    if link.type == "workbook":
        return links.from_file(None, link.textmark, link.quicktip)
    return None  # archivos de la computadora o de la red
