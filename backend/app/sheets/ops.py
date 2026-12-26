"""Spreadsheet Engine: operaciones validadas que cambian un libro y devuelven su inversa.

Cada lote se aplica en una transacción. La inversa (otro lote de operaciones) se guarda en el historial y se
devuelve al navegador, que la usa para «deshacer»; deshacer es simplemente aplicar esa inversa como un cambio
más (y su propia inversa sirve para «rehacer»).
"""

import json
import re
import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Workbook, WorkbookSheet
from app.sheets import advanced_filter as af
from app.sheets import (
    cell_styles,
    cleanup,
    condformat,
    consolidate,
    display,
    filtering,
    links,
    page,
    ranged,
    search,
    sorting,
    special,
    table_looks,
    textcols,
    validation,
    values,
)
from app.sheets import charts as ch
from app.sheets import drawings as dw
from app.sheets import images as imgs
from app.sheets import outline as ol
from app.sheets import pivot_charts as pc
from app.sheets import pivot_engine as pve
from app.sheets import pivot_source as pvs
from app.sheets import pivots as pv
from app.sheets import slicers as slc
from app.sheets import subtotals as sbt
from app.sheets import tables as tbl
from app.sheets import views as vw
from app.sheets import watches as wt
from app.sheets.calc import lexer as fx
from app.sheets.calc import rewrite as rw
from app.sheets.calc import structured as st
from app.sheets.calc import xl
from app.sheets.calc.engine import CALC_VERSION, Recalc, auto_format
from app.sheets.calc.parser import ParseError
from app.sheets.calc.parser import parse as parse_formula_strict
from app.sheets.ranged import shift_span as _shift_span
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect, Steps, col_letters
from app.sheets.styles import COLOR_PATTERN, StylePatch, merge_style, validate_style

MAX_BATCH_CELLS = 50_000  # celdas que puede tocar un lote (p. ej. un pegado grande)
MAX_STYLE_AREA = 50_000  # celdas a las que se da formato de una vez
MAX_CAPTURE = 100_000  # celdas con contenido que puede borrar una operación (para poder deshacerla)
MAX_SHEET_CELLS = 200_000  # celdas con contenido o formato por hoja (datos más grandes: módulo de datos)
MAX_SHEETS = 200
MAX_OPS = 200
MAX_NAMES = 1000  # nombres definidos por libro
_NAME = re.compile(r"^[A-Za-z_À-ɏ][\w.À-ɏ]{0,254}$")
_CELL_LIKE = re.compile(r"^\$?[A-Za-z]{1,3}\$?\d{1,7}$")  # A1, $AB$12…: serían referencias, no nombres
_R1C1_LIKE = re.compile(r"^(?:[RrCc]|[Rr]\d*[Cc]\d*)$")
_FORBIDDEN_NAME = set("[]:*?/\\")
STRUCTURAL = {
    "insert_rows",
    "delete_rows",
    "rows_many",
    "insert_cols",
    "delete_cols",
    "insert_cells",
    "delete_cells",
    "sheet_delete",
    "sheet_restore",
    "sheet_move",
    "sheet_duplicate",
    "sheet_add",
    "table_add",
    "table_update",
    "table_delete",
    "table_restore",
}
TABLE_OPS = {"table_add", "table_update", "table_delete", "table_restore"}
FILTER_OPS = {"filter", "filter_column", "filter_apply", "filter_restore", "table_filter_restore", "advanced_filter"}
VALIDATION_OPS = {"validation", "validation_restore"}
CONDFORMAT_OPS = {"cf_add", "cf_edit", "cf_delete", "cf_move", "cf_clear", "cf_restore"}
OUTLINE_OPS = {
    "outline_group",
    "outline_ungroup",
    "outline_toggle",
    "outline_show",
    "outline_clear",
    "outline_settings",
    "subtotals",
    "subtotals_remove",
}


_PERMUTE_SQL = {
    "row": "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
    "AND row = ANY(CAST(:lines AS int[])) AND col BETWEEN :lo AND :hi",
    "col": "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
    "AND col = ANY(CAST(:lines AS int[])) AND row BETWEEN :lo AND :hi",
}
_PARK = 4_000_000  # desplazamiento temporal, mayor que cualquier índice válido (evita choques de clave primaria)
_AXIS_SQL = {
    axis: {
        "shift": f"UPDATE sheet_cells SET {axis} = {axis} + :d + {_PARK} WHERE sheet_id = :s "  # noqa: S608
        f"AND {axis} >= :at AND {axis} < {_PARK}",
        "unshift": f"UPDATE sheet_cells SET {axis} = {axis} - {_PARK} WHERE sheet_id = :s AND {axis} >= {_PARK}",  # noqa: S608
        "max": f"SELECT max({axis}) FROM sheet_cells WHERE sheet_id = :s",  # noqa: S608
        "delete": f"DELETE FROM sheet_cells WHERE sheet_id = :s AND {axis} BETWEEN :a AND :b",  # noqa: S608
        # Insertar o eliminar celdas: lo mismo, solo en las columnas (o filas) :lo a :hi.
        "shift_band": f"UPDATE sheet_cells SET {axis} = {axis} + :d + {_PARK} WHERE sheet_id = :s "  # noqa: S608
        f"AND {axis} >= :at AND {axis} < {_PARK} AND {other} BETWEEN :lo AND :hi",
        "max_band": f"SELECT max({axis}) FROM sheet_cells WHERE sheet_id = :s AND {other} BETWEEN :lo AND :hi",  # noqa: S608
        "delete_band": f"DELETE FROM sheet_cells WHERE sheet_id = :s AND {axis} BETWEEN :a AND :b "  # noqa: S608
        f"AND {other} BETWEEN :lo AND :hi",
    }
    for axis, other in (("row", "col"), ("col", "row"))  # nombres fijos de columna; ningún dato de la petición entra
}


def _limit(code: str, message: str, **extra: Any) -> ApiError:
    return ApiError(422, code, message, extra or None)


CellRef = tuple[Annotated[int, Field(ge=0, lt=MAX_ROWS)], Annotated[int, Field(ge=0, lt=MAX_COLS)]]


class CellPatch(BaseModel):
    """Cambio de una celda: `input` (texto escrito; "" o null la vacía) y/o `style` (cambio de formato)."""

    model_config = ConfigDict(extra="forbid")
    r: int = Field(ge=0, lt=MAX_ROWS)
    c: int = Field(ge=0, lt=MAX_COLS)
    input: str | None = Field(default=None, max_length=values.MAX_INPUT)
    style: StylePatch | None = None


class CellState(BaseModel):
    """Estado exacto de una celda (lo usan las inversas)."""

    model_config = ConfigDict(extra="forbid")
    r: int = Field(ge=0, lt=MAX_ROWS)
    c: int = Field(ge=0, lt=MAX_COLS)
    input: str | None = Field(default=None, max_length=values.MAX_INPUT)
    style: dict[str, Any] | None = None

    @field_validator("style")
    @classmethod
    def _valid_style(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        return validate_style(v)


class _SheetOp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: uuid.UUID


class SetCells(_SheetOp):
    """Escribir en celdas. Con `check`, lo escrito pasa por la validación de datos de cada celda, como al escribir en
    Excel: "all" rechaza lo que no cumple su regla (con el aviso de la regla: detener, advertencia o información) y
    "stop" solo lo que tiene el aviso «Detener» (la persona ya aceptó la advertencia). Sin `check` (pegar desde otra
    aplicación, por ejemplo) no se revisa, también como en Excel."""

    type: Literal["set_cells"]
    cells: list[CellPatch] = Field(min_length=1, max_length=MAX_BATCH_CELLS)
    check: Literal["none", "all", "stop"] = "none"


class RestoreCells(_SheetOp):
    type: Literal["restore_cells"]
    cells: list[CellState] = Field(min_length=1, max_length=MAX_CAPTURE)


class Clear(_SheetOp):
    """Borrar. `range` es un rango; `ranges`, varias áreas a la vez (una selección múltiple, p. ej. de «Ir a
    especial»), con un solo deshacer."""

    type: Literal["clear"]
    range: list[int] | None = None
    ranges: list[list[int]] | None = Field(default=None, min_length=1, max_length=special.MAX_AREAS)
    what: Literal["all", "contents", "formats"] = "all"
    visible: bool = False  # solo lo que se ve: como Excel, las filas que oculta el filtro no se borran

    @model_validator(mode="after")
    def _one(self) -> "Clear":
        if (self.range is None) == (self.ranges is None):
            raise ValueError("Indica «range» o «ranges».")
        return self


class EnterAll(_SheetOp):
    """Ctrl+Enter: lo escrito va a todas las celdas elegidas (también con varias áreas), como Excel. Una fórmula queda
    tal cual en la celda activa (`at`) y en las demás se mueve como al copiarla. Las filas que oculta un filtro y las
    celdas tapadas por una combinación no cambian."""

    type: Literal["enter_all"]
    ranges: list[list[int]] = Field(min_length=1, max_length=special.MAX_AREAS)
    at: list[int] = Field(min_length=2, max_length=2)
    input: str = Field(max_length=values.MAX_INPUT)
    check: Literal["none", "all", "stop"] = "none"


class StyleRanges(_SheetOp):
    type: Literal["style"]
    # Tantas áreas como una selección múltiple (p. ej. de «Ir a especial»); el total de celdas lo limita MAX_STYLE_AREA.
    ranges: list[list[int]] = Field(min_length=1, max_length=special.MAX_AREAS)
    patch: StylePatch
    visible: bool = False  # solo lo que se ve: como Excel, las filas que oculta el filtro no cambian


class CellStyleApply(_SheetOp):
    """Aplica un estilo de celda integrado (Inicio → Estilos de celda): cambia las partes del formato que incluye el
    estilo y la celda lo recuerda (`cell_styles.patch_for`)."""

    type: Literal["cell_style"]
    ranges: list[list[int]] = Field(min_length=1, max_length=special.MAX_AREAS)  # como «style»
    name: str
    visible: bool = False  # solo lo que se ve, como «style»

    @field_validator("name")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in cell_styles.BY_NAME:
            raise ValueError("Ese estilo de celda no existe.")
        return v


class LinkSet(_SheetOp):
    """Insertar, cambiar o quitar un hipervínculo (Insertar → Vínculo, Ctrl+K). Con vínculo, las celdas lo llevan con
    el azul subrayado de Excel; sin él (`null`), se quitan el vínculo y ese aspecto. `text` (una sola celda) es lo que
    muestra la celda, siempre como texto."""

    type: Literal["link"]
    ranges: list[list[int]] = Field(min_length=1, max_length=20)
    link: links.Link | None
    text: str | None = Field(default=None, max_length=values.MAX_INPUT - 1)
    visible: bool = False  # solo lo que se ve, como «style»


class Dims(_SheetOp):
    type: Literal["insert_rows", "delete_rows", "insert_cols", "delete_cols"]
    at: int = Field(ge=0)
    count: int = Field(ge=1, le=100_000)


class RowsMany(_SheetOp):
    """Insertar (o eliminar) filas en varios lugares a la vez: (posición, cuántas) de abajo hacia arriba, en índices de
    antes del cambio. Lo usan Subtotal y su deshacer."""

    type: Literal["rows_many"]
    insert: bool
    steps: list[tuple[Annotated[int, Field(ge=0, le=MAX_ROWS)], Annotated[int, Field(ge=1, le=100_000)]]] = Field(
        min_length=1, max_length=20_000
    )


class ShiftCells(_SheetOp):
    """Insertar celdas en `range` desplazando las demás hacia abajo o a la derecha, o eliminarlas desplazando hacia
    arriba o a la izquierda, como en Excel. Solo se mueven las celdas de esas columnas (o filas)."""

    type: Literal["insert_cells", "delete_cells"]
    range: list[int]
    shift: Literal["down", "right", "up", "left"]

    @model_validator(mode="after")
    def _direction(self) -> Self:
        if (self.type == "insert_cells") != (self.shift in ("down", "right")):
            raise ValueError("al insertar se desplaza abajo o a la derecha; al eliminar, arriba o a la izquierda")
        return self


class Resize(_SheetOp):
    type: Literal["resize"]
    axis: Literal["row", "col"]
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    size: int | None = Field(default=None, ge=4, le=2000)


class Visibility(_SheetOp):
    type: Literal["hide", "unhide"]
    axis: Literal["row", "col"]
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class MergeOp(_SheetOp):
    type: Literal["merge", "unmerge"]
    range: list[int]


class Freeze(_SheetOp):
    type: Literal["freeze"]
    rows: int = Field(ge=0, le=500)
    cols: int = Field(ge=0, le=100)


class GridSize(_SheetOp):
    type: Literal["grid_size"]
    rows: int | None = Field(default=None, ge=1, le=MAX_ROWS)
    cols: int | None = Field(default=None, ge=1, le=MAX_COLS)


class SheetMeta(BaseModel):
    """Metadatos completos de una hoja (inversa de los cambios de estructura)."""

    model_config = ConfigDict(extra="forbid")
    row_count: int = Field(ge=1, le=MAX_ROWS)
    col_count: int = Field(ge=1, le=MAX_COLS)
    frozen_rows: int = Field(ge=0, le=500)
    frozen_cols: int = Field(ge=0, le=100)
    col_widths: dict[str, int] = Field(max_length=MAX_COLS)
    row_heights: dict[str, int] = Field(max_length=100_000)
    hidden_rows: list[list[int]] = Field(max_length=10_000)
    hidden_cols: list[list[int]] = Field(max_length=10_000)
    merges: list[list[int]] = Field(max_length=10_000)
    page_setup: dict[str, Any] | None = None  # (las inversas guardadas antes de la configuración de página no la traen)
    auto_filter: dict[str, Any] | None = None  # (ni las de antes del filtro)
    validations: list[dict[str, Any]] | None = Field(default=None, max_length=validation.MAX_RULES)  # (ni validación)
    cond_formats: list[dict[str, Any]] | None = Field(default=None, max_length=condformat.MAX_RULES)  # (ni formato c.)
    tables: list[tbl.Table] | None = Field(default=None, max_length=tbl.MAX_TABLES)  # (ni las tablas)
    outline: dict[str, Any] | None = None  # (ni el esquema)
    watches: list[list[int]] | None = Field(default=None, max_length=wt.MAX_WATCHES)  # (ni las inspecciones)
    objects: list[dict[str, Any]] | None = Field(default=None, max_length=dw.MAX_OBJECTS)  # (ni los objetos)
    pivots: list[dict[str, Any]] | None = Field(default=None, max_length=pv.MAX_PIVOTS)  # (ni las tablas dinámicas)


class OutlineRange(_SheetOp):
    """Datos → Agrupar / Desagrupar: sube o baja un nivel de esquema las filas (o columnas) de start a end."""

    type: Literal["outline_group", "outline_ungroup"]
    axis: Literal["row", "col"]
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class OutlineToggle(_SheetOp):
    """El botón «−» / «+» de un grupo: contraer u ocultar el detalle, o expandirlo."""

    type: Literal["outline_toggle"]
    axis: Literal["row", "col"]
    index: int = Field(ge=0)
    level: int = Field(ge=1, le=ol.MAX_LEVEL)
    collapse: bool


class OutlineShow(_SheetOp):
    """Los botones de nivel (1, 2, 3…) del esquema."""

    type: Literal["outline_show"]
    axis: Literal["row", "col"]
    level: int = Field(ge=1, le=ol.MAX_LEVEL + 1)


class OutlineClear(_SheetOp):
    """Datos → Desagrupar → Borrar esquema: quita todos los grupos (las filas ocultas siguen ocultas, como Excel)."""

    type: Literal["outline_clear"]
    axis: Literal["row", "col"] | None = None


class OutlineSettings(_SheetOp):
    """Dónde van las filas y columnas de resumen (Excel: Datos → Esquema → Configuración)."""

    type: Literal["outline_settings"]
    below: bool
    right: bool


class SubtotalsOp(_SheetOp):
    """Datos → Subtotal: en cada cambio de `by`, una fila con SUBTOTAL(`fn`) para las columnas `cols`, un total
    general y el esquema, como Excel. `range` es la lista con su fila de encabezados."""

    type: Literal["subtotals"]
    range: list[int]
    by: int = Field(ge=0)
    fn: Literal[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] = 9
    cols: list[int] = Field(min_length=1, max_length=256)
    replace: bool = True
    page_breaks: bool = False
    below: bool = True


class SubtotalsRemove(_SheetOp):
    """Datos → Subtotal → Quitar todos: las filas con SUBTOTAL de la lista y su esquema."""

    type: Literal["subtotals_remove"]
    range: list[int]


class ObjectsPut(_SheetOp):
    """Objetos de dibujo: agrega los nuevos (encima de todo o en la posición `at`) o reemplaza los que ya existen con
    ese identificador, en su lugar. La inversa elimina los nuevos y devuelve los anteriores. Con `sheet` «new», van en
    la hoja que agregó un `sheet_add` anterior del mismo lote (Insertar → Gráfico dinámico en una hoja nueva)."""

    type: Literal["objects_put"]
    sheet: uuid.UUID | Literal["new"]  # type: ignore[assignment]
    objects: list[dict[str, Any]] = Field(min_length=1, max_length=dw.MAX_PER_OP)
    at: int | None = Field(default=None, ge=0, le=dw.MAX_OBJECTS)


class ObjectsDelete(_SheetOp):
    type: Literal["objects_delete"]
    ids: list[str] = Field(min_length=1, max_length=dw.MAX_OBJECTS)


class ObjectsOrder(_SheetOp):
    """El orden de los objetos de abajo hacia arriba (Traer al frente, Enviar al fondo…): todos los identificadores."""

    type: Literal["objects_order"]
    ids: list[str] = Field(max_length=dw.MAX_OBJECTS)


class SlicerSelect(_SheetOp):
    """Elegir en una segmentación de datos (`id`, en la hoja `sheet`): los elementos que se ven (`keys`, las claves de
    su lista de botones; None = «Borrar filtro»: todos). Se guarda como el filtro de su campo en la tabla dinámica (que
    se vuelve a calcular) o como el criterio de su columna en el filtro de la tabla. Si la tabla dinámica crece encima
    de otros datos, se pide confirmación primero (`overwrite`), como al cambiar sus campos."""

    type: Literal["slicer_select"]
    id: str = Field(pattern=dw.ID)
    keys: list[Annotated[str, Field(max_length=filtering.MAX_ITEM_CHARS)]] | None = Field(
        default=None, max_length=filtering.MAX_ITEMS
    )
    overwrite: bool = False


class WatchesSet(_SheetOp):
    """Ventana Inspección: las celdas de la hoja que se vigilan (agregar o eliminar inspecciones). La inversa es la
    lista anterior."""

    type: Literal["watches"]
    cells: list[list[int]] = Field(max_length=wt.MAX_WATCHES)


class ViewCells(BaseModel):
    """Lo que sabe la página de una hoja al guardar una vista: la celda activa, lo elegido y la primera celda que se
    ve."""

    model_config = ConfigDict(extra="forbid")
    sheet: uuid.UUID
    active: list[int] = Field(min_length=2, max_length=2)
    sel: list[int] = Field(min_length=4, max_length=4)
    top: list[int] = Field(min_length=2, max_length=2)


class ViewAdd(BaseModel):
    """Vista → Vistas personalizadas → Agregar: guarda cómo se ve el libro con un nombre (si ya hay una con ese
    nombre, la reemplaza). Lo de la página (hoja activa, zoom, lo que se muestra y la selección de cada hoja) llega
    aquí; lo de cada hoja (inmovilizar, filas y columnas ocultas, filtro, impresión) lo toma el servidor."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["view_add"]
    name: str = Field(min_length=1, max_length=vw.NAME_MAX)
    sheet: uuid.UUID
    zoom: float = Field(default=1, ge=0.1, le=4)
    gridlines: bool = True
    headings: bool = True
    formulas: bool = False
    print: bool = True
    hidden: bool = True
    cells: list[ViewCells] = Field(default_factory=list, max_length=500)


class ViewName(BaseModel):
    """Mostrar (`view_show`) o eliminar (`view_delete`) una vista por su nombre."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["view_show", "view_delete"]
    name: str = Field(min_length=1, max_length=vw.NAME_MAX)


class ViewsRestore(BaseModel):
    """Las vistas tal como estaban: la inversa de agregar o eliminar una."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["views_restore"]
    views: list[dict[str, Any]] = Field(max_length=vw.MAX_VIEWS)


class PivotPut(BaseModel):
    """Insertar → Tabla dinámica, y cada cambio de sus campos, su diseño o su lugar (también «Mover tabla dinámica»):
    la tabla dinámica (nueva, o la que tiene ese identificador) se calcula con los datos de su origen y se escribe en
    la hoja. Si en el destino hay datos, se pide confirmación primero (`overwrite`), como Excel. Con `sheet` «new», va
    en la hoja que agregó un `sheet_add` anterior del mismo lote («Nueva hoja de cálculo»: se deshacen juntas)."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["pivot_put"]
    sheet: uuid.UUID | Literal["new"]
    pivot: dict[str, Any]
    overwrite: bool = False


class PivotRefresh(BaseModel):
    """Actualizar: las tablas dinámicas de una hoja (todas o las de `ids`) o, sin hoja, todas las del libro
    («Actualizar todo»). Se vuelven a calcular con lo que tiene ahora su origen."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["pivot_refresh"]
    sheet: uuid.UUID | None = None
    ids: list[str] | None = Field(default=None, min_length=1, max_length=pv.MAX_PIVOTS)
    overwrite: bool = False


class PivotDelete(_SheetOp):
    """Eliminar tabla dinámica: se borran sus celdas (también su formato) y deja de existir."""

    type: Literal["pivot_delete"]
    ids: list[str] = Field(min_length=1, max_length=pv.MAX_PIVOTS)


class PivotsRestore(_SheetOp):
    """Inversa: las tablas dinámicas de la hoja como estaban (sus celdas se devuelven aparte)."""

    type: Literal["pivots_restore"]
    pivots: list[dict[str, Any]] = Field(max_length=pv.MAX_PIVOTS)


class SheetMetaSet(_SheetOp):
    type: Literal["sheet_meta"]
    meta: SheetMeta


class PageSetupOp(_SheetOp):
    """Configuración de página completa de la hoja (Diseño de página). La inversa es la anterior."""

    type: Literal["page_setup"]
    setup: page.PageSetup


class SheetAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["sheet_add"]
    name: str | None = Field(default=None, max_length=100)
    position: int | None = Field(default=None, ge=0)


class SheetSimple(_SheetOp):
    type: Literal["sheet_delete", "sheet_restore"]


class SheetRename(_SheetOp):
    type: Literal["sheet_rename"]
    name: str = Field(min_length=1, max_length=100)


class SheetUpdate(_SheetOp):
    type: Literal["sheet_update"]
    color: str | None = Field(default=None, pattern=COLOR_PATTERN)
    hidden: bool | None = None


class SheetMove(_SheetOp):
    type: Literal["sheet_move"]
    position: int = Field(ge=0)


class SheetDuplicate(_SheetOp):
    type: Literal["sheet_duplicate"]
    name: str | None = Field(default=None, max_length=100)


class CopyRange(_SheetOp):
    """Copia (o mueve, con `cut`) un rango del libro a la selección `dst` de la hoja `sheet`.

    Es lo que usan pegar, el pincel de formato y rellenar. Como en Excel, si la selección es un múltiplo exacto del
    origen el patrón se repite; con `fill` cubre toda la selección (pincel y rellenar). Las celdas combinadas del
    origen se combinan también en el destino. Las referencias relativas de las fórmulas se ajustan a su nueva
    posición; al cortar, la fórmula sigue apuntando a las mismas celdas y las fórmulas que leían el bloque lo siguen.
    """

    type: Literal["copy"]
    src_sheet: uuid.UUID
    src: list[int]
    dst: list[int]
    what: Literal["all", "values", "formats"] = "all"
    transpose: bool = False
    cut: bool = False
    fill: bool = False


class NameDef(BaseModel):
    """Un nombre definido: `scope` es la hoja donde vale (None = todo el libro)."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    scope: uuid.UUID | None = None
    formula: str = Field(min_length=1, max_length=8192)
    comment: str | None = Field(default=None, max_length=255)


class NamePut(NameDef):
    """Crear o cambiar un nombre. `old_name`/`old_scope` para renombrarlo o cambiar su alcance; `home` es la hoja con
    la que se completan las referencias de la definición escritas sin hoja (como hace Excel)."""

    type: Literal["name_put"]
    old_name: str | None = Field(default=None, max_length=255)
    old_scope: uuid.UUID | None = None
    home: uuid.UUID | None = None
    update_formulas: bool = True  # al renombrar, cambiarlo también en las fórmulas que lo usan (como Excel)


class NameDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["name_delete"]
    name: str = Field(min_length=1, max_length=255)
    scope: uuid.UUID | None = None


class NamesRestore(BaseModel):
    """Lista completa de nombres (para deshacer un cambio que los reescribió)."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["names_restore"]
    names: list[NameDef] = Field(max_length=MAX_NAMES)


class CellAt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    r: int = Field(ge=0, lt=MAX_ROWS)
    c: int = Field(ge=0, lt=MAX_COLS)


class ReplaceText(BaseModel):
    """Reemplazar (Inicio → Buscar y seleccionar). Como en Excel, cambia solo lo escrito en las celdas (textos y
    fórmulas), con los comodines `?`, `*` y `~` (ver search.py). Sin `cells`, cambia todas las coincidencias de la
    hoja (o de la selección `range`), o de todas las hojas visibles si no se indica `sheet` («Reemplazar todos»);
    con `cells`, solo esas celdas («Reemplazar» la coincidencia actual)."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["replace"]
    query: str = Field(min_length=1, max_length=search.MAX_QUERY)
    replacement: str = Field(default="", max_length=search.MAX_QUERY)
    sheet: uuid.UUID | None = None
    range: list[int] | None = None
    cells: list[CellAt] | None = Field(default=None, min_length=1, max_length=1000)
    match_case: bool = False
    whole_cell: bool = False


class SortKeyIn(BaseModel):
    """Un nivel de «Ordenar»: la columna (o fila, al ordenar de izquierda a derecha), qué se compara y en qué
    sentido. Con `fill`/`color`, las celdas de ese color de relleno o de fuente (`color` None = sin color) van arriba
    (o abajo, con `descending`); `order` es una lista personalizada (meses, días o una propia)."""

    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0, lt=MAX_ROWS)
    by: Literal["values", "fill", "color"] = "values"
    descending: bool = False
    color: str | None = Field(default=None, pattern=COLOR_PATTERN)
    order: list[Annotated[str, Field(min_length=1, max_length=255)]] | None = Field(
        default=None, min_length=1, max_length=sorting.MAX_LIST
    )


class SortRange(_SheetOp):
    """Ordenar (Datos → Ordenar, Inicio → Ordenar y filtrar), como Excel: las filas del rango (o sus columnas, con
    `orientation` "cols") cambian de lugar completas, con su formato; las fórmulas se ajustan como al copiar. Con
    `header`, la primera fila no se mueve. Las filas (o columnas) ocultas se quedan en su lugar."""

    type: Literal["sort"]
    range: list[int]
    keys: list[SortKeyIn] = Field(min_length=1, max_length=sorting.MAX_LEVELS)
    header: bool = False
    orientation: Literal["rows", "cols"] = "rows"
    case_sensitive: bool = False


class RemoveDuplicates(_SheetOp):
    """Datos → Quitar duplicados, como Excel: de las filas que se ven igual en `columns` (columnas de la hoja, sin
    distinguir mayúsculas) queda la primera; las demás se quitan y las de abajo del rango suben. Lo que está fuera del
    rango no cambia."""

    type: Literal["remove_duplicates"]
    range: list[int]
    columns: list[Annotated[int, Field(ge=0, lt=MAX_COLS)]] = Field(min_length=1, max_length=MAX_COLS)
    header: bool = False


class TextToColumns(_SheetOp):
    """Datos → Texto en columnas: parte el texto de una columna por separadores o en posiciones fijas y lo escribe
    desde `dest` (o en su lugar). Sin `replace`, no escribe encima de celdas con datos."""

    type: Literal["text_to_columns"]
    range: list[int]
    mode: Literal["delimited", "fixed"] = "delimited"
    delimiters: str = Field(default="\t", max_length=8)
    consecutive: bool = False
    qualifier: Literal['"', "'", ""] = '"'
    widths: list[Annotated[int, Field(gt=0, le=values.MAX_INPUT)]] = Field(
        default_factory=list, max_length=textcols.MAX_PIECES
    )
    formats: list[Literal["general", "text", "skip"]] = Field(default_factory=list, max_length=textcols.MAX_PIECES)
    dest: CellRef | None = None
    replace: bool = False


class CleanText(_SheetOp):
    """Recortar espacios y Limpieza automática: arregla los textos de los rangos (nunca fórmulas ni números)."""

    type: Literal["clean_text"]
    ranges: list[list[int]] = Field(min_length=1, max_length=64)
    fixes: list[cleanup.Fix] = Field(min_length=1, max_length=len(cleanup.FIXES))


class ConsolidateSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: uuid.UUID
    range: list[int]


class Consolidate(_SheetOp):
    """Datos → Consolidar: junta varios rangos (de cualquier hoja del libro) en `at` con una función, por posición o
    por los rótulos de la fila superior (`top`) y de la columna izquierda (`left`)."""

    type: Literal["consolidate"]
    at: CellRef
    function: Literal[
        "sum", "count", "average", "max", "min", "product", "count_numbers", "stdev", "stdevp", "var", "varp"
    ] = "sum"
    sources: list[ConsolidateSource] = Field(min_length=1, max_length=consolidate.MAX_SOURCES)
    top: bool = False
    left: bool = False
    replace: bool = False


class ExactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    r: int = Field(ge=0, lt=MAX_ROWS)
    c: int = Field(ge=0, lt=MAX_COLS)
    input: str = Field(min_length=1, max_length=values.MAX_INPUT)


class Permute(_SheetOp):
    """Cambia de lugar filas (o columnas) completas dentro de `range`: la línea `src[i]` pasa a `dst[i]`, con sus
    fórmulas ajustadas como al copiar. Es la inversa de «Ordenar» (y de sí misma): ocupa poco aunque se hayan
    ordenado miles de filas. `exact`: fórmulas que vuelven tal como estaban (las que al moverse habían perdido una
    referencia y mostraban #REF!)."""

    type: Literal["permute"]
    range: list[int]
    orientation: Literal["rows", "cols"] = "rows"
    src: list[int] = Field(min_length=1, max_length=sorting.MAX_LINES)
    dst: list[int] = Field(min_length=1, max_length=sorting.MAX_LINES)
    exact: list[ExactInput] = Field(default_factory=list, max_length=MAX_SHEET_CELLS)


class FilterSet(_SheetOp):
    """Datos → Filtrar: pone el filtro en un rango (su primera fila son los títulos, con su botón) o lo quita (`range`
    None, y vuelven a verse las filas que ocultaba). Con una sola celda, el rango es el bloque de datos que la rodea;
    con solo la fila de títulos, llega hasta el final de los datos (como Excel)."""

    type: Literal["filter"]
    range: list[int] | None = None


class FilterColumn(_SheetOp):
    """El criterio de una columna del filtro (None = «Borrar filtro de…»). Vuelve a ver qué filas se ocultan. Con
    `table` (su id), el de una columna del filtro de esa tabla (los botones de sus encabezados)."""

    type: Literal["filter_column"]
    col: int = Field(ge=0, lt=MAX_COLS)
    criteria: filtering.Criteria | None = None
    table: str | None = Field(default=None, min_length=1, max_length=32)


class FilterApply(_SheetOp):
    """«Volver a aplicar» el filtro (con los datos de ahora y los nuevos de justo debajo) o «Borrar» (`clear`: quita
    todos los criterios; el filtro y sus botones se quedan). Con `table`, el filtro de esa tabla (no crece: su rango
    es el de la tabla)."""

    type: Literal["filter_apply"]
    clear: bool = False
    table: str | None = Field(default=None, min_length=1, max_length=32)


