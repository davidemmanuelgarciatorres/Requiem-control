"""Gráficos en XLSX: el modelo de REQUIEM (`app/sheets/charts.py`) como gráfico de Excel (`xl/charts/chartN.xml`, el
`c:chartSpace` de DrawingML) y de vuelta.

Columnas, barras, líneas, áreas, circular, anillo, dispersión, burbujas, radial y los combinados (con eje secundario)
son gráficos de Excel con sus rangos (`'Hoja 1'!$B$2:$B$6`), así que en Excel y en LibreOffice siguen a las celdas;
llevan además los valores en caché para los visores que no calculan.

Histograma, Pareto, cascada y embudo son gráficos de Office 2016 (`cx:chart`) que LibreOffice no dibuja y openpyxl no
escribe: se guardan como el gráfico clásico que se ve igual (columnas, columnas con línea en el eje secundario,
columnas apiladas con una base invisible, barras apiladas centradas) con los valores ya calculados, que no cambian
si cambian las celdas, y con una extensión (`c:extLst`) que guarda el gráfico de REQUIEM: al importar el archivo en
REQUIEM vuelve a ser el gráfico original, con sus rangos.
"""

import json
import math
from collections.abc import Callable, Sequence
from typing import Any, cast
from xml.etree import ElementTree

from openpyxl.chart import (
    AreaChart,
    BarChart,
    BubbleChart,
    DoughnutChart,
    LineChart,
    PieChart,
    RadarChart,
    ScatterChart,
)
from openpyxl.chart._chart import ChartBase
from openpyxl.chart.axis import ChartLines, NumericAxis, TextAxis
from openpyxl.chart.chartspace import ChartContainer, ChartSpace
from openpyxl.chart.data_source import (
    AxDataSource,
    NumData,
    NumDataSource,
    NumFmt,
    NumRef,
    NumVal,
    StrData,
    StrRef,
    StrVal,
)
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.legend import Legend, LegendEntry
from openpyxl.chart.marker import DataPoint, Marker
from openpyxl.chart.pivot import PivotSource
from openpyxl.chart.plotarea import PlotArea
from openpyxl.chart.series import Series, SeriesLabel, XYSeries
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText, Text
from openpyxl.chart.title import Title, title_maker
from openpyxl.chart.trendline import Trendline
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
from openpyxl.xml.functions import SubElement

from app.sheets.calc.lexer import quote_sheet

C_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"
REQUIEM_NS = "https://requiem.mx/2026/spreadsheet/chart"
REQUIEM_EXT = "{5C1B3F0E-7A0E-4C3B-9C1E-52455155494D}"  # el identificador de la extensión de REQUIEM
DERIVED = ("histogram", "pareto", "waterfall", "funnel")  # los que se escriben con valores calculados
EMU_PT = 12700

# ---- colores (los mismos que dibuja la hoja: tema de Office 2013–2022)

ACCENTS = ("#4472C4", "#ED7D31", "#A5A5A5", "#FFC000", "#5B9BD5", "#70AD47")
_ORDERS = {
    "colorful1": (0, 1, 2, 3, 4, 5),
    "colorful2": (1, 3, 5, 0, 2, 4),
    "colorful3": (2, 4, 0, 1, 3, 5),
    "colorful4": (5, 4, 3, 2, 1, 0),
}


def _mix(color: str, toward: int, amount: float) -> str:
    n = int(color[1:], 16)
    ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255]
    return "#" + "".join(f"{round(v + (toward - v) * amount):02X}" for v in ch)


