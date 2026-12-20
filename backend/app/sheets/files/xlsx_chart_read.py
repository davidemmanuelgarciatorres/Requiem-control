"""Lectura de los gráficos de un XLSX al modelo de REQUIEM (`app/sheets/charts.py`).

Un gráfico de Excel (`xl/charts/chartN.xml`, `c:chartSpace`) tiene uno o más grupos (`c:barChart`, `c:lineChart`…),
cada uno con sus series y sus ejes; un combinado es un gráfico con varios grupos, y los del eje secundario usan otro
par de ejes. Los gráficos de Office 2016 (`xl/charts/chartExN.xml`, `cx:chartSpace`) guardan los datos aparte
(`cx:chartData`) y el tipo en cada serie (`layoutId`): de esos se leen histograma, Pareto, cascada y embudo.

Si el gráfico lo escribió REQUIEM con valores calculados (histograma, Pareto, cascada y embudo, ver `xlsx_charts`),
su extensión trae el gráfico original y es lo que se importa.

Lo que no tiene equivalente se informa (`importItems` de la interfaz): `chart_type` (cotizaciones, superficie, mapas,
rectángulos, proyección solar, cajas y bigotes), `chart_changed` (3D que queda en 2D, «circular con subgráfico» que
queda circular, grupos que no se pueden combinar) y `chart_literal` (series con los valores escritos en el gráfico,
sin celdas). Los rangos se guardan como en REQUIEM (`='Hoja 1'!$B$2:$B$6`) y siguen a la hoja.
"""

from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree

from app.sheets import charts as ch
from app.sheets.files.formulas import from_excel
from app.sheets.files.xlsx_charts import C_NS, original_of, palette_color

CX_NS = "http://schemas.microsoft.com/office/drawing/2014/chartex"
CHARTEX_URI = CX_NS  # el `uri` de `a:graphicData` de un gráfico de Office 2016
_C = f"{{{C_NS}}}"
_CX = f"{{{CX_NS}}}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
EMU_PT = 12700

Color = Callable[[ElementTree.Element], str | None]  # `a:srgbClr`, `a:schemeClr`… → «#RRGGBB» (con el tema)

_GROUPS = {
    "barChart": "", "bar3DChart": "", "lineChart": "line", "line3DChart": "line", "areaChart": "area",
    "area3DChart": "area", "pieChart": "pie", "pie3DChart": "pie", "ofPieChart": "pie", "doughnutChart": "doughnut",
    "scatterChart": "scatter", "bubbleChart": "bubble", "radarChart": "radar",
}  # fmt: skip
_APPROX = {"bar3DChart", "line3DChart", "area3DChart", "pie3DChart", "ofPieChart"}  # quedan en 2D (o circular)
_UNSUPPORTED = {"stockChart", "surfaceChart", "surface3DChart"}
_AXES = ("catAx", "valAx", "dateAx", "serAx")
_LINES = ("line", "radar", "scatter")
_SINGLE = ("pie", "histogram", "pareto", "waterfall", "funnel")  # dibujan solo la primera serie
_LEGEND = {"r": "right", "l": "left", "t": "top", "b": "bottom", "tr": "right"}
_TRENDS = {"linear": "linear", "exp": "exp", "log": "log", "poly": "poly", "power": "power", "movingAvg": "movavg"}
# El título automático de un gráfico con varias series, como lo escribe REQUIEM (y lo muestra Excel): vuelve a ser
# automático (así sigue al idioma).
_AUTO_TITLES = {"título del gráfico", "chart title"}
_GROUPING = {"clustered": "clustered", "standard": "clustered", "stacked": "stacked", "percentStacked": "percent"}


def read(root: ElementTree.Element, color: Color) -> tuple[dict[str, Any] | None, list[str]]:
    """Los campos del gráfico (sin ancla ni tamaño; se validan con el objeto) y lo que no se pudo traer como estaba.
    Sin campos, el gráfico no se importa (y la lista dice por qué, si se sabe)."""
    original = original_of(root)
    if original is not None:
        return {k: v for k, v in original.items() if k not in ("name", "alt")}, []
    reader = _Reader(color)
    fields = reader.chartex(root) if root.tag == f"{_CX}chartSpace" else reader.classic(root)
    return fields, sorted(reader.notes)


