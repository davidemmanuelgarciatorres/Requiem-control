"""Estilos de celda (Inicio → Estilos de celda) en el ODS, con los nombres que les pone LibreOffice.

Al abrir un XLSX, LibreOffice convierte cada estilo integrado de Excel en un estilo con nombre «Excel Built-in Good»,
«Excel Built-in 20% - Accent1»… (en el ODS, `Excel_20_Built-in_20_Good`), y las celdas que lo usan lo tienen de
padre; al guardar como XLSX conserva ese nombre (sin el `builtinId`). REQUIEM hace lo mismo: el estilo va en
styles.xml con el formato de Excel, y el estilo automático de cada celda lo hereda y anula lo que la celda ya no
tiene de él (por ejemplo, el relleno que se le quitó después de aplicarlo).
"""

from __future__ import annotations

from typing import Any

from app.sheets import cell_styles

PREFIX = "Excel Built-in "
WINDOW = "window"  # color de fuente automático (style:use-window-font-color)
BASE_SIZE = 10  # tamaño de la fuente predeterminada del ODS de REQUIEM (pt)


def style_name(cn: str) -> str:
    """El nombre del estilo en el ODS, codificado como lo hace LibreOffice: espacio `_20_`, % `_25_`…"""
    return "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-.") else f"_{ord(ch):x}_" for ch in PREFIX + cn)


def builtin_of(name: str) -> str | None:
    """El estilo integrado de un nombre de estilo de un archivo de LibreOffice («Excel Built-in Good» → Good)."""
    if not name.startswith(PREFIX):
        return None
    cn = name[len(PREFIX) :]
    return cn if cn in cell_styles.BY_NAME and cn != "Normal" else None


def resets(cn: str, st: dict[str, Any]) -> dict[str, Any]:
    """Lo que la celda tiene que anular de su estilo de celda: cada parte del formato del estilo que la celda ya no
    tiene, con lo predeterminado."""
    out: dict[str, Any] = {}
    for key in cell_styles.BY_NAME[cn].look:
        if key in st:
            continue
        if key in ("b", "i", "s"):
            out[key] = False
        elif key == "fs":
            out[key] = BASE_SIZE
        elif key == "fc":
            out[key] = WINDOW
        elif key == "bg":
            out[key] = "transparent"
        elif key in ("bt", "bb", "bl", "br"):
            out[key] = "none"
    return out
