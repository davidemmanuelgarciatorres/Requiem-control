"""Importar un archivo a un libro nuevo y exportar un libro (o una hoja) a un archivo."""

import math
import re
import uuid
from collections.abc import Callable
from dataclasses import replace
from typing import Any
from urllib.parse import quote

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import audit, entitlements
from app.config import get_settings
from app.errors import ApiError
from app.ingestion.validation import OLE_SIGNATURE, ZIP_SIGNATURE
from app.models import SheetCell, Workbook, WorkbookSheet
from app.sheets import chart_data, filtering, pivot_charts, table_looks
from app.sheets import charts as ch
from app.sheets import drawings as dw
from app.sheets import images as imgs
from app.sheets import pivots as pv
from app.sheets import service as books
from app.sheets import tables as tbl
from app.sheets import watches as wt
from app.sheets.calc import rewrite as rw
from app.sheets.calc import structured as st
from app.sheets.calc.engine import CALC_VERSION, parse_formula
from app.sheets.calc.functions import VOLATILE, lookup
from app.sheets.calc.lexer import Ref, is_formula, quote_sheet, unquote_sheet
from app.sheets.calc.parser import calls_in
from app.sheets.display import display
from app.sheets.files import (
    autofilter,
    condformats,
    data_write,
    delimited,
    html_read,
    html_write,
    ods_read,
    ods_write,
    validations,
    xls_read,
    xlsx_drawings,
    xlsx_pivots,
    xlsx_read,
    xlsx_write,
    xml2003,
)
from app.sheets.files.formulas import convert_decimal, excel_sheet_names
from app.sheets.files.model import MAX_LIST, BookData, SheetData
from app.sheets.files.table import SheetTable
from app.sheets.files.xlsx_read import input_for
from app.sheets.ops import MAX_CAPTURE, MAX_NAMES, Applier, CellState, RestoreCells, check_name, qualify
from app.sheets.refs import MAX_COLS, MAX_ROWS, a1

MAX_EXPORT_CELLS = 1_000_000  # celdas con contenido por exportación a XLSX u ODS
MAX_LOOK_CELLS = 200_000  # celdas de tablas que salen con el aspecto de su estilo (ODS, XML de Excel 2003 y HTML)
MAX_DELIMITED_FIELDS = 5_000_000  # filas × columnas de una hoja exportada a CSV/TSV
_EXTENSIONS = {
    "xlsx": "xlsx",
    "xlsm": "xlsx",
    "xltx": "xlsx",
    "xltm": "xlsx",
    "ods": "ods",
    "ots": "ods",
    "csv": "csv",
    "tsv": "tsv",
    "txt": "csv",
    "xls": "xls",  # .xls: binario de Excel 97-2003, o una página web / XML / texto que un sistema llamó .xls
    "xlt": "xls",
    "xml": "xml",
    "htm": "html",
    "html": "html",
}
MEDIA = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "xml": "application/xml",
    "csv": "text/csv; charset=utf-8",
    "tsv": "text/tab-separated-values; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "json": "application/json",
    "html": "text/html; charset=utf-8",
    "sql": "application/sql",
}
WORKBOOK_FORMATS = ("xlsx", "ods", "xml")  # el libro completo; los demás exportan una hoja


# ---- importar


def _split_name(filename: str) -> tuple[str, str]:
    base = filename.replace("\\", "/").rsplit("/", 1)[-1]
    stem, dot, ext = base.rpartition(".")
    return (stem, ext.lower()) if dot else (base, "")


def read_file(content: bytes, filename: str) -> BookData:
    """Detecta el formato por el contenido (la extensión solo tiene que coincidir) y lee el archivo."""
    if not content:
        raise ApiError(422, "import.empty", "El archivo está vacío.")
    stem, ext = _split_name(filename)
    kind = _EXTENSIONS.get(ext)
    if ext == "xlsb":
        raise ApiError(422, "import.unsupported_format", "Los libros binarios (.xlsb) no se pueden importar.")
    if kind is None:
        raise ApiError(422, "import.unsupported_format", "Formato no admitido. Usa XLSX, XLS, ODS, CSV o TSV.")
    if content.startswith(OLE_SIGNATURE):
        if kind == "xls":
            return xls_read.read_xls(content)
        raise ApiError(422, "import.legacy_or_encrypted", "Libro .xls antiguo o protegido con contraseña.")
    if content.startswith(ZIP_SIGNATURE):
        limit = get_settings().max_uncompressed_bytes
        if kind in ("xlsx", "xls"):  # un .xlsx con la extensión .xls también se abre
            return xlsx_read.read_xlsx(content, max_uncompressed=limit)
        if kind == "ods":
            return ods_read.read_ods(content, max_uncompressed=limit)
        raise ApiError(422, "import.extension_mismatch", "El contenido no coincide con la extensión del archivo.")
    if kind in ("xlsx", "ods"):
        raise ApiError(422, "import.extension_mismatch", "El contenido no coincide con la extensión del archivo.")
    if kind in ("xml", "xls") and xml2003.is_spreadsheet_xml(content):
        return xml2003.read_xml(content)
    if kind in ("html", "xls") and html_read.looks_like_html(content):
        return html_read.read_html(content, sheet_name=stem)
    if kind == "xml":
        raise ApiError(422, "import.unsupported_format", "El XML no es una hoja de cálculo de Excel 2003.")
    if kind == "html":
        raise ApiError(422, "import.empty", "La página no tiene tablas con datos.")
    # Texto: CSV/TSV (algunos sistemas también llaman .xls a un texto separado por tabuladores).
    return delimited.read_delimited(content, tab=ext == "tsv", sheet_name=stem)


