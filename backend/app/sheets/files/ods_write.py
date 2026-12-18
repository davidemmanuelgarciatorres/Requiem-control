"""Escritura de un libro de REQUIEM como ODS (OpenDocument, el formato de LibreOffice).

El XML se escribe como texto, fila por fila (un árbol en memoria con un millón de celdas sería enorme). Se
conservan valores (fechas y horas como tales), fórmulas en OpenFormula con su resultado, formatos (fuente, colores,
relleno, alineación, ajuste, sangría, bordes y formatos numéricos), combinadas, anchos y altos, filas y columnas
ocultas, inmovilizado, color de pestaña, hojas ocultas, el filtro automático (`odf_filter.py`), la validación de datos
(`odf_validations.py`) y el formato condicional (`odf_condformats.py`, con sus estilos con nombre en styles.xml).
"""

import bisect
import io
import itertools
import json
import math
import re
import zipfile
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from app.sheets import cell_styles, condformat, filtering, ranged, validation, values
from app.sheets import outline as ol
from app.sheets import tables as tbl
from app.sheets.calc import numfmt
from app.sheets.calc.lexer import is_formula
from app.sheets.display import display
from app.sheets.files import odf_cell_styles, odf_condformats, odf_drawings, odf_filter, odf_links, odf_validations
from app.sheets.files.autofilter import merge_spans
from app.sheets.files.odf_formulas import odf_sheet, to_odf
from app.sheets.files.odf_numfmt import odf_number_styles
from app.sheets.files.validations import Unsupported
from app.sheets.files.xlsx_write import SheetRows
from app.sheets.refs import a1

DEFAULT_COL_PX = 100
DEFAULT_ROW_PX = 24
MIMETYPE = "application/vnd.oasis.opendocument.spreadsheet"
_NAMESPACES = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
    'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" '
    'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:of="urn:oasis:names:tc:opendocument:xmlns:of:1.2" '
    'xmlns:calcext="urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0" '
    'xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0" '
    'xmlns:tableooo="http://openoffice.org/2009/table" '
    'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0" '
    'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:xlink="http://www.w3.org/1999/xlink"'
)
_BORDER_WIDTH = {"thin": "0.74pt", "medium": "1.76pt", "thick": "2.49pt", "dashed": "0.74pt", "dotted": "0.74pt"}
_ALIGN = {"left": "start", "center": "center", "right": "end", "justify": "justify"}
_ONLY_RANGE = re.compile(r"^of:=\[([^\]]+)\]$")  # la fórmula es solo un rango: [$Hoja.$A$1:.$B$2]
# Como Excel (y como guarda LibreOffice un libro de Excel): comparaciones sin distinguir mayúsculas y comodines `*` `?`
# en vez de expresiones regulares, en las fórmulas (CONTAR.SI, BUSCARV…) y en los filtros. Sin esto, ODS supone lo
# contrario.
_CALCULATION = (
    '<table:calculation-settings table:case-sensitive="false" table:automatic-find-labels="false" '
    'table:use-regular-expressions="false" table:use-wildcards="true"/>'
)


def _inches(px: float) -> str:
    return f"{px / 96:.4f}in"


def paragraphs(text: str, link: dict[str, Any] | None = None) -> str:
    """Texto → <text:p> (los espacios repetidos, tabuladores y saltos de línea se escriben como pide ODF). Con un
    hipervínculo, el texto de cada párrafo va dentro de `<text:a>`, como lo guarda LibreOffice."""
    out = []
    for line in text.split("\n"):
        parts: list[str] = []
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "\t":
                parts.append("<text:tab/>")
                i += 1
            elif ch == " ":
                j = i
                while j < len(line) and line[j] == " ":
                    j += 1
                run = j - i
                lone = run == 1 and i > 0 and j < len(line)  # un espacio entre palabras va tal cual
                parts.append(" " if lone else f'<text:s text:c="{run}"/>' if run > 1 else "<text:s/>")
                i = j
            else:
                j = i
                while j < len(line) and line[j] not in " \t":
                    j += 1
                parts.append(escape(line[i:j]))
                i = j
        body = "".join(parts)
        if link:
            body = f"<text:a {odf_links.anchor_attrs(link)}>{body}</text:a>"
        out.append(f"<text:p>{body}</text:p>")
    return "".join(out)


