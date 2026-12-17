"""Hoja de cálculo XML 2003 de Excel (SpreadsheetML, `.xml`): exportar e importar.

Es un formato de texto que Excel y LibreOffice abren directamente, y que muchos sistemas generan (a veces con la
extensión `.xls`). Lleva valores, fórmulas en notación F1C1 (`=SUM(R[-3]C:R[-1]C)`), formatos, combinadas, anchos,
altos, ocultas, inmovilizado, hojas ocultas y nombres definidos.
"""

import math
import re
from datetime import datetime
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr

from app.errors import ApiError
from app.sheets import links, values
from app.sheets.calc import xl
from app.sheets.calc.lexer import is_formula, tokenize
from app.sheets.files.formulas import excel_sheet_names, from_excel, to_excel
from app.sheets.files.model import BookData, NameData, Report, SheetData, ranges
from app.sheets.files.xlsx_read import MAX_ROW_HEIGHTS, input_for
from app.sheets.files.xlsx_write import SheetRows
from app.sheets.ops import MAX_SHEET_CELLS, MAX_SHEETS
from app.sheets.refs import MAX_COLS, MAX_ROWS, col_letters
from app.sheets.styles import FONTS, validate_style

SS = "urn:schemas-microsoft-com:office:spreadsheet"
X = "urn:schemas-microsoft-com:office:excel"
O = "urn:schemas-microsoft-com:office:office"  # noqa: E741 - nombre del espacio de Office
DEFAULT_COL_PX = 100
DEFAULT_ROW_PX = 24
_PX_PER_PT = 4 / 3
_FORMAT_NAMES = {  # formatos con nombre de Excel 2003 → códigos
    "general": "General",
    "general number": "General",
    "general date": "dd/mm/yyyy hh:mm",
    "long date": 'dddd, d "de" mmmm "de" yyyy',
    "medium date": "dd-mmm-yy",
    "short date": "dd/mm/yyyy",
    "long time": "hh:mm:ss",
    "medium time": "hh:mm AM/PM",
    "short time": "hh:mm",
    "currency": "$#,##0.00",
    "euro currency": "#,##0.00 €",
    "fixed": "0.00",
    "standard": "#,##0.00",
    "percent": "0.00%",
    "scientific": "0.00E+00",
}
_BORDER_IN = {"continuous": "thin", "dash": "dashed", "dashdot": "dashed", "dot": "dotted", "dashdotdot": "dotted"}
_BORDER_IN |= {"slantdashdot": "dashed", "double": "double"}
_BORDER_OUT = {"thin": ("Continuous", 1), "medium": ("Continuous", 2), "thick": ("Continuous", 3)}
_BORDER_OUT |= {"dashed": ("Dash", 1), "dotted": ("Dot", 1), "double": ("Double", 3)}
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def q(name: str) -> str:
    prefix, _, local = name.partition(":")
    return f"{{{ {'ss': SS, 'x': X, 'o': O}[prefix] }}}{local}"


# ---- notación F1C1 (R1C1) ↔ A1


def _part_r1c1(index: int, absolute: bool, here: int, letter: str) -> str:
    if absolute:
        return f"{letter}{index + 1}"
    delta = index - here
    return letter if delta == 0 else f"{letter}[{delta}]"


def to_r1c1(formula: str, row: int, col: int) -> str:
    """Fórmula en estilo A1 de Excel (inglés, con «,») → F1C1 relativa a la celda (fila y columna desde 0)."""
    if not is_formula(formula):
        return formula
    parts = ["="]
    for t in tokenize(formula[1:], "."):
        ref = t.ref
        if t.kind != "ref" or ref is None:
            parts.append(t.text)
            continue
        prefix = t.text[: t.text.rindex("!") + 1] if "!" in t.text else ""
        if ref.kind in ("cell", "range"):
            assert ref.r0 is not None and ref.c0 is not None and ref.r1 is not None and ref.c1 is not None
            a = _part_r1c1(ref.r0, ref.ar0, row, "R") + _part_r1c1(ref.c0, ref.ac0, col, "C")
            b = _part_r1c1(ref.r1, ref.ar1, row, "R") + _part_r1c1(ref.c1, ref.ac1, col, "C")
            parts.append(prefix + (a if ref.kind == "cell" else f"{a}:{b}"))
        elif ref.kind == "cols":
            assert ref.c0 is not None and ref.c1 is not None
            a, b = _part_r1c1(ref.c0, ref.ac0, col, "C"), _part_r1c1(ref.c1, ref.ac1, col, "C")
            parts.append(prefix + (a if a == b else f"{a}:{b}"))
        else:
            assert ref.r0 is not None and ref.r1 is not None
            a, b = _part_r1c1(ref.r0, ref.ar0, row, "R"), _part_r1c1(ref.r1, ref.ar1, row, "R")
            parts.append(prefix + (a if a == b else f"{a}:{b}"))
    return "".join(parts)


