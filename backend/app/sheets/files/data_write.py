"""Exportar una hoja como datos: JSON (registros con tipo) y SQL (CREATE TABLE + INSERT).

Se exporta lo que se ve: el resultado de cada fórmula (no la fórmula), las fechas como fechas y los números como
números. La primera fila se usa como nombres de columna si es solo texto (encabezados); si no, las letras A, B, C…
Las filas completamente vacías no se exportan.
"""

import json
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from app.sheets.files.table import CellError, SheetTable, header, iso

SQL_BATCH = 500  # filas por INSERT


def build_json(book: str, table: SheetTable) -> bytes:
    columns, start = header(table)
    rows: list[dict[str, Any]] = []
    for r in range(start, table.rows):
        if table.empty_row(r):
            continue
        rows.append({name: _json_value(table.value(r, c)) for c, name in enumerate(columns)})
    doc = {"workbook": book, "sheet": table.name, "columns": columns, "rows": rows}
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _json_value(v: Any) -> Any:
    if isinstance(v, date | datetime | time):
        return iso(v)
    if isinstance(v, CellError):
        return str(v)
    return v


# ---- SQL


def _ident(name: str) -> str:
    """Identificador entre comillas dobles (SQL estándar): conserva mayúsculas, espacios y acentos."""
    clean = "".join(ch for ch in name if ch.isprintable()).strip() or "columna"
    return '"' + clean[:63].replace('"', '""') + '"'


def _column_type(values: list[Any]) -> str:
    present = [v for v in values if v is not None and not isinstance(v, CellError)]
    if not present:
        return "TEXT"
    if all(isinstance(v, bool) for v in present):
        return "BOOLEAN"
    if all(isinstance(v, int | float) and not isinstance(v, bool) for v in present):
        return "NUMERIC"
    if all(isinstance(v, datetime) for v in present):
        return "TIMESTAMP"
    if all(isinstance(v, date) and not isinstance(v, datetime) for v in present):
        return "DATE"
    if all(isinstance(v, time) for v in present):
        return "TIME"
    return "TEXT"


def _literal(v: Any, kind: str) -> str:
    if v is None or (isinstance(v, CellError) and kind != "TEXT"):
        return "NULL"
    if kind == "TEXT":
        text = iso(v) if isinstance(v, date | datetime | time) else str(v)
        if isinstance(v, bool):
            text = "TRUE" if v else "FALSE"
        elif isinstance(v, float):
            text = _number(v)
        return "'" + text.replace("'", "''") + "'"
    if kind == "BOOLEAN":
        return "TRUE" if v else "FALSE"
    if kind == "NUMERIC":
        return _number(v)
    return "'" + iso(v) + "'"


def _number(v: int | float) -> str:
    if isinstance(v, int):
        return str(v)
    text = repr(v)
    return format(Decimal(text), "f") if "e" in text or "E" in text else text


def build_sql(book: str, table: SheetTable) -> bytes:
    columns, start = header(table)
    data = [r for r in range(start, table.rows) if not table.empty_row(r)]
    kinds = [_column_type([table.value(r, c) for r in data]) for c in range(table.cols)]
    errors = sum(
        1 for r in data for c in range(table.cols) if isinstance(table.value(r, c), CellError) and kinds[c] != "TEXT"
    )
    name = _ident(table.name)
    cols = ", ".join(_ident(c) for c in columns)
    out = [
        f"-- {book} · {table.name}".replace("\n", " "),
        "-- Exportado por REQUIEM Control: SQL estándar (PostgreSQL, SQLite; MySQL con ANSI_QUOTES).",
    ]
    if errors:
        out.append(f"-- {errors} celdas con error de fórmula se escribieron como NULL.")
    if not columns:
        out.append("-- La hoja está vacía.")
        return ("\n".join(out) + "\n").encode("utf-8")
    out.append(f"CREATE TABLE {name} (")
    out.append(",\n".join(f"  {_ident(c)} {k}" for c, k in zip(columns, kinds, strict=True)))
    out.append(");")
    for i in range(0, len(data), SQL_BATCH):
        rows = [
            "(" + ", ".join(_literal(table.value(r, c), kinds[c]) for c in range(table.cols)) + ")"
            for r in data[i : i + SQL_BATCH]
        ]
        out.append(f"INSERT INTO {name} ({cols}) VALUES\n" + ",\n".join(rows) + ";")
    return ("\n".join(out) + "\n").encode("utf-8")