def style_body(st: dict[str, Any]) -> str:
    """Las propiedades de un estilo de celda (relleno, ajuste, bordes, alineación, sangría y fuente). Un «no» explícito
    (sin negrita, sin cursiva, sin tachado, como en el formato condicional) también se escribe."""
    cell_props = []
    if st.get("bg"):
        cell_props.append(f'fo:background-color="{st["bg"]}"')
    if st.get("wr"):
        cell_props.append('fo:wrap-option="wrap"')
    if st.get("va"):
        cell_props.append(f'style:vertical-align="{st["va"]}"')
    for key, side in (("bt", "top"), ("bb", "bottom"), ("bl", "left"), ("br", "right")):
        if (b := st.get(key)) == "none":  # anula el borde de un estilo de celda
            cell_props.append(f'fo:border-{side}="none"')
        elif b:
            kind = b.get("s", "thin")
            line = (
                "double"
                if kind == "double"
                else "dashed"
                if kind == "dashed"
                else "dotted"
                if kind == "dotted"
                else "solid"
            )
            if kind == "double":  # con el grosor de cada línea (sin él, LibreOffice la guarda en XLSX como fina)
                cell_props.append(
                    f'fo:border-{side}="0.0244in double {b.get("c", "#000000")}" '
                    f'style:border-line-width-{side}="0.0071in 0.0102in 0.0071in"'
                )
                continue
            cell_props.append(f'fo:border-{side}="{_BORDER_WIDTH.get(kind, "2.01pt")} {line} {b.get("c", "#000000")}"')
    if st.get("ha"):
        cell_props.append('style:text-align-source="fix"')
    if st.get("vt"):
        cell_props.append('style:direction="ttb"')
    elif rot := st.get("rot"):
        cell_props.append(f'style:rotation-angle="{rot % 360}" style:rotation-align="none"')
    if st.get("sh"):
        cell_props.append('style:shrink-to-fit="true"')
    para = []
    if st.get("ha"):
        para.append(f'fo:text-align="{_ALIGN[st["ha"]]}"')
    if st.get("ind"):
        para.append(f'fo:margin-left="{_inches(int(st["ind"]) * 12)}"')
    text = []
    if st.get("b") is not None:
        weight = "bold" if st["b"] else "normal"
        text.append(
            f'fo:font-weight="{weight}" style:font-weight-asian="{weight}" style:font-weight-complex="{weight}"'
        )
    if st.get("i") is not None:
        posture = "italic" if st["i"] else "normal"
        text.append(
            f'fo:font-style="{posture}" style:font-style-asian="{posture}" style:font-style-complex="{posture}"'
        )
    if st.get("u"):
        text.append(
            'style:text-underline-style="solid" style:text-underline-width="auto" '
            'style:text-underline-color="font-color"'
        )
        if st["u"] == "double":
            text.append('style:text-underline-type="double"')
    if st.get("s") is not None:
        text.append(f'style:text-line-through-style="{"solid" if st["s"] else "none"}"')
    if st.get("fc") == odf_cell_styles.WINDOW:  # automático (anula el color de un estilo de celda)
        text.append('style:use-window-font-color="true"')
    elif st.get("fc"):
        text.append(f'fo:color="{st["fc"]}"')
    if st.get("fs"):
        text.append(f'fo:font-size="{int(st["fs"])}pt"')
    if st.get("ff"):
        text.append(f"fo:font-family={quoteattr(st['ff'])}")
    if st.get("ts"):
        text.append(f'style:text-position="{st["ts"]} 58%"')
    body = ""
    if cell_props:
        body += f"<style:table-cell-properties {' '.join(cell_props)}/>"
    if para:
        body += f"<style:paragraph-properties {' '.join(para)}/>"
    if text:
        body += f"<style:text-properties {' '.join(text)}/>"
    return body


class _CondStyles:
    """Los estilos con nombre (styles.xml): los del formato condicional (LibreOffice los busca por nombre entre estos,
    no entre los automáticos) y los estilos de celda integrados que se usan. Sus formatos de número también van ahí."""

    def __init__(self) -> None:
        self.names: dict[str, str] = {}
        self.numbers: dict[str, str | None] = {}
        self.cell_styles: dict[str, str] = {}
        self.xml: list[str] = []

    def cell_style(self, cn: str) -> str:
        """El estilo con nombre de un estilo de celda (como los que crea LibreOffice al abrir un XLSX)."""
        if cn not in self.cell_styles:
            name = self.cell_styles[cn] = odf_cell_styles.style_name(cn)
            look = dict(cell_styles.BY_NAME[cn].look)
            attrs = (
                f'style:name="{name}" style:display-name={quoteattr(odf_cell_styles.PREFIX + cn)} '
                'style:family="table-cell" style:parent-style-name="Default"'
            )
            if (code := look.get("nf")) and (data := self.number(code)):
                attrs += f' style:data-style-name="{data}"'
            self.xml.append(f"<style:style {attrs}>{style_body(look)}</style:style>")
        return self.cell_styles[cn]

    def name(self, st: dict[str, Any]) -> str:
        key = json.dumps(st, sort_keys=True)
        if key not in self.names:
            name = f"Condicional{len(self.names) + 1}"
            self.names[key] = name
            attrs = f'style:name="{name}" style:family="table-cell" style:parent-style-name="Default"'
            if (code := st.get("nf")) and (data := self.number(code)):
                attrs += f' style:data-style-name="{data}"'
            self.xml.append(f"<style:style {attrs}>{style_body(st)}</style:style>")
        return self.names[key]

    def number(self, code: str) -> str | None:
        if code not in self.numbers:
            name = f"NC{len(self.numbers) + 1}"
            xml = odf_number_styles(code, name)
            self.numbers[code] = name if xml else None
            if xml:
                self.xml.insert(0, xml)
        return self.numbers[code]