_PART = r"(?:R(?:\[-?\d+\]|\d+)?C(?:\[-?\d+\]|\d+)?|R(?:\[-?\d+\]|\d+)?|C(?:\[-?\d+\]|\d+)?)"
_SHEET = r"(?:'(?:[^']|'')+'|[A-Za-z_À-ɏ][\w.À-ɏ]*)!"
_R1C1 = re.compile(rf"(?<![\w.$'\]])(?P<sheet>{_SHEET})?(?P<a>{_PART})(?::(?P<b>{_PART}))?(?![\w(.!\[])")
_AXIS = re.compile(r"^([RC])(?:\[(-?\d+)\]|(\d+))?$")


def _axis(text: str, here: int) -> tuple[int, bool] | None:
    """«R[-2]» → (índice, absoluta). None si queda fuera de la hoja."""
    m = _AXIS.match(text)
    if not m:
        return None
    if m.group(3) is not None:
        index, absolute = int(m.group(3)) - 1, True
    else:
        index, absolute = here + int(m.group(2) or 0), False
    top = MAX_ROWS if m.group(1) == "R" else MAX_COLS
    return (index, absolute) if 0 <= index < top else None


def _split(part: str) -> tuple[str | None, str | None]:
    i = part.find("C")
    return (part[:i] or None, part[i:]) if i >= 0 else (part, None)


def _a1_part(part: str, row: int, col: int) -> tuple[str, str] | None:
    """Una parte F1C1 → (clase, texto A1): clase "cell", "row" o "col"."""
    r_text, c_text = _split(part)
    r = _axis(r_text, row) if r_text else None
    c = _axis(c_text, col) if c_text else None
    if (r_text and r is None) or (c_text and c is None):
        return None
    if r and c:
        return "cell", f"{'$' if c[1] else ''}{col_letters(c[0])}{'$' if r[1] else ''}{r[0] + 1}"
    if r:
        return "row", f"{'$' if r[1] else ''}{r[0] + 1}"
    assert c is not None
    return "col", f"{'$' if c[1] else ''}{col_letters(c[0])}"


def from_r1c1(formula: str, row: int, col: int) -> str:
    """Fórmula F1C1 del archivo → estilo A1 de Excel en esa celda. Lo que apunta fuera de la hoja queda #REF!."""
    out: list[str] = []
    for i, chunk in enumerate(re.split(r'("(?:[^"]|"")*")', formula)):
        if i % 2:  # texto entre comillas: tal cual
            out.append(chunk)
            continue

        def repl(m: re.Match[str]) -> str:
            a = _a1_part(m.group("a"), row, col)
            b = _a1_part(m.group("b"), row, col) if m.group("b") else None
            if a is None or (m.group("b") and (b is None or b[0] != a[0])):
                return "#REF!"
            sheet = m.group("sheet") or ""
            if b is None:
                return sheet + (a[1] if a[0] == "cell" else f"{a[1]}:{a[1]}")
            return f"{sheet}{a[1]}:{b[1]}"

        out.append(_R1C1.sub(repl, chunk))
    return "".join(out)


# ---- exportar


class _Styles:
    def __init__(self) -> None:
        self.ids: dict[str, str] = {}
        self.xml: list[str] = []

    def id(self, style: dict[str, Any] | None) -> str | None:
        if not style:
            return None
        key = repr(sorted(style.items()))
        if key not in self.ids:
            sid = f"s{len(self.ids) + 1}"
            self.ids[key] = sid
            self.xml.append(_style_xml(sid, style))
        return self.ids[key]


