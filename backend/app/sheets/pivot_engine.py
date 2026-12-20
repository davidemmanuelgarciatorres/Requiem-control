"""El cálculo de una tabla dinámica: de los registros del origen a las celdas que se escriben en la hoja.

No lee ni escribe la base de datos (eso lo hacen `pivot_source.py` y las operaciones): recibe los títulos y los valores
del origen y devuelve, celda por celda, lo que va en el rango de la tabla dinámica, con su formato, además de dónde van
los botones (contraer y expandir, filtros) para que el navegador los dibuje.

Como Excel:
- Cada elemento de un campo es un valor distinto (sin distinguir mayúsculas). Las celdas vacías son «(en blanco)».
- Los elementos se ordenan de menor a mayor (números, luego textos, valores lógicos y errores; «(en blanco)» al final),
  o de mayor a menor, o por los valores de un campo de valores.
- Los elementos ocultos (el filtro de cada campo, también los del área Filtros) no cuentan en ningún total.
- Los subtotales van arriba de cada grupo (diseño compacto y de esquema) o abajo (tabular y las columnas); el total
  general, abajo y a la derecha.
- Un elemento contraído muestra solo su total.
- «Σ Valores» pone los campos de valores uno tras otro en las filas o en las columnas.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.sheets.calc import numfmt, xl
from app.sheets.calc.xl import BLANK, Value, XlError
from app.sheets.display import display
from app.sheets.pivots import VALUES, PivotError

MAX_OUTPUT_CELLS = 50_000  # celdas del resultado (las que puede escribir un solo cambio)
MAX_MARKS = 10_000
MAX_ITEMS = 10_000  # elementos que lista el filtro de un campo
PCT = "0.00%"
PLACEHOLDER = (18, 3)  # filas y columnas que reserva una tabla dinámica sin campos (como Excel)

WORDS: dict[str, dict[str, Any]] = {
    "es": {
        "rows": "Etiquetas de fila",
        "cols": "Etiquetas de columna",
        "grand": "Total general",
        "total": "Total {0}",
        "chart_total": "Total",  # la categoría o la serie de un gráfico dinámico sin campos en ese eje
        "total_value": "Total {0}",
        "blank": "(en blanco)",
        "all": "(Todas)",
        "multi": "(Varios elementos)",
        "values": "Valores",
        "quarter": "Trim.{0}",
        "parts": {"years": "Años", "quarters": "Trimestres", "months": "Meses", "days": "Días"},
        "months": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
        "fn": {
            "sum": "Suma de",
            "count": "Cuenta de",
            "average": "Promedio de",
            "max": "Máx. de",
            "min": "Mín. de",
            "product": "Producto de",
            "countNums": "Contar números de",
            "stdDev": "Desvest de",
            "stdDevp": "Desvestp de",
            "var": "Var de",
            "varp": "Varp de",
        },
    },
    "en": {
        "rows": "Row Labels",
        "cols": "Column Labels",
        "grand": "Grand Total",
        "total": "{0} Total",
        "chart_total": "Total",
        "total_value": "Total {0}",
        "blank": "(blank)",
        "all": "(All)",
        "multi": "(Multiple Items)",
        "values": "Values",
        "quarter": "Qtr{0}",
        "parts": {"years": "Years", "quarters": "Quarters", "months": "Months", "days": "Days"},
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "fn": {
            "sum": "Sum of",
            "count": "Count of",
            "average": "Average of",
            "max": "Max of",
            "min": "Min of",
            "product": "Product of",
            "countNums": "Count of",
            "stdDev": "StdDev of",
            "stdDevp": "StdDevp of",
            "var": "Var of",
            "varp": "Varp of",
        },
    },
}

_LINE = {"s": "thin", "c": "#9BC2E6"}
LOOKS: dict[str, dict[str, dict[str, Any]]] = {
    # Las partes de cada estilo: encabezados, filas de grupo (con hijos), subtotales y total general.
    "PivotStyleLight16": {
        "head": {"b": True, "bg": "#DDEBF7", "bb": _LINE},
        "parent": {"b": True},
        "sub": {"b": True},
        "grand": {"b": True, "bg": "#DDEBF7", "bt": _LINE},
    },
    "PivotStyleMedium9": {
        "head": {"b": True, "fc": "#FFFFFF", "bg": "#4472C4"},
        "parent": {"b": True},
        "sub": {"b": True, "bg": "#D9E1F2"},
        "grand": {"b": True, "bg": "#D9E1F2", "bt": {"s": "double", "c": "#4472C4"}},
    },
    "none": {"head": {}, "parent": {}, "sub": {}, "grand": {}},
}


def words(settings: dict[str, Any]) -> dict[str, Any]:
    return WORDS["es" if str(settings.get("locale") or "es").lower().startswith("es") else "en"]


# ---- el origen


@dataclass
class Source:
    """Lo que se lee del origen: títulos (únicos), registros (los valores de cada fila) y el formato de cada columna."""

    heads: list[str]
    records: list[list[Value]]
    fmts: list[str | None]
    kinds: list[str] = field(default_factory=list)  # «n» números, «d» fechas, «t» texto o mixto

    def __post_init__(self) -> None:
        if not self.kinds:
            self.kinds = [_kind([r[j] for r in self.records], self.fmts[j]) for j in range(len(self.heads))]

    def index(self) -> dict[str, int]:
        return {h.casefold(): j for j, h in enumerate(self.heads)}


def unique_heads(raw: list[str]) -> list[str]:
    """Títulos repetidos: el segundo lleva un 2, el tercero un 3… (como Excel)."""
    out: list[str] = []
    seen: set[str] = set()
    for h in raw:
        name, n = h, 1
        while name.casefold() in seen:
            n += 1
            name = f"{h}{n}"
        seen.add(name.casefold())
        out.append(name)
    return out


def _is_num(v: Value) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _kind(values: list[Value], fmt: str | None) -> str:
    seen = [v for v in values if not _blank(v)]
    if not seen or not all(_is_num(v) for v in seen):
        return "t"
    return "d" if numfmt.date_kind(fmt) in ("date", "datetime") else "n"


def _blank(v: Value) -> bool:
    return v is BLANK or v is None or v == ""


# ---- elementos


def item(v: Value) -> str:
    """La clave de un elemento: igual para los valores que Excel junta (sin distinguir mayúsculas)."""
    if _blank(v):
        return ""
    if isinstance(v, bool):
        return "b:1" if v else "b:0"
    if isinstance(v, XlError):
        return "e:" + v.code
    if _is_num(v):
        return "n:" + format(float(f"{float(v):.15g}"), ".15g")  # type: ignore[arg-type]
    return "s:" + str(v).casefold()


def natural(key: str) -> tuple[int, float, str]:
    """Orden de A a Z de Excel: números (y grupos), textos, valores lógicos, errores; «(en blanco)» al final."""
    if key == "":
        return (5, 0.0, "")
    kind, rest = key[0], key[2:]
    if kind == "n":
        return (0, float(rest), "")
    if kind == "s":
        return (1, 0.0, rest)
    if kind == "b":
        return (2, float(rest), "")
    if kind == "e":
        return (3, 0.0, rest)
    if kind == "d":
        m, d = rest.split("-")
        return (0, int(m) * 100 + int(d), "")
    if kind == "g":
        return (0, -math.inf if rest == "<" else math.inf if rest == ">" else float(rest), "")
    return (0, float(rest), "")  # años, trimestres y meses


@dataclass
class Level:
    """Un nivel de un eje: un campo (o una parte de un campo de fechas agrupado: años, trimestres, meses o días)."""

    id: str
    fname: str  # el nombre del campo de origen
    col: int
    caption: str
    part: str | None = None  # years, quarters, months, days, num (intervalos) o None
    opts: dict[str, Any] = field(default_factory=dict)
    start: float = 0.0
    end: float = 0.0
    step: float = 1.0
    whole: bool = True  # intervalos de números enteros («0-9», «10-19»)
    samples: dict[str, Value] = field(default_factory=dict)  # el primer valor de cada elemento (para su etiqueta)

    def key(self, v: Value) -> str:
        if self.part is None or not _is_num(v):
            k = item(v)
        elif self.part == "num":
            x = float(v)  # type: ignore[arg-type]
            if x < self.start:
                k = "g:<"
            elif x > self.end:
                k = "g:>"
            else:
                k = f"g:{math.floor((x - self.start) / self.step + 1e-9)}"
        else:
            try:
                y, m, d = xl.serial_ymd(float(v))  # type: ignore[arg-type]
                parts = {
                    "years": f"y:{y}",
                    "quarters": f"q:{(m - 1) // 3 + 1}",
                    "months": f"m:{m}",
                    "days": f"d:{m}-{d}",
                }
                k = parts[self.part]
            except XlError:
                k = item(v)
        if k not in self.samples:
            self.samples[k] = v
        return k


def _num_text(n: float, decimal: str) -> str:
    return xl.general(n, decimal)


class Pivot:
    """Una tabla dinámica calculada: sus niveles, sus totales y sus líneas."""

    def __init__(
        self, src: Source, spec: dict[str, Any], settings: dict[str, Any], strict: bool, slicers: Iterable[str] = ()
    ) -> None:
        self.src = src
        self.spec = spec
        self.settings = {"locale": "es-MX", "decimal": ".", **settings}
        self.w = words(self.settings)
        self.strict = strict
        self.dropped: list[str] = []
        self.index = src.index()
        self.values = [v for v in spec["values"] if self._has(v["field"])]
        self.vcols = [self.index[v["field"].casefold()] for v in self.values]
        self.captions = self._captions()
        self.rows_e = self._entries(spec["rows"])
        self.cols_e = self._entries(spec["cols"])
        self.filters = [self._level(f, None, f) for f in spec["filters"] if self._has(f)]
        if len(self.values) < 2:  # «Σ Valores» solo tiene sentido con dos o más
            self.rows_e = [e for e in self.rows_e if e is not VALUES]
            self.cols_e = [e for e in self.cols_e if e is not VALUES]
        self.rl: list[Level] = [e for e in self.rows_e if isinstance(e, Level)]
        self.cl: list[Level] = [e for e in self.cols_e if isinstance(e, Level)]
        # Los campos que filtra una segmentación sin estar en ninguna área (como Excel, también filtran).
        placed = {lv.col for lv in [*self.rl, *self.cl, *self.filters]}
        self.sliced: list[Level] = []
        for name in dict.fromkeys(f.casefold() for f in slicers):
            col = self.index.get(name)
            if col is not None and col not in placed and self._opts(self.src.heads[col])["hidden"]:
                head = self.src.heads[col]
                self.sliced.append(self._level(head, None, head))
                placed.add(col)
        self.acc: dict[tuple[tuple[str, ...], tuple[str, ...]], list[Acc]] = {}
        self.kids: dict[tuple[str, tuple[str, ...]], set[str]] = {}
        self._aggregate()
        self._order_cache: dict[tuple[str, int], list[str]] = {}
        self._base_cache: dict[Any, Any] = {}

    # ---- campos

    def _has(self, name: str) -> bool:
        if name.casefold() in self.index:
            return True
        if self.strict:
            raise PivotError("sheet.pivot_field", f"El campo «{name}» ya no está en el origen.", field=name[:60])
        self.dropped.append(name)
        return False

    def _opts(self, level_id: str) -> dict[str, Any]:
        base: dict[str, Any] = {
            "hidden": [], "collapsed": [], "sort": "asc", "sort_by": None, "subtotals": True, "group": None,
        }  # fmt: skip
        return {**base, **(self.spec.get("fields") or {}).get(level_id, {})}

    def _level(self, level_id: str, part: str | None, name: str) -> Level:
        col = self.index[name.casefold()]
        field_name = self.src.heads[col]
        caption = field_name if part in (None, "num") or level_id == name else self.w["parts"][part]
        return Level(level_id, field_name, col, caption, part, self._opts(level_id))

    def _entries(self, names: list[str]) -> list[Any]:
        out: list[Any] = []
        for name in names:
            if name == VALUES:
                out.append(VALUES)
                continue
            if not self._has(name):
                continue
            col = self.index[name.casefold()]
            group = self._opts(name).get("group")
            kind = self.src.kinds[col]
            if group and group["kind"] != {"d": "date", "n": "number"}.get(kind):
                if self.strict:
                    raise PivotError(
                        "sheet.pivot_group",
                        "Solo se pueden agrupar por fechas los campos de fechas, y por intervalos los de números.",
                        field=name[:60],
                    )
                group = None
            if group and group["kind"] == "date":
                parts = list(group["by"])
                for i, part in enumerate(parts):
                    out.append(self._level(name if i == len(parts) - 1 else f"{name}|{part}", part, name))
            elif group and group["kind"] == "number":
                lv = self._level(name, "num", name)
                nums = [float(r[col]) for r in self.src.records if _is_num(r[col])]  # type: ignore[arg-type]
                lv.start = group["start"] if group["start"] is not None else (min(nums) if nums else 0.0)
                lv.end = group["end"] if group["end"] is not None else (max(nums) if nums else 0.0)
                lv.step = group["step"]
                lv.whole = all(float(x).is_integer() for x in (lv.start, lv.step, *nums))
                out.append(lv)
            else:
                out.append(self._level(name, None, name))
        return out

    def _captions(self) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for v in self.values:
            base = v["name"] or f"{self.w['fn'][v['fn']]} {self.src.heads[self.index[v['field'].casefold()]]}"
            name, n = base, 1
            while name.casefold() in seen:
                n += 1
                name = f"{base}{n}"
            seen.add(name.casefold())
            out.append(name)
        return out

    # ---- totales

    def _aggregate(self) -> None:
        hidden = {lv.id: set(lv.opts["hidden"]) for lv in [*self.rl, *self.cl, *self.filters, *self.sliced]}
        leaves: dict[tuple[tuple[str, ...], tuple[str, ...]], list[Acc]] = {}
        nv = len(self.values)
        outside = [*self.filters, *self.sliced]
        for rec in self.src.records:
            if any(lv.key(rec[lv.col]) in hidden[lv.id] for lv in outside):
                continue
            rk = tuple(lv.key(rec[lv.col]) for lv in self.rl)
            if any(k in hidden[lv.id] for k, lv in zip(rk, self.rl, strict=True)):
                continue
            ck = tuple(lv.key(rec[lv.col]) for lv in self.cl)
            if any(k in hidden[lv.id] for k, lv in zip(ck, self.cl, strict=True)):
                continue
            accs = leaves.get((rk, ck))
            if accs is None:
                accs = leaves[(rk, ck)] = [Acc() for _ in range(nv)]
            for i, col in enumerate(self.vcols):
                accs[i].add(rec[col])
        # De las hojas a los totales: cada combinación de prefijos de filas y de columnas.
        nr, nc = len(self.rl), len(self.cl)
        by_len = {(nr, nc): leaves}
        for i in range(nr, -1, -1):
            for j in range(nc, -1, -1):
                if (i, j) == (nr, nc):
                    continue
                src = by_len[(i + 1, j)] if i < nr else by_len[(i, j + 1)]
                dst: dict[tuple[tuple[str, ...], tuple[str, ...]], list[Acc]] = {}
                for (rk, ck), accs in src.items():
                    key = (rk[:i], ck[:j])
                    have = dst.get(key)
                    if have is None:
                        dst[key] = [a.copy() for a in accs]
                    else:
                        for a, b in zip(have, accs, strict=True):
                            a.merge(b)
                by_len[(i, j)] = dst
        for part in by_len.values():
            self.acc.update(part)
        for rk, ck in self.acc:
            if not ck and rk:
                self.kids.setdefault(("r", rk[:-1]), set()).add(rk[-1])
            if not rk and ck:
                self.kids.setdefault(("c", ck[:-1]), set()).add(ck[-1])

    def result(self, accs: list["Acc"] | None, i: int) -> Value | None:
        """El resumen de un campo de valores (None si no hay ningún valor: la celda queda vacía, como en Excel)."""
        if accs is None or (accs[i].n_all == 0 and accs[i].err is None):
            return None
        return accs[i].result(self.values[i]["fn"])

    # ---- orden de los elementos

    def children(self, axis: str, path: tuple[str, ...]) -> list[str]:
        keys = self.kids.get((axis, path), set())
        levels = self.rl if axis == "r" else self.cl
        lv = levels[len(path)]
        by = lv.opts.get("sort_by")
        desc = lv.opts.get("sort") == "desc"
        blank = [k for k in keys if k == ""]
        rest = [k for k in keys if k != ""]
        if by is not None and by < len(self.values):

            def value(k: str) -> tuple[int, float, tuple[int, float, str]]:
                p = (*path, k)
                v = self.result(self.acc.get((p, ()) if axis == "r" else ((), p)), by)
                num = float(v) if _is_num(v) else None  # type: ignore[arg-type]
                return (0 if num is not None else 1, (-num if desc else num) if num is not None else 0.0, natural(k))

            return sorted(keys, key=value)  # por valor, también «(en blanco)»; los que no tienen valor, al final
        else:
            rest.sort(key=natural, reverse=desc)
        return rest + blank

    def level_order(self, axis: str, b: int) -> list[str]:
        """Todos los elementos de un nivel, en el orden de su etiqueta (para el total acumulado y la clasificación)."""
        key = (axis, b)
        if key not in self._order_cache:
            seen = {(rk if axis == "r" else ck)[b] for rk, ck in self.acc if len(rk if axis == "r" else ck) > b}
            lv = (self.rl if axis == "r" else self.cl)[b]
            items = sorted((k for k in seen if k != ""), key=natural, reverse=lv.opts.get("sort") == "desc")
            self._order_cache[key] = items + [k for k in seen if k == ""]
        return self._order_cache[key]

    # ---- etiquetas

    def label(self, lv: Level, key: str) -> tuple[str, Value]:
        """El texto de un elemento y el valor que se escribe en su celda (los números y fechas, como número)."""
        w, dec = self.w, self.settings["decimal"]
        if key == "":
            return w["blank"], w["blank"]
        kind, rest = key[0], key[2:]
        if kind == "y":
            return rest, rest
        if kind == "q":
            t = w["quarter"].format(rest)
            return t, t
        if kind == "m":
            t = w["months"][int(rest) - 1]
            return t, t
        if kind == "d":
            m, d = rest.split("-")
            t = f"{int(d)}-{w['months'][int(m) - 1]}"
            return t, t
        if kind == "g":
            if rest == "<":
                t = "<" + _num_text(lv.start, dec)
            elif rest == ">":
                t = ">" + _num_text(lv.end, dec)
            else:
                lo = lv.start + int(rest) * lv.step
                hi = lo + lv.step - (1 if lv.whole else 0)
                t = f"{_num_text(lo, dec)}-{_num_text(hi, dec)}"
            return t, t
        v = lv.samples.get(key, BLANK)
        typed = xl.to_typed(v)
        return display(typed, self.src.fmts[lv.col], self.settings), v

    # ---- valores mostrados

    def cell(self, i: int, rpath: tuple[str, ...], cpath: tuple[str, ...]) -> Value | None:
        accs = self.acc.get((rpath, cpath))
        raw = self.result(accs, i)
        if raw is None:
            return None
        show = self.values[i]["show"]
        if show == "normal" or isinstance(raw, XlError):
            return raw
        if show in ("pct_grand", "pct_col", "pct_row", "pct_parent_row", "pct_parent_col"):
            key: tuple[tuple[str, ...], tuple[str, ...]]
            if show == "pct_grand":
                key = ((), ())
            elif show == "pct_col":
                key = ((), cpath)
            elif show == "pct_row":
                key = (rpath, ())
            elif show == "pct_parent_row":
                key = (rpath[:-1], cpath) if rpath else (rpath, cpath)
            else:
                key = (rpath, cpath[:-1]) if cpath else (rpath, cpath)
            return _ratio(raw, self.result(self.acc.get(key), i))
        return self._by_base(i, show, rpath, cpath, raw)

    def base(self, i: int) -> tuple[str, int]:
        """El eje y el nivel del campo base de un campo de valores (total acumulado y clasificación)."""
        name = (self.values[i].get("base") or "").casefold()
        for axis, levels in (("r", self.rl), ("c", self.cl)):
            for b, lv in enumerate(levels):
                if lv.id.casefold() == name:
                    return axis, b
        if not self.strict and not name:
            levels = self.rl or self.cl
            if levels:
                return ("r" if self.rl else "c"), 0
        raise PivotError(
            "sheet.pivot_base",
            "El campo base del total acumulado o la clasificación tiene que estar en Filas o en Columnas.",
            value=i,
        )

    def _by_base(self, i: int, show: str, rpath: tuple[str, ...], cpath: tuple[str, ...], raw: Value) -> Value | None:
        axis, b = self.base(i)
        path = rpath if axis == "r" else cpath
        if len(path) <= b or not _is_num(raw):
            return None  # los totales de los niveles de arriba del campo base no tienen acumulado ni lugar
        head, tail = path[:b], path[b + 1 :]
        other = cpath if axis == "r" else rpath
        key = (i, axis, b, head, tail, other)
        seq = self._base_cache.get(key)
        if seq is None:
            seq = []
            for k in self.level_order(axis, b):
                p = (*head, k, *tail)
                v = self.result(self.acc.get((p, other) if axis == "r" else (other, p)), i)
                if v is not None and _is_num(v):
                    seq.append((k, float(v)))  # type: ignore[arg-type]
            self._base_cache[key] = seq
        me = path[b]
        x = float(raw)  # type: ignore[arg-type]
        if show in ("running", "pct_running"):
            run = 0.0
            for k, v in seq:
                run += v
                if k == me:
                    break
            if show == "running":
                return run
            return _ratio(run, sum(v for _, v in seq))
        nums = [v for _, v in seq]
        if show == "rank_asc":
            return float(1 + sum(1 for v in nums if v < x))
        return float(1 + sum(1 for v in nums if v > x))

    def fmt(self, i: int) -> str | None:
        v = self.values[i]
        if v["show"] in ("pct_grand", "pct_col", "pct_row", "pct_parent_row", "pct_parent_col", "pct_running"):
            return str(v["fmt"] or PCT)
        if v["fmt"]:
            return str(v["fmt"])
        if v["show"] in ("rank_asc", "rank_desc") or v["fn"] in ("count", "countNums"):
            return None
        return self.src.fmts[self.vcols[i]]


def _ratio(a: Value | None, b: Value | None) -> Value:
    if isinstance(a, XlError):
        return a
    if isinstance(b, XlError):
        return b
    if not _is_num(a) or not _is_num(b) or float(b) == 0:  # type: ignore[arg-type]
        return xl.DIV0
    return float(a) / float(b)  # type: ignore[arg-type]


class Acc:
    """Lo que hace falta para cada función de resumen (con la varianza de Welford, que no pierde precisión)."""

    __slots__ = ("err", "m2", "mean", "mn", "mx", "n", "n_all", "prod", "s")

    def __init__(self) -> None:
        self.n_all = 0
        self.n = 0
        self.s = 0.0
        self.mean = 0.0
        self.m2 = 0.0
        self.prod = 1.0
        self.mx = -math.inf
        self.mn = math.inf
        self.err: XlError | None = None

    def add(self, v: Value) -> None:
        if _blank(v):
            return
        self.n_all += 1
        if isinstance(v, XlError):
            self.err = self.err or v
            return
        if not _is_num(v):
            return  # los textos y los valores lógicos solo cuentan en «Cuenta»
        x = float(v)  # type: ignore[arg-type]
        self.n += 1
        self.s += x
        d = x - self.mean
        self.mean += d / self.n
        self.m2 += d * (x - self.mean)
        self.prod *= x
        self.mx = max(self.mx, x)
        self.mn = min(self.mn, x)

    def copy(self) -> "Acc":
        a = Acc()
        for k in Acc.__slots__:
            setattr(a, k, getattr(self, k))
        return a

    def merge(self, o: "Acc") -> None:
        self.n_all += o.n_all
        self.err = self.err or o.err
        if o.n:
            n = self.n + o.n
            d = o.mean - self.mean
            self.m2 += o.m2 + d * d * self.n * o.n / n
            self.mean += d * o.n / n
            self.n = n
            self.s += o.s
            self.prod *= o.prod
            self.mx = max(self.mx, o.mx)
            self.mn = min(self.mn, o.mn)

    def result(self, fn: str) -> Value:
        if fn == "count":
            return float(self.n_all)
        if self.err is not None:
            return self.err
        if fn == "countNums":
            return float(self.n)
        if fn == "sum":
            return self.s
        if fn == "average":
            return self.s / self.n if self.n else xl.DIV0
        if fn == "max":
            return self.mx if self.n else 0.0
        if fn == "min":
            return self.mn if self.n else 0.0
        if fn == "product":
            return self.prod if self.n else 0.0
        if fn in ("stdDev", "var"):
            if self.n < 2:
                return xl.DIV0
            var = max(self.m2, 0.0) / (self.n - 1)
            return math.sqrt(var) if fn == "stdDev" else var
        if self.n < 1:  # stdDevp y varp
            return xl.DIV0
        var = max(self.m2, 0.0) / self.n
        return math.sqrt(var) if fn == "stdDevp" else var


# ---- las líneas de cada eje


@dataclass
class Label:
    pos: int  # columna (filas en diseño de esquema o tabular) o fila de encabezado (columnas) de la etiqueta
    text: str
    value: Value
    mark: tuple[str, str, bool] | None = None  # (nivel, elemento, contraído) si se puede contraer o expandir
    nf: str | None = None  # el formato de los elementos que son números o fechas


@dataclass
class Line:
    kind: str  # item, head (fila de grupo), sub (subtotal) o grand (total general)
    path: tuple[str, ...]
    vi: int | None
    values: bool
    labels: list[Label]
    depth: int = 0


def walk(pv: Pivot, axis: str) -> list[Line]:
    entries = list(enumerate(pv.rows_e if axis == "r" else pv.cols_e))
    nv = len(pv.values)
    form = pv.spec["form"] if axis == "r" else "tabular"  # las columnas siempre van como en el diseño tabular
    top = axis == "r" and form != "tabular" and pv.spec["subtotals_top"]
    lines: list[Line] = []

    def expand(path: tuple[str, ...], rest: list[tuple[int, Any]], vi: int | None, pending: list[Label]) -> None:
        pos, e = rest[0]
        tail = rest[1:]
        if e is VALUES:
            for i in range(nv):
                node(path, pos, None, "", i, Label(pos, pv.captions[i], pv.captions[i]), tail, pending)
                pending = []
            return
        for key in pv.children(axis, path):
            text, value = pv.label(e, key)
            nf = pv.src.fmts[e.col] if _is_num(value) else None
            node((*path, key), pos, e, key, vi, Label(pos, text, value, nf=nf), tail, pending)
            pending = []

    def node(
        path: tuple[str, ...],
        pos: int,
        lv: Level | None,
        key: str,
        vi: int | None,
        own: Label,
        tail: list[tuple[int, Any]],
        pending: list[Label],
    ) -> None:
        real_below = any(x is not VALUES for _, x in tail)
        if lv is not None and real_below:
            collapsed = key in lv.opts["collapsed"]
            own.mark = (lv.id, key, collapsed)
            if collapsed:
                tail = [(p, x) for p, x in tail if x is VALUES]
                real_below = False
        if not tail:
            lines.append(Line("item", path, vi, True, [*pending, own], pos))
            return
        values_below = vi is None and any(x is VALUES for _, x in tail)
        subs = lv is not None and real_below and lv.opts["subtotals"]
        on_top = subs and top and not values_below
        if form == "tabular":
            expand(path, tail, vi, [*pending, own])
        else:
            lines.append(Line("head", path, vi, on_top, [*pending, own], pos))
            expand(path, tail, vi, [])
        if subs and not on_top:
            if values_below:
                for i in range(nv):
                    text = f"{own.text} {pv.captions[i]}"
                    lines.append(Line("sub", path, i, True, [Label(pos, text, text)], pos))
            else:
                text = pv.w["total"].format(own.text)
                lines.append(Line("sub", path, vi, True, [Label(pos, text, text)], pos))

    levels = pv.rl if axis == "r" else pv.cl
    if not entries:
        return [Line("item", (), None, True, [])] if (axis == "r" or nv) else []
    expand((), entries, None, [])
    grand = pv.spec["grand_rows"] if axis == "r" else pv.spec["grand_cols"]
    if levels and grand:
        if any(e is VALUES for _, e in entries):
            for i in range(nv):
                text = pv.w["total_value"].format(pv.captions[i])
                lines.append(Line("grand", (), i, True, [Label(0, text, text)]))
        else:
            lines.append(Line("grand", (), None, True, [Label(0, pv.w["grand"], pv.w["grand"])]))
    return lines


# ---- el resultado


@dataclass
class Render:
    cells: dict[tuple[int, int], tuple[Value | None, dict[str, Any] | None]]
    height: int
    width: int
    marks: list[list[Any]]
    widths: dict[int, int]
    dropped: list[str]
    chart: dict[str, Any] = field(default_factory=dict)  # lo que dibuja un gráfico dinámico (ver `chart_layout`)


MAX_CHART_CATS = 4000  # como los puntos de una serie de un gráfico
MAX_CHART_SERIES = 255


def chart_layout(pv: Pivot, rows: list[Line], cols: list[Line], y0: int, x0: int, form: str) -> dict[str, Any]:
    """Lo que dibuja un gráfico dinámico, como Excel: una categoría por cada fila de elementos (sin subtotales ni
    totales generales; un elemento contraído es una sola categoría) con las etiquetas de sus niveles, y una serie por
    cada columna de elementos con su nombre. `cats` es [fila, [etiquetas]] y `series` es [columna, nombre], las dos
    contadas desde la esquina de la tabla dinámica; `col` es la columna de las etiquetas más detalladas."""
    nv = len(pv.values)
    if not nv:
        return {"cats": [], "series": [], "col": 0}
    values_in_rows = any(e is VALUES for e in pv.rows_e)
    values_in_cols = any(e is VALUES for e in pv.cols_e)
    cats: list[list[Any]] = []
    col = 0
    for i, line in enumerate(rows):
        if line.kind != "item" or not line.values or len(cats) >= MAX_CHART_CATS:
            continue
        parts = [pv.label(lv, k)[0] for lv, k in zip(pv.rl, line.path, strict=False)]
        if values_in_rows and line.vi is not None:
            parts.append(pv.captions[line.vi])
        cats.append([y0 + i, parts or [pv.w["chart_total"]]])
        if form != "compact" and line.labels:
            col = max(col, line.labels[-1].pos)
    series: list[list[Any]] = []
    for j, line in enumerate(cols):
        if line.kind != "item" or len(series) >= MAX_CHART_SERIES:
            continue
        parts = [pv.label(lv, k)[0] for lv, k in zip(pv.cl, line.path, strict=False)]
        if values_in_cols and line.vi is not None:
            parts.append(pv.captions[line.vi])
        name = " - ".join(parts) or (pv.captions[0] if nv == 1 else pv.w["chart_total"])
        series.append([x0 + j, name])
    return {"cats": cats, "series": series, "col": col}


def _merge(*styles: dict[str, Any] | None) -> dict[str, Any] | None:
    out: dict[str, Any] = {}
    for s in styles:
        if s:
            out.update(s)
    return out or None


def compute(
    src: Source, spec: dict[str, Any], settings: dict[str, Any], strict: bool = True, slicers: Iterable[str] = ()
) -> Render:
    """La tabla dinámica `spec` calculada con los registros de `src`. `slicers`: los campos con una segmentación (si
    no están en ninguna área, sus elementos ocultos también filtran)."""
    pv = Pivot(src, spec, settings, strict, slicers)
    look = LOOKS.get(spec["style"], LOOKS["none"])
    w = pv.w
    cells: dict[tuple[int, int], tuple[Value | None, dict[str, Any] | None]] = {}
    marks: list[list[Any]] = []

    def put(r: int, c: int, v: Value | None, style: dict[str, Any] | None = None) -> None:
        cells[(r, c)] = (v, style)

    def mark(*m: Any) -> None:
        if len(marks) < MAX_MARKS:
            marks.append(list(m))

    # Filtros, arriba, con una fila vacía antes de la tabla.
    top = 0
    if pv.filters:
        every = _all_keys(pv)
        for i, lv in enumerate(pv.filters):
            put(i, 0, lv.fname)
            hidden = set(lv.opts["hidden"])
            shown = [k for k in every[lv.id] if k not in hidden]
            if not hidden or len(shown) == len(every[lv.id]):
                text = w["all"]
            elif len(shown) == 1:
                text = pv.label(lv, shown[0])[0]
            else:
                text = w["multi"]
            put(i, 1, text)
            mark(i, 1, "f", lv.id)
        top = len(pv.filters) + 1

    if not pv.rows_e and not pv.cols_e and not pv.values:  # sin campos: el lugar que ocupará, como Excel
        h, wd = PLACEHOLDER
        mark(top, 0, "p")
        return _finish(pv, cells, marks, top + h, max(wd, 2 if pv.filters else 0))

    rows = walk(pv, "r")
    cols = walk(pv, "c")
    real_cols = bool(pv.cl)
    form = spec["form"]
    label_cols = (1 if form == "compact" else len(pv.rows_e)) if pv.rows_e else (1 if real_cols else 0)
    heads = (len(pv.cols_e) + (1 if real_cols else 0)) if pv.cols_e else 1
    width = max(label_cols + len(cols), 2 if pv.filters else 1)
    height = top + heads + len(rows)
    if height * width > MAX_OUTPUT_CELLS:
        raise PivotError(
            "sheet.pivot_too_big",
            "La tabla dinámica tendría demasiadas celdas. Quita campos o filtra elementos.",
            limit=MAX_OUTPUT_CELLS,
        )
    nv = len(pv.values)
    single = pv.captions[0] if nv == 1 else ""
    hs = look["head"]

    # Encabezados.
    for r in range(top, top + heads):
        for c in range(width):
            put(r, c, None, hs)
    if real_cols:
        if pv.rows_e and single:
            put(top, 0, single, hs)
        if spec["headers"]:
            if form == "compact":
                put(top, label_cols, w["cols"], hs)
                mark(top, label_cols, "h", "cols")
            else:
                for k, lv in enumerate(pv.cl):
                    if label_cols + k < width:
                        put(top, label_cols + k, lv.caption, hs)
                        mark(top, label_cols + k, "h", lv.id)
    elif not pv.cols_e and cols and single:
        put(top, label_cols, single, hs)
    last = top + heads - 1
    if pv.rows_e and spec["headers"]:
        if form == "compact":
            put(last, 0, w["rows"], hs)
            mark(last, 0, "h", "rows")
        else:
            for pos, e in enumerate(pv.rows_e):
                put(last, pos, w["values"] if e is VALUES else e.caption, hs)
                if e is not VALUES:
                    mark(last, pos, "h", e.id)
    shift = 1 if real_cols else 0
    for j, line in enumerate(cols):
        x = label_cols + j
        for lab in line.labels:
            put(top + lab.pos + shift, x, lab.value, _merge(hs, {"nf": lab.nf} if lab.nf else None))
            if lab.mark:
                mark(top + lab.pos + shift, x, "c", *lab.mark)

    # Filas.
    y0 = top + heads
    col_style = [look["grand"] if c.kind == "grand" else look["sub"] if c.kind == "sub" else None for c in cols]
    col_style = [{"b": True} if s and s.get("b") else None for s in col_style]  # las columnas de totales: negrita
    fmts = [pv.fmt(i) for i in range(nv)]
    empty = spec["empty"] or None
    for i, line in enumerate(rows):
        y = y0 + i
        row_style = (
            look["grand"] if line.kind == "grand" else look["sub"] if line.kind == "sub" else
            look["parent"] if line.kind == "head" else None
        )  # fmt: skip
        for c in range(label_cols):
            put(y, c, None, row_style)
        if form == "compact" and pv.rows_e:
            for lab in line.labels:
                put(y, 0, lab.value, _merge(row_style, {"ind": min(lab.pos, 15)} if lab.pos else None, _ha(lab)))
                if lab.mark:
                    mark(y, 0, "r", *lab.mark)
        elif pv.rows_e:
            for lab in line.labels:
                put(y, lab.pos, lab.value, _merge(row_style, _ha(lab)))
                if lab.mark:
                    mark(y, lab.pos, "r", *lab.mark)
        elif label_cols:
            put(y, 0, single or None, row_style)
        for j, col in enumerate(cols):
            x = label_cols + j
            style = _merge(row_style, col_style[j])
            if not (line.values and col.values) or not nv:
                put(y, x, None, style)
                continue
            vi = line.vi if line.vi is not None else col.vi if col.vi is not None else 0
            v = pv.cell(vi, line.path, col.path)
            if v is None:
                put(y, x, empty, style)
            else:
                put(y, x, v, _merge(style, {"nf": fmts[vi]} if fmts[vi] else None))
    return _finish(pv, cells, marks, height, width, chart_layout(pv, rows, cols, y0, label_cols, form))


def _ha(lab: Label) -> dict[str, Any] | None:
    """Los números y fechas de las etiquetas, a la izquierda (como el resto de las etiquetas) y con su formato."""
    if not _is_num(lab.value):
        return None
    return {"ha": "left", "nf": lab.nf} if lab.nf else {"ha": "left"}


def _all_keys(pv: Pivot) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {lv.id: [] for lv in pv.filters}
    seen: dict[str, set[str]] = {lv.id: set() for lv in pv.filters}
    for rec in pv.src.records:
        for lv in pv.filters:
            k = lv.key(rec[lv.col])
            if k not in seen[lv.id]:
                seen[lv.id].add(k)
                out[lv.id].append(k)
    return out


def _finish(
    pv: Pivot,
    cells: dict[tuple[int, int], tuple[Value | None, dict[str, Any] | None]],
    marks: list[list[Any]],
    height: int,
    width: int,
    chart: dict[str, Any] | None = None,
) -> Render:
    widths: dict[int, int] = {}
    if pv.spec["autofit"]:
        for (_, c), (v, style) in cells.items():
            if v is None or _blank(v):
                continue
            text = display(xl.to_typed(v), (style or {}).get("nf"), pv.settings)
            px = min(360, 16 + 7 * len(text) + 10 * int((style or {}).get("ind") or 0))
            widths[c] = max(widths.get(c, 64), px)
    return Render(cells, height, width, marks, widths, pv.dropped, chart or {"cats": [], "series": [], "col": 0})


def items(src: Source, spec: dict[str, Any], level_id: str, settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Los elementos de un campo (o de un nivel de un campo agrupado) para su filtro: todos, también los ocultos."""
    pv = Pivot(src, {**spec, "values": []}, settings, strict=False)
    lv = next((x for x in [*pv.rl, *pv.cl, *pv.filters] if x.id.casefold() == level_id.casefold()), None)
    if lv is None:
        if level_id.casefold() not in pv.index:
            raise PivotError("sheet.pivot_field", "El campo ya no está en el origen.", field=level_id[:60])
        lv = pv._level(level_id, None, level_id)
    keys = {lv.key(rec[lv.col]) for rec in src.records}
    hidden = set(lv.opts["hidden"])
    desc = lv.opts.get("sort") == "desc"
    order = sorted((k for k in keys if k != ""), key=natural, reverse=desc) + ([""] if "" in keys else [])
    return [{"key": k, "label": pv.label(lv, k)[0], "hidden": k in hidden} for k in order[:MAX_ITEMS]]


