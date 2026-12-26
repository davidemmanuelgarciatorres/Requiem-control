"""Preguntas y fórmulas en lenguaje natural, con reglas: sin modelo, sin costo y siempre con el mismo resultado.

«¿Cuánto vendió la zona norte en marzo?» → `=SUMAR.SI.CONJUNTO(Venta; Zona; "Norte"; Fecha; …)`. La respuesta es lo que
calcula esa fórmula con el motor de la hoja; aquí nunca se escribe una cifra. Si la petición no se entiende completa se
devuelve None (y entonces se le puede preguntar al modelo, si hay uno configurado): es mejor no contestar que contestar
otra cosa.
"""

import calendar
import re
from dataclasses import dataclass, field
from typing import Literal

from app.sheets.ai.table import Column, TableData, fold
from app.sheets.calc import xl
from app.sheets.calc.functions.base import REGISTRY
from app.sheets.refs import a1

Agg = Literal["sum", "average", "max", "min", "count", "distinct", "median"]

_MONTHS = {
    name: i + 1
    for names in (
        "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
        "january february march april may june july august september october november december",
    )
    for i, name in enumerate(names.split())
} | {"setiembre": 9}
# Palabra (sin acentos) → lo que pide. El orden importa: «cuántos distintos» es distintos.
_AGG: tuple[tuple[Agg, str], ...] = (
    ("distinct", r"distint\w+|unic\w+|diferentes|unique|distinct|different"),
    ("average", r"promedio\w*|media|average|mean|avg"),
    ("median", r"mediana|median"),
    ("max", r"maxim\w+|mayor|mayores|mas alt\w+|mas grande|highest|largest|biggest|max|maximum"),
    ("min", r"minim\w+|menor|menores|mas baj\w+|mas pequen\w+|lowest|smallest|min|minimum"),
    ("count", r"cuant[oa]s|contar|cuenta|conteo|numero de|cantidad de|how many|count|number of"),
    ("sum", r"suma\w*|total\w*|cuanto|cuanta|sum|how much|add up"),
)
_NUM = r"(-?\d[\d.,]*)"
_COMPARE: tuple[tuple[str, str], ...] = (
    (r"(?:entre|between)\s+" + _NUM + r"\s+(?:y|and)\s+" + _NUM, "between"),
    (r"(?:al menos|como minimo|minimo de|at least|>=)\s*" + _NUM, ">="),
    (r"(?:como maximo|a lo mas|maximo de|at most|<=)\s*" + _NUM, "<="),
    (
        r"(?:mayor(?:es)? (?:a|que|de)|mas de|superior(?:es)? a|arriba de|greater than|more than|over|>)\s*" + _NUM,
        ">",
    ),
    (r"(?:menor(?:es)? (?:a|que|de)|menos de|inferior(?:es)? a|debajo de|less than|under|below|<)\s*" + _NUM, "<"),
)  # fmt: skip
# Palabras que no cambian lo que se pide: si sobra otra, no se entendió todo.
_FILLER = set(
    """
    el la los las lo un una unos unas de del al a en con y e o que es son fue fueron hay cual cuales quien donde cuando
    para por como si donde mi mis me tu dame dime quiero necesito calcula calcular obten saca muestra
    formula valor valores
    columna todo toda todos todas solo entre cada tengo tenemos tuvo tiene tienen hubo se su sus registros filas datos
    veces celdas este esta mas menos favor hizo dinero
    the of in on is are was were what which who where when for by my give me show calculate get value values column all
    only and or to with has have had there rows records data if
    do does did i we cells please these most least money
    """.split()  # noqa: SIM905
)
# Un verbo dice qué se mide: «cuánto vendió» necesita una columna de ventas (con otra, no se contesta).
_VERBS: tuple[tuple[str, str], ...] = (
    (r"vend\w+|sold|sell\w*", r"vent|vend|sale|import|monto|total|ingres|revenue|amount"),
    (r"gast[aeo]\w*|spen[dt]\w*", r"gast|cost|egres|spen|expens|import|monto|amount"),
    (r"compr[aeo]\w*|bought|purchas\w*", r"compr|purchas|import|monto|total|amount"),
    (r"cobr[aeo]\w*|ingres[aeo]\w*|earned", r"cobr|ingres|vent|revenue|import|monto|amount"),
)