class _Styles:
    """Estilos automáticos (celdas, números, columnas, filas, tablas), sin repetir los iguales."""

    def __init__(self, named: _CondStyles) -> None:
        self.named = named
        self.cells: dict[str, str] = {}
        self.numbers: dict[str, str | None] = {}
        self.columns: dict[int, str] = {}
        self.rows: dict[tuple[int, bool], str] = {}
        self.tables: dict[tuple[bool, str | None], str] = {}
        self.xml: list[str] = []

    def general(self) -> str:
        """El formato General (el «Estándar» de LibreOffice), para anular el número de un estilo de celda."""
        if "General" not in self.numbers:
            self.numbers["General"] = "NG"
            self.xml.insert(
                0,
                '<number:number-style style:name="NG"><number:number number:min-integer-digits="1"/>'
                "</number:number-style>",
            )
        return "NG"

    def number(self, code: str) -> str | None:
        if code not in self.numbers:
            name = f"N{len(self.numbers) + 1}"
            xml = odf_number_styles(code, name)
            self.numbers[code] = name if xml else None
            if xml:
                self.xml.insert(0, xml)  # los estilos de número van antes de los de celda que los usan
        return self.numbers[code]

    def cell(self, st: dict[str, Any]) -> str:
        key = json.dumps(st, sort_keys=True)
        if key in self.cells:
            return self.cells[key]
        name = f"ce{len(self.cells) + 1}"
        self.cells[key] = name
        parent, own = "Default", st
        cn = st.get("cn")
        if isinstance(cn, str) and cn in cell_styles.BY_NAME:  # hereda del estilo de celda y anula lo que ya no tiene
            parent = self.named.cell_style(cn)
            own = {**st, **odf_cell_styles.resets(cn, st)}
        attrs = f'style:name="{name}" style:family="table-cell" style:parent-style-name="{parent}"'
        inherited = parent != "Default" and st.get("nf") == cell_styles.BY_NAME[str(cn)].look.get("nf")
        if st.get("nf") and not inherited and (data := self.number(st["nf"])):
            attrs += f' style:data-style-name="{data}"'  # (el del estilo de celda se hereda tal cual)
        elif parent != "Default" and not inherited and "nf" in cell_styles.BY_NAME[str(cn)].look:
            attrs += f' style:data-style-name="{self.general()}"'
        body = style_body(own)
        self.xml.append(f"<style:style {attrs}>{body}</style:style>")
        return name

    def column(self, px: int) -> str:
        if px not in self.columns:
            name = f"co{len(self.columns) + 1}"
            self.columns[px] = name
            self.xml.append(
                f'<style:style style:name="{name}" style:family="table-column">'
                f'<style:table-column-properties fo:break-before="auto" style:column-width="{_inches(px)}"/>'
                "</style:style>"
            )
        return self.columns[px]

    def row(self, px: int, custom: bool) -> str:
        key = (px, custom)
        if key not in self.rows:
            name = f"ro{len(self.rows) + 1}"
            self.rows[key] = name
            self.xml.append(
                f'<style:style style:name="{name}" style:family="table-row"><style:table-row-properties '
                f'style:row-height="{_inches(px)}" fo:break-before="auto" '
                f'style:use-optimal-row-height="{"false" if custom else "true"}"/></style:style>'
            )
        return self.rows[key]

    def table(self, hidden: bool, color: str | None) -> str:
        key = (hidden, color)
        if key not in self.tables:
            name = f"ta{len(self.tables) + 1}"
            self.tables[key] = name
            extra = f' tableooo:tab-color="{color}"' if color else ""
            self.xml.append(
                f'<style:style style:name="{name}" style:family="table">'
                f'<style:table-properties table:display="{"false" if hidden else "true"}" '
                f'style:writing-mode="lr-tb"{extra}/></style:style>'
            )
        return self.tables[key]


def _is_date(nf: str | None) -> tuple[bool, bool]:
    """(tiene fecha, solo hora) según el código de formato."""
    if not nf or nf.lower() == "general":
        return False, False
    toks = [t.lower() for k, t in numfmt.tokenize(numfmt.split_sections(nf)[0]) if k == "date"]
    if not toks:
        return False, False
    has_date = any(t[0] in "dy" for t in toks) or any(t[0] == "m" and len(t) >= 3 for t in toks)
    return True, not has_date


