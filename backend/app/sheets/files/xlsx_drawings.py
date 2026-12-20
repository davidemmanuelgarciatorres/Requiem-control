"""Objetos de dibujo en XLSX: imágenes (`xdr:pic`), formas y cuadros de texto (`xdr:sp`), líneas y flechas
(`xdr:cxnSp`) y grupos (`xdr:grpSp`) de `xl/drawings/drawingN.xml`.

openpyxl lee las imágenes pero pierde las formas, el texto, el orden y los nombres, así que el dibujo de cada hoja se
lee directamente del XML. Al guardar, el dibujo de openpyxl se sustituye por uno que escribe los objetos de REQUIEM en
su orden Z (todos con `oneCellAnchor`: celda + desplazamiento + tamaño, «mover pero no cambiar tamaño»).

Los gráficos (`xdr:graphicFrame`) se escriben con `xlsx_charts` y se leen con `xlsx_chart_read`. Lo que no se importa
se cuenta en el aviso `objects` (segmentaciones, SmartArt, entradas de lápiz, imágenes vinculadas a otro sitio, gráficos
sin equivalente…); una imagen que no pasa la revisión de `app.sheets.images` va al aviso `images`.
"""

import io
import posixpath
import uuid
import zipfile
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree

from openpyxl.drawing.image import Image as XImage
from openpyxl.drawing.spreadsheet_drawing import SpreadsheetDrawing
from openpyxl.packaging.relationship import Relationship as _Relationship
from openpyxl.worksheet import _writer as sheet_writer
from openpyxl.worksheet.related import Related
from openpyxl.writer import excel
from openpyxl.xml.constants import DRAWING_NS, REL_NS, SHEET_DRAWING_NS
from openpyxl.xml.functions import Element as _Element
from openpyxl.xml.functions import SubElement as _SubElement

from app.sheets import drawings as dw
from app.sheets.files import xlsx_chart_read, xlsx_charts, xlsx_slicers
from app.sheets.files.model import Report, SheetData
from app.sheets.files.validations import _sheet_parts
from app.sheets.refs import MAX_COLS, MAX_ROWS

EMU = 9525  # por píxel (96 ppp)
PT = 12700  # por punto
DEFAULT_COL_PX = 100  # frontend/src/features/spreadsheet/layout.ts
DEFAULT_ROW_PX = 24

_X = f"{{{SHEET_DRAWING_NS}}}"
_A = f"{{{DRAWING_NS}}}"
_R = f"{{{REL_NS}}}"
_CHART_URI = "http://schemas.openxmlformats.org/drawingml/2006/chart"
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_THEME = ("lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6")
_SCHEME_ALIAS = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
_PRESET_COLORS = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF"}
_ARROWS = {"triangle", "arrow", "stealth"}
_ALIGN = {"l": "left", "ctr": "center", "r": "right"}
_VALIGN = {"t": "top", "ctr": "middle", "b": "bottom"}
_LINE_SHAPES = {"line", "straightConnector1", "lineInv"}
_OBJECT_TAGS = {"pic", "sp", "cxnSp", "grpSp", "graphicFrame", "contentPart"}
_ANCHOR_TAGS = {"oneCellAnchor", "twoCellAnchor", "absoluteAnchor"}
# Sin tipos estrictos: el XML se arma con los nombres de DrawingML como atributos.
Element: Any = _Element
SubElement: Any = _SubElement
Relationship: Any = _Relationship


# --------------------------------------------------------------------------- medidas


class Axis:
    """Filas o columnas de una hoja: dónde empieza cada una (px al 100 %) y en cuál cae un punto (las ocultas: 0)."""

    def __init__(self, sizes: dict[str, int] | None, hidden: list[list[int]] | None, default: int, count: int):
        self.default = default
        self.count = count
        self.custom = sorted((int(k), int(v)) for k, v in (sizes or {}).items() if 0 <= int(k) < count)
        self.hidden = sorted((int(a), int(b)) for a, b in (hidden or []) if a <= b)

    def size(self, i: int) -> int:
        if any(a <= i <= b for a, b in self.hidden):
            return 0
        k = bisect_right(self.custom, (i, 1 << 30)) - 1
        return self.custom[k][1] if k >= 0 and self.custom[k][0] == i else self.default

    def start(self, i: int) -> int:
        total = i * self.default + sum(v - self.default for k, v in self.custom if k < i)
        for a, b in self.hidden:
            if a >= i:
                break
            hi = min(b, i - 1)
            total -= (hi - a + 1) * self.default + sum(v - self.default for k, v in self.custom if a <= k <= hi)
        return total

    def find(self, px: float) -> tuple[int, float]:
        """La fila o columna donde cae `px` y el desplazamiento dentro de ella."""
        lo, hi = 0, self.count - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.start(mid) <= px:
                lo = mid
            else:
                hi = mid - 1
        return lo, max(0.0, px - self.start(lo))


def axes(sheet: Any) -> tuple[Axis, Axis]:
    rows = Axis(sheet.row_heights, sheet.hidden_rows, DEFAULT_ROW_PX, min(sheet.row_count, MAX_ROWS))
    cols = Axis(sheet.col_widths, sheet.hidden_cols, DEFAULT_COL_PX, min(sheet.col_count, MAX_COLS))
    return rows, cols


# --------------------------------------------------------------------------- escritura


@dataclass
class _Plan:
    objects: list[dict[str, Any]]
    rows: Axis
    cols: Axis
    images: dict[str, XImage] = field(default_factory=dict)
    charts: dict[str, xlsx_charts.ChartPart] = field(default_factory=dict)
    slicers: dict[str, xlsx_slicers.Frame] = field(default_factory=dict)  # id de la segmentación → su marco


