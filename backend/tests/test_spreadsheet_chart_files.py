"""REQUIEM Spreadsheet — fase 4: gráficos en los archivos (XLSX).

Los gráficos de REQUIEM se guardan como gráficos de Excel con sus rangos (siguen a las celdas en Excel y en
LibreOffice) y se leen de vuelta; los gráficos de Excel y de LibreOffice se importan con sus series, ejes, títulos,
leyendas y colores. Histograma, Pareto, cascada y embudo van como el gráfico clásico que se ve igual, con una extensión
que devuelve el gráfico original al importar en REQUIEM; los de Office 2016 (`chartEx`) también se leen.
"""

import io
import zipfile

import pytest
from openpyxl import Workbook as XWorkbook
from openpyxl.chart import BarChart, BarChart3D, LineChart, PieChart, Reference, ScatterChart, Series, StockChart

from app.sheets.files import xlsx_chart_read as rd
from tests.test_spreadsheet import apply
from tests.test_spreadsheet_charts import chart, sales_book
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes

S = "='Hoja 1'!"


def every_chart():
    """Uno de cada tipo, con lo que se puede configurar."""
    two = chart()["series"]
    return [
        {**chart("g1", r=7, c=0), "title": "Ventas y gastos", "legend": "right", "labels": True, "gap": 80,
         "overlap": -20, "axis_y": {"min": 0, "max": 3000, "major": 500, "grid": True, "title": "MXN",
                                    "fmt": "$#,##0"}},
        {**chart("g2", r=7, c=6), "chart": "bar", "grouping": "stacked", "title": None, "legend": "top",
         "fill": None, "border": None},
        {**chart("g3", r=7, c=12), "chart": "line", "series": [{**two[0], "marker": True, "smooth": True, "lw": 3,
         "color": "#C00000", "trend": {"kind": "poly", "order": 3, "eq": True, "r2": True}}, two[1]]},
        {**chart("g4", r=20, c=0), "chart": "area", "grouping": "percent", "plot_fill": "#F2F2F2",
         "text_color": "#203864", "axis_x": {"reverse": True, "title": "Mes"}},
        {**chart("g5", r=20, c=6), "chart": "pie", "labels": True, "legend": "left"},
        {**chart("g6", r=20, c=12), "chart": "doughnut", "hole": 60},
        {**chart("g7", r=33, c=0), "chart": "scatter", "series": [{**two[0], "lw": 0, "marker": True,
         "trend": {"kind": "linear", "forward": 1}}]},
        {**chart("g8", r=33, c=6), "chart": "bubble", "series": [{**two[0], "cats": S + "$C$2:$C$6",
         "sizes": S + "$B$2:$B$6"}]},
        {**chart("g9", r=33, c=12), "chart": "radar", "series": [{**s, "marker": True} for s in two]},
        {**chart("g10", r=46, c=0), "series": [two[0], {**two[1], "type": "line", "axis2": True}],
         "axis_y2": {"min": 0, "max": 2000}, "legend": "bottom"},
        {**chart("g11", r=46, c=6), "chart": "histogram", "bins": {"count": 3}},
        {**chart("g12", r=46, c=12), "chart": "pareto"},
        {**chart("g13", r=59, c=0), "chart": "waterfall", "totals": [4]},
        {**chart("g14", r=59, c=6), "chart": "funnel", "series": [{**two[0], "color": "#70AD47"}]},
        {**chart("g15", r=59, c=12), "series": [{**s, "values": S + "$B$2:$B$6"} for s in two[:1]],
         "axis_y": {"log": True, "grid": False}, "blanks": "zero", "hidden_data": True},
    ]  # fmt: skip


def charts_of(sheet):
    return {o["name"]: o for o in sheet["objects"] if o["kind"] == "chart"}


