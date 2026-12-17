"""Exportar una hoja como página web (HTML): una tabla con lo que se ve, con formato, combinadas, anchos y altos.

Es un documento independiente, sin scripts ni recursos externos. Todo el texto se escapa; los colores y fuentes
vienen de formatos ya validados. Las filas y columnas ocultas no se incluyen. Se ve como una hoja clara (texto negro
sobre blanco), igual que al imprimir.
"""

from html import escape
from typing import Any

from app.models import WorkbookSheet
from app.sheets import links
from app.sheets.display import display
from app.sheets.files.table import SheetTable

DEFAULT_COL_PX = 100  # frontend/src/features/spreadsheet/layout.ts
DEFAULT_ROW_PX = 24
_BORDER = {
    "thin": "1px solid",
    "medium": "2px solid",
    "thick": "3px solid",
    "dashed": "1px dashed",
    "dotted": "1px dotted",
    "double": "3px double",
}
_VALIGN = {"top": "top", "middle": "middle", "bottom": "bottom"}


def _hidden(spans: list[list[int]] | None, i: int) -> bool:
    return any(a <= i <= b for a, b in spans or [])


def _css(style: dict[str, Any] | None, value: dict[str, Any] | None) -> str:
    st = style or {}
    out: list[str] = []
    if st.get("b"):
        out.append("font-weight:700")
    if st.get("i"):
        out.append("font-style:italic")
    deco = [x for x in (("underline" if st.get("u") else ""), ("line-through" if st.get("s") else "")) if x]
    if deco:
        out.append("text-decoration:" + " ".join(deco))
    if st.get("u") == "double":
        out.append("text-decoration-style:double")
    if st.get("ff"):
        out.append(f"font-family:'{st['ff']}',sans-serif")
    if st.get("fs"):
        out.append(f"font-size:{int(st['fs'])}pt")
    if st.get("fc"):
        out.append(f"color:{st['fc']}")
    if st.get("bg"):
        out.append(f"background:{st['bg']}")
    t = (value or {}).get("t")
    align = st.get("ha") or ("right" if t == "n" else "center" if t in ("b", "e") else None)
    if align:
        out.append(f"text-align:{align}")
    if st.get("va") in _VALIGN:
        out.append(f"vertical-align:{_VALIGN[st['va']]}")
    if st.get("wr"):
        out.append("white-space:pre-wrap")
    if st.get("ind"):
        out.append(f"padding-left:{4 + int(st['ind']) * 12}px")
    if st.get("vt"):
        out.append("writing-mode:vertical-rl;text-orientation:upright")
    for key, side in (("bt", "top"), ("bb", "bottom"), ("bl", "left"), ("br", "right")):
        b = st.get(key)
        if isinstance(b, dict):
            out.append(f"border-{side}:{_BORDER.get(str(b.get('s')), '1px solid')} {b.get('c', '#000000')}")
    return ";".join(out)


def _inner(html: str, style: dict[str, Any] | None) -> str:
    """El texto de la celda con subíndice o superíndice y girado (el texto vertical va en el estilo de la celda)."""
    st = style or {}
    if not html:
        return html
    if st.get("ts") in ("sub", "super"):
        tag = "sup" if st["ts"] == "super" else "sub"
        html = f"<{tag}>{html}</{tag}>"
    if st.get("rot") and not st.get("vt"):
        html = f'<span style="display:inline-block;transform:rotate({-int(st["rot"])}deg)">{html}</span>'
    if (lk := st.get("lk")) and (href := links.address(str(lk.get("u") or ""))):  # solo las direcciones seguras
        tip = f' title="{escape(str(lk["t"]))}"' if lk.get("t") else ""
        html = f'<a href="{escape(href)}"{tip} rel="noopener noreferrer">{html}</a>'
    return html


def build_html(book: str, sheet: WorkbookSheet, table: SheetTable, settings: dict[str, Any]) -> bytes:
    merges = {(m[0], m[1]): m for m in sheet.merges or []}
    covered = {
        (r, c)
        for m in sheet.merges or []
        for r in range(m[0], m[2] + 1)
        for c in range(m[1], m[3] + 1)
        if (r, c) != (m[0], m[1])
    }
    # La tabla cubre completas las combinadas que empiezan dentro del rango con datos.
    inside = [m for m in sheet.merges or [] if m[0] < table.rows and m[1] < table.cols]
    ncols = max([table.cols, *[m[3] + 1 for m in inside]])
    nrows = max([table.rows, *[m[2] + 1 for m in inside]])
    cols = [c for c in range(ncols) if not _hidden(sheet.hidden_cols, c)]
    rows = [r for r in range(nrows) if not _hidden(sheet.hidden_rows, r)]
    widths = sheet.col_widths or {}
    heights = sheet.row_heights or {}
    title = escape(f"{book} — {table.name}")
    lang = "en" if str(settings.get("locale", "")).startswith("en") else "es"
    out = [
        f'<!DOCTYPE html>\n<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n<title>{title}</title>',
        '<meta name="generator" content="REQUIEM Control">',
        "<style>",
        "body{margin:16px;font-family:Calibri,Arial,sans-serif;font-size:10pt;color:#000;background:#fff}",
        "table{border-collapse:collapse;table-layout:fixed}",
        "td{border:1px solid #d9d9d9;padding:2px 4px;vertical-align:bottom;white-space:nowrap;overflow:hidden}",
        "caption{text-align:left;font-weight:700;padding:4px 0}",
        "</style>\n</head>\n<body>",
        f"<table>\n<caption>{escape(table.name)}</caption>",
        "<colgroup>"
        + "".join(f'<col style="width:{int(widths.get(str(c), DEFAULT_COL_PX))}px">' for c in cols)
        + "</colgroup>",
    ]
    visible_cols = set(cols)
    visible_rows = set(rows)
    for r in rows:
        cells: list[str] = []
        for c in cols:
            if (r, c) in covered:
                continue
            raw, value, style = table.cells.get((r, c), (None, None, None))
            attrs = ""
            m = merges.get((r, c))
            if m:
                span_c = sum(1 for x in range(m[1], m[3] + 1) if x in visible_cols)
                span_r = sum(1 for x in range(m[0], m[2] + 1) if x in visible_rows)
                attrs += f' colspan="{span_c}"' if span_c > 1 else ""
                attrs += f' rowspan="{span_r}"' if span_r > 1 else ""
            css = _css(style, value)
            attrs += f' style="{escape(css)}"' if css else ""
            text = display(value, (style or {}).get("nf"), settings) if raw is not None else ""
            cells.append(f"<td{attrs}>{_inner(escape(text).replace(chr(10), '<br>'), style)}</td>")
        height = int(heights.get(str(r), DEFAULT_ROW_PX))
        out.append(f'<tr style="height:{height}px">' + "".join(cells) + "</tr>")
    out.append("</table>\n</body>\n</html>\n")
    return "\n".join(out).encode("utf-8")