def _value_attrs(value: dict[str, Any] | None, nf: str | None) -> str:
    if not value:
        return ""
    t, v = value.get("t"), value.get("v")
    if t == "n":
        n = float(v or 0)
        if not math.isfinite(n):
            return 'office:value-type="string" calcext:value-type="error"'
        dated, only_time = _is_date(nf)
        if dated and only_time and 0 <= n < 1:
            secs = round(n * 86400)
            return (
                'office:value-type="time" '
                f'office:time-value="PT{secs // 3600:02d}H{secs // 60 % 60:02d}M{secs % 60:02d}S" '
                'calcext:value-type="time"'
            )
        if dated and n >= 61:  # antes del 1/3/1900 Excel cuenta un día de más; esas se guardan como número
            when = values.serial_to_datetime(n)
            stamp = when.date().isoformat() if n.is_integer() else when.replace(microsecond=0).isoformat()
            return f'office:value-type="date" office:date-value="{stamp}" calcext:value-type="date"'
        kind = "percentage" if nf and "%" in nf and '"%' not in nf else "float"
        return f'office:value-type="{kind}" office:value="{n!r}" calcext:value-type="{kind}"'
    if t == "b":
        flag = "true" if v else "false"
        return f'office:value-type="boolean" office:boolean-value="{flag}" calcext:value-type="boolean"'
    if t == "e":
        return 'office:value-type="float" office:value="0" calcext:value-type="error"'
    return 'office:value-type="string" calcext:value-type="string"'


def _cell_xml(
    raw: str | None,
    value: dict[str, Any] | None,
    style: dict[str, Any] | None,
    ctx: dict[str, Any],
    span: str,
    extra: str = "",
) -> str:
    styles: _Styles = ctx["styles"]
    attrs = []
    link = (style or {}).get("lk")
    look = {k: v for k, v in (style or {}).items() if k != "lk"}  # el vínculo va en el texto, no en el estilo
    if look:
        attrs.append(f'table:style-name="{styles.cell(look)}"')
    nf = look.get("nf")
    text = ""
    if raw is not None and is_formula(raw):
        odf = to_odf(raw, ctx["decimal"], ctx["sheets"])
        if odf is None:  # fórmula que REQUIEM no puede leer: se guarda como texto
            attrs.append('office:value-type="string" calcext:value-type="string"')
            text = paragraphs(raw)
        else:
            attrs.append(f"table:formula={quoteattr(odf)}")
            attrs.append(_value_attrs(value, nf))
            if value is not None:
                text = paragraphs(display(value, nf, ctx["settings"]), link)
    elif value is not None:
        if value.get("t") == "e":  # un error escrito a mano: como LibreOffice, una fórmula que da ese error
            attrs.append(f"table:formula={quoteattr('of:=' + str(value.get('v')))}")
        attrs.append(_value_attrs(value, nf))
        text = paragraphs(display(value, nf, ctx["settings"]), link)
    attrs.append(span)
    joined = " ".join(a for a in attrs if a)
    text += extra  # imágenes ancladas a la celda (después del texto, como LibreOffice)
    return f"<table:table-cell {joined}>{text}</table:table-cell>" if text else f"<table:table-cell {joined}/>"


