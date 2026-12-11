"""Formato condicional en ODS: leerlo al importar y escribirlo al exportar.

LibreOffice guarda las reglas de cada hoja al final de la hoja, en `calcext:conditional-formats` (su extensión de
ODF): un `calcext:conditional-format` por rango, con sus entradas en orden de prioridad — condiciones
(`calcext:condition`: `>6`, `between(2,[.$L$1])`, `formula-is(MOD(ROW();2)=0)`, `top-elements(10)`,
`above-average`, `duplicate`, `contains-text("x")`, `is-error`…), fechas (`calcext:date-is`), escalas de color, barras
de datos y conjuntos de iconos. El formato que aplica cada condición es un estilo de celda con nombre (en styles.xml,
nombrado por su nombre visible) y las fórmulas van en OpenFormula, escritas desde `calcext:base-cell-address`.

ODF 1.2 (OpenOffice, Excel al guardar como ODS) solo tiene condiciones de valor de la celda y de fórmula, como
`style:map` dentro del estilo automático de las celdas. Se leen cuando el libro no trae la extensión; si la trae,
manda la extensión (como en LibreOffice, que escribe las dos).

Aquí están la gramática y el XML de las reglas; `ods_read` y `ods_write` los llaman. La forma neutra es la de
`condformats.Neutral`.
"""

import re
from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

from app.sheets import condformat, ranged, values
from app.sheets.calc.engine import parse_formula
from app.sheets.calc.lexer import is_formula
from app.sheets.files.condformats import ICON_SETS, MAX_FILE_RULES, Neutral
from app.sheets.files.model import Report
from app.sheets.files.odf_formulas import _split_unquoted, from_odf, odf_sheet, to_odf
from app.sheets.files.odf_validations import _closing, _strip_ns, _two, base_cell
from app.sheets.files.validations import Unsupported, number
from app.sheets.refs import MAX_COLS, MAX_ROWS, a1, col_index, col_letters

_CALCEXT = "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0"
_CELL = re.compile(r"^\$?(?:(?P<sheet>'(?:[^']|'')*'|[^'.]*)\.)?\$?(?P<col>[A-Za-z]{1,3})\$?(?P<row>[0-9]{1,7})$")
_STRING = re.compile(r'^"((?:[^"]|"")*)"$', re.DOTALL)
_COMPARE = re.compile(r"^(<=|>=|!=|<>|<|>|=)(.*)$", re.DOTALL)
_CALL = re.compile(r"^([A-Za-z][A-Za-z0-9-]*)\(")
_BROKEN_TEXT = re.compile(r'^([A-Za-z-]+)\(\s*(".*")\s*\)$', re.DOTALL)
_PREFIX = re.compile(r"^(?:of|oooc|msoxl):", re.IGNORECASE)
_OPS = {"=": "eq", "!=": "ne", "<>": "ne", ">": "gt", "<": "lt", ">=": "ge", "<=": "le"}
_OPS_OUT = {"eq": "=", "ne": "!=", "gt": ">", "lt": "<", "ge": ">=", "le": "<="}
_SIMPLE = {"duplicate": "duplicate", "unique": "unique", "is-error": "errors", "is-no-error": "no_errors"}
_SIMPLE_OUT = {v: k for k, v in _SIMPLE.items()}
_AVERAGE = {  # (por debajo, o igual)
    "above-average": (False, False),
    "below-average": (True, False),
    "above-equal-average": (False, True),
    "below-equal-average": (True, True),
}
_AVERAGE_OUT = {v: k for k, v in _AVERAGE.items()}
_TOP = {  # (por ciento, inferiores)
    "top-elements": (False, False),
    "bottom-elements": (False, True),
    "top-percent": (True, False),
    "bottom-percent": (True, True),
}
_TOP_OUT = {v: k for k, v in _TOP.items()}
_TEXT = {"contains-text": "contains", "not-contains-text": "not_contains", "begins-with": "begins", "ends-with": "ends"}
_TEXT_OUT = {v: k for k, v in _TEXT.items()}
_DATES = {
    "today": "today",
    "yesterday": "yesterday",
    "tomorrow": "tomorrow",
    "last-7-days": "last_7_days",
    "this-week": "this_week",
    "last-week": "last_week",
    "next-week": "next_week",
    "this-month": "this_month",
    "last-month": "last_month",
    "next-month": "next_month",
}
_DATES_OUT = {v: k for k, v in _DATES.items()}
_POINTS = {
    "minimum": "min",
    "maximum": "max",
    "auto-minimum": "auto",
    "auto-maximum": "auto",
    "number": "num",
    "percent": "percent",
    "percentile": "percentile",
    "formula": "formula",
}
_AXIS = {"automatic": "auto", "middle": "middle", "none": "none"}
_AXIS_OUT = {v: k for k, v in _AXIS.items()}
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _c(name: str) -> str:
    return f"{{{_CALCEXT}}}{name}"