def _style_xml(sid: str, st: dict[str, Any]) -> str:
    parts: list[str] = []
    align = []
    if st.get("ha"):
        align.append(f'ss:Horizontal="{str(st["ha"]).capitalize()}"')
    if st.get("va"):
        align.append(f'ss:Vertical="{"Center" if st["va"] == "middle" else str(st["va"]).capitalize()}"')
    if st.get("wr"):
        align.append('ss:WrapText="1"')
    if st.get("ind"):
        align.append(f'ss:Indent="{int(st["ind"])}"')
    if st.get("vt"):
        align.append('ss:VerticalText="1"')
    elif st.get("rot"):
        align.append(f'ss:Rotate="{int(st["rot"])}"')
    if st.get("sh"):
        align.append('ss:ShrinkToFit="1"')
    if align:
        parts.append(f"<Alignment {' '.join(align)}/>")
    borders = []
    for key, pos in (("bt", "Top"), ("bb", "Bottom"), ("bl", "Left"), ("br", "Right")):
        b = st.get(key)
        if isinstance(b, dict):
            line, weight = _BORDER_OUT.get(str(b.get("s")), ("Continuous", 1))
            color = b.get("c", "#000000")
            borders.append(
                f'<Border ss:Position="{pos}" ss:LineStyle="{line}" ss:Weight="{weight}" ss:Color="{color}"/>'
            )
    if borders:
        parts.append(f"<Borders>{''.join(borders)}</Borders>")
    font = []
    if st.get("ff"):
        font.append(f"ss:FontName={quoteattr(str(st['ff']))}")
    if st.get("fs"):
        font.append(f'ss:Size="{int(st["fs"])}"')
    if st.get("b"):
        font.append('ss:Bold="1"')
    if st.get("i"):
        font.append('ss:Italic="1"')
    if st.get("u"):
        font.append(f'ss:Underline="{"Double" if st["u"] == "double" else "Single"}"')
    if st.get("s"):
        font.append('ss:StrikeThrough="1"')
    if st.get("fc"):
        font.append(f'ss:Color="{st["fc"]}"')
    if st.get("ts"):
        font.append(f'ss:VerticalAlign="{"Superscript" if st["ts"] == "super" else "Subscript"}"')
    if font:
        parts.append(f"<Font {' '.join(font)}/>")
    if st.get("bg"):
        parts.append(f'<Interior ss:Color="{st["bg"]}" ss:Pattern="Solid"/>')
    if st.get("nf"):
        parts.append(f"<NumberFormat ss:Format={quoteattr(str(st['nf']))}/>")
    return f'<Style ss:ID="{sid}">{"".join(parts)}</Style>'


def _data(value: dict[str, Any] | None) -> str:
    if value is None:
        return ""
    t, v = value.get("t"), value.get("v")
    if t == "n":
        n = float(v or 0)
        text = str(int(n)) if n.is_integer() and abs(n) < 2**53 else repr(n)
        return f'<Data ss:Type="Number">{text}</Data>'
    if t == "b":
        return f'<Data ss:Type="Boolean">{1 if v else 0}</Data>'
    if t == "e":
        return f'<Data ss:Type="Error">{escape(str(v))}</Data>'
    return f'<Data ss:Type="String">{escape(_clean(str(v if v is not None else "")))}</Data>'


_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(text: str) -> str:
    return _ILLEGAL.sub("", text)


_PREFIXES = re.compile(r"_xl(?:fn|ws)\.", re.IGNORECASE)


def _formula(raw: str, decimal: str, names: dict[str, str], r: int, c: int) -> str | None:
    text = to_excel(raw, decimal, names)
    if text is None:
        return None
    return to_r1c1("=" + _PREFIXES.sub("", text), r, c)