class FilterRestore(_SheetOp):
    """El filtro de la hoja tal como estaba (None = sin filtro): la inversa de los cambios de filtro."""

    type: Literal["filter_restore"]
    state: filtering.FilterState | None = None


class AdvancedFilter(_SheetOp):
    """Datos → Avanzadas (como Excel): la lista `range` (su primera fila son los títulos; una sola celda = el bloque de
    datos que la rodea) filtrada con el rango de criterios `criteria` (en `criteria_sheet`, o en esta hoja; sin él
    solo cuenta «Solo registros únicos»).

    - `filter`: oculta en el lugar las filas que no cumplen; queda como el filtro de la hoja (sin botones) y «Volver
      a aplicar» lo recalcula con los criterios de ese momento.
    - `copy`: copia las filas que cumplen a `copy_to`, en esta hoja (valores y formato; la lista puede estar en
      `list_sheet`, como en Excel, que copia a la hoja activa). Si la primera fila de `copy_to` tiene títulos, solo se
      copian esas columnas, en ese orden; si está vacía, todas, con sus títulos. Si `copy_to` es de varias filas, el
      resultado tiene que caber en ellas. Si copiar reemplazaría celdas con datos, hace falta `overwrite`."""

    type: Literal["advanced_filter"]
    range: list[int] = Field(min_length=4, max_length=4)
    criteria: list[int] | None = Field(default=None, min_length=4, max_length=4)
    criteria_sheet: uuid.UUID | None = None
    action: Literal["filter", "copy"] = "filter"
    list_sheet: uuid.UUID | None = None
    copy_to: list[int] | None = Field(default=None, min_length=4, max_length=4)
    unique: bool = False
    overwrite: bool = False

    @model_validator(mode="after")
    def _action(self) -> Self:
        if self.action == "copy" and self.copy_to is None:
            raise ValueError("falta el destino de la copia")
        if self.action == "filter" and (self.copy_to is not None or self.list_sheet is not None):
            raise ValueError("filtrar en el lugar no lleva destino")
        return self


class ValidationSet(_SheetOp):
    """Datos → Validación de datos: pone la regla en las celdas de `ranges` (las que tenían otra la pierden, como en
    Excel) o se la quita (`rule` None: «Borrar todos»). Las fórmulas de la regla están escritas desde la celda `at`
    (la celda activa, como en el cuadro de Excel); sin `at`, desde la primera celda del primer rango."""

    type: Literal["validation"]
    ranges: list[list[int]] = Field(min_length=1, max_length=100)
    at: list[int] | None = Field(default=None, min_length=2, max_length=2)
    rule: validation.RuleSpec | None = None


class ValidationRestore(_SheetOp):
    """Las reglas de validación de la hoja tal como estaban: la inversa de los cambios de validación."""

    type: Literal["validation_restore"]
    rules: list[validation.Rule] = Field(max_length=validation.MAX_RULES)


class CondFormatAdd(_SheetOp):
    """Inicio → Formato condicional → una regla nueva (o una de las rápidas: resaltar, superiores, barras…) en las
    celdas de `ranges`, con la prioridad más alta, como en Excel. Sus fórmulas están escritas desde la celda `at` (la
    celda activa); sin `at`, desde la primera celda del primer rango."""

    type: Literal["cf_add"]
    ranges: list[list[int]] = Field(min_length=1, max_length=100)
    at: list[int] | None = Field(default=None, min_length=2, max_length=2)
    rule: condformat.RuleSpec


class CondFormatEdit(_SheetOp):
    """Administrar reglas: cambia lo que hace la regla `id` (`rule`, con sus fórmulas escritas desde `at`) o sus
    celdas («Se aplica a»: `ranges`)."""

    type: Literal["cf_edit"]
    id: str = Field(min_length=1, max_length=32)
    ranges: list[list[int]] | None = Field(default=None, min_length=1, max_length=100)
    at: list[int] | None = Field(default=None, min_length=2, max_length=2)
    rule: condformat.RuleSpec | None = None


class CondFormatDelete(_SheetOp):
    type: Literal["cf_delete"]
    ids: list[str] = Field(min_length=1, max_length=condformat.MAX_RULES)


class CondFormatMove(_SheetOp):
    """Sube o baja la prioridad de una regla (`position`: su lugar en la lista; 0 es la de más prioridad)."""

    type: Literal["cf_move"]
    id: str = Field(min_length=1, max_length=32)
    position: int = Field(ge=0, le=condformat.MAX_RULES)


class CondFormatClear(_SheetOp):
    """Borrar reglas de las celdas seleccionadas (`ranges`) o de toda la hoja (sin `ranges`)."""

    type: Literal["cf_clear"]
    ranges: list[list[int]] | None = Field(default=None, min_length=1, max_length=100)


class CondFormatRestore(_SheetOp):
    """Las reglas de formato condicional de la hoja tal como estaban: la inversa de sus cambios."""

    type: Literal["cf_restore"]
    rules: list[condformat.Rule] = Field(max_length=condformat.MAX_RULES)


class TableAdd(_SheetOp):
    """Insertar → Tabla (o Inicio → Dar formato como tabla): el rango se vuelve una tabla. Con `header`, su primera
    fila son los encabezados; sin él, se inserta una fila para ellos («Columna1», «Columna2»…), como en Excel. Sin
    `name`, se llama «Tabla1», «Tabla2»…"""

    type: Literal["table_add"]
    range: list[int]
    header: bool = True
    name: str | None = Field(default=None, max_length=tbl.MAX_NAME)
    style: str | None = tbl.DEFAULT_STYLE

    @field_validator("style")
    @classmethod
    def _style(cls, v: str | None) -> str | None:
        if v is not None and v not in tbl.STYLES:
            raise ValueError("estilo de tabla desconocido")
        return v


class TableUpdate(_SheetOp):
    """Diseño de tabla: nombre, estilo (None = «Ninguno»), opciones de estilo, fila de encabezados, fila de totales y
    «Cambiar tamaño de la tabla» (`range`: los encabezados se quedan en su fila, como en Excel)."""

    type: Literal["table_update"]
    id: str = Field(min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=tbl.MAX_NAME)
    range: list[int] | None = None
    style: str | None = None
    header: bool | None = None
    totals: bool | None = None
    banded_rows: bool | None = None
    banded_cols: bool | None = None
    first_col: bool | None = None
    last_col: bool | None = None
    filter_button: bool | None = None

    @field_validator("style")
    @classmethod
    def _style(cls, v: str | None) -> str | None:
        if v is not None and v not in tbl.STYLES:
            raise ValueError("estilo de tabla desconocido")
        return v


class TableDelete(_SheetOp):
    """Diseño de tabla → Convertir en rango: la tabla deja de serlo; sus celdas se quedan como están."""

    type: Literal["table_delete"]
    id: str = Field(min_length=1, max_length=32)


class TableRestore(_SheetOp):
    """Las tablas de la hoja tal como estaban: la inversa de los cambios de tablas."""

    type: Literal["table_restore"]
    tables: list[tbl.Table] = Field(max_length=tbl.MAX_TABLES)


class TableFilterRestore(_SheetOp):
    """El filtro de una tabla tal como estaba: la inversa de los cambios de su filtro (no mueve celdas ni cambia la
    tabla, así que cuenta como un cambio de filtro, no de estructura)."""

    type: Literal["table_filter_restore"]
    id: str = Field(min_length=1, max_length=32)
    autofilter: tbl.TableFilter


