"""Revisar → Comprobar accesibilidad: lo que hace difícil usar el libro con un lector de pantalla o con poca visión,
como el Comprobador de accesibilidad de Excel (errores, advertencias y sugerencias), con el lugar de cada caso para
ir a él. Solo lee: nada se cambia sin que la persona lo haga."""

import re
from typing import Any, Literal

from app.sheets.theme import contrast

Severity = Literal["error", "warning", "tip"]
MAX_ISSUES = 500  # en total; si hay más, `truncated`
MIN_CONTRAST = 4.5  # WCAG 2 AA para texto normal (Excel usa la misma regla)
MIN_CONTRAST_LARGE = 3.0  # texto grande: 18 pt, o 14 pt en negrita
PAGE = "#FFFFFF"  # sin relleno, el texto se lee sobre blanco (al imprimir y en Excel)

# Objetos que necesitan texto alternativo (las segmentaciones y los cuadros de texto ya se leen por su contenido).
NEEDS_ALT = {"image", "shape", "icon", "chart"}
DEFAULT_SHEET = re.compile(r"^(hoja|sheet)\s?\d+$", re.IGNORECASE)
URL = re.compile(r"^(https?://|www\.|mailto:)", re.IGNORECASE)

CODES: dict[str, Severity] = {
    "alt_text": "error",  # objeto o imagen en celda sin texto alternativo
    "table_header": "error",  # tabla sin fila de encabezado
    "contrast": "warning",  # texto difícil de leer por el contraste
    "merged": "warning",  # celdas combinadas
    "link_text": "warning",  # vínculo que muestra la dirección en lugar de decir a dónde lleva
    "sheet_name": "tip",  # hoja con nombre predeterminado
}


def _issue(code: str, sheet: Any, **where: Any) -> dict[str, Any]:
    return {"code": code, "severity": CODES[code], "sheet": str(sheet.id), "sheet_name": sheet.name, **where}


def _contrast_ok(style: dict[str, Any]) -> bool:
    fc = style.get("fc")
    if not isinstance(fc, str):
        return True
    bg = style.get("bg")
    bg = bg if isinstance(bg, str) else PAGE
    size = style.get("fs") or 11
    large = size >= 18 or (bool(style.get("b")) and size >= 14)
    return contrast(fc, bg) >= (MIN_CONTRAST_LARGE if large else MIN_CONTRAST)


Cells = dict[Any, list[tuple[int, int, str | None, dict[str, Any]]]]


def check(sheets: list[Any], cells: Cells) -> dict[str, Any]:
    """`sheets`: las hojas del libro en orden; `cells[sheet.id]`: (fila, columna, entrada, formato) de las celdas
    con color de fuente, imagen o vínculo. Devuelve los casos (los errores primero) y cuántos hay de cada clase."""
    found: list[dict[str, Any]] = []
    for sh in sheets:
        if sh.hidden:
            continue
        for o in sh.objects or []:
            if o.get("kind") in NEEDS_ALT and not str(o.get("alt") or "").strip():
                found.append(
                    _issue("alt_text", sh, object=o.get("id"), name=o.get("name") or "", r=o.get("r"), c=o.get("c"))
                )
        for t in sh.tables or []:
            if not t.get("header", True):
                r0, c0, r1, c1 = t["range"]
                found.append(_issue("table_header", sh, name=t.get("name", ""), r=r0, c=c0, r1=r1, c1=c1))
        for m in sh.merges or []:
            found.append(_issue("merged", sh, r=m[0], c=m[1], r1=m[2], c1=m[3]))
        for r, c, raw, style in cells.get(sh.id, []):
            im = style.get("im")
            if isinstance(im, dict) and not str(im.get("alt") or "").strip():
                found.append(_issue("alt_text", sh, r=r, c=c))
            if (raw or "").strip() and not _contrast_ok(style):
                found.append(_issue("contrast", sh, r=r, c=c))
            lk = style.get("lk")
            if isinstance(lk, dict) and lk.get("u") and URL.match(str(raw or "").strip()):
                found.append(_issue("link_text", sh, r=r, c=c))
        if DEFAULT_SHEET.match(sh.name.strip()):
            found.append(_issue("sheet_name", sh))
    order = {"error": 0, "warning": 1, "tip": 2}
    found.sort(key=lambda x: order[x["severity"]])
    counts = {k: 0 for k in order}
    for x in found:
        counts[x["severity"]] += 1
    return {"issues": found[:MAX_ISSUES], "counts": counts, "truncated": len(found) > MAX_ISSUES}