def palette_color(palette: str, i: int, count: int = 6) -> str:
    """El color de la serie (o del punto) `i`, como `paletteColor` de la hoja."""
    if palette.startswith("mono"):
        base = ACCENTS[int(palette[4:]) - 1] if palette[4:].isdigit() and 1 <= int(palette[4:]) <= 6 else ACCENTS[0]
        n = max(count, 1)
        t = 0.0 if n == 1 else (i % n) / (n - 1)
        return _mix(base, 0, 0.5 - t) if t < 0.5 else _mix(base, 255, (t - 0.5) * 1.2)
    order = _ORDERS.get(palette, _ORDERS["colorful1"])
    base = ACCENTS[order[i % 6]]
    rnd = (i // 6) % 3
    return base if rnd == 0 else _mix(base, 0, 0.4) if rnd == 1 else _mix(base, 255, 0.4)


def series_color(chart: dict[str, Any], i: int) -> str:
    s = chart["series"][i] if i < len(chart["series"]) else {}
    return s.get("color") or palette_color(chart["palette"], i, len(chart["series"]))


def _hex(color: str) -> str:
    return color[1:].upper()


def _fill(color: str | None) -> GraphicalProperties:
    """Relleno sólido (o ninguno) sin contorno."""
    if color:
        return GraphicalProperties(solidFill=_hex(color), ln=LineProperties(noFill=True))
    return GraphicalProperties(noFill=True, ln=LineProperties(noFill=True))


def _line(color: str | None, width_pt: float) -> LineProperties:
    if not color or width_pt <= 0:
        return LineProperties(noFill=True)
    return LineProperties(solidFill=_hex(color), w=round(width_pt * EMU_PT))


# ---- la parte del paquete


class ChartPart:
    """Un gráfico como parte del paquete: openpyxl le da su número y lo guarda (ver `xlsx_drawings`)."""

    mime_type = ChartBase.mime_type
    _path = "/xl/charts/chart{0}.xml"  # el de ChartBase
    _id = 1

    def __init__(self, space: ChartSpace, original: dict[str, Any] | None) -> None:
        self.space = space
        self.original = original

    @property
    def path(self) -> str:
        return self._path.format(self._id)

    def _write(self) -> Any:
        tree = self.space.to_tree()
        if self.original is not None:  # el gráfico de REQUIEM, para volver a él al importar
            ext_lst = SubElement(tree, f"{{{C_NS}}}extLst")
            ext = SubElement(ext_lst, f"{{{C_NS}}}ext", uri=REQUIEM_EXT)
            SubElement(ext, f"{{{REQUIEM_NS}}}chart").text = json.dumps(self.original, ensure_ascii=False)
        return tree


# ---- escritura


Ref = Callable[[str | None], str | None]  # fórmula de REQUIEM → rango como va en el archivo (o None)


def build(
    obj: dict[str, Any],
    data: dict[str, Any] | None,
    ref: Ref,
    fallback: str = "Título del gráfico",
    book: str = "Libro.xlsx",
) -> ChartPart:
    """El gráfico `obj` (validado) con sus datos calculados (`chart_data.chart_values`; None si no se pudieron leer).
    `fallback`: el título automático de un gráfico con varias series (el de Excel en el idioma del libro); `book`: el
    nombre del archivo, con el que Excel nombra la tabla dinámica de un gráfico dinámico."""
    data = data or {"series": []}
    kind = obj["chart"]
    if kind in DERIVED:
        charts, legend_skip = _derived(obj, data)
    else:
        charts, legend_skip = _classic(obj, data, ref), []
    plot = PlotArea(_charts=charts)
    if obj.get("plot_fill"):
        plot.spPr = _fill(obj["plot_fill"])
    container = ChartContainer(plotArea=plot, plotVisOnly=not obj["hidden_data"], dispBlanksAs=obj["blanks"])
    title = obj["title"]
    if title is None:
        container.autoTitleDeleted = True
    else:
        container.autoTitleDeleted = False
        container.title = _title(title, 14, obj["text_color"]) if title else _auto_title(obj, data, ref, fallback)
    if obj["legend"] != "none":
        pos = {"right": "r", "left": "l", "top": "t", "bottom": "b"}[obj["legend"]]
        legend = Legend(legendPos=cast(Any, pos), overlay=False)
        legend.legendEntry = [LegendEntry(idx=i, delete=True) for i in legend_skip]
        container.legend = legend
    space = ChartSpace(chart=container, roundedCorners=False)
    source = (data or {}).get("pivot") if obj.get("pivot") else None
    if source:  # un gráfico dinámico: «[Libro.xlsx]Hoja 1!TablaDinámica1», como lo escribe Excel
        home = ref("=" + quote_sheet(str(source["sheet"])) + "!$A$1") or ""
        title = home.rsplit("!", 1)[0]
        title = title[1:-1].replace("''", "'") if title.startswith("'") and title.endswith("'") else title
        space.pivotSource = PivotSource(name=f"[{book}]{title}!{source['name']}", fmtId=0)
    space.spPr = GraphicalProperties(
        solidFill=_hex(obj["fill"]) if obj.get("fill") else None,
        noFill=True if not obj.get("fill") else None,
        ln=_line(obj.get("border"), 0.75),
    )
    space.txPr = _text_props(obj["text_color"], 10)
    original = None
    if kind in DERIVED:
        original = {k: v for k, v in obj.items() if k not in ("id", "r", "c", "x", "y", "w", "h", "group", "hidden")}
    return ChartPart(space, original)


def _text_props(color: str, size: float, bold: bool = False) -> RichText:
    props = CharacterProperties(sz=round(size * 100), b=bold, solidFill=_hex(color))
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=props), endParaRPr=CharacterProperties(), r=[])])