def test_requiem_charts_travel_through_xlsx_and_come_back(client):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    mine = every_chart()
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [{**o, "name": o["id"]} for o in mine]})
    content = export(client, wb["id"]).content

    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        parts = sorted(n for n in zf.namelist() if n.startswith("xl/charts/chart"))
        assert len(parts) == len(mine)
        xml = {n: zf.read(n).decode() for n in parts}
    # Los clásicos llevan sus rangos (siguen a las celdas en Excel); los calculados, la extensión de REQUIEM.
    assert sum("'Hoja 1'!$B$2:$B$6" in x for x in xml.values()) >= 10
    assert sum(rd.CX_NS not in x and "requiem.mx/2026/spreadsheet/chart" in x for x in xml.values()) == 4

    got = upload(client, "Ventas.xlsx", content)
    sheet = got["workbook"]["sheets"][0]
    back = charts_of(sheet)
    assert set(back) == {o["id"] for o in mine}
    assert warning(got["report"], "objects") is None
    for o in mine:
        b = back[o["id"]]
        assert (b["chart"], b["r"], b["c"]) == (o.get("chart", "column"), o["r"], o["c"]), o["id"]
        assert abs(b["w"] - o["w"]) < 1 and abs(b["h"] - o["h"]) < 1
        drawn = o["series"][:1] if o.get("chart") == "pie" else o["series"]  # circular: solo la que se dibuja
        for s, t in zip(drawn, b["series"], strict=True):
            for key in ("values", "cats", "sizes", "name_ref", "type", "color", "marker", "smooth"):
                if key in s:
                    assert t[key] == s[key], (o["id"], key)
            assert t["axis2"] == s.get("axis2", False)
            if "trend" in s:
                assert {k: t["trend"][k] for k in s["trend"]} == s["trend"]
        for key in ("title", "legend", "labels", "grouping", "gap", "overlap", "hole", "fill", "border", "plot_fill",
                    "text_color", "blanks", "hidden_data", "bins", "totals"):  # fmt: skip
            if key in o:
                want = {**b[key], **o[key]} if isinstance(o[key], dict) else o[key]
                assert b[key] == want, (o["id"], key)
        for axis in ("axis_x", "axis_y", "axis_y2"):
            for key, value in o.get(axis, {}).items():
                assert b[axis][key] == value, (o["id"], axis, key)
    # Lo que un gráfico de Excel no guarda queda como estaba en REQUIEM: el título automático y el de una serie.
    assert back["g4"]["title"] == "" and back["g3"]["series"][0]["lw"] == 3


def excel_book() -> bytes:
    """Un libro con gráficos hechos en Excel (openpyxl): columnas con línea en el eje secundario, circular,
    dispersión de solo marcadores, columnas 3D y cotizaciones."""
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    for row in (("Mes", "Ventas", "Gastos", "Alto", "Bajo", "Cierre"), ("Ene", 10, 7, 5, 1, 3), ("Feb", 14, 9, 6, 2, 4),
                ("Mar", 9, 8, 7, 3, 5), ("Abr", 18, 11, 8, 4, 6)):  # fmt: skip
        ws.append(row)
    cats = Reference(ws, min_col=1, min_row=2, max_row=5)

    bars = BarChart()
    bars.title = "Ventas"
    bars.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True)
    bars.set_categories(cats)
    bars.y_axis.title = "MXN"
    line = LineChart()
    line.add_data(Reference(ws, min_col=3, min_row=1, max_row=5), titles_from_data=True)
    line.y_axis.axId = 200
    line.y_axis.crosses = "max"
    bars += line
    ws.add_chart(bars, "H2")

    pie = PieChart()
    pie.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True)
    pie.set_categories(cats)
    ws.add_chart(pie, "H20")

    scatter = ScatterChart()
    s = Series(Reference(ws, min_col=3, min_row=2, max_row=5), Reference(ws, min_col=2, min_row=2, max_row=5),
               title="Gasto contra venta")  # fmt: skip
    s.marker.symbol = "circle"
    s.graphicalProperties.line.noFill = True
    scatter.series.append(s)
    ws.add_chart(scatter, "P2")

    bars3d = BarChart3D()
    bars3d.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True)
    ws.add_chart(bars3d, "P20")

    stock = StockChart()
    stock.add_data(Reference(ws, min_col=4, min_row=1, max_col=6, max_row=5), titles_from_data=True)
    ws.add_chart(stock, "X2")
    return xlsx_bytes(book)


def test_charts_made_in_excel_are_imported(client):
    client.register("ana@example.com")
    got = upload(client, "Excel.xlsx", excel_book())
    sheet = got["workbook"]["sheets"][0]
    objs = [o for o in sheet["objects"] if o["kind"] == "chart"]
    assert len(objs) == 4  # el de cotizaciones no tiene equivalente
    combo, pie, scatter, bars3d = objs
    assert combo["chart"] == "column" and combo["title"] == "Ventas" and combo["axis_y"]["title"] == "MXN"
    assert [(s["values"], s["name_ref"], s["type"], s["axis2"]) for s in combo["series"]] == [
        ("=Datos!$B$2:$B$5", "=Datos!$B$1", None, False),  # (openpyxl escribe B1: en un gráfico es fija)
        ("=Datos!$C$2:$C$5", "=Datos!$C$1", "line", True),
    ]
    assert combo["series"][0]["cats"] == "=Datos!$A$2:$A$5" and (combo["r"], combo["c"]) == (1, 7)
    assert pie["chart"] == "pie" and pie["title"] == "" and pie["series"][0]["cats"] == "=Datos!$A$2:$A$5"
    sc = scatter["series"][0]
    assert scatter["chart"] == "scatter" and sc["name"] == "Gasto contra venta" and sc["lw"] == 0 and sc["marker"]
    assert sc["cats"] == "=Datos!$B$2:$B$5" and sc["values"] == "=Datos!$C$2:$C$5"
    assert bars3d["chart"] == "column"  # quedó en 2D
    assert set(warning(got["report"], "objects")["items"]) == {"chart_type", "chart_changed"}
    # Los valores se leen de las celdas, como cualquier gráfico de REQUIEM.
    r = client.get(f"/api/workbooks/{got['workbook']['id']}/sheets/{sheet['id']}/charts").json()
    assert r["charts"][combo["id"]]["series"][1]["values"] == [7, 9, 8, 11]


