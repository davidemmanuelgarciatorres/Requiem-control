"""Estilos de celda (Inicio → Estilos de celda) en el XLSX.

Al guardar, cada estilo integrado que se usa va como estilo con nombre de Excel (`<cellStyle>` con su `builtinId` y
su formato en `<cellStyleXfs>`, con las definiciones de Excel 2013 en adelante) y la celda lo apunta con `xfId`; el
formato propio de la celda (`<cellXfs>`) es el que tiene en REQUIEM, con lo que se le haya cambiado después.

Al abrir, el `builtinId` dice qué estilo es (el nombre puede venir traducido: «Bueno», «Título 1»…). Se lee del
`styles.xml` del archivo porque openpyxl vuelve a numerar los estilos con nombre y el `xfId` de las celdas deja de
coincidir cuando el archivo no los lista en orden (Excel los lista por nombre).
"""

from __future__ import annotations

import io
import posixpath
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree

from openpyxl.styles.numbers import BUILTIN_FORMATS

from app.sheets import cell_styles
from app.sheets.files import odf_cell_styles

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
# Estilos integrados de Excel que no son de la galería (no son un estilo propio del archivo).
_OTHER_BUILTINS = frozenset({1, 2, 8, 9})  # RowLevel, ColLevel, Hyperlink, Followed Hyperlink


@dataclass
class StyleNames:
    """`xfId` → estilo integrado de REQUIEM, `xfId` → nombre de los estilos propios del archivo y `xfId` → código del
    formato de número de cada estilo."""

    known: dict[int, str] = field(default_factory=dict)
    custom: dict[int, str] = field(default_factory=dict)
    formats: dict[int, str] = field(default_factory=dict)


def _target(zf: zipfile.ZipFile, rels: str, kind: str, default: str) -> str:
    try:
        root = ElementTree.fromstring(zf.read(rels))  # noqa: S314 - expat ≥ 2.4 (entidades limitadas)
    except (KeyError, ElementTree.ParseError):
        return default
    for r in root.iter(f"{{{_PKG}}}Relationship"):
        if (r.get("Type") or "").endswith(kind):
            target = r.get("Target") or ""
            if target.startswith("/"):
                return posixpath.normpath(target.lstrip("/"))
            return posixpath.normpath(posixpath.join(posixpath.dirname(posixpath.dirname(rels)), target))
    return default


def read_names(content: bytes) -> StyleNames:
    out = StyleNames()
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            book = _target(zf, "_rels/.rels", "/officeDocument", "xl/workbook.xml")
            rels = posixpath.join(posixpath.dirname(book), "_rels", posixpath.basename(book) + ".rels")
            styles = ElementTree.fromstring(zf.read(_target(zf, rels, "/styles", "xl/styles.xml")))  # noqa: S314
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile):
        return out
    codes = {int(i): c for i, c in BUILTIN_FORMATS.items()}
    for nf in styles.iter(f"{{{_MAIN}}}numFmt"):
        if (fid := nf.get("numFmtId") or "").isdigit():
            codes[int(fid)] = nf.get("formatCode") or ""
    for block in styles.iter(f"{{{_MAIN}}}cellStyleXfs"):
        for i, xf_el in enumerate(block.iter(f"{{{_MAIN}}}xf")):
            if (fmt := xf_el.get("numFmtId") or "0").isdigit() and int(fmt) in codes:
                out.formats[i] = codes[int(fmt)]
    for el in styles.iter(f"{{{_MAIN}}}cellStyle"):
        xf, builtin = el.get("xfId") or "", el.get("builtinId")
        if not xf.isdigit():
            continue
        if builtin is not None and builtin.isdigit():
            n = int(builtin)
            style = cell_styles.BY_BUILTIN.get(n)
            if style is not None and style.name != "Normal":
                out.known[int(xf)] = style.name
            elif style is None and n not in _OTHER_BUILTINS:
                out.custom[int(xf)] = el.get("name") or ""
        elif (cn := odf_cell_styles.builtin_of(el.get("name") or "")) is not None:
            out.known[int(xf)] = cn  # guardado por LibreOffice («Excel Built-in Good», sin builtinId)
        elif el.get("name"):
            out.custom[int(xf)] = el.get("name") or ""
    return out