def _title(text: str, size: float, color: str) -> Title:
    title = title_maker(text)
    title.overlay = False
    for p in cast(Any, title).tx.rich.paragraphs:
        if p.pPr is not None:
            p.pPr.defRPr = CharacterProperties(sz=round(size * 100), b=False, solidFill=_hex(color))
    return title


def _auto_title(obj: dict[str, Any], data: dict[str, Any], ref: Ref, fallback: str) -> Title:
    """Título automático: el nombre de la serie si se dibuja una sola (unido a su celda, como el título de Excel que
    lee una celda; LibreOffice no lo pone solo) y, con varias, «Título del gráfico»."""
    drawn = (
        [0]
        if obj["chart"] in ("pie", "histogram", "pareto", "waterfall", "funnel")
        else [i for i, s in enumerate(obj["series"]) if not s.get("hide")]
    )
    if len(drawn) != 1:
        return _title(fallback, 14, obj["text_color"])
    i = drawn[0]
    spec = obj["series"][i]
    name = str((data["series"][i] if i < len(data["series"]) else {}).get("name") or spec.get("name") or "")
    f = ref(spec.get("name_ref"))
    if not name:
        return _title(fallback, 14, obj["text_color"])
    if not f:
        return _title(name, 14, obj["text_color"])
    tx = Text(strRef=StrRef(f=f, strCache=_str_cache([name])))
    tx.rich = None
    title = Title(overlay=False, tx=tx)
    title.txPr = _text_props(obj["text_color"], 14)
    return title


def _num_cache(values: Sequence[float | None], fmt: str | None) -> NumData:
    pts = [NumVal(idx=k, v=v) for k, v in enumerate(values) if v is not None and math.isfinite(v)]
    return NumData(formatCode=fmt or "General", ptCount=len(values), pt=pts)


def _str_cache(texts: list[str]) -> StrData:
    return StrData(ptCount=len(texts), pt=[StrVal(idx=k, v=t) for k, t in enumerate(texts)])


def _label(spec: dict[str, Any], d: dict[str, Any], ref: Ref) -> SeriesLabel | None:
    f = ref(spec.get("name_ref"))
    if f:
        return SeriesLabel(strRef=StrRef(f=f, strCache=_str_cache([str(d.get("name") or "")])))
    if spec.get("name"):
        return SeriesLabel(v=spec["name"])
    return None


def _labels(on: bool, percent: bool = False) -> DataLabelList:
    return DataLabelList(
        showLegendKey=False, showVal=on and not percent, showCatName=False, showSerName=False,
        showPercent=on and percent, showBubbleSize=False, showLeaderLines=False,
    )  # fmt: skip


def _trend(spec: dict[str, Any], color: str) -> Trendline:
    t = spec["trend"]
    kind = {"linear": "linear", "exp": "exp", "log": "log", "poly": "poly", "power": "power", "movavg": "movingAvg"}
    ln = LineProperties(solidFill=_hex(t.get("color") or color), w=round(1.5 * EMU_PT), prstDash="sysDot")
    line = GraphicalProperties(ln=ln)
    make: Any = Trendline  # (los tipos de openpyxl no admiten `spPr` aquí, aunque el esquema sí)
    trend: Trendline = make(
        name=t.get("name") or None,
        spPr=line,
        trendlineType=kind[t["kind"]],
        order=t["order"] if t["kind"] == "poly" else None,
        period=t["period"] if t["kind"] == "movavg" else None,
        forward=t["forward"] or None if t["kind"] != "movavg" else None,
        backward=t["backward"] or None if t["kind"] != "movavg" else None,
        dispRSqr=bool(t.get("r2")) and t["kind"] != "movavg",
        dispEq=bool(t.get("eq")) and t["kind"] != "movavg",
    )
    return trend