@dataclass
class Filter:
    col: Column
    op: str  # = > >= < <= between month year
    value: str | float = ""
    upper: float = 0
    year: int = 0
    month: int = 0


@dataclass
class Plan:
    kind: Literal["value", "groups", "row", "distinct"]
    formula: str = ""
    text: tuple[str, str] = ("", "")  # (es, en) lo que se calcula, en palabras
    nf: str | None = None
    notes: list[tuple[str, str]] = field(default_factory=list)
    # value: cómo se calcula cada grupo (para «qué zona vendió más»)
    agg: Agg = "sum"
    measure: Column | None = None
    group: Column | None = None
    by_month: bool = False
    lowest: bool = False
    filters: list[Filter] = field(default_factory=list)
    title: str = ""  # row: el encabezado propuesto
    row_formula: str = ""  # row: con {r} en lugar de la fila


def _stem(word: str) -> str:
    """Singular y plural son la misma palabra (ventas ≈ venta)."""
    for tail in ("es", "s"):
        if len(word) > 4 and word.endswith(tail):
            return word[: -len(tail)].rstrip("e") if tail == "es" else word[:-1].rstrip("e")
    return word.rstrip("e") if len(word) > 4 else word


def _find(words: list[str], used: list[bool], name: str) -> int | None:
    """Dónde aparece `name` (una o varias palabras seguidas) entre las palabras que quedan."""
    parts = [_stem(x) for x in fold(name).split()]
    if not parts:
        return None
    for i in range(len(words) - len(parts) + 1):
        if not any(used[i : i + len(parts)]) and [_stem(w) for w in words[i : i + len(parts)]] == parts:
            return i
    return None


