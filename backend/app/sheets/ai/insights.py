"""Hallazgos de una tabla: lo que un analista miraría primero, calculado con estadística sencilla.

Cada hallazgo trae su texto y, si aplica, el rango donde se ve. Las cifras salen de las celdas; aquí no participa ningún
modelo. Los hechos que se le pueden mandar a un modelo (`facts`) son totales y conteos: nunca filas ni valores de una
columna que identifique (nombres, correos, folios…).
"""

import math
import statistics
from dataclasses import dataclass
from typing import Any

from app.sheets.ai.ask import Plan, grouped
from app.sheets.ai.table import Column, TableData, is_code
from app.sheets.refs import Rect

MAX_FINDINGS = 12
MIN_FOR_STATS = 8  # con menos datos no se habla de atípicos ni de relaciones


@dataclass
class Finding:
    kind: str  # summary | trend | top | outlier | relation | quality
    es: str
    en: str
    range: Rect | None = None

    def out(self, spanish: bool) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "text": self.es if spanish else self.en,
            "range": self.range.to_list() if self.range else None,
        }


def _col_rect(t: TableData, c: Column) -> Rect:
    return Rect(t.r0, c.c, t.r1, c.c)


def outliers(col: Column) -> list[tuple[int, float]]:
    """Valores muy lejos de los demás (más de tres veces el rango intercuartil; regla de Tukey para «lejanos»)."""
    values = [n for _, n in col.numbers]
    if len(values) < MIN_FOR_STATS:
        return []
    q1, _, q3 = statistics.quantiles(values, n=4)
    width = q3 - q1
    if width <= 0:
        return []
    return [(r, n) for r, n in col.numbers if n < q1 - 3 * width or n > q3 + 3 * width]


def relation(a: Column, b: Column) -> float | None:
    pairs = [(x, b.by_row[r].number) for r, x in a.numbers if r in b.by_row]
    clean = [(x, y) for x, y in pairs if y is not None]
    if len(clean) < MIN_FOR_STATS:
        return None
    try:
        return statistics.correlation([x for x, _ in clean], [y for _, y in clean])
    except statistics.StatisticsError:  # una de las dos no varía
        return None


def months(t: TableData, measure: Column) -> list[tuple[str, float]]:
    dates = t.of("date")
    if not dates:
        return []
    return sorted(grouped(Plan("groups", agg="sum", measure=measure, group=dates[0], by_month=True), t))


def duplicates(t: TableData) -> int:
    seen: set[tuple[str, ...]] = set()
    n = 0
    for r in range(t.r0, t.r1 + 1):
        row = tuple(x.shown.casefold() if (x := c.by_row.get(r)) else "" for c in t.columns)
        if any(row):
            n += row in seen
            seen.add(row)
    return n


def find(t: TableData) -> list[Finding]:
    out: list[Finding] = []
    measures = t.measures
    out.append(
        Finding(
            "summary",
            f"{t.rows} filas y {len(t.columns)} columnas de datos en {t.region.label()}.",
            f"{t.rows} rows and {len(t.columns)} columns of data in {t.region.label()}.",
            t.region,
        )
    )
    for m in measures[:4]:
        values = [n for _, n in m.numbers]
        total, avg = math.fsum(values), math.fsum(values) / len(values)
        lo, hi = t.fmt(min(values), m.nf), t.fmt(max(values), m.nf)
        out.append(
            Finding(
                "summary",
                f"«{m.name}» suma {t.fmt(total, m.nf)}; en promedio {t.fmt(avg, m.nf)}, de {lo} a {hi}.",
                f"«{m.name}» adds up to {t.fmt(total, m.nf)}; {t.fmt(avg, m.nf)} on average, from {lo} to {hi}.",
                _col_rect(t, m),
            )
        )
    for m in measures[:2]:
        out += _trend(t, m)
        for cat in [c for c in t.of("text") if c.is_category][:2]:
            out += _top(t, m, cat)
    for m in measures[:6]:
        far = outliers(m)
        if far:
            r, n = max(far, key=lambda x: abs(x[1]))
            cell = f"{m.letter}{r + 1}"
            out.append(
                Finding(
                    "outlier",
                    f"«{m.name}» tiene {len(far)} valores muy lejos de los demás; el más extremo es {t.fmt(n, m.nf)} "
                    f"en {cell}. Revisa si es correcto.",
                    f"«{m.name}» has {len(far)} values far from the rest; the most extreme is {t.fmt(n, m.nf)} "
                    f"in {cell}. Check whether it is right.",
                    Rect(r, m.c, r, m.c),
                )
            )
    for i, a in enumerate(measures[:6]):
        for b in measures[i + 1 : 6]:
            k = relation(a, b)
            if k is not None and abs(k) >= 0.7:
                same = k > 0
                out.append(
                    Finding(
                        "relation",
                        f"«{a.name}» y «{b.name}» se mueven {'juntas' if same else 'en sentido contrario'} "
                        f"(correlación {t.fmt(round(k, 2))}). Eso no prueba que una cause la otra.",
                        f"«{a.name}» and «{b.name}» move {'together' if same else 'in opposite directions'} "
                        f"(correlation {t.fmt(round(k, 2))}). That does not prove that one causes the other.",
                    )
                )
    out += _quality(t)
    return out[:MAX_FINDINGS]