def _axis_setup(axis: Any, spec: dict[str, Any], pos: str, *, numeric: bool, text_color: str) -> None:
    axis.delete = not spec["show"]
    axis.axPos = pos
    axis.majorGridlines = ChartLines() if spec["grid"] else None
    if spec["grid"]:
        axis.majorGridlines.spPr = GraphicalProperties(ln=_line("#D9D9D9", 0.75))
    axis.title = _title(spec["title"], 10, text_color) if spec.get("title") else None
    axis.scaling.orientation = "maxMin" if spec["reverse"] else "minMax"
    axis.majorTickMark = "none" if numeric else "out"
    axis.minorTickMark = "none"
    axis.tickLblPos = "nextTo"
    axis.txPr = _text_props(text_color, 9)
    axis.spPr = GraphicalProperties(ln=_line("#BFBFBF", 0.75) if not numeric else LineProperties(noFill=True))
    if numeric:
        axis.scaling.min = spec["min"]
        axis.scaling.max = spec["max"]
        axis.scaling.logBase = 10 if spec["log"] else None
        axis.majorUnit = spec["major"]
        axis.numFmt = NumFmt(formatCode=spec["fmt"], sourceLinked=False) if spec.get("fmt") else None


def _classic(obj: dict[str, Any], data: dict[str, Any], ref: Ref) -> list[Any]:
    kind = obj["chart"]
    groups: list[tuple[str, bool, list[int]]] = []  # (tipo, eje secundario, series)
    for i, s in enumerate(obj["series"]):
        if kind == "pie" and i > 0:
            break  # circular: solo la primera (LibreOffice dibujaría las demás como anillos)
        k = s.get("type") or kind
        a2 = bool(s.get("axis2"))
        g = next((g for g in groups if g[0] == k and g[1] == a2), None)
        if g is None:
            groups.append((k, a2, [i]))
        else:
            g[2].append(i)
    groups.sort(key=lambda g: g[1])  # el eje principal primero
    out = []
    for n, (k, a2, idx) in enumerate(groups):
        chart = _group_chart(obj, k)
        chart.ser = [s for i in idx if (s := _series(obj, data, i, k, ref)) is not None]
        if not chart.ser:
            continue
        _axes(obj, chart, k, a2, first=n == 0)
        out.append(chart)
    if not out:  # sin series que escribir (rangos eliminados): un gráfico vacío del mismo tipo
        chart = _group_chart(obj, kind if kind in ("column", "bar", "line", "area") else "column")
        chart.ser = []
        _axes(obj, chart, "column", False, first=True)
        out.append(chart)
    return out


def _group_chart(obj: dict[str, Any], kind: str) -> Any:
    grouping = obj["grouping"]
    chart: Any
    if kind in ("column", "bar"):
        chart = BarChart(barDir="col" if kind == "column" else "bar")
        chart.grouping = {"clustered": "clustered", "stacked": "stacked", "percent": "percentStacked"}[grouping]
        chart.gapWidth = obj["gap"]
        chart.overlap = 100 if grouping != "clustered" else obj["overlap"]
        chart.varyColors = False
        return chart
    if kind in ("line", "area"):
        chart = LineChart() if kind == "line" else AreaChart()
        chart.grouping = {"clustered": "standard", "stacked": "stacked", "percent": "percentStacked"}[grouping]
        chart.varyColors = False
        if kind == "line":
            chart.marker = True
        return chart
    if kind == "pie":
        return PieChart(varyColors=True, firstSliceAng=0)
    if kind == "doughnut":
        return DoughnutChart(varyColors=True, firstSliceAng=0, holeSize=obj["hole"])
    if kind == "scatter":
        chart = ScatterChart(scatterStyle="lineMarker")
        chart.varyColors = False
        return chart
    if kind == "bubble":
        chart = BubbleChart(varyColors=False, bubble3D=False, bubbleScale=100, showNegBubbles=False)
        return chart
    chart = RadarChart(radarStyle="marker")
    chart.varyColors = False
    return chart