class Reader:
    """Lee una petición contra las columnas de una tabla y va tachando lo que entiende."""

    def __init__(self, request: str, table: TableData) -> None:
        self.table = table
        self.raw = request
        self.words = fold(request).split()
        self.used = [False] * len(self.words)
        self.cols: list[tuple[int, Column]] = []
        self.filters: list[Filter] = []

    def _take(self, i: int, n: int) -> None:
        for k in range(i, i + n):
            self.used[k] = True

    def _phrase(self, pattern: str) -> re.Match[str] | None:
        """Busca en las palabras que quedan (las usadas no se ven) y tacha lo encontrado."""
        line = " ".join("\0" if u else w for w, u in zip(self.words, self.used, strict=True))
        m = re.search(rf"(?<![\w\0]){pattern}(?!\w)", line)
        if m:
            start = line[: m.start()].count(" ")
            self._take(start, m.group().count(" ") + 1)
        return m

    def columns(self) -> None:
        by_len = sorted(self.table.columns, key=lambda c: -len(fold(c.name).split()) * 100 - len(c.name))
        for col in by_len:
            if (i := _find(self.words, self.used, col.name)) is not None:
                self.cols.append((i, col))
                self._take(i, len(fold(col.name).split()))
        for col in self.table.columns:
            if col.name != col.letter and (
                m := re.search(rf"\b(?:columna|column|col) {col.letter.lower()}\b", " ".join(self.words))
            ):
                at = " ".join(self.words)[: m.start()].count(" ")
                if not self.used[at + 1]:
                    self.cols.append((at, col))
                    self._take(at, 2)
        self.cols.sort(key=lambda x: x[0])

    def categories(self) -> None:
        """«norte» → Zona = Norte, si es un valor de una columna de texto."""
        found: list[tuple[int, Column, str]] = []
        for col in self.table.of("text"):
            for key in sorted(col.counts, key=lambda k: -len(k)):
                name = fold(key)
                if len(name) < 2 or name in _FILLER:
                    continue
                if (i := _find(self.words, self.used, name)) is not None:
                    found.append((i, col, col.surface[key]))
                    self._take(i, len(name.split()))
                    break
        self.filters += [Filter(col, "=", value) for _, col, value in found]

    def comparisons(self) -> None:
        plain = _keep_numbers(self.raw)
        for pattern, op in _COMPARE:
            for m in re.finditer(pattern, plain):
                got = [_number(x) for x in m.groups()]
                if any(x is None for x in got):
                    continue
                before = [c for i, c in self.cols if c.kind == "number" and _position(plain, c) <= m.start()]
                measures = self.table.measures
                col = before[-1] if before else (measures[0] if len(measures) == 1 else None)
                if col is None:
                    continue
                self.filters.append(Filter(col, op, got[0] or 0.0, upper=(got[1] or 0.0) if len(got) > 1 else 0))
                for w in fold(m.group()).split():
                    if (i := _find(self.words, self.used, w)) is not None:
                        self._take(i, 1)
                return

    def dates(self) -> bool:
        """Mes y año. False si se pide un periodo y la tabla no tiene fechas."""
        month = next((i for i, w in enumerate(self.words) if w in _MONTHS and not self.used[i]), None)
        year = next((i for i, w in enumerate(self.words) if re.fullmatch(r"(19|20)\d\d", w) and not self.used[i]), None)
        if month is None and year is None:
            return True
        cols = self.table.of("date")
        if not cols:
            return False
        col = next((c for _, c in self.cols if c.kind == "date"), cols[0])
        y = int(self.words[year]) if year is not None else max(d.year for r in col.by_row if (d := col.date_of(r)))
        m = _MONTHS[self.words[month]] if month is not None else 0
        self.filters.append(Filter(col, "month" if m else "year", year=y, month=m))
        for i in (month, year):
            if i is not None:
                self._take(i, 1)
        return True

    def aggregate(self) -> Agg | None:
        for agg, pattern in _AGG:
            if self._phrase(rf"(?:{pattern})"):
                while self._phrase(rf"(?:{pattern})"):  # «cuánto es la suma»: dos palabras para lo mismo
                    pass
                return agg
        return None

    def leftovers(self) -> list[str]:
        return [w for w, u in zip(self.words, self.used, strict=True) if not u and w not in _FILLER]


def _keep_numbers(s: str) -> str:
    """Sin acentos ni mayúsculas, pero con los signos de comparación y los decimales."""
    import unicodedata

    plain = unicodedata.normalize("NFD", s.casefold())
    return "".join(ch for ch in plain if not unicodedata.combining(ch)).replace("$", "")


def _position(plain: str, col: Column) -> int:
    first = (fold(col.name).split() or [""])[0]
    return plain.find(_stem(first)) if first else len(plain)


def _number(text: str | None) -> float | None:
    """1,500 · 1500.50 · 12,5 → número (la coma seguida de tres cifras separa miles)."""
    if text is None:
        return None
    t = text.rstrip(".,")
    t = re.sub(r",(?=\d{3}(?:\D|$))", "", t).replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


# --------------------------------------------------------------------------- escribir la fórmula