def build_xml(
    name: str, settings: dict[str, Any], sheets: list[SheetRows], defined: list[dict[str, Any]] | None = None
) -> bytes:
    decimal = str(settings.get("decimal", "."))
    names = excel_sheet_names([s.sheet.name for s in sheets])
    styles = _Styles()
    body: list[str] = []
    by_id = {str(rows.sheet.id): rows.sheet.name for rows in sheets}
    sheet_names: dict[str, list[str]] = {}
    book_names: list[str] = []
    for item in defined or []:
        text = to_excel(str(item["formula"]), decimal, names)
        scope = item.get("scope")
        if text is None or (scope and scope not in by_id):
            continue
        xml = (
            f"<NamedRange ss:Name={quoteattr(str(item['name']))} "
            f"ss:RefersTo={quoteattr(to_r1c1('=' + _PREFIXES.sub('', text), 0, 0))}/>"
        )
        (sheet_names.setdefault(scope, []) if scope else book_names).append(xml)
    visible = [rows for rows in sheets if not rows.sheet.hidden] or sheets[:1]
    for rows in sheets:
        body.append(
            _worksheet(rows, names, styles, decimal, sheet_names.get(str(rows.sheet.id), []), rows is visible[0])
        )
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<?mso-application progid="Excel.Sheet"?>',
        f'<Workbook xmlns="{SS}" xmlns:o="{O}" xmlns:x="{X}" xmlns:ss="{SS}" xmlns:html="http://www.w3.org/TR/REC-html40">',
        f'<DocumentProperties xmlns="{O}"><Title>{escape(_clean(name))}</Title><Author>REQUIEM Control</Author>'
        f"<Created>{datetime.now().replace(microsecond=0).isoformat()}Z</Created></DocumentProperties>",
        '<Styles><Style ss:ID="Default" ss:Name="Normal"><Alignment ss:Vertical="Bottom"/>'
        '<Font ss:FontName="Calibri" ss:Size="10"/></Style>' + "".join(styles.xml) + "</Styles>",
    ]
    if book_names:
        out.append(f"<Names>{''.join(book_names)}</Names>")
    out.extend(body)  # (las hojas se escribieron antes: la lista de estilos ya está completa)
    out.append("</Workbook>")
    return "\n".join(out).encode("utf-8")


def _worksheet(
    rows: SheetRows, names: dict[str, str], styles: _Styles, decimal: str, named: list[str], active: bool
) -> str:
    s = rows.sheet
    merges = {(m[0], m[1]): m for m in s.merges or []}
    covered = {
        (r, c)
        for m in s.merges or []
        for r in range(m[0], m[2] + 1)
        for c in range(m[1], m[3] + 1)
        if (r, c) != (m[0], m[1])
    }
    by_row: dict[int, list[str]] = {}
    for r, c, raw, value, style in rows.cells:
        if (r, c) in covered:
            continue
        attrs = f' ss:Index="{c + 1}"'
        lk = (style or {}).get("lk")
        sid = styles.id({k: v for k, v in (style or {}).items() if k != "lk"})
        if sid:
            attrs += f' ss:StyleID="{sid}"'
        if lk:  # el hipervínculo, como Excel 2003: la dirección o «#Hoja!A1» y su información en pantalla
            attrs += f" ss:HRef={quoteattr(lk['u'] if lk.get('u') else '#' + str(lk.get('l')))}"
            attrs += f" ss:HRefScreenTip={quoteattr(lk['t'])}" if lk.get("t") else ""
        m = merges.get((r, c))
        if m:
            attrs += f' ss:MergeAcross="{m[3] - m[1]}"' if m[3] > m[1] else ""
            attrs += f' ss:MergeDown="{m[2] - m[0]}"' if m[2] > m[0] else ""
        data = ""
        if raw is not None and is_formula(raw):
            formula = _formula(raw, decimal, names, r, c)
            if formula is None:  # fórmula que REQUIEM no puede leer: se guarda como texto
                data = f'<Data ss:Type="String">{escape(_clean(raw))}</Data>'
            else:
                attrs += f" ss:Formula={quoteattr(formula)}"
                data = _data(value)
        elif raw is not None:
            data = _data(value)
        by_row.setdefault(r, []).append(f"<Cell{attrs}>{data}</Cell>")
    for r0, c0, r1, c1 in s.merges or []:  # combinadas vacías: la celda de arriba a la izquierda tiene que existir
        if not any(f'ss:Index="{c0 + 1}"' in x for x in by_row.get(r0, [])):
            across = f' ss:MergeAcross="{c1 - c0}"' if c1 > c0 else ""
            down = f' ss:MergeDown="{r1 - r0}"' if r1 > r0 else ""
            by_row.setdefault(r0, []).append(f'<Cell ss:Index="{c0 + 1}"{across}{down}/>')
            by_row[r0].sort(key=lambda x: int(re.search(r'ss:Index="(\d+)"', x).group(1)))  # type: ignore[union-attr]
    hidden_rows = {i for a, b in s.hidden_rows or [] for i in range(a, min(b, 100_000) + 1)}
    heights = {int(k): int(v) for k, v in (s.row_heights or {}).items()}
    row_ids = sorted(set(by_row) | hidden_rows | set(heights))
    cols = []
    widths = {int(k): int(v) for k, v in (s.col_widths or {}).items()}
    hidden_cols = {i for a, b in s.hidden_cols or [] for i in range(a, min(b, MAX_COLS - 1) + 1)}
    for c in sorted(set(widths) | hidden_cols):
        attrs = f' ss:Index="{c + 1}"'
        attrs += f' ss:Width="{round(widths.get(c, DEFAULT_COL_PX) * 0.75, 2)}"' + (
            ' ss:AutoFitWidth="0"' if c in widths else ""
        )
        attrs += ' ss:Hidden="1"' if c in hidden_cols else ""
        cols.append(f"<Column{attrs}/>")
    rows_xml = []
    for r in row_ids:
        attrs = f' ss:Index="{r + 1}"'
        if r in heights:
            attrs += f' ss:AutoFitHeight="0" ss:Height="{round(heights[r] * 0.75, 2)}"'
        if r in hidden_rows:
            attrs += ' ss:Hidden="1"'
        rows_xml.append(f"<Row{attrs}>{''.join(by_row.get(r, []))}</Row>")
    options = [f'<WorksheetOptions xmlns="{X}">']
    if s.frozen_rows or s.frozen_cols:
        options.append("<FreezePanes/><FrozenNoSplit/>")
        if s.frozen_rows:
            options.append(
                f"<SplitHorizontal>{s.frozen_rows}</SplitHorizontal><TopRowBottomPane>{s.frozen_rows}</TopRowBottomPane>"
            )
        if s.frozen_cols:
            options.append(
                f"<SplitVertical>{s.frozen_cols}</SplitVertical><LeftColumnRightPane>{s.frozen_cols}</LeftColumnRightPane>"
            )
    if s.hidden:
        options.append("<Visible>SheetHidden</Visible>")
    if active:
        options.append("<Selected/>")
    options.append("</WorksheetOptions>")
    named_xml = f"<Names>{''.join(named)}</Names>" if named else ""
    return (
        f"<Worksheet ss:Name={quoteattr(names[s.name])}>{named_xml}"
        f'<Table ss:DefaultColumnWidth="{DEFAULT_COL_PX * 0.75}" ss:DefaultRowHeight="{DEFAULT_ROW_PX * 0.75}">'
        f"{''.join(cols)}{''.join(rows_xml)}</Table>{''.join(options)}</Worksheet>"
    )


