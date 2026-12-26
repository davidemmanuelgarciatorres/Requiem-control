"""Generar informe: una hoja nueva con indicadores, tablas, gráficos y hallazgos de la tabla.

Las cifras del informe son fórmulas que leen los datos de origen: cambian con ellos y se pueden revisar celda por celda.
"""

import calendar
from datetime import date
from typing import Any

from app.sheets import values
from app.sheets.ai.ask import Plan, Writer, grouped
from app.sheets.ai.insights import Finding, months
from app.sheets.ai.table import Column, TableData
from app.sheets.calc.lexer import quote_sheet
from app.sheets.refs import a1

MAX_GROUPS = 12
MAX_MONTHS = 24
HEAD = {"b": True, "bg": "#1F3A5F", "fc": "#FFFFFF"}


def sheet_name(taken: list[str], spanish: bool) -> str:
    base = "Informe" if spanish else "Report"
    used = {x.casefold() for x in taken}
    n, name = 1, base
    while name.casefold() in used:
        n += 1
        name = f"{base} {n}"
    return name


def build(
    t: TableData, findings: list[Finding], *, name: str, today: date, spanish: bool
) -> tuple[list[dict[str, Any]], list[str]]:
    """Las operaciones que crean el informe (la hoja nueva se escribe «new») y lo que lleva, en palabras."""
    w = Writer(t, spanish)
    cells: list[dict[str, Any]] = []
    styles: list[dict[str, Any]] = []
    objects: list[dict[str, Any]] = []
    sections: list[str] = []

    def tr(es: str, en: str) -> str:
        return es if spanish else en

    def text(r: int, c: int, value: str) -> None:
        raw = values.value_to_input({"t": "s", "v": value}, decimal=t.decimal, dmy=bool(t.settings["dmy"]))
        cells.append({"r": r, "c": c, "input": raw})

    def formula(r: int, c: int, value: str) -> None:
        cells.append({"r": r, "c": c, "input": value})

    def style(box: list[int], patch: dict[str, Any]) -> None:
        styles.append({"type": "style", "sheet": "new", "ranges": [box], "patch": patch})

    def nf(col: Column) -> str:
        return col.nf or "#,##0.00"

    def chart(cid: str, kind: str, r: int, first: int, last: int, title: str) -> None:
        here = quote_sheet(name)
        span = {k: f"={here}!${k}${first + 1}:${k}${last + 1}" for k in "AB"}
        series = {"name_ref": f"={here}!$B${first}", "values": span["B"], "cats": span["A"]}
        box = {"r": r, "c": 4, "w": 480, "h": 288, "name": title, "alt": title}
        objects.append({"id": cid, "kind": "chart", "chart": kind, "series": [series], "title": title, **box})

    text(0, 0, tr(f"Informe de {t.sheet.name}", f"{t.sheet.name} report"))
    style([0, 0, 0, 0], {"b": True, "fs": 16})
    text(
        1,
        0,
        tr(
            f"Fuente: {t.label} · {today.isoformat()} · Las cifras son fórmulas: cambian con los datos.",
            f"Source: {t.label} · {today.isoformat()} · The figures are formulas: they change with the data.",
        ),
    )
    style([1, 0, 1, 0], {"i": True})

    # Indicadores
    row = 3
    text(row, 0, tr("Indicador", "Indicator"))
    text(row, 1, tr("Valor", "Value"))
    style([row, 0, row, 1], HEAD)
    row += 1
    main = max(t.columns, key=lambda c: len(c.items))
    text(row, 0, tr("Registros", "Records"))
    formula(row, 1, "=" + w.fn("COUNTA", t.span(main, sheet=True)))
    row += 1
    names = (("SUM", "Total de", "Total"), ("AVERAGE", "Promedio de", "Average"), ("MAX", "Máximo de", "Highest"))
    for m in t.measures[:3]:
        start = row
        for fn, es, en in names:
            text(row, 0, tr(f"{es} {m.name}", f"{en} {m.name}"))
            formula(row, 1, "=" + w.fn(fn, t.span(m, sheet=True)))
            row += 1
        style([start, 1, row - 1, 1], {"nf": nf(m)})
    sections.append(tr(f"Indicadores: {row - 4}", f"Indicators: {row - 4}"))

    measure = t.measures[0] if t.measures else None
    category = next((c for c in t.of("text") if c.is_category), None)
    if measure is not None and category is not None:
        groups = grouped(Plan("groups", agg="sum", measure=measure, group=category), t)[:MAX_GROUPS]
        row += 1
        head = row
        text(row, 0, category.name)
        text(row, 1, measure.name)
        text(row, 2, tr("% del total", "% of total"))
        style([row, 0, row, 2], HEAD)
        total = w.fn("SUM", t.span(measure, sheet=True))
        for label, _ in groups:
            row += 1
            text(row, 0, label)
            formula(row, 1, "=" + w.fn("SUMIF", t.span(category, sheet=True), a1(row, 0), t.span(measure, sheet=True)))
            formula(row, 2, f"={a1(row, 1)}/{total}")
        style([head + 1, 1, row, 1], {"nf": nf(measure)})
        style([head + 1, 2, row, 2], {"nf": "0.0%"})
        title = tr(f"{measure.name} por {category.name}", f"{measure.name} by {category.name}")
        chart("ia-1", "column", 3, head + 1, row, title)
        sections.append(tr(f"Tabla y gráfico: {title}", f"Table and chart: {title}"))
        row += 1
    if measure is not None:
        series = months(t, measure)[-MAX_MONTHS:]
        if len(series) >= 2:
            when = t.of("date")[0]
            row += 1
            head = row
            text(row, 0, tr("Mes", "Month"))
            text(row, 1, measure.name)
            style([row, 0, row, 1], HEAD)
            for label, _ in series:
                row += 1
                y, m_ = (int(x) for x in label.split("-"))
                last = calendar.monthrange(y, m_)[1]
                formula(row, 0, "=" + w.fn("DATE", str(y), str(m_), "1"))
                since, until = a1(row, 0), w.fn("DATE", str(y), str(m_), str(last))
                span = t.span(when, sheet=True)
                formula(
                    row,
                    1,
                    "=" + w.fn("SUMIFS", t.span(measure, sheet=True), span, f'">="&{since}', span, f'"<"&{until}+1'),
                )
            style([head + 1, 0, row, 0], {"nf": "mmm yyyy", "ha": "left"})
            style([head + 1, 1, row, 1], {"nf": nf(measure)})
            title = tr(f"{measure.name} por mes", f"{measure.name} by month")
            chart("ia-2", "line", 20 if objects else 3, head + 1, row, title)
            sections.append(tr(f"Tabla y gráfico: {title}", f"Table and chart: {title}"))
            row += 1

    row += 1
    text(
        row, 0, tr(f"Hallazgos al {today.isoformat()} (texto fijo)", f"Findings as of {today.isoformat()} (fixed text)")
    )
    style([row, 0, row, 0], {"b": True})
    for f in findings:
        row += 1
        text(row, 0, f"• {f.es if spanish else f.en}")
    sections.append(tr(f"Hallazgos: {len(findings)}", f"Findings: {len(findings)}"))

    ops: list[dict[str, Any]] = [
        {"type": "sheet_add", "name": name},
        {"type": "set_cells", "sheet": "new", "cells": cells},
        *styles,
        {"type": "resize", "sheet": "new", "axis": "col", "start": 0, "end": 0, "size": 220},
        {"type": "resize", "sheet": "new", "axis": "col", "start": 1, "end": 1, "size": 130},
    ]
    if objects:
        ops.append({"type": "objects_put", "sheet": "new", "objects": objects})
    return ops, sections