class Writer:
    def __init__(self, table: TableData, spanish: bool) -> None:
        self.table = table
        self.spanish = spanish
        self.sep = ";" if table.decimal == "," else ","

    def fn(self, name: str, *args: str) -> str:
        return f"{REGISTRY[name].es if self.spanish else name}({self.sep.join(args)})"

    def n(self, x: float) -> str:
        return xl.general(x, self.table.decimal)

    def criteria(self, filters: list[Filter]) -> list[str]:
        out: list[str] = []
        for f in filters:
            span = self.table.span(f.col)
            if f.op == "=":
                text = re.sub(r"([*?~])", r"~\1", str(f.value)).replace('"', '""')
                out += [span, f'"={text}"' if text[:1] in "<>=" else f'"{text}"']
            elif f.op == "between":
                lo, hi = sorted((float(f.value), f.upper))
                out += [span, f'">={self.n(lo)}"', span, f'"<={self.n(hi)}"']
            elif f.op in ("month", "year"):
                m = f.month or 1
                end_y, end_m = (f.year + 1, 1) if not f.month or m == 12 else (f.year, m + 1)
                start = self.fn("DATE", str(f.year), str(m), "1")
                end = self.fn("DATE", str(end_y), str(end_m), "1")
                out += [span, f'">="&{start}', span, f'"<"&{end}']
            else:
                out += [span, f'"{f.op}{self.n(float(f.value))}"']
        return out

    def aggregate(self, agg: Agg, measure: Column | None, filters: list[Filter]) -> str | None:
        crit = self.criteria(filters)
        if agg == "count":
            if crit:
                return "=" + self.fn("COUNTIFS", *crit)
            return "=" + self.fn("COUNTA", self.table.span(measure or self.table.columns[0]))
        if measure is None:
            return None
        span = self.table.span(measure)
        if not crit:
            names = {"sum": "SUM", "average": "AVERAGE", "max": "MAX", "min": "MIN", "median": "MEDIAN"}
            return "=" + self.fn(names[agg], span)
        many = {"sum": "SUMIFS", "average": "AVERAGEIFS", "max": "MAXIFS", "min": "MINIFS"}
        return "=" + self.fn(many[agg], span, *crit) if agg in many else None


_AGG_WORDS: dict[Agg, tuple[str, str]] = {
    "sum": ("la suma de", "the sum of"),
    "average": ("el promedio de", "the average of"),
    "max": ("el valor más alto de", "the highest value of"),
    "min": ("el valor más bajo de", "the lowest value of"),
    "median": ("la mediana de", "the median of"),
    "count": ("cuántos registros hay", "how many records there are"),
    "distinct": ("cuántos valores distintos hay en", "how many distinct values there are in"),
}


def filter_words(filters: list[Filter], table: TableData) -> tuple[str, str]:
    es, en = [], []
    for f in filters:
        name = f"«{f.col.name}»"
        if f.op == "=":
            es.append(f"{name} es «{f.value}»")
            en.append(f"{name} is «{f.value}»")
        elif f.op == "between":
            lo, hi = table.fmt(float(f.value)), table.fmt(f.upper)
            es.append(f"{name} está entre {lo} y {hi}")
            en.append(f"{name} is between {lo} and {hi}")
        elif f.op == "year":
            es.append(f"{name} es de {f.year}")
            en.append(f"{name} is in {f.year}")
        elif f.op == "month":
            es.append(f"{name} es de {list(_MONTHS)[f.month - 1]} de {f.year}")
            en.append(f"{name} is in {calendar.month_name[f.month]} {f.year}")
        else:
            word = {">": "mayor que", ">=": "al menos", "<": "menor que", "<=": "como máximo"}[f.op]
            word_en = {">": "more than", ">=": "at least", "<": "less than", "<=": "at most"}[f.op]
            es.append(f"{name} es {word} {table.fmt(float(f.value))}")
            en.append(f"{name} is {word_en} {table.fmt(float(f.value))}")
    return (" y ".join(es), " and ".join(en))


def _describe(agg: Agg, measure: Column | None, filters: list[Filter], table: TableData) -> tuple[str, str]:
    es, en = _AGG_WORDS[agg]
    if measure is not None and agg != "count":
        es, en = f"{es} «{measure.name}»", f"{en} «{measure.name}»"
    if filters:
        w_es, w_en = filter_words(filters, table)
        es, en = f"{es} donde {w_es}", f"{en} where {w_en}"
    return es, en


_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|por ?ciento|percent)")
_GROUP_WORDS = {"por", "by", "per", "cada", "each", "mes", "month"}
_ROW_WORDS = re.compile(
    r"multipl\w*|producto|times|divi\w*|rest\w*|diferencia|difference|subtract\w*|minus|sum\w*|add|plus|total|"
    r"porcentaje|porciento|ciento|percent\w*|participacion|share|aument\w*|increment\w*|sub[ei]\w*|agreg\w*|"
    r"increase|raise|descuent\w*|descont\w*|reduc\w*|baj\w*|quita\w*|discount|decrease|fila|row|x"
)