# ---- importar


def is_spreadsheet_xml(content: bytes) -> bool:
    head = content[:4096].decode("utf-8", "ignore")
    return SS in head and "<Workbook" in head


def read_xml(content: bytes) -> BookData:
    report = Report("xml")
    try:
        root = ElementTree.fromstring(content)  # noqa: S314 - expat ≥ 2.4 (entidades limitadas), sin DTD externas
    except ElementTree.ParseError as e:
        raise ApiError(422, "import.corrupt", "No se pudo leer la hoja de cálculo XML.") from e
    if root.tag != q("ss:Workbook"):
        raise ApiError(422, "import.unsupported_format", "El XML no es una hoja de cálculo de Excel.")
    styles = _read_styles(root.find(q("ss:Styles")), report)
    worksheets = root.findall(q("ss:Worksheet"))
    if not worksheets:
        raise ApiError(422, "import.no_sheets", "El libro no tiene hojas con celdas.")
    if len(worksheets) > MAX_SHEETS:
        raise ApiError(422, "import.too_many_sheets", "El libro tiene demasiadas hojas.", {"limit": MAX_SHEETS})
    names: list[NameData] = []
    _read_names(root.find(q("ss:Names")), None, names, report)
    sheets = []
    for i, ws in enumerate(worksheets):
        sheets.append(_read_sheet(ws, styles, report))
        _read_names(ws.find(q("ss:Names")), i, names, report)
    return BookData(sheets, report, names=names)


