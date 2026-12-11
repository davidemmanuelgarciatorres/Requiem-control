"""Formato condicional en los archivos: XLSX al importar y exportar, y el paso común de cualquier formato a las reglas
de REQUIEM (`app.sheets.condformat`).

Al leer, cada formato deja en `SheetData.cond_formats` sus reglas en una forma neutra (ver `Neutral`): las claves de
`condformat.RuleSpec`, con cada valor que puede ser una fórmula como `{"formula": "=…"}` (sintaxis de REQUIEM con punto
decimal y «,» entre argumentos), `{"number": n}` o `{"text": "…"}`; más la celda desde la que están escritas las
fórmulas (`base`), los rangos y la prioridad (`priority`: la menor va primero). Al guardar el libro, `rules_for` las
escribe como en el libro destino (su separador decimal y su orden de día y mes) y las revisa igual que las del cuadro
de diálogo: la que no cumple se informa y no se importa.

XLSX: openpyxl no conserva el orden de `sqref` (las fórmulas de una regla están escritas desde la primera celda de su
primer rango) ni la extensión `x14` de Excel 2010+ (barras de datos con eje, color para negativos y relleno sólido;
los conjuntos de iconos de estrellas, triángulos y cuadros; las reglas que leen otra hoja), así que las reglas se leen
del XML de cada hoja, con sus formatos diferenciales (`dxf`). Al exportar se escriben dentro del escritor de openpyxl
(`_write_formatting`), con el primer rango arriba a la izquierda (el que usan Excel y LibreOffice para las fórmulas) y,
cuando hace falta, la extensión `x14`: las barras de datos siempre la llevan, como en Excel.
"""

import contextlib
import io
import posixpath
import re
import uuid
import zipfile
from collections.abc import Callable
from typing import Any, cast, get_args
from xml.etree import ElementTree

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import BUILTIN_FORMATS_REVERSE, NumberFormat
from openpyxl.utils import get_column_letter
from openpyxl.worksheet import _writer as sheet_writer
from openpyxl.xml.functions import Element, SubElement
from pydantic import ValidationError

from app.errors import ApiError
from app.sheets import condformat, ranged, values
from app.sheets.calc.lexer import is_formula, tokenize
from app.sheets.files.formulas import convert_decimal, from_excel, to_excel
from app.sheets.files.model import Report, SheetData
from app.sheets.files.validations import Unsupported, _a1, _flag, _sheet_parts, formula, number, parse_sqref
from app.sheets.refs import Rect

# Regla leída de un archivo, antes de escribirse como en el libro destino (ver la explicación de arriba).
Neutral = dict[str, Any]