_SHEET_BAD = re.compile(r"[\[\]:*?/\\\x00-\x1f]")


def _follow_renamed_sheets(book: BookData, renamed: dict[str, str]) -> None:
    """Las fórmulas y los nombres que apuntaban a una hoja cuyo nombre se tuvo que cambiar la siguen."""

    def fn(ref: Ref) -> Ref | None:
        new = renamed.get(ref.sheet.casefold()) if ref.sheet is not None else None
        return replace(ref, sheet=new) if new is not None else ref

    for s in book.sheets:
        for key, (raw, value, style) in list(s.cells.items()):
            if raw is not None and is_formula(raw) and (new := rw.rewrite(raw, ".", fn)) != raw:
                s.cells[key] = (new, value, style)
    for n in book.names:
        n.formula = rw.rewrite(n.formula, ".", fn)
    for s in book.sheets:
        validations.follow_renamed(s, lambda f: rw.rewrite(f, ".", fn))
        condformats.follow_renamed(s, lambda f: rw.rewrite(f, ".", fn))
        s.objects = ch.rewrite(s.objects, lambda f: rw.rewrite(f, ".", fn)) or s.objects
        s.pivots = [{**p, "source": rw.rewrite(p["source"], ".", fn)} if "!" in p["source"] else p for p in s.pivots]
        for chart_id, source in list(s.pivot_charts.items()):
            if (at := _pivot_source(source)) and (moved := renamed.get(at[0].casefold())) is not None:
                s.pivot_charts[chart_id] = f"{quote_sheet(moved)}!{at[1]}"


def _pivot_source(text: str) -> tuple[str, str] | None:
    """La hoja y el nombre de la tabla dinámica de un gráfico dinámico de XLSX («[Libro.xlsx]Hoja 1!TablaDinámica1»;
    el libro es el mismo archivo)."""
    text = re.sub(r"^\[[^\]]*\]", "", text.strip())
    sheet, bang, name = text.rpartition("!")
    if not bang or not sheet or not name:
        return None
    return unquote_sheet(sheet), name


def _place_tables(book: BookData, taken: set[str]) -> None:
    """El nombre de una tabla es único en el libro, entre las tablas y los nombres definidos (`taken`, en mayúsculas):
    la tabla del archivo que choca con uno ocupado lleva otro («Ventas_2») y las fórmulas del archivo que la usaban la
    siguen. Va antes de convertir el separador decimal (las fórmulas siguen escritas como en el archivo)."""
    outside = set(taken)
    follow: list[tuple[str, str]] = []
    for s in book.sheets:
        for t in s.tables:
            name = str(t["name"])
            if name.upper() in taken:
                t["name"] = tbl.copy_name(name, taken)
                book.report.warn("table_names", s.name, item=name[:40])
                # Si chocó con otra tabla del mismo archivo, no se sabe cuál usa cada fórmula: no se cambian.
                if name.upper() in outside:
                    follow.append((name, str(t["name"])))
            taken.add(str(t["name"]).upper())
    if not follow:
        return

    def rename(raw: str) -> str:
        for old, new in follow:
            raw = rw.rename_table(raw, ".", old, new)
        return raw

    for s in book.sheets:
        for key, (raw, value, style) in list(s.cells.items()):
            if raw is not None and is_formula(raw) and (new := rename(raw)) != raw:
                s.cells[key] = (new, value, style)
    for n in book.names:
        n.formula = rename(n.formula)
    renames = {"=" + old.casefold(): "=" + new for old, new in follow}
    for s in book.sheets:  # el origen de una tabla dinámica que es una tabla renombrada (y sus segmentaciones)
        s.pivots = [{**p, "source": renames.get(str(p["source"]).casefold(), p["source"])} for p in s.pivots]
        s.objects = [
            {**o, "table": renames.get("=" + str(o["table"]).casefold(), "=" + str(o["table"]))[1:]}
            if o.get("kind") == "slicer" and o.get("table")
            else o
            for o in s.objects
        ]