def _read_names(el: ElementTree.Element | None, sheet: int | None, out: list[NameData], report: Report) -> None:
    for n in el if el is not None else []:
        name = n.get(q("ss:Name")) or ""
        refers = n.get(q("ss:RefersTo")) or ""
        if name.lower().startswith("_xl") or name.startswith("Print_") or name == "_FilterDatabase":
            continue
        if (
            n.get(q("ss:Hidden")) == "1"
            or not refers.startswith("=")
            or "[" in refers.replace("R[", "").replace("C[", "")
        ):
            report.warn("defined_names", item=name[:40])
            continue
        out.append(NameData(name, from_excel(from_r1c1(refers, 0, 0)), sheet))


def _read_styles(el: ElementTree.Element | None, report: Report) -> dict[str, dict[str, Any] | None]:
    raw: dict[str, tuple[str | None, dict[str, Any]]] = {}
    for st in el if el is not None else []:
        sid = st.get(q("ss:ID"))
        if not sid:
            continue
        raw[sid] = (st.get(q("ss:Parent")), _style_props(st, report))
    out: dict[str, dict[str, Any] | None] = {}

    def resolve(sid: str, depth: int = 0) -> dict[str, Any]:
        parent, props = raw.get(sid, (None, {}))
        base = resolve(parent, depth + 1) if parent and parent in raw and depth < 10 else {}
        return {**base, **props}

    default = resolve("Default") if "Default" in raw else {}
    for sid in raw:
        merged = resolve(sid)
        # Lo que solo repite el estilo «Normal» del archivo no es formato propio de la celda.
        own = {k: v for k, v in merged.items() if default.get(k) != v or sid == "Default"}
        try:
            out[sid] = validate_style(own) if sid != "Default" else None
        except ValueError:
            out[sid] = None
    return out


def _style_props(st: ElementTree.Element, report: Report) -> dict[str, Any]:
    p: dict[str, Any] = {}
    al = st.find(q("ss:Alignment"))
    if al is not None:
        h = (al.get(q("ss:Horizontal")) or "").lower()
        if h in ("left", "center", "right", "justify"):
            p["ha"] = h
        elif h in ("centeracrossselection", "distributed"):
            p["ha"] = "center"
        v = (al.get(q("ss:Vertical")) or "").lower()
        if v in ("top", "bottom"):
            p["va"] = v
        elif v == "center":
            p["va"] = "middle"
        if al.get(q("ss:WrapText")) == "1":
            p["wr"] = True
        if (al.get(q("ss:Indent")) or "0").isdigit() and int(al.get(q("ss:Indent")) or 0):
            p["ind"] = min(int(al.get(q("ss:Indent")) or 0), 15)
        try:
            rotate = round(float(al.get(q("ss:Rotate")) or 0))
        except ValueError:
            rotate = 0
        if al.get(q("ss:VerticalText")) == "1":
            p["vt"] = True
        elif -90 <= rotate <= 90 and rotate:
            p["rot"] = rotate
        elif rotate:
            report.warn("rotation")
        if al.get(q("ss:ShrinkToFit")) == "1":
            p["sh"] = True
    font = st.find(q("ss:Font"))
    if font is not None:
        family = font.get(q("ss:FontName"))
        if family:
            match = next((f for f in FONTS if f.lower() == family.lower()), None)
            if match:
                p["ff"] = match
            else:
                report.warn("fonts", item=family[:40])
        size = font.get(q("ss:Size"))
        try:
            if size:
                p["fs"] = min(max(round(float(size)), 6), 72)
        except ValueError:
            pass
        if font.get(q("ss:Bold")) == "1":
            p["b"] = True
        if font.get(q("ss:Italic")) == "1":
            p["i"] = True
        u = (font.get(q("ss:Underline")) or "").lower()
        if u in ("single", "singleaccounting"):
            p["u"] = "single"
        elif u in ("double", "doubleaccounting"):
            p["u"] = "double"
        if font.get(q("ss:StrikeThrough")) == "1":
            p["s"] = True
        color = font.get(q("ss:Color"))
        if color and _HEX.match(color) and color.upper() != "#000000":
            p["fc"] = color.upper()
        position = (font.get(q("ss:VerticalAlign")) or "").lower()
        if position in ("superscript", "subscript"):
            p["ts"] = "super" if position == "superscript" else "sub"
    interior = st.find(q("ss:Interior"))
    if interior is not None:
        color = interior.get(q("ss:Color"))
        if color and _HEX.match(color) and (interior.get(q("ss:Pattern")) or "Solid") != "None":
            p["bg"] = color.upper()
    borders = st.find(q("ss:Borders"))
    for b in borders if borders is not None else []:
        pos = (b.get(q("ss:Position")) or "").lower()
        key = {"top": "bt", "bottom": "bb", "left": "bl", "right": "br"}.get(pos)
        line = (b.get(q("ss:LineStyle")) or "continuous").lower()
        if not key or line == "none":
            continue
        weight = int(b.get(q("ss:Weight")) or 1)
        kind = _BORDER_IN.get(line, "thin")
        if kind == "thin":
            kind = "thick" if weight >= 3 else "medium" if weight == 2 else "thin"
        color = b.get(q("ss:Color")) or "#000000"
        p[key] = {"s": kind, "c": color.upper() if _HEX.match(color) else "#000000"}
    nf = st.find(q("ss:NumberFormat"))
    if nf is not None:
        code = nf.get(q("ss:Format")) or ""
        mapped = _FORMAT_NAMES.get(code.lower(), code)
        if code.lower() in ("yes/no", "true/false", "on/off"):
            report.warn("number_formats", item=code)
        elif mapped and mapped != "General" and len(mapped) <= 64:
            p["nf"] = mapped
    return p