CHARTEX = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cx:chartSpace xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
  xmlns:cx="http://schemas.microsoft.com/office/drawing/2014/chartex">
 <cx:chartData><cx:data id="0">
  <cx:strDim type="cat"><cx:f>Datos!$A$2:$A$5</cx:f></cx:strDim>
  <cx:numDim type="val"><cx:f>Datos!$B$2:$B$5</cx:f></cx:numDim>
 </cx:data></cx:chartData>
 <cx:chart>
  <cx:title pos="t" align="ctr" overlay="0"><cx:tx><cx:txData><cx:v>Flujo</cx:v></cx:txData></cx:tx></cx:title>
  <cx:plotArea><cx:plotAreaRegion>
   <cx:series layoutId="{layout}" uniqueId="{{00000000-0000-0000-0000-000000000001}}">
    <cx:tx><cx:txData><cx:f>Datos!$B$1</cx:f><cx:v>Ventas</cx:v></cx:txData></cx:tx>
    <cx:dataLabels pos="outEnd"><cx:visibility seriesName="0" categoryName="0" value="1"/></cx:dataLabels>
    <cx:dataId val="0"/>
    <cx:layoutPr>{layout_pr}</cx:layoutPr>
   </cx:series>
  </cx:plotAreaRegion>
  <cx:axis id="0"><cx:catScaling gapWidth="0.5"/><cx:tickLabels/></cx:axis>
  <cx:axis id="1"><cx:valScaling/><cx:majorGridlines/><cx:tickLabels/></cx:axis>
  </cx:plotArea>
  <cx:legend pos="b" align="ctr" overlay="0"/>
 </cx:chart>
</cx:chartSpace>"""

FRAME = """<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">
 <mc:Choice xmlns:cx1="http://schemas.microsoft.com/office/drawing/2015/9/8/chartex" Requires="cx1">
  <xdr:graphicFrame macro="">
   <xdr:nvGraphicFramePr><xdr:cNvPr id="9" name="Cascada 1" descr="Flujo del año"/><xdr:cNvGraphicFramePr/>
   </xdr:nvGraphicFramePr>
   <xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>
   <a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/drawing/2014/chartex">
    <cx:chart xmlns:cx="http://schemas.microsoft.com/office/drawing/2014/chartex" r:id="rIdCx"/>
   </a:graphicData></a:graphic>
  </xdr:graphicFrame>
 </mc:Choice>
 <mc:Fallback><xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="9" name="Cascada 1"/><xdr:cNvSpPr/>
  </xdr:nvSpPr><xdr:spPr/><xdr:txBody><a:bodyPr/><a:p><a:r><a:t>Este gráfico no está disponible.</a:t></a:r></a:p>
  </xdr:txBody></xdr:sp></mc:Fallback>
</mc:AlternateContent>"""


DRAWING = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
 <xdr:oneCellAnchor><xdr:from><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>1</xdr:row><xdr:rowOff>0</xdr:rowOff>
  </xdr:from><xdr:ext cx="4572000" cy="2743200"/>{frame}<xdr:clientData/></xdr:oneCellAnchor>
</xdr:wsDr>"""


def with_chartex(layout: str, layout_pr: str) -> bytes:
    """El libro de Excel con su gráfico de columnas cambiado por un gráfico de Office 2016 (`chartEx`), como lo guarda
    Excel: en contenido alternativo, con un cuadro de texto para las versiones que no lo dibujan."""
    book = XWorkbook()
    ws = book.active
    ws.title = "Datos"
    for row in (("Mes", "Ventas"), ("Ene", 10), ("Feb", -4), ("Mar", 6), ("Total", 12)):
        ws.append(row)
    bars = BarChart()
    bars.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True)
    ws.add_chart(bars, "D2")
    src = zipfile.ZipFile(io.BytesIO(xlsx_bytes(book)))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/drawings/drawing1.xml":
                data = DRAWING.replace("{frame}", FRAME).encode()
            elif item.filename == "xl/drawings/_rels/drawing1.xml.rels":
                rel = ('<Relationship Id="rIdCx" Target="/xl/charts/chartEx1.xml" '
                       'Type="http://schemas.microsoft.com/office/2014/relationships/chartEx"/>')  # fmt: skip
                data = data.decode().replace("</Relationships>", rel + "</Relationships>").encode()
            elif item.filename == "[Content_Types].xml":
                ct = ('<Override PartName="/xl/charts/chartEx1.xml" '
                      'ContentType="application/vnd.ms-office.chartex+xml"/>')  # fmt: skip
                data = data.decode().replace("</Types>", ct + "</Types>").encode()
            zf.writestr(item, data)
        zf.writestr("xl/charts/chartEx1.xml", CHARTEX.format(layout=layout, layout_pr=layout_pr))
    return out.getvalue()