MAX_FILE_RULES = condformat.MAX_RULES * 2  # reglas que se leen por hoja (las demás se informan sin leerlas)
EXCEL_TEXT = 255  # lo más largo que Excel admite en un texto entre comillas dentro de una fórmula
ICON_SETS = frozenset(get_args(condformat.IconSet))
_LAST = 10**9  # prioridad de una regla que no dice la suya (van al final)
_SPEC_KEYS = ("type", "op", "period", "rank", "percent", "bottom", "below", "equal", "std_dev", "style", "stop")
_EXTERNAL = re.compile(r"\[\d+\]")  # [1]Hoja!A1: otro libro
_STRING = re.compile(r'^"((?:[^"]|"")*)"$', re.DOTALL)
_ERRORS = frozenset({"#NULL!", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A"})

# --------------------------------------------------------------------------- de la forma neutra a las reglas


def _input(bound: dict[str, Any] | None, decimal: str, dmy: bool, literal: bool) -> str | None:
    """Un valor neutro como se escribe en el cuadro de la regla, en el libro destino. `literal`: el texto se compara
    tal cual (reglas de texto); si no, un texto que REQUIEM leería como número, fecha o lógico va como fórmula."""
    if bound is None:
        return None
    if "formula" in bound:
        return convert_decimal(str(bound["formula"]), ".", decimal)
    if "number" in bound:
        return values.value_to_input({"t": "n", "v": float(bound["number"])}, decimal=decimal, dmy=dmy) or "0"
    text = str(bound["text"])
    typed = values.parse_input(text, decimal=decimal, dmy=dmy).value
    plain = typed is not None and typed.get("t") == "s" and typed.get("v") == text
    if is_formula(text) or (not literal and not plain):
        return '="' + text.replace('"', '""') + '"'
    return text


def _point(p: dict[str, Any], decimal: str, dmy: bool) -> condformat.Point:
    return condformat.Point(kind=p["kind"], value=_input(p.get("value"), decimal, dmy, False), color=p.get("color"))


def _rule(item: Neutral, decimal: str, dmy: bool) -> condformat.Rule:
    spec: dict[str, Any] = {k: item[k] for k in _SPEC_KEYS if item.get(k) is not None}
    literal = item.get("type") == "text"
    for key in ("f1", "f2"):
        spec[key] = _input(item.get(key), decimal, dmy, literal)
    if item.get("scale") is not None:
        spec["scale"] = [_point(p, decimal, dmy) for p in item["scale"]]
    if (bar := item.get("bar")) is not None:
        rest = {k: v for k, v in bar.items() if k not in ("low", "high") and v is not None}
        low, high = _point(bar["low"], decimal, dmy), _point(bar["high"], decimal, dmy)
        spec["bar"] = condformat.Bar(**rest, low=low, high=high)
    if (icons := item.get("icons")) is not None:
        marks = [
            condformat.Threshold(
                kind=p["kind"], value=_input(p.get("value"), decimal, dmy, False) or "", gte=p.get("gte", True)
            )
            for p in icons["points"]
        ]
        shown, reverse = icons.get("show_value", True), icons.get("reverse", False)
        spec["icons"] = condformat.Icons(set=icons["set"], points=marks, reverse=reverse, show_value=shown)
    cleaned = condformat.clean(condformat.RuleSpec(**spec), decimal, dmy)
    br, bc = item.get("base") or item["ranges"][0][:2]
    rule = condformat.Rule(**cleaned.model_dump(), id=condformat.new_id(), ranges=[[br, bc, br, bc]])
    placed = ranged.with_ranges(rule, [Rect(*x) for x in item["ranges"]], decimal)
    if placed is None:
        raise Unsupported("sin celdas")
    return placed


# Las reglas de Excel que no llevan fórmula, escritas como fórmula sobre la celda base (así guarda LibreOffice «celdas
# en blanco», que no tiene): se leen como la regla de Excel.
_AS_FORMULA = (
    (re.compile(r"^=LEN\(TRIM\(([A-Z]{1,3}[0-9]{1,7})\)\)=0$"), "blanks"),
    (re.compile(r"^=LEN\(TRIM\(([A-Z]{1,3}[0-9]{1,7})\)\)>0$"), "no_blanks"),
    (re.compile(r"^=ISERROR\(([A-Z]{1,3}[0-9]{1,7})\)$"), "errors"),
    (re.compile(r"^=NOT\(ISERROR\(([A-Z]{1,3}[0-9]{1,7})\)\)$"), "no_errors"),
)


def _plain(item: Neutral) -> Neutral:
    """Una regla de fórmula que es «celdas en blanco», «sin espacios en blanco», «con errores» o «sin errores» sobre
    su propia celda → esa regla."""
    bound = item.get("f1")
    if item.get("type") != "formula" or not isinstance(bound, dict) or not isinstance(bound.get("formula"), str):
        return item
    br, bc = item.get("base") or item["ranges"][0][:2]
    text = bound["formula"].upper()
    for pattern, kind in _AS_FORMULA:
        m = pattern.match(text)
        if m is not None and m.group(1) == f"{get_column_letter(bc + 1)}{br + 1}":
            return {k: v for k, v in item.items() if k not in ("f1", "f2")} | {"type": kind}
    return item


def rules_for(data: SheetData, settings: dict[str, Any], report: Report) -> list[dict[str, Any]]:
    """Las reglas de una hoja leída de un archivo, en orden de prioridad, listas para `workbook_sheets.cond_formats`."""
    decimal, dmy = str(settings.get("decimal", ".")), bool(settings.get("dmy", True))
    rules: list[condformat.Rule] = []
    for item in sorted(data.cond_formats, key=lambda x: x.get("priority", _LAST)):
        try:
            rule = _rule(_plain(item), decimal, dmy)
        except (Unsupported, ApiError, ValidationError, KeyError, TypeError, ValueError, IndexError):
            report.warn("conditional_formats", data.name)
            continue
        candidate = [*rules, rule]
        try:
            condformat.check_limits(candidate)
        except ApiError:
            report.warn("conditional_formats", data.name)
            continue
        rules = candidate
    return condformat.dump(rules)


def _rewrite_bound(bound: Any, rewrite: Callable[[str], str]) -> None:
    if isinstance(bound, dict) and "formula" in bound:
        bound["formula"] = rewrite(bound["formula"])


def follow_renamed(data: SheetData, rewrite: Callable[[str], str]) -> None:
    """Las fórmulas de las reglas siguen a las hojas que se renombraron al importar (`rewrite`: fórmula → fórmula)."""
    for item in data.cond_formats:
        _rewrite_bound(item.get("f1"), rewrite)
        _rewrite_bound(item.get("f2"), rewrite)
        for p in item.get("scale") or []:
            _rewrite_bound(p.get("value"), rewrite)
        if bar := item.get("bar"):
            _rewrite_bound(bar.get("low", {}).get("value"), rewrite)
            _rewrite_bound(bar.get("high", {}).get("value"), rewrite)
        if icons := item.get("icons"):
            for p in icons.get("points") or []:
                _rewrite_bound(p.get("value"), rewrite)


# --------------------------------------------------------------------------- XLSX: lectura

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
_XM = "http://schemas.microsoft.com/office/excel/2006/main"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_EXT_RULE = "{B025F937-C7B1-47D3-B67F-A62EFF666E3E}"  # dentro de una regla: su identificador en la extensión x14
_EXT_SHEET = "{78C0D931-6437-407d-A8EE-F0AAD7539E65}"  # al final de la hoja: las reglas de Excel 2010+
ElementTree.register_namespace("x14", _X14)
ElementTree.register_namespace("xm", _XM)

_CELL_OPS = {
    "between": "between",
    "notBetween": "not_between",
    "equal": "eq",
    "notEqual": "ne",
    "greaterThan": "gt",
    "lessThan": "lt",
    "greaterThanOrEqual": "ge",
    "lessThanOrEqual": "le",
}
_TEXT_TYPES = {
    "containsText": "contains",
    "notContainsText": "not_contains",
    "beginsWith": "begins",
    "endsWith": "ends",
}
_SIMPLE = {
    "containsBlanks": "blanks",
    "notContainsBlanks": "no_blanks",
    "containsErrors": "errors",
    "notContainsErrors": "no_errors",
    "duplicateValues": "duplicate",
    "uniqueValues": "unique",
}
_PERIODS = {
    "today": "today",
    "yesterday": "yesterday",
    "tomorrow": "tomorrow",
    "last7Days": "last_7_days",
    "thisWeek": "this_week",
    "lastWeek": "last_week",
    "nextWeek": "next_week",
    "thisMonth": "this_month",
    "lastMonth": "last_month",
    "nextMonth": "next_month",
}
_POINTS = {
    "min": "min",
    "max": "max",
    "num": "num",
    "percent": "percent",
    "percentile": "percentile",
    "formula": "formula",
    "autoMin": "auto",
    "autoMax": "auto",
}
_AXIS = {"automatic": "auto", "middle": "middle", "none": "none"}
_REF = r"\$?[A-Za-z]{1,3}\$?\d{1,7}"
# Las fórmulas que Excel guarda en las reglas de texto: de ellas sale lo que se busca (un texto o una fórmula).
_NEEDLES = {
    "contains": re.compile(rf"^NOT\(ISERROR\(SEARCH\((.+),{_REF}\)\)\)$", re.IGNORECASE | re.DOTALL),
    "not_contains": re.compile(rf"^ISERROR\(SEARCH\((.+),{_REF}\)\)$", re.IGNORECASE | re.DOTALL),
    "begins": re.compile(rf"^LEFT\({_REF},LEN\((.+)\)\)=(.+)$", re.IGNORECASE | re.DOTALL),
    "ends": re.compile(rf"^RIGHT\({_REF},LEN\((.+)\)\)=(.+)$", re.IGNORECASE | re.DOTALL),
}


def _value(text: str | None) -> dict[str, Any] | None:
    """Un valor del archivo (sin «=»): número o fórmula de Excel → forma neutra."""
    if text is None or not text.strip():
        return None
    text = text.strip()
    if (n := number(text)) is not None:
        return n
    return _formula(text)


def _formula(text: str | None) -> dict[str, Any]:
    if text is None or not text.strip() or _EXTERNAL.search(text):
        raise Unsupported(text or "")
    return formula(from_excel("=" + text.strip()))


def _cell_value(text: str | None) -> dict[str, Any] | None:
    """Un valor de «Valor de la celda»: un texto entre comillas se compara como texto."""
    if text is not None and (m := _STRING.match(text.strip())) is not None:
        return {"text": m.group(1).replace('""', '"')}
    return _value(text)


def _needle(op: str, text: str | None, attr: str | None) -> dict[str, Any]:
    """Lo que busca una regla de texto: de su fórmula (un texto o, si es una referencia, una fórmula) o, si no se
    reconoce, del atributo `text`."""
    m = _NEEDLES[op].match(text.strip()) if text else None
    if m is not None and (len(m.groups()) == 1 or m.group(1) == m.group(2)):
        found = m.group(1)
        if (s := _STRING.match(found)) is not None:
            return {"text": s.group(1).replace('""', '"')}
        try:
            return _formula(found)
        except Unsupported:
            # LibreOffice no duplica las comillas de adentro del texto en la fórmula (`SEARCH("a"b",A1)`): el atributo
            # `text` sí lo trae bien.
            if not attr:
                raise
            return {"text": attr}
    if attr is None or attr == "":
        raise Unsupported(text or "")
    return {"text": attr}


def _cfvo(el: ElementTree.Element) -> dict[str, Any]:
    """Un punto (`cfvo`): su tipo y su valor (atributo `val` o, en la extensión x14, `<xm:f>`)."""
    kind = _POINTS.get(el.get("type") or "")
    if kind is None:
        raise Unsupported(el.get("type") or "")
    if kind in ("auto", "min", "max"):
        return {"kind": kind, "value": None}
    text = el.get("val")
    if text is None:
        text = el.findtext(f"{{{_XM}}}f")
    found = _formula(text) if kind == "formula" else _value(text)
    if found is None:
        raise Unsupported(kind)
    return {"kind": kind, "value": found}


def _is_set(c: Any) -> bool:
    """Si el color está en el archivo (openpyxl pone 00000000 a los que faltan)."""
    return c is not None and not (getattr(c, "type", None) == "rgb" and str(getattr(c, "rgb", "")) == "00000000")


def _cond_style(st: dict[str, Any]) -> dict[str, Any] | None:
    try:
        return condformat.CondStyle.model_validate(st).model_dump(exclude_none=True) or None
    except ValidationError:  # se descarta solo la propiedad que no es válida
        ok = {}
        for k, v in st.items():
            try:
                condformat.CondStyle.model_validate({k: v})
                ok[k] = v
            except ValidationError:
                continue
        return ok or None


class _XlsxRules:
    """Las reglas de una hoja del archivo. `dxfs`: los formatos diferenciales del libro (openpyxl); `color`: un color
    de openpyxl → #RRGGBB (con los colores del tema)."""

    def __init__(
        self,
        name: str,
        dxfs: list[Any],
        flags: list[dict[str, bool]],
        color: Callable[[Any], str | None],
        report: Report,
    ) -> None:
        self.name = name
        self.dxfs = dxfs
        self.flags = flags  # negrita, cursiva y tachado de cada formato diferencial, como están en el archivo
        self.to_hex = color
        self.report = report
        self.items: list[Neutral] = []
        self.bars: dict[str, Neutral] = {}  # identificador x14 → barra de datos (la extensión la completa)
        self.seen = 0

    def read(self, stream: Any) -> list[Neutral]:
        for _event, el in ElementTree.iterparse(stream, events=("end",)):  # noqa: S314 - expat ≥ 2.4
            tag = el.tag
            if tag == f"{{{_MAIN}}}row":
                el.clear()  # las celdas no hacen falta aquí
            elif tag == f"{{{_MAIN}}}conditionalFormatting":
                self.block(el)
                el.clear()
            elif tag == f"{{{_X14}}}conditionalFormatting":
                self.block_x14(el)
                el.clear()
        return self.items

    # ---- bloques

    def add(self, make: Callable[[], Neutral]) -> None:
        self.seen += 1
        if self.seen > MAX_FILE_RULES:
            self.report.warn("conditional_formats", self.name)
            return
        try:
            self.items.append(make())
        except (Unsupported, ValidationError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            self.report.warn("conditional_formats", self.name)

    def block(self, el: ElementTree.Element) -> None:
        sqref = el.get("sqref") or ""
        pivot = _flag(el.get("pivot"))
        for rule in el.findall(f"{{{_MAIN}}}cfRule"):
            if pivot:  # de una tabla dinámica (REQUIEM todavía no tiene)
                self.report.warn("conditional_formats", self.name)
                continue
            self.add(lambda rule=rule: self.rule_2007(rule, sqref))  # type: ignore[misc]

    def block_x14(self, el: ElementTree.Element) -> None:
        sqref = el.findtext(f"{{{_XM}}}sqref") or ""
        pivot = _flag(el.get("pivot"))
        for rule in el.findall(f"{{{_X14}}}cfRule"):
            rid = (rule.get("id") or "").strip()
            if rule.get("type") == "dataBar" and rid in self.bars:
                item = self.bars.pop(rid)
                # Si la extensión no se puede leer, se queda como barra de Excel 2007.
                with contextlib.suppress(Unsupported, ValueError, TypeError, KeyError, IndexError, AttributeError):
                    self.complete_bar(item, rule.find(f"{{{_X14}}}dataBar"))
                continue
            if pivot:
                self.report.warn("conditional_formats", self.name)
                continue
            self.add(lambda rule=rule: self.rule_x14(rule, sqref))  # type: ignore[misc]

    def rule_2007(self, el: ElementTree.Element, sqref: str) -> Neutral:
        formulas = [f.text or "" for f in el.findall(f"{{{_MAIN}}}formula")]
        index = int(el.get("dxfId") or -1)
        dxf = self.dxfs[index] if 0 <= index < len(self.dxfs) else None
        flags = self.flags[index] if 0 <= index < len(self.flags) else {}
        item = self.rule(el, _MAIN, sqref, formulas, dxf, flags)
        ext_id = el.findtext(f"{{{_MAIN}}}extLst/{{{_MAIN}}}ext/{{{_X14}}}id")
        if item["type"] == "bar" and ext_id:
            self.bars[ext_id.strip()] = item
        return item

    def rule_x14(self, el: ElementTree.Element, sqref: str) -> Neutral:
        formulas = [f.text or "" for f in el.findall(f"{{{_XM}}}f")]
        dxf_el = el.find(f"{{{_X14}}}dxf")
        dxf = DifferentialStyle.from_tree(cast(Any, dxf_el)) if dxf_el is not None else None
        return self.rule(el, _X14, sqref, formulas, dxf, _font_flags(dxf_el))

    # ---- una regla

    def rule(
        self, el: ElementTree.Element, ns: str, sqref: str, formulas: list[str], dxf: Any, flags: dict[str, bool]
    ) -> Neutral:
        kind = el.get("type") or ""
        ranges = parse_sqref(sqref)
        priority = el.get("priority")
        item: Neutral = {
            "base": ranges[0][:2],
            "ranges": ranges,
            "priority": int(priority) if priority else _LAST,
            "stop": _flag(el.get("stopIfTrue")),
        }
        if kind == "cellIs":
            op = _CELL_OPS.get(el.get("operator") or "")
            if op is None or not formulas:
                raise Unsupported(kind)
            item.update(type="cell", op=op, f1=_cell_value(formulas[0]))
            if op in ("between", "not_between"):
                item["f2"] = _cell_value(formulas[1] if len(formulas) > 1 else None)
        elif kind == "expression":
            item.update(type="formula", f1=_formula(formulas[0] if formulas else None))
        elif kind in _TEXT_TYPES:
            op = _TEXT_TYPES[kind]
            item.update(type="text", op=op, f1=_needle(op, formulas[0] if formulas else None, el.get("text")))
        elif kind in _SIMPLE:
            item["type"] = _SIMPLE[kind]
        elif kind == "timePeriod":
            period = _PERIODS.get(el.get("timePeriod") or "")
            if period is None:
                raise Unsupported(kind)
            item.update(type="date", period=period)
        elif kind == "top10":
            item.update(
                type="top",
                rank=int(el.get("rank") or 10),
                percent=_flag(el.get("percent")),
                bottom=_flag(el.get("bottom")),
            )
        elif kind == "aboveAverage":
            item.update(
                type="average",
                below=not _flag(el.get("aboveAverage"), True),
                equal=_flag(el.get("equalAverage")),
                std_dev=int(el.get("stdDev") or 0),
            )
        elif kind == "colorScale":
            item.update(type="scale", scale=self.scale(el.find(f"{{{ns}}}colorScale"), ns))
        elif kind == "dataBar":
            item.update(type="bar", bar=self.bar(el.find(f"{{{ns}}}dataBar"), ns))
        elif kind == "iconSet":
            item.update(type="icons", icons=self.icons(el.find(f"{{{ns}}}iconSet"), ns))
        else:
            raise Unsupported(kind)
        if item["type"] in condformat.STYLE_TYPES:
            item["style"] = self.style(dxf, flags)
        return item

    def color(self, el: ElementTree.Element | None) -> str | None:
        if el is None:
            return None
        return self.to_hex(Color.from_tree(cast(Any, el)))

    def scale(self, el: ElementTree.Element | None, ns: str) -> list[dict[str, Any]]:
        if el is None:
            raise Unsupported("colorScale")
        points = el.findall(f"{{{ns}}}cfvo")
        colors = [self.color(c) for c in el.findall(f"{{{ns}}}color")]
        if len(points) not in (2, 3) or len(colors) != len(points) or None in colors:
            raise Unsupported("colorScale")
        return [{**_cfvo(p), "color": c} for p, c in zip(points, colors, strict=True)]

    def bar(self, el: ElementTree.Element | None, ns: str) -> dict[str, Any]:
        if el is None:
            raise Unsupported("dataBar")
        points = el.findall(f"{{{ns}}}cfvo")
        if len(points) != 2:
            raise Unsupported("dataBar")
        out: dict[str, Any] = {
            "color": self.color(el.find(f"{{{ns}}}color")) or condformat.Bar().color,
            "gradient": True,
            "negative": condformat.Bar().negative,
            "axis": "none",  # Excel 2007: sin eje (la extensión x14 dice dónde va)
            "show_value": _flag(el.get("showValue"), True),
            "low": _cfvo(points[0]),
            "high": _cfvo(points[1]),
        }
        if ns == _X14:  # una barra que solo está en la extensión
            self.complete_bar({"bar": out}, el)
        return out

    def complete_bar(self, item: Neutral, el: ElementTree.Element | None) -> None:
        """Lo que la extensión x14 agrega a una barra de datos: eje, relleno sólido, color de los negativos y los
        mínimos y máximos automáticos."""
        if el is None:
            return
        bar = item["bar"]
        points = el.findall(f"{{{_X14}}}cfvo")
        if len(points) == 2:
            bar["low"], bar["high"] = _cfvo(points[0]), _cfvo(points[1])
        bar["gradient"] = _flag(el.get("gradient"), True)
        bar["axis"] = _AXIS.get(el.get("axisPosition") or "automatic", "auto")
        if fill := self.color(el.find(f"{{{_X14}}}fillColor")):
            bar["color"] = fill
        negative = self.color(el.find(f"{{{_X14}}}negativeFillColor"))
        if _flag(el.get("negativeBarColorSameAsPositive")):
            bar["negative"] = bar["color"]
        elif negative:
            bar["negative"] = negative

    def icons(self, el: ElementTree.Element | None, ns: str) -> dict[str, Any]:
        if el is None:
            raise Unsupported("iconSet")
        name = el.get("iconSet") or "3TrafficLights1"
        if _flag(el.get("custom")) or name not in ICON_SETS:  # iconos mezclados a mano (Excel 2010+): todavía no
            raise Unsupported(name)
        points = el.findall(f"{{{ns}}}cfvo")
        if len(points) != condformat.icon_count(name):
            raise Unsupported(name)
        marks = []
        for p in points[1:]:  # el primero (desde 0 %) no es un umbral
            mark = _cfvo(p)
            if mark["kind"] not in ("num", "percent", "percentile", "formula"):
                raise Unsupported(mark["kind"])
            marks.append({**mark, "gte": _flag(p.get("gte"), True)})
        return {
            "set": name,
            "points": marks,
            "reverse": _flag(el.get("reverse")),
            "show_value": _flag(el.get("showValue"), True),
        }

    def style(self, dxf: Any, flags: dict[str, bool]) -> dict[str, Any] | None:
        """El formato diferencial de una regla → `CondStyle` (lo que no se puede representar se descarta). La negrita,
        la cursiva y el tachado salen de `flags`: openpyxl no distingue «sin negrita» de «no cambia la negrita»."""
        from app.sheets.files.xlsx_read import _BORDERS  # aquí y no arriba: xlsx_read usa este módulo

        if dxf is None:
            return None
        st: dict[str, Any] = {}
        fc = None
        for key, tag in (("b", "b"), ("i", "i"), ("s", "strike")):
            if tag in flags:
                st[key] = flags[tag]
        if (font := getattr(dxf, "font", None)) is not None:
            if font.u in ("single", "singleAccounting"):
                st["u"] = "single"
            elif font.u in ("double", "doubleAccounting"):
                st["u"] = "double"
            fc = self.to_hex(font.color) if _is_set(font.color) else None
        fill = getattr(dxf, "fill", None)
        if fill is not None and getattr(fill, "tagname", "") == "patternFill" and fill.patternType != "none":
            # En un formato diferencial el relleno sólido va en bgColor (con patternType="solid", en fgColor).
            order = (fill.fgColor, fill.bgColor) if fill.patternType == "solid" else (fill.bgColor, fill.fgColor)
            bg = next((hexv for c in order if _is_set(c) and (hexv := self.to_hex(c))), None)
            if bg:
                st["bg"] = bg
        # La hoja de REQUIEM es oscura: el texto negro (el automático de Excel) solo se guarda sobre un relleno.
        if fc is not None and (fc != "#000000" or "bg" in st):
            st["fc"] = fc
        if (border := getattr(dxf, "border", None)) is not None:
            for side, key in ((border.top, "bt"), (border.bottom, "bb"), (border.left, "bl"), (border.right, "br")):
                if side is not None and side.style:
                    shown = self.to_hex(side.color) if _is_set(side.color) else None
                    st[key] = {"s": _BORDERS.get(side.style, "thin"), "c": shown or "#000000"}
        if (nf := getattr(dxf, "numFmt", None)) is not None:
            code = {14: "dd/mm/yyyy", 22: "dd/mm/yyyy hh:mm"}.get(int(nf.numFmtId or -1)) or nf.formatCode
            if code and code != "General" and len(code) <= 64 and not any(ord(ch) < 32 for ch in code):
                st["nf"] = code
        return _cond_style(st)


def _font_flags(dxf: ElementTree.Element | None) -> dict[str, bool]:
    """Negrita, cursiva y tachado que el formato diferencial escribe (`<b/>`, `<i val="0"/>`…); los que no están no
    cambian la celda."""
    font = dxf.find(f"{{{_MAIN}}}font") if dxf is not None else None
    out: dict[str, bool] = {}
    for tag in ("b", "i", "strike"):
        el = font.find(f"{{{_MAIN}}}{tag}") if font is not None else None
        if el is not None:
            out[tag] = (el.get("val") or "1").strip().lower() not in ("0", "false")
    return out


def _dxf_flags(zf: zipfile.ZipFile) -> list[dict[str, bool]]:
    """`_font_flags` de cada formato diferencial de styles.xml (vacío si no se puede leer)."""
    try:
        root = ElementTree.fromstring(zf.read(_styles_part(zf)))  # noqa: S314 - expat ≥ 2.4
    except (KeyError, ElementTree.ParseError):
        return []
    dxfs = root.find(f"{{{_MAIN}}}dxfs")
    return [_font_flags(d) for d in dxfs.findall(f"{{{_MAIN}}}dxf")] if dxfs is not None else []


def _styles_part(zf: zipfile.ZipFile) -> str:
    """Dónde está styles.xml (casi siempre xl/styles.xml; se busca en las relaciones del libro)."""
    rels = ElementTree.fromstring(zf.read("_rels/.rels"))  # noqa: S314
    book = next(
        (
            r.get("Target") or ""
            for r in rels.iter(f"{{{_PKG}}}Relationship")
            if (r.get("Type") or "").endswith("/officeDocument")
        ),
        "xl/workbook.xml",
    ).lstrip("/")
    folder = posixpath.dirname(book)
    book_rels = ElementTree.fromstring(zf.read(posixpath.join(folder, "_rels", posixpath.basename(book) + ".rels")))  # noqa: S314
    for r in book_rels.iter(f"{{{_PKG}}}Relationship"):
        if (r.get("Type") or "").endswith("/styles"):
            target = r.get("Target") or ""
            return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
    return "xl/styles.xml"


def read_xlsx(
    content: bytes, sheets: list[SheetData], report: Report, dxfs: list[Any], color: Callable[[Any], str | None]
) -> None:
    """Las reglas de cada hoja del archivo en `SheetData.cond_formats` (las que no se pueden leer se informan)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            parts = _sheet_parts(zf)
            names = set(zf.namelist())
            flags = _dxf_flags(zf)
            for sheet in sheets:
                part = parts.get(sheet.name)
                if part is None or part not in names:
                    continue
                with zf.open(part) as stream:
                    sheet.cond_formats = _XlsxRules(sheet.name, dxfs, flags, color, report).read(stream)
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile):
        report.warn("conditional_formats")  # el libro se importa igual, sin sus reglas


# --------------------------------------------------------------------------- XLSX: escritura

# Las fórmulas que Excel guarda en las reglas que no las escriben (`{c}`: la primera celda de la regla).
_TEXT_FORMULAS = {
    "contains": "NOT(ISERROR(SEARCH({n},{c})))",
    "not_contains": "ISERROR(SEARCH({n},{c}))",
    "begins": "LEFT({c},LEN({n}))={n}",
    "ends": "RIGHT({c},LEN({n}))={n}",
}
_SIMPLE_FORMULAS = {
    "blanks": "LEN(TRIM({c}))=0",
    "no_blanks": "LEN(TRIM({c}))>0",
    "errors": "ISERROR({c})",
    "no_errors": "NOT(ISERROR({c}))",
}
_PERIOD_FORMULAS = {
    "today": "FLOOR({c},1)=TODAY()",
    "yesterday": "FLOOR({c},1)=TODAY()-1",
    "tomorrow": "FLOOR({c},1)=TODAY()+1",
    "last_7_days": "AND(TODAY()-FLOOR({c},1)<=6,FLOOR({c},1)<=TODAY())",
    "this_week": "AND(TODAY()-ROUNDDOWN({c},0)<=WEEKDAY(TODAY())-1,ROUNDDOWN({c},0)-TODAY()<=7-WEEKDAY(TODAY()))",
    "last_week": "AND(TODAY()-ROUNDDOWN({c},0)>=(WEEKDAY(TODAY())),TODAY()-ROUNDDOWN({c},0)<(WEEKDAY(TODAY())+7))",
    "next_week": "AND(ROUNDDOWN({c},0)-TODAY()>(7-WEEKDAY(TODAY())),ROUNDDOWN({c},0)-TODAY()<(15-WEEKDAY(TODAY())))",
    "this_month": "AND(MONTH({c})=MONTH(TODAY()),YEAR({c})=YEAR(TODAY()))",
    "last_month": "AND(MONTH({c})=MONTH(EDATE(TODAY(),0-1)),YEAR({c})=YEAR(EDATE(TODAY(),0-1)))",
    "next_month": "AND(MONTH({c})=MONTH(EDATE(TODAY(),0+1)),YEAR({c})=YEAR(EDATE(TODAY(),0+1)))",
}
_CELL_OPS_OUT = {v: k for k, v in _CELL_OPS.items()}
_TEXT_OUT = {v: k for k, v in _TEXT_TYPES.items()}
_SIMPLE_OUT = {v: k for k, v in _SIMPLE.items()}
_PERIODS_OUT = {v: k for k, v in _PERIODS.items()}
_AXIS_OUT = {v: k for k, v in _AXIS.items()}
_X14_ONLY_ICONS = frozenset({"3Stars", "3Triangles", "5Boxes"})


def _argb(color: str) -> str:
    return "FF" + color[1:].upper()


class _Dxf(DifferentialStyle):
    """Formato diferencial que también escribe los «no» explícitos (sin negrita, sin cursiva, sin tachado): openpyxl
    omite los valores falsos de la fuente."""

    # El metaclase de openpyxl arma estas listas con los campos propios de cada clase: se heredan las de la original.
    __attrs__ = DifferentialStyle.__attrs__
    __elements__ = DifferentialStyle.__elements__
    __nested__ = DifferentialStyle.__nested__

    def __init__(self, *args: Any, off: tuple[str, ...] = (), **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.off = off

    def to_tree(self, tagname: Any = None, idx: Any = None, namespace: Any = None) -> Any:
        el = super().to_tree(tagname, idx, namespace)
        if self.off:
            font = el.find("font")
            if font is None:
                font = Element("font")
                el.insert(0, font)
            for tag in self.off:
                font.insert(0, Element(tag, {"val": "0"}))
        return el

    def __eq__(self, other: object) -> bool:
        return super().__eq__(other) and getattr(other, "off", ()) == self.off

    def __hash__(self) -> int:
        return hash((super().__hash__(), self.off))


def _other_sheet(raw: str, decimal: str) -> bool:
    """Si la fórmula lee otra hoja (en Excel, esas reglas van en la extensión x14)."""
    return any(t.kind == "ref" and t.ref is not None and t.ref.sheet is not None for t in tokenize(raw[1:], decimal))


class _ExcelRules:
    """Las reglas de una hoja como elementos del XML de la hoja (se arman al guardar el libro)."""

    def __init__(self, book: Any, decimal: str, dmy: bool, sheets: dict[str, str]) -> None:
        self.book = book
        self.decimal = decimal
        self.dmy = dmy
        self.sheets = sheets
        self.cross = False  # la regla lee otra hoja

    def build(self, rules: list[condformat.Rule]) -> tuple[list[Any], Any]:
        blocks: list[Any] = []
        extra: list[Any] = []
        for priority, rule in enumerate(rules, start=1):
            try:
                main, x14 = self.rule(rule, priority)
            except Unsupported:
                continue  # una fórmula que Excel no podría leer: la regla no se exporta
            if main is not None:
                blocks.append(main)
            if x14 is not None:
                extra.append(x14)
        if not extra:
            return blocks, None
        ext_list = Element("extLst")
        ext = SubElement(ext_list, "ext", {"uri": _EXT_SHEET})
        SubElement(ext, f"{{{_X14}}}conditionalFormattings").extend(extra)
        return blocks, ext_list

    # ---- valores

    def excel(self, raw: str | None) -> str:
        """Una fórmula de la regla (ya escrita desde la primera celda) como va en el archivo, sin «=»."""
        out = to_excel(raw, self.decimal, self.sheets) if raw is not None and is_formula(raw) else None
        if out is None or raw is None:
            raise Unsupported(raw or "")
        self.cross = self.cross or _other_sheet(raw, self.decimal)
        return ILLEGAL_CHARACTERS_RE.sub("", out)

    def number(self, raw: str | None) -> str:
        parsed = values.parse_input(raw, decimal=self.decimal, dmy=self.dmy).value if raw else None
        if not parsed or parsed.get("t") != "n":
            raise Unsupported(raw or "")
        return values.value_to_input(parsed, decimal=".") or "0"

    def text(self, value: str) -> str:
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
        if len(value) > EXCEL_TEXT:
            raise Unsupported(value[:20])
        return '"' + value.replace('"', '""') + '"'

    def constant(self, raw: str) -> str:
        """Un valor escrito (no fórmula) de «Valor de la celda» como fórmula de Excel."""
        parsed = values.parse_input(raw, decimal=self.decimal, dmy=self.dmy).value
        if parsed is None:
            raise Unsupported(raw)
        t, v = parsed.get("t"), parsed.get("v")
        if t == "n":
            return values.value_to_input(parsed, decimal=".") or "0"
        if t == "b":
            return "TRUE" if v else "FALSE"
        if t == "e":
            if str(v) not in _ERRORS:
                raise Unsupported(raw)
            return str(v)
        return self.text(str(v if v is not None else ""))

    def operand(self, raw: str | None) -> str:
        if raw is None:
            raise Unsupported("")
        return self.excel(raw) if is_formula(raw) else self.constant(raw)

    def point(self, kind: str, raw: str | None, low: bool) -> tuple[str, str | None, str]:
        """(tipo en Excel 2007, valor, tipo en la extensión x14) de un punto de escala, barra o icono."""
        if kind == "auto":
            return ("min" if low else "max"), None, ("autoMin" if low else "autoMax")
        if kind in ("min", "max"):
            return kind, None, kind
        value = self.excel(raw) if raw is not None and is_formula(raw) else self.number(raw)
        return kind, value, kind

    def dxf(self, style: condformat.CondStyle | None) -> _Dxf | None:
        from app.sheets.files.xlsx_write import excel_code  # aquí y no arriba: xlsx_write usa este módulo

        if style is None:
            return None
        font = fill = border = num = None
        if any(v is not None for v in (style.b, style.i, style.u, style.s, style.fc)):
            font = Font(
                b=style.b or None,
                i=style.i or None,
                u=style.u,
                strike=style.s or None,
                color=_argb(style.fc) if style.fc else None,
            )
        off = tuple(tag for tag, flag in (("b", style.b), ("i", style.i), ("strike", style.s)) if flag is False)
        if style.bg:
            fill = PatternFill(patternType="solid", fgColor=_argb(style.bg), bgColor=_argb(style.bg))
        sides = {}
        for key, side in (("bt", "top"), ("bb", "bottom"), ("bl", "left"), ("br", "right")):
            if b := getattr(style, key):
                sides[side] = Side(style=b.s, color=_argb(b.c))
        if sides:
            border = Border(
                top=sides.get("top"), bottom=sides.get("bottom"), left=sides.get("left"), right=sides.get("right")
            )
        if style.nf:
            code = excel_code(style.nf)
            fid = BUILTIN_FORMATS_REVERSE.get(code)
            if fid is None:  # los formatos propios comparten la numeración de los de las celdas
                fid = 164 + self.book._number_formats.add(code)
            num = NumberFormat(numFmtId=fid, formatCode=code)
        if font is None and fill is None and border is None and num is None and not off:
            return None
        return _Dxf(font=font, fill=fill, border=border, numFmt=num, off=off)

    # ---- una regla

    def rule(self, rule: condformat.Rule, priority: int) -> tuple[Any, Any]:
        """(bloque `conditionalFormatting`, bloque x14 o None) de una regla."""
        self.cross = False
        boxes = sorted(ranged.rects(rule), key=lambda x: (x.c0, x.r0, x.c1, x.r1))
        ar, ac = ranged.anchor(rule)
        dr, dc = boxes[0].r0 - ar, boxes[0].c0 - ac
        sqref = " ".join(_a1(x) for x in boxes)
        cell = f"{get_column_letter(boxes[0].c0 + 1)}{boxes[0].r0 + 1}"
        here = rule.map_formulas(lambda f: ranged.rebase(f, dr, dc, self.decimal) or f)
        t = here.type
        attrs: dict[str, str] = {}
        formulas: list[str] = []
        if t == "cell":
            op = here.op or "gt"
            attrs.update(type="cellIs", operator=_CELL_OPS_OUT[op])
            formulas.append(self.operand(here.f1))
            if op in ("between", "not_between"):
                formulas.append(self.operand(here.f2))
        elif t == "text":
            op = here.op or "contains"
            raw = here.f1 or ""
            needle = self.excel(raw) if is_formula(raw) else self.text(raw)
            attrs.update(type=_TEXT_OUT[op], operator=_TEXT_OUT[op] if op != "not_contains" else "notContains")
            attrs["text"] = ILLEGAL_CHARACTERS_RE.sub("", needle if is_formula(raw) else raw)
            formulas.append(_TEXT_FORMULAS[op].format(n=needle, c=cell))
        elif t in _SIMPLE_FORMULAS:
            attrs["type"] = _SIMPLE_OUT[t]
            formulas.append(_SIMPLE_FORMULAS[t].format(c=cell))
        elif t == "date":
            period = here.period or "today"
            attrs.update(type="timePeriod", timePeriod=_PERIODS_OUT[period])
            formulas.append(_PERIOD_FORMULAS[period].format(c=cell))
        elif t in ("duplicate", "unique"):
            attrs["type"] = _SIMPLE_OUT[t]
        elif t == "top":
            attrs.update(type="top10", rank=str(here.rank or 10))
            if here.percent:
                attrs["percent"] = "1"
            if here.bottom:
                attrs["bottom"] = "1"
        elif t == "average":
            attrs["type"] = "aboveAverage"
            if here.below:
                attrs["aboveAverage"] = "0"
            if here.equal:
                attrs["equalAverage"] = "1"
            if here.std_dev:
                attrs["stdDev"] = str(here.std_dev)
        elif t == "formula":
            attrs["type"] = "expression"
            formulas.append(self.excel(here.f1))
        elif t == "scale":
            return self.scale(here, priority, sqref)
        elif t == "bar":
            return self.bar(here, priority, sqref)
        elif t == "icons":
            return self.icons(here, priority, sqref)
        else:
            raise Unsupported(t)
        if here.stop:
            attrs["stopIfTrue"] = "1"
        dxf = self.dxf(here.style)
        if self.cross:  # Excel 2010+: las reglas que leen otra hoja van en la extensión, con su formato
            x14 = Element(f"{{{_X14}}}conditionalFormatting")
            el = SubElement(x14, f"{{{_X14}}}cfRule", {**attrs, "priority": str(priority), "id": _guid()})
            for f in formulas:
                SubElement(el, f"{{{_XM}}}f").text = f
            if dxf is not None:
                inline = dxf.to_tree()
                inline.tag = f"{{{_X14}}}dxf"
                el.append(inline)
            SubElement(x14, f"{{{_XM}}}sqref").text = sqref
            return None, x14
        block = Element("conditionalFormatting", {"sqref": sqref})
        el = SubElement(block, "cfRule", {**attrs, "priority": str(priority)})
        if dxf is not None:
            el.set("dxfId", str(self.book._differential_styles.add(dxf)))
        for f in formulas:
            SubElement(el, "formula").text = f
        return block, None

    def scale(self, rule: condformat.Rule, priority: int, sqref: str) -> tuple[Any, Any]:
        points = rule.scale or []
        written = [self.point(p.kind, p.value, i == 0) for i, p in enumerate(points)]
        colors = [_argb(p.color or "#FFFFFF") for p in points]
        if self.cross:
            x14, inner = self._x14_rule("colorScale", priority, sqref, "colorScale", {})
            for kind, value, _ in written:
                self._x14_cfvo(inner, kind, value, {})
            for c in colors:
                SubElement(inner, f"{{{_X14}}}color", {"rgb": c})
            return None, x14
        block, inner = self._rule_2007("colorScale", priority, sqref, "colorScale", {})
        for kind, value, _ in written:
            SubElement(inner, "cfvo", {"type": kind} | ({"val": value} if value is not None else {}))
        for c in colors:
            SubElement(inner, "color", {"rgb": c})
        return block, None

    def bar(self, rule: condformat.Rule, priority: int, sqref: str) -> tuple[Any, Any]:
        """Como Excel 2010+: la barra de Excel 2007 y, en la extensión x14, lo que Excel 2007 no tiene. Si un extremo
        lee otra hoja, Excel 2007 usa el menor y el mayor valor."""
        bar = rule.bar or condformat.Bar()
        low = self.point(bar.low.kind, bar.low.value, True)
        cross_low, self.cross = self.cross, False
        high = self.point(bar.high.kind, bar.high.value, False)
        cross_high = self.cross
        gid = _guid()
        attrs = {"minLength": "0", "maxLength": "100"} | ({} if bar.show_value else {"showValue": "0"})
        block, inner = self._rule_2007("dataBar", priority, sqref, "dataBar", attrs)
        for (kind, value, _), cross, fallback in ((low, cross_low, "min"), (high, cross_high, "max")):
            if cross:
                SubElement(inner, "cfvo", {"type": fallback})
            else:
                SubElement(inner, "cfvo", {"type": kind} | ({"val": value} if value is not None else {}))
        SubElement(inner, "color", {"rgb": _argb(bar.color)})
        ext = SubElement(SubElement(block.find("cfRule"), "extLst"), "ext", {"uri": _EXT_RULE})
        SubElement(ext, f"{{{_X14}}}id").text = gid
        x14 = Element(f"{{{_X14}}}conditionalFormatting")
        x_rule = SubElement(x14, f"{{{_X14}}}cfRule", {"type": "dataBar", "id": gid})
        x_bar = SubElement(
            x_rule,
            f"{{{_X14}}}dataBar",
            {
                "minLength": "0",
                "maxLength": "100",
                "gradient": "1" if bar.gradient else "0",
                "negativeBarColorSameAsPositive": "0",
                "axisPosition": _AXIS_OUT[bar.axis],
            },
        )
        for _kind, value, x_kind in (low, high):
            self._x14_cfvo(x_bar, x_kind, value, {})
        SubElement(x_bar, f"{{{_X14}}}negativeFillColor", {"rgb": _argb(bar.negative)})
        SubElement(x_bar, f"{{{_X14}}}axisColor", {"rgb": "FF000000"})
        SubElement(x14, f"{{{_XM}}}sqref").text = sqref
        return block, x14

    def icons(self, rule: condformat.Rule, priority: int, sqref: str) -> tuple[Any, Any]:
        icons = rule.icons
        if icons is None:
            raise Unsupported("icons")
        marks = [(self.point(p.kind, p.value, False), p.gte) for p in icons.points]
        attrs: dict[str, str] = {"iconSet": str(icons.set)}
        if not icons.show_value:
            attrs["showValue"] = "0"
        if icons.reverse:
            attrs["reverse"] = "1"
        first = (("percent", "0", "percent"), True)  # el primer icono va desde el 0 %
        if self.cross or icons.set in _X14_ONLY_ICONS:
            x14, inner = self._x14_rule("iconSet", priority, sqref, "iconSet", attrs)
            for (kind, value, _), gte in (first, *marks):
                self._x14_cfvo(inner, kind, value, {} if gte else {"gte": "0"})
            return None, x14
        block, inner = self._rule_2007("iconSet", priority, sqref, "iconSet", attrs)
        for (kind, value, _), gte in (first, *marks):
            extra = ({"val": value} if value is not None else {}) | ({} if gte else {"gte": "0"})
            SubElement(inner, "cfvo", {"type": kind} | extra)
        return block, None

    # ---- elementos

    def _rule_2007(self, kind: str, priority: int, sqref: str, tag: str, attrs: dict[str, str]) -> tuple[Any, Any]:
        block = Element("conditionalFormatting", {"sqref": sqref})
        el = SubElement(block, "cfRule", {"type": kind, "priority": str(priority)})
        return block, SubElement(el, tag, attrs)

    def _x14_rule(self, kind: str, priority: int, sqref: str, tag: str, attrs: dict[str, str]) -> tuple[Any, Any]:
        x14 = Element(f"{{{_X14}}}conditionalFormatting")
        el = SubElement(x14, f"{{{_X14}}}cfRule", {"type": kind, "priority": str(priority), "id": _guid()})
        inner = SubElement(el, f"{{{_X14}}}{tag}", attrs)
        SubElement(x14, f"{{{_XM}}}sqref").text = sqref
        return x14, inner

    def _x14_cfvo(self, parent: Any, kind: str, value: str | None, attrs: dict[str, str]) -> None:
        el = SubElement(parent, f"{{{_X14}}}cfvo", {"type": kind, **attrs})
        if value is not None:
            SubElement(el, f"{{{_XM}}}f").text = value


def _guid() -> str:
    return "{" + str(uuid.uuid4()).upper() + "}"


def write_xlsx(ws: Any, sheet: Any, settings: dict[str, Any], sheets: dict[str, str]) -> None:
    """Prepara las reglas de la hoja para `ws`: se escriben al guardar el libro (ver `_write_formatting`), cuando ya
    se conocen los formatos de número de todas las celdas. Las que Excel no puede representar se omiten."""
    rules = condformat.load(getattr(sheet, "cond_formats", None))
    if not rules:
        return
    decimal, dmy = str(settings.get("decimal", ".")), bool(settings.get("dmy", True))
    internals: Any = ws
    internals._requiem_cf = lambda book: _ExcelRules(book, decimal, dmy, sheets).build(rules)


# openpyxl escribe su propio formato condicional (sin la extensión x14 ni el orden de los rangos). Su escritor de hojas
# se envuelve: si la hoja trae `_requiem_cf`, después de lo suyo (nada, en las exportaciones de REQUIEM) se escriben
# los bloques de las reglas y, al final de la hoja, la extensión. Las demás hojas no cambian.
_sheet_writer: Any = sheet_writer.WorksheetWriter
_original_formatting = _sheet_writer.write_formatting
_original_tail = _sheet_writer.write_tail


def _write_formatting(self: Any) -> None:
    _original_formatting(self)
    build = getattr(self.ws, "_requiem_cf", None)
    if build is None:
        return
    blocks, ext = build(self.ws.parent)
    for el in blocks:
        self.xf.send(el)
    self._requiem_cf_ext = ext


def _write_tail(self: Any) -> None:
    _original_tail(self)
    ext = getattr(self, "_requiem_cf_ext", None)
    if ext is not None:
        self.xf.send(ext)


if getattr(_sheet_writer.write_formatting, "__name__", "") != "_write_formatting":
    _sheet_writer.write_formatting = _write_formatting
    _sheet_writer.write_tail = _write_tail