def _cells_without_tables(source: SheetData, decimal: str) -> None:
    """Las celdas de una hoja que se traen sin sus tablas (en la celda seleccionada): las referencias a sus tablas se
    escriben como celdas, como hace Excel al pegar celdas de una tabla en otro libro; las que leen una tabla de otra
    hoja del archivo (que no se trae) quedan en #REF!."""
    found = {str(t["name"]).upper(): st.geom(t, source.name) for t in source.tables}
    if not found:
        return
    boxes = [(st.geom(t, source.name), t["range"]) for t in source.tables]
    for (r, c), (raw, value, style) in list(source.cells.items()):
        if raw is None or "[" not in raw or not is_formula(raw):
            continue
        home = next((g for g, (r0, c0, r1, c1) in boxes if r0 <= r <= r1 and c0 <= c <= c1), None)

        def find(name: str | None, home: st.TableGeom | None = home) -> st.TableGeom | None:
            return home if name is None else found.get(name)

        new = rw.unstructure(raw, decimal, find, source.name, r, only=None)
        if new != raw:
            source.cells[(r, c)] = (new, value, style)


def _import_names(book: BookData, rows: list[WorkbookSheet], decimal: str = ".") -> list[dict[str, Any]]:
    """Nombres definidos del archivo, validados como los que se crean en REQUIEM (los que no cumplen se informan)."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str]] = set()
    for n in book.names:
        scope = rows[n.sheet] if n.sheet is not None and 0 <= n.sheet < len(rows) else None
        try:
            name = check_name(n.name)
            formula = qualify(n.formula, decimal, (scope or rows[0]).name)
        except ApiError:
            book.report.warn("defined_names", item=n.name[:40])
            continue
        key = (str(scope.id) if scope else None, name.upper())
        if key in seen or len(out) >= MAX_NAMES:
            book.report.warn("defined_names", item=name[:40])
            continue
        seen.add(key)
        comment = " ".join((n.comment or "").split())[:255] or None
        out.append({"name": name, "scope": key[0], "formula": formula, "comment": comment})
    return sorted(out, key=lambda x: (x["name"].upper(), x["scope"] or ""))


def adopt_images(db: Session, wb: Workbook, user_id: uuid.UUID, book: BookData) -> None:
    """Guarda en el libro las imágenes de los objetos importados (revisadas y limpiadas como las que se suben) y pone
    su identificador en cada objeto. Si la imagen no pasa la revisión, el objeto no se importa (aviso
    `images_invalid`)."""
    ids: dict[str, str | None] = {}
    for s in book.sheets:
        kept = []
        for obj in s.objects:
            key = obj.get("image") if obj.get("kind") == "image" else None
            if key is not None:
                if key not in ids:
                    raw = book.images.get(key)
                    try:
                        ids[key] = str(imgs.store(db, wb, raw or b"", user_id, imgs.MAX_IMPORT_BYTES).id)
                    except ApiError as e:
                        ids[key] = None
                        book.report.warn("images_invalid", s.name, item=e.code.removeprefix("sheet."))
                if ids[key] is None:
                    continue
                obj = {**obj, "image": ids[key]}
            kept.append(obj)
        s.objects = kept
    book.images.clear()


def safe_sheet_names(names: list[str]) -> list[str]:
    """Nombres válidos en REQUIEM: hasta 100 caracteres, sin [ ] : * ? / ni barra invertida, únicos sin distinguir
    mayúsculas. Excel ya los cumple; un archivo dañado o manipulado podría no hacerlo."""
    out: list[str] = []
    used: set[str] = set()
    for i, name in enumerate(names):
        base = " ".join(_SHEET_BAD.sub(" ", name).split())[:100] or f"Hoja {i + 1}"
        candidate, n = base, 1
        while candidate.casefold() in used:
            n += 1
            suffix = f" ({n})"
            candidate = base[: 100 - len(suffix)] + suffix
        used.add(candidate.casefold())
        out.append(candidate)
    return out


def import_file(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, filename: str, content: bytes) -> dict[str, Any]:
    """Crea un libro con el contenido del archivo. Todo en una transacción: si algo falla no queda nada a medias."""
    entitlements.ensure_tool_available(db, org_id, "imports")
    book = read_file(content, filename)
    books._check_quota(db, org_id)
    stem, _ext = _split_name(filename)
    wb = Workbook(
        organization_id=org_id,
        name=books.clean_name(stem),
        settings={**books.DEFAULT_SETTINGS, **book.settings},
        revision=0,
        created_by=user_id,
        updated_by=user_id,
    )
    db.add(wb)
    db.flush()
    if all(s.hidden for s in book.sheets):
        book.sheets[0].hidden = False  # un libro necesita al menos una hoja visible
    renamed: dict[str, str] = {}
    for s, name in zip(book.sheets, safe_sheet_names([s.name for s in book.sheets]), strict=True):
        if name != s.name:
            book.report.warn("sheet_names", item=s.name[:40])
            renamed.setdefault(s.name.casefold(), name)
            s.name = name
    if renamed:
        _follow_renamed_sheets(book, renamed)
    _place_tables(book, {n.name.upper() for n in book.names})
    adopt_images(db, wb, user_id, book)
    rows: list[WorkbookSheet] = []
    for pos, s in enumerate(book.sheets):
        row = WorkbookSheet(
            workbook_id=wb.id,
            organization_id=org_id,
            position=pos,
            name=s.name,
            color=s.color,
            hidden=s.hidden,
            row_count=s.row_count,
            col_count=s.col_count,
            frozen_rows=s.frozen_rows,
            frozen_cols=s.frozen_cols,
            col_widths=s.col_widths,
            row_heights=s.row_heights,
            hidden_rows=s.hidden_rows,
            hidden_cols=s.hidden_cols,
            merges=s.merges,
            page_setup=s.page_setup,
            outline=s.outline,
            watches=wt.inside(s.watches, s.row_count, s.col_count),
            objects=dw.inside(s.objects, s.row_count, s.col_count),
            validations=validations.rules_for(s, wb.settings, book.report),
            cond_formats=condformats.rules_for(s, wb.settings, book.report),
        )
        db.add(row)
        rows.append(row)
    db.flush()
    wb.names = _import_names(book, rows)
    applier = Applier(db, wb)
    for row, s in zip(rows, book.sheets, strict=True):
        states = [{"r": r, "c": c, "input": i, "value": v, "style": st} for (r, c), (i, v, st) in s.cells.items()]
        if states:
            applier.write_cells(row, states)
    for row, s in zip(rows, book.sheets, strict=True):
        applier.adopt_tables(row, s.tables, book.report)
    applier.recalc.everything = True
    applier.recalculate()
    _adopt_pivots(applier, list(zip(rows, book.sheets, strict=True)), book)
    _bind_pivot_charts(list(zip(rows, book.sheets, strict=True)), book)
    _drop_lost_slicers(list(zip(rows, book.sheets, strict=True)), book)
    for row, s in zip(rows, book.sheets, strict=True):  # con las celdas ya calculadas
        autofilter.place(db, row, s, wb.settings, book.report, [r.id for r in rows])
    applier.check_limits()
    wb.calc_version = CALC_VERSION
    check = _compare(db, rows, book.sheets)
    entitlements.record_use(db, org_id, "imports")
    audit.record(
        db,
        "workbook.import",
        organization_id=org_id,
        user_id=user_id,
        target_type="workbook",
        target_id=wb.id,
        details={
            "format": book.report.format,
            "sheets": len(rows),
            "cells": sum(len(s.cells) for s in book.sheets),
            "warnings": [w["code"] for w in book.report.out()],
        },
    )
    db.flush()
    return {
        "workbook": books.workbook_out(db, wb),
        "report": {
            "format": book.report.format,
            "sheets": [
                {"name": s.name, "cells": len(s.cells), "formulas": len(s.cached), "hidden": s.hidden}
                for s in book.sheets
            ],
            "warnings": book.report.out(),
            "details": book.report.details,
            **check,
        },
    }


def import_into(
    db: Session,
    wb: Workbook,
    user_id: uuid.UUID,
    filename: str,
    content: bytes,
    *,
    mode: str,
    sheet_id: uuid.UUID | None,
    row: int,
    col: int,
    base_revision: int | None,
) -> dict[str, Any]:
    """Importa un archivo al libro abierto (`wb` bloqueado): como hojas nuevas después de la actual (`mode="sheets"`) o
    la primera hoja del archivo a partir de una celda (`mode="here"`, como pegar). Es un cambio más del libro: queda
    en el historial y «Deshacer» lo quita. Cuenta como una importación del plan."""
    entitlements.ensure_tool_available(db, wb.organization_id, "imports")
    book = read_file(content, filename)
    settings = {**books.DEFAULT_SETTINGS, **(wb.settings or {})}
    stale = base_revision is not None and base_revision < wb.revision
    applier = Applier(db, wb)
    live = applier.live()
    if mode == "sheets":
        _place_tables(book, applier.taken_table_names())
    _retarget(book, settings)
    new_ids: list[uuid.UUID] = []
    placed: list[tuple[WorkbookSheet, SheetData]] = []
    check: dict[str, Any] = {"checked": 0, "unverified": 0, "mismatch_count": 0, "mismatches": []}
    if mode == "sheets":
        adopt_images(db, wb, user_id, book)
        renamed: dict[str, str] = {}
        taken = {s.name.casefold() for s in live}
        for s, safe in zip(book.sheets, safe_sheet_names([s.name for s in book.sheets]), strict=True):
            final, n = safe, 1
            while final.casefold() in taken:
                n += 1
                final = f"{safe[: 100 - len(f' ({n})')]} ({n})"
            taken.add(final.casefold())
            if final != s.name:
                renamed.setdefault(s.name.casefold(), final)
                s.name = final
        if renamed:
            _follow_renamed_sheets(book, renamed)
        anchor = next((i for i, s in enumerate(live) if s.id == sheet_id), len(live) - 1)
        rows = [
            applier.import_sheet(
                s,
                anchor + 1 + k,
                validations.rules_for(s, settings, book.report),
                condformats.rules_for(s, settings, book.report),
            )
            for k, s in enumerate(book.sheets)
        ]
        for sheet_row, s in zip(rows, book.sheets, strict=True):
            applier.adopt_tables(sheet_row, s.tables, book.report)
        new_ids = [r.id for r in rows]
        placed = list(zip(rows, book.sheets, strict=True))
        for name in applier.add_names(_import_names(book, rows, str(settings["decimal"]))):
            book.report.warn("defined_names", item=name[:40])
    else:
        target = next((s for s in live if s.id == sheet_id), None)
        if target is None:
            raise ApiError(404, "sheet.not_found", "La hoja no existe.")
        source = next((s for s in book.sheets if not s.hidden), book.sheets[0])
        book.report.warn("other_sheets", n=len(book.sheets) - 1)
        if source.merges:
            book.report.warn("merges_here", n=len(source.merges))
        if source.auto_filter:
            book.report.warn("filters_here")  # en una celda no se trae el filtro (como al pegar)
        if source.validations:
            book.report.warn("validations_here", n=len(source.validations))  # ni las reglas de validación
        if source.cond_formats:
            book.report.warn("cond_formats_here", n=len(source.cond_formats))  # ni el formato condicional
        decimal = str(settings["decimal"])
        if source.tables:
            book.report.warn("tables_here", n=len(source.tables))  # ni las tablas: sus referencias, como celdas
        if source.objects:
            book.report.warn("objects_here", n=len(source.objects))  # ni las imágenes y formas
        if source.pivots:
            book.report.warn("pivots_here", n=len(source.pivots))  # ni las tablas dinámicas: sus valores
        _cells_without_tables(source, decimal)
        states: list[CellState] = []
        for (r, c), (raw, _value, style) in sorted(source.cells.items()):
            if r + row >= MAX_ROWS or c + col >= MAX_COLS:
                raise ApiError(422, "sheet.too_big", "El archivo no cabe a partir de esa celda.")
            if raw is not None and is_formula(raw):  # como pegar: las referencias relativas se desplazan
                raw = rw.rewrite(raw, decimal, rw.shift(row, col))
            states.append(CellState(r=r + row, c=c + col, input=raw, style=style))
        if len(states) > MAX_CAPTURE:
            raise ApiError(
                422, "import.too_many_cells", "Es demasiado para importarlo en una celda.", {"limit": MAX_CAPTURE}
            )
        if not states:
            raise ApiError(422, "import.empty", "El archivo no tiene datos.")
        applier.apply(RestoreCells(type="restore_cells", sheet=target.id, cells=states))
        check["unverified"] = sum(len(s.cached) for s in book.sheets[:1])
    applier.recalculate()
    _adopt_pivots(applier, placed, book)
    _bind_pivot_charts(placed, book)
    _drop_lost_slicers(placed, book)
    for sheet_row, data in placed:  # con las celdas ya calculadas
        autofilter.place(db, sheet_row, data, settings, book.report, [r.id for r, _ in placed])
    applier.check_limits()
    if mode == "sheets":
        check = _compare(db, [applier.sheets[i] for i in new_ids], book.sheets)
    entitlements.record_use(db, wb.organization_id, "imports")
    audit.record(
        db,
        "workbook.import",
        organization_id=wb.organization_id,
        user_id=user_id,
        target_type="workbook",
        target_id=wb.id,
        details={
            "into": True,
            "mode": mode,
            "format": book.report.format,
            "sheets": len(book.sheets) if mode == "sheets" else 1,
            "cells": sum(len(s.cells) for s in book.sheets) if mode == "sheets" else len(book.sheets[0].cells),
            "warnings": [w["code"] for w in book.report.out()],
        },
    )
    summary = {"type": "import", "file": filename[:200], "mode": mode}
    result = books.commit(
        db, wb, user_id, applier, kind="import", ops=[summary], stale=stale, skip_cells=frozenset(new_ids)
    )
    sheets = book.sheets if mode == "sheets" else book.sheets[:1]
    return {
        **result,
        "report": {
            "format": book.report.format,
            "sheets": [
                {"name": s.name, "cells": len(s.cells), "formulas": len(s.cached), "hidden": s.hidden} for s in sheets
            ],
            "warnings": book.report.out(),
            "details": book.report.details,
            **check,
        },
    }


def _adopt_pivots(applier: Applier, placed: list[tuple[WorkbookSheet, SheetData]], book: BookData) -> None:
    """Las tablas dinámicas del archivo, calculadas con las celdas del libro ya escritas y calculadas (su origen puede
    estar en otra hoja). Después se recalcula lo que lee sus celdas."""
    if not any(data.pivots for _, data in placed):
        return
    for row, data in placed:
        if data.pivots:
            applier.adopt_pivots(row, data.pivots, book.report)
    applier.recalculate()


def _bind_pivot_charts(placed: list[tuple[WorkbookSheet, SheetData]], book: BookData) -> None:
    """Cada gráfico dinámico del archivo, unido a su tabla dinámica ya calculada (por la hoja y el nombre que guarda el
    archivo). Si la tabla dinámica no se pudo traer, el gráfico queda como uno normal con lo que dibujaba; si no
    dibujaba nada, no se trae."""
    found: dict[tuple[str, str], tuple[WorkbookSheet, dict[str, Any]]] = {}
    for row, _ in placed:
        for p in pv.load(row.pivots):
            found.setdefault((row.name.casefold(), str(p["name"]).casefold()), (row, p))
    for row, data in placed:
        objs = dw.load(row.objects)
        if not any(o["kind"] == "chart" and o.get("pivot") == xlsx_drawings.PENDING_PIVOT for o in objs):
            continue
        out: list[dict[str, Any]] = []
        for o in objs:
            if o["kind"] != "chart" or o.get("pivot") != xlsx_drawings.PENDING_PIVOT:
                out.append(o)
                continue
            at = _pivot_source(data.pivot_charts.get(o["id"], ""))
            hit = found.get((at[0].casefold(), at[1].casefold())) if at else None
            if hit is not None:
                home, p = hit
                try:
                    out.append(dw.validate(pivot_charts.bind(o, p, home.name)))
                    continue
                except ValueError:
                    pass
            if o["series"]:
                out.append({**o, "pivot": None})
            book.report.warn("pivot_charts", row.name, item=(o["name"] or "")[:40] or None)
        row.objects = dw.dump(out)


def _drop_lost_slicers(placed: list[tuple[WorkbookSheet, SheetData]], book: BookData) -> None:
    """Las segmentaciones del archivo cuya tabla dinámica no se pudo traer (o cuya tabla no se pudo crear) no se
    importan: se informan. Las demás ya filtran (su tabla dinámica se calculó con ellas)."""
    pivots = {str(p["id"]) for row, _ in placed for p in pv.load(row.pivots)}
    tables = {t.name.casefold() for row, _ in placed for t in tbl.load(row.tables)}
    for row, _ in placed:
        objs = dw.load(row.objects)
        keep = []
        for o in objs:
            lost = o["kind"] == "slicer" and (
                o["pivot"] not in pivots if o.get("pivot") else str(o.get("table") or "").casefold() not in tables
            )
            if lost:
                book.report.warn("objects", row.name, item="slicer")
            else:
                keep.append(o)
        if len(keep) != len(objs):
            row.objects = dw.dump(keep)


def _retarget(book: BookData, settings: dict[str, Any]) -> None:
    """Las entradas del archivo, escritas como en el libro destino: su separador decimal (también en las fórmulas) y su
    orden de día y mes. El valor de cada celda no cambia."""
    src, dst = str(book.settings.get("decimal", ".")), str(settings.get("decimal", "."))
    dmy = bool(settings.get("dmy", True))
    if src == dst and dmy:
        return
    for s in book.sheets:
        for key, (raw, value, style) in list(s.cells.items()):
            if raw is not None and is_formula(raw):
                s.cells[key] = (convert_decimal(raw, src, dst), value, style)
            elif value is not None:
                s.cells[key] = (input_for(value, (style or {}).get("nf"), dst, dmy), value, style)
    for n in book.names:
        n.formula = convert_decimal(n.formula, src, dst)


def _same(ours: dict[str, Any] | None, theirs: dict[str, Any]) -> bool:
    if ours is None:
        ours = {"t": "s", "v": ""}
    if ours.get("t") == "n" and theirs.get("t") == "n":
        return math.isclose(float(ours.get("v") or 0), float(theirs.get("v") or 0), rel_tol=1e-9, abs_tol=1e-9)
    if ours.get("t") == "s" and theirs.get("t") == "s":
        return str(ours["v"]) == str(theirs["v"])
    return ours == theirs


def _shown(value: dict[str, Any] | None) -> str:
    if value is None:
        return ""
    t, v = value.get("t"), value.get("v")
    if t == "n":
        return f"{float(v or 0):.15g}"
    if t == "b":
        return "TRUE" if v else "FALSE"
    return str(v)


def _unverifiable(name: str) -> bool:
    """Una función que REQUIEM no conoce, o volátil (HOY, ALEATORIO…), no se puede comparar con el archivo."""
    fn = lookup(name)
    return fn is None or fn.name in VOLATILE


def _compare(db: Session, rows: list[WorkbookSheet], sheets: list[SheetData]) -> dict[str, Any]:
    """Compara el resultado de REQUIEM con el que guardó la aplicación que creó el archivo, fórmula por fórmula."""
    checked = unverified = 0
    mismatches: list[dict[str, Any]] = []
    total = 0
    for row, s in zip(rows, sheets, strict=True):
        if not s.cached:
            continue
        got = {
            (r, c): (raw, value)
            for r, c, raw, value in db.execute(
                select(SheetCell.row, SheetCell.col, SheetCell.input, SheetCell.value).where(
                    SheetCell.sheet_id == row.id, SheetCell.input.like("=%")
                )
            ).all()
        }
        for key, theirs in s.cached.items():
            raw, ours = got.get(key, (None, None))
            node = parse_formula(raw, ".") if raw else None
            if theirs is None or node is None or any(_unverifiable(n) for n in calls_in(node)):
                unverified += 1  # sin resultado guardado, fórmula ilegible, función desconocida o volátil
                continue
            checked += 1
            if not _same(ours, theirs):
                total += 1
                if len(mismatches) < MAX_LIST:
                    mismatches.append(
                        {
                            "sheet": s.name,
                            "cell": a1(*key),
                            "formula": raw,
                            "file": _shown(theirs),
                            "requiem": _shown(ours),
                        }
                    )
    return {"checked": checked, "unverified": unverified, "mismatch_count": total, "mismatches": mismatches}


# ---- exportar

_FILENAME_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def disposition(name: str, ext: str) -> str:
    clean = " ".join(_FILENAME_BAD.sub(" ", name).split())[:120] or "libro"
    ascii_name = clean.encode("ascii", "ignore").decode() or "libro"
    return f"attachment; filename=\"{ascii_name}.{ext}\"; filename*=UTF-8''{quote(clean)}.{ext}"


def export(
    db: Session, wb: Workbook, user_id: uuid.UUID, fmt: str, sheet_id: uuid.UUID | None
) -> tuple[bytes, str, str]:
    """Devuelve (contenido, tipo MIME, Content-Disposition)."""
    settings = {**books.DEFAULT_SETTINGS, **(wb.settings or {})}
    sheets = books.live_sheets(db, wb.id)
    if fmt in WORKBOOK_FORMATS:
        total = db.execute(
            select(func.count()).select_from(SheetCell).where(SheetCell.sheet_id.in_([s.id for s in sheets]))
        ).scalar_one()
        if total > MAX_EXPORT_CELLS:
            raise ApiError(
                422, "export.too_large", "El libro es demasiado grande para exportarlo.", {"limit": MAX_EXPORT_CELLS}
            )
        cells = {s.id: _cells(db, s.id) for s in sheets}
        names = list(wb.names or [])
        if fmt != "xlsx":  # XLSX guarda las tablas; ODS y XML de Excel 2003 no las tienen
            cells, names = _without_tables(sheets, cells, names, str(settings["decimal"]))
            budget = [MAX_LOOK_CELLS]
            cells = {s.id: _with_looks(s, cells[s.id], budget) for s in sheets}
        rows = [xlsx_write.SheetRows(s, cells[s.id]) for s in sheets]
        if fmt in ("xlsx", "ods"):
            used = set().union(*(dw.images_of(dw.load(s.objects)) for s in sheets)) if sheets else set()
            pictures = imgs.data_of(db, wb, used)
            if fmt == "xlsx":
                charts = {str(s.id): chart_data.sheet_charts(db, sheets, s, settings)["charts"] for s in sheets}
                titles = excel_sheet_names([s.name for s in sheets])
                pivots = xlsx_pivots.entries(db, sheets, settings, titles)
                data = xlsx_write.build_xlsx(wb.name, settings, rows, names, pictures, charts, pivots)
            else:
                data = ods_write.build_ods(wb.name, settings, rows, names, pictures)
        else:
            data = xml2003.build_xml(wb.name, settings, rows, names)
        name = wb.name
    else:
        sheet = (
            next((s for s in sheets if s.id == sheet_id), None)
            if sheet_id
            else next((s for s in sheets if not s.hidden), sheets[0] if sheets else None)
        )
        if sheet is None:
            raise ApiError(404, "sheet.not_found", "La hoja no existe.")
        if fmt in ("csv", "tsv", "txt"):
            data = delimited.write_delimited(_grid(db, sheet, settings), tab=fmt != "csv", decimal=settings["decimal"])
        elif fmt == "json":
            data = data_write.build_json(wb.name, _table(db, sheet))
        elif fmt == "sql":
            data = data_write.build_sql(wb.name, _table(db, sheet))
        else:
            table = _table(db, sheet)
            looked = _with_looks(sheet, [(r, c, *cell) for (r, c), cell in table.cells.items()], [MAX_LOOK_CELLS])
            table.cells = {(r, c): (i, v, st) for r, c, i, v, st in looked if r < table.rows and c < table.cols}
            data = html_write.build_html(wb.name, sheet, table, settings)
        name = f"{wb.name} - {sheet.name}"
    audit.record(
        db,
        "workbook.export",
        organization_id=wb.organization_id,
        user_id=user_id,
        target_type="workbook",
        target_id=wb.id,
        details={"format": fmt, **({"sheet": str(sheet_id)} if sheet_id else {})},
    )
    return data, MEDIA[fmt], disposition(name, fmt)


_Row = tuple[int, int, str | None, dict[str, Any] | None, Any]


def _without_tables(
    sheets: list[WorkbookSheet], cells: dict[uuid.UUID, list[_Row]], names: list[dict[str, Any]], decimal: str
) -> tuple[dict[uuid.UUID, list[_Row]], list[dict[str, Any]]]:
    """Para los formatos sin tablas (ODS, XML de Excel 2003): sus referencias (`Tabla1[Monto]`, `[@Monto]`,
    `SUMA(Tabla1)`) se escriben como celdas (`$C$2:$C$4`, `$C5`), para que el archivo dé los mismos resultados."""
    geoms = {g.name.upper(): g for s in sheets for g in (st.geom(t, s.name) for t in s.tables or [])}
    if not geoms:
        return cells, names
    keys = list(geoms)

    def named(raw: str) -> bool:
        upper = raw.upper()
        return "[" in raw or any(k in upper for k in keys)

    out: dict[uuid.UUID, list[_Row]] = {}
    for sheet in sheets:
        mine = [g for g in geoms.values() if g.sheet == sheet.name]
        rows = []
        for r, c, raw, value, style in cells[sheet.id]:
            if raw is not None and is_formula(raw) and named(raw):
                raw = rw.unstructure(raw, decimal, _finder(geoms, mine, r, c), sheet.name, r)
            rows.append((r, c, raw, value, style))
        out[sheet.id] = rows
    fixed = [
        {**item, "formula": rw.unstructure(f, decimal, lambda n: geoms.get(n) if n else None, None, None)}
        if isinstance(f := item.get("formula"), str) and named(f)
        else item
        for item in names
    ]
    return out, fixed


def _with_looks(sheet: WorkbookSheet, rows: list[_Row], budget: list[int]) -> list[_Row]:
    """Para los formatos sin tablas: el aspecto de cada tabla con estilo queda en el formato de sus celdas, con los
    colores exactos del estilo (como al imprimir) y el formato propio de la celda encima, como «Convertir en rango».
    `budget` son las celdas que aún pueden recibirlo en esta descarga: una tabla que no cabe sale sin su aspecto."""
    looks: dict[tuple[int, int], dict[str, Any]] = {}
    hidden: list[Any] | None = None
    for t in tbl.load(sheet.tables):
        if not t.style or t.rect.area > budget[0]:
            continue
        budget[0] -= t.rect.area
        if hidden is None:  # las bandas siguen a las filas que se ven, como en la hoja
            hidden = [*(sheet.hidden_rows or []), *filtering.filtered_spans(sheet)]
        looks.update(table_looks.looks(t, hidden, sheet.hidden_cols or [], exact=True))
    if not looks:
        return rows
    out: list[_Row] = []
    for r, c, raw, value, style in rows:
        look = looks.pop((r, c), None)
        out.append((r, c, raw, value, {**look, **(style or {})} if look else style))
    out.extend((r, c, None, None, look) for (r, c), look in looks.items())
    out.sort(key=lambda x: (x[0], x[1]))
    return out


def _finder(
    geoms: dict[str, st.TableGeom], mine: list[st.TableGeom], r: int, c: int
) -> Callable[[str | None], st.TableGeom | None]:
    """La tabla con ese nombre, o (None) la tabla donde está la celda (r, c)."""

    def find(name: str | None) -> st.TableGeom | None:
        return geoms.get(name) if name else next((g for g in mine if g.contains(r, c)), None)

    return find


def _cells(db: Session, sheet_id: uuid.UUID) -> list[_Row]:
    return [
        (r, c, i, v, st)
        for r, c, i, v, st in db.execute(
            select(SheetCell.row, SheetCell.col, SheetCell.input, SheetCell.value, SheetCell.style)
            .where(SheetCell.sheet_id == sheet_id)
            .order_by(SheetCell.row, SheetCell.col)
        ).all()
    ]


def _table(db: Session, sheet: WorkbookSheet) -> SheetTable:
    """La hoja de A1 a la última celda con contenido, con entrada, valor y formato de cada celda."""
    used = db.execute(
        text("SELECT max(row), max(col) FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL"),
        {"s": sheet.id},
    ).one()
    if used[0] is None:
        return SheetTable(sheet.name, 0, 0)
    rows, cols = used[0] + 1, used[1] + 1
    if rows * cols > MAX_DELIMITED_FIELDS:
        raise ApiError(
            422, "export.too_large", "La hoja es demasiado grande para exportarla.", {"limit": MAX_DELIMITED_FIELDS}
        )
    cells = {(r, c): (i, v, st) for r, c, i, v, st in _cells(db, sheet.id) if r < rows and c < cols}
    return SheetTable(sheet.name, rows, cols, cells)


def _grid(db: Session, sheet: WorkbookSheet, settings: dict[str, Any]) -> list[list[str]]:
    """La hoja como filas de texto (lo que se ve), de A1 a la última celda con contenido."""
    used = db.execute(
        text("SELECT max(row), max(col) FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL"),
        {"s": sheet.id},
    ).one()
    if used[0] is None:
        return []
    rows, cols = used[0] + 1, used[1] + 1
    if rows * cols > MAX_DELIMITED_FIELDS:
        raise ApiError(
            422, "export.too_large", "La hoja es demasiado grande para exportarla.", {"limit": MAX_DELIMITED_FIELDS}
        )
    grid = [[""] * cols for _ in range(rows)]
    for r, c, raw, value, style in _cells(db, sheet.id):
        if raw is None:
            continue
        grid[r][c] = display(value, (style or {}).get("nf"), settings)
    return grid