def _absolute(r: int, c: int) -> str:
    return f"${col_letters(c)}${r + 1}"


# --------------------------------------------------------------------------- lectura: valores y fórmulas


def _formula(expr: str) -> str:
    """Una expresión de OpenFormula (sin «of:=») → fórmula de REQUIEM. Lanza Unsupported si REQUIEM no la puede leer
    o si apunta a otro archivo."""
    body = expr.strip()
    m = _PREFIX.match(body)
    prefix, body = (m.group(0), body[m.end() :]) if m else ("of:", body)
    if not body:
        raise Unsupported(expr)
    out, external = from_odf(prefix + (body if body.startswith("=") else "=" + body))
    if out is None or external or parse_formula(out, ".") is None:
        raise Unsupported(expr)
    return out


def _operand(text: str) -> dict[str, Any]:
    """Un valor de «Valor de la celda»: número, texto entre comillas o fórmula."""
    t = text.strip()
    if not t:
        raise Unsupported(text)
    if (n := number(t)) is not None:
        return n
    if (m := _STRING.match(t)) is not None:
        return {"text": m.group(1).replace('""', '"')}
    return {"formula": _formula(t)}


def _needle(text: str) -> dict[str, Any]:
    """Lo que busca una regla de texto. LibreOffice no duplica las comillas de adentro al guardar (`"a"b"`): si no es
    un texto bien escrito ni una fórmula, se toma lo de entre las comillas de los extremos."""
    t = text.strip()
    if (m := _STRING.match(t)) is not None:
        return {"text": m.group(1).replace('""', '"')}
    if number(t) is not None:
        return {"text": t}
    try:
        return {"formula": _formula(t)}
    except Unsupported:
        if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
            return {"text": t[1:-1]}
        raise


def _call(text: str) -> tuple[str, str] | None:
    """`nombre(argumentos)` → (nombre en minúsculas, argumentos), si el texto es exactamente esa llamada."""
    m = _CALL.match(text)
    if m is None:
        return None
    end = _closing(text, m.end() - 1)
    if text[end + 1 :].strip():
        raise Unsupported(text)
    return m.group(1).lower(), text[m.end() : end]


def condition(value: str | None) -> dict[str, Any]:
    """`calcext:value` de una condición → tipo y datos de la regla (sin rangos ni formato)."""
    v = (value or "").strip()
    low = v.lower()
    if low in _SIMPLE:
        return {"type": _SIMPLE[low]}
    if low in _AVERAGE:
        below, equal = _AVERAGE[low]
        return {"type": "average", "below": below, "equal": equal}
    try:
        called = _call(v)
    except Unsupported:
        # LibreOffice no duplica las comillas de adentro de un texto al guardar (`contains-text("a"b")`).
        m = _BROKEN_TEXT.match(v)
        if m is None or m.group(1).lower() not in _TEXT:
            raise
        called = m.group(1).lower(), m.group(2)
    if called is not None:
        name, args = called
        if name in ("between", "not-between"):
            a, b = _two(args)
            op = "between" if name == "between" else "not_between"
            return {"type": "cell", "op": op, "f1": _operand(a), "f2": _operand(b)}
        if name == "formula-is":
            return {"type": "formula", "f1": {"formula": _formula(args)}}
        if name in _TOP:
            rank = number(args)
            if rank is None or rank["number"] != int(rank["number"]) or not 1 <= rank["number"] <= condformat.MAX_RANK:
                raise Unsupported(v)
            percent, bottom = _TOP[name]
            return {"type": "top", "rank": int(rank["number"]), "percent": percent, "bottom": bottom}
        if name in _TEXT:
            return {"type": "text", "op": _TEXT[name], "f1": _needle(args)}
        raise Unsupported(v)
    m = _COMPARE.match(v)
    if m is not None:
        return {"type": "cell", "op": _OPS[m.group(1)], "f1": _operand(m.group(2))}
    raise Unsupported(v)