class RecalcOp(BaseModel):
    """Recalcular: todo el libro («Calcular ahora») o solo las funciones volátiles (al abrir el libro)."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["recalc"]
    scope: Literal["all", "volatile"] = "all"


DATA_OPS = {"remove_duplicates", "text_to_columns", "clean_text", "consolidate"}  # herramientas de datos
PIVOT_OBJECTS = ("chart", "slicer")  # los objetos que pueden ser de una tabla dinámica (su campo `pivot`)

Op = Annotated[
    SetCells
    | ObjectsPut
    | ObjectsDelete
    | ObjectsOrder
    | SlicerSelect
    | RestoreCells
    | Clear
    | EnterAll
    | StyleRanges
    | CellStyleApply
    | LinkSet
    | Dims
    | RowsMany
    | ShiftCells
    | Resize
    | Visibility
    | MergeOp
    | Freeze
    | GridSize
    | SheetMetaSet
    | SheetAdd
    | SheetSimple
    | SheetRename
    | SheetUpdate
    | SheetMove
    | SheetDuplicate
    | CopyRange
    | NamePut
    | NameDelete
    | NamesRestore
    | PageSetupOp
    | ReplaceText
    | SortRange
    | RemoveDuplicates
    | TextToColumns
    | CleanText
    | Consolidate
    | Permute
    | FilterSet
    | FilterColumn
    | FilterApply
    | FilterRestore
    | AdvancedFilter
    | ValidationSet
    | ValidationRestore
    | CondFormatAdd
    | CondFormatEdit
    | CondFormatDelete
    | CondFormatMove
    | CondFormatClear
    | CondFormatRestore
    | TableAdd
    | TableUpdate
    | TableDelete
    | TableRestore
    | TableFilterRestore
    | OutlineRange
    | OutlineToggle
    | OutlineShow
    | OutlineClear
    | OutlineSettings
    | SubtotalsOp
    | SubtotalsRemove
    | WatchesSet
    | PivotPut
    | PivotRefresh
    | PivotDelete
    | PivotsRestore
    | ViewAdd
    | ViewName
    | ViewsRestore
    | RecalcOp,
    Field(discriminator="type"),
]


class OpsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_revision: int | None = Field(default=None, ge=0)
    kind: Literal["edit", "undo", "redo"] = "edit"
    ops: list[Op] = Field(min_length=1, max_length=MAX_OPS)


# --------------------------------------------------------------------------- utilidades


def _intervals_add(items: list[list[int]], start: int, end: int) -> list[list[int]]:
    merged: list[list[int]] = []
    for s, e in sorted([*items, [start, end]]):
        if merged and s <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def _intervals_remove(items: list[list[int]], start: int, end: int) -> list[list[int]]:
    out: list[list[int]] = []
    for s, e in items:
        if e < start or s > end:
            out.append([s, e])
            continue
        if s < start:
            out.append([s, start - 1])
        if e > end:
            out.append([end + 1, e])
    return out


def _shift_index(i: int, at: int, count: int, insert: bool) -> int | None:
    """Nuevo índice tras insertar/eliminar `count` filas o columnas en `at` (None si se eliminó)."""
    if insert:
        return i + count if i >= at else i
    if i < at:
        return i
    return None if i < at + count else i - count


def _cross_in_band(rect: list[int], axis: str, band: rw.Band) -> bool:
    """Si el rango cabe entero en las columnas (al mover filas) o filas (al mover columnas) que se desplazan."""
    x0, x1 = (rect[1], rect[3]) if axis == "row" else (rect[0], rect[2])
    return band is None or (band[0] <= x0 and x1 <= band[1])


def _cross_outside_band(rect: list[int], axis: str, band: tuple[int, int]) -> bool:
    x0, x1 = (rect[1], rect[3]) if axis == "row" else (rect[0], rect[2])
    return x1 < band[0] or x0 > band[1]


def _shift_page_setup(
    raw: dict[str, Any] | None, axis: str, at: int, count: int, insert: bool, band: rw.Band = None
) -> dict[str, Any]:
    """Insertar o eliminar filas o columnas mueve el área de impresión, los títulos y los saltos, como en Excel. Al
    insertar o eliminar celdas (`band`) solo puede moverse el área de impresión: como una referencia, si cabe entera
    en las celdas que se desplazan."""
    if not raw:
        return {}
    setup = page.load(raw)
    if setup.print_area and _cross_in_band(setup.print_area, axis, band):
        a = setup.print_area
        span = (
            _shift_span(a[0], a[2], at, count, insert) if axis == "row" else _shift_span(a[1], a[3], at, count, insert)
        )
        setup.print_area = (
            None
            if span is None
            else ([span[0], a[1], span[1], a[3]] if axis == "row" else [a[0], span[0], a[2], span[1]])
        )
    if band is not None:  # los títulos y los saltos son de filas o columnas enteras: no cambian
        return page.dump(setup)
    titles = "title_rows" if axis == "row" else "title_cols"
    current = getattr(setup, titles)
    if current:
        span = _shift_span(current[0], current[1], at, count, insert)
        setattr(setup, titles, list(span) if span else None)
    breaks = "row_breaks" if axis == "row" else "col_breaks"
    moved = [_shift_index(b, at, count, insert) for b in getattr(setup, breaks)]
    setattr(setup, breaks, sorted({b for b in moved if b is not None and b > 0}))
    return page.dump(setup)


def _shift_filter(
    raw: dict[str, Any] | None, axis: str, at: int, count: int, insert: bool
) -> tuple[dict[str, Any], bool]:
    """Insertar o eliminar filas o columnas mueve el filtro (y crece si se inserta dentro). Sin su fila de títulos o
    sin columnas, la hoja se queda sin filtro. Devuelve el filtro y si perdió el criterio de alguna columna (entonces
    hay que volver a ver qué filas oculta)."""
    state = filtering.load(raw)
    if state is None:
        return {}, False
    r0, c0, r1, c1 = state.range
    if axis == "row":
        span = _shift_span(r0, r1, at, count, insert)
        if _shift_index(r0, at, count, insert) is None or span is None:
            return {}, False
        state.range = [span[0], c0, span[1], c1]
        state.hidden = [list(x) for x in (_shift_span(a, b, at, count, insert) for a, b in state.hidden) if x]
        return filtering.dump(state), False
    span = _shift_span(c0, c1, at, count, insert)
    if span is None:
        return {}, False
    columns = {}
    for k, criteria in state.columns.items():
        n = _shift_index(int(k), at, count, insert)
        if n is not None:
            columns[str(n)] = criteria
    lost = len(columns) < len(state.columns)
    state.range, state.columns = [r0, span[0], r1, span[1]], columns
    return filtering.dump(state), lost


def _shift_criteria(
    raw: dict[str, Any] | None, axis: str, at: int, count: int, insert: bool, band: rw.Band
) -> dict[str, Any]:
    """El filtro avanzado después de insertar o eliminar filas o columnas en la hoja de su rango de criterios: el rango
    se mueve con sus celdas; si se eliminan sus títulos o todas sus columnas, se pierde (las filas siguen ocultas).
    Al mover solo unas celdas, los criterios se mueven si caben enteros en ellas."""
    state = filtering.load(raw)
    spec = state.advanced if state is not None else None
    if state is None or spec is None or spec.criteria is None or spec.lost:
        return dict(raw or {})
    r0, c0, r1, c1 = spec.criteria
    if band is not None and not _cross_in_band(spec.criteria, axis, band):
        return dict(raw or {})
    if axis == "row":
        span = _shift_span(r0, r1, at, count, insert)
        moved = None if span is None or _shift_index(r0, at, count, insert) is None else [span[0], c0, span[1], c1]
    else:
        span = _shift_span(c0, c1, at, count, insert)
        moved = None if span is None else [r0, span[0], r1, span[1]]
    if moved is None:
        spec.criteria, spec.lost = None, True
    elif moved[2] < MAX_ROWS and moved[3] < MAX_COLS:
        spec.criteria = moved
    return filtering.dump(state)


def _box(rect: Rect) -> tuple[int, int, int, int]:
    return (rect.r0, rect.c0, rect.r1, rect.c1)


def check_sheet_name(name: str) -> str:
    clean = " ".join(name.split())
    if not clean or clean.startswith("'") or clean.endswith("'") or _FORBIDDEN_NAME & set(clean):
        raise _limit("sheet.invalid_name", "El nombre de la hoja no puede estar vacío ni llevar [ ] : * ? / \\.")
    return clean[:100]


def check_name(name: str) -> str:
    """Reglas de Excel: empieza con letra o guion bajo, sin espacios, y no puede parecer una referencia ni un lógico."""
    clean = name.strip()
    if not _NAME.match(clean) or _CELL_LIKE.match(clean) or _R1C1_LIKE.match(clean) or clean.upper() in fx.BOOL_WORDS:
        raise _limit(
            "name.invalid",
            "El nombre debe empezar con una letra o _, sin espacios, y no puede parecer una celda (como A1).",
        )
    return clean


def qualify(formula: str, decimal: str, home: str) -> str:
    """Definición de un nombre: con «=», con la hoja en cada referencia (las que no la llevan son de `home`) y con
    referencias fijas ($A$1): en REQUIEM un nombre siempre apunta a las mismas celdas, se use donde se use."""
    raw = formula.strip()
    raw = raw if raw.startswith("=") else "=" + raw
    parts = ["="]
    for t in fx.tokenize(raw[1:], decimal):
        if t.kind == "ref" and t.ref is not None:
            fixed = replace(t.ref, sheet=t.ref.sheet or home, ar0=True, ac0=True, ar1=True, ac1=True)
            parts.append(fx.ref_text(fixed))
        else:
            parts.append(t.text)
    out = fx.normalize("".join(parts), decimal)
    try:
        parse_formula_strict(out, decimal)
    except ParseError as e:
        raise _limit("name.invalid_formula", "La definición del nombre no es una fórmula válida.") from e
    return out


def _readable(formula: str, decimal: str) -> bool:
    """Si la fórmula se puede leer (si no, la celda muestra #ERROR!)."""
    try:
        parse_formula_strict(formula, decimal)
    except ParseError:
        return False
    return True


def _name_key(item: dict[str, Any]) -> tuple[str | None, str]:
    return (item.get("scope"), str(item.get("name", "")).upper())


def _dump(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False, separators=(",", ":"))


# --------------------------------------------------------------------------- aplicador


class Applier:
    """Aplica operaciones a un libro bloqueado y acumula la inversa y los cambios para la respuesta."""

    def __init__(self, db: Session, workbook: Workbook) -> None:
        self.db = db
        self.wb = workbook
        self.settings = workbook.settings or {}
        rows = db.execute(select(WorkbookSheet).where(WorkbookSheet.workbook_id == workbook.id)).scalars().all()
        self.sheets: dict[uuid.UUID, WorkbookSheet] = {s.id: s for s in rows}
        self.inverse: list[dict[str, Any]] = []
        self.changed: dict[tuple[uuid.UUID, int, int], dict[str, Any]] = {}
        self.refetch: set[uuid.UUID] = set()
        self.grown: set[uuid.UUID] = set()
        self.touched = 0
        self.new_sheet: uuid.UUID | None = None
        self.info: dict[str, Any] = {}  # datos extra para la respuesta (p. ej. cuántos textos se reemplazaron)
        self.checks: dict[tuple[uuid.UUID, int, int], str] = {}  # celdas escritas que pasan por la validación
        self.recalc = Recalc(self)
        self._tables_at_start = self._table_shapes()
        self._pivot_free = False  # escribir en las celdas de una tabla dinámica (al calcularla o al deshacer)

    # ---- acceso

    def live(self) -> list[WorkbookSheet]:
        return sorted((s for s in self.sheets.values() if s.deleted_at is None), key=lambda s: s.position)

    def sheet(self, sheet_id: uuid.UUID, allow_deleted: bool = False) -> WorkbookSheet:
        s = self.sheets.get(sheet_id)
        if s is None or (s.deleted_at is not None and not allow_deleted):
            raise ApiError(404, "sheet.not_found", "La hoja no existe.")
        return s

    def _budget(self, n: int, limit: int | None = None) -> None:
        # El límite se lee al llamar (no al definir la función), para que siga el valor del módulo.
        limit = MAX_BATCH_CELLS if limit is None else limit
        self.touched += n
        if self.touched > limit:
            raise _limit("sheet.batch_too_large", "Demasiadas celdas en un solo cambio.", limit=limit)

    def _cells_at(self, sheet: WorkbookSheet, coords: list[tuple[int, int]]) -> dict[tuple[int, int], Any]:
        if not coords:
            return {}
        rows = self.db.execute(
            text(
                "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s AND (row, col) IN "
                "(SELECT * FROM unnest(CAST(:rows AS int[]), CAST(:cols AS int[])))"
            ),
            {"s": sheet.id, "rows": [r for r, _ in coords], "cols": [c for _, c in coords]},
        ).all()
        return {(x.row, x.col): x for x in rows}

    def _cells_in(self, sheet: WorkbookSheet, rect: Rect, limit: int = MAX_CAPTURE) -> list[Any]:
        rows = self.db.execute(
            text(
                "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
                "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 LIMIT :lim"
            ),
            {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1, "lim": limit + 1},
        ).all()
        if len(rows) > limit:
            raise _limit("sheet.range_too_large", "El rango tiene demasiadas celdas con contenido.", limit=limit)
        return list(rows)

    def _state(
        self, r: int, c: int, raw: str | None, style: dict[str, Any] | None, auto: bool = True
    ) -> dict[str, Any]:
        raw = raw if raw not in ("",) else None
        parsed = values.parse_input(raw, decimal=self.settings.get("decimal", "."), dmy=self.settings.get("dmy", True))
        if auto and parsed.numfmt and not (style and "nf" in style):
            style = {**(style or {}), "nf": parsed.numfmt}
        return {"r": r, "c": c, "input": raw, "value": parsed.value, "style": style or None}

    def _write(self, sheet: WorkbookSheet, states: list[dict[str, Any]], values_changed: bool = True) -> None:
        """Escribe celdas. `values_changed=False` = solo formato (no hace falta recalcular nada)."""
        if values_changed and sheet.pivots and not self._pivot_free:
            self._guard_pivots(sheet, states)
        if values_changed:
            self.recalc.inputs_changed.update((sheet.id, s["r"], s["c"]) for s in states)
        keep = [s for s in states if s["input"] is not None or s["style"]]
        drop = [s for s in states if not (s["input"] is not None or s["style"])]
        if keep:
            self.db.execute(
                text(
                    "INSERT INTO sheet_cells (sheet_id, organization_id, row, col, input, value, style) "
                    "SELECT :s, :o, t.r, t.c, t.i, CAST(t.v AS jsonb), CAST(t.st AS jsonb) FROM unnest("
                    "CAST(:rows AS int[]), CAST(:cols AS int[]), CAST(:inputs AS text[]), CAST(:vals AS text[]), "
                    "CAST(:styles AS text[])) AS t(r, c, i, v, st) "
                    "ON CONFLICT (sheet_id, row, col) DO UPDATE SET input = EXCLUDED.input, value = EXCLUDED.value, "
                    "style = EXCLUDED.style"
                ),
                {
                    "s": sheet.id,
                    "o": sheet.organization_id,
                    "rows": [s["r"] for s in keep],
                    "cols": [s["c"] for s in keep],
                    "inputs": [s["input"] for s in keep],
                    "vals": [_dump(s["value"]) for s in keep],
                    "styles": [_dump(s["style"]) for s in keep],
                },
            )
            self.grown.add(sheet.id)
            self._fit_grid(sheet, max(s["r"] for s in keep), max(s["c"] for s in keep))
        if drop:
            self.db.execute(
                text(
                    "DELETE FROM sheet_cells WHERE sheet_id = :s AND (row, col) IN "
                    "(SELECT * FROM unnest(CAST(:rows AS int[]), CAST(:cols AS int[])))"
                ),
                {"s": sheet.id, "rows": [s["r"] for s in drop], "cols": [s["c"] for s in drop]},
            )
        for s in states:
            self.changed[(sheet.id, s["r"], s["c"])] = s

    def write_cells(self, sheet: WorkbookSheet, states: list[dict[str, Any]]) -> None:
        """Escritura en bloque de celdas ya interpretadas (importar un archivo a un libro nuevo, sin inversa)."""
        self._write(sheet, states)

    def _fit_grid(self, sheet: WorkbookSheet, max_row: int, max_col: int) -> None:
        """Como en Google Sheets: escribir o pegar fuera de la cuadrícula la agranda."""
        if max_row >= sheet.row_count:
            sheet.row_count = min(MAX_ROWS, max_row + 1)
        if max_col >= sheet.col_count:
            sheet.col_count = min(MAX_COLS, max_col + 1)

    @staticmethod
    def _prev(r: int, c: int, row: Any) -> dict[str, Any]:
        return {"r": r, "c": c, "input": row.input if row else None, "style": row.style if row else None}

    @staticmethod
    def meta(sheet: WorkbookSheet) -> dict[str, Any]:
        return {
            "row_count": sheet.row_count,
            "col_count": sheet.col_count,
            "frozen_rows": sheet.frozen_rows,
            "frozen_cols": sheet.frozen_cols,
            "col_widths": dict(sheet.col_widths or {}),
            "row_heights": dict(sheet.row_heights or {}),
            "hidden_rows": [list(x) for x in sheet.hidden_rows or []],
            "hidden_cols": [list(x) for x in sheet.hidden_cols or []],
            "merges": [list(x) for x in sheet.merges or []],
            "page_setup": dict(sheet.page_setup or {}),
            "auto_filter": dict(sheet.auto_filter or {}),
            "validations": [{**x, "ranges": [list(r) for r in x.get("ranges", [])]} for x in sheet.validations or []],
            "cond_formats": [{**x, "ranges": [list(r) for r in x.get("ranges", [])]} for x in sheet.cond_formats or []],
            "tables": tbl.dump(tbl.load(sheet.tables)),
            "outline": ol.dump(ol.load(sheet.outline)),
            "watches": wt.dump(wt.load(sheet.watches)),
            "objects": dw.dump(dw.load(sheet.objects)),
            "pivots": pv.dump(pv.load(sheet.pivots)),
        }

    def _meta_inverse(self, sheet: WorkbookSheet) -> dict[str, Any]:
        return {"type": "sheet_meta", "sheet": str(sheet.id), "meta": self.meta(sheet)}

    def _rect(self, sheet: WorkbookSheet, v: list[int]) -> Rect:
        try:
            rect = Rect.from_list(v)
        except ValueError as e:
            raise _limit("sheet.invalid_range", str(e)) from e
        return Rect(rect.r0, rect.c0, min(rect.r1, sheet.row_count - 1), min(rect.c1, sheet.col_count - 1))

    # ---- operaciones

    def apply(self, op: Any) -> None:
        handler = getattr(self, f"_op_{op.type}", None) or getattr(self, f"_op_{op.type.split('_')[0]}_dims")
        before = [dict(x) for x in self.wb.names or []]
        self._pivot_free = op.type == "restore_cells"
        try:
            inverse = handler(op)
        finally:
            self._pivot_free = False
        if op.type not in ("name_put", "name_delete", "names_restore") and (self.wb.names or []) != before:
            # La operación reescribió nombres (filas, columnas u hojas que cambian): deshacer los devuelve igual.
            inverse = [*inverse, {"type": "names_restore", "names": before}]
        self.inverse[0:0] = inverse

    def _op_set_cells(self, op: SetCells) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        self._budget(len(op.cells))
        last: dict[tuple[int, int], CellPatch] = {}
        for p in op.cells:
            last[(p.r, p.c)] = p if (p.r, p.c) not in last else _merge_patch(last[(p.r, p.c)], p)
        old = self._cells_at(sheet, list(last))
        if any(p.input and "[" in p.input for p in last.values()):
            self.recalc.load_tables()
        states, prev = [], []
        for (r, c), p in last.items():
            before = old.get((r, c))
            raw = before.input if before else None
            style = before.style if before else None
            if "input" in p.model_fields_set:
                raw, style = self._typed(p.input or None, style, (sheet, r, c))
            if "style" in p.model_fields_set:
                style = merge_style(style, p.style) if p.style is not None else None
            states.append(self._state(r, c, raw, style))
            prev.append(self._prev(r, c, before))
            if op.check != "none" and "input" in p.model_fields_set:
                self.checks[(sheet.id, r, c)] = op.check
        self._write(sheet, states)
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}]

    def _op_enter_all(self, op: EnterAll) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rects = special.union(self._rect(sheet, v) for v in op.ranges)
        area = sum(x.area for x in rects)
        if self.touched + area > MAX_BATCH_CELLS:
            raise _limit("sheet.batch_too_large", "Demasiadas celdas en un solo cambio.", limit=MAX_BATCH_CELLS)
        skip = filtering.filtered(sheet)
        covered: set[tuple[int, int]] = set()  # las celdas tapadas por una combinación (solo cuenta la esquina)
        for m in (Rect.from_list(v) for v in sheet.merges or []):
            for x in (x for x in rects if x.intersects(m)):
                part = Rect(max(x.r0, m.r0), max(x.c0, m.c0), min(x.r1, m.r1), min(x.c1, m.c1))
                covered.update(rc for rc in part.cells() if rc != (m.r0, m.c0))
        decimal = str(self.settings.get("decimal", "."))
        formula = fx.is_formula(op.input)
        raw = fx.normalize(op.input, decimal) if formula else op.input
        ar, ac = op.at
        cells = [
            CellPatch(r=r, c=c, input=rw.rewrite(raw, decimal, rw.shift(r - ar, c - ac)) if formula else raw)
            for x in rects
            for r, c in x.cells()
            if r not in skip and (r, c) not in covered
        ]
        if not cells:
            return []
        return self._op_set_cells(SetCells(type="set_cells", sheet=op.sheet, cells=cells, check=op.check))

    def _typed(
        self, raw: str | None, style: dict[str, Any] | None, at: tuple[WorkbookSheet, int, int] | None = None
    ) -> tuple[str | None, dict[str, Any] | None]:
        """Lo que se escribe en una celda: las fórmulas se normalizan y algunas dan formato (=HOY() → fecha). Con la
        celda (`at`, y las tablas ya cargadas), las referencias a tablas toman las mayúsculas de la tabla."""
        if raw is not None and fx.is_formula(raw):
            decimal = self.settings.get("decimal", ".")
            raw = fx.normalize(raw, decimal)  # como Excel: =suma(a1) → =SUMA(A1)
            if at is not None and "[" in raw:
                raw = self._canon_tables(raw, *at)
            fmt = auto_format(raw, decimal)
            if fmt and not (style and "nf" in style):
                style = {**(style or {}), "nf": fmt}
        return raw, style

    def _op_replace(self, op: ReplaceText) -> list[dict[str, Any]]:
        if op.sheet is None and (op.range or op.cells):
            raise _limit("sheet.invalid_range", "Para reemplazar en una selección indica la hoja.")
        pattern = search.WildcardPattern(op.query, match_case=op.match_case, whole_cell=op.whole_cell)
        targets = [self.sheet(op.sheet)] if op.sheet else [s for s in self.live() if not s.hidden]
        self.recalc.load_tables()
        decimal = self.settings.get("decimal", ".")
        inverse: list[dict[str, Any]] = []
        for sheet in targets:
            if op.cells:
                found = self._cells_at(sheet, [(x.r, x.c) for x in op.cells]).values()
                rows = [x for x in found if x.input is not None]
            else:
                rect = self._rect(sheet, op.range) if op.range else Rect(0, 0, sheet.row_count - 1, sheet.col_count - 1)
                rows = list(
                    self.db.execute(
                        text(
                            "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
                            "AND input IS NOT NULL AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 "
                            "ORDER BY row, col"
                        ),
                        {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1},
                    ).all()
                )
            states, prev = [], []
            for x in rows:
                prefix, typed = search.searchable_input(x.input)
                new, count = pattern.replace(typed, op.replacement)
                new = prefix + new
                if not count or new == x.input:
                    continue
                if len(new) > values.MAX_INPUT or (
                    # Como Excel, no deja una fórmula que se podía leer convertida en una que ya no se puede.
                    fx.is_formula(x.input) and _readable(x.input, decimal) and not _readable(new, decimal)
                ):
                    self.info["skipped"] = self.info.get("skipped", 0) + 1
                    continue
                raw, style = self._typed(new or None, x.style, (sheet, x.row, x.col))
                states.append(self._state(x.row, x.col, raw, style))
                prev.append(self._prev(x.row, x.col, x))
                self.info["replaced"] = self.info.get("replaced", 0) + count
                self.info["cells"] = self.info.get("cells", 0) + 1
            if states:
                self._budget(len(states))
                self._write(sheet, states)
                inverse.append({"type": "restore_cells", "sheet": str(sheet.id), "cells": prev})
        return inverse

    def _op_sort(self, op: SortRange) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rows = op.orientation == "rows"
        if op.header and not rows:
            raise _limit("sheet.sort_header", "Al ordenar de izquierda a derecha no hay fila de encabezados.")
        rect = self._rect(sheet, op.range)
        if op.header:
            if rect.rows < 2:
                return []
            rect = Rect(rect.r0 + 1, rect.c0, rect.r1, rect.c1)
        lo, hi = (rect.c0, rect.c1) if rows else (rect.r0, rect.r1)
        seen: set[tuple[int, str, str]] = set()
        for k in op.keys:
            if not lo <= k.index <= hi:
                raise _limit("sheet.sort_key", "Ordena por una columna (o fila) del rango.", index=k.index)
            if (k.by == "values" and k.color is not None) or (k.by != "values" and k.order):
                raise _limit("sheet.sort_key", "Ese criterio no aplica a ese tipo de orden.", index=k.index)
            ident = (k.index, k.by, (k.color or "").upper())
            if ident in seen:  # como Excel: la misma columna por el mismo criterio dos veces no tiene sentido
                raise _limit("sheet.sort_duplicate", "Una columna se ordena dos veces por lo mismo.", index=k.index)
            seen.add(ident)
        used = sorting.trim(self.db, sheet, rect)
        if used is None:
            return []
        if any(used.intersects(Rect(*m)) for m in sheet.merges or []):
            raise _limit("sheet.sort_merged", "Para ordenar, quita primero la combinación de celdas del rango.")
        first, last = (used.r0, used.r1) if rows else (used.c0, used.c1)
        if last - first + 1 > sorting.MAX_LINES:
            raise _limit("sheet.range_too_large", "El rango es demasiado grande para ordenar.", limit=sorting.MAX_LINES)
        hidden: set[int] = set()
        for a, b in (sheet.hidden_rows if rows else sheet.hidden_cols) or []:
            hidden.update(range(max(a, first), min(b, last) + 1))
        if rows:  # las filas que ocultan los filtros (el de la hoja y los de las tablas) tampoco
            hidden.update(filtering.filtered(sheet))
        visible = [i for i in range(first, last + 1) if i not in hidden]  # lo oculto no se mueve (como Excel)
        cells = self._cells_in(sheet, used, limit=MAX_SHEET_CELLS)
        lines = {i: sorting.Line(i) for i in visible}
        for x in cells:
            line = lines.get(x.row if rows else x.col)
            if line is not None:
                line.cells[x.col if rows else x.row] = x
        keys = [sorting.Key(k.index, k.by, k.descending, k.color, tuple(k.order) if k.order else None) for k in op.keys]
        spanish = str(self.settings.get("locale", "es-MX")).startswith("es")
        ordered = sorting.order([lines[i] for i in visible], keys, case_sensitive=op.case_sensitive, spanish=spanish)
        pairs = [(line.index, to) for line, to in zip(ordered, visible, strict=True) if line.index != to]
        self.info["moved"] = self.info.get("moved", 0) + len(pairs)
        if not pairs:
            return []
        return self._permute(sheet, used, rows, pairs, {}, cells)

    # ---- herramientas de datos (Fase 5)

    def _shown(self, x: Any) -> str:
        """Lo que se ve en una celda."""
        settings = {"locale": "es-MX", "decimal": ".", **self.settings}
        return display.display(x.value, (x.style or {}).get("nf"), settings)

    def _op_remove_duplicates(self, op: RemoveDuplicates) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rect = self._rect(sheet, op.range)
        if len(set(op.columns)) != len(op.columns) or not all(rect.c0 <= c <= rect.c1 for c in op.columns):
            raise _limit("sheet.dedupe_column", "Elige columnas del rango, sin repetir.")
        self.info.update({"removed": 0, "unique": 0})
        if op.header:
            if rect.rows < 2:
                return []
            rect = Rect(rect.r0 + 1, rect.c0, rect.r1, rect.c1)
        used = sorting.trim(self.db, sheet, rect)
        if used is None:
            return []
        if any(used.intersects(Rect(*m)) for m in sheet.merges or []):
            raise _limit("sheet.dedupe_merged", "Para quitar duplicados, quita primero la combinación de celdas.")
        if used.rows > sorting.MAX_LINES:
            raise _limit("sheet.range_too_large", "El rango es demasiado grande.", limit=sorting.MAX_LINES)
        spans = [*(sheet.hidden_rows or []), *filtering.filtered_spans(sheet)]
        if any(a <= used.r1 and b >= used.r0 for a, b in spans):  # quitar filas que no se ven sería una sorpresa
            raise _limit("sheet.dedupe_hidden", "Hay filas ocultas o filtradas en el rango. Muéstralas primero.")
        cells = self._cells_in(sheet, used, limit=MAX_SHEET_CELLS)
        wanted = {c: i for i, c in enumerate(op.columns)}
        keys = {r: [""] * len(op.columns) for r in range(used.r0, used.r1 + 1)}
        for x in cells:
            if x.col in wanted:
                keys[x.row][wanted[x.col]] = self._shown(x).casefold()
        seen: set[tuple[str, ...]] = set()
        keep: list[int] = []
        drop: list[int] = []
        for r, parts in keys.items():
            key = tuple(parts)
            if key in seen:
                drop.append(r)
                continue
            if any(parts):  # las filas vacías en esas columnas se quedan: no son un dato repetido
                seen.add(key)
            keep.append(r)
        self.info.update({"removed": len(drop), "unique": len(seen)})
        if not drop:
            return []
        pairs = [(a, b) for b, a in enumerate([*keep, *drop], used.r0) if a != b]
        moved = self._permute(sheet, used, True, pairs, {}, cells) if pairs else []
        tail = [used.r0 + len(keep), used.c0, used.r1, used.c1]
        cleared = self._op_clear(Clear(type="clear", sheet=op.sheet, range=tail, what="contents"))
        return [*cleared, *moved]

    def _op_text_to_columns(self, op: TextToColumns) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rect = self._rect(sheet, op.range)
        if rect.c0 != rect.c1:
            raise _limit("sheet.split_one_column", "Texto en columnas parte una sola columna a la vez.")
        if not (op.delimiters if op.mode == "delimited" else op.widths):
            raise _limit("sheet.split_no_delimiter", "Elige al menos un separador.")
        self.info.update({"split_rows": 0, "split_cols": 0})
        used = sorting.trim(self.db, sheet, rect)
        if used is None:
            return []
        top, first = op.dest or (used.r0, used.c0)
        patches: list[CellPatch] = []
        source: set[tuple[int, int]] = set()
        width = rows = 0
        for x in self._cells_in(sheet, used, limit=MAX_SHEET_CELLS):
            if x.value is None:
                continue
            # Un número o una fecha se parten como se ven.
            raw = str(x.value.get("v") or "") if x.value.get("t") == "s" else self._shown(x)
            parts = (
                textcols.split_delimited(raw, op.delimiters, op.consecutive, op.qualifier)
                if op.mode == "delimited"
                else textcols.split_fixed(raw, op.widths)
            )
            pieces: list[str] = []
            for j, piece in enumerate(parts):
                how = op.formats[j] if j < len(op.formats) else "general"
                if how == "skip":
                    continue
                # Un pedazo que empieza con «=» queda como texto: partir datos no debe crear fórmulas.
                as_text = piece and (how == "text" or piece[0] in "='")
                pieces.append("'" + piece if as_text else piece)
            r = top + x.row - used.r0
            if len(pieces) > textcols.MAX_PIECES or first + len(pieces) > MAX_COLS or r >= MAX_ROWS:
                raise _limit("sheet.split_too_wide", "El resultado no cabe en la hoja.", limit=textcols.MAX_PIECES)
            if any(len(p) > values.MAX_INPUT for p in pieces):
                raise _limit("sheet.split_too_wide", "Un texto es demasiado largo.", limit=values.MAX_INPUT)
            source.add((x.row, x.col))
            patches += [CellPatch(r=r, c=first + j, input=p) for j, p in enumerate(pieces)]
            if len(patches) > MAX_BATCH_CELLS:
                raise _limit("sheet.range_too_large", "El rango es demasiado grande.", limit=MAX_BATCH_CELLS)
            width, rows = max(width, len(pieces)), rows + 1
        if not patches:
            return []
        if not op.replace:
            there = self._cells_at(sheet, [(p.r, p.c) for p in patches])
            taken = sum(1 for at, x in there.items() if x.input is not None and at not in source)
            if taken:
                raise _limit("sheet.split_overwrite", "Ya hay datos en las celdas de destino.", cells=taken)
        self.info.update({"split_rows": rows, "split_cols": width})
        return self._op_set_cells(SetCells(type="set_cells", sheet=op.sheet, cells=patches))

    def _op_clean_text(self, op: CleanText) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        decimal, dmy = self.settings.get("decimal", "."), self.settings.get("dmy", True)
        patches: dict[tuple[int, int], CellPatch] = {}
        for v in op.ranges:
            for x in self._cells_in(sheet, self._rect(sheet, v), limit=MAX_SHEET_CELLS):
                new = cleanup.fixed_input(x.input, op.fixes, decimal=decimal, dmy=dmy)
                if new is not None:
                    patches[(x.row, x.col)] = CellPatch(r=x.row, c=x.col, input=new)
        self.info["cleaned"] = len(patches)
        if not patches:
            return []
        return self._op_set_cells(SetCells(type="set_cells", sheet=op.sheet, cells=list(patches.values())))

    def _op_consolidate(self, op: Consolidate) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        blocks: list[consolidate.Block] = []
        read = 0
        areas: list[Rect] = []
        for s in op.sources:
            home = self.sheet(s.sheet)
            used = sorting.trim(self.db, home, self._rect(home, s.range))
            if used is None:
                continue
            if home.id == sheet.id:
                areas.append(used)
            rows = self._cells_in(home, used, limit=MAX_SHEET_CELLS)
            read += len(rows)
            if read > MAX_SHEET_CELLS:
                raise _limit("sheet.range_too_large", "Los orígenes tienen demasiadas celdas.", limit=MAX_SHEET_CELLS)
            block = consolidate.Block(used.rows, used.c1 - used.c0 + 1, {}, {})
            for x in sorted(rows, key=lambda x: (x.row, x.col)):
                if x.value is None:
                    continue
                at = (x.row - used.r0, x.col - used.c0)
                block.values[at] = x.value
                if (op.top and at[0] == 0) or (op.left and at[1] == 0):
                    block.labels[at] = self._shown(x)
            blocks.append(block)
        got = consolidate.consolidate(blocks, op.function, op.top, op.left)
        self.info["consolidated"] = [got.rows, got.cols]
        if not got.cells:
            return []
        r0, c0 = op.at
        if len(got.cells) > MAX_BATCH_CELLS or r0 + got.rows > MAX_ROWS or c0 + got.cols > MAX_COLS:
            raise _limit("sheet.consolidate_too_big", "El resultado no cabe en la hoja.", limit=MAX_BATCH_CELLS)
        out = Rect(r0, c0, r0 + got.rows - 1, c0 + got.cols - 1)
        if any(out.intersects(a) for a in areas):
            raise _limit("sheet.consolidate_overlap", "El resultado quedaría encima de los datos de origen.")
        there = [x for x in self._cells_in(sheet, out, limit=MAX_SHEET_CELLS) if x.input is not None]
        if there and not op.replace:
            raise _limit("sheet.consolidate_overwrite", "Ya hay datos en las celdas de destino.", cells=len(there))
        decimal, dmy = self.settings.get("decimal", "."), self.settings.get("dmy", True)
        patches = {(x.row, x.col): CellPatch(r=x.row, c=x.col, input="") for x in there}
        for (r, c), value in got.cells.items():
            raw = values.value_to_input(value, decimal=decimal, dmy=dmy)
            patches[(r0 + r, c0 + c)] = CellPatch(r=r0 + r, c=c0 + c, input=raw)
        return self._op_set_cells(SetCells(type="set_cells", sheet=op.sheet, cells=list(patches.values())))

    def _op_permute(self, op: Permute) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rows = op.orientation == "rows"
        rect = self._rect(sheet, op.range)
        first, last = (rect.r0, rect.r1) if rows else (rect.c0, rect.c1)
        if (
            len(op.src) != len(op.dst)
            or len(set(op.src)) != len(op.src)
            or set(op.src) != set(op.dst)
            or not all(first <= i <= last for i in op.src)
        ):
            raise _limit("sheet.invalid_permutation", "El cambio de orden no es válido.")
        exact = {(e.r, e.c): e.input for e in op.exact if rect.contains(e.r, e.c)}
        pairs = [(a, b) for a, b in zip(op.src, op.dst, strict=True) if a != b]
        return self._permute(sheet, rect, rows, pairs, exact) if pairs else []

    def _permute(
        self,
        sheet: WorkbookSheet,
        rect: Rect,
        rows: bool,
        pairs: list[tuple[int, int]],
        exact: dict[tuple[int, int], str],
        cells: list[Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Mueve líneas completas de `rect` (filas, o columnas si no `rows`): cada par es (origen, destino). Devuelve
        la inversa: otro `permute` con los pares al revés y las fórmulas que no se pueden recuperar ajustándolas."""
        moving = {a for a, _ in pairs}
        if cells is None:
            lo, hi = (rect.c0, rect.c1) if rows else (rect.r0, rect.r1)
            cells = list(
                self.db.execute(
                    text(_PERMUTE_SQL["row" if rows else "col"]),
                    {"s": sheet.id, "lines": sorted(moving), "lo": lo, "hi": hi},
                )
            )
        by_line: dict[int, list[Any]] = defaultdict(list)
        for x in cells:
            i = x.row if rows else x.col
            if i in moving:
                by_line[i].append(x)
        decimal = self.settings.get("decimal", ".")
        states: dict[tuple[int, int], dict[str, Any]] = {}
        back: list[dict[str, Any]] = []
        for a, b in pairs:
            d = b - a
            forward, undo = (rw.shift(d, 0), rw.shift(-d, 0)) if rows else (rw.shift(0, d), rw.shift(0, -d))
            for x in by_line.get(a, ()):
                r, c = (b, x.col) if rows else (x.row, b)
                raw = x.input
                if raw is not None and fx.is_formula(raw):
                    moved = exact.get((r, c)) or rw.rewrite(raw, decimal, forward)
                    if rw.rewrite(moved, decimal, undo) != raw:  # p. ej. una referencia que quedó fuera: #REF!
                        back.append({"r": x.row, "c": x.col, "input": raw})
                    raw = moved
                states[(r, c)] = {"r": r, "c": c, "input": raw, "value": x.value, "style": x.style}
        for a in moving:  # lo que había en un destino y no se reemplazó (su origen estaba vacío) se vacía
            for x in by_line.get(a, ()):
                if (x.row, x.col) not in states:
                    states[(x.row, x.col)] = {"r": x.row, "c": x.col, "input": None, "value": None, "style": None}
        self._budget(len(states), limit=MAX_SHEET_CELLS)
        self._write(sheet, list(states.values()))
        return [
            {
                "type": "permute",
                "sheet": str(sheet.id),
                "range": rect.to_list(),
                "orientation": "rows" if rows else "cols",
                "src": [b for _, b in pairs],
                "dst": [a for a, _ in pairs],
                "exact": back,
            }
        ]

    def _op_restore_cells(self, op: RestoreCells) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        self._budget(len(op.cells))
        coords = list({(c.r, c.c): None for c in op.cells})
        old = self._cells_at(sheet, coords)
        prev = [self._prev(r, c, old.get((r, c))) for r, c in coords]
        self._write(sheet, [self._state(c.r, c.c, c.input, c.style, auto=False) for c in op.cells])
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}]

    def _op_clear(self, op: Clear) -> list[dict[str, Any]]:
        if op.ranges is not None:
            inverse: list[dict[str, Any]] = []
            for v in op.ranges:  # cada área deshace antes que la anterior, como si fueran operaciones seguidas
                inverse[0:0] = self._op_clear(op.model_copy(update={"range": v, "ranges": None}))
            return inverse
        assert op.range is not None
        sheet = self.sheet(op.sheet)
        rect = self._rect(sheet, op.range)
        checks = self._clear_validations(sheet, Rect.from_list(op.range), op.visible) if op.what == "all" else []
        if op.what in ("all", "formats"):  # como Excel: borrar formatos también quita el formato condicional
            checks = [*self._clear_cond_formats(sheet, Rect.from_list(op.range), op.visible), *checks]
        if op.what in ("all", "contents") and sheet.pivots:
            checks = [*checks, *self._drop_pivots_in(sheet, rect)]
        existing = self._cells_in(sheet, rect)
        if op.visible and existing:
            skip = filtering.filtered(sheet)
            existing = [x for x in existing if x.row not in skip]
        if not existing:
            return checks
        self._budget(len(existing))
        prev = [self._prev(x.row, x.col, x) for x in existing]
        states = []
        for x in existing:
            raw = None if op.what in ("all", "contents") else x.input
            style = links.kept(x.style) if op.what == "formats" else None if op.what == "all" else x.style
            states.append(self._state(x.row, x.col, raw, style, auto=False))
        self._write(sheet, states, values_changed=op.what != "formats")
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}, *checks]

    def _clear_validations(self, sheet: WorkbookSheet, rect: Rect, visible: bool) -> list[dict[str, Any]]:
        """«Borrar todo» también quita la validación de datos, como Excel (con el filtro, solo en las filas que se
        ven)."""
        if not sheet.validations:
            return []
        holes = self._holes(sheet, rect, visible)
        decimal = str(self.settings.get("decimal", "."))
        return self._save_validations(sheet, ranged.clear(validation.load(sheet.validations), holes, decimal))

    def _clear_cond_formats(self, sheet: WorkbookSheet, rect: Rect, visible: bool) -> list[dict[str, Any]]:
        """«Borrar todo» y «Borrar formatos» también quitan el formato condicional de esas celdas, como Excel."""
        if not sheet.cond_formats:
            return []
        holes = self._holes(sheet, rect, visible)
        decimal = str(self.settings.get("decimal", "."))
        return self._save_cond_formats(sheet, ranged.clear(condformat.load(sheet.cond_formats), holes, decimal))

    def _holes(self, sheet: WorkbookSheet, rect: Rect, visible: bool) -> list[Rect]:
        """Las celdas que se borran (con el filtro, solo las filas que se ven). Toda la altura o el ancho de la
        cuadrícula vale por la columna o la fila completa, como en los cuadros de Excel."""
        r1 = MAX_ROWS - 1 if rect.r0 == 0 and rect.r1 >= sheet.row_count - 1 else rect.r1
        c1 = MAX_COLS - 1 if rect.c0 == 0 and rect.c1 >= sheet.col_count - 1 else rect.c1
        holes, start = [], rect.r0
        hidden = filtering.filtered_spans(sheet) if visible else []
        for a, b in sorted(hidden):
            if b < start or a > r1:
                continue
            if a > start:
                holes.append(Rect(start, rect.c0, a - 1, c1))
            start = max(start, b + 1)
        if start <= r1:
            holes.append(Rect(start, rect.c0, r1, c1))
        return holes

    def _op_style(self, op: StyleRanges) -> list[dict[str, Any]]:
        return self._restyle(self.sheet(op.sheet), op.ranges, op.visible, lambda old: merge_style(old, op.patch))

    def _restyle(
        self,
        sheet: WorkbookSheet,
        ranges: list[list[int]],
        visible: bool,
        change: Callable[[dict[str, Any] | None], dict[str, Any] | None],
    ) -> list[dict[str, Any]]:
        """Cambia el formato de las celdas de los rangos (con el filtro, solo las filas que se ven), con deshacer."""
        rects = [self._rect(sheet, v) for v in ranges]
        area = sum(r.area for r in rects)
        if area > MAX_STYLE_AREA:
            raise _limit("sheet.style_area", "Selecciona menos celdas para dar formato.", limit=MAX_STYLE_AREA)
        self._budget(area)
        existing: dict[tuple[int, int], Any] = {}
        for rect in rects:
            existing.update({(x.row, x.col): x for x in self._cells_in(sheet, rect)})
        skip = filtering.filtered(sheet) if visible else set()
        coords = list(dict.fromkeys(rc for rect in rects for rc in rect.cells() if rc[0] not in skip))
        states, prev = [], []
        for r, c in coords:
            before = existing.get((r, c))
            style = change(before.style if before else None)
            states.append(
                {
                    "r": r,
                    "c": c,
                    "input": before.input if before else None,
                    "value": before.value if before else None,
                    "style": style,
                }
            )
            prev.append(self._prev(r, c, before))
        self._write(sheet, states, values_changed=False)
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}]

    def _op_cell_style(self, op: CellStyleApply) -> list[dict[str, Any]]:
        patch = StylePatch.model_validate(cell_styles.patch_for(op.name))
        return self._op_style(
            StyleRanges(type="style", sheet=op.sheet, ranges=op.ranges, patch=patch, visible=op.visible)
        )

    def _op_link(self, op: LinkSet) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        if op.link is None:
            change: Callable[[dict[str, Any] | None], dict[str, Any] | None] = links.remove
        else:
            patch = StylePatch.model_validate({**links.LOOK, "lk": op.link.model_dump(exclude_none=True)})
            change = lambda old: merge_style(old, patch)  # noqa: E731
        inverse = self._restyle(sheet, op.ranges, op.visible, change)
        if op.text is None:
            return inverse
        r0, c0, r1, c1 = op.ranges[0]
        merged = [r0, c0, r1, c1] in [list(m) for m in sheet.merges]
        if len(op.ranges) > 1 or not ((r0, c0) == (r1, c1) or merged):
            raise _limit("sheet.link_text", "El texto que se muestra va en una sola celda.")
        shown = op.text if values.parse_input(op.text).value == {"t": "s", "v": op.text} else "'" + op.text
        cell = self._cells_at(sheet, [(r0, c0)]).get((r0, c0))
        before = {"type": "restore_cells", "sheet": str(sheet.id), "cells": [self._prev(r0, c0, cell)]}
        self._write(sheet, [self._state(r0, c0, shown, cell.style if cell else None, auto=False)])
        return [before, *inverse]  # al deshacer, lo de antes del formato se aplica al final

    def _op_copy(self, op: CopyRange) -> list[dict[str, Any]]:
        src_sheet, dst_sheet = self.sheet(op.src_sheet), self.sheet(op.sheet)
        if op.cut and (op.what != "all" or op.fill or op.transpose):
            raise _limit("sheet.cut_special", "Lo que se corta solo se puede pegar completo.")
        src = self._rect(src_sheet, op.src)
        try:
            sel = Rect.from_list(op.dst)
        except ValueError as e:
            raise _limit("sheet.invalid_range", str(e)) from e
        h, w = (src.cols, src.rows) if op.transpose else (src.rows, src.cols)
        if op.fill:
            rows, cols = max(sel.rows, h), max(sel.cols, w)
        elif op.cut:
            rows, cols = h, w
        else:  # como Excel: el patrón se repite solo si la selección es un múltiplo exacto del origen
            rows = h * (sel.rows // h) if sel.rows % h == 0 else h
            cols = w * (sel.cols // w) if sel.cols % w == 0 else w
        if sel.r0 + rows > MAX_ROWS or sel.c0 + cols > MAX_COLS:
            raise _limit("sheet.too_big", "La hoja llegaría al máximo de filas o columnas.")
        dst = Rect(sel.r0, sel.c0, sel.r0 + rows - 1, sel.c0 + cols - 1)
        self._budget(dst.area)
        source = {(x.row - src.r0, x.col - src.c0): x for x in self._cells_in(src_sheet, src)}
        before = {(x.row, x.col): x for x in self._cells_in(dst_sheet, dst)}
        decimal, dmy = self.settings.get("decimal", "."), self.settings.get("dmy", True)
        self.recalc.load_tables()
        moving = {  # cortar una tabla completa la mueve: sus fórmulas siguen dentro de ella
            t.name.upper()
            for t in self.recalc.geoms_by_sheet.get(src_sheet.id, [])
            if op.cut and src.contains(t.range[0], t.range[1]) and src.contains(t.range[2], t.range[3])
        }
        states, prev = [], []
        for r, c in dst.cells():
            pr, pc = (r - dst.r0) % h, (c - dst.c0) % w
            x = source.get((pc, pr) if op.transpose else (pr, pc))
            old = before.get((r, c))
            if op.what == "all":
                raw = x.input if x else None
                if x is not None and raw is not None and fx.is_formula(raw):
                    adjust = (
                        rw.relocate(src_sheet.name, dst_sheet.name, src, dst.r0 - src.r0, dst.c0 - src.c0)
                        if op.cut
                        else rw.shift(r - x.row, c - x.col)
                    )
                    raw = rw.rewrite(raw, decimal, adjust)
                    if "[" in raw:
                        raw = self._leave_table(raw, src_sheet, (x.row, x.col), dst_sheet, (r, c), moving)
                state = {
                    "r": r,
                    "c": c,
                    "input": raw,
                    "value": x.value if x else None,
                    "style": x.style if x else None,
                }
            elif op.what == "values":
                raw = values.value_to_input(x.value if x else None, decimal=decimal, dmy=dmy)
                state = self._state(r, c, raw, old.style if old else None, auto=False)
            else:
                state = {
                    "r": r,
                    "c": c,
                    "input": old.input if old else None,
                    "value": old.value if old else None,
                    "style": links.pasted_formats(x.style if x else None, old.style if old else None),
                }
            states.append(state)
            prev.append(self._prev(r, c, old))
        inverse: list[dict[str, Any]] = []
        if op.what != "values":
            inverse += self._copy_merges(op, src_sheet, dst_sheet, src, dst, h, w)
        if op.what == "all":
            original = validation.load(src_sheet.validations)
            # Al mover, las fórmulas de las demás reglas que leían el bloque lo siguen (las del bloque movido se
            # ajustan aparte, desde como estaban). Deshacer aplica después lo de antes de este ajuste.
            dr, dc = dst.r0 - src.r0, dst.c0 - src.c0
            following = (
                self._rewrite_validations(lambda home: rw.move(home.name, src_sheet.name, src, dst_sheet.name, dr, dc))
                if op.cut
                else []
            )
            inverse += self._copy_validations(op, src_sheet, dst_sheet, src, dst, h, w, original)
            inverse += following
        if op.what in ("all", "formats"):  # pegar formatos también pega el formato condicional, como Excel
            inverse = [*self._copy_cond_formats(op, src_sheet, dst_sheet, src, dst, h, w), *inverse]
        if op.cut:  # como Excel: cortar una tabla completa y pegarla la mueve
            inverse += self._move_tables(src_sheet, dst_sheet, src, dst)
        if op.cut:
            # Las fórmulas que leían el bloque lo siguen a su nuevo lugar (salvo las que se mueven o se pisan).
            def in_blocks(s: uuid.UUID, r: int, c: int) -> bool:
                return (s == src_sheet.id and src.contains(r, c)) or (s == dst_sheet.id and dst.contains(r, c))

            followers = self._rewrite_formulas(
                self.recalc.referencing(src_sheet.id, exclude_home=False),
                lambda home: rw.move(home.name, src_sheet.name, src, dst_sheet.name, dst.r0 - src.r0, dst.c0 - src.c0),
                skip=in_blocks,
            )
            inverse += self._restore_ops(followers)
            self._rewrite_names(
                lambda home: rw.move(home, src_sheet.name, src, dst_sheet.name, dst.r0 - src.r0, dst.c0 - src.c0)
            )
            # los gráficos que leían el bloque lo siguen (Excel también)
            inverse += self._rewrite_charts(
                lambda home: rw.move(home.name, src_sheet.name, src, dst_sheet.name, dst.r0 - src.r0, dst.c0 - src.c0)
            )
            inverse += self._rewrite_pivots(
                lambda home: rw.move(home.name, src_sheet.name, src, dst_sheet.name, dst.r0 - src.r0, dst.c0 - src.c0)
            )
            moved = [x for x in source.values() if dst_sheet.id != src_sheet.id or not dst.contains(x.row, x.col)]
            self._budget(len(moved))
            if moved:
                inverse.append(
                    {
                        "type": "restore_cells",
                        "sheet": str(src_sheet.id),
                        "cells": [self._prev(x.row, x.col, x) for x in moved],
                    }
                )
                self._write(src_sheet, [self._state(x.row, x.col, None, None, auto=False) for x in moved])
        self._write(dst_sheet, states, values_changed=op.what != "formats")
        return [{"type": "restore_cells", "sheet": str(dst_sheet.id), "cells": prev}, *inverse]

    def _copy_merges(
        self, op: CopyRange, src_sheet: WorkbookSheet, dst_sheet: WorkbookSheet, src: Rect, dst: Rect, h: int, w: int
    ) -> list[dict[str, Any]]:
        """Combina en el destino lo combinado en el origen (repitiendo el patrón); al mover, lo quita del origen."""
        inside = [Rect(*m) for m in src_sheet.merges or [] if src.contains(m[0], m[1]) and src.contains(m[2], m[3])]
        touches = [m for m in dst_sheet.merges or [] if dst.intersects(Rect(*m))]
        if not inside and not touches:
            return []
        inverse = [self._meta_inverse(dst_sheet)]
        if op.cut and src_sheet.id != dst_sheet.id and inside:
            inverse.append(self._meta_inverse(src_sheet))
        kept = [m for m in dst_sheet.merges or [] if not dst.intersects(Rect(*m))]
        if op.cut:
            moved = {tuple(m.to_list()) for m in inside}
            if src_sheet.id == dst_sheet.id:
                kept = [m for m in kept if tuple(m) not in moved]
            else:
                src_sheet.merges = [m for m in src_sheet.merges or [] if tuple(m) not in moved]
        added = []
        for tr in range(0, dst.rows, h):
            for tc in range(0, dst.cols, w):
                for m in inside:
                    a0, b0, a1, b1 = m.r0 - src.r0, m.c0 - src.c0, m.r1 - src.r0, m.c1 - src.c0
                    if op.transpose:
                        a0, b0, a1, b1 = b0, a0, b1, a1
                    r0, c0, r1, c1 = dst.r0 + tr + a0, dst.c0 + tc + b0, dst.r0 + tr + a1, dst.c0 + tc + b1
                    if r1 <= dst.r1 and c1 <= dst.c1:  # un patrón cortado en el borde no se combina a medias
                        added.append([r0, c0, r1, c1])
        dst_sheet.merges = [*kept, *added]
        self.refetch.add(dst_sheet.id)
        return inverse

    def _shift_cells(self, sheet: WorkbookSheet, axis: str, start: int, delta: int, band: rw.Band = None) -> None:
        """Mueve las celdas con índice ≥ start en `delta` (en dos pasos para no chocar con la clave primaria). Con
        `band`, solo las de esas columnas (al mover filas) o filas (al mover columnas)."""
        sql = _AXIS_SQL[axis]
        if band is None:
            self.db.execute(text(sql["shift"]), {"s": sheet.id, "d": delta, "at": start})
        else:
            self.db.execute(
                text(sql["shift_band"]), {"s": sheet.id, "d": delta, "at": start, "lo": band[0], "hi": band[1]}
            )
        self.db.execute(text(sql["unshift"]), {"s": sheet.id})

    def _op_insert_dims(self, op: Dims) -> list[dict[str, Any]]:
        axis = "row" if op.type.endswith("rows") else "col"
        return self._dims(self.sheet(op.sheet), axis, op.at, op.count, insert=True)

    def _op_delete_dims(self, op: Dims) -> list[dict[str, Any]]:
        axis = "row" if op.type.endswith("rows") else "col"
        return self._dims(self.sheet(op.sheet), axis, op.at, op.count, insert=False)

    def _op_rows_many(self, op: RowsMany) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        try:
            return self._dims_many(sheet, "row", list(op.steps), op.insert)
        except ValueError as e:  # pasos desordenados o encimados
            raise _limit("sheet.invalid_position", "Esa posición está fuera de la hoja.") from e

    def _op_insert_cells(self, op: ShiftCells) -> list[dict[str, Any]]:
        return self._shift_range(op, insert=True)

    def _op_delete_cells(self, op: ShiftCells) -> list[dict[str, Any]]:
        return self._shift_range(op, insert=False)

    def _shift_range(self, op: ShiftCells, insert: bool) -> list[dict[str, Any]]:
        """Insertar o eliminar celdas es insertar o eliminar filas (o columnas) solo en las columnas (o filas) del
        rango: abajo/arriba mueve filas; derecha/izquierda, columnas."""
        sheet = self.sheet(op.sheet)
        try:
            rect = Rect.from_list(op.range)
        except ValueError as e:
            raise _limit("sheet.invalid_range", str(e)) from e
        if rect.r0 >= sheet.row_count or rect.c0 >= sheet.col_count:
            raise _limit("sheet.invalid_position", "Esa posición está fuera de la hoja.")
        r1, c1 = min(rect.r1, sheet.row_count - 1), min(rect.c1, sheet.col_count - 1)
        if op.shift in ("down", "up"):
            return self._dims(sheet, "row", rect.r0, r1 - rect.r0 + 1, insert, (rect.c0, c1))
        return self._dims(sheet, "col", rect.c0, c1 - rect.c0 + 1, insert, (rect.r0, r1))

    def _shifted_merges(
        self, current: list[list[int]], axis: str, at: int, count: int, insert: bool, band: rw.Band
    ) -> list[list[int]]:
        """Las combinaciones después de insertar o eliminar (crecen si se inserta dentro). Al mover solo unas
        celdas, una combinación que quedaría partida impide la operación, como en Excel."""
        merges = []
        for m in current:
            r0, c0, r1, c1 = m
            lo, hi = (r0, r1) if axis == "row" else (c0, c1)
            if band is not None and not _cross_in_band(m, axis, band):
                if hi >= at and not _cross_outside_band(m, axis, band):
                    raise _limit(
                        "sheet.merge_split",
                        "No se puede mover solo una parte de unas celdas combinadas. Selecciona toda la combinación "
                        "o sepárala primero.",
                    )
                merges.append(list(m))
                continue
            span = _shift_span(lo, hi, at, count, insert)
            if span is None:
                continue
            moved = [span[0], c0, span[1], c1] if axis == "row" else [r0, span[0], r1, span[1]]
            if (moved[2] - moved[0] + 1) * (moved[3] - moved[1] + 1) > 1:
                merges.append(moved)
        return merges

    def _shifted_filter(
        self, current: dict[str, Any], axis: str, at: int, count: int, insert: bool, band: rw.Band
    ) -> tuple[dict[str, Any], bool]:
        """El filtro después de insertar o eliminar. Al mover solo unas celdas, el filtro se mueve si está entero en
        ellas; si solo una parte se movería, la operación no se hace (descuadraría sus columnas)."""
        if band is not None:
            state = filtering.load(current)
            if state is None or _cross_outside_band(state.range, axis, band):
                return dict(current), False
            if not _cross_in_band(state.range, axis, band):
                hi = state.range[2] if axis == "row" else state.range[3]
                if hi >= at:
                    raise _limit(
                        "sheet.filter_split",
                        "No se puede mover solo una parte del rango con filtro. Selecciona todas sus columnas (o "
                        "quita el filtro).",
                    )
                return dict(current), False
        return _shift_filter(current, axis, at, count, insert)

    def _dims(
        self, sheet: WorkbookSheet, axis: str, at: int, count: int, insert: bool, band: rw.Band = None
    ) -> list[dict[str, Any]]:
        """Insertar o eliminar `count` filas o columnas en `at`, con todo lo que va con ellas (fórmulas, tamaños,
        combinaciones, filtro, reglas…). Con `band` se insertan o eliminan celdas: solo se mueven las de esas
        columnas (al mover filas) o filas (al mover columnas); los tamaños, lo oculto, lo inmovilizado, los títulos
        de impresión y los saltos de página no cambian."""
        return self._dims_many(sheet, axis, [(at, count)], insert, band)

    def _dims_many(
        self, sheet: WorkbookSheet, axis: str, steps: list[tuple[int, int]], insert: bool, band: rw.Band = None
    ) -> list[dict[str, Any]]:
        """`_dims` en varios lugares a la vez. `steps`: (posición, cuántas) de abajo hacia arriba, en índices de antes
        del cambio. Da lo mismo que hacerlo paso a paso, pero las celdas se mueven y las fórmulas se reescriben una
        sola vez (Subtotal inserta o quita cientos de filas sueltas). Varios pasos: solo filas enteras."""
        limit, count_attr = (MAX_ROWS, "row_count") if axis == "row" else (MAX_COLS, "col_count")
        total = getattr(sheet, count_attr)
        multi = len(steps) > 1
        if multi and (band is not None or axis != "row"):
            raise ValueError("varios pasos solo con filas enteras")
        norm: list[tuple[int, int]] = []
        for at, count in steps:
            if at > total or (not insert and at >= total) or (norm and at > norm[-1][0]):
                raise _limit("sheet.invalid_position", "Esa posición está fuera de la hoja.")
            count = count if insert else min(count, total - at)
            if norm and not insert and at + count > norm[-1][0]:
                raise _limit("sheet.invalid_position", "Esa posición está fuera de la hoja.")
            norm.append((at, count))
        added = sum(c for _, c in norm)
        # Primero lo que puede impedir la operación, antes de cambiar nada.
        merges = [list(m) for m in sheet.merges or []]
        auto_filter: dict[str, Any] = dict(sheet.auto_filter or {})
        lost = False
        tables = tbl.load(sheet.tables)
        word = tbl.words(self.settings)[1]
        fresh: list[tuple[tbl.Table, list[int]]] = []
        refilter: list[str] = []
        pivots = pv.load(sheet.pivots)
        for at, count in norm:
            if (split := pv.cut(pivots, axis, at, count, insert, band)) is not None:
                raise _limit(
                    "sheet.pivot_split",
                    "No se puede cambiar solo una parte de una tabla dinámica. Muévela o inclúyela completa.",
                    name=split["name"][:60],
                )
            pivots = pv.shift(pivots, axis, at, count, insert, band)
            merges = self._shifted_merges(merges, axis, at, count, insert, band)
            auto_filter, gone = self._shifted_filter(auto_filter, axis, at, count, insert, band)
            lost = lost or gone
            if band is not None and (cut := tbl.splits(tables, axis, at, band)) is not None:
                raise _limit(
                    "sheet.table_split",
                    "No se puede desplazar solo una parte de una tabla. Incluye toda la tabla en la selección.",
                    table=cut.name,
                )
            if not insert and (empty := tbl.emptied(tables, axis, at, count, band)) is not None:
                raise _limit("sheet.table_empty", "Una tabla se quedaría sin filas de datos.", table=empty.name)
            tables, new_cols, lost_cols = tbl.shift(tables, axis, at, count, insert, word, band)
            fresh += new_cols
            refilter += lost_cols
        sql = _AXIS_SQL[axis]
        bounds = {} if band is None else {"lo": band[0], "hi": band[1]}
        used = None
        if insert:
            used = self.db.execute(text(sql["max" if band is None else "max_band"]), {"s": sheet.id, **bounds}).scalar()
            if used is not None and used + added >= limit:  # como Excel: no se pierden datos al insertar
                raise _limit("sheet.too_big", "La hoja llegaría al máximo de filas o columnas.")
        inverse_meta = self._meta_inverse(sheet)
        change = Steps(norm, insert)
        make, moved = self._dims_maps(axis, norm, change, insert, band)
        captured: list[dict[str, Any]] = []
        rewritten = self._dims_formulas(sheet, make, moved)
        if multi:
            captured = self._move_rows(sheet, change)
        elif insert:
            self._shift_cells(sheet, axis, norm[0][0], norm[0][1], band)
        else:
            at, count = norm[0]
            lo, hi = band if band is not None else (0, (MAX_COLS if axis == "row" else MAX_ROWS) - 1)
            end = at + count - 1
            rect = Rect(at, lo, end, hi) if axis == "row" else Rect(lo, at, hi, end)
            captured = [self._prev(x.row, x.col, x) for x in self._cells_in(sheet, rect)]
            self.db.execute(
                text(sql["delete" if band is None else "delete_band"]), {"s": sheet.id, "a": at, "b": end, **bounds}
            )
            self._shift_cells(sheet, axis, at + count, -count, band)
        if band is None:
            sizes_attr, hidden_attr = ("row_heights", "hidden_rows") if axis == "row" else ("col_widths", "hidden_cols")
            sizes: dict[str, int] = {}
            for k, v in (getattr(sheet, sizes_attr) or {}).items():
                n = change.index(int(k))
                if n is not None:
                    sizes[str(n)] = v
            setattr(sheet, sizes_attr, sizes)
            hidden = [list(x) for x in (change.span(s, e) for s, e in getattr(sheet, hidden_attr)) if x]
            setattr(sheet, hidden_attr, hidden)
            sheet.outline = ol.shift_steps(sheet.outline, "row" if axis == "row" else "col", change)
        sheet.merges = merges
        sheet.auto_filter = auto_filter
        sheet.pivots = pv.dump(pivots)
        criteria_moved: list[dict[str, Any]] = []
        decimal = str(self.settings.get("decimal", "."))
        for at, count in norm:
            sheet.page_setup = _shift_page_setup(sheet.page_setup, axis, at, count, insert, band)
            if (sheet.auto_filter or {}).get("advanced") and not sheet.auto_filter["advanced"].get("criteria_sheet"):
                sheet.auto_filter = _shift_criteria(sheet.auto_filter, axis, at, count, insert, band)
            # deshacer deja cada filtro como estaba al principio: lo del primer paso se aplica al final
            criteria_moved = self._shift_criteria_elsewhere(sheet, axis, at, count, insert, band) + criteria_moved
            sheet.validations = validation.dump(
                ranged.shift(validation.load(sheet.validations), sheet.name, axis, at, count, insert, decimal, band)
            )
            sheet.cond_formats = condformat.dump(
                ranged.shift(condformat.load(sheet.cond_formats), sheet.name, axis, at, count, insert, decimal, band)
            )
            sheet.watches = wt.shift(sheet.watches, axis, at, count, insert, band)
            sheet.objects = dw.shift(sheet.objects, axis, at, count, insert, band)
        state = filtering.load(sheet.auto_filter) if lost else None
        if state is not None:  # se eliminó una columna filtrada: sus filas ocultas vuelven a verse
            state.hidden = filtering.hidden_rows(self.db, sheet, state, filtering.full(self.settings))
            sheet.auto_filter = filtering.dump(state)
        sheet.tables = tbl.dump(tables)
        for table, cols in fresh:  # columnas nuevas dentro de una tabla: su encabezado (deshacer elimina esas celdas)
            self._header_cells(sheet, table, cols)
        self._refilter_tables(sheet, refilter)  # se eliminó una columna filtrada: sus filas ocultas vuelven a verse
        readers = self._rewrite_validations(lambda home: make(home.name, sheet.name), sheet.id)
        readers += self._rewrite_cond_formats(lambda home: make(home.name, sheet.name), sheet.id)
        readers += self._rewrite_charts(lambda home: make(home.name, sheet.name), sheet.id)
        readers += self._rewrite_pivots(lambda home: make(home.name, sheet.name), sheet.id)
        if band is None:
            frozen_attr = "frozen_rows" if axis == "row" else "frozen_cols"
            for at, count in norm:
                frozen = getattr(sheet, frozen_attr)
                if at < frozen:
                    setattr(sheet, frozen_attr, frozen + count if insert else max(at, frozen - count))
            setattr(sheet, count_attr, min(limit, total + added) if insert else max(1, total - added))
        elif insert:
            # Las celdas no se salen de la hoja: si lo que baja (o se corre) pasa del final, la hoja crece lo justo.
            at = norm[0][0]
            last = [used + added] if used is not None and used >= at else []
            last += [m[2] if axis == "row" else m[3] for m in merges]
            setattr(sheet, count_attr, min(limit, max([total, *(x + 1 for x in last)])))
        self.refetch.add(sheet.id)
        self._remap(sheet.id, moved)
        here = {"sheet": str(sheet.id)}
        if multi:
            undo: dict[str, Any] = {"type": "rows_many", **here, "insert": not insert, "steps": change.undo()}
        elif band is None:
            at, count = norm[0]
            undo = {"type": f"delete_{axis}s" if insert else f"insert_{axis}s", **here, "at": at, "count": count}
        else:
            at, count = norm[0]
            lo, hi = band
            end = at + count - 1
            undo = {
                "type": "delete_cells" if insert else "insert_cells",
                **here,
                "range": [at, lo, end, hi] if axis == "row" else [lo, at, hi, end],
                "shift": {("row", True): "up", ("col", True): "left", ("row", False): "down", ("col", False): "right"}[
                    (axis, insert)
                ],
            }
        if insert:
            return [undo, *readers, inverse_meta, *criteria_moved]
        inverse: list[dict[str, Any]] = [undo]
        if captured:
            inverse.append({"type": "restore_cells", **here, "cells": captured})
        inverse += self._restore_ops(rewritten)  # lo que quedó en #REF! vuelve a ser lo que era
        inverse += readers
        inverse.append(inverse_meta)
        inverse += criteria_moved
        return inverse

    def _move_rows(self, sheet: WorkbookSheet, change: Steps) -> list[dict[str, Any]]:
        """Mueve las celdas para insertar o eliminar filas en varios lugares (en un solo UPDATE). Devuelve lo
        eliminado, para deshacer."""
        captured: list[dict[str, Any]] = []
        if not change.insert:
            rows = [r for a, n in zip(change.ats, change.counts, strict=True) for r in range(a, a + n)]
            found = self.db.execute(
                text(
                    "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
                    "AND row = ANY(CAST(:rows AS int[])) LIMIT :lim"
                ),
                {"s": sheet.id, "rows": rows, "lim": MAX_CAPTURE + 1},
            ).all()
            if len(found) > MAX_CAPTURE:
                too_many = "El rango tiene demasiadas celdas con contenido."
                raise _limit("sheet.range_too_large", too_many, limit=MAX_CAPTURE)
            captured = [self._prev(x.row, x.col, x) for x in found]
            self.db.execute(
                text("DELETE FROM sheet_cells WHERE sheet_id = :s AND row = ANY(CAST(:rows AS int[]))"),
                {"s": sheet.id, "rows": rows},
            )
        present = self.db.execute(
            text("SELECT DISTINCT row FROM sheet_cells WHERE sheet_id = :s AND row >= :at"),
            {"s": sheet.id, "at": change.ats[0]},
        ).scalars()
        pairs = [(r, n) for r in present if (n := change.index(r)) is not None and n != r]
        if pairs:
            self.db.execute(
                text(
                    f"UPDATE sheet_cells AS sc SET row = t.n + {_PARK} FROM unnest(CAST(:o AS int[]), "  # noqa: S608
                    "CAST(:n AS int[])) AS t(o, n) WHERE sc.sheet_id = :s AND sc.row = t.o"
                ),
                {"s": sheet.id, "o": [p[0] for p in pairs], "n": [p[1] for p in pairs]},
            )
            self.db.execute(text(_AXIS_SQL["row"]["unshift"]), {"s": sheet.id})
        return captured

    def _dims_maps(
        self, axis: str, steps: list[tuple[int, int]], change: Steps, insert: bool, band: rw.Band
    ) -> tuple[Callable[[str, str], rw.Adjust], Callable[[int, int], tuple[int, int] | None]]:
        """Cómo cambian las referencias (de la hoja `home` a la hoja `target`) y adónde va cada celda."""
        at, count = steps[0]

        def make(home: str, target: str) -> rw.Adjust:
            if len(steps) > 1:
                return rw.steps(home, target, axis, change)
            return (rw.insert if insert else rw.delete)(home, target, axis, at, count, band)

        def moved(r: int, c: int) -> tuple[int, int] | None:
            i, j = (r, c) if axis == "row" else (c, r)
            if band is not None and not band[0] <= j <= band[1]:
                return (r, c)  # fuera de las celdas que se desplazan
            n = change.index(i)
            if n is None:
                return None
            return (n, c) if axis == "row" else (r, n)

        return make, moved

    def _shift_criteria_elsewhere(
        self, sheet: WorkbookSheet, axis: str, at: int, count: int, insert: bool, band: rw.Band
    ) -> list[dict[str, Any]]:
        """Los filtros avanzados de otras hojas cuyos criterios están en esta: se mueven con sus celdas. Devuelve la
        inversa (cada filtro como estaba)."""
        inverse: list[dict[str, Any]] = []
        for other in self.live():
            advanced = (other.auto_filter or {}).get("advanced") or {}
            if other.id == sheet.id or advanced.get("criteria_sheet") != str(sheet.id):
                continue
            before = dict(other.auto_filter or {})
            after = _shift_criteria(before, axis, at, count, insert, band)
            if after != before:
                other.auto_filter = after
                self.refetch.add(other.id)
                inverse.append({"type": "filter_restore", "sheet": str(other.id), "state": before})
        return inverse

    def _op_resize(self, op: Resize) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        start, end = sorted((op.start, op.end))
        if end - start >= 20_000:
            raise _limit("sheet.range_too_large", "Selecciona menos filas o columnas.")
        inverse = [self._meta_inverse(sheet)]
        attr = "row_heights" if op.axis == "row" else "col_widths"
        sizes = dict(getattr(sheet, attr) or {})
        for i in range(start, end + 1):
            if op.size is None:
                sizes.pop(str(i), None)
            else:
                sizes[str(i)] = op.size
        setattr(sheet, attr, sizes)
        return inverse

    def _op_hide(self, op: Visibility) -> list[dict[str, Any]]:
        return self._visibility(op, hide=True)

    def _op_unhide(self, op: Visibility) -> list[dict[str, Any]]:
        return self._visibility(op, hide=False)

    def _visibility(self, op: Visibility, hide: bool) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        start, end = sorted((op.start, op.end))
        inverse = [self._meta_inverse(sheet)]
        attr = "hidden_rows" if op.axis == "row" else "hidden_cols"
        current = [list(x) for x in getattr(sheet, attr) or []]
        setattr(sheet, attr, _intervals_add(current, start, end) if hide else _intervals_remove(current, start, end))
        state = filtering.load(sheet.auto_filter) if not hide and op.axis == "row" else None
        if state is not None and state.hidden:  # como Excel, mostrar filas también muestra las que ocultaba el filtro
            state.hidden = _intervals_remove(state.hidden, start, end)
            sheet.auto_filter = filtering.dump(state)
        if not hide and op.axis == "row" and filtering.table_spans(sheet):  # (y los filtros de las tablas)
            items = []
            for t in tbl.load(sheet.tables):
                if t.autofilter.hidden:
                    spans = _intervals_remove([list(x) for x in t.autofilter.hidden], start, end)
                    t = t.model_copy(update={"autofilter": t.autofilter.model_copy(update={"hidden": spans})})
                items.append(t)
            sheet.tables = tbl.dump(items)
        return inverse

    # ---- esquema (Datos → Agrupar)

    def _outline_axis(self, sheet: WorkbookSheet, axis: str, start: int, end: int) -> tuple[int, int]:
        start, end = sorted((start, end))
        total = sheet.row_count if axis == "row" else sheet.col_count
        if start >= total:
            raise _limit("sheet.invalid_position", "Esa posición está fuera de la hoja.")
        return start, min(end, total - 1)

    def _apply_visibility(self, sheet: WorkbookSheet, axis: str, vis: ol.Visibility) -> None:
        attr = "hidden_rows" if axis == "row" else "hidden_cols"
        current = [list(x) for x in getattr(sheet, attr) or []]
        for a, b in vis.show:
            current = _intervals_remove(current, a, b)
        for a, b in vis.hide:
            current = _intervals_add(current, a, b)
        setattr(sheet, attr, current)

    def _op_outline_group(self, op: OutlineRange) -> list[dict[str, Any]]:
        return self._outline_change(op, grouping=True)

    def _op_outline_ungroup(self, op: OutlineRange) -> list[dict[str, Any]]:
        return self._outline_change(op, grouping=False)

    def _outline_change(self, op: OutlineRange, grouping: bool) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        start, end = self._outline_axis(sheet, op.axis, op.start, op.end)
        inverse = [self._meta_inverse(sheet)]
        state = ol.load(sheet.outline)
        try:
            if grouping:
                ol.group(state, op.axis, start, end)
            else:
                self._apply_visibility(sheet, op.axis, ol.ungroup(state, op.axis, start, end))
        except ol.OutlineError as e:
            raise _limit(e.code, str(e)) from e
        sheet.outline = ol.dump(state)
        return inverse

    def _op_outline_toggle(self, op: OutlineToggle) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        inverse = [self._meta_inverse(sheet)]
        state = ol.load(sheet.outline)
        try:
            vis = ol.toggle(state, op.axis, op.index, op.level, op.collapse)
        except ol.OutlineError as e:
            raise _limit(e.code, str(e)) from e
        sheet.outline = ol.dump(state)
        self._apply_visibility(sheet, op.axis, vis)
        return inverse

    def _op_outline_show(self, op: OutlineShow) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        inverse = [self._meta_inverse(sheet)]
        state = ol.load(sheet.outline)
        try:
            vis = ol.show_level(state, op.axis, op.level)
        except ol.OutlineError as e:
            raise _limit(e.code, str(e)) from e
        sheet.outline = ol.dump(state)
        self._apply_visibility(sheet, op.axis, vis)
        return inverse

    def _op_outline_clear(self, op: OutlineClear) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        state = ol.load(sheet.outline)
        if not (state.rows if op.axis == "row" else state.cols if op.axis == "col" else state.rows or state.cols):
            raise _limit("sheet.outline_none", "La hoja no tiene grupos.")
        inverse = [self._meta_inverse(sheet)]
        for axis in ("row", "col"):
            if op.axis in (None, axis):
                state.set(axis, [], [])
        sheet.outline = ol.dump(state)
        return inverse

    def _op_outline_settings(self, op: OutlineSettings) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        inverse = [self._meta_inverse(sheet)]
        state = ol.load(sheet.outline)
        state.below, state.right = op.below, op.right
        sheet.outline = ol.dump(state)
        return inverse

    # ---- Datos → Subtotal

    def _subtotal_list(self, sheet: WorkbookSheet, raw: list[int]) -> Rect:
        rect = self._rect(sheet, raw)
        if rect.rows < 2:
            raise _limit("sheet.subtotal_range", "Selecciona una lista con una fila de encabezados y datos.")
        for t in tbl.load(sheet.tables):
            g = Rect.from_list(t.range)
            if g.r0 <= rect.r1 and rect.r0 <= g.r1 and g.c0 <= rect.c1 and rect.c0 <= g.c1:
                raise _limit(
                    "sheet.subtotal_table",
                    "Los subtotales no se pueden agregar en una tabla: conviértela en rango primero.",
                    table=t.name,
                )
        return rect

    def _subtotal_rows(self, sheet: WorkbookSheet, rect: Rect) -> list[int]:
        """Las filas de la lista (sin encabezados) que tienen una fórmula SUBTOTAL, como las reconoce Excel."""
        found = self._cells_in(sheet, Rect(rect.r0 + 1, rect.c0, rect.r1, rect.c1))
        return sorted({x.row for x in found if sbt.is_subtotal(x.input)})

    def _remove_subtotals(self, sheet: WorkbookSheet, rect: Rect) -> tuple[list[dict[str, Any]], int]:
        """Elimina las filas de subtotales (todas de una vez). Devuelve la inversa y cuántas quitó."""
        rows = self._subtotal_rows(sheet, rect)
        if not rows:
            return [], 0
        return self._dims_many(sheet, "row", [(r, 1) for r in reversed(rows)], insert=False), len(rows)

    def _op_subtotals_remove(self, op: SubtotalsRemove) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rect = self._subtotal_list(sheet, op.range)
        inverse, removed = self._remove_subtotals(sheet, rect)
        if not removed:
            raise _limit("sheet.subtotal_none", "La lista no tiene subtotales.")
        last = rect.r1 - removed
        inverse = [self._meta_inverse(sheet), *inverse]
        state = ol.load(sheet.outline)
        state.set("row", sbt.with_levels(state.rows, rect.r0 + 1, [0] * (last - rect.r0)), state.rows_closed)
        sheet.outline = ol.dump(state)
        setup = page.load(sheet.page_setup)
        if any(rect.r0 + 1 < b <= last + 1 for b in setup.row_breaks):  # los saltos entre grupos también se van
            setup.row_breaks = [b for b in setup.row_breaks if not rect.r0 + 1 < b <= last + 1]
            sheet.page_setup = page.dump(setup)
        self.info["subtotals"] = {"removed": removed, "range": [rect.r0, rect.c0, last, rect.c1]}
        self.refetch.add(sheet.id)
        return inverse

    def _op_subtotals(self, op: SubtotalsOp) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rect = self._subtotal_list(sheet, op.range)
        if not rect.c0 <= op.by <= rect.c1 or any(not rect.c0 <= c <= rect.c1 for c in op.cols):
            raise _limit("sheet.subtotal_column", "Las columnas elegidas tienen que estar en la lista.")
        spanish = str(self.settings.get("locale") or "es").lower().startswith("es")
        separator = ";" if self.settings.get("decimal", ".") == "," else ","
        name = "SUBTOTALES" if spanish else "SUBTOTAL"
        inverse: list[dict[str, Any]] = []
        first, last = rect.r0 + 1, rect.r1
        existing = self._subtotal_rows(sheet, rect)
        if op.replace and existing:
            inverse, removed = self._remove_subtotals(sheet, rect)
            last -= removed
            existing = []
        fresh = not existing
        if last < first:
            raise _limit("sheet.subtotal_range", "Selecciona una lista con una fila de encabezados y datos.")
        found = self._cells_in(sheet, Rect(first, op.by, last, op.by))
        by_value = {x.row: x.value for x in found}
        styles = {x.row: x.style for x in found}
        parts = [(first, last)] if fresh else sbt.segments(first, last, set(existing))
        groups = [g for a, b in parts for g in sbt.split(range(a, b + 1), by_value)]
        if not groups:
            raise _limit("sheet.subtotal_range", "La lista no tiene datos.")
        if len(groups) > sbt.MAX_GROUPS:
            too_many = "Hay demasiados grupos para agregar subtotales."
            raise _limit("sheet.subtotal_too_many", too_many, limit=sbt.MAX_GROUPS)
        spans = ol.load(sheet.outline).rows
        levels = None if fresh else {r: ol.level_at(spans, r) for r in range(first, last + 1)}
        rows_levels, summaries = sbt.layout(first, last, groups, op.below, levels)
        rows_levels = [*rows_levels, 0] if op.below else [0, *rows_levels]
        try:  # antes de cambiar nada: más de 7 niveles es un error
            sbt.with_levels([], first, rows_levels)
        except ol.OutlineError as e:
            raise _limit(e.code, str(e)) from e

        # Una fila por grupo (debajo o encima de él) y la del total general, todas de una vez.
        if op.below:
            steps = [(last + 1, 1), *((g.b + 1, 1) for g in reversed(groups))]
        else:
            steps = [*((g.a, 1) for g in reversed(groups)), (first, 1)]
        inverse = self._dims_many(sheet, "row", steps, insert=True) + inverse
        at = Steps(steps, insert=True).start  # dónde quedó cada fila de la lista
        states: list[dict[str, Any]] = []
        bold = {"b": True}

        def write(r: int, text_: str, a: int, b: int, style: dict[str, Any] | None) -> None:
            shown = text_ if values.parse_input(text_).value == {"t": "s", "v": text_} else "'" + text_
            states.append(self._state(r, op.by, shown, {**(style or {}), **bold}, auto=False))
            for c in op.cols:
                if c != op.by:
                    col = col_letters(c)
                    states.append(self._state(r, c, f"={name}({op.fn}{separator}{col}{a + 1}:{col}{b + 1})", None))

        display_settings = {**self.settings}
        for g in groups:
            a, b = at(g.a), at(g.b)
            shown = display.display(g.value, (styles.get(g.a) or {}).get("nf"), display_settings)
            write(b + 1 if op.below else a - 1, sbt.label(op.fn, shown, spanish), a, b, styles.get(g.a))
        end = last + len(steps)  # la última fila de la lista
        grand = sbt.grand_label(op.fn, spanish)
        if op.below:  # el total general es la última fila y abarca todas las demás
            write(end, grand, first, end - 1, styles.get(first))
        else:
            write(first, grand, first + 1, end, styles.get(first))
        self._budget(len(states))
        self._write(sheet, states)

        inverse = [self._meta_inverse(sheet), *inverse]
        state = ol.load(sheet.outline)
        state.below = op.below
        state.set("row", sbt.with_levels(state.rows, first, rows_levels), state.rows_closed)
        sheet.outline = ol.dump(state)
        if op.page_breaks:  # un salto después de cada grupo (antes de cada uno, con el resumen arriba)
            shift = 0 if op.below else 1
            setup = page.load(sheet.page_setup)
            breaks = [s + 1 + shift for s in summaries[:-1]] if op.below else [s + shift for s in summaries[1:]]
            merged = sorted(set(setup.row_breaks) | set(breaks))
            if len(merged) > page.MAX_BREAKS:
                raise _limit("sheet.too_many_breaks", "Hay demasiados saltos de página.", limit=page.MAX_BREAKS)
            setup.row_breaks = merged
            sheet.page_setup = page.dump(setup)
        # Para la interfaz: cuántos grupos y dónde quedó la lista (con sus filas de subtotales), para seleccionarla.
        self.info["subtotals"] = {"groups": len(groups), "range": [rect.r0, rect.c0, end, rect.c1]}
        self.refetch.add(sheet.id)
        return inverse

    def _op_merge(self, op: MergeOp) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rect = self._rect(sheet, op.range)
        if rect.area < 2:
            raise _limit("sheet.merge_single", "Selecciona al menos dos celdas para combinar.")
        if rect.area > MAX_CAPTURE:
            raise _limit("sheet.range_too_large", "El rango es demasiado grande para combinar.")
        if any(t.rect.intersects(rect) for t in tbl.load(sheet.tables)):
            raise _limit("sheet.table_merge", "Las celdas de una tabla no se pueden combinar.")
        if any((b := pv.rect(p)) is not None and rect.intersects(Rect(*b)) for p in pv.load(sheet.pivots)):
            raise _limit("sheet.pivot_merge", "Las celdas de una tabla dinámica no se pueden combinar.")
        inverse = [self._meta_inverse(sheet)]
        others = [x for x in self._cells_in(sheet, rect) if (x.row, x.col) != (rect.r0, rect.c0) and x.input]
        if others:  # como en Excel, solo se conserva el valor de la celda superior izquierda
            inverse.insert(
                0,
                {
                    "type": "restore_cells",
                    "sheet": str(sheet.id),
                    "cells": [self._prev(x.row, x.col, x) for x in others],
                },
            )
            self._write(sheet, [self._state(x.row, x.col, None, x.style, auto=False) for x in others])
        keep = [m for m in sheet.merges or [] if not rect.intersects(Rect(*m))]
        sheet.merges = [*keep, rect.to_list()]
        return inverse

    def _op_unmerge(self, op: MergeOp) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rect = self._rect(sheet, op.range)
        inverse = [self._meta_inverse(sheet)]
        sheet.merges = [m for m in sheet.merges or [] if not rect.intersects(Rect(*m))]
        return inverse

    def _op_freeze(self, op: Freeze) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        inverse = [self._meta_inverse(sheet)]
        sheet.frozen_rows = min(op.rows, sheet.row_count - 1)
        sheet.frozen_cols = min(op.cols, sheet.col_count - 1)
        return inverse

    def _op_grid_size(self, op: GridSize) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        inverse = [self._meta_inverse(sheet)]
        used = self.db.execute(
            text("SELECT max(row), max(col) FROM sheet_cells WHERE sheet_id = :s"), {"s": sheet.id}
        ).one()
        if op.rows is not None:
            if used[0] is not None and op.rows <= used[0]:
                raise _limit("sheet.shrink_data", "Hay datos fuera del nuevo tamaño.")
            sheet.row_count = op.rows
        if op.cols is not None:
            if used[1] is not None and op.cols <= used[1]:
                raise _limit("sheet.shrink_data", "Hay datos fuera del nuevo tamaño.")
            sheet.col_count = op.cols
        return inverse

    def _op_sheet_meta(self, op: SheetMetaSet) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        inverse = [self._meta_inverse(sheet)]
        for key, value in op.meta.model_dump().items():
            optional = (
                "page_setup", "auto_filter", "validations", "cond_formats", "tables", "outline", "watches", "objects",
                "pivots",
            )  # fmt: skip
            if key in optional and value is None:
                continue
            if key == "page_setup":
                value = page.dump(page.load(value))
            elif key == "auto_filter":
                value = filtering.dump(filtering.load(value))
            elif key == "validations":
                value = validation.dump(validation.load(value))
            elif key == "cond_formats":
                value = condformat.dump(condformat.load(value))
            elif key == "tables":
                value = tbl.dump(tbl.load(value))
            elif key == "outline":
                value = ol.dump(ol.load(value))
            elif key == "watches":
                value = wt.dump(wt.load(value))
            elif key == "objects":
                value = dw.dump(dw.load(value))
            elif key == "pivots":
                value = pv.dump(pv.load(value))
            setattr(sheet, key, value)
        self.refetch.add(sheet.id)
        return inverse

    def _op_objects_put(self, op: ObjectsPut) -> list[dict[str, Any]]:
        sheet = self._target(op.sheet, "sheet.object_invalid")
        objs = dw.load(sheet.objects)
        index = {o["id"]: i for i, o in enumerate(objs)}
        try:
            incoming = [dw.validate(o) for o in op.objects]
        except ValueError as e:
            raise _limit("sheet.object_invalid", "El objeto no es válido.") from e
        if len({o["id"] for o in incoming}) != len(incoming):
            raise _limit("sheet.object_invalid", "Hay dos objetos con el mismo identificador.")
        for o in incoming:
            if o["r"] >= sheet.row_count or o["c"] >= sheet.col_count:
                raise _limit("sheet.invalid_range", "El objeto está fuera de la hoja.")
        for k, o in enumerate(incoming):
            if o["kind"] == "chart" and o.get("pivot"):  # un gráfico dinámico: sus series vienen de la tabla dinámica
                found = pc.find(self.live(), o["pivot"])
                if found is None:
                    raise _limit("sheet.chart_pivot", "La tabla dinámica del gráfico ya no está en el libro.")
                incoming[k] = dw.validate(pc.bind(o, found[1], found[0].name))
        wanted = dw.images_of(incoming)
        if wanted - imgs.existing(self.db, self.wb, wanted):
            raise _limit("sheet.image_missing", "La imagen ya no está en el libro.")
        fresh = [o for o in incoming if o["id"] not in index]
        if len(objs) + len(fresh) > dw.MAX_OBJECTS:
            raise _limit("sheet.object_limit", f"Cada hoja puede tener hasta {dw.MAX_OBJECTS} objetos.")
        before = [objs[index[o["id"]]] for o in incoming if o["id"] in index]
        sliced = self._sliced_before([*incoming, *before])
        for o in incoming:
            if o["id"] in index:
                objs[index[o["id"]]] = o
        at = len(objs) if op.at is None else min(op.at, len(objs))
        objs[at:at] = fresh
        sheet.objects = dw.dump(objs)
        inverse: list[dict[str, Any]] = []
        if fresh:
            inverse.append({"type": "objects_delete", "sheet": str(sheet.id), "ids": [o["id"] for o in fresh]})
        if before:
            inverse.append({"type": "objects_put", "sheet": str(sheet.id), "objects": before})
        return [*inverse, *self._resync_sliced(sliced)]

    def _op_objects_delete(self, op: ObjectsDelete) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        objs = dw.load(sheet.objects)
        gone = set(op.ids)
        removed = [(i, o) for i, o in enumerate(objs) if o["id"] in gone]
        if not removed:
            raise _limit("sheet.object_missing", "El objeto ya no está en la hoja.")
        sliced = self._sliced_before([o for _, o in removed])
        sheet.objects = dw.dump([o for o in objs if o["id"] not in gone])
        # Deshacer los vuelve a poner en su lugar: de abajo hacia arriba, cada uno en la posición que tenía.
        back = [{"type": "objects_put", "sheet": str(sheet.id), "objects": [o], "at": i} for i, o in removed]
        return [*back, *self._resync_sliced(sliced)]

    def _op_objects_order(self, op: ObjectsOrder) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        objs = dw.load(sheet.objects)
        by_id = {o["id"]: o for o in objs}
        if sorted(op.ids) != sorted(by_id):
            raise _limit("sheet.object_missing", "Los objetos de la hoja cambiaron; vuelve a intentarlo.")
        sheet.objects = dw.dump([by_id[i] for i in op.ids])
        return [{"type": "objects_order", "sheet": str(sheet.id), "ids": [o["id"] for o in objs]}]

    # ---- segmentaciones de datos

    def _op_slicer_select(self, op: SlicerSelect) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        obj = next((o for o in slc.of_sheet(sheet) if o["id"] == op.id), None)
        if obj is None:
            raise _limit("sheet.slicer_missing", "La segmentación ya no está en la hoja.")
        if op.keys is not None and not op.keys:
            raise _limit("sheet.slicer_empty", "Elige al menos un elemento.")
        return self._slice_pivot(obj, op) if obj.get("pivot") else self._slice_table(obj, op)

    def _slice_pivot(self, obj: dict[str, Any], op: SlicerSelect) -> list[dict[str, Any]]:
        """Lo elegido son los elementos que no se ocultan del campo en la tabla dinámica (su filtro)."""
        found = pc.find(self.live(), obj["pivot"])
        if found is None:
            raise _limit("sheet.slicer_target", "La tabla dinámica de la segmentación ya no está en el libro.")
        home, p = found
        try:
            got = slc.pivot_items(self.db, self.live(), self.settings, p, obj["field"], "asc")
        except pv.PivotError as e:
            if e.code == "sheet.pivot_field":
                raise _limit("sheet.slicer_field", "El campo de la segmentación ya no está en el origen.") from e
            raise _limit(e.code, str(e), **e.extra) from e
        every = [it["key"] for it in got["items"]]
        hidden: list[str] = []
        if op.keys is not None:
            chosen = set(op.keys) & set(every)
            if not chosen:
                raise _limit("sheet.slicer_empty", "Elige al menos un elemento.")
            hidden = [k for k in every if k not in chosen]
        fields = dict(p.get("fields") or {})
        if list((fields.get(got["level"]) or {}).get("hidden") or []) == hidden:
            return []
        fields[got["level"]] = {**(fields.get(got["level"]) or {}), "hidden": hidden}
        put = PivotPut(type="pivot_put", sheet=home.id, pivot={**p, "fields": fields}, overwrite=op.overwrite)
        return self._op_pivot_put(put)

    def _slice_table(self, obj: dict[str, Any], op: SlicerSelect) -> list[dict[str, Any]]:
        """Lo elegido es el criterio de la columna en el filtro de la tabla («Filtrar por valores»)."""
        located = slc.find_table(self.live(), obj["table"] or "")
        if located is None:
            raise _limit("sheet.slicer_target", "La tabla de la segmentación ya no está en el libro.")
        home, table = located
        col = slc.column_of(table, obj["field"])
        if col is None:
            raise _limit("sheet.slicer_field", "La columna de la segmentación ya no está en la tabla.")
        self._filtered_table(home, table.id)
        criteria: filtering.ValuesFilter | None = None
        if op.keys is not None:
            try:
                got = slc.table_items(self.db, home, table, col, self.settings)
            except slc.SlicerError as e:
                raise _limit(e.code, str(e)) from e
            every = {it["key"].casefold(): it["key"] for it in got["items"]}
            chosen = {k.casefold() for k in op.keys} & set(every)
            if not chosen:
                raise _limit("sheet.slicer_empty", "Elige al menos un elemento.")
            if len(chosen) < len(every):  # todos elegidos = sin criterio (como «Borrar filtro»)
                texts = [shown for folded, shown in every.items() if folded in chosen and folded != ""]
                criteria = filtering.ValuesFilter(kind="values", items=texts, blanks="" in chosen)
        current = table.autofilter.columns.get(str(col))
        if (current is None and criteria is None) or (current is not None and current == criteria):
            return []
        put = FilterColumn(type="filter_column", sheet=home.id, col=col, criteria=criteria, table=table.id)
        return self._op_filter_column(put)

    def _sliced_before(self, objs: list[dict[str, Any]]) -> dict[str, set[str]]:
        """Antes de agregar, cambiar o quitar segmentaciones (`objs`): por cada tabla dinámica de ellas, los campos sin
        área que ahora la filtran (ver `_resync_sliced`)."""
        out: dict[str, set[str]] = {}
        live = self.live()
        for o in objs:
            pid = o.get("pivot") if o["kind"] == "slicer" else None
            if pid and pid not in out and (found := pc.find(live, pid)) is not None:
                out[pid] = slc.sliced(found[1], slc.pivot_fields(live, pid))
        return out

    def _resync_sliced(self, before: dict[str, set[str]]) -> list[dict[str, Any]]:
        """Después: un campo sin área que se quedó sin segmentación deja de filtrar (se borra lo que ocultaba); si
        cambió lo que la filtra, la tabla dinámica se vuelve a calcular. Devuelve cómo deshacerlo (sin tocar los
        objetos de la hoja, que deshacen las operaciones de objetos)."""
        inverse: list[dict[str, Any]] = []
        live = self.live()
        for pid, was in before.items():
            found = pc.find(live, pid)
            if found is None:
                continue
            home, p = found
            fields = slc.pivot_fields(live, pid)
            now = {f.casefold() for f in fields}
            opts = dict(p.get("fields") or {})
            released = [key for key in was if key.casefold() not in now]
            for key in released:
                opts[key] = {**opts[key], "hidden": []}
            if not released and slc.sliced(p, fields) == was:
                continue
            put = PivotPut(type="pivot_put", sheet=home.id, pivot={**p, "fields": opts})
            try:
                steps = self._op_pivot_put(put)
            except ApiError as e:
                if e.code != "sheet.pivot_not_empty":
                    raise
                raise _limit(
                    "sheet.slicer_release",
                    "La tabla dinámica crecería encima de otros datos. Primero borra el filtro de la segmentación.",
                ) from e
            for step in steps:
                if step["type"] == "sheet_meta":
                    step["meta"] = {**step["meta"], "objects": None}
            inverse = [*steps, *inverse]
        return inverse

    def _edit_slicers(self, change: Callable[[dict[str, Any]], dict[str, Any] | None]) -> list[dict[str, Any]]:
        """Cambia (o quita, si `change` devuelve None) las segmentaciones del libro: siguen a su tabla (renombrada,
        convertida en rango) y a sus columnas. Devuelve cómo deshacerlo."""
        inverse: list[dict[str, Any]] = []
        for sheet in self.live():
            objs = dw.load(sheet.objects)
            if not any(o["kind"] == "slicer" for o in objs):
                continue
            out: list[dict[str, Any]] = []
            before: list[dict[str, Any]] = []
            removed: list[tuple[int, dict[str, Any]]] = []
            for i, o in enumerate(objs):
                new = change(o) if o["kind"] == "slicer" else o
                if new is None:
                    removed.append((i, o))
                    continue
                if new != o:
                    before.append(o)
                out.append(new)
            if not before and not removed:
                continue
            sheet.objects = dw.dump(out)
            if before:
                inverse.append({"type": "objects_put", "sheet": str(sheet.id), "objects": before})
            inverse += [{"type": "objects_put", "sheet": str(sheet.id), "objects": [o], "at": i} for i, o in removed]
            self.refetch.add(sheet.id)
        return inverse

    def _slicers_of_table(self, old: str, new: str | None) -> list[dict[str, Any]]:
        """La tabla `old` cambia de nombre (`new`) o se convierte en rango (`new` None: sus segmentaciones se van)."""
        target = old.casefold()

        def change(o: dict[str, Any]) -> dict[str, Any] | None:
            if (o.get("table") or "").casefold() != target:
                return o
            return None if new is None else {**o, "table": new}

        return self._edit_slicers(change)

    def _slicer_columns(self, renamed: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
        """Columnas de tablas que cambiaron de nombre (por tabla: anterior sin mayúsculas → nuevo)."""
        by_table = {t.casefold(): names for t, names in renamed.items()}

        def change(o: dict[str, Any]) -> dict[str, Any]:
            names = by_table.get((o.get("table") or "").casefold())
            new = names.get(o["field"].casefold()) if names else None
            return {**o, "field": new} if new else o

        return self._edit_slicers(change)

    def _op_watches(self, op: WatchesSet) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        before = wt.dump(wt.load(sheet.watches))
        for item in op.cells:
            if len(item) != 2 or not (0 <= item[0] < sheet.row_count and 0 <= item[1] < sheet.col_count):
                raise _limit("sheet.invalid_range", "La celda está fuera de la hoja.")
        sheet.watches = wt.dump(wt.load(op.cells))
        return [{"type": "watches", "sheet": str(sheet.id), "cells": before}]

    # ---- tablas dinámicas

    def _guard_pivots(self, sheet: WorkbookSheet, states: list[dict[str, Any]]) -> None:
        """Como Excel: las celdas de una tabla dinámica no se escriben a mano (sí se les da formato)."""
        boxes = [b for p in pv.load(sheet.pivots) if (b := pv.rect(p)) is not None]
        for s in states:
            r, c = s["r"], s["c"]
            for r0, c0, r1, c1 in boxes:
                if r0 <= r <= r1 and c0 <= c <= c1:
                    raise _limit(
                        "sheet.pivot_cells",
                        "No se puede cambiar esta parte de una tabla dinámica. Cambia sus campos o actualízala.",
                    )

    def _render_pivot(
        self, sheet: WorkbookSheet, p: dict[str, Any], overwrite: bool, strict: bool, old: tuple[int, ...] | None
    ) -> list[dict[str, Any]]:
        """Calcula la tabla dinámica `p` con los datos de su origen y la escribe en la hoja, en lugar de lo que ocupaba
        (`old`). Deja en `p` su rango, los campos del origen y sus botones; devuelve cómo deshacer sus celdas."""
        try:
            origin, src = pvs.read(self.db, self.live(), self.settings, p["source"])
            out = pve.compute(src, p, self.settings, strict=strict, slicers=slc.pivot_fields(self.live(), p["id"]))
        except pv.PivotError as e:
            raise _limit(e.code, str(e), **e.extra) from e
        if out.dropped:  # al actualizar, los campos que ya no están en el origen se quitan (como Excel)
            gone = {d.casefold() for d in out.dropped}
            for area in ("rows", "cols", "filters"):
                p[area] = [f for f in p[area] if f == pv.VALUES or f.casefold() not in gone]
            p["values"] = [v for v in p["values"] if v["field"].casefold() not in gone]
            p.update(pv.validate(p))
        r0, c0 = p["r"], p["c"]
        if r0 + out.height > MAX_ROWS or c0 + out.width > MAX_COLS:
            raise _limit("sheet.too_big", "La tabla dinámica no cabe en la hoja.")
        box = Rect(r0, c0, r0 + out.height - 1, c0 + out.width - 1)
        if origin.sheet.id == sheet.id and box.intersects(origin.rect):
            raise _limit("sheet.pivot_overlap", "La tabla dinámica no puede encimarse con sus datos de origen.")
        for other in pv.load(sheet.pivots):
            ob = pv.rect(other)
            if other["id"] != p["id"] and ob is not None and box.intersects(Rect(*ob)):
                raise _limit(
                    "sheet.pivot_overlap", "Una tabla dinámica no puede encimarse con otra.", name=other["name"][:60]
                )
        if any(t.rect.intersects(box) for t in tbl.load(sheet.tables)):
            raise _limit("sheet.pivot_table", "Una tabla dinámica no puede encimarse con una tabla.")
        if any(box.intersects(Rect(*m)) for m in sheet.merges or []):
            raise _limit("sheet.pivot_merged", "El destino tiene celdas combinadas. Sepáralas primero.")
        old_box = Rect(*old) if old else None
        self._budget(box.area + (old_box.area if old_box else 0), limit=MAX_CAPTURE)
        before = {(x.row, x.col): x for x in self._cells_in(sheet, box)}
        if not overwrite and any(
            x.input is not None and not (old_box and old_box.contains(r, c)) for (r, c), x in before.items()
        ):
            raise _limit(
                "sheet.pivot_not_empty",
                "Las celdas de destino tienen datos. ¿Quieres reemplazarlos?",
                range=box.to_list(),
            )
        states: list[dict[str, Any]] = []
        prev: list[dict[str, Any]] = []
        if old_box is not None:  # lo que ocupaba y ya no ocupa se borra (también su formato)
            for x in self._cells_in(sheet, old_box):
                if not box.contains(x.row, x.col):
                    prev.append(self._prev(x.row, x.col, x))
                    states.append({"r": x.row, "c": x.col, "input": None, "value": None, "style": None})
        decimal, dmy = self.settings.get("decimal", "."), self.settings.get("dmy", True)
        for r, c in box.cells():
            v, style = out.cells.get((r - r0, c - c0), (None, None))
            typed = None if v is None or v is xl.BLANK or v == "" else xl.to_typed(v)
            was = before.get((r, c))
            if typed is None and not style and was is None:
                continue
            raw = values.value_to_input(typed, decimal=decimal, dmy=dmy)
            states.append({"r": r, "c": c, "input": raw, "value": typed, "style": style})
            prev.append(self._prev(r, c, was))
        free, self._pivot_free = self._pivot_free, True
        try:
            self._write(sheet, states)
        finally:
            self._pivot_free = free
        if out.widths:
            sheet.col_widths = {**(sheet.col_widths or {}), **{str(c0 + c): w for c, w in out.widths.items()}}
        p.update(range=box.to_list(), heads=list(src.heads), kinds=list(src.kinds), marks=out.marks, chart=out.chart)
        self.refetch.add(sheet.id)
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}] if prev else []

    def _target(self, ref: uuid.UUID | str, code: str) -> WorkbookSheet:
        """La hoja de una operación: la del identificador o, con «new», la que agregó un `sheet_add` anterior del
        mismo lote."""
        if isinstance(ref, uuid.UUID):
            return self.sheet(ref)
        if self.new_sheet is None:
            raise _limit(code, "La hoja nueva va antes en el mismo cambio.")
        return self.sheet(self.new_sheet)

    def _op_pivot_put(self, op: PivotPut) -> list[dict[str, Any]]:
        sheet = self._target(op.sheet, "sheet.pivot_invalid")
        items = pv.load(sheet.pivots)
        try:
            p = pv.validate(op.pivot)
        except ValueError as e:
            raise _limit("sheet.pivot_invalid", "La tabla dinámica no es válida.") from e
        index = next((i for i, x in enumerate(items) if x["id"] == p["id"]), None)
        if index is None and len(items) >= pv.MAX_PIVOTS:
            raise _limit("sheet.pivot_limit", f"Cada hoja puede tener hasta {pv.MAX_PIVOTS} tablas dinámicas.")
        if any(x["name"].casefold() == p["name"].casefold() and x["id"] != p["id"] for x in items):
            raise _limit("sheet.pivot_name", "Ya hay una tabla dinámica con ese nombre en la hoja.")
        inverse = [self._meta_inverse(sheet)]
        cells = self._render_pivot(sheet, p, op.overwrite, True, pv.rect(items[index]) if index is not None else None)
        if index is None:
            items.append(p)
        else:
            items[index] = p
        sheet.pivots = pv.dump(items)
        self.info["pivot"] = {"id": p["id"], "name": p["name"], "range": p["range"]}
        return [*self._sync_pivot_charts(sheet, p), *cells, *inverse]

    def _op_pivot_refresh(self, op: PivotRefresh) -> list[dict[str, Any]]:
        targets = [self.sheet(op.sheet)] if op.sheet is not None else self.live()
        wanted = set(op.ids or [])
        inverse: list[dict[str, Any]] = []
        found = 0
        for sheet in targets:
            items = pv.load(sheet.pivots)
            chosen = [x for x in items if not wanted or x["id"] in wanted]
            if not chosen:
                continue
            found += len(chosen)
            inverse.append(self._meta_inverse(sheet))
            for p in chosen:
                inverse[0:0] = self._render_pivot(sheet, p, op.overwrite, False, pv.rect(p))
                sheet.pivots = pv.dump(items)  # las siguientes ven el lugar nuevo de esta
                inverse[0:0] = self._sync_pivot_charts(sheet, p)
        if wanted and found < len(wanted):
            raise _limit("sheet.pivot_missing", "La tabla dinámica ya no está en la hoja.")
        self.info["pivots_refreshed"] = found
        return inverse

    def _op_pivot_delete(self, op: PivotDelete) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        items = pv.load(sheet.pivots)
        ids = set(op.ids)
        gone = [x for x in items if x["id"] in ids]
        if not gone:
            raise _limit("sheet.pivot_missing", "La tabla dinámica ya no está en la hoja.")
        inverse = [self._meta_inverse(sheet), *self._drop_pivot_charts(ids)]
        sheet.pivots = pv.dump([x for x in items if x["id"] not in ids])
        prev: list[dict[str, Any]] = []
        states: list[dict[str, Any]] = []
        for p in gone:
            box = pv.rect(p)
            if box is None:
                continue
            for x in self._cells_in(sheet, Rect(*box)):
                prev.append(self._prev(x.row, x.col, x))
                states.append({"r": x.row, "c": x.col, "input": None, "value": None, "style": None})
        self._budget(len(states))
        if states:
            self._write(sheet, states)
            inverse.insert(0, {"type": "restore_cells", "sheet": str(sheet.id), "cells": prev})
        self.refetch.add(sheet.id)
        return inverse

    def _op_pivots_restore(self, op: PivotsRestore) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        before = pv.dump(pv.load(sheet.pivots))
        sheet.pivots = pv.dump(pv.load(op.pivots))
        self.refetch.add(sheet.id)
        return [{"type": "pivots_restore", "sheet": str(sheet.id), "pivots": before}]

    def _drop_pivots_in(self, sheet: WorkbookSheet, rect: Rect) -> list[dict[str, Any]]:
        """Borrar el contenido de toda una tabla dinámica la elimina, como en Excel."""
        items = pv.load(sheet.pivots)
        inside = {
            p["id"]
            for p in items
            if (b := pv.rect(p)) is not None and rect.contains(b[0], b[1]) and rect.contains(b[2], b[3])
        }
        if not inside:
            return []
        sheet.pivots = pv.dump([p for p in items if p["id"] not in inside])
        self.refetch.add(sheet.id)
        return [
            {"type": "pivots_restore", "sheet": str(sheet.id), "pivots": pv.dump(items)},
            *self._drop_pivot_charts(inside),
        ]

    def _sync_pivot_charts(self, home: WorkbookSheet, p: dict[str, Any]) -> list[dict[str, Any]]:
        """Los gráficos dinámicos de `p` (en cualquier hoja) vuelven a armar sus series con lo que muestra ahora.
        Devuelve cómo deshacerlo."""
        inverse: list[dict[str, Any]] = []
        for sheet in self.live():
            objs = dw.load(sheet.objects)
            before: list[dict[str, Any]] = []
            for k, o in enumerate(objs):
                if o["kind"] == "chart" and o.get("pivot") == p["id"]:
                    new = dw.validate(pc.bind(o, p, home.name))
                    if new != o:
                        before.append(o)
                        objs[k] = new
            if before:
                sheet.objects = dw.dump(objs)
                inverse.append({"type": "objects_put", "sheet": str(sheet.id), "objects": before})
                self.refetch.add(sheet.id)
        return inverse

    def _drop_pivot_charts(self, ids: set[str]) -> list[dict[str, Any]]:
        """Al eliminar una tabla dinámica se eliminan sus gráficos dinámicos y sus segmentaciones (deshacer los
        devuelve a su lugar)."""
        inverse: list[dict[str, Any]] = []
        for sheet in self.live():
            objs = dw.load(sheet.objects)
            removed = [(i, o) for i, o in enumerate(objs) if o["kind"] in PIVOT_OBJECTS and o.get("pivot") in ids]
            if not removed:
                continue
            sheet.objects = dw.dump([o for o in objs if not (o["kind"] in PIVOT_OBJECTS and o.get("pivot") in ids)])
            inverse += [{"type": "objects_put", "sheet": str(sheet.id), "objects": [o], "at": i} for i, o in removed]
            self.refetch.add(sheet.id)
        return inverse

    def _rewrite_pivots(
        self, adjust: Callable[[WorkbookSheet], rw.Adjust], own: uuid.UUID | None = None
    ) -> list[dict[str, Any]]:
        """El rango de origen de las tablas dinámicas sigue a sus celdas, como las fórmulas (filas insertadas, hojas
        renombradas o eliminadas, bloques movidos). Devuelve cómo deshacerlo; la hoja `own` ya guardó cómo estaba."""
        inverse: list[dict[str, Any]] = []
        for sheet in self.live():
            items = pv.load(sheet.pivots)
            if not items:
                continue
            new = pv.rewrite(items, lambda f, fn=adjust(sheet): rw.rewrite(f, ".", fn))  # type: ignore[misc]
            if new is None:
                continue
            if sheet.id != own:
                inverse.append({"type": "pivots_restore", "sheet": str(sheet.id), "pivots": pv.dump(items)})
            sheet.pivots = pv.dump(new)
            self.refetch.add(sheet.id)
        return inverse

    def _retarget_pivots(self, old: str, new: str | None) -> list[dict[str, Any]]:
        """Una tabla de origen que cambia de nombre (`new`) o se convierte en rango (`new` None: el origen pasa a ser
        su rango)."""
        inverse: list[dict[str, Any]] = []
        target = f"={old}".casefold()
        for sheet in self.live():
            items = pv.load(sheet.pivots)
            if not any(p["source"].casefold() == target for p in items):
                continue
            if new is None:
                origin = pvs.locate(self.db, self.live(), f"={old}")
                to = pvs.as_range(origin)
            else:
                to = f"={new}"
            inverse.append({"type": "pivots_restore", "sheet": str(sheet.id), "pivots": pv.dump(items)})
            sheet.pivots = pv.dump([{**p, "source": to} if p["source"].casefold() == target else p for p in items])
            self.refetch.add(sheet.id)
        return inverse

    def _op_page_setup(self, op: PageSetupOp) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        before = dict(sheet.page_setup or {})
        area = op.setup.print_area
        if area is not None and (area[2] >= sheet.row_count or area[3] >= sheet.col_count):
            raise _limit("sheet.invalid_range", "El área de impresión está fuera de la hoja.")
        sheet.page_setup = page.dump(op.setup)
        return [{"type": "page_setup", "sheet": str(sheet.id), "setup": page.load(before).model_dump()}]

    # ---- vistas personalizadas (Vista → Vistas personalizadas)

    def _views_inverse(self) -> list[dict[str, Any]]:
        return [{"type": "views_restore", "views": vw.dump(vw.load(self.wb.views))}]

    def _op_view_add(self, op: ViewAdd) -> list[dict[str, Any]]:
        name = " ".join(op.name.split())
        if not name:
            raise _limit("sheet.view_name", "Escribe un nombre para la vista.")
        self.sheet(op.sheet)
        inverse = self._views_inverse()
        items = vw.load(self.wb.views)
        at = vw.find(items, name)
        if at is None and len(items) >= vw.MAX_VIEWS:
            raise _limit("sheet.too_many_views", "El libro ya tiene el máximo de vistas.", limit=vw.MAX_VIEWS)
        known = {c.sheet: c for c in op.cells}
        sheets: list[vw.SheetView] = []
        for sh in self.live():
            c = known.get(sh.id)
            rows, cols = sh.row_count, sh.col_count

            def cell(v: list[int], rows: int = rows, cols: int = cols) -> list[int]:
                return [min(max(0, v[0]), rows - 1), min(max(0, v[1]), cols - 1)]

            sel = Rect.from_list([max(0, x) for x in c.sel]) if c else Rect(0, 0, 0, 0)
            sheets.append(
                vw.SheetView(
                    sheet=str(sh.id),
                    active=cell(c.active) if c else [0, 0],
                    sel=[*cell([sel.r0, sel.c0]), *cell([sel.r1, sel.c1])],
                    top=cell(c.top) if c else [0, 0],
                    frozen=[sh.frozen_rows, sh.frozen_cols],
                    hidden_rows=[list(x) for x in sh.hidden_rows or []] if op.hidden else None,
                    hidden_cols=[list(x) for x in sh.hidden_cols or []] if op.hidden else None,
                    auto_filter=dict(sh.auto_filter or {}) if op.hidden else None,
                    page_setup=dict(sh.page_setup or {}) if op.print else None,
                )
            )
        view = vw.View(
            name=name, sheet=str(op.sheet), zoom=op.zoom, gridlines=op.gridlines, headings=op.headings,
            formulas=op.formulas, print=op.print, hidden=op.hidden, sheets=sheets,
        )  # fmt: skip
        if at is None:
            items.append(view)
        else:
            items[at] = view
        self.wb.views = vw.dump(items)
        return inverse

    def _view(self, name: str) -> tuple[list[vw.View], int]:
        items = vw.load(self.wb.views)
        at = vw.find(items, name)
        if at is None:
            raise _limit("sheet.view_missing", "Esa vista ya no existe.", name=name)
        return items, at

    def _op_view_delete(self, op: ViewName) -> list[dict[str, Any]]:
        inverse = self._views_inverse()
        items, at = self._view(op.name)
        del items[at]
        self.wb.views = vw.dump(items)
        return inverse

    def _op_views_restore(self, op: ViewsRestore) -> list[dict[str, Any]]:
        inverse = self._views_inverse()
        self.wb.views = vw.dump(vw.load(op.views))
        return inverse

    def _op_view_show(self, op: ViewName) -> list[dict[str, Any]]:
        """Mostrar una vista: cada hoja vuelve a como estaba (lo de la página lo pone la página con `info["view"]`)."""
        items, at = self._view(op.name)
        view = items[at]
        inverse: list[dict[str, Any]] = []
        for sv in view.sheets:
            try:
                sheet = self.sheet(uuid.UUID(sv.sheet))
            except (ApiError, ValueError):
                continue  # una hoja que ya no existe
            inverse.append(self._meta_inverse(sheet))
            sheet.frozen_rows = min(sv.frozen[0], sheet.row_count - 1)
            sheet.frozen_cols = min(sv.frozen[1], sheet.col_count - 1)
            if view.hidden and sv.hidden_rows is not None:
                sheet.hidden_rows = vw.clip_spans(sv.hidden_rows, sheet.row_count)
            if view.hidden and sv.hidden_cols is not None:
                sheet.hidden_cols = vw.clip_spans(sv.hidden_cols, sheet.col_count)
            if view.hidden and sv.auto_filter is not None:
                self._view_filter(sheet, sv.auto_filter)
            if view.print and sv.page_setup is not None:
                setup = page.load(sv.page_setup)
                area = setup.print_area
                if area is not None and (area[2] >= sheet.row_count or area[3] >= sheet.col_count):
                    setup = setup.model_copy(update={"print_area": None})
                sheet.page_setup = page.dump(setup)
        self.info["view"] = view.model_dump(include={"name", "sheet", "zoom", "gridlines", "headings", "formulas"})
        return inverse

    def _view_filter(self, sheet: WorkbookSheet, raw: dict[str, Any]) -> None:
        """El filtro de la hoja en la vista, aplicado a los datos de ahora. Si ya no cabe (la hoja cambió), se deja como
        se guardó; si la vista no tenía filtro, se quita."""
        state = filtering.load(raw) if raw else None
        if state is None:
            sheet.auto_filter = {}
            return
        rect = state.rect
        if rect.r1 >= sheet.row_count or rect.c1 >= sheet.col_count:
            return
        if any(t.rect.intersects(rect) for t in tbl.load(sheet.tables)):
            return
        try:
            if state.columns or state.advanced is not None:
                self._refilter(sheet, state)
        except ApiError:
            pass  # p. ej. los criterios de un filtro avanzado ya no existen: queda como se guardó
        sheet.auto_filter = filtering.dump(state)

    # ---- hojas

    def _unique_name(self, wanted: str, exclude: uuid.UUID | None = None) -> str:
        taken = {s.name.lower() for s in self.live() if s.id != exclude}
        if wanted.lower() not in taken:
            return wanted
        n = 2
        while f"{wanted} ({n})".lower() in taken:
            n += 1
        return f"{wanted} ({n})"

    def _renumber(self, ordered: list[WorkbookSheet]) -> None:
        for i, s in enumerate(ordered):
            s.position = i

    def _op_sheet_add(self, op: SheetAdd) -> list[dict[str, Any]]:
        live = self.live()
        if len(live) >= MAX_SHEETS:
            raise _limit("sheet.too_many", "El libro llegó al máximo de hojas.", limit=MAX_SHEETS)
        if op.name:
            name = check_sheet_name(op.name)
            if name.lower() in {s.name.lower() for s in live}:
                raise ApiError(409, "sheet.name_taken", "Ya hay una hoja con ese nombre.")
        else:
            n = len(live) + 1
            while f"hoja {n}" in {s.name.lower() for s in live}:
                n += 1
            name = f"Hoja {n}"
        sheet = WorkbookSheet(
            id=uuid.uuid4(),
            workbook_id=self.wb.id,
            organization_id=self.wb.organization_id,
            position=0,
            name=name,
            col_widths={},
            row_heights={},
            hidden_rows=[],
            hidden_cols=[],
            merges=[],
        )
        self.db.add(sheet)
        self.db.flush()
        self.sheets[sheet.id] = sheet
        position = len(live) if op.position is None else min(op.position, len(live))
        self._renumber([*live[:position], sheet, *live[position:]])
        self.new_sheet = sheet.id
        return [{"type": "sheet_delete", "sheet": str(sheet.id)}]

    def _op_sheet_delete(self, op: SheetSimple) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        visible = [s for s in self.live() if not s.hidden and s.id != sheet.id]
        if not visible:
            raise _limit("sheet.last", "Un libro necesita al menos una hoja visible.")
        readers = self.recalc.referencing(sheet.id)
        sheet.deleted_at = datetime.now(UTC)
        self._renumber([s for s in self.live() if s.id != sheet.id])
        lost = self._rewrite_formulas(readers, lambda home: rw.drop_sheet(home.name, sheet.name))  # como Excel: #REF!
        self._rewrite_names(lambda home: rw.drop_sheet(home, sheet.name), drop_scope=sheet.id)
        rules = self._rewrite_validations(lambda home: rw.drop_sheet(home.name, sheet.name), sheet.id)
        rules += self._rewrite_cond_formats(lambda home: rw.drop_sheet(home.name, sheet.name), sheet.id)
        rules += self._rewrite_charts(lambda home: rw.drop_sheet(home.name, sheet.name))
        rules += self._rewrite_pivots(lambda home: rw.drop_sheet(home.name, sheet.name))
        return [{"type": "sheet_restore", "sheet": str(sheet.id)}, *self._restore_ops(lost), *rules]

    def _op_sheet_restore(self, op: SheetSimple) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet, allow_deleted=True)
        if sheet.deleted_at is None:
            return []
        sheet.name = self._unique_name(sheet.name, exclude=sheet.id)
        position = sheet.position
        sheet.deleted_at = None
        self._rename_clashing_tables(sheet)
        live = [s for s in self.live() if s.id != sheet.id]
        self._renumber([*live[:position], sheet, *live[position:]])
        return [{"type": "sheet_delete", "sheet": str(sheet.id)}]

    def _op_sheet_rename(self, op: SheetRename) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        name = check_sheet_name(op.name)
        if name.lower() != sheet.name.lower() and name.lower() in {s.name.lower() for s in self.live()}:
            raise ApiError(409, "sheet.name_taken", "Ya hay una hoja con ese nombre.")
        old = sheet.name
        readers = self.recalc.referencing(sheet.id, exclude_home=False)
        sheet.name = name
        self._rewrite_formulas(readers, lambda home: rw.rename_sheet(old, name))
        self._rewrite_names(lambda home: rw.rename_sheet(old, name))
        rules = self._rewrite_validations(lambda home: rw.rename_sheet(old, name))
        rules += self._rewrite_cond_formats(lambda home: rw.rename_sheet(old, name))
        rules += self._rewrite_charts(lambda home: rw.rename_sheet(old, name))
        rules += self._rewrite_pivots(lambda home: rw.rename_sheet(old, name))
        return [{"type": "sheet_rename", "sheet": str(sheet.id), "name": old}, *rules]

    def _op_sheet_update(self, op: SheetUpdate) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        inverse: dict[str, Any] = {"type": "sheet_update", "sheet": str(sheet.id)}
        if "color" in op.model_fields_set:
            inverse["color"] = sheet.color
            sheet.color = op.color
        if "hidden" in op.model_fields_set and op.hidden is not None:
            if op.hidden and not [s for s in self.live() if not s.hidden and s.id != sheet.id]:
                raise _limit("sheet.last", "Un libro necesita al menos una hoja visible.")
            inverse["hidden"] = sheet.hidden
            sheet.hidden = op.hidden
        return [inverse]

    def _op_sheet_move(self, op: SheetMove) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        live = self.live()
        old = live.index(sheet)
        rest = [s for s in live if s.id != sheet.id]
        position = min(op.position, len(rest))
        self._renumber([*rest[:position], sheet, *rest[position:]])
        return [{"type": "sheet_move", "sheet": str(sheet.id), "position": old}]

    def _op_sheet_duplicate(self, op: SheetDuplicate) -> list[dict[str, Any]]:
        source = self.sheet(op.sheet)
        live = self.live()
        if len(live) >= MAX_SHEETS:
            raise _limit("sheet.too_many", "El libro llegó al máximo de hojas.", limit=MAX_SHEETS)
        name = check_sheet_name(op.name) if op.name else f"Copia de {source.name}"[:100]
        if op.name and name.lower() in {s.name.lower() for s in live}:
            raise ApiError(409, "sheet.name_taken", "Ya hay una hoja con ese nombre.")
        copy = WorkbookSheet(
            id=uuid.uuid4(),
            workbook_id=self.wb.id,
            organization_id=self.wb.organization_id,
            position=0,
            name=self._unique_name(name),
            color=source.color,
            hidden=False,
            **self.meta(source),
        )
        self.db.add(copy)
        self.db.flush()
        self.db.execute(
            text(
                "INSERT INTO sheet_cells (sheet_id, organization_id, row, col, input, value, style) "
                "SELECT :new, organization_id, row, col, input, value, style FROM sheet_cells WHERE sheet_id = :old"
            ),
            {"new": copy.id, "old": source.id},
        )
        self.sheets[copy.id] = copy
        names = [t.name for t in tbl.load(copy.tables)]
        self._rename_clashing_tables(copy)  # como el nombre de una tabla es único en el libro, la copia lleva otro
        tables = {a.casefold(): b.name for a, b in zip(names, tbl.load(copy.tables), strict=True) if a != b.name}
        self._follow_copied_tables(source, copy)
        index = live.index(source) + 1
        self._renumber([*live[:index], copy, *live[index:]])
        self.new_sheet = copy.id
        self.refetch.add(copy.id)
        self.recalc.reindex.add(copy.id)
        self._copy_sheet_names(source, copy)
        if any(o["kind"] == "chart" for o in dw.load(copy.objects)):  # sus gráficos muestran los datos de la copia
            copy.objects = dw.dump(ch.retarget(dw.load(copy.objects), source.name, copy.name))
        copied = pv.load(copy.pivots)
        if copied:  # sus tablas dinámicas son otras (y sus gráficos dinámicos, de ellas)
            ids = {p["id"]: tbl.new_id() for p in copied}
            copy.pivots = pv.dump([{**p, "id": ids[p["id"]]} for p in copied])
            copy.objects = dw.dump(
                [
                    {**o, "pivot": ids[o["pivot"]]} if o["kind"] in PIVOT_OBJECTS and o.get("pivot") in ids else o
                    for o in dw.load(copy.objects)
                ]
            )
        if tables:  # sus segmentaciones de las tablas de la hoja son de las tablas de la copia
            copy.objects = dw.dump(
                [
                    {**o, "table": tables[o["table"].casefold()]}
                    if o["kind"] == "slicer" and (o.get("table") or "").casefold() in tables
                    else o
                    for o in dw.load(copy.objects)
                ]
            )
        return [{"type": "sheet_delete", "sheet": str(copy.id)}]

    def import_sheet(
        self,
        data: Any,
        position: int,
        validations: list[dict[str, Any]] | None = None,
        cond_formats: list[dict[str, Any]] | None = None,
    ) -> WorkbookSheet:
        """Una hoja leída de un archivo (`files.model.SheetData`, ya con las entradas del libro) como hoja nueva, con su
        formato, tamaños, ocultas, combinadas, inmovilizado y sus reglas de validación de datos (ya escritas como en
        este libro). Deshacer la elimina (y rehacer la recupera completa)."""
        live = self.live()
        if len(live) >= MAX_SHEETS:
            raise _limit("sheet.too_many", "El libro llegó al máximo de hojas.", limit=MAX_SHEETS)
        sheet = WorkbookSheet(
            id=uuid.uuid4(),
            workbook_id=self.wb.id,
            organization_id=self.wb.organization_id,
            position=0,
            name=self._unique_name(check_sheet_name(data.name)),
            color=data.color,
            hidden=data.hidden,
            row_count=data.row_count,
            col_count=data.col_count,
            frozen_rows=data.frozen_rows,
            frozen_cols=data.frozen_cols,
            col_widths=data.col_widths,
            row_heights=data.row_heights,
            hidden_rows=data.hidden_rows,
            hidden_cols=data.hidden_cols,
            merges=data.merges,
            page_setup=data.page_setup,
            outline=data.outline,
            watches=wt.inside(data.watches, data.row_count, data.col_count),
            objects=dw.inside(data.objects, data.row_count, data.col_count),
            validations=validations or [],
            cond_formats=cond_formats or [],
        )
        self.db.add(sheet)
        self.db.flush()
        self.sheets[sheet.id] = sheet
        position = min(max(position, 0), len(live))
        self._renumber([*live[:position], sheet, *live[position:]])
        states = [{"r": r, "c": c, "input": i, "value": v, "style": st} for (r, c), (i, v, st) in data.cells.items()]
        if states:
            self._write(sheet, states)
        self.refetch.add(sheet.id)
        self.recalc.reindex.add(sheet.id)
        if self.new_sheet is None:
            self.new_sheet = sheet.id
        self.inverse[0:0] = [{"type": "sheet_delete", "sheet": str(sheet.id)}]
        return sheet

    def add_names(self, items: list[dict[str, Any]]) -> list[str]:
        """Agrega nombres ya validados (de un archivo importado). Los que chocan con uno existente del mismo ámbito no
        se agregan y se devuelven. Deshacer deja los nombres como estaban."""
        before = [dict(x) for x in self.wb.names or []]
        taken = {_name_key(x) for x in before}
        added = [x for x in items if _name_key(x) not in taken]
        skipped = [str(x["name"]) for x in items if _name_key(x) in taken]
        if added:
            if len(before) + len(added) > MAX_NAMES:
                raise _limit("name.too_many", "El libro llegó al máximo de nombres.", limit=MAX_NAMES)
            self._set_names(before + added, {str(x["name"]) for x in added})
            self.inverse[0:0] = [{"type": "names_restore", "names": before}]
        return skipped

    def _copy_sheet_names(self, source: WorkbookSheet, copy: WorkbookSheet) -> None:
        """Como Excel: la copia de una hoja tiene sus propios nombres de hoja, que apuntan a la copia."""
        names = [dict(x) for x in self.wb.names or []]
        own = [x for x in names if x.get("scope") == str(source.id)]
        if not own:
            return
        if len(names) + len(own) > MAX_NAMES:
            raise _limit("name.too_many", "El libro llegó al máximo de nombres.", limit=MAX_NAMES)
        decimal = str(self.settings.get("decimal", "."))
        follow = rw.rename_sheet(source.name, copy.name)
        names += [{**x, "scope": str(copy.id), "formula": rw.rewrite(str(x["formula"]), decimal, follow)} for x in own]
        self._set_names(names, {str(x["name"]) for x in own})

    # ---- nombres definidos

    def _scope_id(self, scope: uuid.UUID | None) -> str | None:
        return str(self.sheet(scope).id) if scope else None

    def _set_names(self, names: list[dict[str, Any]], changed: set[str]) -> None:
        self.wb.names = sorted(names, key=lambda x: (str(x.get("name", "")).upper(), x.get("scope") or ""))
        self.recalc.names_changed |= {n.upper() for n in changed}

    def _op_name_put(self, op: NamePut) -> list[dict[str, Any]]:
        before = [dict(x) for x in self.wb.names or []]
        names = [dict(x) for x in before]
        scope = self._scope_id(op.scope)
        name = check_name(op.name)
        if name.upper() in self._table_names(names_too=False):
            raise ApiError(409, "table.name_taken", "Ya hay una tabla o un nombre definido que se llama así.")
        home = self.sheet(op.home).name if op.home else (self.sheet(op.scope).name if op.scope else self.live()[0].name)
        formula = qualify(op.formula, str(self.settings.get("decimal", ".")), home)
        # Sin `old_name` es un nombre nuevo (si ya existe, error, como en Excel); con él, se cambia ese nombre.
        old_key = (str(op.old_scope) if op.old_scope else None, op.old_name.strip().upper()) if op.old_name else None
        index = next((i for i, x in enumerate(names) if _name_key(x) == old_key), None)
        if any(i != index and _name_key(x) == (scope, name.upper()) for i, x in enumerate(names)):
            raise ApiError(409, "name.taken", "Ya hay un nombre igual con ese alcance.")
        item = {"name": name, "scope": scope, "formula": formula, "comment": (op.comment or "").strip() or None}
        if index is None:
            if op.old_name:
                raise ApiError(404, "name.not_found", "Ese nombre ya no existe.")
            if len(names) >= MAX_NAMES:
                raise _limit("name.too_many", "El libro llegó al máximo de nombres.", limit=MAX_NAMES)
            names.append(item)
            self._set_names(names, {name})
            return [{"type": "name_delete", "name": name, "scope": scope}]
        old = names[index]
        names[index] = item
        inverse: list[dict[str, Any]] = [
            {
                "type": "name_put",
                "name": old["name"],
                "scope": old.get("scope"),
                "formula": old["formula"],
                "comment": old.get("comment"),
                "old_name": name,
                "old_scope": scope,
                "update_formulas": False,  # las fórmulas vuelven con su propia inversa
            }
        ]
        if op.update_formulas and str(old["name"]) != name:
            if self._rename_in_definitions(names, index, old, name):
                inverse = [{"type": "names_restore", "names": before}]
            inverse += self._rename_in_formulas(old, name, before)
        self._set_names(names, {name, str(old["name"])})
        return inverse

    def _rename_in_definitions(self, names: list[dict[str, Any]], index: int, old: dict[str, Any], new: str) -> bool:
        """Renombrar: los otros nombres cuya definición usa el renombrado. Devuelve si cambió alguno."""
        decimal = str(self.settings.get("decimal", "."))
        changed = False
        for i, item in enumerate(names):
            if i == index or (old.get("scope") and item.get("scope") != old.get("scope")):
                continue
            text = rw.rename_name(str(item["formula"]), decimal, str(old["name"]), new)
            if text != item["formula"]:
                names[i] = {**item, "formula": text}
                changed = True
        return changed

    def _rename_in_formulas(self, old: dict[str, Any], new: str, before: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Renombrar: las fórmulas que usaban el nombre. Las de una hoja con un nombre propio igual no lo usaban."""
        upper = str(old["name"]).upper()
        scope = old.get("scope")
        shadowed = {x["scope"] for x in before if x.get("scope") and str(x["name"]).upper() == upper}
        users = [
            k for k in self.recalc.name_users({upper}) if (str(k[0]) == scope if scope else str(k[0]) not in shadowed)
        ]
        decimal = str(self.settings.get("decimal", "."))
        prev = self._rewrite_inputs(users, lambda _sheet: lambda text: rw.rename_name(text, decimal, upper, new))
        return [{"type": "restore_cells", "sheet": str(sid), "cells": cells} for sid, cells in prev.items()]

    def _op_name_delete(self, op: NameDelete) -> list[dict[str, Any]]:
        names = [dict(x) for x in self.wb.names or []]
        key = (str(op.scope) if op.scope else None, op.name.strip().upper())
        index = next((i for i, x in enumerate(names) if _name_key(x) == key), None)
        if index is None:
            raise ApiError(404, "name.not_found", "Ese nombre ya no existe.")
        old = names.pop(index)
        self._set_names(names, {str(old["name"])})
        return [
            {
                "type": "name_put",
                "name": old["name"],
                "scope": old.get("scope"),
                "formula": old["formula"],
                "comment": old.get("comment"),
            }
        ]

    def _op_names_restore(self, op: NamesRestore) -> list[dict[str, Any]]:
        before = [dict(x) for x in self.wb.names or []]
        names = []
        for n in op.names:
            if n.scope is not None:
                self.sheet(n.scope)
            names.append(
                {"name": n.name, "scope": str(n.scope) if n.scope else None, "formula": n.formula, "comment": n.comment}
            )
        changed = {str(x["name"]) for x in before} | {str(x["name"]) for x in names}
        self._set_names(names, changed)
        return [{"type": "names_restore", "names": before}]

    def _rewrite_names(self, adjust: Callable[[str], rw.Adjust], drop_scope: uuid.UUID | None = None) -> None:
        """Reescribe las definiciones de los nombres (como las fórmulas). Los de una hoja eliminada se quitan."""
        names = [dict(x) for x in self.wb.names or []]
        if not names:
            return
        decimal = str(self.settings.get("decimal", "."))
        out, changed = [], set()
        for item in names:
            if drop_scope is not None and item.get("scope") == str(drop_scope):
                changed.add(str(item["name"]))
                continue
            new = rw.rewrite(str(item["formula"]), decimal, adjust(""))  # sus referencias siempre llevan hoja
            if new != item["formula"]:
                changed.add(str(item["name"]))
                item = {**item, "formula": new}
            out.append(item)
        if changed:
            self._set_names(out, changed)

    def _op_recalc(self, op: RecalcOp) -> list[dict[str, Any]]:
        if op.scope == "all":
            self.recalc.everything = True
            self.wb.calc_version = CALC_VERSION
        else:
            rows = self.db.execute(
                text("SELECT sheet_id, row, col FROM sheet_formulas WHERE workbook_id = :wb AND volatile"),
                {"wb": self.wb.id},
            ).all()
            self.recalc.force.update((x.sheet_id, x.row, x.col) for x in rows)
        return []

    # ---- filtro (Datos → Filtrar)

    def _filter_of(self, sheet: WorkbookSheet) -> filtering.FilterState:
        state = filtering.load(sheet.auto_filter)
        if state is None:
            raise _limit("sheet.no_filter", "La hoja no tiene filtro.")
        return state

    def _save_filter(self, sheet: WorkbookSheet, state: filtering.FilterState | None) -> list[dict[str, Any]]:
        """Guarda el filtro de la hoja; la inversa es el que había (nada, si no cambió)."""
        new = filtering.dump(state)
        before = dict(sheet.auto_filter or {})
        if new == before:
            return []
        sheet.auto_filter = new
        return [{"type": "filter_restore", "sheet": str(sheet.id), "state": before or None}]

    def _refilter(self, sheet: WorkbookSheet, state: filtering.FilterState) -> None:
        """Vuelve a ver qué filas oculta el filtro; como Excel, antes lo alarga si hay datos nuevos justo debajo."""
        grown = filtering.extend_down(self.db, sheet, state.rect)
        spec = state.advanced
        if spec is not None:
            if spec.lost:
                raise _limit(
                    "sheet.criteria_lost",
                    "El rango de criterios de este filtro ya no existe. Vuelve a aplicarlo desde Datos → Avanzadas.",
                )
            crit_sheet = self._criteria_sheet(sheet, spec.criteria_sheet)
            crit = Rect.from_list(spec.criteria) if spec.criteria is not None else None
            if crit is not None and crit_sheet.id == sheet.id and grown.intersects(crit):
                grown = state.rect  # no se come los criterios que están justo debajo
            rows = self._passing(sheet, grown, crit_sheet, crit, spec.unique)
            state.range = grown.to_list()
            state.hidden = filtering.spans(r for r in range(grown.r0 + 1, grown.r1 + 1) if r not in rows)
            self.info["advanced"] = {"shown": len(rows), "total": grown.rows - 1}
            return
        state.range = grown.to_list()
        state.hidden = filtering.hidden_rows(self.db, sheet, state, filtering.full(self.settings))

    def _op_filter(self, op: FilterSet) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        if op.range is None:
            return self._save_filter(sheet, None)
        rect = self._rect(sheet, op.range)
        if rect.area == 1:
            rect = sorting.current_region(self.db, sheet, rect)
        elif rect.rows == 1:  # solo los títulos: el filtro baja hasta donde llegan los datos
            region = sorting.current_region(self.db, sheet, rect)
            rect = Rect(rect.r0, rect.c0, max(rect.r0, region.r1), rect.c1)
        used = sorting.trim(self.db, sheet, rect)
        if used is None:
            raise _limit("sheet.filter_empty", "Selecciona una celda de un rango con datos para filtrar.")
        if any(t.rect.intersects(used) for t in tbl.load(sheet.tables)):
            raise _limit("sheet.filter_table", "El filtro de la hoja no puede encimarse con una tabla.")
        if used.rows - 1 > filtering.MAX_LINES:
            raise _limit(
                "sheet.range_too_large", "El rango es demasiado grande para filtrar.", limit=filtering.MAX_LINES
            )
        return self._save_filter(sheet, filtering.FilterState(range=used.to_list()))

    def _op_filter_column(self, op: FilterColumn) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        if op.table is not None:
            table = self._filtered_table(sheet, op.table)
            if not table.range[1] <= op.col <= table.range[3]:
                raise _limit("sheet.filter_column", "Esa columna no está en el filtro.", col=op.col)
            columns = dict(table.autofilter.columns)
            if op.criteria is None:
                columns.pop(str(op.col), None)
            else:
                columns[str(op.col)] = op.criteria
            return self._set_table_filter(sheet, table.id, self._refiltered(sheet, table, columns))
        state = self._filter_of(sheet)
        if state.advanced is not None:
            raise _limit("sheet.filter_advanced", "Es un filtro avanzado: cámbialo en Datos → Avanzadas o bórralo.")
        if not state.range[1] <= op.col <= state.range[3]:
            raise _limit("sheet.filter_column", "Esa columna no está en el filtro.", col=op.col)
        if op.criteria is None:
            state.columns.pop(str(op.col), None)
        else:
            state.columns[str(op.col)] = op.criteria
        self._refilter(sheet, state)
        return self._save_filter(sheet, state)

    def _op_filter_apply(self, op: FilterApply) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        if op.table is not None:
            table = self._filtered_table(sheet, op.table)
            columns = {} if op.clear else dict(table.autofilter.columns)
            return self._set_table_filter(sheet, table.id, self._refiltered(sheet, table, columns))
        state = self._filter_of(sheet)
        if op.clear and state.advanced is not None:  # «Borrar» un filtro avanzado lo quita (como Excel: se ve todo)
            return self._save_filter(sheet, None)
        if op.clear:
            state.columns, state.hidden = {}, []
        else:
            self._refilter(sheet, state)
        return self._save_filter(sheet, state)

    def _op_filter_restore(self, op: FilterRestore) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        if op.state is not None and (op.state.range[2] >= sheet.row_count or op.state.range[3] >= sheet.col_count):
            raise _limit("sheet.invalid_range", "El filtro queda fuera de la hoja.")
        return self._save_filter(sheet, op.state)

    # ---- filtro avanzado (Datos → Avanzadas)

    def _criteria_sheet(self, sheet: WorkbookSheet, sheet_id: str | uuid.UUID | None) -> WorkbookSheet:
        """La hoja de los criterios (None: la del filtro). Si se eliminó, los criterios ya no existen."""
        if sheet_id is None:
            return sheet
        try:
            return self.sheet(uuid.UUID(str(sheet_id)))
        except (ApiError, ValueError) as e:
            raise _limit(
                "sheet.criteria_lost",
                "El rango de criterios de este filtro ya no existe. Vuelve a aplicarlo desde Datos → Avanzadas.",
            ) from e

    def _passing(
        self,
        sheet: WorkbookSheet,
        lst: Rect,
        crit_sheet: WorkbookSheet,
        crit: Rect | None,
        unique: bool,
        unique_cols: list[int] | None = None,
    ) -> set[int]:
        """Las filas de datos de la lista que pasan el filtro avanzado (con el motor de fórmulas)."""
        rc = self.recalc
        try:
            rows = af.passing_rows(rc, sheet, _box(lst), crit_sheet, _box(crit) if crit else None, unique, unique_cols)
        except af.CriteriaError as e:
            raise _limit(e.code, e.message, **e.extra) from e
        except xl.XlError as e:
            raise _limit("sheet.range_too_large", "El rango es demasiado grande para filtrar.") from e
        finally:
            rc.areas.clear()  # lo leído aquí no debe quedar para el recálculo del lote (puede cambiar después)
        return set(rows)

    def _list_range(self, sheet: WorkbookSheet, v: list[int]) -> Rect:
        """El rango de la lista: el que se dio sin filas ni columnas vacías al final (una sola celda: el bloque de
        datos que la rodea). Necesita títulos y, para filtrar, que no sea gigantesco."""
        rect = self._rect(sheet, v)
        if rect.area == 1:
            rect = sorting.current_region(self.db, sheet, rect)
        used = sorting.trim(self.db, sheet, rect)
        if used is None:
            raise _limit("sheet.filter_empty", "Selecciona una celda de un rango con datos para filtrar.")
        if used.rows - 1 > filtering.MAX_LINES:
            raise _limit(
                "sheet.range_too_large", "El rango es demasiado grande para filtrar.", limit=filtering.MAX_LINES
            )
        return used

    def _op_advanced_filter(self, op: AdvancedFilter) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        src = self.sheet(op.list_sheet) if op.list_sheet is not None else sheet
        lst = self._list_range(src, op.range)
        crit_sheet = self.sheet(op.criteria_sheet) if op.criteria_sheet is not None else sheet
        crit = None
        if op.criteria is not None:
            try:
                crit = Rect.from_list(op.criteria)
            except ValueError as e:
                raise _limit("sheet.invalid_range", str(e)) from e
            if crit.rows > filtering.MAX_CRITERIA_ROWS or crit.cols > filtering.MAX_CRITERIA_COLS:
                raise _limit(
                    "sheet.criteria_too_large",
                    "El rango de criterios es demasiado grande (hasta 100 filas de condiciones y 100 columnas).",
                )
            if crit.r1 >= crit_sheet.row_count or crit.c1 >= crit_sheet.col_count:
                raise _limit("sheet.invalid_range", "El rango de criterios queda fuera de la hoja.")
            if crit_sheet.id == src.id and crit.intersects(lst):
                raise _limit("sheet.criteria_overlap", "El rango de criterios no puede encimarse con la lista.")
        if op.action == "copy":
            return self._extract(op, sheet, src, lst, crit_sheet, crit)
        if any(t.rect.intersects(lst) for t in tbl.load(sheet.tables)):
            raise _limit("sheet.filter_table", "El filtro de la hoja no puede encimarse con una tabla.")
        rows = self._passing(sheet, lst, crit_sheet, crit, op.unique)
        spec = filtering.AdvancedSpec(
            criteria=crit.to_list() if crit is not None else None,
            criteria_sheet=None if crit_sheet.id == sheet.id else str(crit_sheet.id),
            unique=op.unique,
        )
        hidden = filtering.spans(r for r in range(lst.r0 + 1, lst.r1 + 1) if r not in rows)
        self.info["advanced"] = {"shown": len(rows), "total": lst.rows - 1}
        return self._save_filter(sheet, filtering.FilterState(range=lst.to_list(), hidden=hidden, advanced=spec))

    def _extract(
        self,
        op: AdvancedFilter,
        sheet: WorkbookSheet,
        src: WorkbookSheet,
        lst: Rect,
        crit_sheet: WorkbookSheet,
        crit: Rect | None,
    ) -> list[dict[str, Any]]:
        """«Copiar a otro lugar»: las filas que pasan, con las columnas que piden los títulos del destino."""
        assert op.copy_to is not None
        try:
            target = Rect.from_list(op.copy_to)
        except ValueError as e:
            raise _limit("sheet.invalid_range", str(e)) from e
        if sheet.id == src.id and target.intersects(lst):
            raise _limit("sheet.extract_overlap", "El destino no puede encimarse con la lista.")
        settings = self.recalc.settings
        heads = [af.label_key(v, settings) for v in af.headers_of(self.recalc, src, _box(lst))]
        self.recalc.areas.clear()
        index: dict[str, int] = {}
        for j, h in enumerate(heads):
            if h:
                index.setdefault(h, j)
        if target.area == 1:  # una celda con un título: los títulos seguidos a su derecha (el resultado anterior)
            end = min(sheet.col_count - 1, target.c0 + MAX_COLS - 1)
            found = self._cells_in(sheet, Rect(target.r0, target.c0, target.r0, end), limit=MAX_COLS)
            filled = {x.col for x in found if x.input is not None}
            width = 0
            while target.c0 + width in filled:
                width += 1
            width = max(width, 1)
        else:
            width = target.cols
        labels_row = {
            x.col - target.c0: x
            for x in self._cells_in(sheet, Rect(target.r0, target.c0, target.r0, target.c0 + width - 1))
            if x.input is not None
        }
        with_header = not labels_row
        if with_header:  # sin títulos en el destino: todas las columnas, con sus títulos
            cols = list(range(lst.cols))
        else:
            cols = []
            for j in range(width):
                x = labels_row.get(j)
                key = af.label_key(xl.from_typed(x.value), settings) if x is not None else ""
                if key not in index:
                    raise _limit(
                        "sheet.extract_label",
                        "Un título del destino no es una columna de la lista. Escríbelo igual que en la lista.",
                        label=key[:60],
                    )
                cols.append(index[key])
        rows = sorted(self._passing(src, lst, crit_sheet, crit, op.unique, cols if op.unique else None))
        dst = Rect(target.r0, target.c0, target.r0 + len(rows), target.c0 + len(cols) - 1)
        if dst.r1 >= MAX_ROWS or dst.c1 >= MAX_COLS:
            raise _limit("sheet.too_big", "La hoja llegaría al máximo de filas o columnas.")
        if target.rows > 1 and len(rows) > target.rows - 1:
            raise _limit(
                "sheet.extract_full",
                "El resultado no cabe en el destino. Elige solo la fila de títulos (o una celda) para que use las "
                "filas que hagan falta.",
                needed=len(rows) + 1,
            )
        if sheet.id == src.id and dst.intersects(lst):
            raise _limit("sheet.extract_overlap", "El destino no puede encimarse con la lista.")
        if crit is not None and sheet.id == crit_sheet.id and dst.intersects(crit):
            raise _limit("sheet.extract_overlap", "El destino no puede encimarse con el rango de criterios.")
        # Lo que se limpia: las filas de abajo del destino (si es de varias filas) o el resultado anterior (las filas
        # con datos que siguen a los títulos, sin filas vacías de por medio).
        last = target.r1 if target.rows > 1 else self._block_end(sheet, dst)
        area = Rect(dst.r0 + (0 if with_header else 1), dst.c0, max(dst.r1, last), dst.c1)
        if any(t.rect.intersects(area) for t in tbl.load(sheet.tables)):
            raise _limit("sheet.extract_table", "El destino no puede encimarse con una tabla.")
        self._budget(area.area)
        before = {(x.row, x.col): x for x in self._cells_in(sheet, area)}
        if not op.overwrite and any(x.input is not None for x in before.values()):
            raise _limit(
                "sheet.extract_not_empty",
                "El destino tiene datos que se reemplazarán.",
                range=area.to_list(),
            )
        source_rows = ([lst.r0] if with_header else []) + rows
        source = {
            (x.row, x.col): x
            for r0, r1 in filtering.spans(source_rows)
            for x in self._cells_in(src, Rect(r0, lst.c0, r1, lst.c1))
        }
        decimal, dmy = self.settings.get("decimal", "."), self.settings.get("dmy", True)
        states, prev = [], []
        for r, c in area.cells():
            k = r - dst.r0 - (0 if with_header else 1)
            j = c - dst.c0
            x = source.get((source_rows[k], lst.c0 + cols[j])) if 0 <= k < len(source_rows) else None
            raw = x.input if x is not None else None
            if x is not None and raw is not None and fx.is_formula(raw):  # las fórmulas se copian como su resultado
                state = self._state(r, c, values.value_to_input(x.value, decimal=decimal, dmy=dmy), x.style, auto=False)
            elif x is None and (old := before.get((r, c))) is not None:  # más allá del resultado: se borra el contenido
                state = {"r": r, "c": c, "input": None, "value": None, "style": old.style if k >= 0 else None}
            else:
                state = {"r": r, "c": c, "input": raw, "value": x.value if x else None, "style": x.style if x else None}
            states.append(state)
            prev.append(self._prev(r, c, before.get((r, c))))
        self._write(sheet, states)
        self.info["advanced"] = {"shown": len(rows), "total": lst.rows - 1, "range": dst.to_list()}
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}]

    def _block_end(self, sheet: WorkbookSheet, dst: Rect) -> int:
        """La última fila del bloque con datos que sigue a los títulos del destino (el resultado de la vez anterior)."""
        last = min(sheet.row_count - 1, dst.r0 + filtering.MAX_LINES)
        rows = self.db.execute(
            text(
                "SELECT DISTINCT row FROM sheet_cells WHERE sheet_id = :s AND col BETWEEN :c0 AND :c1 "
                "AND row > :r0 AND row <= :last AND input IS NOT NULL ORDER BY row"
            ),
            {"s": sheet.id, "c0": dst.c0, "c1": dst.c1, "r0": dst.r0, "last": last},
        ).scalars()
        end = dst.r0
        for row in rows:
            if row != end + 1:
                break
            end = row
        return end

    # ---- filtro de una tabla (los botones de sus encabezados)

    def _filtered_table(self, sheet: WorkbookSheet, table_id: str) -> tbl.Table:
        table = self._table(sheet, table_id)
        if not table.filters:
            raise _limit("sheet.table_no_filter", "La tabla no tiene botones de filtro.", table=table.name)
        return table

    def _refiltered(self, sheet: WorkbookSheet, table: tbl.Table, columns: dict[str, Any]) -> tbl.TableFilter:
        """El filtro de la tabla con esos criterios y las filas de datos que ocultan con los datos de ahora."""
        if not columns:
            return tbl.TableFilter()
        if table.data.rows > filtering.MAX_LINES:
            raise _limit(
                "sheet.range_too_large", "La tabla es demasiado grande para filtrar.", limit=filtering.MAX_LINES
            )
        state = table.filter_state()
        state.columns = columns
        hidden = filtering.hidden_rows(self.db, sheet, state, filtering.full(self.settings))
        return tbl.TableFilter(columns=columns, hidden=hidden)

    def _set_table_filter(
        self, sheet: WorkbookSheet, table_id: str, autofilter: tbl.TableFilter
    ) -> list[dict[str, Any]]:
        """Guarda el filtro de una tabla; la inversa es el que tenía (nada, si no cambió)."""
        items = tbl.load(sheet.tables)
        i = tbl.find(items, table_id)
        before = items[i].autofilter.model_dump(mode="json")
        after = autofilter.model_dump(mode="json")
        if after == before:
            return []
        try:
            items[i] = tbl.Table.model_validate({**items[i].model_dump(mode="json"), "autofilter": after})
        except ValidationError as e:
            raise _limit("sheet.invalid_range", "El filtro queda fuera de la tabla.") from e
        tbl.check_limits(items)
        sheet.tables = tbl.dump(items)
        return [{"type": "table_filter_restore", "sheet": str(sheet.id), "id": table_id, "autofilter": before}]

    def _op_table_filter_restore(self, op: TableFilterRestore) -> list[dict[str, Any]]:
        return self._set_table_filter(self.sheet(op.sheet), op.id, op.autofilter)

    def _refilter_tables(self, sheet: WorkbookSheet, ids: list[str]) -> None:
        """Vuelve a ver qué filas ocultan los filtros de esas tablas (sin inversa: quien llama ya guardó las tablas de
        antes)."""
        for table_id in ids:
            table = self._table(sheet, table_id)
            self._put_table(
                sheet,
                table.model_copy(update={"autofilter": self._refiltered(sheet, table, dict(table.autofilter.columns))}),
            )

    # ---- validación de datos (Datos → Validación de datos)

    def _save_validations(self, sheet: WorkbookSheet, rules: list[validation.Rule]) -> list[dict[str, Any]]:
        """Guarda las reglas de la hoja; la inversa son las que había (nada, si no cambiaron)."""
        new = validation.dump(rules)
        before = [dict(x) for x in sheet.validations or []]
        if new == before:
            return []
        validation.check_limits(rules)
        sheet.validations = new
        return [{"type": "validation_restore", "sheet": str(sheet.id), "rules": before}]

    def _rewrite_validations(
        self, adjust: Callable[[WorkbookSheet], rw.Adjust], skip: uuid.UUID | None = None
    ) -> list[dict[str, Any]]:
        """Ajusta las fórmulas de las reglas de validación de las hojas, como las de las celdas (hojas renombradas o
        eliminadas, filas insertadas en otra hoja…). Devuelve cómo deshacerlo."""
        decimal = str(self.settings.get("decimal", "."))
        inverse: list[dict[str, Any]] = []
        for sheet in self.live():
            if sheet.id != skip and sheet.validations:
                rules = ranged.rewrite(validation.load(sheet.validations), adjust(sheet), decimal)
                inverse += self._save_validations(sheet, rules)
        return inverse

    def _op_validation(self, op: ValidationSet) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        try:
            cells = [Rect.from_list(x) for x in op.ranges]  # sin recortar: una columna completa vale completa
        except ValueError as e:
            raise _limit("sheet.invalid_range", str(e)) from e
        at = (op.at[0], op.at[1]) if op.at else (cells[0].r0, cells[0].c0)
        decimal, dmy = str(self.settings.get("decimal", ".")), bool(self.settings.get("dmy", True))
        spec = validation.clean(op.rule, decimal, dmy) if op.rule is not None else None
        rules = validation.assign(validation.load(sheet.validations), cells, spec, at, decimal)
        return self._save_validations(sheet, rules)

    def _op_validation_restore(self, op: ValidationRestore) -> list[dict[str, Any]]:
        return self._save_validations(self.sheet(op.sheet), list(op.rules))

    def _copy_validations(
        self,
        op: CopyRange,
        src_sheet: WorkbookSheet,
        dst_sheet: WorkbookSheet,
        src: Rect,
        dst: Rect,
        h: int,
        w: int,
        source: list[validation.Rule],
    ) -> list[dict[str, Any]]:
        """Como Excel, pegar todo pega también la validación de las celdas copiadas (rellenar extiende la regla) y las
        celdas pegadas que no tenían regla se quedan sin la suya. Al mover, el origen pierde su validación y las
        fórmulas de la regla siguen apuntando a las mismas celdas (como al mover una fórmula)."""
        decimal = str(self.settings.get("decimal", "."))
        pieces = [
            (rule, Rect(max(x.r0, src.r0), max(x.c0, src.c0), min(x.r1, src.r1), min(x.c1, src.c1)))
            for rule in source
            for x in ranged.rects(rule)
            if x.intersects(src)
        ]
        target = validation.load(dst_sheet.validations)
        if not pieces and not any(x.intersects(dst) for rule in target for x in ranged.rects(rule)):
            return []
        inverse: list[dict[str, Any]] = []
        if op.cut:
            left = ranged.clear(validation.load(src_sheet.validations), [src], decimal)
            if src_sheet.id == dst_sheet.id:
                target = left
            else:
                inverse += self._save_validations(src_sheet, left)
        target = ranged.clear(target, [dst], decimal)
        dr, dc = dst.r0 - src.r0, dst.c0 - src.c0
        follow = rw.relocate(src_sheet.name, dst_sheet.name, src, dr, dc)
        for tr in range(0, dst.rows, h):
            for tc in range(0, dst.cols, w):
                for rule, x in pieces:
                    a0, b0, a1, b1 = x.r0 - src.r0, x.c0 - src.c0, x.r1 - src.r0, x.c1 - src.c0
                    if op.transpose:
                        a0, b0, a1, b1 = b0, a0, b1, a1
                    r0, c0 = dst.r0 + tr + a0, dst.c0 + tc + b0
                    if r0 > dst.r1 or c0 > dst.c1:
                        continue
                    cells = Rect(r0, c0, min(dst.r0 + tr + a1, dst.r1), min(dst.c0 + tc + b1, dst.c1))
                    if op.cut:  # la regla vista desde su celda de origen, con las referencias de una fórmula movida
                        here = ranged.with_ranges(rule, [x], decimal)
                        assert here is not None
                        placed = ranged.rewrite([here], follow, decimal)[0]
                        placed = placed.model_copy(update={"ranges": [cells.to_list()]})
                    else:  # copiar: la regla se extiende a las celdas pegadas
                        copied = ranged.with_ranges(rule, [cells], decimal)
                        assert copied is not None
                        placed = copied
                    target = validation.add(target, placed, decimal)
        return inverse + self._save_validations(dst_sheet, target)

    # ---- tablas (Insertar → Tabla, Inicio → Dar formato como tabla)

    def _save_tables(self, sheet: WorkbookSheet, items: list[tbl.Table]) -> list[dict[str, Any]]:
        """Guarda las tablas de la hoja; la inversa son las que había (nada, si no cambiaron)."""
        new = tbl.dump(items)
        before = tbl.dump(tbl.load(sheet.tables))
        if new == before:
            return []
        tbl.check_limits(items)
        sheet.tables = new
        return [{"type": "table_restore", "sheet": str(sheet.id), "tables": before}]

    def _table(self, sheet: WorkbookSheet, table_id: str) -> tbl.Table:
        items = tbl.load(sheet.tables)
        return items[tbl.find(items, table_id)]

    def _put_table(self, sheet: WorkbookSheet, table: tbl.Table) -> None:
        """Cambia una tabla de la hoja (sin inversa: la operación guarda las tablas de antes)."""
        items = tbl.load(sheet.tables)
        items[tbl.find(items, table.id)] = tbl.Table.model_validate(table.model_dump())
        tbl.check_limits(items)
        sheet.tables = tbl.dump(items)

    def _table_names(
        self,
        exclude: tuple[uuid.UUID, str] | None = None,
        *,
        names_too: bool = True,
        skip_sheet: uuid.UUID | None = None,
    ) -> set[str]:
        """Los nombres ocupados en el libro, en mayúsculas: los de las tablas (menos `exclude`, hoja e id, y las de
        `skip_sheet`) y, con `names_too`, los nombres definidos: comparten el mismo espacio, como en Excel."""
        taken = {str(x.get("name", "")).upper() for x in self.wb.names or []} if names_too else set()
        for s in self.live():
            if s.id == skip_sheet:
                continue
            for t in tbl.load(s.tables):
                if exclude is None or (s.id, t.id) != exclude:
                    taken.add(t.name.upper())
        return taken

    def taken_table_names(self) -> set[str]:
        """Los nombres que una tabla nueva no puede usar (tablas y nombres definidos del libro), en mayúsculas."""
        return self._table_names()

    def _table_name(self, wanted: str | None, exclude: tuple[uuid.UUID, str] | None = None) -> str:
        taken = self._table_names(exclude)
        if not wanted:
            return tbl.default_name(tbl.words(self.settings)[0], taken)
        name = check_name(wanted)
        if name.upper() in taken:
            raise ApiError(409, "table.name_taken", "Ya hay una tabla o un nombre definido que se llama así.")
        return name

    def _rename_clashing_tables(self, sheet: WorkbookSheet) -> None:
        """Las tablas de una hoja que vuelve (restaurada o copiada) cuyo nombre ya se usa llevan otro («Ventas_2»)."""
        items = tbl.load(sheet.tables)
        if not items:
            return
        taken = self._table_names(skip_sheet=sheet.id)
        renamed = []
        for t in items:
            name = t.name if t.name.upper() not in taken else tbl.copy_name(t.name, taken)
            taken.add(name.upper())
            renamed.append(t.model_copy(update={"name": name}))
        sheet.tables = tbl.dump(renamed)

    def adopt_tables(self, sheet: WorkbookSheet, items: list[dict[str, Any]], report: Any) -> list[str]:
        """Tablas leídas de un archivo (`files.model.SheetData.tables`, ya con nombres libres en el libro), con las
        celdas de la hoja ya escritas. Se revisan como una tabla creada aquí (forma, nombre, que no se encime con otra
        tabla, con celdas combinadas ni con el filtro de la hoja, límites); la que no cumple se informa y queda como
        celdas normales. Los encabezados quedan como texto fijo con el nombre de su columna y cada columna recuerda
        lo que muestra su fila de totales. Devuelve los nombres de las que no se pudieron guardar."""
        word = tbl.words(self.settings)[1]
        skipped: list[str] = []
        for raw in items:
            name = str(raw.get("name") or "")
            try:
                table = tbl.Table.model_validate({**raw, "id": tbl.new_id(), "name": check_name(name)})
                self._table_place(sheet, table.rect)
                if table.header:
                    r0, c0, _, c1 = table.range
                    heads = self._cells_at(sheet, [(r0, c) for c in range(c0, c1 + 1)])
                    texts: list[str | None] = [
                        self._cell_text(sheet, r0, c, heads.get((r0, c))) or table.columns[c - c0].name
                        for c in range(c0, c1 + 1)
                    ]
                    names = tbl.column_names(texts, word)
                    columns = [col.model_copy(update={"name": n}) for col, n in zip(table.columns, names, strict=True)]
                    table = table.model_copy(update={"columns": columns})
                items_now = [*tbl.load(sheet.tables), table]
                tbl.check_limits(items_now)
            except (ApiError, ValidationError, ValueError):
                report.warn("tables_invalid", sheet.name, item=name[:40] or None)
                skipped.append(name)
                continue
            sheet.tables = tbl.dump(items_now)
            self._header_cells(sheet, table)
            if table.totals:
                self._put_table(sheet, self._sync_totals(sheet, table))
        if sheet.tables:
            self._mark_table_changes()
        return skipped

    def _pivot_ids(self) -> set[str]:
        return {str(p["id"]) for s in self.live() for p in pv.load(s.pivots)}

    def adopt_pivots(self, sheet: WorkbookSheet, items: list[dict[str, Any]], report: Any) -> None:
        """Tablas dinámicas leídas de un archivo (`files.model.SheetData.pivots`), con las celdas del libro ya escritas
        y calculadas: cada una se vuelve a calcular con los datos de su origen, en el lugar donde estaba (sus celdas
        traen los valores del archivo y se reemplazan). La que no se puede reproducir igual (un campo que no está en el
        origen, un agrupamiento que no va con los datos, un origen que ya no existe, una que se encima con una tabla o
        con celdas combinadas) se informa y queda con los valores del archivo, como celdas normales."""
        spanish = str(self.settings.get("locale") or "es").lower().startswith("es")
        for raw in items:
            name = str(raw.get("name") or "")
            existing = pv.load(sheet.pivots)
            taken = {x["name"].casefold() for x in existing}
            try:
                if len(existing) >= pv.MAX_PIVOTS:
                    raise _limit("sheet.pivot_limit", f"Cada hoja puede tener hasta {pv.MAX_PIVOTS} tablas dinámicas.")
                final = name if name and name.casefold() not in taken else pv.next_name(taken, spanish)
                # el identificador que trae del archivo (el de sus segmentaciones) o uno nuevo
                pid = raw.get("id") if isinstance(raw.get("id"), str) and raw["id"] not in self._pivot_ids() else None
                p = pv.validate({**raw, "id": pid or tbl.new_id(), "name": final})
                self._render_pivot(sheet, p, True, True, None)
            except (ApiError, ValueError):
                report.warn("pivots", sheet.name, item=name[:40] or None)
                continue
            sheet.pivots = pv.dump([*existing, p])

    def _table_place(self, sheet: WorkbookSheet, rect: Rect, exclude: str | None = None) -> None:
        """Una tabla no se encima con otra, con celdas combinadas ni con el filtro de la hoja."""
        if any(t.id != exclude and t.rect.intersects(rect) for t in tbl.load(sheet.tables)):
            raise _limit("sheet.table_overlap", "Una tabla no puede encimarse con otra tabla.")
        if any((b := pv.rect(p)) is not None and rect.intersects(Rect(*b)) for p in pv.load(sheet.pivots)):
            raise _limit("sheet.table_pivot", "Una tabla no puede encimarse con una tabla dinámica.")
        if any(rect.intersects(Rect(*m)) for m in sheet.merges or []):
            raise _limit("sheet.table_merged", "Una tabla no puede tener celdas combinadas. Sepáralas primero.")
        state = filtering.load(sheet.auto_filter)
        if state is not None and rect.intersects(Rect(*state.range)):
            raise _limit(
                "sheet.table_filter", "Ese rango tiene el filtro de la hoja. Quítalo primero (Datos → Filtrar)."
            )

    def _free_row(self, sheet: WorkbookSheet, r: int, c0: int, c1: int, exclude: str) -> bool:
        """Si la fila `r` (en esas columnas) puede ser la fila de encabezados o de totales de la tabla: dentro de la
        hoja (o justo después de su final: la hoja crece), sin nada escrito, sin otra tabla, sin celdas combinadas y
        sin el filtro de la hoja."""
        if not 0 <= r < MAX_ROWS:
            return False
        rect = Rect(r, c0, r, c1)
        try:
            self._table_place(sheet, rect, exclude)
        except ApiError:
            return False
        return not any(x.input is not None for x in self._cells_in(sheet, rect))

    def _text_input(self, text_value: str) -> str:
        """Lo que se escribe en una celda para que quede ese texto tal cual (con «'» si parecería número, fecha…)."""
        decimal, dmy = self.settings.get("decimal", "."), self.settings.get("dmy", True)
        parsed = values.parse_input(text_value, decimal=decimal, dmy=dmy)
        return text_value if parsed.value == {"t": "s", "v": text_value} and not parsed.formula else f"'{text_value}"

    def _cell_text(self, sheet: WorkbookSheet, r: int, c: int, row: Any) -> str | None:
        """El texto que se ve en una celda (para el nombre de una columna). Una fórmula se calcula aquí mismo: en un
        encabezado se convierte en su valor, como en Excel."""
        if row is None or row.input is None:
            return None
        value = row.value
        if fx.is_formula(row.input):
            node = self.recalc.parse(row.input)
            self.recalc.prepare()
            result = xl.XlError(fx.PARSE_ERROR) if node is None else self.recalc.evaluator(sheet.id, r, c).calc(node)
            value = xl.to_typed(result)
        if value is None:
            return None
        return display.display(value, (row.style or {}).get("nf"), filtering.full(self.settings))

    def _header_cells(
        self, sheet: WorkbookSheet, table: tbl.Table, cols: list[int] | None = None
    ) -> list[dict[str, Any]]:
        """Escribe en la fila de encabezados el nombre de cada columna (de las columnas `cols`, o de todas), con el
        formato que ya tenían esas celdas. Devuelve la inversa."""
        if not table.header:
            return []
        r0, c0, _, c1 = table.range
        targets = list(range(c0, c1 + 1)) if cols is None else cols
        old = self._cells_at(sheet, [(r0, c) for c in targets])
        states, prev = [], []
        for c in targets:
            want = self._text_input(table.columns[c - c0].name)
            row = old.get((r0, c))
            if row is not None and row.input == want:
                continue
            states.append(self._state(r0, c, want, row.style if row else None, auto=False))
            prev.append(self._prev(r0, c, row))
        if not states:
            return []
        self._write(sheet, states)
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}]

    def _clear_row(self, sheet: WorkbookSheet, r: int, c0: int, c1: int) -> list[dict[str, Any]]:
        """Vacía lo escrito en esas celdas (su formato se queda). Devuelve la inversa."""
        rows = [x for x in self._cells_in(sheet, Rect(r, c0, r, c1)) if x.input is not None]
        if not rows:
            return []
        self._write(sheet, [self._state(x.row, x.col, None, x.style, auto=False) for x in rows])
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": [self._prev(x.row, x.col, x) for x in rows]}]

    def _op_table_add(self, op: TableAdd) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        rect = self._rect(sheet, op.range)
        name = self._table_name(op.name)
        before = tbl.dump(tbl.load(sheet.tables))
        self._table_place(sheet, rect)
        inverse: list[dict[str, Any]] = []
        if not op.header:
            # Como Excel: sin encabezados se inserta una fila para ellos y las celdas de la tabla bajan una fila.
            inverse = self._dims(sheet, "row", rect.r0, 1, True, (rect.c0, rect.c1))
            rect = Rect(rect.r0, rect.c0, rect.r1 + 1, rect.c1)
        elif rect.rows == 1:
            # Solo los encabezados: la tabla lleva también la fila de abajo (su primera fila de datos), como Excel.
            if rect.r1 + 1 >= MAX_ROWS:
                raise _limit("sheet.too_big", "La hoja llegaría al máximo de filas o columnas.")
            rect = Rect(rect.r0, rect.c0, rect.r1 + 1, rect.c1)
            self._table_place(sheet, rect)
            self._fit_grid(sheet, rect.r1, rect.c1)
        heads = self._cells_at(sheet, [(rect.r0, c) for c in range(rect.c0, rect.c1 + 1)]) if op.header else {}
        texts = [self._cell_text(sheet, rect.r0, c, heads.get((rect.r0, c))) for c in range(rect.c0, rect.c1 + 1)]
        names = tbl.column_names(texts, tbl.words(self.settings)[1])
        table = tbl.Table(
            id=tbl.new_id(),
            name=name,
            range=rect.to_list(),
            style=op.style,
            columns=[tbl.Column(name=n) for n in names],
        )
        items = [*tbl.load(sheet.tables), table]
        tbl.check_limits(items)
        written = self._header_cells(sheet, table)
        sheet.tables = tbl.dump(items)
        self.info["table"] = {"id": table.id, "name": table.name}
        return [*written, *inverse, {"type": "table_restore", "sheet": str(sheet.id), "tables": before}]

    def _op_table_update(self, op: TableUpdate) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        before = tbl.dump(tbl.load(sheet.tables))
        table = self._table(sheet, op.id)
        changes: dict[str, Any] = {}
        if op.name is not None and op.name.strip() != table.name:
            changes["name"] = self._table_name(op.name, exclude=(sheet.id, table.id))
        if "style" in op.model_fields_set:
            changes["style"] = op.style
        for key in ("banded_rows", "banded_cols", "first_col", "last_col", "filter_button"):
            if getattr(op, key) is not None:
                changes[key] = getattr(op, key)
        if changes.get("filter_button") is False:  # sin botones no hay filtro: vuelven a verse sus filas (como Excel)
            changes["autofilter"] = tbl.TableFilter()
        if changes:
            self._put_table(sheet, table.model_copy(update=changes))
        # Las partes que mueven celdas van después; deshacer las regresa y al final deja las tablas como estaban.
        inverse: list[dict[str, Any]] = []
        if "name" in changes:
            inverse = self._rename_table_refs(table.name, changes["name"])
        if op.range is not None:
            inverse = [*self._resize_table(sheet, op.id, op.range), *inverse]
        if op.header is not None and op.header != self._table(sheet, op.id).header:
            inverse = [*self._table_header(sheet, op.id, op.header), *inverse]
        if op.totals is not None and op.totals != self._table(sheet, op.id).totals:
            inverse = [*self._table_totals(sheet, op.id, op.totals), *inverse]
        if not inverse and tbl.dump(tbl.load(sheet.tables)) == before:
            return []
        return [*inverse, {"type": "table_restore", "sheet": str(sheet.id), "tables": before}]

    def _resize_table(self, sheet: WorkbookSheet, table_id: str, new_range: list[int]) -> list[dict[str, Any]]:
        """Cambiar el tamaño de la tabla, como en Excel: los encabezados se quedan en su fila y el rango nuevo toca
        el anterior. Las columnas nuevas toman su nombre del encabezado (o «Columna4»…)."""
        table = self._table(sheet, table_id)
        rect = self._rect(sheet, new_range)
        if table.totals:
            raise _limit(
                "sheet.table_resize_totals", "Quita primero la fila de totales para cambiar el tamaño de la tabla."
            )
        if (table.header and rect.r0 != table.range[0]) or not rect.intersects(table.rect):
            raise _limit(
                "sheet.table_resize",
                "Los encabezados deben quedarse en la misma fila y el rango nuevo debe incluir parte de la tabla.",
            )
        if rect.rows - int(table.header) < 1:
            raise _limit("sheet.table_empty", "Una tabla necesita al menos una fila de datos.", table=table.name)
        self._table_place(sheet, rect, exclude=table.id)
        old = {table.range[1] + i: col for i, col in enumerate(table.columns)}
        added = [c for c in range(rect.c0, rect.c1 + 1) if c not in old]
        heads = self._cells_at(sheet, [(rect.r0, c) for c in added]) if table.header else {}
        texts = [self._cell_text(sheet, rect.r0, c, heads.get((rect.r0, c))) for c in range(rect.c0, rect.c1 + 1)]
        keep = {c - rect.c0: old[c].name for c in range(rect.c0, rect.c1 + 1) if c in old}
        names = tbl.column_names(texts, tbl.words(self.settings)[1], keep)
        columns = [old.get(c) or tbl.Column(name=names[c - rect.c0]) for c in range(rect.c0, rect.c1 + 1)]
        resized = table.model_copy(
            update={"range": rect.to_list(), "columns": columns, "autofilter": tbl.TableFilter()}
        )
        # El filtro se queda con los criterios de las columnas que siguen en la tabla y se vuelve a aplicar.
        criteria = {k: v for k, v in table.autofilter.columns.items() if rect.c0 <= int(k) <= rect.c1}
        if criteria and resized.filters:
            resized = resized.model_copy(update={"autofilter": self._refiltered(sheet, resized, criteria)})
        self._put_table(sheet, resized)
        return self._header_cells(sheet, resized, added)

    def _table_header(self, sheet: WorkbookSheet, table_id: str, on: bool) -> list[dict[str, Any]]:
        """Mostrar u ocultar la fila de encabezados. Al ocultarla, sus celdas se vacían (los nombres de las columnas
        se recuerdan); al mostrarla usa la fila de arriba si está libre y, si no, la tabla baja una fila."""
        table = self._table(sheet, table_id)
        r0, c0, r1, c1 = table.range
        if not on:  # sin encabezados tampoco hay filtro: vuelven a verse sus filas (como Excel)
            cleared = self._clear_row(sheet, r0, c0, c1)
            update = {"header": False, "range": [r0 + 1, c0, r1, c1], "autofilter": tbl.TableFilter()}
            self._put_table(sheet, table.model_copy(update=update))
            return cleared
        inverse: list[dict[str, Any]] = []
        top = r0 - 1
        if not self._free_row(sheet, top, c0, c1, table.id):
            inverse = self._dims(sheet, "row", r0, 1, True, (c0, c1))
            table, top = self._table(sheet, table_id), r0
        shown = table.model_copy(update={"header": True, "range": [top, c0, table.range[2], c1]})
        self._put_table(sheet, shown)
        return [*self._header_cells(sheet, shown), *inverse]

    def _table_totals(self, sheet: WorkbookSheet, table_id: str, on: bool) -> list[dict[str, Any]]:
        """Mostrar u ocultar la fila de totales. Al ocultarla, cada columna recuerda lo que mostraba (para volver a
        mostrarla igual) y sus celdas se vacían; al mostrarla usa la fila de abajo si está libre y, si no, inserta
        una fila de celdas debajo de la tabla."""
        table = self._table(sheet, table_id)
        r0, c0, r1, c1 = table.range
        if not on:
            synced = self._sync_totals(sheet, table)
            cleared = self._clear_row(sheet, r1, c0, c1)
            self._put_table(sheet, synced.model_copy(update={"totals": False, "range": [r0, c0, r1 - 1, c1]}))
            return cleared
        inverse: list[dict[str, Any]] = []
        if not self._free_row(sheet, r1 + 1, c0, c1, table.id):
            inverse = self._dims(sheet, "row", r1 + 1, 1, True, (c0, c1))
            table = self._table(sheet, table_id)
        shown = table.model_copy(update={"totals": True, "range": [r0, c0, r1 + 1, c1]})
        self._put_table(sheet, shown)
        return [*self._totals_cells(sheet, shown), *inverse]

    def _totals_cells(self, sheet: WorkbookSheet, table: tbl.Table) -> list[dict[str, Any]]:
        """Escribe la fila de totales: lo que cada columna recuerda o, la primera vez, lo que pone Excel: «Total» en
        la primera columna y en la última la suma (o la cuenta, si no tiene números) de lo que se ve."""
        _, c0, r, c1 = table.range
        spanish = str(self.settings.get("locale") or "es").lower().startswith("es")
        separator = ";" if self.settings.get("decimal", ".") == "," else ","
        first_time = not any(col.total or col.label for col in table.columns)
        wanted: dict[int, str | None] = {}
        for i, col in enumerate(table.columns):
            total, label = col.total, col.label
            if first_time and i == len(table.columns) - 1:
                total = "sum" if self._has_numbers(sheet, table.data, c0 + i) else "count"
            elif first_time and i == 0:
                label = "Total"
            if total == "custom":
                wanted[c0 + i] = col.formula
            elif total:
                wanted[c0 + i] = tbl.subtotal_formula(table.name, col.name, total, spanish, separator)
            else:
                wanted[c0 + i] = self._text_input(label) if label else None
        old = self._cells_at(sheet, [(r, c) for c in range(c0, c1 + 1)])
        states, prev = [], []
        for c, raw in wanted.items():
            row = old.get((r, c))
            if (row.input if row else None) == raw:
                continue
            typed, style = self._typed(raw, row.style if row else None)
            states.append(self._state(r, c, typed, style))
            prev.append(self._prev(r, c, row))
        if not states:
            return []
        self._write(sheet, states)
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}]

    def _has_numbers(self, sheet: WorkbookSheet, data: Rect, c: int) -> bool:
        found = self.db.execute(
            text(
                "SELECT 1 FROM sheet_cells WHERE sheet_id = :s AND col = :c AND row BETWEEN :r0 AND :r1 "
                "AND value->>'t' = 'n' LIMIT 1"
            ),
            {"s": sheet.id, "c": c, "r0": data.r0, "r1": data.r1},
        ).first()
        return found is not None

    def _op_table_delete(self, op: TableDelete) -> list[dict[str, Any]]:
        """Convertir en rango, como Excel: las fórmulas que leían la tabla leen sus celdas y las celdas se quedan con
        el aspecto de la tabla como formato propio (lo que ya tenían va encima)."""
        sheet = self.sheet(op.sheet)
        items = tbl.load(sheet.tables)
        index = tbl.find(items, op.id)
        inverse = [*self._retarget_pivots(items[index].name, None), *self._unstructure_refs(items[index].name)]
        slicers = self._slicers_of_table(items[index].name, None)  # como Excel, sus segmentaciones se eliminan
        baked = self._bake_table_look(sheet, items[index])
        del items[index]
        # Deshacer: primero el formato, luego las fórmulas, después las tablas (como estaban) y sus segmentaciones.
        return [*baked, *inverse, *self._save_tables(sheet, items), *slicers]

    def _bake_table_look(self, sheet: WorkbookSheet, table: tbl.Table) -> list[dict[str, Any]]:
        """Escribe el aspecto de la tabla en sus celdas, como lo dibuja la hoja (las bandas siguen a las filas que se
        ven). Una tabla de más de MAX_STYLE_AREA celdas se convierte sin él (y se avisa en `info`). Devuelve la
        inversa."""
        if not table.style:
            return []
        if table.rect.area > MAX_STYLE_AREA:
            self.info["table_plain"] = True
            return []
        # Las bandas siguen a las filas que se verán: las que ocultaba el filtro de esta tabla vuelven a verse.
        others = [span for t in tbl.load(sheet.tables) if t.id != table.id for span in t.autofilter.hidden]
        hidden_rows = [*(sheet.hidden_rows or []), *((sheet.auto_filter or {}).get("hidden") or []), *others]
        looks = table_looks.looks(table, hidden_rows, sheet.hidden_cols or [])
        existing = {(x.row, x.col): x for x in self._cells_in(sheet, table.rect)}
        states, prev = [], []
        for (r, c), look in looks.items():
            before = existing.get((r, c))
            own = before.style if before else None
            style = validate_style({**look, **(own or {})})
            if style == own:
                continue
            value = before.value if before else None
            states.append({"r": r, "c": c, "input": before.input if before else None, "value": value, "style": style})
            prev.append(self._prev(r, c, before))
        if not states:
            return []
        self._budget(len(states))
        self._write(sheet, states, values_changed=False)
        return [{"type": "restore_cells", "sheet": str(sheet.id), "cells": prev}]

    def _op_table_restore(self, op: TableRestore) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        return self._save_tables(sheet, list(op.tables))

    def _move_tables(
        self, src_sheet: WorkbookSheet, dst_sheet: WorkbookSheet, src: Rect, dst: Rect
    ) -> list[dict[str, Any]]:
        """Al cortar y pegar, las tablas que estaban completas en lo cortado se mueven con sus celdas."""
        here = tbl.load(src_sheet.tables)
        moving = {t.id for t in here if src.contains(t.range[0], t.range[1]) and src.contains(t.range[2], t.range[3])}
        if not moving:
            return []
        dr, dc = dst.r0 - src.r0, dst.c0 - src.c0
        moved = [tbl.moved(t, dr, dc) for t in here if t.id in moving]
        staying = [t for t in here if t.id not in moving]
        others = staying if src_sheet.id == dst_sheet.id else tbl.load(dst_sheet.tables)
        if any(m.rect.intersects(o.rect) for m in moved for o in others):
            raise _limit("sheet.table_overlap", "Una tabla no puede encimarse con otra tabla.")
        if any(m.rect.intersects(Rect(*x)) for m in moved for x in dst_sheet.merges or []):
            raise _limit("sheet.table_merged", "Una tabla no puede tener celdas combinadas. Sepáralas primero.")
        if src_sheet.id == dst_sheet.id:
            return self._save_tables(src_sheet, [*staying, *moved])
        return [*self._save_tables(src_sheet, staying), *self._save_tables(dst_sheet, [*others, *moved])]

    # ---- fórmulas que leen tablas

    def _table_shapes(self) -> dict[str, tuple[Any, ...]]:
        """Lo que importa de cada tabla a las fórmulas que la leen, por nombre en mayúsculas."""
        out: dict[str, tuple[Any, ...]] = {}
        for s in self.live():
            for t in s.tables or []:
                out[str(t["name"]).upper()] = (
                    s.id,
                    tuple(t["range"]),
                    t.get("header", True),
                    t.get("totals", False),
                    tuple(str(x["name"]).casefold() for x in t.get("columns") or []),
                )
        return out

    def _mark_table_changes(self) -> None:
        """Las fórmulas que leen una tabla que cambió (de lugar, de tamaño, de columnas o de nombre; nueva o
        eliminada) se vuelven a indexar y a calcular, como las que usan un nombre definido que cambió."""
        now = self._table_shapes()
        start = self._tables_at_start
        self.recalc.names_changed |= {n for n in start.keys() | now.keys() if start.get(n) != now.get(n)}

    def _table_users(self, names: set[str]) -> list[tuple[uuid.UUID, int, int]]:
        """Las fórmulas que usan esas tablas: las del índice y las escritas en este lote (todavía sin indexar)."""
        keys = set(self.recalc.name_users({n.upper() for n in names}))
        keys.update(k for k, v in self.changed.items() if fx.is_formula(v.get("input")))
        return sorted(keys)

    def _rewrite_name_defs(self, fn: Callable[[str], str]) -> list[dict[str, Any]]:
        """Cambia las definiciones de los nombres definidos con `fn`. Devuelve cómo deshacerlo."""
        before = [dict(x) for x in self.wb.names or []]
        names, changed = [], set()
        for item in before:
            new = fn(str(item["formula"]))
            if new != item["formula"]:
                changed.add(str(item["name"]))
                item = {**item, "formula": new}
            names.append(item)
        if not changed:
            return []
        self._set_names(names, changed)
        return [{"type": "names_restore", "names": before}]

    def _canon_tables(self, raw: str, sheet: WorkbookSheet, r: int, c: int) -> str:
        """`=SUMA(tabla1[monto])` → `=SUMA(Tabla1[Monto])`: los nombres de la tabla y de sus columnas como están, y
        los especificadores (#Totales…) con sus mayúsculas, como Excel al escribir la fórmula."""
        decimal = str(self.settings.get("decimal", "."))

        def fn(t: fx.Token) -> str | None:
            s = t.sref
            if s is None:
                return None
            geom = self.recalc.geoms.get(s.table.upper()) if s.table else self.recalc.table_at(sheet.id, r, c)
            if geom is None:
                return None
            cols = {i: name for i, p in enumerate(s.parts) if p.kind == "col" and (name := geom.column_name(p.value))}
            return st.rebuild(s, geom.name if s.table else None, cols, items="canon")

        return rw.tables(raw, decimal, fn)

    def _leave_table(
        self,
        raw: str,
        src_sheet: WorkbookSheet,
        src_at: tuple[int, int],
        dst_sheet: WorkbookSheet,
        dst_at: tuple[int, int],
        moving: set[str],
    ) -> str:
        """Una fórmula con `[@Monto]` que se copia o se mueve fuera de su tabla lleva el nombre de la tabla
        (`Tabla1[@Monto]`), como en Excel: fuera de ella no se sabría de qué tabla es."""
        geom = self.recalc.table_at(src_sheet.id, *src_at)
        if geom is None or geom.name.upper() in moving or (dst_sheet.id == src_sheet.id and geom.contains(*dst_at)):
            return raw
        decimal = str(self.settings.get("decimal", "."))
        return rw.tables(
            raw, decimal, lambda t: geom.name + t.text if t.sref is not None and t.sref.table is None else None
        )

    def _rename_table_refs(self, old: str, new: str) -> list[dict[str, Any]]:
        """Como Excel: las fórmulas y los nombres definidos que usaban la tabla usan su nombre nuevo."""
        decimal = str(self.settings.get("decimal", "."))
        prev = self._rewrite_inputs(
            self._table_users({old}), lambda _sheet: lambda raw: rw.rename_table(raw, decimal, old, new)
        )
        return [
            *self._restore_ops(prev),
            *self._rewrite_name_defs(lambda f: rw.rename_table(f, decimal, old, new)),
            *self._retarget_pivots(old, new),
            *self._slicers_of_table(old, new),
        ]

    def _rename_column_refs(self, renamed: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
        """Columnas que cambiaron de nombre (por tabla: nombre anterior sin mayúsculas → nuevo): las fórmulas que
        las usaban usan el nombre nuevo, como en Excel."""
        decimal = str(self.settings.get("decimal", "."))
        self.recalc.load_tables()

        def fn(sheet: WorkbookSheet, r: int, c: int, raw: str) -> str:
            home = self.recalc.table_at(sheet.id, r, c)
            for table, names in renamed.items():
                raw = rw.rename_columns(raw, decimal, table, names, home.name if home else None)
            return raw

        prev = self._rewrite_cells(self._table_users(set(renamed)), fn)

        def defs(formula: str) -> str:
            for table, names in renamed.items():
                formula = rw.rename_columns(formula, decimal, table, names, None)
            return formula

        return [*self._restore_ops(prev), *self._rewrite_name_defs(defs), *self._slicer_columns(renamed)]

    def _unstructure_refs(self, name: str) -> list[dict[str, Any]]:
        """Convertir en rango: las referencias a la tabla se vuelven celdas (`Tabla1[Monto]` → `$C$2:$C$10`, y
        «esta fila» → `$C5`), también en los nombres definidos."""
        decimal = str(self.settings.get("decimal", "."))
        self.recalc.load_tables()
        geoms = self.recalc.geoms

        def fn(sheet: WorkbookSheet, r: int, c: int, raw: str) -> str:
            def find(key: str | None) -> st.TableGeom | None:
                return geoms.get(key) if key else self.recalc.table_at(sheet.id, r, c)

            return rw.unstructure(raw, decimal, find, sheet.name, r, only=name)

        prev = self._rewrite_cells(self._table_users({name}), fn)
        defs = self._rewrite_name_defs(
            lambda f: rw.unstructure(f, decimal, lambda key: geoms.get(key) if key else None, None, None, only=name)
        )
        return [*self._restore_ops(prev), *defs]

    def _follow_copied_tables(self, source: WorkbookSheet, copy: WorkbookSheet) -> None:
        """Como Excel: en la copia de una hoja, las fórmulas que leían las tablas de la hoja leen las de la copia."""
        old = {str(t["id"]): str(t["name"]) for t in source.tables or []}
        pairs = [(old[str(t["id"])], str(t["name"])) for t in copy.tables or [] if old.get(str(t["id"])) != t["name"]]
        if not pairs:
            return
        decimal = str(self.settings.get("decimal", "."))

        def follow(raw: str) -> str:
            for a, b in pairs:
                raw = rw.rename_table(raw, decimal, a, b)
            return raw

        rows = self.db.execute(
            text("SELECT row, col, input FROM sheet_cells WHERE sheet_id = :s AND input LIKE '=%'"), {"s": copy.id}
        ).all()
        keys = [(copy.id, x.row, x.col) for x in rows if follow(x.input) != x.input]
        self._rewrite_inputs(keys, lambda _sheet: follow)

    def sync_tables(self) -> None:
        """Al terminar el lote, como en Excel: los encabezados de las tablas son los nombres de sus columnas (texto
        fijo, únicos y nunca vacíos) y cada columna recuerda qué muestra en la fila de totales. Deshacer regresa
        primero esto y después lo demás."""
        touched: dict[uuid.UUID, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
        for sheet_id, r, c in self.changed:
            touched[sheet_id][r].append(c)
        word = tbl.words(self.settings)[1]
        renamed: dict[str, dict[str, str]] = {}
        for sheet_id, rows in touched.items():
            sheet = self.sheets.get(sheet_id)
            if sheet is None or sheet.deleted_at is not None or not sheet.tables:
                continue
            before = tbl.dump(tbl.load(sheet.tables))
            items: list[tbl.Table] = []
            inverse: list[dict[str, Any]] = []
            for table in tbl.load(sheet.tables):
                r0, c0, r1, c1 = table.range
                heads = sorted({c for c in rows.get(r0, []) if c0 <= c <= c1}) if table.header else []
                if heads:
                    old_names = [col.name for col in table.columns]
                    table, written = self._sync_header(sheet, table, heads, word)
                    inverse = [*written, *inverse]
                    pairs = {a.casefold(): b.name for a, b in zip(old_names, table.columns, strict=True) if a != b.name}
                    if pairs:
                        renamed[table.name] = pairs
                if table.totals and any(c0 <= c <= c1 for c in rows.get(r1, [])):
                    table = self._sync_totals(sheet, table)
                items.append(table)
            sheet.tables = tbl.dump(items)
            if sheet.tables != before:
                inverse.append({"type": "table_restore", "sheet": str(sheet.id), "tables": before})
            self.inverse[0:0] = inverse
        if renamed:
            self.inverse[0:0] = self._rename_column_refs(renamed)
        self._mark_table_changes()

    def _sync_header(
        self, sheet: WorkbookSheet, table: tbl.Table, cols: list[int], word: str
    ) -> tuple[tbl.Table, list[dict[str, Any]]]:
        """Los encabezados escritos en este lote: el nombre de su columna (si se repite, lleva un número la columna
        que se acaba de escribir) y la celda con ese nombre como texto fijo."""
        r0, c0 = table.range[0], table.range[1]
        rows = self._cells_at(sheet, [(r0, c) for c in cols])
        changed = {c - c0 for c in cols}
        keep = {i: col.name for i, col in enumerate(table.columns) if i not in changed}
        texts = [
            self._cell_text(sheet, r0, c0 + i, rows.get((r0, c0 + i))) if i in changed else None
            for i in range(len(table.columns))
        ]
        names = tbl.column_names(texts, word, keep)
        synced = table.model_copy(
            update={"columns": [col.model_copy(update={"name": names[i]}) for i, col in enumerate(table.columns)]}
        )
        return synced, self._header_cells(sheet, synced, cols)

    def _sync_totals(self, sheet: WorkbookSheet, table: tbl.Table) -> tbl.Table:
        """Lo que muestra cada celda de la fila de totales, guardado en su columna."""
        r1, c0 = table.range[2], table.range[1]
        rows = self._cells_at(sheet, [(r1, c0 + i) for i in range(len(table.columns))])
        columns = []
        for i, col in enumerate(table.columns):
            row = rows.get((r1, c0 + i))
            total, label, formula = tbl.total_of(row.input if row else None, table.name, col.name)
            columns.append(col.model_copy(update={"total": total, "label": label, "formula": formula}))
        return table.model_copy(update={"columns": columns})

    # ---- formato condicional (Inicio → Formato condicional)

    def _save_cond_formats(self, sheet: WorkbookSheet, rules: list[condformat.Rule]) -> list[dict[str, Any]]:
        """Guarda las reglas de la hoja; la inversa son las que había (nada, si no cambiaron)."""
        new = condformat.dump(rules)
        before = [dict(x) for x in sheet.cond_formats or []]
        if new == before:
            return []
        condformat.check_limits(rules)
        sheet.cond_formats = new
        return [{"type": "cf_restore", "sheet": str(sheet.id), "rules": before}]

    def _rewrite_cond_formats(
        self, adjust: Callable[[WorkbookSheet], rw.Adjust], skip: uuid.UUID | None = None
    ) -> list[dict[str, Any]]:
        """Ajusta las fórmulas de las reglas de formato condicional de las hojas, como las de las celdas (hojas
        renombradas o eliminadas, filas insertadas en otra hoja, bloques movidos…). Devuelve cómo deshacerlo."""
        decimal = str(self.settings.get("decimal", "."))
        inverse: list[dict[str, Any]] = []
        for sheet in self.live():
            if sheet.id != skip and sheet.cond_formats:
                rules = ranged.rewrite(condformat.load(sheet.cond_formats), adjust(sheet), decimal)
                inverse += self._save_cond_formats(sheet, rules)
        return inverse

    # ---- gráficos

    def _rewrite_charts(
        self, adjust: Callable[[WorkbookSheet], rw.Adjust], own: uuid.UUID | None = None
    ) -> list[dict[str, Any]]:
        """Ajusta los rangos de los gráficos de todas las hojas como las fórmulas (filas insertadas, hojas renombradas
        o eliminadas, bloques movidos). Devuelve cómo deshacerlo; la hoja `own` ya guardó cómo estaba."""
        inverse: list[dict[str, Any]] = []
        for sheet in self.live():
            objs = dw.load(sheet.objects)
            if not any(o["kind"] == "chart" for o in objs):
                continue
            new = ch.rewrite(objs, lambda f, fn=adjust(sheet): rw.rewrite(f, ".", fn))  # type: ignore[misc]
            if new is None:
                continue
            sheet.objects = dw.dump(new)
            if sheet.id != own:
                before = [o for o, n in zip(objs, new, strict=True) if o != n]
                inverse.append({"type": "objects_put", "sheet": str(sheet.id), "objects": before})
        return inverse

    def _cf_cells(self, ranges: list[list[int]]) -> list[Rect]:
        try:
            return [Rect.from_list(x) for x in ranges]  # sin recortar: una columna completa vale completa
        except ValueError as e:
            raise _limit("sheet.invalid_range", str(e)) from e

    def _cf_spec(self, spec: condformat.RuleSpec) -> condformat.RuleSpec:
        decimal, dmy = str(self.settings.get("decimal", ".")), bool(self.settings.get("dmy", True))
        return condformat.clean(spec, decimal, dmy)

    def _op_cf_add(self, op: CondFormatAdd) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        cells = self._cf_cells(op.ranges)
        at = (op.at[0], op.at[1]) if op.at else (cells[0].r0, cells[0].c0)
        decimal = str(self.settings.get("decimal", "."))
        rules = condformat.add(condformat.load(sheet.cond_formats), self._cf_spec(op.rule), cells, at, decimal)
        self.info["cf_id"] = rules[0].id
        return self._save_cond_formats(sheet, rules)

    def _op_cf_edit(self, op: CondFormatEdit) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        cells = self._cf_cells(op.ranges) if op.ranges else None
        at = (op.at[0], op.at[1]) if op.at else None
        spec = self._cf_spec(op.rule) if op.rule is not None else None
        decimal = str(self.settings.get("decimal", "."))
        rules = condformat.edit(condformat.load(sheet.cond_formats), op.id, spec, cells, at, decimal)
        return self._save_cond_formats(sheet, rules)

    def _op_cf_delete(self, op: CondFormatDelete) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        return self._save_cond_formats(sheet, condformat.delete(condformat.load(sheet.cond_formats), op.ids))

    def _op_cf_move(self, op: CondFormatMove) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        return self._save_cond_formats(sheet, condformat.move(condformat.load(sheet.cond_formats), op.id, op.position))

    def _op_cf_clear(self, op: CondFormatClear) -> list[dict[str, Any]]:
        sheet = self.sheet(op.sheet)
        if op.ranges is None:
            return self._save_cond_formats(sheet, [])
        decimal = str(self.settings.get("decimal", "."))
        holes = self._cf_cells(op.ranges)
        return self._save_cond_formats(sheet, ranged.clear(condformat.load(sheet.cond_formats), holes, decimal))

    def _op_cf_restore(self, op: CondFormatRestore) -> list[dict[str, Any]]:
        return self._save_cond_formats(self.sheet(op.sheet), list(op.rules))

    def _copy_cond_formats(
        self, op: CopyRange, src_sheet: WorkbookSheet, dst_sheet: WorkbookSheet, src: Rect, dst: Rect, h: int, w: int
    ) -> list[dict[str, Any]]:
        """Como Excel, pegar todo o pegar formatos (y el pincel y rellenar) pegan también el formato condicional de
        las celdas copiadas, y las celdas pegadas pierden el que tenían. Al mover, cada regla sigue a sus celdas y
        las fórmulas de las reglas que leían el bloque lo siguen."""
        decimal = str(self.settings.get("decimal", "."))
        original = condformat.load(src_sheet.cond_formats)
        dr, dc = dst.r0 - src.r0, dst.c0 - src.c0
        following = (
            self._rewrite_cond_formats(lambda home: rw.move(home.name, src_sheet.name, src, dst_sheet.name, dr, dc))
            if op.cut
            else []
        )
        touched = any(x.intersects(src) for rule in original for x in ranged.rects(rule))
        target = condformat.load(dst_sheet.cond_formats)
        if not touched and not any(x.intersects(dst) for rule in target for x in ranged.rects(rule)):
            return following
        if not op.cut:
            rules = condformat.paste_copy(target, original, src, dst, h, w, op.transpose, decimal)
            return [*self._save_cond_formats(dst_sheet, rules), *following]
        follow = rw.relocate(src_sheet.name, dst_sheet.name, src, dr, dc)
        if src_sheet.id == dst_sheet.id:
            rules = condformat.cut_within(target, original, src, dst, follow, decimal)
            return [*self._save_cond_formats(dst_sheet, rules), *following]
        left = ranged.clear(condformat.load(src_sheet.cond_formats), [src], decimal)
        inverse = self._save_cond_formats(src_sheet, left)
        rules = condformat.paste_moved(condformat.load(dst_sheet.cond_formats), original, src, dst, follow, decimal)
        return [*self._save_cond_formats(dst_sheet, rules), *inverse, *following]

    def enforce_validation(self) -> None:
        """Después de calcular el lote: lo escrito con `check` debe cumplir la regla de su celda (con su fórmula ya
        calculada, como en Excel). Si no, el lote completo no se guarda y el error trae el aviso de la regla."""
        if not self.checks:
            return
        rank = {"stop": 0, "warning": 1, "information": 2}
        worst: tuple[int, validation.Rule, uuid.UUID, int, int] | None = None
        by_sheet: dict[uuid.UUID, list[tuple[int, int, str]]] = defaultdict(list)
        for (sid, r, c), level in sorted(self.checks.items()):
            by_sheet[sid].append((r, c, level))
        for sid, cells in by_sheet.items():
            sheet = self.sheets.get(sid)
            if sheet is None or sheet.deleted_at is not None or not sheet.validations:
                continue
            rules = validation.load(sheet.validations)
            checker = validation.Checker(self.recalc, sheet)
            for r, c, level in cells:
                rule = validation.rule_at(rules, r, c)
                if rule is None or not rule.show_error or (level == "stop" and rule.error_style != "stop"):
                    continue
                bad = not checker.valid(rule, self.recalc.value(sid, r, c), r, c)
                if bad and (worst is None or rank[rule.error_style] < worst[0]):
                    worst = (rank[rule.error_style], rule, sid, r, c)
        if worst is not None:
            _, rule, sid, r, c = worst
            raise ApiError(
                422,
                "validation.rejected",
                rule.error_message or validation.DEFAULT_ERROR,
                {
                    "style": rule.error_style,
                    "title": rule.error_title,
                    "text": rule.error_message,
                    "sheet": str(sid),
                    "r": r,
                    "c": c,
                },
            )

    # ---- fórmulas: reescribir referencias y recalcular

    def recalculate(self) -> None:
        self.recalc.run()

    def _restore_ops(self, prev: dict[uuid.UUID, list[dict[str, Any]]]) -> list[dict[str, Any]]:
        return [{"type": "restore_cells", "sheet": str(sid), "cells": cells} for sid, cells in prev.items() if cells]

    def _rewrite_formulas(
        self,
        keys: list[tuple[uuid.UUID, int, int]],
        adjust: Callable[[WorkbookSheet], rw.Adjust],
        skip: Callable[[uuid.UUID, int, int], bool] | None = None,
    ) -> dict[uuid.UUID, list[dict[str, Any]]]:
        """Reescribe las referencias de esas fórmulas. Devuelve lo anterior, por hoja, para poder deshacer."""
        decimal = str(self.settings.get("decimal", "."))

        def make(sheet: WorkbookSheet) -> Callable[[str], str]:
            fn = adjust(sheet)
            return lambda text: rw.rewrite(text, decimal, fn)

        return self._rewrite_inputs(keys, make, skip)

    def _rewrite_inputs(
        self,
        keys: list[tuple[uuid.UUID, int, int]],
        make: Callable[[WorkbookSheet], Callable[[str], str]],
        skip: Callable[[uuid.UUID, int, int], bool] | None = None,
    ) -> dict[uuid.UUID, list[dict[str, Any]]]:
        """Cambia el texto de esas fórmulas con `make(hoja)`. Devuelve lo anterior, por hoja, para poder deshacer."""
        made: dict[uuid.UUID, Callable[[str], str]] = {}

        def fn(sheet: WorkbookSheet, _r: int, _c: int, raw: str) -> str:
            if sheet.id not in made:
                made[sheet.id] = make(sheet)
            return made[sheet.id](raw)

        return self._rewrite_cells(keys, fn, skip)

    def _rewrite_cells(
        self,
        keys: list[tuple[uuid.UUID, int, int]],
        fn: Callable[[WorkbookSheet, int, int, str], str],
        skip: Callable[[uuid.UUID, int, int], bool] | None = None,
    ) -> dict[uuid.UUID, list[dict[str, Any]]]:
        """Cambia el texto de esas fórmulas con `fn(hoja, fila, columna, fórmula)`. Devuelve lo anterior, por hoja,
        para poder deshacer."""
        by_sheet: dict[uuid.UUID, list[tuple[int, int]]] = defaultdict(list)
        for s, r, c in keys:
            if skip is None or not skip(s, r, c):
                by_sheet[s].append((r, c))
        out: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for sid, coords in by_sheet.items():
            sheet = self.sheets.get(sid)
            if sheet is None or sheet.deleted_at is not None:
                continue
            states, before = [], []
            for (r, c), x in sorted(self._cells_at(sheet, coords).items()):
                if not x.input or not fx.is_formula(x.input):
                    continue
                new = fn(sheet, r, c, x.input)
                if new != x.input:
                    states.append(self._state(r, c, new, x.style, auto=False))
                    before.append(self._prev(r, c, x))
            if states:
                self._budget(len(states))
                self._write(sheet, states)
                out[sid] = before
        return out

    def _dims_formulas(
        self,
        sheet: WorkbookSheet,
        make: Callable[[str, str], rw.Adjust],
        moved: Callable[[int, int], tuple[int, int] | None],
    ) -> dict[uuid.UUID, list[dict[str, Any]]]:
        """Antes de insertar o eliminar filas/columnas (o celdas): ajusta las fórmulas que leen la hoja (como Excel) y
        marca para recalcular todo lo que la lee. Devuelve lo anterior (para deshacer)."""
        decimal = self.settings.get("decimal", ".")
        readers = self.recalc.referencing(sheet.id, exclude_home=False)
        # Fórmulas de la propia hoja: se reescriben en su lugar antes de moverlas (no pasan por `_write`, que
        # anotaría posiciones que están por cambiar); el índice de la hoja se rehace al final del lote.
        own = self.db.execute(
            text("SELECT row, col, input, style FROM sheet_cells WHERE sheet_id = :s AND input LIKE '=%'"),
            {"s": sheet.id},
        ).all()
        own_prev, updates = [], []
        for x in own:
            if moved(x.row, x.col) is None:
                continue  # se elimina con su fila o columna
            new = rw.rewrite(x.input, decimal, make(sheet.name, sheet.name))
            if new != x.input:
                updates.append((x.row, x.col, new))
                own_prev.append(self._prev(x.row, x.col, x))
        if updates:
            self._budget(len(updates))
            self.db.execute(
                text(
                    "UPDATE sheet_cells AS sc SET input = t.i, value = NULL FROM unnest(CAST(:r AS int[]), "
                    "CAST(:c AS int[]), CAST(:i AS text[])) AS t(r, c, i) "
                    "WHERE sc.sheet_id = :s AND sc.row = t.r AND sc.col = t.c"
                ),
                {
                    "s": sheet.id,
                    "r": [u[0] for u in updates],
                    "c": [u[1] for u in updates],
                    "i": [u[2] for u in updates],
                },
            )
        others = self._rewrite_formulas(
            [k for k in readers if k[0] != sheet.id], lambda home: make(home.name, sheet.name)
        )
        self._rewrite_names(lambda home: make(home, sheet.name))
        for s, r, c in [*readers, *((sheet.id, u[0], u[1]) for u in updates)]:
            if s != sheet.id:
                self.recalc.force.add((s, r, c))
            elif (pos := moved(r, c)) is not None:
                self.recalc.force.add((s, *pos))
        self.recalc.reindex.add(sheet.id)
        prev = dict(others)
        if own_prev:
            prev[sheet.id] = own_prev
        return prev

    def _remap(self, sheet_id: uuid.UUID, moved: Callable[[int, int], tuple[int, int] | None]) -> None:
        """Las celdas de la hoja cambiaron de lugar: lo anotado en este lote sigue a su celda."""
        for key in [k for k in self.changed if k[0] == sheet_id]:
            st = self.changed.pop(key)
            pos = moved(key[1], key[2])
            if pos is not None:
                self.changed[(sheet_id, *pos)] = {**st, "r": pos[0], "c": pos[1]}
        for key in [k for k in self.recalc.inputs_changed if k[0] == sheet_id]:
            self.recalc.inputs_changed.discard(key)
            pos = moved(key[1], key[2])
            if pos is not None:
                self.recalc.inputs_changed.add((sheet_id, *pos))
        for key in [k for k in self.checks if k[0] == sheet_id]:
            level = self.checks.pop(key)
            pos = moved(key[1], key[2])
            if pos is not None:
                self.checks[(sheet_id, *pos)] = level

    def check_limits(self) -> None:
        for sheet_id in self.grown:
            n = self.db.execute(text("SELECT count(*) FROM sheet_cells WHERE sheet_id = :s"), {"s": sheet_id}).scalar()
            if n and n > MAX_SHEET_CELLS:
                raise _limit(
                    "sheet.too_many_cells",
                    "La hoja llegó al máximo de celdas. Para datos más grandes usa el módulo de Datos.",
                    limit=MAX_SHEET_CELLS,
                )


def _merge_patch(a: CellPatch, b: CellPatch) -> CellPatch:
    """Dos cambios a la misma celda en una operación: gana el último en cada campo."""
    data = {k: getattr(a, k) for k in a.model_fields_set} | {k: getattr(b, k) for k in b.model_fields_set}
    merged = CellPatch.model_construct(**data)
    merged.__pydantic_fields_set__ = set(data)
    return merged


def batch_kind(ops: list[Any]) -> str:
    types = {op.type for op in ops}
    if types == {"recalc"}:
        return "recalc"
    if types <= {"name_put", "name_delete", "names_restore"}:
        return "names"
    if types == {"page_setup"}:
        return "page"
    if types <= FILTER_OPS and not any(op.type == "advanced_filter" and op.action == "copy" for op in ops):
        return "filter"
    if types <= VALIDATION_OPS:
        return "validation"
    if types <= CONDFORMAT_OPS:
        return "cond_format"
    if types & {"subtotals", "subtotals_remove"} and types <= OUTLINE_OPS:
        return "subtotals"
    if types <= OUTLINE_OPS:
        return "outline"
    if types & STRUCTURAL or types & {"insert_rows", "delete_rows", "insert_cols", "delete_cols"}:
        return "structure"
    if any(t.startswith("sheet_") for t in types):
        return "sheets"
    if types == {"link"}:
        return "link"
    if types == {"watches"}:
        return "watch"
    if types <= {"objects_put", "objects_delete", "objects_order"}:
        return "objects"
    if types <= {"pivot_put", "pivot_refresh", "pivot_delete", "pivots_restore"}:
        return "pivot"
    if types <= {"view_add", "view_delete", "view_show", "views_restore"}:
        return "views"
    if types <= DATA_OPS:
        return "data"
    if types <= {"style", "cell_style", "resize", "hide", "unhide", "merge", "unmerge", "freeze", "grid_size"}:
        return "format"
    return "cells"