def _shown(x: float) -> str:
    return f"{x:g}"


def _row_plan(reader: Reader, table: TableData, w: Writer) -> Plan | None:
    """Una cuenta por fila entre columnas: precio × cantidad, venta − costo, % del total…"""
    line = _keep_numbers(reader.raw)
    nums = [c for _, c in reader.cols if c.kind == "number"]

    def plan(expr: str, es: str, en: str, title: str, nf: str | None) -> Plan:
        return Plan("row", text=(es, en), nf=nf, title=title, row_formula=f"={expr}")

    share = re.search(r"(%|porcentaje|porciento|por ciento|percent\w*|participacion|share)", line)
    if share and re.search(r"total", line) and len(nums) == 1 and not reader.filters:
        col = nums[0]
        total = w.fn("SUM", table.span(col))
        return plan(
            f"{col.letter}{{r}}/{total}",
            f"qué parte del total de «{col.name}» es cada fila",
            f"what share of the total of «{col.name}» each row is",
            f"% {col.name}",
            "0.0%",
        )
    pct = _PERCENT.search(line)
    if pct and len(nums) == 1 and not reader.filters:
        rate = _number(pct.group(1)) or 0.0
        up = re.search(r"\b(aument\w*|increment\w*|sub[ei]\w*|agreg\w*|suma\w*|mas|increase|raise|add|plus)\b", line)
        down = re.search(
            r"\b(descuent\w*|descont\w*|reduc\w*|baj\w*|rest\w*|quita\w*|menos|discount|decrease|reduce|minus)\b", line
        )
        if bool(up) == bool(down):
            return None
        sign, es, en = ("+", "aumentado", "increased by") if up else ("-", "con descuento de", "reduced by")
        col = nums[0]
        shown = f"{table.fmt(rate)}%"
        return plan(
            f"{col.letter}{{r}}*(1{sign}{w.n(rate)}%)",
            f"«{col.name}» {es} {shown}" if not up else f"«{col.name}» aumentado {shown}",
            f"«{col.name}» {en} {shown}",
            f"{col.name} {sign}{shown}",
            col.nf,
        )
    if len(nums) != 2 or reader.filters:
        return None
    a, b = nums
    ops: tuple[tuple[str, str, str, str], ...] = (
        (r"\bmultiplic\w*|\bmultiply\w*|\bproducto\b|\btimes\b|\bpor\b(?! ciento)|[*×]", "*", "por", "times"),
        (r"\bdivid\w*|\bdivide\w*|\bentre\b|/", "/", "entre", "divided by"),
        (r"\brest\w*|\bmenos\b|\bdiferencia\b|\bsubtract\w*|\bminus\b|\bdifference\b|\s-\s", "-", "menos", "minus"),
        (r"\bsum\w*|\bmas\b|\badd\b|\bplus\b|\+", "+", "más", "plus"),
    )
    for pattern, sign, es, en in ops:
        if not re.search(pattern, line):
            continue
        # «resta el costo a la venta» = venta − costo
        if sign == "-" and re.search(r"\b(rest\w*|subtract)\b.*\b(a|al|from)\b", line):
            a, b = b, a
        nf = a.nf if sign in "+-" else (a.nf or b.nf if sign == "*" else None)
        return plan(
            f"{a.letter}{{r}}{sign}{b.letter}{{r}}",
            f"«{a.name}» {es} «{b.name}» en cada fila",
            f"«{a.name}» {en} «{b.name}» in each row",
            f"{a.name} {sign} {b.name}",
            nf,
        )
    return None