def build_ods(
    name: str,
    settings: dict[str, Any],
    sheets: list[SheetRows],
    defined: list[dict[str, Any]] | None = None,
    images: dict[str, bytes] | None = None,
) -> bytes:
    """`images`: los bytes de las imágenes que usan los objetos de dibujo (identificador → archivo)."""
    cond = _CondStyles()
    pictures: dict[str, tuple[bytes, str]] = {}
    styles = _Styles(cond)
    ctx = {
        "styles": styles,
        "cond": cond,
        "decimal": settings.get("decimal", "."),
        "settings": settings,
        "sheets": {s.sheet.name for s in sheets},
        "images": images or {},
        "pictures": pictures,
    }
    named = _named_expressions(sheets, defined or [], ctx)
    checks, marks = _content_validations(sheets, ctx)
    tables = [
        _table(rows, ctx, named.get(str(rows.sheet.id), ""), marks.get(str(rows.sheet.id), [])) for rows in sheets
    ]
    by_id = {str(rows.sheet.id): rows for rows in sheets}
    filters: list[str] = []
    for i, rows in enumerate(sheets):
        if (state := filtering.load(getattr(rows.sheet, "auto_filter", None))) is None:
            continue
        if state.advanced is None:
            filters.append(odf_filter.write_range(rows.sheet.name, i, state, settings))
            continue
        crit = rows if state.advanced.criteria_sheet is None else by_id.get(state.advanced.criteria_sheet)
        where = None if crit is None else (crit.sheet.name, crit.cells)
        filters.append(odf_filter.write_advanced(rows.sheet.name, i, state, rows.cells, where, settings))
    filters += [  # las tablas, con su nombre (el aspecto ya va en las celdas)
        odf_filter.table_range(rows.sheet.name, t)
        for rows in sheets
        for t in tbl.load(getattr(rows.sheet, "tables", None))
    ]
    ranges = f"<table:database-ranges>{''.join(filters)}</table:database-ranges>" if filters else ""
    content = (
        f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {_NAMESPACES} office:version="1.3">'
        f"<office:automatic-styles>{''.join(styles.xml)}</office:automatic-styles>"
        f"<office:body><office:spreadsheet>{_CALCULATION}{checks}{''.join(tables)}{named.get('', '')}{ranges}"
        "</office:spreadsheet></office:body></office:document-content>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), MIMETYPE, compress_type=zipfile.ZIP_STORED)  # primero y sin comprimir
        zf.writestr("content.xml", content)
        zf.writestr("styles.xml", _styles_xml("".join(cond.xml)))
        zf.writestr("meta.xml", _meta_xml(name))
        zf.writestr("settings.xml", _settings_xml(sheets))
        for path, (data, _mime) in sorted(pictures.items()):
            zf.writestr(path, data)
        zf.writestr(
            "META-INF/manifest.xml",
            _MANIFEST.replace("</manifest:manifest>", odf_drawings.manifest_entries(pictures) + "</manifest:manifest>"),
        )
    return buf.getvalue()


def _named_expressions(sheets: list[SheetRows], defined: list[dict[str, Any]], ctx: dict[str, Any]) -> dict[str, str]:
    """`table:named-expressions` del libro (clave "") y de cada hoja (clave: id de la hoja). Un nombre que es solo un
    rango va como `table:named-range` (así lo guarda LibreOffice); cualquier otra fórmula, como `named-expression`."""
    if not sheets:
        return {}
    by_id = {str(rows.sheet.id): rows.sheet.name for rows in sheets}
    groups: dict[str, list[str]] = {}
    for item in defined:
        scope = str(item.get("scope") or "")
        if scope and scope not in by_id:
            continue
        formula = to_odf(str(item["formula"]), ctx["decimal"], ctx["sheets"])
        if formula is None:
            continue
        base = f"{odf_sheet(by_id.get(scope) or sheets[0].sheet.name)}.$A$1"
        attrs = f"table:name={quoteattr(str(item['name']))} table:base-cell-address={quoteattr(base)}"
        only_range = _ONLY_RANGE.match(formula)
        if only_range:
            xml = f"<table:named-range {attrs} table:cell-range-address={quoteattr(only_range.group(1))}/>"
        else:
            xml = f"<table:named-expression {attrs} table:expression={quoteattr(formula)}/>"
        groups.setdefault(scope, []).append(xml)
    return {k: f"<table:named-expressions>{''.join(v)}</table:named-expressions>" for k, v in groups.items()}


Mark = tuple[int, int, int, int, str]  # celdas [fila, columna, fila final, columna final] con la regla de ese nombre


def _content_validations(sheets: list[SheetRows], ctx: dict[str, Any]) -> tuple[str, dict[str, list[Mark]]]:
    """`table:content-validations` (una por regla, como las guarda LibreOffice) y, por hoja, las celdas que nombran
    cada una. Las reglas con una fórmula que no se puede escribir en el archivo se omiten."""
    decimal = str(ctx["decimal"])
    dmy = bool(ctx["settings"].get("dmy", True))
    items: list[str] = []
    marks: dict[str, list[Mark]] = {}
    for rows in sheets:
        s = rows.sheet
        for rule in validation.load(getattr(s, "validations", None)):
            try:
                condition = odf_validations.write_condition(rule, decimal, dmy, ctx["sheets"])
            except Unsupported:
                continue
            name = f"val{len(items) + 1}"
            ar, ac = ranged.anchor(rule)
            attrs = [f"table:name={quoteattr(name)}"]
            if condition is not None:
                attrs.append(f"table:condition={quoteattr(condition)}")
            attrs.append(f'table:allow-empty-cell="{_flag(rule.allow_blank)}"')
            if rule.kind == "list":
                attrs.append(f'table:display-list="{"unsorted" if rule.dropdown else "no"}"')
            attrs.append(f"table:base-cell-address={quoteattr(f'{odf_sheet(s.name)}.{a1(ar, ac)}')}")
            body = ""
            if rule.show_input or rule.input_title or rule.input_message:
                title = f" table:title={quoteattr(rule.input_title)}" if rule.input_title else ""
                text = paragraphs(rule.input_message) if rule.input_message else ""
                body += (
                    f'<table:help-message{title} table:display="{_flag(rule.show_input)}">{text}</table:help-message>'
                )
            title = f" table:title={quoteattr(rule.error_title)}" if rule.error_title else ""
            text = paragraphs(rule.error_message) if rule.error_message else ""
            body += (
                f'<table:error-message{title} table:message-type="{rule.error_style}"'
                f' table:display="{_flag(rule.show_error)}">{text}</table:error-message>'
            )
            items.append(f"<table:content-validation {' '.join(attrs)}>{body}</table:content-validation>")
            for box in ranged.rects(rule):
                marks.setdefault(str(s.id), []).append((box.r0, box.c0, box.r1, box.c1, name))
    xml = f"<table:content-validations>{''.join(items)}</table:content-validations>" if items else ""
    return xml, marks


def _flag(on: bool) -> str:
    return "true" if on else "false"


class _Marks:
    """Las reglas de validación de cada fila de una hoja: tramos de columnas con su nombre. Se consulta fila por fila,
    en orden, como se escribe la hoja."""

    def __init__(self, marks: list[Mark]) -> None:
        self.items = sorted(marks)
        self.bounds = sorted({m[0] for m in marks} | {m[2] + 1 for m in marks})
        self.i = 0
        self.active: list[Mark] = []

    def at(self, r: int) -> list[tuple[int, int, str]]:
        while self.i < len(self.items) and self.items[self.i][0] <= r:
            self.active.append(self.items[self.i])
            self.i += 1
        self.active = [m for m in self.active if m[2] >= r]
        return sorted((m[1], m[3], m[4]) for m in self.active if m[0] <= r)

    def cuts(self, start: int, end: int) -> list[int]:
        """Filas entre `start` y `end` (sin incluirlas) donde empieza o termina alguna regla."""
        return self.bounds[bisect.bisect_right(self.bounds, start) : bisect.bisect_left(self.bounds, end)]


class _Groups:
    """Datos → Agrupar: abre y cierra `table:table-row-group` (o `table:table-column-group`) alrededor de las filas
    (o columnas), anidados como los niveles del esquema. Un grupo contraído lleva `table:display="false"`."""

    def __init__(self, o: ol.Outline, axis: ol.Axis) -> None:
        self.tag = "table:table-row-group" if axis == "row" else "table:table-column-group"
        closed = {(a, n) for a, _, n in ol.closed_groups(o, axis)}
        self.pending = [(a, b, (a, n) in closed) for a, b, n in ol.all_groups(o.spans(axis))]
        self.cuts = sorted({p for a, b, _ in self.pending for p in (a, b + 1)})
        self.last = max((b for _, b, _ in self.pending), default=-1)
        self.open: list[int] = []
        self.i = 0

    def between(self, start: int, end: int) -> list[int]:
        """Dónde empieza o termina un grupo entre `start` y `end` (sin incluirlos): ahí se parte una corrida."""
        return self.cuts[bisect.bisect_right(self.cuts, start) : bisect.bisect_left(self.cuts, end)]

    def before(self, i: int, out: list[str]) -> None:
        """Antes de la fila (o columna) `i`: cierra los grupos que ya terminaron y abre los que empiezan en ella."""
        while self.open and self.open[-1] < i:
            self.open.pop()
            out.append(f"</{self.tag}>")
        while self.i < len(self.pending) and self.pending[self.i][0] <= i:
            _, b, closed = self.pending[self.i]
            self.i += 1
            out.append(f"<{self.tag}" + (' table:display="false"' if closed else "") + ">")
            self.open.append(b)

    def finish(self, out: list[str]) -> None:
        out.extend(f"</{self.tag}>" for _ in self.open)
        self.open = []


def _table(rows: SheetRows, ctx: dict[str, Any], named: str = "", marks: list[Mark] | None = None) -> str:
    s = rows.sheet
    styles: _Styles = ctx["styles"]
    cells: dict[int, list[tuple[int, str | None, dict[str, Any] | None, dict[str, Any] | None]]] = {}
    max_c = 0
    for r, c, raw, value, style in rows.cells:
        cells.setdefault(r, []).append((c, raw, value, style))
        max_c = max(max_c, c)
    widths = {int(k): int(v) for k, v in (s.col_widths or {}).items()}
    hidden_cols = [list(x) for x in s.hidden_cols or []]
    merges = [list(m) for m in s.merges or []]
    marks = marks or []
    outline = ol.load(getattr(s, "outline", None))
    row_groups, col_groups = _Groups(outline, "row"), _Groups(outline, "col")
    ncols = max(
        [
            max_c + 1,
            col_groups.last + 1,
            *[c + 1 for c in widths],
            *[b + 1 for _, b in hidden_cols],
            *[m[3] + 1 for m in merges],
            *[m[3] + 1 for m in marks],
            1,
        ]
    )
    ncols = min(ncols, 16384)
    out = [f'<table:table table:name={quoteattr(s.name)} table:style-name="{styles.table(s.hidden, s.color)}">']
    hidden_by_merge = (
        {
            (r, c)
            for r0, c0, r1, c1 in merges
            for r in range(r0, r1 + 1)
            for c in range(c0, c1 + 1)
            if (r, c) != (r0, c0)
        }
        if sum((m[2] - m[0] + 1) * (m[3] - m[1] + 1) for m in merges) < 100_000
        else set()
    )
    loose, frames = odf_drawings.frames(s, ctx.get("images") or {}, ctx.setdefault("pictures", {}), hidden_by_merge)
    out.append(loose)
    frames_by_row: dict[int, dict[int, str]] = {}
    for (fr, fc), xml in frames.items():
        frames_by_row.setdefault(fr, {})[fc] = xml
        ncols = max(ncols, min(fc + 1, 16384))  # la celda de la imagen tiene que estar en la fila
    # columnas: corridas de igual ancho y visibilidad
    c = 0
    while c < ncols:
        px = widths.get(c, DEFAULT_COL_PX)
        hid = any(a <= c <= b for a, b in hidden_cols)
        end = c + 1
        stop = next(iter(col_groups.between(c, ncols)), ncols)  # una corrida no cruza el borde de un grupo
        while (
            end < stop and widths.get(end, DEFAULT_COL_PX) == px and any(a <= end <= b for a, b in hidden_cols) == hid
        ):
            end += 1
        attrs = f'table:style-name="{styles.column(px)}"'
        if end - c > 1:
            attrs += f' table:number-columns-repeated="{end - c}"'
        if hid:
            attrs += ' table:visibility="collapse"'
        col_groups.before(c, out)
        out.append(f'<table:table-column {attrs} table:default-cell-style-name="Default"/>')
        c = end
    col_groups.finish(out)
    # filas: solo las que tienen algo se escriben una por una; los huecos van como filas repetidas. Las ocultas a mano
    # van como «collapse» y las que oculta el filtro, como «filter» (así LibreOffice las distingue, igual que REQUIEM).
    heights = {int(k): int(v) for k, v in (s.row_heights or {}).items()}
    # Las que ocultan los filtros de las tablas van como ocultas a mano: en ODS una tabla es un rango con nombre, sin
    # filtro (si fueran «filter», LibreOffice no dejaría mostrarlas).
    by_hand = merge_spans(s.hidden_rows or [], filtering.table_spans(s))
    by_filter = merge_spans((s.auto_filter or {}).get("hidden") or [])
    hidden_rows = merge_spans(by_hand, by_filter)
    covered: dict[int, list[tuple[int, int]]] = {}
    tops: dict[tuple[int, int], tuple[int, int]] = {}
    for r0, c0, r1, c1 in merges:
        tops[(r0, c0)] = (r1 - r0 + 1, c1 - c0 + 1)
        for r in range(r0, r1 + 1):
            covered.setdefault(r, []).append((c0 + (1 if r == r0 else 0), c1))
    special = sorted(set(cells) | set(covered) | set(heights) | set(frames_by_row))
    default_row = styles.row(DEFAULT_ROW_PX, False)

    def within(spans: list[list[int]], starts: list[int], r: int) -> bool:
        i = bisect.bisect_right(starts, r) - 1
        return i >= 0 and spans[i][0] <= r <= spans[i][1]

    hand_starts, filter_starts = [a for a, _ in by_hand], [a for a, _ in by_filter]

    def visibility(r: int) -> str:
        if within(by_hand, hand_starts, r):
            return ' table:visibility="collapse"'
        if within(by_filter, filter_starts, r):
            return ' table:visibility="filter"'
        return ""

    checks = _Marks(marks)
    tops_by_row: dict[int, list[int]] = {}
    for r0, c0 in sorted(tops):
        tops_by_row.setdefault(r0, []).append(c0)

    def gap(start: int, end: int) -> None:
        """Filas vacías [start, end): repetidas, partidas donde cambia si están ocultas o qué reglas tienen."""
        points = sorted(
            {
                start,
                end,
                *[a for a, _ in [*by_hand, *by_filter] if start < a < end],
                *[b + 1 for _, b in [*by_hand, *by_filter] if start < b + 1 < end],
                *checks.cuts(start, end),
                *row_groups.between(start, end),
            }
        )
        for a, b in itertools.pairwise(points):
            vis = visibility(a)
            rep = f' table:number-rows-repeated="{b - a}"' if b - a > 1 else ""
            body = _row_cells(a, [], [], {}, ncols, ctx, checks.at(a), [])
            row_groups.before(a, out)
            out.append(f'<table:table-row table:style-name="{default_row}"{rep}{vis}>{body}</table:table-row>')

    cur = 0
    last = max(
        [*special, *[b for _, b in hidden_rows if b < 1_048_576], *[m[2] for m in marks], row_groups.last], default=-1
    )
    for r in special:
        if r > cur:
            gap(cur, r)
        style = styles.row(heights[r], True) if r in heights else default_row
        vis = visibility(r)
        body = _row_cells(
            r,
            cells.get(r, []),
            covered.get(r, []),
            tops,
            ncols,
            ctx,
            checks.at(r),
            tops_by_row.get(r, []),
            frames_by_row.get(r),
        )
        row_groups.before(r, out)
        out.append(f'<table:table-row table:style-name="{style}"{vis}>{body}</table:table-row>')
        cur = r + 1
    if last + 1 > cur:
        gap(cur, last + 1)
    if not special and last < 0:
        gap(0, 1)
    row_groups.finish(out)
    cond: _CondStyles = ctx["cond"]
    rules = condformat.load(getattr(s, "cond_formats", None))
    dmy = bool(ctx["settings"].get("dmy", True))
    formats = odf_condformats.write(rules, s.name, ctx["decimal"], dmy, ctx["sheets"], cond.name) if rules else ""
    out.append(f"{named}{formats}</table:table>")
    return "".join(out)


def _row_cells(
    r: int,
    row: list[tuple[int, str | None, dict[str, Any] | None, dict[str, Any] | None]],
    covered: list[tuple[int, int]],
    tops: dict[tuple[int, int], tuple[int, int]],
    ncols: int,
    ctx: dict[str, Any],
    checks: list[tuple[int, int, str]] | None = None,
    row_tops: list[int] | None = None,
    frames: dict[int, str] | None = None,
) -> str:
    """Las celdas de una fila. `checks`: tramos de columnas con regla de validación (se nombra en cada celda);
    `row_tops`: columnas donde empieza una combinada en esta fila; `frames`: imágenes ancladas a cada columna."""
    frames = frames or {}
    by_col = {c: (raw, value, style) for c, raw, value, style in row}
    for c in frames:
        by_col.setdefault(c, (None, None, None))
    cover: set[int] = set()
    for a, b in covered:
        cover.update(range(a, b + 1))
    checks = checks or []
    starts = [m[0] for m in checks]
    # Columnas donde algo cambia: ahí termina una corrida de celdas vacías iguales.
    events = sorted({*by_col, *cover, *(row_tops or []), *[m[0] for m in checks], *[m[1] + 1 for m in checks], ncols})

    def check(c: int) -> str:
        i = bisect.bisect_right(starts, c) - 1
        if i >= 0 and checks[i][1] >= c:
            return f" table:content-validation-name={quoteattr(checks[i][2])}"
        return ""

    out: list[str] = []
    c = 0
    while c < ncols:
        name = check(c)
        if c in cover:
            end = c
            while end + 1 < ncols and end + 1 in cover and end + 1 not in by_col and check(end + 1) == name:
                end += 1
            rep = f' table:number-columns-repeated="{end - c + 1}"' if end > c else ""
            out.append(f"<table:covered-table-cell{rep}{name}/>")
            c = end + 1
            continue
        span = ""
        if (r, c) in tops:
            rows_n, cols_n = tops[(r, c)]
            span = f'table:number-columns-spanned="{cols_n}" table:number-rows-spanned="{rows_n}"'
        if c in by_col or span:
            raw, value, style = by_col.get(c, (None, None, None))
            out.append(_cell_xml(raw, value, style, ctx, (span + name).strip(), frames.get(c, "")))
            c += 1
            continue
        end = min(events[bisect.bisect_right(events, c)], ncols) - 1  # hasta antes del siguiente cambio
        rep = f' table:number-columns-repeated="{end - c + 1}"' if end > c else ""
        out.append(f"<table:table-cell{rep}{name}/>")
        c = end + 1
    return "".join(out)


def _styles_xml(extra: str = "") -> str:
    """styles.xml: el estilo predeterminado, «Default» y `extra` (los estilos con nombre del formato condicional)."""
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {_NAMESPACES} office:version="1.3">'
        "<office:styles>"
        '<style:default-style style:family="table-cell"><style:paragraph-properties style:tab-stop-distance="0.5in"/>'
        '<style:text-properties fo:font-family="Arial" fo:font-size="10pt"/></style:default-style>'
        f'<style:style style:name="Default" style:family="table-cell"/>{extra}'
        "</office:styles></office:document-styles>"
    )