def _trend(t: TableData, m: Column) -> list[Finding]:
    series = months(t, m)
    if len(series) < 2:
        return []
    (first, a), (last, b) = series[0], series[-1]
    if a == 0:
        return []
    change = (b - a) / abs(a)
    word, word_en = ("subió", "rose") if change > 0 else ("bajó", "fell")
    if abs(change) < 0.005:
        return []
    best = max(series, key=lambda x: x[1])
    return [
        Finding(
            "trend",
            f"«{m.name}» {word} {t.pct(abs(change))} de {first} ({t.fmt(a, m.nf)}) a {last} ({t.fmt(b, m.nf)}). El "
            f"mejor mes fue {best[0]}. El primer y el último mes pueden estar incompletos.",
            f"«{m.name}» {word_en} {t.pct(abs(change))} from {first} ({t.fmt(a, m.nf)}) to {last} ({t.fmt(b, m.nf)}). "
            f"The best month was {best[0]}. The first and last months may be incomplete.",
            _col_rect(t, m),
        )
    ]


def _top(t: TableData, m: Column, cat: Column) -> list[Finding]:
    groups = grouped(Plan("groups", agg="sum", measure=m, group=cat), t)
    total = math.fsum(n for _, n in groups)
    if len(groups) < 2 or total <= 0 or any(n < 0 for _, n in groups):
        return []
    name, n = groups[0]
    low, k = groups[-1]
    return [
        Finding(
            "top",
            f"Por «{cat.name}», «{name}» concentra {t.pct(n / total)} de «{m.name}» ({t.fmt(n, m.nf)}); el menor es "
            f"«{low}» con {t.fmt(k, m.nf)}.",
            f"By «{cat.name}», «{name}» holds {t.pct(n / total)} of «{m.name}» ({t.fmt(n, m.nf)}); the lowest is "
            f"«{low}» with {t.fmt(k, m.nf)}.",
            _col_rect(t, cat),
        )
    ]


def _quality(t: TableData) -> list[Finding]:
    out: list[Finding] = []
    gaps = [(c, t.rows - len(c.items) - c.errors) for c in t.columns]
    gaps = [(c, n) for c, n in gaps if n > 0]
    if gaps:
        es = ", ".join(f"«{c.name}» ({n})" for c, n in gaps[:5])
        out.append(
            Finding(
                "quality", f"Hay celdas vacías en {es}.", f"There are empty cells in {es}.", _col_rect(t, gaps[0][0])
            )
        )
    bad = [c for c in t.columns if c.errors]
    if bad:
        names = ", ".join(f"«{c.name}» ({c.errors})" for c in bad[:5])
        bad_es, bad_en = f"Hay fórmulas con error en {names}.", f"There are formula errors in {names}."
        out.append(
            Finding(
                "quality",
                bad_es,
                bad_en,
                _col_rect(t, bad[0]),
            )
        )
    n = duplicates(t)
    if n:
        out.append(Finding("quality", f"Filas repetidas: {n}.", f"Repeated rows: {n}."))
    return out


def facts(t: TableData, findings: list[Finding], spanish: bool) -> dict[str, Any]:
    """Lo que puede leer un modelo: nombres de columna, conteos y totales."""
    return {
        "rows": t.rows,
        "columns": [
            {"name": c.name, "letter": c.letter, "kind": "code" if is_code(c) else c.kind, "filled": len(c.items)}
            for c in t.columns
        ],
        "highlights": [f.es if spanish else f.en for f in findings],
    }
