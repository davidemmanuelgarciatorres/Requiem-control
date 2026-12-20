"""Segmentaciones de datos (Insertar → Segmentación de datos): los botones de cada una, leídos del origen ahora.

Una segmentación es un objeto de dibujo (`drawings.SlicerObj`) de un campo de una tabla dinámica (por su
identificador) o de una columna de una tabla (por su nombre, que es único en el libro). Lo elegido no se guarda en el
objeto sino donde Excel lo aplica:

- En una tabla dinámica, los elementos ocultos de ese campo (`fields[nivel].hidden`): el mismo filtro que el de su
  botón. Si el campo no está en ninguna área, filtra igual mientras tenga su segmentación (como Excel).
- En una tabla, el criterio de esa columna en el filtro de la tabla («Filtrar por valores»).

Este módulo solo lee: arma los botones (elementos, cuáles están elegidos y cuáles tienen datos con los demás filtros)
y encuentra el destino. Elegir es la operación `slicer_select` de `ops.py`.
"""

from collections.abc import Iterable
from typing import Any

from sqlalchemy.orm import Session

from app.models import WorkbookSheet
from app.sheets import drawings as dw
from app.sheets import filtering
from app.sheets import pivot_charts as pc
from app.sheets import pivot_engine as pve
from app.sheets import pivot_source as pvs
from app.sheets import pivots as pv
from app.sheets import tables as tbl


class SlicerError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def find_table(sheets: Iterable[WorkbookSheet], name: str) -> tuple[WorkbookSheet, tbl.Table] | None:
    """La tabla con ese nombre (sin distinguir mayúsculas) y su hoja; None si ya no está."""
    wanted = name.casefold()
    for sheet in sheets:
        for t in tbl.load(sheet.tables):
            if t.name.casefold() == wanted:
                return sheet, t
    return None


def column_of(table: tbl.Table, field: str) -> int | None:
    """La columna de la hoja de la columna de la tabla con ese nombre; None si ya no está."""
    wanted = field.casefold()
    for k, column in enumerate(table.columns):
        if column.name.casefold() == wanted:
            return table.range[1] + k
    return None


def of_sheet(sheet: WorkbookSheet) -> list[dict[str, Any]]:
    return [o for o in dw.load(sheet.objects) if o["kind"] == "slicer"]


def pivot_fields(sheets: Iterable[WorkbookSheet], pivot_id: str) -> list[str]:
    """Los campos con una segmentación de la tabla dinámica `pivot_id` (en cualquier hoja)."""
    return [o["field"] for s in sheets for o in of_sheet(s) if o.get("pivot") == pivot_id]


def unplaced(p: dict[str, Any], field: str) -> bool:
    """Si el campo no está en ninguna área de la tabla dinámica (lo elegido se guarda con el nombre del campo)."""
    wanted = field.casefold()
    return not any(f.casefold() == wanted for area in ("rows", "cols", "filters") for f in p.get(area) or [])


def hidden_key(p: dict[str, Any], field: str) -> str | None:
    """La clave de `fields` de un campo que no está en ninguna área (como se llama en el origen)."""
    wanted = field.casefold()
    return next((h for h in p.get("heads") or [] if h.casefold() == wanted), None)


def sliced(p: dict[str, Any], fields: Iterable[str]) -> set[str]:
    """Los campos sin área con segmentación (de `fields`) que ahora filtran la tabla dinámica (tienen algo oculto)."""
    out = set()
    opts = p.get("fields") or {}
    for f in fields:
        key = hidden_key(p, f)
        if key is not None and unplaced(p, f) and (opts.get(key) or {}).get("hidden"):
            out.add(key)
    return out


def pivot_items(
    db: Session, sheets: list[WorkbookSheet], settings: dict[str, Any], p: dict[str, Any], field: str, order: str
) -> dict[str, Any]:
    """Los botones de un campo de la tabla dinámica `p` (ver `pivot_engine.slicer_items`)."""
    _, src = pvs.read(db, sheets, settings, p["source"])
    return pve.slicer_items(src, p, field, settings, pivot_fields(sheets, p["id"]), order)


def table_items(
    db: Session, sheet: WorkbookSheet, table: tbl.Table, col: int, settings: dict[str, Any]
) -> dict[str, Any]:
    """Los botones de una columna de una tabla (ver `filtering.slicer_values`)."""
    data = table.data
    if data.rows > filtering.MAX_LINES:
        raise SlicerError("sheet.range_too_large", "La tabla es demasiado grande para filtrar.")
    columns = dict(table.autofilter.columns) if table.filters else {}
    return filtering.slicer_values(db, sheet, data.r0, data.r1, columns, col, filtering.full(settings))


def items(db: Session, sheets: list[WorkbookSheet], settings: dict[str, Any], obj: dict[str, Any]) -> dict[str, Any]:
    """Lo que dibuja una segmentación: sus botones (`key`, `label`, `selected`, `data`), si alguno está sin elegir
    (`filtered`: se puede «Borrar filtro») y, si ya no se puede leer, por qué (`missing`: «target» si su tabla
    dinámica o su tabla ya no está, «field» si ya no tiene ese campo; `error`: otro problema del origen)."""
    out: dict[str, Any] = {"id": obj["id"], "items": [], "truncated": False, "filtered": False, "missing": None}
    blank = pve.words(settings)["blank"]
    try:
        if obj.get("pivot"):
            found = pc.find(sheets, obj["pivot"])
            if found is None:
                return {**out, "missing": "target"}
            p = found[1]
            out["name"] = p["name"]
            got = pivot_items(db, sheets, settings, p, obj["field"], obj["sort"])
            buttons = [{**it, "label": it["label"] if it["key"] != "" else blank} for it in got["items"]]
        else:
            located = find_table(sheets, obj["table"] or "")
            if located is None:
                return {**out, "missing": "target"}
            sheet, table = located
            out["name"] = table.name
            col = column_of(table, obj["field"])
            if col is None:
                return {**out, "missing": "field"}
            got = table_items(db, sheet, table, col, settings)
            buttons = [{**it, "label": it["key"] or blank} for it in got["items"]]
            if obj["sort"] == "desc":
                buttons = [*[b for b in buttons if b["key"]][::-1], *[b for b in buttons if not b["key"]]]
    except pv.PivotError as e:
        return {**out, "missing": "field" if e.code == "sheet.pivot_field" else None, "error": e.code}
    except SlicerError as e:
        return {**out, "error": e.code}
    return {
        **out,
        "items": buttons,
        "truncated": got["truncated"],
        "filtered": any(not b["selected"] for b in buttons),
    }


def sheet_slicers(
    db: Session, sheets: list[WorkbookSheet], sheet: WorkbookSheet, settings: dict[str, Any]
) -> dict[str, Any]:
    """Los botones de todas las segmentaciones de la hoja."""
    return {"slicers": [items(db, sheets, settings, o) for o in of_sheet(sheet)]}