def write_xlsx(
    ws: Any,
    sheet: Any,
    images: dict[str, bytes],
    charts: dict[str, Any] | None = None,
    ref: xlsx_charts.Ref | None = None,
    chart_title: str = "Título del gráfico",
    book: str = "Libro.xlsx",
    slicers: dict[str, xlsx_slicers.Frame] | None = None,
) -> None:
    """Prepara los objetos de la hoja; el escritor del libro los pone en su dibujo al guardar. `charts`: los datos
    calculados de cada gráfico (por su id) y `ref`, cómo se escribe un rango de REQUIEM en el archivo; `slicers`: el
    marco de cada segmentación que va en el archivo (ver `xlsx_slicers.plan`)."""
    objs = []
    for o in dw.load(getattr(sheet, "objects", None)):
        if o["kind"] == "slicer" and o["id"] not in (slicers or {}):
            continue  # una segmentación que no va en el archivo (ya no está su destino…)
        if o["kind"] == "chart" and ref is None:
            continue  # sin la traducción de los rangos no se puede escribir el gráfico
        if o["kind"] in ("image", "icon") and (not o.get("image") or o["image"] not in images):
            continue  # un ícono sin su dibujo PNG o una imagen que ya no está: no hay qué escribir
        objs.append(o)
    if not objs:
        return
    rows, cols = axes(sheet)
    plan = _Plan(objs, rows, cols, slicers={k: v for k, v in (slicers or {}).items()})
    for key in dw.images_of(objs):
        plan.images[key] = XImage(io.BytesIO(images[key]))
    for o in objs:
        if o["kind"] == "chart" and ref is not None:
            plan.charts[o["id"]] = xlsx_charts.build(o, (charts or {}).get(o["id"]), ref, chart_title, book)
    internals: Any = ws
    internals._requiem_drawing = plan