@pytest.mark.parametrize(
    ("layout", "layout_pr", "expected"),
    [
        ("waterfall", '<cx:subtotals><cx:idx val="3"/></cx:subtotals>', {"chart": "waterfall", "totals": [3]}),
        ("funnel", "", {"chart": "funnel"}),
        ("clusteredColumn", '<cx:binning intervalClosed="r" overflow="15"><cx:binCount val="4"/></cx:binning>',
         {"chart": "histogram", "bins": {"width": None, "count": 4, "over": 15, "under": None}}),
    ],
)  # fmt: skip
def test_office_2016_charts_are_imported(client, layout, layout_pr, expected):
    client.register("ana@example.com")
    got = upload(client, "Excel 2016.xlsx", with_chartex(layout, layout_pr))
    (obj,) = [o for o in got["workbook"]["sheets"][0]["objects"] if o["kind"] == "chart"]
    assert {k: obj[k] for k in expected} == expected
    assert obj["name"] == "Cascada 1" and obj["alt"] == "Flujo del año" and obj["title"] == "Flujo"
    assert obj["labels"] and obj["legend"] == "bottom" and obj["axis_y"]["grid"]
    s = obj["series"][0]
    assert s["values"] == "=Datos!$B$2:$B$5" and s["name_ref"] == "=Datos!$B$1"
    assert s["cats"] == (None if layout == "clusteredColumn" else "=Datos!$A$2:$A$5")
    assert warning(got["report"], "objects") is None


def test_office_2016_charts_without_equivalent_are_reported(client):
    client.register("ana@example.com")
    got = upload(client, "Excel 2016.xlsx", with_chartex("treemap", ""))
    assert not [o for o in got["workbook"]["sheets"][0]["objects"] if o["kind"] == "chart"]
    assert warning(got["report"], "objects")["items"] == ["chart_type"]


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_opens_our_charts_and_requiem_reads_its_charts(client, tmp_path):
    client.register("ana@example.com")
    wb, s1 = sales_book(client)
    mine = [o for o in every_chart() if o["id"] in ("g1", "g3", "g5", "g7", "g10")]
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [{**o, "name": o["id"]} for o in mine]})
    content = export(client, wb["id"]).content
    # LibreOffice abre el archivo con sus gráficos (cada uno un objeto incrustado del ODS que guarda).
    ods = libreoffice_convert(tmp_path, content, "graficos.xlsx", "ods")
    with zipfile.ZipFile(io.BytesIO(ods)) as zf:
        assert sum(1 for n in zf.namelist() if n.endswith("/content.xml") and n.startswith("Object")) == len(mine)
    # Y REQUIEM lee los gráficos que escribe LibreOffice en XLSX.
    again = libreoffice_convert(tmp_path, content, "graficos2.xlsx", "xlsx:Calc MS Excel 2007 XML")
    got = upload(client, "De LibreOffice.xlsx", again)
    objs = [o for o in got["workbook"]["sheets"][0]["objects"] if o["kind"] == "chart"]
    assert sorted(o["chart"] for o in objs) == ["column", "column", "line", "pie", "scatter"]
    combo = next(o for o in objs if len(o["series"]) == 2 and o["series"][1]["type"] == "line")
    assert combo["series"][1]["axis2"] and combo["series"][0]["values"] == S + "$B$2:$B$6"
    first = next(o for o in objs if o["chart"] == "column" and o["title"] == "Ventas y gastos")
    assert [s["values"] for s in first["series"]] == [S + "$B$2:$B$6", S + "$C$2:$C$6"]


def test_charts_follow_a_sheet_renamed_on_import():
    """Si una hoja del archivo tiene que cambiar de nombre al importar, sus gráficos la siguen (como las fórmulas)."""
    from app.sheets import drawings as dw
    from app.sheets.files.model import BookData, Report, SheetData
    from app.sheets.files.service import _follow_renamed_sheets

    sheet = SheetData(name="Hoja 1 (2)")
    sheet.objects = [dw.validate(chart())]
    book = BookData(sheets=[sheet], report=Report("xlsx"))
    _follow_renamed_sheets(book, {"hoja 1": "Hoja 1 (2)"})
    assert [s["values"] for s in sheet.objects[0]["series"]] == ["='Hoja 1 (2)'!$B$2:$B$6", "='Hoja 1 (2)'!$C$2:$C$6"]
