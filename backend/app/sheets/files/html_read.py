"""Importar tablas de una página web (HTML): cada `<table>` es una hoja.

Muchos sistemas (bancos, facturación, inventarios) descargan «Excel» que en realidad es una página web con una tabla,
a veces con la extensión `.xls`. Se lee con el analizador de HTML de Python (sin ejecutar nada: los scripts y estilos
se ignoran). Cada celda se interpreta como si se escribiera en la hoja (números, moneda, porcentajes, fechas), salvo
que un texto que empieza con «=» queda como texto: una página web no puede meter fórmulas. Se conservan las celdas
combinadas (colspan/rowspan), los encabezados (`<th>`) en negrita y algunos estilos en línea (negrita, color, relleno,
alineación).
"""

import re
from html.parser import HTMLParser
from typing import Any

from app.errors import ApiError
from app.ingestion.validation import UploadRejected, _detect_text_encoding
from app.sheets import links, values
from app.sheets.files.model import BookData, Report, SheetData
from app.sheets.ops import MAX_SHEET_CELLS, MAX_SHEETS
from app.sheets.refs import MAX_COLS, MAX_ROWS
from app.sheets.styles import validate_style

MAX_SPAN = 1000  # colspan/rowspan máximos (como los navegadores)
_HEX = re.compile(r"^#?([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})$")
_RGB = re.compile(r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)")
_NAMED = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF"}
_NAMED |= {"yellow": "#FFFF00", "gray": "#808080", "grey": "#808080", "orange": "#FFA500", "navy": "#000080"}


def looks_like_html(content: bytes) -> bool:
    head = content[:8192].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith((b"<!doctype html", b"<html", b"<table", b"<head", b"<meta", b"<body")) or (
        head.startswith(b"<") and b"<table" in content[:65536].lower()
    )


def _color(value: str) -> str | None:
    v = value.strip().lower()
    if v in _NAMED:
        return _NAMED[v]
    m = _HEX.match(v)
    if m:
        h = m.group(1)
        return "#" + (h if len(h) == 6 else "".join(ch * 2 for ch in h)).upper()
    m = _RGB.match(v)
    if m:
        return "#" + "".join(f"{min(int(x), 255):02X}" for x in m.groups())
    return None


def _inline_style(css: str, header: bool) -> dict[str, Any]:
    st: dict[str, Any] = {"b": True} if header else {}
    for decl in css.split(";"):
        prop, _, val = decl.partition(":")
        prop, val = prop.strip().lower(), val.strip().lower()
        if prop == "font-weight" and (val == "bold" or (val.isdigit() and int(val) >= 600)):
            st["b"] = True
        elif prop == "font-style" and val == "italic":
            st["i"] = True
        elif prop in ("background", "background-color") and (c := _color(val.split()[0] if val else "")):
            st["bg"] = c
        elif prop == "color" and (c := _color(val)) and c != "#000000":
            st["fc"] = c
        elif prop == "text-align" and val in ("left", "center", "right", "justify"):
            st["ha"] = val
        elif prop == "vertical-align" and val in ("top", "middle", "bottom"):
            st["va"] = val
    return st


class _Cell:
    __slots__ = ("bold", "colspan", "header", "link", "rowspan", "style", "text")

    def __init__(self, header: bool, attrs: dict[str, str]) -> None:
        self.header = header
        self.text: list[str] = []
        self.colspan = _span(attrs.get("colspan"))
        self.rowspan = _span(attrs.get("rowspan"))
        self.style = _inline_style(attrs.get("style", ""), header)
        if (attrs.get("bgcolor") or "") and (c := _color(attrs["bgcolor"])):
            self.style.setdefault("bg", c)
        if attrs.get("align", "").lower() in ("left", "center", "right"):
            self.style.setdefault("ha", attrs["align"].lower())
        self.bold = False
        self.link: dict[str, Any] | None = None