class _Drawing(SpreadsheetDrawing):
    def __init__(self, plan: _Plan) -> None:
        super().__init__()
        self._plan = plan
        self._next_id = 1

    def __bool__(self) -> bool:
        return True

    def _write(self) -> Any:
        plan = self._plan
        root = Element("wsDr")
        root.set("xmlns", SHEET_DRAWING_NS)
        rel_of: dict[str, str] = {}
        rels: list[Any] = self.__dict__.setdefault("_rels", [])
        for key, img in plan.images.items():
            rels.append(Relationship(type="image", Target=img.path))
            rel_of[key] = f"rId{len(rels)}"
        for key, chart in plan.charts.items():
            rels.append(Relationship(type="chart", Target=chart.path))
            rel_of[f"chart:{key}"] = f"rId{len(rels)}"
        done: set[str] = set()
        for o in plan.objects:
            group = o.get("group")
            if group and group in done:
                continue
            members = [m for m in plan.objects if group and m.get("group") == group]
            if len(members) > 1:
                done.add(group or "")
                self._group(root, members, rel_of)
            else:
                anchor = self._anchor(root, *self._box(o))
                self._object(anchor, o, rel_of)
                SubElement(anchor, "clientData")
        return root

    # ---- partes

    def _box(self, o: dict[str, Any]) -> tuple[float, float, float, float]:
        """Posición absoluta (px) y tamaño del objeto."""
        p = self._plan
        return p.cols.start(o["c"]) + o["x"], p.rows.start(o["r"]) + o["y"], o["w"], o["h"]

    def _anchor(self, root: Any, x: float, y: float, w: float, h: float) -> Any:
        c, dx = self._plan.cols.find(x)
        r, dy = self._plan.rows.find(y)
        anchor = SubElement(root, "oneCellAnchor")
        start = SubElement(anchor, "from")
        for tag, value in (("col", c), ("colOff", _emu(dx)), ("row", r), ("rowOff", _emu(dy))):
            SubElement(start, tag).text = str(value)
        SubElement(anchor, "ext", cx=str(_emu(w)), cy=str(_emu(h)))
        return anchor

    def _ids(self, parent: Any, tag: str, o: dict[str, Any]) -> Any:
        self._next_id += 1
        attrs = {"id": str(self._next_id), "name": o.get("name") or f"Objeto {self._next_id}"}
        if o.get("alt"):
            attrs["descr"] = o["alt"]
        if o.get("hidden"):
            attrs["hidden"] = "1"
        return SubElement(parent, tag, **attrs)

    def _xfrm(self, parent: Any, o: dict[str, Any], box: tuple[float, float, float, float]) -> None:
        attrs = {}
        if o.get("rot"):
            attrs["rot"] = str(round((o["rot"] % 360) * 60000))
        if o.get("fh"):
            attrs["flipH"] = "1"
        if o.get("fv"):
            attrs["flipV"] = "1"
        xfrm = SubElement(parent, f"{_A}xfrm", **attrs)
        SubElement(xfrm, f"{_A}off", x=str(_emu(box[0])), y=str(_emu(box[1])))
        SubElement(xfrm, f"{_A}ext", cx=str(_emu(box[2])), cy=str(_emu(box[3])))

    def _object(self, parent: Any, o: dict[str, Any], rel_of: dict[str, str]) -> None:
        box = self._box(o)
        if o["kind"] == "slicer":
            self._slicer(parent, o, box)
            return
        if o["kind"] == "chart":
            frame = SubElement(parent, "graphicFrame", macro="")
            nv = SubElement(frame, "nvGraphicFramePr")
            self._ids(nv, "cNvPr", o)
            SubElement(nv, "cNvGraphicFramePr")
            xfrm = SubElement(frame, "xfrm")
            SubElement(xfrm, f"{_A}off", x=str(_emu(box[0])), y=str(_emu(box[1])))
            SubElement(xfrm, f"{_A}ext", cx=str(_emu(box[2])), cy=str(_emu(box[3])))
            data = SubElement(SubElement(frame, f"{_A}graphic"), f"{_A}graphicData", uri=_CHART_URI)
            SubElement(data, f"{{{xlsx_charts.C_NS}}}chart", {f"{_R}id": rel_of[f"chart:{o['id']}"]})
            return
        if o["kind"] in ("image", "icon"):
            pic = SubElement(parent, "pic")
            nv = SubElement(pic, "nvPicPr")
            self._ids(nv, "cNvPr", {**o, "alt": o.get("alt") or (o.get("icon") or "")})
            locks = SubElement(nv, "cNvPicPr")
            SubElement(locks, f"{_A}picLocks", noChangeAspect="1")
            fill = SubElement(pic, "blipFill")
            SubElement(fill, f"{_A}blip", {f"{_R}embed": rel_of[o["image"]]})
            SubElement(SubElement(fill, f"{_A}stretch"), f"{_A}fillRect")
            sp_pr = SubElement(pic, "spPr")
            self._xfrm(sp_pr, o, box)
            SubElement(SubElement(sp_pr, f"{_A}prstGeom", prst="rect"), f"{_A}avLst")
            if o["kind"] == "image" and o.get("line") and o.get("lw"):
                _line(sp_pr, o["line"], o["lw"])
            return
        if o["shape"] in dw.LINES:
            cxn = SubElement(parent, "cxnSp", macro="")
            nv = SubElement(cxn, "nvCxnSpPr")
            self._ids(nv, "cNvPr", o)
            SubElement(nv, "cNvCxnSpPr")
            sp_pr = SubElement(cxn, "spPr")
            self._xfrm(sp_pr, o, box)
            prst = "straightConnector1" if o["shape"] == "arrow" else "line"
            SubElement(SubElement(sp_pr, f"{_A}prstGeom", prst=prst), f"{_A}avLst")
            ln = _line(sp_pr, o.get("line") or "#000000", o.get("lw") or 1)
            if o["shape"] == "arrow":
                SubElement(ln, f"{_A}tailEnd", type="triangle")
            return
        sp = SubElement(parent, "sp", macro="", textlink="")
        nv = SubElement(sp, "nvSpPr")
        self._ids(nv, "cNvPr", o)
        SubElement(nv, "cNvSpPr", **({"txBox": "1"} if o["kind"] == "text" else {}))
        sp_pr = SubElement(sp, "spPr")
        self._xfrm(sp_pr, o, box)
        SubElement(SubElement(sp_pr, f"{_A}prstGeom", prst=o["shape"]), f"{_A}avLst")
        if o.get("fill"):
            _solid(sp_pr, o["fill"])
        else:
            SubElement(sp_pr, f"{_A}noFill")
        if o.get("line") and o.get("lw"):
            _line(sp_pr, o["line"], o["lw"])
        else:
            SubElement(SubElement(sp_pr, f"{_A}ln"), f"{_A}noFill")
        font = o["font"]
        body = SubElement(sp, "txBody")
        valign = {v: k for k, v in _VALIGN.items()}[font["valign"]]
        SubElement(body, f"{_A}bodyPr", vertOverflow="clip", wrap="square", rtlCol="0", anchor=valign)
        SubElement(body, f"{_A}lstStyle")
        algn = {v: k for k, v in _ALIGN.items()}[font["align"]]
        for line in (o.get("text") or "").split("\n"):
            p = SubElement(body, f"{_A}p")
            SubElement(p, f"{_A}pPr", algn=algn)
            props = {"lang": "es-MX", "sz": str(font["sz"] * 100), "b": "1" if font["b"] else "0"}
            props["i"] = "1" if font["i"] else "0"
            if font["u"]:
                props["u"] = "sng"
            if line:
                run = SubElement(p, f"{_A}r")
                _solid(SubElement(run, f"{_A}rPr", **props), font["color"])
                SubElement(run, f"{_A}t").text = line
            else:
                _solid(SubElement(p, f"{_A}endParaRPr", **props), font["color"])

    def _slicer(self, parent: Any, o: dict[str, Any], box: tuple[float, float, float, float]) -> None:
        """El marco de una segmentación como lo escribe Excel: `sle:slicer` (con su nombre) para quien tiene
        segmentaciones (Excel 2010; las de tablas, 2013) y un rectángulo con un aviso para los demás."""
        frame_of = self._plan.slicers[o["id"]]
        alt = SubElement(parent, f"{_MC}AlternateContent")
        if frame_of.table:
            choice = SubElement(alt, f"{_MC}Choice", {"Requires": "sle15", "xmlns:sle15": xlsx_slicers.SLE15})
        else:
            choice = SubElement(alt, f"{_MC}Choice", {"Requires": "a14", "xmlns:a14": xlsx_slicers.A14})
        frame = SubElement(choice, "graphicFrame", macro="")
        nv = SubElement(frame, "nvGraphicFramePr")
        self._ids(nv, "cNvPr", {**o, "name": frame_of.name})
        SubElement(nv, "cNvGraphicFramePr")
        xfrm = SubElement(frame, "xfrm")
        SubElement(xfrm, f"{_A}off", x=str(_emu(box[0])), y=str(_emu(box[1])))
        SubElement(xfrm, f"{_A}ext", cx=str(_emu(box[2])), cy=str(_emu(box[3])))
        data = SubElement(SubElement(frame, f"{_A}graphic"), f"{_A}graphicData", uri=xlsx_slicers.SLE)
        SubElement(data, f"{{{xlsx_slicers.SLE}}}slicer", name=frame_of.name)
        sp = SubElement(SubElement(alt, f"{_MC}Fallback"), "sp", macro="", textlink="")
        nv = SubElement(sp, "nvSpPr")
        SubElement(nv, "cNvPr", id="0", name="")
        SubElement(SubElement(nv, "cNvSpPr"), f"{_A}spLocks", noTextEdit="1")
        sp_pr = SubElement(sp, "spPr")
        self._xfrm(sp_pr, {}, box)
        SubElement(SubElement(sp_pr, f"{_A}prstGeom", prst="rect"), f"{_A}avLst")
        _solid(sp_pr, "#FFFFFF")
        _line(sp_pr, "#808080", 0.75)
        body = SubElement(sp, "txBody")
        SubElement(body, f"{_A}bodyPr", vertOverflow="clip", horzOverflow="clip")
        SubElement(body, f"{_A}lstStyle")
        run = SubElement(SubElement(body, f"{_A}p"), f"{_A}r")
        SubElement(run, f"{_A}rPr", lang="es-MX", sz="1100")
        SubElement(run, f"{_A}t").text = frame_of.note

    def _group(self, root: Any, members: list[dict[str, Any]], rel_of: dict[str, str]) -> None:
        boxes = [self._box(m) for m in members]
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[0] + b[2] for b in boxes)
        y1 = max(b[1] + b[3] for b in boxes)
        anchor = self._anchor(root, x0, y0, x1 - x0, y1 - y0)
        grp = SubElement(anchor, "grpSp")
        nv = SubElement(grp, "nvGrpSpPr")
        self._ids(nv, "cNvPr", {"name": f"Grupo {self._next_id + 1}"})
        SubElement(nv, "cNvGrpSpPr")
        xfrm = SubElement(SubElement(grp, "grpSpPr"), f"{_A}xfrm")
        for tag in ("off", "chOff"):
            SubElement(xfrm, f"{_A}{tag}", x=str(_emu(x0)), y=str(_emu(y0)))
        for tag in ("ext", "chExt"):
            SubElement(xfrm, f"{_A}{tag}", cx=str(_emu(x1 - x0)), cy=str(_emu(y1 - y0)))
        for m in members:
            self._object(grp, m, rel_of)
        SubElement(anchor, "clientData")