def map_condition(text: str | None) -> dict[str, Any]:
    """`style:condition` de ODF 1.2 (`cell-content()>5`, `cell-content-is-between(1,10)`,
    `is-true-formula(…)`) → tipo y datos de la regla."""
    body = _strip_ns(text or "")
    low = body.lower()
    for head, op in (("cell-content-is-between(", "between"), ("cell-content-is-not-between(", "not_between")):
        if low.startswith(head):
            called = _call(body)
            assert called is not None
            a, b = _two(called[1])
            return {"type": "cell", "op": op, "f1": _operand(a), "f2": _operand(b)}
    if low.startswith("is-true-formula("):
        called = _call(body)
        assert called is not None
        return {"type": "formula", "f1": {"formula": _formula(called[1])}}
    if low.startswith("cell-content()"):
        m = _COMPARE.match(body[len("cell-content()") :].strip())
        if m is not None:
            return {"type": "cell", "op": _OPS[m.group(1)], "f1": _operand(m.group(2))}
    raise Unsupported(body)


def ranges(text: str | None) -> list[list[int]]:
    """`Hoja1.A1:Hoja1.A6 'Hoja 1'.C9:'Hoja 1'.C10` → rangos [r0, c0, r1, c1] (la hoja no importa)."""
    out: list[list[int]] = []
    for part in _split_unquoted((text or "").strip(), " "):
        if not part.strip():
            continue
        ends = [_cell(x) for x in _split_unquoted(part.strip(), ":")]
        if len(ends) not in (1, 2):
            raise Unsupported(part)
        (r0, c0), (r1, c1) = ends[0], ends[-1]
        out.append([min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1)])
    if not out:
        raise Unsupported(text or "")
    return out


def _cell(text: str) -> tuple[int, int]:
    m = _CELL.match(text.strip())
    if m is None:
        raise Unsupported(text)
    r, c = int(m.group("row")) - 1, col_index(m.group("col").upper())
    if r < 0 or r >= MAX_ROWS or c >= MAX_COLS:
        raise Unsupported(text)
    return r, c


# --------------------------------------------------------------------------- lectura: elementos


def _point(el: ElementTree.Element) -> dict[str, Any]:
    kind = _POINTS.get(el.get(_c("type")) or "")
    if kind is None:
        raise Unsupported(el.get(_c("type")) or "")
    raw = (el.get(_c("value")) or "").strip()
    if kind in ("auto", "min", "max"):
        return {"kind": kind}
    if kind != "formula" and (n := number(raw)) is not None:
        return {"kind": kind, "value": n}
    if kind not in ("formula", "num"):  # un porcentaje o un percentil tienen que ser un número
        raise Unsupported(raw)
    return {"kind": "formula", "value": {"formula": _formula(raw)}}


def _color(el: ElementTree.Element, attr: str, default: str | None = None) -> str | None:
    value = el.get(_c(attr))
    return value.upper() if value and _HEX.match(value) else default


def _entry(el: ElementTree.Element, style_of: Callable[[str | None], dict[str, Any] | None]) -> Neutral | None:
    """Una entrada de `calcext:conditional-format` en la forma neutra (sin rangos). None si no es una entrada (algo de
    otro programa)."""
    tag = el.tag
    if tag == _c("condition"):
        item: Neutral = condition(el.get(_c("value")))
        item["base"] = base_cell(el.get(_c("base-cell-address")))
        item["style"] = style_of(el.get(_c("apply-style-name")))
        return item
    if tag == _c("date-is"):
        period = _DATES.get(el.get(_c("date")) or "")
        if period is None:  # este año, el año pasado…: REQUIEM llega hasta los meses, como Excel
            raise Unsupported(el.get(_c("date")) or "")
        return {"type": "date", "period": period, "style": style_of(el.get(_c("style")))}
    if tag == _c("color-scale"):
        points = []
        for entry in el.findall(_c("color-scale-entry")):
            p = _point(entry)
            p["color"] = _color(entry, "color", "#FFFFFF")
            points.append(p)
        if len(points) not in (2, 3) or any(p["kind"] == "auto" for p in points):
            raise Unsupported("color-scale")
        return {"type": "scale", "scale": points}
    if tag == _c("data-bar"):
        entries = el.findall(_c("formatting-entry"))
        if len(entries) != 2:
            raise Unsupported("data-bar")
        low, high = _point(entries[0]), _point(entries[1])
        if low["kind"] == "max" or high["kind"] == "min":
            raise Unsupported("data-bar")
        bar = {
            "color": _color(el, "positive-color", "#638EC6"),
            "gradient": el.get(_c("gradient"), "true") != "false",
            "negative": _color(el, "negative-color", "#FF0000"),
            "axis": _AXIS.get(el.get(_c("axis-position")) or "automatic", "auto"),
            "show_value": el.get(_c("show-value"), "true") != "false",
            "low": low,
            "high": high,
        }
        return {"type": "bar", "bar": bar}
    if tag == _c("icon-set"):
        return {"type": "icons", "icons": _icons(el)}
    if tag.startswith(_c("")):  # otra clase de regla de LibreOffice, que REQUIEM no conoce
        raise Unsupported(tag)
    return None  # de otro programa (otro espacio de nombres): no es una regla


