"""Hipervínculos en ODS, como los guarda LibreOffice: el texto de la celda dentro de `<text:a xlink:href="…">`.

Un lugar de este libro va con `#` y la hoja separada con punto (`#'Mi hoja'.B3`, `#Hoja2.A1:B4`); un nombre definido,
`#Ventas`. Excel y REQUIEM escriben `'Mi hoja'!B3`. LibreOffice no guarda la información en pantalla en el ODS
(`office:title` se lee y se escribe igual, por si otra aplicación la usa).
"""

import re
from typing import Any
from xml.sax.saxutils import quoteattr

from app.sheets import links

_ODF_PLACE = re.compile(
    r"^(?P<sheet>'(?:[^']|'')+'|[^.:']+)\.(?P<a>\$?[A-Za-z]{1,3}\$?\d+)"
    r"(?::(?:(?:'(?:[^']|'')+'|[^.:']+)\.)?(?P<b>\$?[A-Za-z]{1,3}\$?\d+))?$"
)
_EXCEL_PLACE = re.compile(
    r"^(?P<sheet>'(?:[^']|'')+'|[^!':]+)!(?P<a>\$?[A-Za-z]{1,3}\$?\d+)(?::(?P<b>\$?[A-Za-z]{1,3}\$?\d+))?$"
)


def to_excel_place(place: str) -> str:
    """`'Mi hoja'.B3` → `'Mi hoja'!B3`; un nombre o una celda sin hoja quedan igual."""
    m = _ODF_PLACE.match(place.strip())
    if not m:
        return place.strip()
    cells = m["a"].replace("$", "") + (":" + m["b"].replace("$", "") if m["b"] else "")
    return f"{m['sheet']}!{cells}"


def to_odf_place(place: str) -> str:
    """`'Mi hoja'!B3` → `'Mi hoja'.B3` (lo que va después de `#`)."""
    m = _EXCEL_PLACE.match(place.strip())
    if not m:
        return place.strip()
    return f"{m['sheet']}.{m['a']}" + (f":{m['b']}" if m["b"] else "")


def read(href: str | None, title: str | None) -> dict[str, Any] | None:
    """El vínculo de un `<text:a>` como lo guarda REQUIEM, o None si no se puede abrir sin riesgo."""
    href = (href or "").strip()
    if href.startswith("#"):
        return links.from_file(None, to_excel_place(href[1:]), title)
    return links.from_file(href, None, title)


def anchor_attrs(lk: dict[str, Any]) -> str:
    """Los atributos de `<text:a>` para el vínculo de una celda."""
    href = lk["u"] if lk.get("u") else "#" + to_odf_place(str(lk.get("l") or ""))
    out = f'xlink:href={quoteattr(href)} xlink:type="simple"'
    if lk.get("t"):
        out += f" office:title={quoteattr(str(lk['t']))}"
    return out