def _emu(px: float) -> int:
    return max(0, round(px * EMU))


def _solid(parent: Any, color: str) -> Any:
    fill = SubElement(parent, f"{_A}solidFill")
    SubElement(fill, f"{_A}srgbClr", val=color[1:].upper())
    return fill


def _line(parent: Any, color: str, width_pt: float) -> Any:
    ln = SubElement(parent, f"{_A}ln", w=str(round(width_pt * PT)))
    _solid(ln, color)
    return ln


# Enganches en el escritor de openpyxl: `<drawing r:id>` también cuando la hoja solo tiene objetos de REQUIEM, y el
# dibujo de la hoja sustituido por el de REQUIEM (con las imágenes de openpyxl para que guarde los archivos).
_sheet_writer: Any = sheet_writer.WorksheetWriter
_excel_writer: Any = excel.ExcelWriter
_original_drawings = _sheet_writer.write_drawings
_original_worksheet = _excel_writer.write_worksheet


def _write_drawings(self: Any) -> None:
    if getattr(self.ws, "_requiem_drawing", None) is None:
        _original_drawings(self)
        return
    rel = Relationship(type="drawing", Target="")  # openpyxl pone la ruta del dibujo al escribirlo
    self._rels.append(rel)
    drawing = Related()
    drawing.id = rel.id
    self.xf.send(drawing.to_tree("drawing"))


def _write_worksheet(self: Any, ws: Any) -> None:
    _original_worksheet(self, ws)
    plan = getattr(ws, "_requiem_drawing", None)
    if plan is not None:
        drawing = _Drawing(plan)
        drawing.charts = list(plan.charts.values())
        drawing.images = list(plan.images.values())
        ws._drawing = drawing


if getattr(_sheet_writer.write_drawings, "__name__", "") != "_write_drawings":
    _sheet_writer.write_drawings = _write_drawings
if getattr(_excel_writer.write_worksheet, "__name__", "") != "_write_worksheet":
    _excel_writer.write_worksheet = _write_worksheet


# --------------------------------------------------------------------------- lectura


@dataclass
class _Ctx:
    zf: zipfile.ZipFile
    part: str
    rels: dict[str, str]
    theme: list[str]
    report: Report
    sheet: str
    images: dict[str, bytes]
    rows: Axis
    cols: Axis
    out: list[dict[str, Any]] = field(default_factory=list)
    pivot_charts: dict[str, str] = field(default_factory=dict)  # gráfico dinámico → «[Libro]Hoja!TablaDinámica»
    slicers: dict[str, str] = field(default_factory=dict)  # segmentación provisional → su nombre en el archivo


PENDING_PIVOT = "pendiente"  # el identificador de un gráfico dinámico recién leído, antes de unirlo


# (x, y, escala x, escala y, origen x, origen y): px de la hoja = x + (coordenada − origen) × escala
_Map = tuple[float, float, float, float, float, float]