def _icons(el: ElementTree.Element) -> dict[str, Any]:
    name = el.get(_c("icon-set-type")) or ""
    if name not in ICON_SETS:  # las caritas de LibreOffice no están en REQUIEM (ni en Excel)
        raise Unsupported(name)
    entries = el.findall(_c("formatting-entry"))
    count = condformat.icon_count(name)
    if len(entries) != count:
        raise Unsupported(name)
    reverse = False
    if el.get(_c("custom")) == "true":
        # Un conjunto propio: REQUIEM solo tiene los de siempre, en su orden o al revés (así se guarda «Invertir»).
        custom = [(x.get(_c("custom-iconset-name")), x.get(_c("custom-iconset-index"))) for x in el]
        custom = [(n, i) for n, i in custom if n is not None]
        forward = [(name, str(i)) for i in range(count)]
        if custom == forward[::-1]:
            reverse = True
        elif custom != forward:
            raise Unsupported(name)
    # LibreOffice guarda «Mostrar solo el icono» en la primera entrada (y otros programas, en el conjunto).
    shown = all(x.get(_c("show-value"), "true") != "false" for x in [el, *entries])
    points = []
    for entry in entries[1:]:  # la primera es el piso del primer icono
        p = _point(entry)
        if p["kind"] not in ("num", "percent", "percentile", "formula"):
            raise Unsupported(name)
        points.append({"kind": p["kind"], "value": p["value"], "gte": True})
    return {"set": name, "points": points, "reverse": reverse, "show_value": shown}


def read(
    el: ElementTree.Element,
    sheet: str,
    style_of: Callable[[str | None], dict[str, Any] | None],
    report: Report,
) -> list[Neutral]:
    """Las reglas de `calcext:conditional-formats` de una hoja, en orden de prioridad (las que no se pueden leer se
    informan)."""
    out: list[Neutral] = []
    for fmt in el:
        if fmt.tag != _c("conditional-format"):
            continue
        entries = list(fmt)
        try:
            boxes = ranges(fmt.get(_c("target-range-address")))
        except (Unsupported, ValueError):
            report.warn("conditional_formats", sheet, len(entries))
            continue
        for entry in entries:
            if len(out) >= MAX_FILE_RULES:
                report.warn("conditional_formats", sheet)
                continue
            try:
                item = _entry(entry, style_of)
            except (Unsupported, ValueError, KeyError, IndexError):
                report.warn("conditional_formats", sheet)
                continue
            if item is None:
                continue
            item["ranges"] = [list(b) for b in boxes]
            item["priority"] = len(out)
            out.append(item)
    return out


# --------------------------------------------------------------------------- escritura