def _axes(obj: dict[str, Any], chart: Any, kind: str, axis2: bool, first: bool) -> None:
    if kind in ("pie", "doughnut"):
        return
    color = obj["text_color"]
    horizontal = obj["chart"] == "bar"
    xy = kind in ("scatter", "bubble")
    if xy:
        chart.x_axis = NumericAxis(axId=10, crossAx=20)
        chart.y_axis = NumericAxis(axId=20, crossAx=10)
        _axis_setup(chart.x_axis, obj["axis_x"], "b", numeric=True, text_color=color)
        _axis_setup(chart.y_axis, obj["axis_y"], "l", numeric=True, text_color=color)
        return
    if not axis2:
        chart.x_axis = TextAxis(axId=10, crossAx=100)
        chart.y_axis = NumericAxis(axId=100, crossAx=10)
        _axis_setup(chart.x_axis, obj["axis_x"], "l" if horizontal else "b", numeric=False, text_color=color)
        _axis_setup(chart.y_axis, obj["axis_y"], "b" if horizontal else "l", numeric=True, text_color=color)
        chart.x_axis.noMultiLvlLbl = True
        if kind == "radar":
            chart.y_axis.crosses = "autoZero"
        return
    # Eje secundario: un eje de categorías oculto y un eje de valores al otro lado, como Excel
    chart.x_axis = TextAxis(axId=20, crossAx=200)
    chart.y_axis = NumericAxis(axId=200, crossAx=20)
    _axis_setup(chart.x_axis, {**obj["axis_x"], "show": False, "grid": False, "title": ""}, "b", numeric=False,
                text_color=color)  # fmt: skip
    _axis_setup(chart.y_axis, obj["axis_y2"], "r", numeric=True, text_color=color)
    chart.y_axis.majorGridlines = None
    chart.y_axis.crosses = "max"


def _series(obj: dict[str, Any], data: dict[str, Any], i: int, kind: str, ref: Ref) -> Series | None:
    spec = obj["series"][i]
    d: dict[str, Any] = data["series"][i] if i < len(data["series"]) else {"values": [], "name": ""}
    values_f = ref(spec.get("values"))
    if not values_f:
        return None  # el rango se eliminó (#REF!)
    color = series_color(obj, i)
    xy = kind in ("scatter", "bubble")
    s = XYSeries(idx=i, order=i) if xy else Series(idx=i, order=i)
    s.tx = _label(spec, d, ref)
    cats_f = ref(spec.get("cats"))
    if xy:
        s.yVal = NumDataSource(numRef=NumRef(f=values_f, numCache=_num_cache(d.get("values") or [], d.get("fmt"))))
        if cats_f and d.get("x_text"):
            s.xVal = AxDataSource(strRef=StrRef(f=cats_f, strCache=_str_cache(list(d.get("cats") or []))))
        elif cats_f:
            xs = d.get("x") or []
            s.xVal = AxDataSource(numRef=NumRef(f=cats_f, numCache=_num_cache(xs, d.get("x_fmt"))))
        if kind == "bubble":
            sizes_f = ref(spec.get("sizes"))
            n = len(d.get("values") or [])
            if sizes_f:
                s.bubbleSize = NumDataSource(numRef=NumRef(f=sizes_f, numCache=_num_cache(d.get("sizes") or [], None)))
            else:  # sin tamaños, todas iguales (Excel pide la lista)
                s.bubbleSize = NumDataSource(numLit=NumData(formatCode="General", ptCount=n,
                                                            pt=[NumVal(idx=k, v=1) for k in range(n)]))  # fmt: skip
    else:
        s.val = NumDataSource(numRef=NumRef(f=values_f, numCache=_num_cache(d.get("values") or [], d.get("fmt"))))
        if cats_f:
            s.cat = AxDataSource(strRef=StrRef(f=cats_f, strCache=_str_cache(list(d.get("cats") or []))))
    # Formato
    hidden = bool(spec.get("hide"))
    if kind in ("pie", "doughnut"):
        n = len(d.get("values") or [])
        s.dPt = [
            DataPoint(idx=k, spPr=GraphicalProperties(solidFill=_hex(palette_color(obj["palette"], k, n)),
                                                      ln=_line("#FFFFFF", 0.75)))
            for k in range(n)
        ]  # fmt: skip
    elif kind in ("line", "radar", "scatter"):
        lw = 0 if hidden else spec["lw"]
        s.spPr = GraphicalProperties(ln=_line(color, lw))
        s.smooth = bool(spec.get("smooth")) if kind != "radar" else None
        show_marker = (spec.get("marker") or lw == 0) and not hidden
        s.marker = Marker(symbol="circle", size=5, spPr=GraphicalProperties(solidFill=_hex(color),
                          ln=_line("#FFFFFF", 0.75))) if show_marker else Marker(symbol="none")  # fmt: skip
        if kind == "line":
            s.smooth = bool(spec.get("smooth"))
    else:
        s.spPr = GraphicalProperties(noFill=True) if hidden else _fill(color)
        if kind == "bubble" and not hidden:
            s.spPr = GraphicalProperties(solidFill=_hex(color))
        if kind in ("column", "bar"):
            s.invertIfNegative = False
    on = obj["labels"] if spec.get("labels") is None else bool(spec["labels"])
    if on and not hidden:
        s.dLbls = _labels(True, percent=kind in ("pie", "doughnut"))
    if spec.get("trend") and kind not in ("pie", "doughnut", "radar") and not hidden:
        s.trendline = _trend(spec, color)
    return s