# ---- ayudas de XML


def _local(el: ElementTree.Element) -> str:
    return el.tag.rpartition("}")[2]


def _val(el: ElementTree.Element | None, tag: str, ns: str = _C) -> str | None:
    child = el.find(f"{ns}{tag}") if el is not None else None
    return child.get("val") if child is not None else None


def _bool(el: ElementTree.Element | None, tag: str, default: bool) -> bool:
    """Un `CT_Boolean` de OOXML: sin el elemento, `default`; sin `val`, verdadero."""
    child = el.find(f"{_C}{tag}") if el is not None else None
    if child is None:
        return default
    return (child.get("val") or "1").lower() in ("1", "true")


def _num(text: str | None) -> float | None:
    try:
        value = float(text) if text is not None else None
    except ValueError:
        return None
    return value if value is not None and abs(value) < 1e300 else None


def _clamp(value: float | None, lo: float, hi: float, default: float) -> float:
    return default if value is None else min(max(value, lo), hi)


def _text(el: ElementTree.Element | None) -> str:
    """El texto de un `c:rich` (o `cx:rich`): sus párrafos, en una línea."""
    if el is None:
        return ""
    paragraphs = ["".join(t.text or "" for t in p.iter(f"{_A}t")) for p in el.iter(f"{_A}p")]
    return " ".join(p.strip() for p in paragraphs if p.strip())[:255]