def _int_attr(el: ElementTree.Element, name: str, default: int = 0) -> int:
    raw = el.get(q(name))
    if raw is None:
        return default
    n = _float(raw)
    return int(n) if abs(n) < 10**9 else default


def _read_sheet(ws: ElementTree.Element, styles: dict[str, dict[str, Any] | None], report: Report) -> SheetData:
    name = ws.get(q("ss:Name")) or "Hoja"
    out = SheetData(name=name)
    table = ws.find(q("ss:Table"))
    options = ws.find(q("x:WorksheetOptions"))
    if options is not None:
        visible = options.findtext(q("x:Visible")) or ""
        out.hidden = visible in ("SheetHidden", "SheetVeryHidden")
        if options.find(q("x:FreezePanes")) is not None:
            out.frozen_rows = min(max(_int_text(options, "x:SplitHorizontal"), 0), 500)
            out.frozen_cols = min(max(_int_text(options, "x:SplitVertical"), 0), 100)
        if (
            options.find(q("x:ProtectContents")) is not None
            and (options.findtext(q("x:ProtectContents")) or "").lower() != "false"
        ):
            report.warn("protection", name)
    for tag, code in (
        ("x:DataValidation", "validations"),
        ("x:ConditionalFormatting", "conditional_formats"),
        ("x:AutoFilter", "filters"),
    ):
        found = ws.findall(q(tag))
        report.warn(code, name, len(found))
    if table is None:
        return out
    default_style = table.get(q("ss:StyleID"))
    # Sin ss:Index, cada columna, fila o celda va después de la anterior (y de las que esta repite con ss:Span).
    end = -1
    hidden_cols: list[int] = []
    for column in table.findall(q("ss:Column")):
        start = _int_attr(column, "ss:Index", end + 2) - 1
        end = start + max(_int_attr(column, "ss:Span", 0), 0)
        width = column.get(q("ss:Width"))
        for c in range(max(start, 0), min(end + 1, MAX_COLS)):
            if width:
                px = round(_float(width) * _PX_PER_PT)
                if 4 <= px <= 2000 and px != DEFAULT_COL_PX:
                    out.col_widths[str(c)] = px
            if column.get(q("ss:Hidden")) == "1":
                hidden_cols.append(c)
    out.hidden_cols = ranges(hidden_cols)
    end, max_r, max_c = -1, -1, -1
    hidden_rows: list[int] = []
    for row in table.findall(q("ss:Row")):
        r = _int_attr(row, "ss:Index", end + 2) - 1
        end = r + max(_int_attr(row, "ss:Span", 0), 0)
        if end >= MAX_ROWS or r < 0:
            raise ApiError(422, "import.too_many_rows", "El archivo tiene demasiadas filas.")
        if row.get(q("ss:Hidden")) == "1":
            hidden_rows.extend(range(r, min(end, r + 100_000) + 1))
        height = row.get(q("ss:Height"))
        if height and row.get(q("ss:AutoFitHeight")) != "1":
            px = round(_float(height) * _PX_PER_PT)
            if 4 <= px <= 800 and px != DEFAULT_ROW_PX:
                for rr in range(r, min(end, r + MAX_ROW_HEIGHTS) + 1):
                    if len(out.row_heights) < MAX_ROW_HEIGHTS:
                        out.row_heights[str(rr)] = px
        c = -1
        for cell in row.findall(q("ss:Cell")):
            c = _int_attr(cell, "ss:Index", c + 2) - 1
            if c >= MAX_COLS or c < 0:
                raise ApiError(422, "import.too_many_columns", "El archivo tiene demasiadas columnas.")
            across, down = _int_attr(cell, "ss:MergeAcross"), _int_attr(cell, "ss:MergeDown")
            if across > 0 or down > 0:
                out.merges.append([r, c, min(r + max(down, 0), MAX_ROWS - 1), min(c + max(across, 0), MAX_COLS - 1)])
            style = styles.get(cell.get(q("ss:StyleID")) or default_style or "")
            if href := cell.get(q("ss:HRef")):
                lk = links.from_file(href, None, cell.get(q("ss:HRefScreenTip")))
                if lk is None:
                    report.warn("hyperlinks", name)  # un archivo de la computadora o un programa: queda el texto
                else:
                    style = {**(style or {}), "lk": lk}
            content = _cell(cell, style, (r, c), name, report)
            if content is not None:
                out.cells[(r, c)] = content
                if is_formula(content[0]):
                    out.cached[(r, c)] = content[1]
                max_r, max_c = max(max_r, r), max(max_c, c)
                if len(out.cells) > MAX_SHEET_CELLS:
                    raise ApiError(
                        422, "import.too_many_cells", "Una hoja tiene demasiadas celdas.", {"limit": MAX_SHEET_CELLS}
                    )
            c += max(across, 0)
            if cell.find(q("ss:Comment")) is not None:
                report.warn("comments", name)
    out.hidden_rows = ranges(hidden_rows)
    out.row_count = min(MAX_ROWS, max(1000, max_r + 1, out.frozen_rows + 1))
    out.col_count = min(MAX_COLS, max(26, max_c + 1, out.frozen_cols + 1))
    return out