class _Writer:
    def __init__(self, decimal: str, dmy: bool, sheets: set[str], style_name: Callable[[dict[str, Any]], str]):
        self.decimal = decimal
        self.dmy = dmy
        self.sheets = sheets
        self.style_name = style_name

    def expr(self, raw: str | None) -> str:
        """Una fórmula de la regla (ya escrita desde la celda base) en OpenFormula, sin «of:=»."""
        out = to_odf(raw, self.decimal, self.sheets) if raw is not None and is_formula(raw) else None
        if out is None or "#REF!" in out:
            raise Unsupported(raw or "")
        return out[len("of:=") :]

    def number(self, raw: str | None) -> str:
        parsed = values.parse_input(raw, decimal=self.decimal, dmy=self.dmy).value if raw else None
        if not parsed or parsed.get("t") != "n":
            raise Unsupported(raw or "")
        return values.value_to_input(parsed, decimal=".") or "0"

    @staticmethod
    def text(value: str) -> str:
        return '"' + value.replace('"', '""') + '"'

    def operand(self, raw: str | None) -> str:
        """Un valor de «Valor de la celda»: fórmula, o el valor escrito como constante de OpenFormula."""
        if raw is None:
            raise Unsupported("")
        if is_formula(raw):
            return self.expr(raw)
        parsed = values.parse_input(raw, decimal=self.decimal, dmy=self.dmy).value
        if parsed is None:
            raise Unsupported(raw)
        t, v = parsed.get("t"), parsed.get("v")
        if t == "n":
            return values.value_to_input(parsed, decimal=".") or "0"
        if t == "b":
            return "TRUE()" if v else "FALSE()"
        if t == "e":
            raise Unsupported(raw)
        return self.text(str(v if v is not None else ""))

    def point(self, kind: str, raw: str | None, low: bool, bar: bool) -> tuple[str, str]:
        """(tipo, valor) de un punto de escala, barra o icono."""
        if kind == "auto":
            return ("auto-minimum" if low else "auto-maximum"), "0"
        if kind in ("min", "max"):
            return ("minimum" if kind == "min" else "maximum"), "0"
        if kind == "formula" or (raw is not None and is_formula(raw)):
            if kind not in ("formula", "num"):
                raise Unsupported(raw or "")  # LibreOffice no tiene porcentajes ni percentiles con fórmula
            return "formula", self.expr(raw)
        name = {"num": "number", "percent": "percent", "percentile": "percentile"}[kind]
        return name, self.number(raw)

    def rule(self, rule: condformat.Rule, sheet: str) -> str:
        boxes = sorted(ranged.rects(rule), key=lambda x: (x.c0, x.r0, x.c1, x.r1))
        ar, ac = ranged.anchor(rule)
        here = ranged.rebased(rule, boxes[0].r0 - ar, boxes[0].c0 - ac, self.decimal)
        prefix = odf_sheet(sheet).removeprefix("$")

        def ref(r: int, c: int) -> str:
            return f"{prefix}.{a1(r, c)}"

        address = " ".join(
            ref(b.r0, b.c0) if (b.r0, b.c0) == (b.r1, b.c1) else f"{ref(b.r0, b.c0)}:{ref(b.r1, b.c1)}" for b in boxes
        )
        cell = a1(boxes[0].r0, boxes[0].c0)
        areas = [f"[.{_absolute(b.r0, b.c0)}:.{_absolute(b.r1, b.c1)}]" for b in boxes]
        body = self.entry(here, cell, ref(boxes[0].r0, boxes[0].c0), areas)
        return (
            f"<calcext:conditional-format calcext:target-range-address={quoteattr(address)}>{body}"
            "</calcext:conditional-format>"
        )

    def entry(self, rule: condformat.Rule, cell: str, base: str, areas: list[str]) -> str:
        t = rule.type
        if t == "scale":
            return self.scale(rule)
        if t == "bar":
            return self.bar(rule)
        if t == "icons":
            return self.icons(rule)
        style = self.style_name(rule.style.model_dump(exclude_none=True) if rule.style else {})
        if t == "date":
            period = _DATES_OUT[rule.period or "today"]
            return f"<calcext:date-is calcext:style={quoteattr(style)} calcext:date={quoteattr(period)}/>"
        value = self.condition(rule, cell, areas)
        return (
            f"<calcext:condition calcext:apply-style-name={quoteattr(style)} calcext:value={quoteattr(value)} "
            f"calcext:base-cell-address={quoteattr(base)}/>"
        )

    def condition(self, rule: condformat.Rule, cell: str, areas: list[str]) -> str:
        t = rule.type
        if t == "cell":
            op = rule.op or "gt"
            if op in ("between", "not_between"):
                name = "between" if op == "between" else "not-between"
                return f"{name}({self.operand(rule.f1)},{self.operand(rule.f2)})"
            return _OPS_OUT[op] + self.operand(rule.f1)
        if t == "text":
            raw = rule.f1 or ""
            needle = self.expr(raw) if is_formula(raw) else self.text(raw)
            return f"{_TEXT_OUT[rule.op or 'contains']}({needle})"
        if t in ("blanks", "no_blanks"):  # como LibreOffice al leer las de Excel
            return f"formula-is(LEN(TRIM([.{cell}])){'=' if t == 'blanks' else '>'}0)"
        if t in _SIMPLE_OUT:
            return _SIMPLE_OUT[t]
        if t == "top":
            return f"{_TOP_OUT[(rule.percent, rule.bottom)]}({rule.rank or 10})"
        if t == "average":
            if not rule.std_dev:
                return _AVERAGE_OUT[(rule.below, rule.equal)]
            # LibreOffice no tiene desviaciones estándar: la misma condición como fórmula (desviación de una muestra).
            data = ";".join(areas)
            sign, cmp = ("-", "<") if rule.below else ("+", ">")
            edge = f"AVERAGE({data}){sign}{rule.std_dev}*STDEV({data})"
            return f"formula-is(AND(ISNUMBER([.{cell}]);[.{cell}]{cmp}{edge}))"
        if t == "formula":
            return f"formula-is({self.expr(rule.f1)})"
        raise Unsupported(t)

    def scale(self, rule: condformat.Rule) -> str:
        points = rule.scale or []
        items = []
        for i, p in enumerate(points):
            kind, value = self.point(p.kind, p.value, i == 0, False)
            items.append(
                f'<calcext:color-scale-entry calcext:value={quoteattr(value)} calcext:type="{kind}" '
                f'calcext:color="{(p.color or "#FFFFFF").lower()}"/>'
            )
        return f"<calcext:color-scale>{''.join(items)}</calcext:color-scale>"

    def bar(self, rule: condformat.Rule) -> str:
        bar = rule.bar or condformat.Bar()
        ends = [self.point(p.kind, p.value, i == 0, True) for i, p in enumerate((bar.low, bar.high))]
        attrs = (
            f'calcext:positive-color="{bar.color.lower()}" calcext:negative-color="{bar.negative.lower()}" '
            f'calcext:gradient="{"true" if bar.gradient else "false"}" '
            f'calcext:axis-position="{_AXIS_OUT[bar.axis]}" calcext:axis-color="#000000" '
            'calcext:min-length="0" calcext:max-length="100"'
        )
        if not bar.show_value:
            attrs += ' calcext:show-value="false"'
        entries = "".join(
            f'<calcext:formatting-entry calcext:value={quoteattr(v)} calcext:type="{k}"/>' for k, v in ends
        )
        return f"<calcext:data-bar {attrs}>{entries}</calcext:data-bar>"

    def icons(self, rule: condformat.Rule) -> str:
        icons = rule.icons
        if icons is None:
            raise Unsupported("icons")
        count = condformat.icon_count(icons.set)
        attrs = f'calcext:icon-set-type="{icons.set}"'
        custom = ""
        if icons.reverse:  # LibreOffice no tiene «Invertir»: un conjunto propio con los mismos iconos al revés
            attrs += ' calcext:custom="true"'
            custom = "".join(
                f'<calcext:custom-iconset calcext:custom-iconset-name="{icons.set}" '
                f'calcext:custom-iconset-index="{i}"/>'
                for i in reversed(range(count))
            )
        hide = "" if icons.show_value else ' calcext:show-value="false"'
        # «Mostrar solo el icono» va en el conjunto y en la primera entrada (donde lo guarda y lo lee LibreOffice).
        entries = [f'<calcext:formatting-entry{hide} calcext:value="0" calcext:type="percent"/>']
        for p in icons.points:
            kind, value = self.point(p.kind, p.value, False, False)
            entries.append(f'<calcext:formatting-entry calcext:value={quoteattr(value)} calcext:type="{kind}"/>')
        return f"<calcext:icon-set {attrs}{hide}>{custom}{''.join(entries)}</calcext:icon-set>"


def write(
    rules: list[condformat.Rule],
    sheet: str,
    decimal: str,
    dmy: bool,
    sheets: set[str],
    style_name: Callable[[dict[str, Any]], str],
) -> str:
    """`calcext:conditional-formats` de una hoja ('' si no tiene reglas), una por regla en orden de prioridad. La que
    LibreOffice no podría leer no se escribe."""
    writer = _Writer(decimal, dmy, sheets, style_name)
    out = []
    for rule in rules:
        try:
            out.append(writer.rule(rule, sheet))
        except (Unsupported, KeyError, ValueError):
            continue
    return f"<calcext:conditional-formats>{''.join(out)}</calcext:conditional-formats>" if out else ""
