"""Escritura de un libro de REQUIEM como XLSX (todas las hojas).

Se conservan valores, fórmulas (traducidas al formato de Excel), el resultado de cada fórmula (para que las vistas
previas que no calculan, como las del teléfono, lo muestren), formatos, combinadas, anchos y altos, filas y columnas
ocultas, inmovilizado, color de pestaña, hojas ocultas, el filtro, la validación de datos, el formato condicional y
las tablas con su estilo. Excel y LibreOffice recalculan al abrir. El archivo lleva el tema de Office de Excel 2013 en
adelante (el de los colores de los estilos de tabla de REQUIEM).
"""

import io
import json
import re
from collections.abc import Iterable
from typing import Any

from openpyxl import Workbook as XWorkbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.cell.cell import Cell as XCell
from openpyxl.styles import Alignment, Border, Font, NamedStyle, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet import _writer as sheet_writer
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.properties import Outline, PageSetupProperties
from openpyxl.writer.theme import theme_xml
from openpyxl.xml.functions import Element, SubElement

from app.sheets import cell_styles, filtering, page
from app.sheets import outline as ol
from app.sheets import tables as tbl
from app.sheets.calc.lexer import is_formula
from app.sheets.files import (
    autofilter,
    cell_watches,
    condformats,
    validations,
    xlsx_drawings,
    xlsx_pivots,
    xlsx_slicers,
    xlsx_tables,
)
from app.sheets.files.formulas import excel_sheet_names, to_excel
from app.sheets.styles import excel_rotation
from app.sheets.theme import OFFICE_THEME

