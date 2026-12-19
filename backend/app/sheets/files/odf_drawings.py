"""Imágenes en ODS: `draw:frame` con `draw:image` (y su archivo en `Pictures/`).

Al guardar, cada imagen de la hoja (y cada ícono, como su dibujo PNG) va dentro de su celda, con su posición dentro
de ella y su orden Z, como escribe LibreOffice las ancladas a una celda: así no depende de la altura que LibreOffice
calcule para las filas. Al leer se toman esas y las de `table:shapes` (con su posición en la hoja).

Las formas y los cuadros de texto de ODS (`draw:custom-shape`, `draw:rect`…) usan estilos gráficos y geometrías propias,
y los gráficos son documentos incrustados (`draw:object` con su `content.xml` de `office:chart`): todavía no se leen ni
se escriben (avisos `objects` y `charts` al importar; en XLSX sí viajan).
"""

import hashlib
import posixpath
import uuid
import zipfile
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

from app.sheets import drawings as dw
from app.sheets.files.model import Report, SheetData
from app.sheets.files.xlsx_drawings import axes

_DRAW = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
_SVG = "{urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0}"
_XLINK = "{http://www.w3.org/1999/xlink}"
_UNITS = {"cm": 96 / 2.54, "mm": 96 / 25.4, "in": 96.0, "pt": 96 / 72, "pc": 16.0, "px": 1.0}
_SHAPES = {
    "custom-shape", "rect", "ellipse", "line", "polyline", "polygon", "path", "circle", "connector", "measure",
    "caption", "regular-polygon", "g", "control",
}  # fmt: skip


def _mime(data: bytes) -> tuple[str, str]:
    return ("image/jpeg", "jpg") if data[:3] == b"\xff\xd8\xff" else ("image/png", "png")


def _inch(px: float) -> str:
    return f"{px / 96:.6f}in"


# --------------------------------------------------------------------------- escritura


def frames(
    sheet: Any, images: dict[str, bytes], pictures: dict[str, tuple[bytes, str]], covered: set[tuple[int, int]]
) -> tuple[str, dict[tuple[int, int], str]]:
    """Las imágenes de la hoja: `(table:shapes, {(fila, columna): marcos de esa celda})`. Una anclada a una celda
    cubierta por una combinada va en `table:shapes`, con su posición en la hoja. Agrega a `pictures` (ruta → bytes,
    tipo) los archivos que usan."""
    objs = [
        o
        for o in dw.load(getattr(sheet, "objects", None))
        if o["kind"] in ("image", "icon") and o.get("image") in images
    ]
    if not objs:
        return "", {}
    rows, cols = axes(sheet)
    loose: list[str] = []
    by_cell: dict[tuple[int, int], str] = {}
    for z, o in enumerate(objs):
        data = images[o["image"]]
        mime, ext = _mime(data)
        path = f"Pictures/{hashlib.sha256(data).hexdigest()[:32]}.{ext}"
        pictures[path] = (data, mime)
        x, y = cols.start(o["c"]) + o["x"], rows.start(o["r"]) + o["y"]
        c, dx = cols.find(x)
        r, dy = rows.find(y)
        in_cell = (r, c) not in covered
        px, py = (dx, dy) if in_cell else (x, y)
        attrs = (
            f'draw:z-index="{z}" draw:name={quoteattr(o.get("name") or f"Imagen {z + 1}")} '
            f'svg:x="{_inch(px)}" svg:y="{_inch(py)}" svg:width="{_inch(o["w"])}" svg:height="{_inch(o["h"])}"'
        )
        alt = o.get("alt") or (o.get("icon") or "")
        xml = (
            f"<draw:frame {attrs}>"
            f'<draw:image xlink:href="{path}" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad" '
            f'draw:mime-type="{mime}"/>' + (f"<svg:desc>{_escape(alt)}</svg:desc>" if alt else "") + "</draw:frame>"
        )
        if in_cell:
            by_cell[(r, c)] = by_cell.get((r, c), "") + xml
        else:
            loose.append(xml)
    return (f"<table:shapes>{''.join(loose)}</table:shapes>" if loose else ""), by_cell


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def manifest_entries(pictures: dict[str, tuple[bytes, str]]) -> str:
    return "".join(
        f'<manifest:file-entry manifest:full-path="{path}" manifest:media-type="{mime}"/>'
        for path, (_data, mime) in sorted(pictures.items())
    )


