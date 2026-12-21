"""Ventana Inspección en XLSX: `<cellWatches><cellWatch r="B3"/></cellWatches>` de cada hoja.

openpyxl conoce el elemento pero no lo lee ni lo escribe: se lee del XML de cada hoja y, al guardar, su escritor de
hojas se envuelve para escribirlo en su lugar (después de los saltos de página, antes de los dibujos y las tablas).
"""

import io
import zipfile
from typing import Any
from xml.etree import ElementTree

from openpyxl.worksheet import _writer as sheet_writer
from openpyxl.worksheet.cell_watch import CellWatch, CellWatches

from app.sheets import watches as wt
from app.sheets.files import safe_xml
from app.sheets.files.model import Report, SheetData
from app.sheets.files.validations import _sheet_parts
from app.sheets.refs import MAX_COLS, MAX_ROWS, col_index, col_letters

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _cell(ref: str) -> tuple[int, int] | None:
    ref = ref.replace("$", "").strip().upper()
    letters = ref.rstrip("0123456789")
    digits = ref[len(letters) :]
    if not letters or not digits or not letters.isalpha() or len(letters) > 3 or len(digits) > 7:
        return None
    r, c = int(digits) - 1, col_index(letters)
    return (r, c) if 0 <= r < MAX_ROWS and 0 <= c < MAX_COLS else None


def read_xlsx(content: bytes, sheets: list[SheetData], report: Report) -> None:
    """Las inspecciones de cada hoja en `SheetData.watches`."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            parts = _sheet_parts(zf)
            names = set(zf.namelist())
            for sheet in sheets:
                part = parts.get(sheet.name)
                if part is None or part not in names:
                    continue
                found: list[tuple[int, int]] = []
                with zf.open(part) as stream:
                    for _event, el in safe_xml.iterparse(stream, events=("end",)):
                        if el.tag == f"{{{_MAIN}}}row":
                            el.clear()  # las celdas no hacen falta aquí
                        elif el.tag == f"{{{_MAIN}}}cellWatch" and (cell := _cell(el.get("r") or "")) is not None:
                            found.append(cell)
                sheet.watches = wt.dump(wt.load([list(x) for x in found]))
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile):
        report.warn("watches")  # el libro se importa igual, sin sus inspecciones


def write_xlsx(ws: Any, sheet: Any) -> None:
    cells = wt.load(getattr(sheet, "watches", None))
    if cells:
        internals: Any = ws
        internals._requiem_watches = [f"{col_letters(c)}{r + 1}" for r, c in cells]


_sheet_writer: Any = sheet_writer.WorksheetWriter
_original_breaks = _sheet_writer.write_breaks


def _write_breaks(self: Any) -> None:
    _original_breaks(self)
    refs = getattr(self.ws, "_requiem_watches", None)
    if refs:
        self.xf.send(CellWatches(cellWatch=[CellWatch(r=x) for x in refs]).to_tree())


if getattr(_sheet_writer.write_breaks, "__name__", "") != "_write_breaks":
    _sheet_writer.write_breaks = _write_breaks