def _float(text: str) -> float:
    try:
        n = float(text)
    except ValueError:
        return 0.0
    return n if math.isfinite(n) else 0.0


def _int_text(el: ElementTree.Element, tag: str) -> int:
    try:
        return int(el.findtext(q(tag)) or 0)
    except ValueError:
        return 0


def _cell(
    cell: ElementTree.Element, style: dict[str, Any] | None, key: tuple[int, int], sheet: str, report: Report
) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None] | None:
    data = cell.find(q("ss:Data"))
    value: dict[str, Any] | None = None
    if data is not None:
        kind = data.get(q("ss:Type")) or "String"
        text = "".join(data.itertext())
        value = _value(kind, text)
        if kind == "DateTime" and value is not None and not (style or {}).get("nf"):
            style = {**(style or {}), "nf": "dd/mm/yyyy" if float(value["v"]).is_integer() else "dd/mm/yyyy hh:mm"}
    formula = cell.get(q("ss:Formula"))
    if formula and formula.startswith("="):
        if "[" in formula.replace("R[", "").replace("C[", ""):
            report.warn("external_links", sheet, item=col_letters(key[1]) + str(key[0] + 1))
        a1 = from_excel(from_r1c1(formula, key[0], key[1]))
        return a1, value, style
    if value is None:
        return (None, None, style) if style else None
    return input_for(value, (style or {}).get("nf")), value, style


def _value(kind: str, text: str) -> dict[str, Any] | None:
    if kind == "Number":
        try:
            n = float(text)
        except ValueError:
            return {"t": "s", "v": text}
        return {"t": "n", "v": n} if math.isfinite(n) else {"t": "e", "v": "#NUM!"}
    if kind == "Boolean":
        return {"t": "b", "v": text.strip() in ("1", "true", "TRUE")}
    if kind == "Error":
        code = text.strip().upper()
        return {"t": "e", "v": code if code in values.ERRORS else "#VALUE!"}
    if kind == "DateTime":
        try:
            moment = datetime.fromisoformat(text.strip().rstrip("Z"))
        except ValueError:
            return {"t": "s", "v": text}
        return {"t": "n", "v": xl.datetime_serial(moment)}
    return {"t": "s", "v": text[: values.MAX_INPUT]} if text != "" else None