def read_xlsx(content: bytes, sheets: list[SheetData], report: Report, images: dict[str, bytes]) -> None:
    """Los objetos de cada hoja en `SheetData.objects`; sus imágenes, en `images` (ruta dentro del paquete → bytes)
    hasta que el servicio las guarda y les da su identificador."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            theme = _theme(zf, names)
            for sheet, part in _sheet_parts(zf).items():
                data = next((s for s in sheets if s.name == sheet), None)
                if data is None or part not in names:
                    continue
                drawing = _drawing_of(zf, part, names)
                if drawing is None:
                    continue
                rows, cols = axes(data)
                ctx = _Ctx(zf, drawing, _rels(zf, drawing, names), theme, report, sheet, images, rows, cols)
                _read_drawing(ctx)
                if len(ctx.out) > dw.MAX_OBJECTS:
                    report.warn("objects", sheet, n=len(ctx.out) - dw.MAX_OBJECTS, item="limit")
                data.objects = ctx.out[: dw.MAX_OBJECTS]
                kept = {o["id"] for o in data.objects}
                data.pivot_charts = {k: v for k, v in ctx.pivot_charts.items() if k in kept}
                data.slicers = {k: v for k, v in ctx.slicers.items() if k in kept}
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile, ValueError):
        report.warn("objects", item="drawing")  # el libro se importa igual, sin sus objetos


def _rels(zf: zipfile.ZipFile, part: str, names: set[str]) -> dict[str, str]:
    path = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if path not in names:
        return {}
    out = {}
    for r in ElementTree.fromstring(zf.read(path)).iter(f"{_PKG}Relationship"):  # noqa: S314
        if r.get("TargetMode") == "External":
            out[r.get("Id") or ""] = "external:"
            continue
        target = r.get("Target") or ""
        out[r.get("Id") or ""] = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(posixpath.dirname(part), target))
        )
    return out


def _drawing_of(zf: zipfile.ZipFile, part: str, names: set[str]) -> str | None:
    rid = None
    with zf.open(part) as stream:
        for _event, el in ElementTree.iterparse(stream, events=("end",)):  # noqa: S314
            if el.tag == f"{_MAIN}row":
                el.clear()
            elif el.tag == f"{_MAIN}drawing":
                rid = el.get(f"{_R}id")
    if rid is None:
        return None
    target = _rels(zf, part, names).get(rid)
    return target if target and target in names else None


def _theme(zf: zipfile.ZipFile, names: set[str]) -> list[str]:
    from app.sheets.files.xlsx_read import _theme_colors

    path = next((n for n in sorted(names) if n.startswith("xl/theme/") and n.endswith(".xml")), None)
    return _theme_colors(zf.read(path) if path else None)


def _read_drawing(ctx: _Ctx) -> None:
    root = ElementTree.fromstring(ctx.zf.read(ctx.part))  # noqa: S314 - expat ≥ 2.4 limita la expansión de entidades
    for anchor in _content(root, anchors=True):
        tag = anchor.tag.removeprefix(_X)
        box = _anchor_box(ctx, anchor, tag)
        for el in _content(anchor):
            if box is None:
                break
            _element(ctx, el, box, None, None)


def _content(parent: ElementTree.Element, anchors: bool = False) -> list[ElementTree.Element]:
    """Los objetos de un ancla o un grupo (o las anclas del dibujo), con el contenido alternativo
    (`mc:AlternateContent`) resuelto a su primera opción, la que escribe Excel para sí mismo."""
    tags = _ANCHOR_TAGS if anchors else _OBJECT_TAGS
    out: list[ElementTree.Element] = []
    for el in parent:
        if el.tag == f"{_MC}AlternateContent":
            choice = el.find(f"{_MC}Choice")
            out.extend(x for x in (choice if choice is not None else []) if x.tag.removeprefix(_X) in tags)
        elif el.tag.removeprefix(_X) in tags:
            out.append(el)
    return out


def _anchor_box(ctx: _Ctx, anchor: ElementTree.Element, tag: str) -> tuple[float, float, float, float] | None:
    def marker(el: ElementTree.Element | None) -> tuple[float, float] | None:
        if el is None:
            return None
        col, col_off = _int(el.find(f"{_X}col")), _int(el.find(f"{_X}colOff"))
        row, row_off = _int(el.find(f"{_X}row")), _int(el.find(f"{_X}rowOff"))
        c = min(max(col, 0), ctx.cols.count - 1)
        r = min(max(row, 0), ctx.rows.count - 1)
        return ctx.cols.start(c) + col_off / EMU, ctx.rows.start(r) + row_off / EMU

    def ext(el: ElementTree.Element | None) -> tuple[float, float] | None:
        if el is None:
            return None
        return int(el.get("cx") or 0) / EMU, int(el.get("cy") or 0) / EMU

    if tag == "absoluteAnchor":
        pos = anchor.find(f"{_X}pos")
        start = (int(pos.get("x") or 0) / EMU, int(pos.get("y") or 0) / EMU) if pos is not None else None
        size = ext(anchor.find(f"{_X}ext"))
    else:
        start = marker(anchor.find(f"{_X}from"))
        if tag == "twoCellAnchor":
            end = marker(anchor.find(f"{_X}to"))
            size = (end[0] - start[0], end[1] - start[1]) if start and end else None
        else:
            size = ext(anchor.find(f"{_X}ext"))
    if start is None or size is None:
        return None
    return start[0], start[1], max(size[0], 1.0), max(size[1], 1.0)


def _element(
    ctx: _Ctx,
    el: ElementTree.Element,
    box: tuple[float, float, float, float] | None,
    mapping: _Map | None,
    group: str | None,
) -> None:
    tag = el.tag.removeprefix(_X)
    if tag == "grpSp":
        _read_group(ctx, el, box, mapping, group)
        return
    if tag not in ("pic", "sp", "cxnSp"):
        if tag == "graphicFrame":
            data = el.find(f".//{_A}graphicData")
            uri = (data.get("uri") or "") if data is not None else ""
            if data is not None and uri in (_CHART_URI, xlsx_chart_read.CHARTEX_URI):
                _read_chart(ctx, el, data, box, mapping, group)
                return
            if data is not None and uri == xlsx_slicers.SLE:
                _read_slicer(ctx, el, data, box, mapping, group)
                return
            kind = next((k for k in ("slicer", "timeslicer", "diagram") if k in uri.lower()), "other")
        else:
            kind = "ink" if tag == "contentPart" else tag
        ctx.report.warn("objects", ctx.sheet, item=kind)
        return
    pr = el.find(f"{_X}spPr")
    xfrm = pr.find(f"{_A}xfrm") if pr is not None else None
    if box is None:  # dentro de un grupo: su posición viene de su `xfrm`, llevada a la hoja
        if xfrm is None or mapping is None:
            return
        box = _mapped(xfrm, mapping)
        if box is None:
            return
    nv = el.find(f".//{_X}cNvPr")
    obj: dict[str, Any] = {
        "id": uuid.uuid4().hex[:16],
        "name": (nv.get("name") if nv is not None else "") or "",
        "alt": ((nv.get("descr") or nv.get("title")) if nv is not None else "") or "",
        "hidden": nv is not None and nv.get("hidden") in ("1", "true"),
        "w": min(box[2], dw.MAX_PX),
        "h": min(box[3], dw.MAX_PX),
        **_place(ctx, box[0], box[1]),
    }
    if group:
        obj["group"] = group
    if xfrm is not None:
        rot = int(xfrm.get("rot") or 0) / 60000
        if rot:
            obj["rot"] = round(((rot + 180) % 360) - 180, 2)
        obj["fh"] = xfrm.get("flipH") in ("1", "true")
        obj["fv"] = xfrm.get("flipV") in ("1", "true")
    style = el.find(f"{_X}style")
    if tag == "pic":
        _read_picture(ctx, el, pr, obj)
    else:
        _read_shape(ctx, el, pr, style, obj, connector=tag == "cxnSp")


def _read_chart(
    ctx: _Ctx,
    el: ElementTree.Element,
    data: ElementTree.Element,
    box: tuple[float, float, float, float] | None,
    mapping: _Map | None,
    group: str | None,
) -> None:
    """Un gráfico (`c:chart` o `cx:chart` con el `r:id` de su parte) como objeto de la hoja."""
    if box is None:  # dentro de un grupo
        xfrm = el.find(f"{_X}xfrm")
        if xfrm is None or mapping is None or (box := _mapped(xfrm, mapping)) is None:
            return
    node = data[0] if len(data) else None
    target = ctx.rels.get((node.get(f"{_R}id") if node is not None else None) or "")
    if not target or target == "external:":
        ctx.report.warn("objects", ctx.sheet, item="chart")
        return
    try:
        root = ElementTree.fromstring(ctx.zf.read(target))  # noqa: S314 - expat ≥ 2.4 limita la expansión de entidades
    except (KeyError, ElementTree.ParseError):
        ctx.report.warn("objects", ctx.sheet, item="chart")
        return
    fields, notes = xlsx_chart_read.read(root, lambda c: _color(ctx, c))
    for note in notes:
        ctx.report.warn("objects", ctx.sheet, item=note)
    if fields is None:
        if not notes:
            ctx.report.warn("objects", ctx.sheet, item="chart")
        return
    nv = el.find(f"{_X}nvGraphicFramePr/{_X}cNvPr")
    pivot_source = str(fields.pop("pivot_source", "") or "")
    if pivot_source:  # hasta unirlo a su tabla dinámica (después de calcularlas), uno provisional
        fields["pivot"] = PENDING_PIVOT
    obj: dict[str, Any] = {
        **fields,
        "kind": "chart",
        "id": uuid.uuid4().hex[:16],
        "name": ((nv.get("name") if nv is not None else "") or "")[:100],
        "alt": (((nv.get("descr") or nv.get("title")) if nv is not None else "") or "")[:2000],
        "hidden": nv is not None and nv.get("hidden") in ("1", "true"),
        "w": min(box[2], dw.MAX_PX),
        "h": min(box[3], dw.MAX_PX),
        **_place(ctx, box[0], box[1]),
    }
    obj.pop("group", None)
    if group:
        obj["group"] = group
    try:
        obj = dw.validate(obj)
    except ValueError:
        ctx.report.warn("objects", ctx.sheet, item="chart")
        return
    if pivot_source:
        ctx.pivot_charts[obj["id"]] = pivot_source
    ctx.out.append(obj)


def _read_slicer(
    ctx: _Ctx,
    el: ElementTree.Element,
    data: ElementTree.Element,
    box: tuple[float, float, float, float] | None,
    mapping: _Map | None,
    group: str | None,
) -> None:
    """El marco de una segmentación: un objeto provisional (su lugar, tamaño y nombre) que `xlsx_slicers` completa con
    su caché, o quita si no puede."""
    sle = data.find(f"{{{xlsx_slicers.SLE}}}slicer")
    if box is None:  # dentro de un grupo
        xfrm = el.find(f"{_X}xfrm")
        box = _mapped(xfrm, mapping) if xfrm is not None and mapping is not None else None
    if sle is None or not sle.get("name") or box is None:
        ctx.report.warn("objects", ctx.sheet, item="slicer")
        return
    nv = el.find(f"{_X}nvGraphicFramePr/{_X}cNvPr")
    obj: dict[str, Any] = {
        "kind": "slicer",
        "id": uuid.uuid4().hex[:16],
        "name": ((nv.get("name") if nv is not None else "") or "")[:100],
        "alt": (((nv.get("descr") or nv.get("title")) if nv is not None else "") or "")[:2000],
        "hidden": nv is not None and nv.get("hidden") in ("1", "true"),
        "w": min(box[2], dw.MAX_PX),
        "h": min(box[3], dw.MAX_PX),
        **_place(ctx, box[0], box[1]),
        "pivot": PENDING_PIVOT,  # hasta completarla con su caché
        "field": "-",
    }
    if group:
        obj["group"] = group
    ctx.slicers[obj["id"]] = str(sle.get("name"))
    ctx.out.append(dw.validate(obj))


def _place(ctx: _Ctx, x: float, y: float) -> dict[str, Any]:
    c, dx = ctx.cols.find(max(x, 0))
    r, dy = ctx.rows.find(max(y, 0))
    return {"r": r, "c": c, "x": min(round(dx, 2), dw.MAX_PX), "y": min(round(dy, 2), dw.MAX_PX)}


def _mapped(xfrm: ElementTree.Element, m: _Map) -> tuple[float, float, float, float] | None:
    off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
    if off is None or ext is None:
        return None
    x = m[0] + (int(off.get("x") or 0) - m[4]) * m[2] / EMU
    y = m[1] + (int(off.get("y") or 0) - m[5]) * m[3] / EMU
    w = int(ext.get("cx") or 0) * m[2] / EMU
    h = int(ext.get("cy") or 0) * m[3] / EMU
    return x, y, max(w, 1.0), max(h, 1.0)


def _read_group(
    ctx: _Ctx,
    el: ElementTree.Element,
    box: tuple[float, float, float, float] | None,
    mapping: _Map | None,
    group: str | None,
) -> None:
    xfrm = el.find(f"{_X}grpSpPr/{_A}xfrm")
    if xfrm is None:
        return
    if box is None and (mapping is None or (box := _mapped(xfrm, mapping)) is None):
        return
    ch_off, ch_ext = xfrm.find(f"{_A}chOff"), xfrm.find(f"{_A}chExt")
    ext = xfrm.find(f"{_A}ext")
    if ch_off is None or ch_ext is None:
        ch_off, ch_ext = xfrm.find(f"{_A}off"), ext
    if ch_off is None or ch_ext is None:
        return
    cw, chh = int(ch_ext.get("cx") or 0), int(ch_ext.get("cy") or 0)
    sx = box[2] * EMU / cw if cw else 1.0
    sy = box[3] * EMU / chh if chh else 1.0
    inner: _Map = (box[0], box[1], sx, sy, int(ch_off.get("x") or 0), int(ch_off.get("y") or 0))
    gid = group or uuid.uuid4().hex[:16]  # los grupos dentro de grupos quedan en el grupo de afuera
    for child in _content(el):
        _element(ctx, child, None, inner, gid)


def _read_picture(ctx: _Ctx, el: ElementTree.Element, pr: ElementTree.Element | None, obj: dict[str, Any]) -> None:
    blip = el.find(f"{_X}blipFill/{_A}blip")
    if blip is None:
        return
    rid = blip.get(f"{_R}embed")
    target = ctx.rels.get(rid or "")
    if rid is None or target is None or target == "external:":
        ctx.report.warn("objects", ctx.sheet, item="linked_image")  # REQUIEM no descarga imágenes de otros sitios
        return
    if target not in ctx.images:
        try:
            ctx.images[target] = ctx.zf.read(target)
        except KeyError:
            return
    obj.update(kind="image", image=target)
    ln = pr.find(f"{_A}ln") if pr is not None else None
    if ln is not None and (color := _fill_color(ctx, ln)):
        obj.update(line=color, lw=_width(ln))
    ctx.out.append(obj)


def _read_shape(
    ctx: _Ctx,
    el: ElementTree.Element,
    pr: ElementTree.Element | None,
    style: ElementTree.Element | None,
    obj: dict[str, Any],
    connector: bool,
) -> None:
    geom = pr.find(f"{_A}prstGeom") if pr is not None else None
    prst = geom.get("prst") if geom is not None else None
    if prst is None and pr is not None and pr.find(f"{_A}custGeom") is not None:
        ctx.report.warn("objects", ctx.sheet, item="custom_shape")
        prst = "rect"
    ln = pr.find(f"{_A}ln") if pr is not None else None
    line_color = _fill_color(ctx, ln) if ln is not None else None
    if line_color is None and (ln is None or ln.find(f"{_A}noFill") is None):
        line_color = _style_color(ctx, style, "lnRef")
    if (
        connector
        or prst in _LINE_SHAPES
        or (prst or "").endswith("Connector1")
        or (prst or "").startswith(("bentConnector", "curvedConnector"))
    ):
        head = ln.find(f"{_A}headEnd") if ln is not None else None
        tail = ln.find(f"{_A}tailEnd") if ln is not None else None
        has_head = head is not None and head.get("type") in _ARROWS
        has_tail = tail is not None and tail.get("type") in _ARROWS
        obj.update(kind="shape", shape="arrow" if has_head or has_tail else "line", line=line_color or "#000000")
        obj["lw"] = _width(ln) if ln is not None else 1
        if has_head and not has_tail:  # la punta al inicio: la misma flecha al revés
            obj["fh"], obj["fv"] = not obj.get("fh"), not obj.get("fv")
        ctx.out.append(obj)
        return
    if prst not in dw.SHAPES:
        ctx.report.warn("objects", ctx.sheet, item=f"shape:{prst}"[:40])
        prst = "rect"
    nv_sp = el.find(f"{_X}nvSpPr/{_X}cNvSpPr")
    text_box = nv_sp is not None and nv_sp.get("txBox") in ("1", "true")
    fill = _fill_color(ctx, pr) if pr is not None else None
    if fill is None and (pr is None or pr.find(f"{_A}noFill") is None):
        fill = _style_color(ctx, style, "fillRef")
    obj.update(kind="text" if text_box else "shape", shape=prst, fill=fill, line=line_color)
    obj["lw"] = _width(ln) if ln is not None else (0.75 if line_color else 1)
    body = el.find(f"{_X}txBody")
    if body is not None:
        obj["text"], obj["font"] = _text(ctx, body, style, text_box)
    ctx.out.append(obj)


def _text(
    ctx: _Ctx, body: ElementTree.Element, style: ElementTree.Element | None, text_box: bool
) -> tuple[str, dict[str, Any]]:
    lines = []
    for p in body.findall(f"{_A}p"):
        parts = []
        for child in p:
            if child.tag in (f"{_A}r", f"{_A}fld"):
                parts.append("".join(t.text or "" for t in child.findall(f"{_A}t")))
            elif child.tag == f"{_A}br":
                parts.append("\n")
        lines.append("".join(parts))
    text = "\n".join(lines).strip("\n")[:5000]
    font: dict[str, Any] = {}
    rpr = body.find(f".//{_A}rPr")
    if rpr is None:
        rpr = body.find(f".//{_A}endParaRPr")
    if rpr is not None:
        if (sz := rpr.get("sz")) and sz.isdigit():
            font["sz"] = min(max(round(int(sz) / 100), 6), 96)
        font["b"] = rpr.get("b") in ("1", "true")
        font["i"] = rpr.get("i") in ("1", "true")
        font["u"] = rpr.get("u") not in (None, "none")
        if color := _fill_color(ctx, rpr):
            font["color"] = color
    if "color" not in font:
        font["color"] = _style_color(ctx, style, "fontRef") or (
            "#000000" if text_box else "#FFFFFF" if style is not None else "#000000"
        )
    ppr = body.find(f".//{_A}pPr")
    if ppr is not None and ppr.get("algn") in _ALIGN:
        font["align"] = _ALIGN[ppr.get("algn") or "l"]
    elif text_box:
        font["align"] = "left"
    bpr = body.find(f"{_A}bodyPr")
    if bpr is not None and bpr.get("anchor") in _VALIGN:
        font["valign"] = _VALIGN[bpr.get("anchor") or "t"]
    elif text_box:
        font["valign"] = "top"
    return text, font


def _width(ln: ElementTree.Element) -> float:
    w = ln.get("w")
    return min(round(int(w) / PT, 2), 20) if w and w.isdigit() else 0.75


def _fill_color(ctx: _Ctx, parent: ElementTree.Element) -> str | None:
    """Color de `solidFill` (o el primero de un degradado); None si no tiene relleno propio."""
    fill = parent.find(f"{_A}solidFill")
    if fill is None:
        grad = parent.find(f"{_A}gradFill/{_A}gsLst/{_A}gs")
        fill = grad
    if fill is None or not len(fill):
        return None
    return _color(ctx, fill[0])


def _style_color(ctx: _Ctx, style: ElementTree.Element | None, ref: str) -> str | None:
    if style is None:
        return None
    el = style.find(f"{_A}{ref}")
    if el is None or el.get("idx") == "0" or not len(el):
        return None
    return _color(ctx, el[0])


def _color(ctx: _Ctx, el: ElementTree.Element) -> str | None:
    tag = el.tag.removeprefix(_A)
    hexv: str | None = None
    if tag == "srgbClr":
        hexv = el.get("val")
    elif tag == "schemeClr":
        name = _SCHEME_ALIAS.get(el.get("val") or "", el.get("val") or "")
        if name in _THEME:
            hexv = ctx.theme[_THEME.index(name)]
    elif tag == "sysClr":
        hexv = el.get("lastClr") or ("FFFFFF" if el.get("val") == "window" else "000000")
    elif tag == "prstClr":
        hexv = _PRESET_COLORS.get(el.get("val") or "")
    if not hexv or len(hexv) != 6:
        return None
    try:
        rgb = [int(hexv[i : i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return None
    for child in el:
        name, val = child.tag.removeprefix(_A), int(child.get("val") or 100000) / 100000
        if name in ("shade", "tint"):  # en RGB lineal, como Office
            lin = [_linear(v / 255) for v in rgb]
            lin = [v * val if name == "shade" else v * val + (1 - val) for v in lin]
            rgb = [round(_gamma(v) * 255) for v in lin]
    mod = el.find(f"{_A}lumMod")
    off = el.find(f"{_A}lumOff")
    if mod is not None or off is not None:
        rgb = _lum(
            rgb,
            int(mod.get("val") or 100000) / 100000 if mod is not None else 1,
            int(off.get("val") or 0) / 100000 if off is not None else 0,
        )
    return "#" + "".join(f"{v:02X}" for v in rgb)


def _linear(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _gamma(v: float) -> float:
    v = min(max(v, 0.0), 1.0)
    return v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def _lum(rgb: list[int], mod: float, off: float) -> list[int]:
    import colorsys

    h, lum, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
    lum = min(max(lum * mod + off, 0), 1)
    return [round(v * 255) for v in colorsys.hls_to_rgb(h, lum, s)]


def _int(el: ElementTree.Element | None) -> int:
    try:
        return int((el.text or "0").strip()) if el is not None else 0
    except ValueError:
        return 0
