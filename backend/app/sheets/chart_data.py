"""Los datos de los gráficos de una hoja, leídos de las celdas y calculados en el servidor (el navegador solo dibuja).

Por cada serie: su nombre, sus valores (números; el texto cuenta como 0 y una celda vacía o con error deja un hueco,
como Excel), sus categorías como se ven en las celdas, los valores X y el tamaño de las burbujas, y el formato de los
números. Las filas y columnas ocultas (a mano o por un filtro) no se dibujan, salvo que el gráfico diga lo contrario
(«Mostrar datos en filas y columnas ocultas»).

También se calcula aquí lo que no está en las celdas: los intervalos del histograma (regla de Scott, como Excel), el
orden y el porcentaje acumulado del Pareto, dónde empieza y termina cada barra de la cascada y las líneas de tendencia
(mínimos cuadrados) con su ecuación y su R².
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import WorkbookSheet
from app.sheets import charts as ch
from app.sheets import drawings as dw
from app.sheets import filtering
from app.sheets import pivot_charts as pc
from app.sheets.calc import xl
from app.sheets.calc.lexer import Ref
from app.sheets.display import display

MAX_CELLS = 200_000  # celdas que se leen por pedido (todas las series de todos los gráficos de la hoja)
TREND_SAMPLES = 64


_DOWN = text(
    "SELECT row, col, value, style FROM sheet_cells WHERE sheet_id = :s AND col = :k AND row BETWEEN :a AND :b"
)
_ACROSS = text(
    "SELECT row, col, value, style FROM sheet_cells WHERE sheet_id = :s AND row = :k AND col BETWEEN :a AND :b"
)


@dataclass
class _Budget:
    left: int = MAX_CELLS
    truncated: bool = False


@dataclass
class _Line:
    """Las celdas de un rango de una fila o una columna, en orden, sin las ocultas."""

    cells: list[Any] = field(default_factory=list)  # filas de sheet_cells (o None si la celda está vacía)
    positions: list[int] = field(default_factory=list)  # fila (o columna) de cada celda
    missing: bool = False  # #REF! o una hoja que ya no existe


class _Reader:
    def __init__(self, db: Session, sheets: list[WorkbookSheet], settings: dict[str, Any], budget: _Budget) -> None:
        self.db = db
        self.sheets = sheets
        self.by_name = {s.name.casefold(): s for s in sheets}
        self.settings = settings
        self.budget = budget
        self.hidden: dict[Any, tuple[set[int], set[int]]] = {}

    def _hidden(self, sheet: WorkbookSheet) -> tuple[set[int], set[int]]:
        if sheet.id not in self.hidden:
            rows: set[int] = set(filtering.filtered(sheet))
            for a, b in sheet.hidden_rows or []:
                rows.update(range(a, b + 1))
            cols: set[int] = set()
            for a, b in sheet.hidden_cols or []:
                cols.update(range(a, b + 1))
            self.hidden[sheet.id] = (rows, cols)
        return self.hidden[sheet.id]

    def _used(self, sheet: WorkbookSheet, axis: str, lo: int, hi: int) -> int:
        """La última fila (o columna) con algo dentro de las columnas (o filas) `lo`…`hi`: una columna completa se lee
        hasta ahí."""
        sql = (
            "SELECT max(row) FROM sheet_cells WHERE sheet_id = :s AND col BETWEEN :a AND :b"
            if axis == "row"
            else "SELECT max(col) FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :a AND :b"
        )
        found = self.db.execute(text(sql), {"s": sheet.id, "a": lo, "b": hi}).scalar()
        return -1 if found is None else int(found)

    def line(self, formula: str | None, hidden_data: bool) -> _Line | None:
        if not formula:
            return None
        ref = ch.parse_ref(formula)
        sheet = self.by_name.get(ref.sheet.casefold()) if ref is not None and ref.sheet else None
        if ref is None or sheet is None:
            return _Line(missing=True)
        r0, c0, r1, c1 = self._bounds(sheet, ref)
        if r1 < r0 or c1 < c0:
            return _Line()
        down = c0 == c1  # una columna (o una sola celda); si no, una fila
        hidden_rows, hidden_cols = (set(), set()) if hidden_data else self._hidden(sheet)
        positions = [
            i
            for i in (range(r0, r1 + 1) if down else range(c0, c1 + 1))
            if i not in (hidden_rows if down else hidden_cols)
        ]
        if (down and c0 in hidden_cols) or (not down and r0 in hidden_rows):
            positions = []  # la columna (o fila) entera está oculta
        if len(positions) > ch.MAX_POINTS:
            positions = positions[: ch.MAX_POINTS]
            self.budget.truncated = True
        if len(positions) > self.budget.left:
            positions = positions[: max(self.budget.left, 0)]
            self.budget.truncated = True
        self.budget.left -= len(positions)
        if not positions:
            return _Line()
        lo, hi = positions[0], positions[-1]
        rows = self.db.execute(
            _DOWN if down else _ACROSS, {"s": sheet.id, "k": c0 if down else r0, "a": lo, "b": hi}
        ).all()
        found = {(x.row if down else x.col): x for x in rows}
        return _Line(cells=[found.get(i) for i in positions], positions=positions)

    def _bounds(self, sheet: WorkbookSheet, ref: Ref) -> tuple[int, int, int, int]:
        last_r, last_c = sheet.row_count - 1, sheet.col_count - 1
        r0 = 0 if ref.r0 is None else ref.r0
        c0 = 0 if ref.c0 is None else ref.c0
        r1 = last_r if ref.r1 is None else min(ref.r1, last_r)
        c1 = last_c if ref.c1 is None else min(ref.c1, last_c)
        if ref.kind == "cols":  # columna completa: hasta la última fila con datos
            r1 = min(r1, self._used(sheet, "row", c0, c1))
        elif ref.kind == "rows":
            c1 = min(c1, self._used(sheet, "col", r0, r1))
        return r0, c0, r1, c1

    def text(self, cell: Any) -> str:
        if cell is None:
            return ""
        return display(cell.value, (cell.style or {}).get("nf"), self.settings)


def _number(cell: Any) -> float | None:
    """El valor de un punto: los números como son, el texto y VERDADERO/FALSO como 0, vacías y errores sin valor."""
    if cell is None or not cell.value:
        return None
    t, v = cell.value.get("t"), cell.value.get("v")
    if t == "n":
        try:
            n = float(v)
        except (TypeError, ValueError):
            return None
        return n if math.isfinite(n) else None
    if t == "e" or _blank(cell):
        return None
    return 0.0


def _blank(cell: Any) -> bool:
    return cell is None or not cell.value or (cell.value.get("t") == "s" and cell.value.get("v") in (None, ""))


def _fmt(cells: Sequence[Any]) -> str | None:
    for x in cells:
        if x is not None and x.value and x.value.get("t") == "n":
            return (x.style or {}).get("nf")
    return None


def _num_text(n: float, decimal: str) -> str:
    return xl.general(float(f"{n:.10g}"), decimal)


# ---- lo que se calcula


def bins(values: list[float], spec: dict[str, Any], decimal: str) -> tuple[list[str], list[float]]:
    """Histograma como Excel: el primer intervalo es [mín, mín + ancho] y los demás (a, b]; el ancho automático sigue
    la regla de referencia normal de Scott, redondeado a tres cifras para que los intervalos se lean. Con
    desbordamiento y subdesbordamiento, los extremos van juntos."""
    if not values:
        return [], []
    under, over = spec.get("under"), spec.get("over")
    low_vals = [v for v in values if under is not None and v <= under]
    high_vals = [v for v in values if over is not None and v > over]
    mid = [v for v in values if (under is None or v > under) and (over is None or v <= over)]
    labels: list[str] = []
    counts: list[float] = []
    if under is not None:
        labels.append(f"≤{_num_text(under, decimal)}")
        counts.append(float(len(low_vals)))
    if mid:
        lo = min(mid) if under is None else under
        hi = max(mid)
        span = hi - lo
        if spec.get("width"):
            width = float(spec["width"])
        elif spec.get("count"):
            width = span / int(spec["count"]) if span > 0 else 1.0
        else:
            n = len(mid)
            sd = math.sqrt(sum((v - sum(mid) / n) ** 2 for v in mid) / (n - 1)) if n > 1 else 0.0
            width = float(f"{3.5 * sd / n ** (1 / 3):.3g}") if sd > 0 else 1.0
        count = max(1, math.ceil(span / width - 1e-9)) if span > 0 else 1
        if spec.get("count"):
            count = int(spec["count"])
        count = min(count, 1000)
        edges = [lo + width * i for i in range(count + 1)]
        tally = [0] * count
        for v in mid:
            i = math.ceil((v - lo) / width - 1e-9) - 1 if v > lo else 0
            tally[min(max(i, 0), count - 1)] += 1
        for i in range(count):
            a, b = _num_text(edges[i], decimal), _num_text(edges[i + 1], decimal)
            first = i == 0 and under is None
            labels.append(f"{'[' if first else '('}{a}, {b}]")
            counts.append(float(tally[i]))
    if over is not None:
        labels.append(f">{_num_text(over, decimal)}")
        counts.append(float(len(high_vals)))
    return labels, counts


def pareto(cats: list[str] | None, values: list[float | None], spec: dict[str, Any], decimal: str) -> dict[str, Any]:
    """Pareto como Excel: con categorías, la suma de cada una; sin ellas, los intervalos del histograma. De mayor a
    menor, con el porcentaje acumulado (de 0 a 1) para la línea."""
    if cats is not None:
        totals: dict[str, float] = {}
        for c, v in zip(cats, values, strict=False):
            if v is not None:
                totals[c] = totals.get(c, 0.0) + v
        pairs = list(totals.items())
    else:
        labels, counts = bins([v for v in values if v is not None], spec, decimal)
        pairs = list(zip(labels, counts, strict=True))
    pairs.sort(key=lambda x: -x[1])  # estable: los empates quedan en su orden
    total = sum(v for _, v in pairs)
    cum, run = [], 0.0
    for _, v in pairs:
        run += v
        cum.append(run / total if total else 0.0)
    return {"cats": [c for c, _ in pairs], "values": [v for _, v in pairs], "cum": cum}


def waterfall(values: list[float | None], totals: list[int]) -> dict[str, Any]:
    """Cascada: cada barra empieza donde terminó la anterior; un total va de cero a su valor (Excel: «Establecer como
    total»)."""
    start, end = [], []
    run = 0.0
    marks = set(totals)
    for i, v in enumerate(values):
        v = v or 0.0
        if i in marks:
            start.append(0.0)
            end.append(v)
            run = v
        else:
            start.append(run)
            run += v
            end.append(run)
    return {"start": start, "end": end}


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Sistema lineal pequeño por eliminación de Gauss con pivote parcial (None si no tiene una sola solución)."""
    n = len(b)
    m = [[*row, b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-300:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                for k in range(col, n + 1):
                    m[r][k] -= f * m[col][k]
    return [m[i][n] / m[i][i] for i in range(n)]


def _polyfit(xs: list[float], ys: list[float], order: int) -> list[float] | None:
    """Coeficientes c0…cn de y = c0 + c1·x + … por mínimos cuadrados."""
    k = order + 1
    if len(xs) < k:
        return None
    sums = [sum(x**i for x in xs) for i in range(2 * order + 1)]
    a = [[sums[i + j] for j in range(k)] for i in range(k)]
    b = [sum(y * x**i for x, y in zip(xs, ys, strict=True)) for i in range(k)]
    return _solve(a, b)


def _r2(ys: list[float], fit: list[float]) -> float | None:
    mean = sum(ys) / len(ys)
    tot = sum((y - mean) ** 2 for y in ys)
    if tot == 0:
        return None
    return 1 - sum((y - f) ** 2 for y, f in zip(ys, fit, strict=True)) / tot


def _g(n: float, decimal: str) -> str:
    text = f"{n:.4g}"
    if "e" in text:
        mantissa, exp = text.split("e")
        text = f"{mantissa}E{int(exp):+03d}"
    return text.replace(".", decimal) if decimal != "." else text


def _signed(n: float, decimal: str) -> str:
    return f"- {_g(-n, decimal)}" if n < 0 else f"+ {_g(n, decimal)}"


def trendline(xs: list[float], ys: list[float], spec: dict[str, Any], decimal: str) -> dict[str, Any] | None:
    """Línea de tendencia de una serie (los puntos para dibujarla, su ecuación y su R², como Excel). Para la
    exponencial y la potencial, el R² es el de la regresión de ln(y), como en Excel."""
    kind = spec["kind"]
    pts = [(x, y) for x, y in zip(xs, ys, strict=True)]
    if kind == "movavg":
        p = int(spec["period"])
        if len(pts) < p:
            return None
        out = [[pts[i][0], sum(y for _, y in pts[i - p + 1 : i + 1]) / p] for i in range(p - 1, len(pts))]
        return {"points": out, "eq": None, "r2": None}
    if kind in ("log", "power"):
        pts = [(x, y) for x, y in pts if x > 0]
    if kind in ("exp", "power"):
        pts = [(x, y) for x, y in pts if y > 0]
    if len(pts) < 2:
        return None
    px = [x for x, _ in pts]
    py = [y for _, y in pts]
    tx = [math.log(x) for x in px] if kind in ("log", "power") else px
    ty = [math.log(y) for y in py] if kind in ("exp", "power") else py
    order = int(spec["order"]) if kind == "poly" else 1
    coef = _polyfit(tx, ty, order)
    if coef is None:
        return None

    def f(x: float) -> float | None:
        if kind in ("log", "power") and x <= 0:
            return None
        t = math.log(x) if kind in ("log", "power") else x
        v = sum(c * t**i for i, c in enumerate(coef))
        if kind in ("exp", "power"):
            try:
                return math.exp(v)
            except OverflowError:
                return None
        return v

    fitted = [sum(c * t**i for i, c in enumerate(coef)) for t in tx]
    r2 = _r2(ty, fitted)
    lo = min(px) - float(spec.get("backward") or 0)
    hi = max(px) + float(spec.get("forward") or 0)
    if kind in ("log", "power"):
        lo = max(lo, min(px) / 1000)
    step = (hi - lo) / (TREND_SAMPLES - 1) if hi > lo else 0
    samples = [lo + step * i for i in range(TREND_SAMPLES)] if step else [lo]
    points = [[x, y] for x in samples if (y := f(x)) is not None and math.isfinite(y)]
    if kind == "linear":
        eq = f"y = {_g(coef[1], decimal)}x {_signed(coef[0], decimal)}"
    elif kind == "poly":

        def power(i: int) -> str:
            return "x" if i == 1 else f"x^{i}"

        parts = [f"{_g(coef[order], decimal)}{power(order)}"]
        parts += [f"{_signed(coef[i], decimal)}{power(i)}" for i in range(order - 1, 0, -1)]
        eq = "y = " + " ".join([*parts, _signed(coef[0], decimal)])
    elif kind == "exp":
        eq = f"y = {_g(math.exp(coef[0]), decimal)}e^({_g(coef[1], decimal)}x)"
    elif kind == "log":
        eq = f"y = {_g(coef[1], decimal)}ln(x) {_signed(coef[0], decimal)}"
    else:
        eq = f"y = {_g(math.exp(coef[0]), decimal)}x^{_g(coef[1], decimal)}"
    return {"points": points, "eq": eq, "r2": r2}


# ---- todo junto


def _series(
    rd: _Reader, chart: dict[str, Any], i: int, s: dict[str, Any], view: dict[int, str] | None = None
) -> dict[str, Any]:
    if view is not None:
        return _pivot_series(rd, chart, s, view)
    hidden_data = bool(chart.get("hidden_data"))
    vals = rd.line(s["values"], hidden_data)
    cats = rd.line(s.get("cats"), hidden_data)
    sizes = rd.line(s.get("sizes"), hidden_data)
    name = s.get("name") or ""
    if s.get("name_ref"):
        cell = rd.line(s["name_ref"], True)
        name = rd.text(cell.cells[0]) if cell and cell.cells else ""
    if not name:
        name = f"Serie{i + 1}"
    cells = vals.cells if vals else []
    values = [_number(x) for x in cells]
    if chart.get("blanks") == "zero":  # «Mostrar celdas vacías como cero» (los errores siguen sin valor)
        values = [0.0 if _blank(x) else v for v, x in zip(values, cells, strict=True)]
    out: dict[str, Any] = {
        "name": name,
        "values": values,
        "fmt": _fmt(vals.cells) if vals else None,
        "missing": bool(vals and vals.missing),
    }
    n = len(values)
    if cats is not None and not cats.missing:
        texts = [rd.text(x) for x in cats.cells]
        out["cats"] = (texts + [""] * n)[:n]
        nums = [_number(x) if x is not None and x.value and x.value.get("t") == "n" else None for x in cats.cells]
        if chart["chart"] in ("scatter", "bubble"):
            ok = nums[:n] if len(nums) >= n and all(v is not None for v in nums[:n]) else None
            out["x"] = ok if ok is not None else [float(k + 1) for k in range(n)]  # Excel: sin números, 1, 2, 3…
            out["x_fmt"] = _fmt(cats.cells)
            out["x_text"] = ok is None  # las X son texto (se dibujan en 1, 2, 3…)
    elif chart["chart"] in ("scatter", "bubble"):
        out["x"] = [float(k + 1) for k in range(n)]
    if sizes is not None:
        sz = [_number(x) for x in sizes.cells]
        out["sizes"] = (sz + [None] * n)[:n]
    return out


def _pivot_series(rd: _Reader, chart: dict[str, Any], s: dict[str, Any], view: dict[int, str]) -> dict[str, Any]:
    """Una serie de un gráfico dinámico: los valores de las filas de elementos de la tabla dinámica (sin subtotales;
    las filas ocultas de la hoja también cuentan, como en Excel) con las etiquetas de todos sus niveles."""
    vals = rd.line(s["values"], True) or _Line()
    keep = [k for k, pos in enumerate(vals.positions) if pos in view]
    cells = [vals.cells[k] for k in keep]
    values = [_number(x) for x in cells]
    if chart.get("blanks") == "zero":
        values = [0.0 if _blank(x) else v for v, x in zip(values, cells, strict=True)]
    return {
        "name": s.get("name") or "",
        "values": values,
        "fmt": _fmt(cells),
        "missing": vals.missing,
        "cats": [view[vals.positions[k]] for k in keep],
    }


def chart_values(chart: dict[str, Any], rd: _Reader, decimal: str) -> dict[str, Any]:
    view = None
    pivot = None
    if chart.get("pivot"):
        found = pc.find(rd.sheets, str(chart["pivot"]))
        if found is None:  # su tabla dinámica ya no está: no hay nada que dibujar
            return {"series": [], "pivot_missing": True}
        view = pc.labels(found[1])
        pivot = {"sheet": found[0].name, "name": found[1]["name"]}  # de qué tabla dinámica es (y en qué hoja)
    series = [_series(rd, chart, i, s, view) for i, s in enumerate(chart["series"])]
    out: dict[str, Any] = {"series": series}
    if pivot is not None:
        out["pivot"] = pivot
    if not series:
        return out
    kind = chart["chart"]
    first = series[0]
    if kind == "histogram":
        labels, counts = bins([v for v in first["values"] if v is not None], chart.get("bins") or {}, decimal)
        out["derived"] = {"cats": labels, "values": counts}
    elif kind == "pareto":
        out["derived"] = pareto(first.get("cats"), first["values"], chart.get("bins") or {}, decimal)
    elif kind == "waterfall":
        out["derived"] = waterfall(first["values"], list(chart.get("totals") or []))
    if kind not in ("pie", "doughnut", "histogram", "pareto", "waterfall", "funnel", "radar"):
        for s, spec in zip(series, chart["series"], strict=True):
            if spec.get("trend"):
                xs = s.get("x") or [float(k + 1) for k in range(len(s["values"]))]
                pairs = [(x, y) for x, y in zip(xs, s["values"], strict=False) if y is not None]
                s["trend"] = trendline([x for x, _ in pairs], [y for _, y in pairs], spec["trend"], decimal)
    return out


def preview(
    db: Session, sheets: list[WorkbookSheet], chart: dict[str, Any], settings: dict[str, Any]
) -> dict[str, Any]:
    budget = _Budget()
    out = chart_values(chart, _Reader(db, sheets, settings, budget), str(settings.get("decimal", ".")))
    return {"chart": out, "truncated": budget.truncated}


def sheet_charts(
    db: Session, sheets: list[WorkbookSheet], sheet: WorkbookSheet, settings: dict[str, Any]
) -> dict[str, Any]:
    """Los datos de cada gráfico de la hoja, por su identificador."""
    budget = _Budget()
    rd = _Reader(db, sheets, settings, budget)
    decimal = str(settings.get("decimal", "."))
    out: dict[str, Any] = {}
    for obj in dw.load(sheet.objects):
        if obj["kind"] == "chart":
            out[obj["id"]] = chart_values(obj, rd, decimal)
    return {"charts": out, "truncated": budget.truncated}