def understand(request: str, table: TableData, *, spanish: bool = True) -> Plan | None:
    """Lo que pide `request` sobre la tabla, o None si no se entiende todo."""
    reader = Reader(request, table)
    w = Writer(table, spanish)
    reader.columns()
    reader.categories()
    reader.comparisons()  # antes que las cuentas por fila: «suma del importe si la cantidad es mayor a 2» es un filtro
    row = _row_plan(reader, table, w)
    if row is not None:
        # Si sobra algo («…si…», otra cifra) no se entendió todo: no se propone una cuenta a medias.
        rate = _number(m.group(1)) if (m := _PERCENT.search(_keep_numbers(request))) else None
        rest = [x for x in reader.leftovers() if not _ROW_WORDS.fullmatch(x)]
        return None if any(rate is None or x not in fold(_shown(rate)).split() for x in rest) else row
    if not reader.dates():
        return None
    # Sin lo ya entendido: «más de 100» es una comparación, no «el que más».
    line = " ".join("-" if u and w not in _GROUP_WORDS else w for w, u in zip(reader.words, reader.used, strict=True))
    grouping = re.search(r"\b(por|by|per|cada|each)\b", line)
    asks_who = (
        re.match(r"(?:.*\b(?:en|in|de)\s)?(que|cual|cuales|quien|which|what|who)\b", line) is not None
        or re.search(r"\b(con|with)\b.*\b(mas|menos|mayor|menor|most|least|highest|lowest)\b", line) is not None
    )
    most = re.search(r"\b(mas|mayor|mejor|most|highest|best|top)\b", line)
    least = re.search(r"\b(menos|menor|peor|least|lowest|worst|fewest)\b", line)
    monthly = r"\b(por mes|mensual\w*|cada mes|que mes|by month|per month|monthly|each month|which month)\b"
    by_month = re.search(monthly, line) is not None
    groups = [c for _, c in reader.cols if c.kind in ("text", "logical")]
    numbers = [c for _, c in reader.cols if c.kind == "number"]
    group = groups[0] if groups and not any(f.col is groups[0] for f in reader.filters) else None
    wants_group = by_month or (group is not None and (grouping is not None or (asks_who and (most or least))))
    if wants_group:
        for word in ("mes", "month", "mensual", "monthly", "mejor", "peor", "best", "worst", "top"):
            if (i := _find(reader.words, reader.used, word)) is not None:
                reader._take(i, 1)
    agg = reader.aggregate()
    measures = table.measures
    notes: list[tuple[str, str]] = []
    measure = numbers[0] if numbers else None
    if agg is None and measure is not None and "total" in fold(measure.name).split():
        agg = "sum"  # «el total»: la columna se llama así
    for verb, names in _VERBS:
        if reader._phrase(rf"(?:{verb})") and measure is None:
            measure = next((c for c in measures if re.search(names, fold(c.name))), None)
            if measure is None:
                return None
    if measure is None and agg != "count" and not (agg == "distinct" and reader.cols):
        if len(measures) != 1 or (agg is None and not wants_group):
            return None
        measure = measures[0]
        only = f"«{measure.name}»"
        notes.append((f"Usé {only}, la única columna de números.", f"I used {only}, the only number column."))
    if agg == "distinct":
        measure = next((c for _, c in reader.cols), None)
    if wants_group:
        if agg in ("max", "min") and (most or least) and asks_who:
            agg = "sum"  # «qué zona tiene la mayor venta» → la suma más alta
        elif agg is None:
            agg = "sum"
    if agg is not None:  # «cuánto es la suma de…», «cuántos distintos»: ya se sabe qué se pide
        for word in ("cuanto", "cuanta", "cuantos", "cuantas", "how", "much", "many"):
            if (i := _find(reader.words, reader.used, word)) is not None:
                reader._take(i, 1)
    if agg is None or reader.leftovers():
        return None
    if by_month and not table.of("date"):
        return None
    if wants_group:
        if agg in ("distinct", "median"):
            return None
        return Plan(
            "groups",
            text=_describe(agg, measure, reader.filters, table),
            nf=measure.nf if measure is not None and agg != "count" else None,
            notes=notes,
            agg=agg,
            measure=measure,
            group=table.of("date")[0] if by_month else group,
            by_month=by_month,
            lowest=bool(least and not most),
            filters=reader.filters,
        )
    if agg == "distinct":
        if measure is None:
            return None
        words = _describe(agg, measure, reader.filters, table)
        return Plan("distinct", text=words, notes=notes, agg=agg, measure=measure, filters=reader.filters)
    if agg == "count" and measure is None and reader.cols and not reader.filters:
        measure = reader.cols[0][1]
        if measure.kind == "text" and len(measure.counts) < len(measure.by_row):
            # «¿Cuántos clientes hay?» con clientes repetidos: son los distintos, y se dice cuántos registros son.
            n = table.fmt(len(measure.by_row))
            notes.append((f"Se repiten: son {n} registros en total.", f"They repeat: {n} records in total."))
            words = _describe("distinct", measure, [], table)
            return Plan("distinct", text=words, notes=notes, agg="distinct", measure=measure)
    nf = measure.nf if measure is not None and agg != "count" else None
    if agg == "average" and nf is None:
        nf = "#,##0.00"
    formula = w.aggregate(agg, measure, reader.filters)
    if formula is None:
        return None
    return Plan(
        "value",
        formula=formula,
        text=_describe(agg, measure, reader.filters, table),
        nf=nf,
        notes=notes,
        agg=agg,
        measure=measure,
        filters=reader.filters,
    )