def slicer_items(
    src: Source,
    spec: dict[str, Any],
    field_name: str,
    settings: dict[str, Any],
    slicers: Iterable[str],
    order: str = "asc",
) -> dict[str, Any]:
    """Los botones de una segmentación de un campo: todos sus elementos (en el orden de la segmentación), si están
    elegidos (no ocultos) y si tienen datos con los filtros de los **otros** campos (como Excel, los que no tienen se
    ven atenuados). `level`: dónde se guarda lo elegido (el nivel del campo en la tabla dinámica, o el campo)."""
    pv = Pivot(src, {**spec, "values": []}, settings, False, slicers)
    col = pv.index.get(field_name.casefold())
    if col is None:
        raise PivotError("sheet.pivot_field", "El campo ya no está en el origen.", field=field_name[:60])
    placed = [lv for lv in [*pv.rl, *pv.cl, *pv.filters] if lv.col == col]
    if placed and all(lv.part not in (None, "num") for lv in placed):
        raise PivotError(
            "sheet.slicer_grouped", "El campo está agrupado por fechas en la tabla dinámica.", field=field_name[:60]
        )
    lv = next((x for x in [*placed, *pv.sliced] if x.col == col and x.part in (None, "num")), None)
    if lv is None:  # un campo que no está en ninguna área (lo elegido se guarda con su nombre)
        lv = pv._level(src.heads[col], None, src.heads[col])
    others = [x for x in [*pv.rl, *pv.cl, *pv.filters, *pv.sliced] if x.col != col]
    hidden_of = {x.id: set(x.opts["hidden"]) for x in others}
    keys: set[str] = set()
    with_data: set[str] = set()
    lv.samples = {}  # la etiqueta de cada elemento: su primer valor en el origen (también si está oculto)
    for rec in src.records:
        k = lv.key(rec[lv.col])
        keys.add(k)
        if k not in with_data and not any(x.key(rec[x.col]) in hidden_of[x.id] for x in others):
            with_data.add(k)
    hidden = set(lv.opts["hidden"])
    ordered = sorted((k for k in keys if k != ""), key=natural, reverse=order == "desc") + ([""] if "" in keys else [])
    items = [
        {"key": k, "label": pv.label(lv, k)[0], "selected": k not in hidden, "data": k in with_data}
        for k in ordered[:MAX_ITEMS]
    ]
    return {"level": lv.id, "items": items, "truncated": len(ordered) > MAX_ITEMS}