def _span(raw: str | None) -> int:
    try:
        return min(max(int(raw or 1), 1), MAX_SPAN)
    except ValueError:
        return 1


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[_Cell]]] = []
        self.captions: list[str] = []
        self.depth = 0  # tablas anidadas: solo se leen las de primer nivel
        self.rows: list[list[_Cell]] | None = None
        self.cell: _Cell | None = None
        self.skip = 0  # dentro de <script> o <style>
        self.caption: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): v or "" for k, v in attrs}
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "table":
            self.depth += 1
            if self.depth == 1:
                if len(self.tables) >= MAX_SHEETS:
                    raise ApiError(
                        422, "import.too_many_sheets", "La página tiene demasiadas tablas.", {"limit": MAX_SHEETS}
                    )
                self.rows = []
                self.tables.append(self.rows)
                self.captions.append("")
        elif self.depth == 1 and self.rows is not None:
            if tag == "tr":
                self.rows.append([])
            elif tag in ("td", "th"):
                if not self.rows:
                    self.rows.append([])
                self.cell = _Cell(tag == "th", a)
                self.rows[-1].append(self.cell)
            elif tag == "br" and self.cell is not None:
                self.cell.text.append("\n")
            elif tag in ("b", "strong") and self.cell is not None:
                self.cell.bold = True
            elif tag == "a" and self.cell is not None and self.cell.link is None and a.get("href"):
                # Solo direcciones completas y seguras (una ruta de la propia página no lleva a ningún lado aquí).
                self.cell.link = links.from_file(a["href"], None, a.get("title"))
            elif tag == "caption":
                self.caption = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.skip = max(self.skip - 1, 0)
        elif tag == "table":
            self.depth = max(self.depth - 1, 0)
            if self.depth == 0:
                self.rows = None
                self.cell = None
        elif self.depth == 1 and tag in ("td", "th"):
            self.cell = None
        elif self.depth == 1 and tag == "caption" and self.caption is not None:
            self.captions[-1] = " ".join("".join(self.caption).split())
            self.caption = None
        elif self.depth == 1 and tag in ("p", "div", "li") and self.cell is not None:
            self.cell.text.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        if self.caption is not None and self.cell is None:
            self.caption.append(data)
        elif self.cell is not None:
            self.cell.text.append(data)


def _text(cell: _Cell) -> str:
    """Texto visible de la celda: espacios repetidos como uno; <br> y párrafos como saltos de línea."""
    return "\n".join(" ".join(part.split()) for part in "".join(cell.text).split("\n")).strip()


def read_html(content: bytes, sheet_name: str) -> BookData:
    try:
        encoding = _detect_text_encoding(content)
    except UploadRejected as e:
        raise ApiError(422, "import.encoding" if e.code == "upload.encoding" else "import.binary", e.message) from e
    parser = _Parser()
    try:
        parser.feed(content.decode(encoding, errors="replace"))
        parser.close()
    except AssertionError as e:  # HTML imposible de analizar
        raise ApiError(422, "import.corrupt", "No se pudo leer la página web.") from e
    report = Report("html")
    sheets: list[SheetData] = []
    for i, rows in enumerate(parser.tables):
        sheet = _sheet(rows, parser.captions[i] or (sheet_name if len(parser.tables) == 1 else f"Tabla {i + 1}"))
        if sheet.cells:
            sheets.append(sheet)
    if not sheets:
        raise ApiError(422, "import.empty", "La página no tiene tablas con datos.")
    return BookData(sheets, report)


def _sheet(rows: list[list[_Cell]], name: str) -> SheetData:
    out = SheetData(name=name[:100])
    taken: set[tuple[int, int]] = set()  # posiciones ocupadas por celdas combinadas de filas anteriores
    max_r = max_c = 0
    for r, row in enumerate(rows):
        if r >= MAX_ROWS:
            raise ApiError(422, "import.too_many_rows", "La tabla tiene demasiadas filas.", {"limit": MAX_ROWS})
        c = 0
        for cell in row:
            while (r, c) in taken:
                c += 1
            if c >= MAX_COLS:
                raise ApiError(
                    422, "import.too_many_columns", "La tabla tiene demasiadas columnas.", {"limit": MAX_COLS}
                )
            r1, c1 = min(r + cell.rowspan - 1, MAX_ROWS - 1), min(c + cell.colspan - 1, MAX_COLS - 1)
            if r1 > r or c1 > c:
                out.merges.append([r, c, r1, c1])
                taken.update((rr, cc) for rr in range(r, r1 + 1) for cc in range(c, c1 + 1))
            text = _text(cell)[: values.MAX_INPUT]
            style = dict(cell.style)
            if cell.bold:
                style["b"] = True
            if cell.link:  # con el azul subrayado con que lo muestra el navegador, si la celda no dice otro
                style = {**links.LOOK, **style, "lk": cell.link}
            content = _cell(text, style)
            if content is not None:
                out.cells[(r, c)] = content
                max_r, max_c = max(max_r, r), max(max_c, c)
                if len(out.cells) > MAX_SHEET_CELLS:
                    raise ApiError(
                        422, "import.too_many_cells", "La tabla tiene demasiadas celdas.", {"limit": MAX_SHEET_CELLS}
                    )
            c = c1 + 1
    out.row_count = min(MAX_ROWS, max(1000, max_r + 1))
    out.col_count = min(MAX_COLS, max(26, max_c + 1))
    return out


def _cell(text: str, style: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None] | None:
    try:
        st = validate_style(style) if style else None
    except ValueError:
        st = None
    if not text:
        return (None, None, st) if st else None
    parsed = values.parse_input(text, decimal=".", dmy=True)
    if parsed.formula:  # una página web no puede meter fórmulas: queda como texto
        return "'" + text, {"t": "s", "v": text}, st
    if parsed.numfmt:
        st = {**(st or {}), "nf": parsed.numfmt}
    return text, parsed.value, st