# --------------------------------------------------------------------------- por grupos


def _passes(f: Filter, r: int) -> bool:
    if f.op in ("month", "year"):
        d = f.col.date_of(r)
        return d is not None and d.year == f.year and (not f.month or d.month == f.month)
    x = f.col.by_row.get(r)
    if x is None:
        return False
    if f.op == "=":
        return x.shown.casefold() == str(f.value).casefold()
    n = x.number
    if n is None:
        return False
    v = float(f.value)
    if f.op == "between":
        lo, hi = sorted((v, f.upper))
        return lo <= n <= hi
    return {">": n > v, ">=": n >= v, "<": n < v, "<=": n <= v}[f.op]


def grouped(plan: Plan, table: TableData) -> list[tuple[str, float]]:
    """El valor de cada grupo, de mayor a menor (los meses, en orden; al buscar el menor, al revés)."""
    assert plan.group is not None
    values: dict[str, list[float]] = {}
    for r in range(table.r0, table.r1 + 1):
        if not all(_passes(f, r) for f in plan.filters):
            continue
        if plan.by_month:
            d = plan.group.date_of(r)
            key = f"{d.year}-{d.month:02d}" if d else ""
        else:
            x = plan.group.by_row.get(r)
            key = plan.group.surface[x.shown.casefold()] if x is not None and x.shown else ""
        if not key:
            continue
        if plan.agg == "count":
            values.setdefault(key, []).append(1.0)
        elif plan.measure is not None and (x := plan.measure.by_row.get(r)) is not None and x.number is not None:
            values.setdefault(key, []).append(x.number)
    out = []
    for key, xs in values.items():
        if plan.agg in ("sum", "count"):
            n = sum(xs)
        elif plan.agg == "average":
            n = sum(xs) / len(xs)
        else:
            n = max(xs) if plan.agg == "max" else min(xs)
        out.append((key, n))
    return sorted(out, key=(lambda t: t[1]) if plan.lowest else (lambda t: -t[1]))


def distinct(plan: Plan, table: TableData) -> int:
    """Cuántos valores distintos se ven en la columna (la hoja no tiene una función que lo cuente de una vez)."""
    assert plan.measure is not None
    rows = (r for r in plan.measure.by_row if all(_passes(f, r) for f in plan.filters))
    return len({plan.measure.by_row[r].shown.casefold() for r in rows} - {""})


def first_cell(plan: Plan, table: TableData, r: int) -> str:
    return plan.row_formula.replace("{r}", str(r + 1))


def where(r: int, c: int) -> str:
    return a1(r, c)