DEFAULT_COL_PX = 100
DEFAULT_ROW_PX = 24
EXCEL_ERRORS = frozenset({"#NULL!", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A"})
_BASE_FONT = ("Calibri", 11)  # fuente predeterminada de Excel para las celdas con formato propio
_VA = {"middle": "center", "top": "top", "bottom": "bottom"}


def _office_theme() -> str:
    """El tema de Office de Excel 2013 en adelante, a partir del de Office 2007 que trae openpyxl: sus colores (los de
    los estilos de tabla, que se ven en Excel como en REQUIEM) y Calibri Light para los títulos."""
    old = ("1F497D", "EEECE1", "4F81BD", "C0504D", "9BBB59", "8064A2", "4BACC6", "F79646", "0000FF", "800080")
    new = (OFFICE_THEME[3], OFFICE_THEME[2], *OFFICE_THEME[4:])
    start, end = theme_xml.index("<a:clrScheme"), theme_xml.index("</a:clrScheme>")
    colors = theme_xml[start:end]
    for a, b in zip(old, new, strict=True):
        colors = colors.replace(f'<a:srgbClr val="{a}"/>', f'<a:srgbClr val="{b}"/>')
    return (theme_xml[:start] + colors + theme_xml[end:]).replace(
        '<a:latin typeface="Cambria"/>', '<a:latin typeface="Calibri Light"/>'
    )


OFFICE_THEME_XML = _office_theme()

# ---- resultado guardado de cada fórmula
#
# openpyxl escribe las fórmulas sin su resultado. Para guardarlo, el escritor de celdas se envuelve: si la hoja trae
# `_requiem_results` y la celda es una fórmula con resultado, se escribe <f> y <v> con su tipo; en cualquier otro caso
# se usa el escritor original sin cambios (otras exportaciones de REQUIEM no se ven afectadas).

_writer_module: Any = sheet_writer  # openpyxl no declara `write_cell` en sus tipos
_original_write_cell = _writer_module.write_cell


def _write_cell(xf: Any, worksheet: Any, cell: XCell, styled: bool | None = None) -> None:
    results = getattr(worksheet, "_requiem_results", None)
    formula = _raw_value(cell)
    if not results or cell.data_type != "f" or not isinstance(formula, str):
        _original_write_cell(xf, worksheet, cell, styled)
        return
    result = results.get((cell.row, cell.column))
    if result is None:
        _original_write_cell(xf, worksheet, cell, styled)
        return
    attrs = {"r": cell.coordinate}
    if styled:
        attrs["s"] = f"{cell.style_id}"
    kind, text = result
    if kind != "n":
        attrs["t"] = kind
    el = Element("c", attrs)
    SubElement(el, "f").text = formula[1:]
    SubElement(el, "v").text = text
    xf.write(el)


def _raw_value(cell: XCell) -> Any:
    internals: Any = cell
    return internals._value


if getattr(_writer_module.write_cell, "__name__", "") != "_write_cell":
    _writer_module.write_cell = _write_cell


def _result(value: dict[str, Any] | None) -> tuple[str, str] | None:
    """(tipo, texto) del resultado como va en <v>: n número, str texto, b lógico, e error."""
    if not value:
        return None
    t, v = value.get("t"), value.get("v")
    if t == "n":
        return "n", repr(float(v or 0))
    if t == "b":
        return "b", "1" if v else "0"
    if t == "e":
        return ("e", str(v)) if v in EXCEL_ERRORS else ("e", "#VALUE!")
    return "str", _clean(str(v if v is not None else ""))


def _clean(text: str) -> str:
    return ILLEGAL_CHARACTERS_RE.sub("", text)


# ---- libro


class SheetRows:
    """Una hoja leída de la base para exportarla."""

    def __init__(self, sheet: Any, cells: Iterable[tuple[int, int, str | None, dict[str, Any] | None, Any]]) -> None:
        self.sheet = sheet
        self.cells = cells


def build_xlsx(
    name: str,
    settings: dict[str, Any],
    sheets: list[SheetRows],
    defined: list[dict[str, Any]] | None = None,
    images: dict[str, bytes] | None = None,
    charts: dict[str, dict[str, Any]] | None = None,
    pivots: dict[str, list[xlsx_pivots.Entry]] | None = None,
) -> bytes:
    """`images`: los bytes de las imágenes que usan los objetos de dibujo (identificador → archivo); `charts`: los
    datos calculados de los gráficos de cada hoja (id de la hoja → id del gráfico → datos, ver `chart_data`);
    `pivots`: las tablas dinámicas de cada hoja con su origen leído (`xlsx_pivots.entries`). Las segmentaciones de
    datos van con `xlsx_slicers`."""
    book = XWorkbook()
    book.remove(book.worksheets[0])
    book.loaded_theme = OFFICE_THEME_XML
    decimal = settings.get("decimal", ".")
    names = excel_sheet_names([s.sheet.name for s in sheets])
    chart_title = "Chart Title" if str(settings.get("locale", "")).startswith("en") else "Título del gráfico"
    styles: dict[str, dict[str, Any]] = {}
    refs = xlsx_tables.FileRefs(rows.sheet for rows in sheets)
    next_cache = [1]  # el número de la siguiente caché de tabla dinámica del libro
    titles = {str(rows.sheet.id): names[rows.sheet.name] for rows in sheets}  # (criterios de un filtro avanzado)
    pivots = {k: v for k, v in (pivots or {}).items() if k in titles}
    slicers = xlsx_slicers.plan(
        [rows.sheet for rows in sheets], pivots, titles, [str(d["name"]) for d in defined or []], settings
    )
    for rows in sheets:
        s = rows.sheet
        ws = book.create_sheet(title=names[s.name])
        ws.sheet_state = "hidden" if s.hidden else "visible"
        if s.color:
            ws.sheet_properties.tabColor = s.color[1:].upper()
        ws.sheet_format.defaultColWidth = round(DEFAULT_COL_PX / 7, 4)
        ws.sheet_format.defaultRowHeight = DEFAULT_ROW_PX * 0.75
        ws.sheet_format.customHeight = True
        results: dict[tuple[int, int], tuple[str, str]] = {}
        for r, c, raw, value, style in rows.cells:
            cell = ws.cell(row=r + 1, column=c + 1)
            if raw is not None and is_formula(raw):
                formula = to_excel(refs.formula(raw, decimal, s.id, r, c), decimal, names)
                if formula is None:  # fórmula que REQUIEM no puede leer: se conserva como texto
                    _text(cell, raw)
                else:
                    cell.value = "=" + _clean(formula)
                    if (res := _result(value)) is not None:
                        results[(r + 1, c + 1)] = res
            else:
                _constant(cell, value, raw)
            if style:
                _apply_style(cell, style, styles)
        sheet_internals: Any = ws
        sheet_internals._requiem_results = results
        for col, px in (s.col_widths or {}).items():
            ws.column_dimensions[get_column_letter(int(col) + 1)].width = round(int(px) / 7, 4)
        for row, px in (s.row_heights or {}).items():
            ws.row_dimensions[int(row) + 1].height = round(int(px) * 0.75, 2)
        for a, b in s.hidden_cols or []:
            for c in range(a, b + 1):
                ws.column_dimensions[get_column_letter(c + 1)].hidden = True
        for a, b in autofilter.merged_hidden(s):  # las ocultas a mano y las que oculta el filtro
            for r in range(a, b + 1):
                ws.row_dimensions[r + 1].hidden = True
        _outline(ws, ol.load(s.outline))
        for r0, c0, r1, c1 in s.merges or []:  # después de las celdas: Excel solo conserva la de arriba a la izquierda
            ws.merge_cells(start_row=r0 + 1, start_column=c0 + 1, end_row=r1 + 1, end_column=c1 + 1)
        if s.frozen_rows or s.frozen_cols:
            ws.freeze_panes = ws.cell(row=s.frozen_rows + 1, column=s.frozen_cols + 1)
        if s.page_setup:
            _page_setup(ws, page.load(s.page_setup))
        if (state := filtering.load(s.auto_filter)) is not None:
            autofilter.write_xlsx(ws, book, state, settings, titles)
        validations.write_xlsx(ws, s, settings, names)
        condformats.write_xlsx(ws, s, settings, names)
        xlsx_tables.write(ws, book, tbl.load(s.tables), refs, settings, names)
        cell_watches.write_xlsx(ws, s)
        xlsx_drawings.write_xlsx(
            ws,
            s,
            images or {},
            (charts or {}).get(str(s.id)),
            _chart_ref(decimal, names),
            chart_title,
            f"{name}.xlsx",
            slicers.frames.get(str(s.id)),
        )
        if pivots.get(str(s.id)):
            for written in xlsx_pivots.write_xlsx(ws, book, pivots[str(s.id)], settings, next_cache):
                slicers.pivots[written.entry.pivot["id"]] = written
    _defined_names(book, sheets, names, decimal, defined or [], refs)
    xlsx_slicers.add_names(book, slicers)
    if not book.worksheets:
        book.create_sheet(title="Hoja 1")
    if all(ws.sheet_state != "visible" for ws in book.worksheets):
        book.worksheets[0].sheet_state = "visible"
    book.active = next(i for i, ws in enumerate(book.worksheets) if ws.sheet_state == "visible")
    book.calculation.fullCalcOnLoad = True  # Excel recalcula al abrir (HOY(), AHORA()… quedan al día)
    book.properties.creator = "REQUIEM Control"
    book.properties.title = name
    buf = io.BytesIO()
    book.save(buf)
    return xlsx_slicers.inject(buf.getvalue(), slicers)


def _outline(ws: Any, o: ol.Outline) -> None:
    """Datos → Agrupar: el nivel de cada fila y columna; el resumen de un grupo contraído lleva `collapsed` (sus filas
    ya van ocultas) y `outlinePr` dice si los resúmenes van debajo y a la derecha."""
    if not o.rows and not o.cols:
        return
    for a, b, n in o.rows:
        for r in range(a, b + 1):
            ws.row_dimensions[r + 1].outlineLevel = n
    for a, b, n in o.cols:
        for c in range(a, b + 1):
            ws.column_dimensions[get_column_letter(c + 1)].outlineLevel = n
    for a, b, _ in ol.closed_groups(o, "row"):
        if 0 <= (at := ol.summary_index(o, "row", a, b)) < 1_048_576:
            ws.row_dimensions[at + 1].collapsed = True
    for a, b, _ in ol.closed_groups(o, "col"):
        if 0 <= (at := ol.summary_index(o, "col", a, b)) < 16_384:
            ws.column_dimensions[get_column_letter(at + 1)].collapsed = True
    ws.sheet_properties.outlinePr = Outline(summaryBelow=o.below, summaryRight=o.right)
    ws.sheet_format.outlineLevelRow = ol.max_level(o.rows)


def _page_setup(ws: Any, setup: page.PageSetup) -> None:
    """Diseño de página de la hoja en el formato de Excel (lo usan Excel y LibreOffice al imprimir)."""
    ps = ws.page_setup
    ps.orientation = setup.orientation
    ps.paperSize = page.EXCEL_PAPER[setup.paper]
    if setup.fit:
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ps.fitToWidth, ps.fitToHeight = setup.fit_width, setup.fit_height
    else:
        ps.scale = setup.scale
    m = setup.margins
    ws.page_margins = PageMargins(
        left=m.left, right=m.right, top=m.top, bottom=m.bottom, header=m.header, footer=m.footer
    )
    po = ws.print_options
    po.gridLines, po.headings = setup.gridlines or None, setup.headings or None
    po.horizontalCentered, po.verticalCentered = setup.center_h or None, setup.center_v or None
    if setup.print_area:
        r0, c0, r1, c1 = setup.print_area
        ws.print_area = f"{get_column_letter(c0 + 1)}{r0 + 1}:{get_column_letter(c1 + 1)}{r1 + 1}"
    if setup.title_rows:
        ws.print_title_rows = f"{setup.title_rows[0] + 1}:{setup.title_rows[1] + 1}"
    if setup.title_cols:
        ws.print_title_cols = (
            f"{get_column_letter(setup.title_cols[0] + 1)}:{get_column_letter(setup.title_cols[1] + 1)}"
        )
    for hf, src in ((ws.oddHeader, setup.header), (ws.oddFooter, setup.footer)):
        for part in ("left", "center", "right"):
            text = _clean(getattr(src, part))
            if text:
                getattr(hf, part).text = text
    for r in setup.row_breaks:
        ws.row_breaks.append(Break(id=r))
    for c in setup.col_breaks:
        ws.col_breaks.append(Break(id=c))


def _defined_names(
    book: XWorkbook,
    sheets: list[SheetRows],
    names: dict[str, str],
    decimal: str,
    defined: list[dict[str, Any]],
    refs: xlsx_tables.FileRefs,
) -> None:
    """Nombres definidos: los del libro en el libro y los de una hoja en esa hoja (localSheetId)."""
    by_scope = {str(rows.sheet.id): book[names[rows.sheet.name]] for rows in sheets}
    for item in defined:
        formula = to_excel(refs.formula(str(item["formula"]), decimal), decimal, names)
        scope = item.get("scope")
        if formula is None or (scope and scope not in by_scope):
            continue
        dn = DefinedName(str(item["name"]), attr_text=_clean(formula), comment=item.get("comment") or None)
        if scope:
            by_scope[scope].defined_names[dn.name] = dn
        else:
            book.defined_names[dn.name] = dn


def _text(cell: XCell, text: str) -> None:
    cell.value = _clean(text)
    cell.data_type = "s"  # aunque empiece con «=» o parezca un error, es texto


def _constant(cell: XCell, value: dict[str, Any] | None, raw: str | None) -> None:
    if value is None:
        if raw:
            _text(cell, raw)
        return
    t, v = value.get("t"), value.get("v")
    if t == "n":
        n = float(v or 0)
        cell.value = int(n) if n.is_integer() and abs(n) < 2**53 else n
    elif t == "b":
        cell.value = bool(v)
    elif t == "e" and v in EXCEL_ERRORS:
        cell.value = v
        cell.data_type = "e"
    else:
        _text(cell, str(v if v is not None else ""))


def _apply_style(cell: XCell, style: dict[str, Any], cache: dict[str, dict[str, Any]]) -> None:
    if lk := style.get("lk"):  # el hipervínculo (Excel lo guarda aparte del formato, en <hyperlinks>)
        cell.hyperlink = Hyperlink(ref=cell.coordinate, target=lk.get("u"), location=lk.get("l"), tooltip=lk.get("t"))
        style = {k: v for k, v in style.items() if k != "lk"}
    key = json.dumps(style, sort_keys=True)
    named = style.get("cn")
    if named not in cell_styles.BY_NAME:
        named = None
    parts = cache.get(key)
    if parts is None:
        # Con un estilo de celda, la celda parte del formato del estilo: se escriben todas sus partes.
        parts = cache[key] = _style_parts(style, full=named is not None)
    if named:
        _use_cell_style(cell, named)
    for attr, obj in parts.items():
        setattr(cell, attr, obj)


def _use_cell_style(cell: XCell, name: str) -> None:
    """La celda apunta al estilo de celda integrado (Inicio → Estilos de celda); el libro lo lleva con su `builtinId`
    y su formato de Excel 2013 en adelante (ver xlsx_cell_styles)."""
    book: Any = cell.parent.parent
    if name not in book.named_styles:
        style = cell_styles.BY_NAME[name]
        named = NamedStyle(name=name, builtinId=style.builtin)
        for attr, obj in _style_parts(dict(style.look), full=True).items():
            setattr(named, attr, obj)
        book.add_named_style(named)
    cell.style = name


def _style_parts(st: dict[str, Any], full: bool = False) -> dict[str, Any]:
    """Fuente, relleno, alineación, bordes y formato de número de openpyxl para un formato de REQUIEM. `full`: también
    las partes que no tiene (con lo predeterminado), para quitar las de un estilo de celda."""
    out: dict[str, Any] = {}
    font_keys = ("b", "i", "u", "s", "ff", "fs", "fc", "ts")
    if full or any(k in st for k in font_keys):
        out["font"] = Font(
            name=st.get("ff") or _BASE_FONT[0],
            size=st.get("fs") or _BASE_FONT[1],
            bold=bool(st.get("b")),
            italic=bool(st.get("i")),
            underline=st.get("u"),
            strike=bool(st.get("s")),
            color=st["fc"][1:].upper() if st.get("fc") else None,
            vertAlign="superscript" if st.get("ts") == "super" else "subscript" if st.get("ts") == "sub" else None,
        )
    if st.get("bg"):
        out["fill"] = PatternFill("solid", fgColor=st["bg"][1:].upper())
    elif full:
        out["fill"] = PatternFill()
    if full or any(k in st for k in ("ha", "va", "wr", "ind", "rot", "vt", "sh")):
        out["alignment"] = Alignment(
            horizontal=st.get("ha"),
            vertical=_VA.get(st.get("va") or "bottom"),
            wrap_text=bool(st.get("wr")) or None,
            indent=st.get("ind") or 0,
            text_rotation=excel_rotation(st),
            shrink_to_fit=bool(st.get("sh")) or None,
        )
    sides = {}
    for key, side in (("bt", "top"), ("bb", "bottom"), ("bl", "left"), ("br", "right")):
        if b := st.get(key):
            sides[side] = Side(style=b.get("s", "thin"), color=str(b.get("c", "#000000"))[1:].upper())
    if sides or full:
        out["border"] = Border(
            top=sides.get("top"), bottom=sides.get("bottom"), left=sides.get("left"), right=sides.get("right")
        )
    if st.get("nf"):
        out["number_format"] = excel_code(st["nf"])
    elif full:
        out["number_format"] = "General"
    return out


def excel_code(code: str) -> str:
    """En español la hoja acepta «aaaa» para el año (como Excel en español); en el archivo va «yyyy»."""
    plain = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", code).lower()
    if "a" not in plain or not any(ch in plain for ch in "dmhs"):
        return code
    out, i, quoted = [], 0, False
    upper = code.upper()
    while i < len(code):
        ch = code[i]
        if ch == '"':
            quoted = not quoted
        elif ch == "\\" and i + 1 < len(code):
            out.append(code[i : i + 2])
            i += 2
            continue
        elif ch == "[" and not quoted:
            end = code.find("]", i)
            end = len(code) - 1 if end < 0 else end
            out.append(code[i : end + 1])
            i = end + 1
            continue
        elif not quoted and ch in "aA":
            if upper.startswith("AM/PM", i):
                out.append(code[i : i + 5])
                i += 5
                continue
            if upper.startswith("A/P", i):
                out.append(code[i : i + 3])
                i += 3
                continue
            ch = "y"
        out.append(ch)
        i += 1
    return "".join(out)


def _chart_ref(decimal: str, names: dict[str, str]) -> Any:
    """Un rango de un gráfico (`='Hoja 1'!$B$2:$B$6`) como va en el archivo, o None si quedó en #REF!."""

    def ref(formula: str | None) -> str | None:
        if not formula or "#REF!" in formula.upper():
            return None
        out = to_excel(formula, decimal, names)
        return out if out and "#REF!" not in out.upper() else None

    return ref