# ---- histograma, Pareto, cascada y embudo (valores ya calculados)


def _lit_cats(texts: list[str]) -> AxDataSource:
    return AxDataSource(strLit=_str_cache(texts))


def _lit_vals(values: Sequence[float | None], fmt: str | None = None) -> NumDataSource:
    return NumDataSource(numLit=_num_cache(values, fmt))


def _lit_series(i: int, name: str, cats: list[str], values: Sequence[float | None], fill: str | None,
                fmt: str | None = None) -> Series:  # fmt: skip
    s = Series(idx=i, order=i)
    s.tx = SeriesLabel(v=name) if name else None
    s.cat = _lit_cats(cats)
    s.val = _lit_vals(values, fmt)
    s.spPr = _fill(fill)
    s.invertIfNegative = False
    return s


def _derived(obj: dict[str, Any], data: dict[str, Any]) -> tuple[list[Any], list[int]]:
    kind = obj["chart"]
    first = data["series"][0] if data["series"] else {"values": [], "name": "", "cats": None}
    name = str(first.get("name") or "")
    derived = data.get("derived") or {}
    color = series_color(obj, 0)
    on = obj["labels"] if not obj["series"] or obj["series"][0].get("labels") is None else obj["series"][0]["labels"]
    if kind in ("histogram", "pareto"):
        cats = list(derived.get("cats") or [])
        bars = BarChart(barDir="col", grouping="clustered")
        bars.gapWidth = obj["gap"]
        bars.varyColors = False
        s = _lit_series(0, name, cats, list(derived.get("values") or []), color)
        if on:
            s.dLbls = _labels(True)
        bars.ser = [s]
        _axes(obj, bars, "column", False, first=True)
        if kind == "histogram":
            return [bars], []
        line = LineChart(grouping="standard")
        line.varyColors = False
        p = _lit_series(1, "", cats, list(derived.get("cum") or []), None, "0%")
        p.spPr = GraphicalProperties(ln=_line(palette_color(obj["palette"], 1), 2.25))
        p.marker = Marker(symbol="circle", size=5, spPr=GraphicalProperties(solidFill=_hex(palette_color(obj["palette"],
                          1))))  # fmt: skip
        p.invertIfNegative = None
        line.ser = [p]
        _axes({**obj, "axis_y2": {**obj["axis_y2"], "min": 0, "max": 1, "fmt": "0%"}}, line, "line", True, first=False)
        return [bars, line], [1]
    if kind == "waterfall":
        return _waterfall(obj, first, derived, name, on)
    return _funnel(obj, first, color, name, on)