class _Reader:
    def __init__(self, color: Color) -> None:
        self.color = color
        self.notes: set[str] = set()

    # ---- colores y rangos

    def _solid(self, parent: ElementTree.Element | None) -> str | None:
        """El color de `a:solidFill` (o la primera parada de un degradado)."""
        if parent is None:
            return None
        fill = parent.find(f"{_A}solidFill")
        if fill is None:
            fill = parent.find(f"{_A}gradFill/{_A}gsLst/{_A}gs")
        return self.color(fill[0]) if fill is not None and len(fill) else None

    def _ref(self, text: str | None) -> str | None:
        """Un rango del archivo (`'Hoja 1'!$B$2:$B$6`) como en REQUIEM, con «$» (Excel los trata como fijos aunque
        no los lleven); None si no es un rango de una hoja (varias áreas, otro libro, un nombre)."""
        if not text or not text.strip():
            return None
        try:
            formula = ch._clean_ref(from_excel("=" + text.strip().lstrip("=")))
            ref = ch.parse_ref(formula) if formula else None
        except ValueError:
            return None
        if ref is None or ref.sheet is None or None in (ref.r0, ref.c0, ref.r1, ref.c1):
            return formula
        assert ref.r0 is not None and ref.c0 is not None and ref.r1 is not None and ref.c1 is not None
        if ref.single:  # una celda (el nombre de una serie)
            return ch.ref_formula(ref.sheet, ref.r0, ref.c0, ref.r0, ref.c0)
        return ch.ref_formula(ref.sheet, ref.r0, ref.c0, ref.r1, ref.c1)  # en un gráfico los rangos son fijos

    def _source(self, el: ElementTree.Element | None) -> tuple[str | None, bool]:
        """El rango de `c:val`, `c:cat`, `c:xVal`… y si en su lugar trae los valores escritos (`numLit`, `strLit`)."""
        if el is None:
            return None, False
        for tag in ("numRef", "strRef", "multiLvlStrRef"):
            f = el.find(f"{_C}{tag}/{_C}f")
            if f is not None:
                return self._ref(f.text), False
        return None, el.find(f"{_C}numLit") is not None or el.find(f"{_C}strLit") is not None

    # ---- gráfico clásico

    def classic(self, root: ElementTree.Element) -> dict[str, Any] | None:
        chart = root.find(f"{_C}chart")
        plot = chart.find(f"{_C}plotArea") if chart is not None else None
        if chart is None or plot is None:
            return None
        axes = {}
        for el in plot:
            if _local(el) in _AXES and (ax_id := _val(el, "axId")) is not None:
                axes[ax_id] = el
        groups: list[tuple[str, ElementTree.Element, tuple[str, ...]]] = []
        for el in plot:
            tag = _local(el)
            if tag in _UNSUPPORTED:
                self.notes.add("chart_type")
                continue
            if tag not in _GROUPS:
                continue
            if tag in _APPROX:
                self.notes.add("chart_changed")
            kind = _GROUPS[tag] or ("bar" if _val(el, "barDir") == "bar" else "column")
            ids = tuple(a.get("val") or "" for a in el.findall(f"{_C}axId"))
            groups.append((kind, el, ids))
        if not groups:
            return None
        main, first, primary = groups[0]
        series: list[tuple[int, dict[str, Any]]] = []
        secondary: ElementTree.Element | None = None
        for kind, el, ids in groups:
            on_axis2 = bool(ids) and ids != primary
            combo = main in ch.COMBO_TYPES and kind in ch.COMBO_TYPES
            if kind != main and not combo:
                self.notes.add("chart_changed")  # p. ej. dispersión con columnas: queda el primer tipo
                continue
            if on_axis2 and not combo:
                self.notes.add("chart_changed")  # solo columnas, líneas y áreas tienen eje secundario
            if on_axis2 and combo and secondary is None:
                secondary = next((axes[i] for i in ids if i in axes and _local(axes[i]) == "valAx"), None)
            for ser in el.findall(f"{_C}ser"):
                s = self._series(ser, el, kind, main)
                if s is None:
                    continue
                if kind != main:
                    s["type"] = kind
                if on_axis2 and combo:
                    s["axis2"] = True
                order = _num(_val(ser, "order"))
                series.append((int(order) if order is not None else len(series), s))
        series.sort(key=lambda t: t[0])
        specs = [s for _, s in series][: ch.MAX_SERIES]
        source = root.find(f"{_C}pivotSource/{_C}name")
        pivot = ((source.text or "") if source is not None else "").strip()[:400]
        if not specs and not pivot:  # un gráfico dinámico puede no tener series (su tabla dinámica no tiene valores)
            return None
        n = len(specs)
        for i, s in enumerate(specs):  # el color de la paleta no se fija (así sigue a «Cambiar colores»)
            color = (s.get("color") or palette_color("colorful1", i, n)).upper()
            if s.get("color") and s["color"].upper() == palette_color("colorful1", i, n).upper():
                s.pop("color")
            if s.get("trend", {}).get("color", "").upper() == color:
                s["trend"].pop("color")  # la de la serie, como la pone REQUIEM
        out: dict[str, Any] = {"chart": main, "series": specs}
        if pivot:
            out["pivot_source"] = pivot  # «[Libro.xlsx]Hoja!TablaDinámica1»: el servicio lo une a su tabla dinámica
        out.update(self._common(root, chart, plot))
        out["title"] = self._title(chart, specs or [{}], main)
        for s in specs:
            s.pop("_shown", None)
        out["blanks"] = {"gap": "gap", "zero": "zero", "span": "span"}.get(_val(chart, "dispBlanksAs") or "", "zero")
        out["hidden_data"] = not _bool(chart, "plotVisOnly", True)
        self._group_fields(out, first, main)
        if specs:
            self._labels(out, first)
        if main not in ("pie", "doughnut"):
            self._axes(out, first, axes, main, secondary)
        if not specs:
            return out
        values = ch.parse_ref(specs[0]["values"]) if specs[0]["values"] != "=#REF!" else None
        out["by"] = "row" if values is not None and values.r0 is not None and values.r0 == values.r1 else "col"
        return out

    def _group_fields(self, out: dict[str, Any], group: ElementTree.Element, kind: str) -> None:
        grouping = _GROUPING.get(_val(group, "grouping") or "", "clustered")
        if kind in ("column", "bar", "line", "area"):
            out["grouping"] = grouping
        if kind in ("column", "bar"):
            out["gap"] = int(_clamp(_num(_val(group, "gapWidth")), 0, 500, 150))
            out["overlap"] = int(_clamp(_num(_val(group, "overlap")), -100, 100, 0))
        if kind == "doughnut":
            out["hole"] = int(_clamp(_num(_val(group, "holeSize")), 10, 90, 50))
        if kind == "radar" and _val(group, "radarStyle") == "filled":
            self.notes.add("chart_changed")  # el radial relleno queda con líneas

    def _labels(self, out: dict[str, Any], group: ElementTree.Element) -> None:
        """Etiquetas de datos: las del grupo y, si una serie las cambia, las suyas."""
        default = self._dlbls(group.find(f"{_C}dLbls"))
        on = [s.get("labels") if s.get("labels") is not None else bool(default) for s in out["series"]]
        if all(v == on[0] for v in on):
            out["labels"] = bool(on[0])
            for s in out["series"]:
                s.pop("labels", None)
        else:
            out["labels"] = bool(default)
            for s, v in zip(out["series"], on, strict=True):
                s["labels"] = bool(v)

    @staticmethod
    def _dlbls(el: ElementTree.Element | None) -> bool | None:
        if el is None:
            return None
        if _bool(el, "delete", False):
            return False
        return _bool(el, "showVal", False) or _bool(el, "showPercent", False)

    def _series(
        self, ser: ElementTree.Element, group: ElementTree.Element, kind: str, main: str
    ) -> dict[str, Any] | None:
        xy = kind in ("scatter", "bubble")
        values, literal = self._source(ser.find(f"{_C}yVal" if xy else f"{_C}val"))
        if values is None:
            self.notes.add("chart_literal" if literal else "chart_changed")
            return None
        s: dict[str, Any] = {"values": values}
        tx = ser.find(f"{_C}tx")
        if tx is not None:
            name_ref = self._ref(_find_text(tx, f"{_C}strRef/{_C}f"))
            if name_ref and name_ref != "=#REF!" and (parsed := ch.parse_ref(name_ref)) and parsed.kind == "cell":
                s["name_ref"] = name_ref
            else:
                name = _find_text(tx, f"{_C}v") or _find_text(tx, f"{_C}strRef/{_C}strCache/{_C}pt/{_C}v")
                s["name"] = (name or "").strip()[:255]
            s["_shown"] = _find_text(tx, f"{_C}v") or _find_text(tx, f"{_C}strRef/{_C}strCache/{_C}pt/{_C}v") or ""
        cats, _ = self._source(ser.find(f"{_C}xVal" if xy else f"{_C}cat"))
        if cats:
            s["cats"] = _one_d(cats, values)
        if kind == "bubble":
            sizes, literal = self._source(ser.find(f"{_C}bubbleSize"))
            if sizes:
                s["sizes"] = sizes
            elif literal and len({v.text for v in ser.iter(f"{_C}v")} - {None}) > 1:
                self.notes.add("chart_literal")  # tamaños escritos en el gráfico: quedan iguales
        sp = ser.find(f"{_C}spPr")
        if kind in _LINES:
            ln = sp.find(f"{_A}ln") if sp is not None else None
            if ln is not None and ln.find(f"{_A}noFill") is not None:
                s["lw"] = 0
            elif ln is not None:
                if color := self._solid(ln):
                    s["color"] = color
                if (w := ln.get("w")) and w.isdigit():
                    lw = min(int(w) / EMU_PT, 20)
                    quarter = round(lw * 4) / 4  # LibreOffice redondea el grosor (2,24 pt en vez de 2,25)
                    s["lw"] = quarter if abs(lw - quarter) < 0.02 else round(lw, 2)
            marker = ser.find(f"{_C}marker")
            symbol = _val(marker, "symbol")
            if symbol is not None:
                s["marker"] = symbol != "none"
            elif kind == "line":
                s["marker"] = _bool(group, "marker", True)
            else:
                s["marker"] = kind == "scatter" or _val(group, "radarStyle") == "marker"
            if "color" not in s and marker is not None and (color := self._solid(marker.find(f"{_C}spPr"))):
                s["color"] = color
            s["smooth"] = kind != "radar" and _bool(ser, "smooth", False)
        elif sp is not None and (color := self._solid(sp)):
            s["color"] = color
        labels = self._dlbls(ser.find(f"{_C}dLbls"))
        if labels is not None:
            s["labels"] = labels
        trend = ser.find(f"{_C}trendline")
        if trend is not None and kind not in ("pie", "doughnut", "radar"):
            s["trend"] = self._trend(trend)
            if s["trend"] is None:
                s.pop("trend")
        return s

    def _trend(self, el: ElementTree.Element) -> dict[str, Any] | None:
        kind = _TRENDS.get(_val(el, "trendlineType") or "")
        if kind is None:
            return None
        out: dict[str, Any] = {"kind": kind}
        if kind == "poly":
            out["order"] = int(_clamp(_num(_val(el, "order")), 2, 6, 2))
        if kind == "movavg":
            out["period"] = int(_clamp(_num(_val(el, "period")), 2, 255, 2))
        else:
            out["forward"] = _clamp(_num(_val(el, "forward")), 0, 1_000_000, 0)
            out["backward"] = _clamp(_num(_val(el, "backward")), 0, 1_000_000, 0)
            out["eq"] = _bool(el, "dispEq", False)
            out["r2"] = _bool(el, "dispRSqr", False)
        name = _find_text(el, f"{_C}name")
        if name:
            out["name"] = name.strip()[:255]
        ln = el.find(f"{_C}spPr/{_A}ln")
        if color := self._solid(ln):
            out["color"] = color
        return out

    def _title(self, chart: ElementTree.Element, specs: list[dict[str, Any]], main: str) -> str | None:
        """None = sin título; "" = el automático (el nombre de la serie si se dibuja una, como Excel)."""
        drawn = 1 if main in _SINGLE else len(specs)
        el = chart.find(f"{_C}title")
        if el is None:
            return None if _bool(chart, "autoTitleDeleted", False) or drawn != 1 else ""
        tx = el.find(f"{_C}tx")
        if tx is None:
            return ""
        rich = tx.find(f"{_C}rich")
        if rich is not None:
            text = _text(rich)
            if drawn != 1 and text.casefold() in _AUTO_TITLES:
                return ""
            # El nombre de la única serie es el título automático (LibreOffice escribe el texto, no la celda).
            return "" if drawn == 1 and text and text == specs[0].get("_shown", "").strip() else text
        f = self._ref(_find_text(tx, f"{_C}strRef/{_C}f"))
        if drawn == 1 and f and f == specs[0].get("name_ref"):
            return ""
        return (_find_text(tx, f"{_C}strRef/{_C}strCache/{_C}pt/{_C}v") or "").strip()[:255]

    def _common(self, root: ElementTree.Element, chart: ElementTree.Element, plot: ElementTree.Element,
                ns: str = _C) -> dict[str, Any]:  # fmt: skip
        """Fondo, borde, fondo del área de trazado, color del texto y leyenda."""
        out: dict[str, Any] = {}
        sp = root.find(f"{ns}spPr")
        if sp is not None:
            if sp.find(f"{_A}noFill") is not None:
                out["fill"] = None
            elif color := self._solid(sp):
                out["fill"] = color
            ln = sp.find(f"{_A}ln")
            if ln is not None:
                out["border"] = None if ln.find(f"{_A}noFill") is not None else self._solid(ln) or "#D9D9D9"
        plot_sp = plot.find(f"{ns}spPr")
        if plot_sp is not None and (color := self._solid(plot_sp)):
            out["plot_fill"] = color
        rpr = root.find(f"{ns}txPr/{_A}p/{_A}pPr/{_A}defRPr")
        if rpr is not None and (color := self._solid(rpr)):
            out["text_color"] = color
        legend = chart.find(f"{ns}legend")
        if legend is None:
            out["legend"] = "none"
        elif ns == _C:
            out["legend"] = _LEGEND.get(_val(legend, "legendPos") or "r", "right")
        else:
            out["legend"] = _LEGEND.get(legend.get("pos") or "r", "right")
        return out

    def _axes(
        self,
        out: dict[str, Any],
        group: ElementTree.Element,
        axes: dict[str, ElementTree.Element],
        kind: str,
        secondary: ElementTree.Element | None,
    ) -> None:
        own = [axes[i.get("val") or ""] for i in group.findall(f"{_C}axId") if (i.get("val") or "") in axes]
        if kind in ("scatter", "bubble"):
            x = next((a for a in own if _val(a, "axPos") in ("b", "t")), own[0] if own else None)
            y = next((a for a in own if a is not x), None)
        else:
            x = next((a for a in own if _local(a) in ("catAx", "dateAx")), None)
            y = next((a for a in own if _local(a) == "valAx"), None)
        if x is not None:
            out["axis_x"] = self._axis(x, numeric=kind in ("scatter", "bubble"))
        if y is not None:
            out["axis_y"] = self._axis(y, numeric=True)
        if secondary is not None:
            out["axis_y2"] = self._axis(secondary, numeric=True)

    def _axis(self, el: ElementTree.Element, numeric: bool) -> dict[str, Any]:
        out: dict[str, Any] = {
            "show": not _bool(el, "delete", False),
            "grid": el.find(f"{_C}majorGridlines") is not None,
        }
        title = el.find(f"{_C}title")
        if title is not None:
            out["title"] = _text(title.find(f"{_C}tx/{_C}rich"))
        scaling = el.find(f"{_C}scaling")
        out["reverse"] = _val(scaling, "orientation") == "maxMin"
        if numeric:
            lo, hi = _num(_val(scaling, "min")), _num(_val(scaling, "max"))
            log = _val(scaling, "logBase") is not None
            if lo is not None and hi is not None and lo >= hi:
                lo = hi = None
            if log and ((lo is not None and lo <= 0) or (hi is not None and hi <= 0)):
                lo = hi = None
            out.update(min=lo, max=hi, log=log)
            major = _num(_val(el, "majorUnit"))
            out["major"] = major if major is not None and major > 0 else None
            fmt = el.find(f"{_C}numFmt")
            if fmt is not None and (fmt.get("sourceLinked") or "1") in ("0", "false") and fmt.get("formatCode"):
                out["fmt"] = (fmt.get("formatCode") or "")[:255]
        return out

    # ---- gráficos de Office 2016

    def chartex(self, root: ElementTree.Element) -> dict[str, Any] | None:
        chart = root.find(f"{_CX}chart")
        plot = chart.find(f"{_CX}plotArea") if chart is not None else None
        region = plot.find(f"{_CX}plotAreaRegion") if plot is not None else None
        if chart is None or plot is None or region is None:
            return None
        series = region.findall(f"{_CX}series")
        layouts = [s.get("layoutId") or "" for s in series]
        main_ser = next((s for s in series if s.get("layoutId") != "paretoLine"), None)
        if main_ser is None:
            return None
        layout = main_ser.get("layoutId") or ""
        binning = main_ser.find(f"{_CX}layoutPr/{_CX}binning")
        if "paretoLine" in layouts:
            kind = "pareto"
        elif layout == "clusteredColumn":
            kind = "histogram"
        elif layout in ("waterfall", "funnel"):
            kind = layout
        else:
            self.notes.add("chart_type")  # rectángulos, proyección solar, cajas y bigotes, mapas
            return None
        data_id = _val(main_ser, "dataId", _CX)
        data = next((d for d in root.iter(f"{_CX}data") if d.get("id") == data_id), None)
        if data is None:
            return None
        values = cats = None
        for dim in data:
            f = self._ref(_find_text(dim, f"{_CX}f"))
            if dim.get("type") == "val" and values is None:
                values = f
            elif dim.get("type") == "cat" and cats is None:
                cats = f
        if values is None:
            self.notes.add("chart_literal" if data.find(f".//{_CX}lvl") is not None else "chart_changed")
            return None
        s: dict[str, Any] = {"values": values}
        if cats and kind != "histogram":
            s["cats"] = _one_d(cats, values)
        tx = main_ser.find(f"{_CX}tx/{_CX}txData")
        if tx is not None:
            name_ref = self._ref(_find_text(tx, f"{_CX}f"))
            if name_ref and name_ref != "=#REF!" and (parsed := ch.parse_ref(name_ref)) and parsed.kind == "cell":
                s["name_ref"] = name_ref
            else:
                s["name"] = (_find_text(tx, f"{_CX}v") or "").strip()[:255]
        if color := self._solid(main_ser.find(f"{_CX}spPr")):
            s["color"] = color
            if color.upper() == palette_color("colorful1", 0).upper():
                s.pop("color")
        out: dict[str, Any] = {"chart": kind, "series": [s]}
        out.update(self._common(root, chart, plot, _CX))
        labels = main_ser.find(f"{_CX}dataLabels")
        vis = labels.find(f"{_CX}visibility") if labels is not None else None
        out["labels"] = labels is not None and (vis is None or (vis.get("value") or "1") in ("1", "true"))
        title = chart.find(f"{_CX}title")
        if title is None:
            out["title"] = None
        else:
            out["title"] = _cx_text(title)
        if kind == "histogram" and binning is not None:
            out["bins"] = _bins(binning)
        elif binning is not None:
            self.notes.add("chart_changed")  # Pareto con intervalos: REQUIEM lo arma por categorías
        if kind == "waterfall":
            idx = main_ser.findall(f"{_CX}layoutPr/{_CX}subtotals/{_CX}idx")
            out["totals"] = sorted({int(v) for i in idx if (v := _num(i.get("val"))) is not None and v >= 0})
        for axis in plot.findall(f"{_CX}axis"):
            spec: dict[str, Any] = {
                "show": axis.get("hidden") not in ("1", "true"),
                "grid": axis.find(f"{_CX}majorGridlines") is not None,
            }
            if (title := axis.find(f"{_CX}title")) is not None:
                spec["title"] = _cx_text(title)
            scaling = axis.find(f"{_CX}valScaling")
            if scaling is not None:
                lo, hi = _num(scaling.get("min")), _num(scaling.get("max"))
                if lo is not None and hi is not None and lo >= hi:
                    lo = hi = None
                spec.update(min=lo, max=hi)
                out["axis_y"] = spec
            elif axis.find(f"{_CX}catScaling") is not None and "axis_x" not in out:
                out["axis_x"] = spec
        return out