# --------------------------------------------------------------------------- lectura


def _length(value: str | None) -> float | None:
    value = (value or "").strip()
    for unit, factor in _UNITS.items():
        if value.endswith(unit):
            try:
                return float(value[: -len(unit)]) * factor
            except ValueError:
                return None
    return None


class Pending:
    """Las imágenes de una hoja mientras se lee: su posición se pasa a celda + desplazamiento al terminar la hoja,
    cuando ya se conocen los anchos y altos."""

    def __init__(self, zf: zipfile.ZipFile, report: Report, images: dict[str, bytes]) -> None:
        self.zf = zf
        self.report = report
        self.images = images
        self.items: list[tuple[int, int | None, int | None, float, float, dict[str, Any]]] = []

    def shapes(self, el: ElementTree.Element, sheet: str) -> None:
        """Los objetos de `table:shapes` (posición en la hoja)."""
        for child in el:
            self.one(child, sheet, None, None)

    def in_cell(self, cell: ElementTree.Element, sheet: str, r: int, c: int) -> None:
        for child in cell:
            if child.tag.startswith(_DRAW):
                self.one(child, sheet, r, c)

    def one(self, el: ElementTree.Element, sheet: str, r: int | None, c: int | None) -> None:
        tag = el.tag.removeprefix(_DRAW)
        if tag != "frame":
            if tag in _SHAPES:
                self.report.warn("objects", sheet, item="shape")
            return
        image = el.find(f"{_DRAW}image")
        if image is None or el.find(f"{_DRAW}object") is not None or el.find(f"{_DRAW}object-ole") is not None:
            if el.find(f"{_DRAW}object") is not None:
                self.report.warn("charts", sheet)
            else:
                self.report.warn("objects", sheet, item="frame")
            return
        href = (image.get(f"{_XLINK}href") or "").lstrip("./")
        if not href or "://" in href or href.startswith("/"):
            self.report.warn("objects", sheet, item="linked_image")  # REQUIEM no descarga imágenes de otros sitios
            return
        path = posixpath.normpath(href)
        if path not in self.images:
            try:
                self.images[path] = self.zf.read(path)
            except KeyError:
                self.report.warn("images_invalid", sheet, item="image_missing")
                return
        x = _length(el.get(f"{_SVG}x")) or 0.0
        y = _length(el.get(f"{_SVG}y")) or 0.0
        w = _length(el.get(f"{_SVG}width")) or 0.0
        h = _length(el.get(f"{_SVG}height")) or 0.0
        desc = el.find(f"{_SVG}desc")
        title = el.find(f"{_SVG}title")
        obj = {
            "id": uuid.uuid4().hex[:16],
            "kind": "image",
            "image": path,
            "name": (el.get(f"{_DRAW}name") or "")[:100],
            "alt": ((desc.text if desc is not None else None) or (title.text if title is not None else None) or "")[
                :2000
            ],
            "w": min(max(round(w, 2), 1.0), dw.MAX_PX),
            "h": min(max(round(h, 2), 1.0), dw.MAX_PX),
        }
        try:
            z = int(el.get(f"{_DRAW}z-index") or len(self.items))
        except ValueError:
            z = len(self.items)
        self.items.append((z, r, c, x, y, obj))

    def settle(self, sheet: SheetData) -> None:
        if not self.items:
            return
        rows, cols = axes(sheet)
        out = []
        for _z, r, c, x, y, obj in sorted(self.items, key=lambda item: item[0]):  # en su orden Z
            if r is not None and c is not None:
                x, y = cols.start(min(c, cols.count - 1)) + x, rows.start(min(r, rows.count - 1)) + y
            cc, dx = cols.find(max(x, 0))
            rr, dy = rows.find(max(y, 0))
            out.append({**obj, "r": rr, "c": cc, "x": min(round(dx, 2), dw.MAX_PX), "y": min(round(dy, 2), dw.MAX_PX)})
        sheet.objects = out[: dw.MAX_OBJECTS]
        self.items = []
