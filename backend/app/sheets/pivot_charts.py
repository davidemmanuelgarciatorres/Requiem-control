"""Gráficos dinámicos: un gráfico (`charts.py`) unido a una tabla dinámica (`pivots.py`) por su identificador.

Como en Excel, el gráfico dibuja lo que muestra la tabla dinámica: una categoría por cada fila de elementos (sin
subtotales ni totales generales; un elemento contraído es una sola categoría) y una serie por cada columna de
elementos (`pivot_engine.chart_layout`). Cada vez que la tabla dinámica se calcula (crear, cambiar campos, filtrar,
contraer, actualizar, importar) el servidor vuelve a armar las series del gráfico (`bind`): sus rangos apuntan a las
celdas de la tabla dinámica, así que se mueven con ella, y el formato de cada serie (color, tipo, eje, etiquetas,
tendencia) se conserva por su lugar. Al leer los datos (`chart_data.py`) se dejan fuera las filas de subtotales y se
usan las etiquetas de todos los niveles.
"""

from collections.abc import Iterable
from typing import Any

from app.models import WorkbookSheet
from app.sheets import pivots as pv
from app.sheets.charts import ref_formula

# Lo de cada serie que se conserva al volver a armarla (el resto viene de la tabla dinámica).
_KEEP = ("type", "axis2", "color", "lw", "marker", "smooth", "labels", "trend", "hide")


def find(sheets: Iterable[WorkbookSheet], pivot_id: str) -> tuple[WorkbookSheet, dict[str, Any]] | None:
    """La tabla dinámica con ese identificador y su hoja (None si ya no está)."""
    for sheet in sheets:
        for p in pv.load(sheet.pivots):
            if p["id"] == pivot_id:
                return sheet, p
    return None


def bind(obj: dict[str, Any], p: dict[str, Any], sheet_name: str) -> dict[str, Any]:
    """El gráfico `obj` con sus series armadas con lo que muestra la tabla dinámica `p` (de la hoja `sheet_name`)."""
    lay = p.get("chart") or {}
    box = p.get("range")
    old = list(obj.get("series") or [])
    out: list[dict[str, Any]] = []
    cats = lay.get("cats") or []
    if box and cats:
        r0, c0 = int(box[0]), int(box[1])
        rows = [r0 + int(off) for off, _ in cats]
        lo, hi = min(rows), max(rows)
        cat_col = c0 + int(lay.get("col") or 0)
        for i, (off, name) in enumerate(lay.get("series") or []):
            slot = {k: v for k, v in (old[i] if i < len(old) else {}).items() if k in _KEEP}
            col = c0 + int(off)
            out.append(
                {
                    **slot,
                    "name": str(name)[:255],
                    "name_ref": None,
                    "values": ref_formula(sheet_name, lo, col, hi, col),
                    "cats": ref_formula(sheet_name, lo, cat_col, hi, cat_col),
                    "sizes": None,
                }
            )
    return {**obj, "series": out, "pivot": p["id"], "src": None}


def labels(p: dict[str, Any]) -> dict[int, str]:
    """La etiqueta de cada categoría por su fila en la hoja (las de todos sus niveles, unidas como las une Excel en
    un eje de un solo nivel)."""
    box = p.get("range")
    if not box:
        return {}
    r0 = int(box[0])
    return {r0 + int(off): " - ".join(str(x) for x in parts) for off, parts in (p.get("chart") or {}).get("cats", [])}