def _waterfall(
    obj: dict[str, Any], first: dict[str, Any], derived: dict[str, Any], name: str, on: bool
) -> tuple[list[Any], list[int]]:
    """Columnas apiladas: una base invisible y, por clase (aumento, disminución, total), la parte positiva y la
    negativa de cada barra (una barra que cruza el cero tiene las dos)."""
    starts = list(derived.get("start") or [])
    ends = list(derived.get("end") or [])
    n = len(starts)
    cats = [(first.get("cats") or [])[k] if k < len(first.get("cats") or []) else str(k + 1) for k in range(n)]
    totals = set(obj.get("totals") or [])
    values = list(first.get("values") or [])
    base: list[float | None] = []
    parts: dict[str, list[float | None]] = {f"{c}{sgn}": [None] * n for c in ("inc", "dec", "tot") for sgn in "+-"}
    for k in range(n):
        a, b = float(starts[k]), float(ends[k])
        lo, hi = min(a, b), max(a, b)
        v = float(values[k] or 0) if k < len(values) else 0.0
        klass = "tot" if k in totals else "inc" if v >= 0 else "dec"
        if lo >= 0:
            base.append(lo)
            parts[f"{klass}+"][k] = hi - lo
        elif hi <= 0:
            base.append(hi)
            parts[f"{klass}-"][k] = lo - hi
        else:
            base.append(0.0)
            parts[f"{klass}+"][k] = hi
            parts[f"{klass}-"][k] = lo
    chart = BarChart(barDir="col", grouping="stacked")
    chart.overlap = 100
    chart.gapWidth = min(obj["gap"], 150)
    chart.varyColors = False
    names = {"inc": "Aumento", "dec": "Disminución", "tot": "Total"}
    colors = {"inc": ACCENTS[0], "dec": ACCENTS[1], "tot": ACCENTS[2]}
    series = [_lit_series(0, "", cats, base, None)]
    skip = [0]
    shown: set[str] = set()
    for key in ("inc+", "dec+", "tot+", "inc-", "dec-", "tot-"):
        vals = parts[key]
        if all(v is None for v in vals):
            continue
        klass = key[:3]
        s = _lit_series(len(series), names[klass], cats, vals, colors[klass], first.get("fmt"))
        if on:
            s.dLbls = _labels(True)
        if klass in shown:
            skip.append(len(series))  # la parte negativa de una clase ya en la leyenda
        shown.add(klass)
        series.append(s)
    chart.ser = series
    _axes(obj, chart, "column", False, first=True)
    return [chart], skip


def _funnel(obj: dict[str, Any], first: dict[str, Any], color: str, name: str, on: bool) -> tuple[list[Any], list[int]]:
    """Barras apiladas centradas: un relleno invisible de (máximo − valor) / 2 y el valor, la primera arriba."""
    values = [max(float(v), 0.0) if v is not None else 0.0 for v in first.get("values") or []]
    n = len(values)
    cats = [(first.get("cats") or [])[k] if k < len(first.get("cats") or []) else str(k + 1) for k in range(n)]
    top = max(values, default=0.0)
    chart = BarChart(barDir="bar", grouping="stacked")
    chart.overlap = 100
    chart.gapWidth = obj["gap"]
    chart.varyColors = False
    pad = _lit_series(0, name, cats, [(top - v) / 2 for v in values], None)
    s = _lit_series(1, name, cats, values, color, first.get("fmt"))
    if on:
        s.dLbls = _labels(True)
    chart.ser = [pad, s]
    _axes({**obj, "axis_x": {**obj["axis_x"], "reverse": True}, "axis_y": {**obj["axis_y"], "show": False,
           "grid": False}}, chart, "bar", False, first=True)  # fmt: skip
    chart.x_axis.axPos = "l"
    return [chart], [0]


# ---- lectura


def original_of(root: ElementTree.Element) -> dict[str, Any] | None:
    """El gráfico de REQUIEM guardado en la extensión (histograma, Pareto, cascada y embudo), si está."""
    for ext in root.iter(f"{{{C_NS}}}ext"):
        if ext.get("uri") == REQUIEM_EXT:
            node = ext.find(f"{{{REQUIEM_NS}}}chart")
            if node is not None and node.text:
                try:
                    value = json.loads(node.text)
                except ValueError:
                    return None
                return value if isinstance(value, dict) else None
    return None