def _meta_xml(name: str) -> str:
    now = datetime.now(UTC).replace(microsecond=0, tzinfo=None).isoformat()
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><office:document-meta {_NAMESPACES} office:version="1.3"><office:meta>'
        f"<meta:generator>REQUIEM Control</meta:generator><dc:title>{escape(name)}</dc:title>"
        f"<meta:creation-date>{now}</meta:creation-date></office:meta></office:document-meta>"
    )


def _settings_xml(sheets: Iterable[SheetRows]) -> str:
    entries = []
    for rows in sheets:
        s = rows.sheet
        if not (s.frozen_rows or s.frozen_cols):
            continue
        items = {
            "HorizontalSplitMode": ("short", 2 if s.frozen_cols else 0),
            "VerticalSplitMode": ("short", 2 if s.frozen_rows else 0),
            "HorizontalSplitPosition": ("int", s.frozen_cols),
            "VerticalSplitPosition": ("int", s.frozen_rows),
            "ActiveSplitRange": ("short", 2),
            "PositionLeft": ("int", 0),
            "PositionRight": ("int", s.frozen_cols),
            "PositionTop": ("int", 0),
            "PositionBottom": ("int", s.frozen_rows),
        }
        body = "".join(
            f'<config:config-item config:name="{k}" config:type="{t}">{v}</config:config-item>'
            for k, (t, v) in items.items()
        )
        entries.append(
            f"<config:config-item-map-entry config:name={quoteattr(s.name)}>{body}</config:config-item-map-entry>"
        )
    tables = (
        f'<config:config-item-map-named config:name="Tables">{"".join(entries)}</config:config-item-map-named>'
        if entries
        else ""
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><office:document-settings {_NAMESPACES} office:version="1.3">'
        '<office:settings><config:config-item-set config:name="ooo:view-settings">'
        '<config:config-item-map-indexed config:name="Views"><config:config-item-map-entry>'
        '<config:config-item config:name="ViewId" config:type="string">view1</config:config-item>'
        f"{tables}</config:config-item-map-entry></config:config-item-map-indexed>"
        "</config:config-item-set></office:settings></office:document-settings>"
    )


_MANIFEST = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
    f'<manifest:file-entry manifest:full-path="/" manifest:version="1.3" manifest:media-type="{MIMETYPE}"/>'
    '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
    '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
    '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>'
    '<manifest:file-entry manifest:full-path="settings.xml" manifest:media-type="text/xml"/>'
    "</manifest:manifest>"
)