def _find_text(el: ElementTree.Element, path: str) -> str | None:
    found = el.find(path)
    return found.text if found is not None else None


def _cx_text(title: ElementTree.Element) -> str:
    text = _find_text(title, f"{_CX}tx/{_CX}txData/{_CX}v") or _text(title.find(f"{_CX}tx/{_CX}rich"))
    return (text or "").strip()[:255]


def _bins(el: ElementTree.Element) -> dict[str, Any]:
    out: dict[str, Any] = {}
    size = _num(_val(el, "binSize", _CX))
    count = _num(_val(el, "binCount", _CX))
    if size is not None and size > 0:
        out["width"] = size
    elif count is not None and count >= 1:
        out["count"] = int(min(count, 1000))
    for key, attr in (("over", "overflow"), ("under", "underflow")):
        value = _num(el.get(attr))  # «auto» = sin ese intervalo
        if value is not None:
            out[key] = value
    return out


def _one_d(cats: str, values: str) -> str:
    """Las categorías de varios niveles (un rango de varias columnas o filas) quedan en el nivel de adentro: la última
    columna (o fila) del rango, la que va junto a los valores."""
    try:
        ref, vals = ch.parse_ref(cats), ch.parse_ref(values)
    except ValueError:
        return cats
    if ref is None or ref.sheet is None or None in (ref.r0, ref.c0, ref.r1, ref.c1):
        return cats
    assert ref.r0 is not None and ref.c0 is not None and ref.r1 is not None and ref.c1 is not None
    if ref.r0 == ref.r1 or ref.c0 == ref.c1:
        return cats
    by_row = vals is not None and vals.r0 is not None and vals.r0 == vals.r1
    if by_row:
        return ch.ref_formula(ref.sheet, ref.r1, ref.c0, ref.r1, ref.c1)
    return ch.ref_formula(ref.sheet, ref.r0, ref.c1, ref.r1, ref.c1)
