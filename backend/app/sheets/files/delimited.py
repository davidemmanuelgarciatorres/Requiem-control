"""CSV y TSV: importar a una hoja y exportar una hoja.

Importar: cada campo se interpreta igual que si se escribiera en la celda (números, moneda, porcentajes, fechas,
VERDADERO/FALSO, fórmulas), como hacen Excel y Google Sheets al abrir un CSV. Un archivo separado por «;» usa la coma
decimal (CSV de Excel en español).

Exportar: los valores como se ven en la hoja (con su formato), UTF-8 con BOM para que Excel lea los acentos, y con
protección contra inyección de fórmulas: un texto que empiece con = + - @ (o tabulador / retorno) se escribe con
apóstrofo para que Excel lo trate como texto.
"""

import csv
import io
import re
from collections.abc import Iterable
from typing import Any

from app.errors import ApiError
from app.ingestion.validation import UploadRejected, _detect_text_encoding
from app.sheets import values
from app.sheets.calc import numfmt, xl
from app.sheets.calc.engine import auto_format
from app.sheets.calc.lexer import normalize
from app.sheets.files.model import BookData, Report, SheetData
from app.sheets.ops import MAX_SHEET_CELLS
from app.sheets.refs import MAX_COLS, MAX_ROWS

DELIMITERS = [",", ";", "\t", "|"]
DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
# Un número con formato (p. ej. «-$1,200.50», «-15%», «(3.5)») no es una fórmula aunque empiece con «-».
_PLAIN_NUMBER = re.compile(r"^[-+]?[\s$€£¥]*[0-9][0-9.,\s]*%?[\s$€£¥]*$")
_FORBIDDEN_NAME = re.compile(r"[\[\]:*?/\\]")


def read_delimited(content: bytes, *, tab: bool, sheet_name: str) -> BookData:
    try:
        encoding = _detect_text_encoding(content)
    except UploadRejected as e:
        raise ApiError(422, "import.encoding" if e.code == "upload.encoding" else "import.binary", e.message) from e
    text = content.decode(encoding)
    delimiter = "\t" if tab else _sniff(text)
    decimal = "," if delimiter == ";" else "."
    report = Report("tsv" if tab else "csv")
    report.details = {"encoding": "UTF-8" if encoding.startswith("utf") else "Windows-1252", "delimiter": delimiter}
    sheet = SheetData(name=_sheet_name(sheet_name))
    max_c = 0
    try:
        for r, row in enumerate(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)):
            if r >= MAX_ROWS:
                raise ApiError(422, "import.too_many_rows", "El archivo tiene demasiadas filas.", {"limit": MAX_ROWS})
            if len(row) > MAX_COLS:
                raise ApiError(
                    422, "import.too_many_columns", "El archivo tiene demasiadas columnas.", {"limit": MAX_COLS}
                )
            for c, field in enumerate(row):
                if field == "":
                    continue
                sheet.cells[(r, c)] = _cell(field[: values.MAX_INPUT], decimal)
                max_c = max(max_c, c)
            if len(sheet.cells) > MAX_SHEET_CELLS:
                raise ApiError(
                    422, "import.too_many_cells", "El archivo tiene demasiadas celdas.", {"limit": MAX_SHEET_CELLS}
                )
    except csv.Error as e:
        raise ApiError(422, "import.corrupt", "El archivo de texto tiene un formato inválido.") from e
    if not sheet.cells:
        raise ApiError(422, "import.empty", "El archivo no tiene datos.")
    max_r = max(r for r, _ in sheet.cells)
    sheet.row_count = min(MAX_ROWS, max(1000, max_r + 1))
    sheet.col_count = min(MAX_COLS, max(26, max_c + 1))
    settings: dict[str, Any] = {"decimal": ",", "locale": "es-ES"} if decimal == "," else {}
    return BookData([sheet], report, settings)


def _sniff(text: str) -> str:
    sample = text[:65536]
    try:
        return csv.Sniffer().sniff(sample, delimiters="".join(DELIMITERS)).delimiter
    except csv.Error:  # si el detector duda: el separador más frecuente en la primera línea
        first = sample.splitlines()[0] if sample else ""
        return max(DELIMITERS, key=first.count)


def _cell(field: str, decimal: str) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None]:
    parsed = values.parse_input(field, decimal=decimal, dmy=True)
    if parsed.formula:
        raw = normalize(field, decimal)
        fmt = auto_format(raw, decimal)
        return raw, None, ({"nf": fmt} if fmt else None)
    return field, parsed.value, ({"nf": parsed.numfmt} if parsed.numfmt else None)


def _sheet_name(name: str) -> str:
    clean = " ".join(_FORBIDDEN_NAME.sub(" ", name).split()).strip("'")[:100]
    return clean or "Hoja 1"


# ---- exportar


def display(value: dict[str, Any] | None, nf: str | None, settings: dict[str, Any]) -> str:
    """El texto que se ve en la celda (como lo dibuja la hoja)."""
    if value is None:
        return ""
    t, v = value.get("t"), value.get("v")
    if t == "n":
        try:
            return numfmt.format_number(float(v or 0), nf or "General", settings["locale"], settings["decimal"])
        except (xl.XlError, ValueError, OverflowError):
            return xl.general(float(v or 0), settings["decimal"])
    if t == "b":
        return xl.bool_text(bool(v), settings)
    if t == "e":
        return str(v)
    text = str(v if v is not None else "")
    return numfmt.format_text(text, nf) if nf else text


def safe(text: str) -> str:
    """Protección contra inyección de fórmulas al abrir el archivo en otra hoja de cálculo."""
    if text.startswith(DANGEROUS) and not _PLAIN_NUMBER.match(text):
        return "'" + text
    return text


def write_delimited(rows: Iterable[list[str]], *, tab: bool, decimal: str) -> bytes:
    buf = io.StringIO()
    delimiter = "\t" if tab else (";" if decimal == "," else ",")
    writer = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n")
    for row in rows:
        writer.writerow([safe(cell) for cell in row])
    return ("﻿" + buf.getvalue()).encode("utf-8")
