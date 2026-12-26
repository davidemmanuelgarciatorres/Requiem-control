"""API de REQUIEM Spreadsheet: libros, hojas, celdas por ventana visible, operaciones e historial.

Leer requiere `data.read`; cambiar requiere `data.write` (como el resto de los datos del negocio). Todo queda
aislado por organización (RLS) y cada cambio se registra en el historial del libro.
"""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Path, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import audit
from app.api.deps import AuthContext, require_permission
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError, not_found
from app.security.rate_limit import RateLimiter
from app.sheets import filtering, search, service, sorting, special, spelling
from app.sheets import images as imgs
from app.sheets import tables as tbl
from app.sheets.ai import runs as ai_runs
from app.sheets.calc.functions.catalog import catalog
from app.sheets.files import service as files
from app.sheets.ops import OpsIn
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect

router = APIRouter(prefix="/api/workbooks", tags=["spreadsheet"])
ai_limiter = RateLimiter(60, 3600)  # peticiones a la IA de la hoja, por persona y hora


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    locale: Literal["es-MX", "es-ES", "en-US"] | None = None
    decimal: Literal[".", ","] | None = None
    dmy: bool | None = None
    timezone: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z_]+(/[A-Za-z_+-]+)*$")
    calc: Literal["auto", "manual"] | None = None


class WorkbookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=160)


class WorkbookPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=160)
    settings: SettingsIn | None = None


@router.get("")
def list_workbooks(
    trash: bool = False,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> list[dict[str, Any]]:
    return service.list_workbooks(db, ctx.require_org().id, trash=trash)


@router.post("", status_code=201)
def create_workbook(
    body: WorkbookIn,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    wb = service.create(db, ctx.require_org().id, ctx.user.id, body.name)
    return service.workbook_out(db, wb)


@router.post("/import", status_code=201)
def import_workbook(
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Crea un libro con un archivo XLSX (o XLSM, sin sus macros), ODS, CSV o TSV y devuelve el informe de importación.

    Cuenta como una importación del plan (igual que en el módulo de Datos)."""
    limit = get_settings().max_upload_bytes
    content = file.file.read(limit + 1)  # nunca se lee más de lo permitido
    if len(content) > limit:
        raise ApiError(422, "import.too_large", "El archivo supera el tamaño máximo.", {"limit_bytes": limit})
    return files.import_file(db, ctx.require_org().id, ctx.user.id, file.filename or "libro", content)


@router.post("/{workbook_id}/import")
def import_into_workbook(
    workbook_id: UUID,
    file: UploadFile = File(...),
    mode: Literal["sheets", "here"] = Form("sheets"),
    sheet: UUID | None = Form(None),
    r: int = Form(0, ge=0),
    c: int = Form(0, ge=0),
    base_revision: int | None = Form(None, ge=0),
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Importa un archivo al libro abierto: como hojas nuevas después de `sheet`, o en la hoja `sheet` a partir de la
    celda (`r`, `c`). Devuelve lo mismo que un lote de operaciones (con su inversa para deshacer) más el informe."""
    wb = service.get(db, ctx.require_org().id, workbook_id, lock=True)
    limit = get_settings().max_upload_bytes
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise ApiError(422, "import.too_large", "El archivo supera el tamaño máximo.", {"limit_bytes": limit})
    return files.import_into(
        db,
        wb,
        ctx.user.id,
        file.filename or "archivo",
        content,
        mode=mode,
        sheet_id=sheet,
        row=r,
        col=c,
        base_revision=base_revision,
    )


@router.post("/{workbook_id}/images", status_code=201)
def upload_image(
    workbook_id: UUID,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Sube una imagen al libro (Insertar → Imagen). Se revisa y se vuelve a codificar sin metadatos; la misma imagen
    dos veces se guarda una sola vez. Después, una operación `objects_put` (o el formato de una celda) la usa."""
    wb = service.get(db, ctx.require_org().id, workbook_id, lock=True)
    content = file.file.read(imgs.MAX_UPLOAD_BYTES + 1)  # nunca se lee más de lo permitido
    row = imgs.store(db, wb, content, ctx.user.id)
    return {"id": str(row.id), "width": row.width, "height": row.height, "mime": row.mime}


@router.get("/{workbook_id}/images/{image_id}")
def get_image(
    workbook_id: UUID,
    image_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    """Una imagen del libro. No cambia nunca (cada imagen nueva tiene otro identificador): el navegador la guarda."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    row = imgs.get(db, wb, image_id)
    if row is None:
        raise not_found("image")
    return Response(
        content=row.data,
        media_type=row.mime,
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.get("/functions")
def functions(ctx: AuthContext = Depends(require_permission("data.read"))) -> list[dict[str, Any]]:
    """Funciones que el servidor sabe calcular, con su ayuda en español e inglés."""
    return catalog()


@router.get("/{workbook_id}")
def get_workbook(
    workbook_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return service.workbook_out(db, service.get(db, ctx.require_org().id, workbook_id))


@router.get("/{workbook_id}/export")
def export_workbook(
    workbook_id: UUID,
    fmt: Literal["xlsx", "ods", "xml", "csv", "tsv", "txt", "json", "html", "sql"] = Query("xlsx", alias="format"),
    sheet: UUID | None = None,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    """Descarga el libro (XLSX, ODS o XML de Excel 2003) o una hoja (CSV, TSV, TXT, JSON, HTML o SQL; la primera
    visible si no se indica)."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    data, media, disposition = files.export(db, wb, ctx.user.id, fmt, sheet)
    return Response(
        content=data, media_type=media, headers={"Content-Disposition": disposition, "Cache-Control": "no-store"}
    )


@router.patch("/{workbook_id}")
def update_workbook(
    workbook_id: UUID,
    body: WorkbookPatch,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    wb = service.get(db, ctx.require_org().id, workbook_id, lock=True)
    settings = body.settings.model_dump(exclude_none=True) if body.settings else None
    service.update(db, wb, ctx.user.id, body.name, settings)
    return service.workbook_out(db, wb)


@router.post("/{workbook_id}/duplicate", status_code=201)
def duplicate_workbook(
    workbook_id: UUID,
    body: WorkbookIn,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    wb = service.get(db, ctx.require_org().id, workbook_id)
    return service.workbook_out(db, service.duplicate(db, wb, ctx.user.id, body.name))


@router.delete("/{workbook_id}", status_code=204)
def delete_workbook(
    workbook_id: UUID,
    permanent: bool = False,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> None:
    """Primero va a la papelera; `permanent=true` borra uno que ya está en la papelera."""
    org = ctx.require_org()
    if permanent:
        service.purge(db, service.get(db, org.id, workbook_id, trashed=True), ctx.user.id)
    else:
        service.trash(db, service.get(db, org.id, workbook_id, lock=True), ctx.user.id)


@router.post("/{workbook_id}/restore")
def restore_workbook(
    workbook_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    wb = service.get(db, ctx.require_org().id, workbook_id, trashed=True, lock=True)
    service.restore(db, wb, ctx.user.id)
    return service.workbook_out(db, wb)


@router.get("/{workbook_id}/sheets/{sheet_id}/cells")
def read_cells(
    workbook_id: UUID,
    sheet_id: UUID,
    r0: int = Query(ge=0),
    c0: int = Query(ge=0),
    r1: int = Query(ge=0),
    c1: int = Query(ge=0),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    wb = service.get(db, ctx.require_org().id, workbook_id)
    try:
        rect = Rect.of(r0, c0, r1, c1)
    except ValueError as e:
        raise ApiError(422, "sheet.invalid_range", str(e)) from e
    return service.read_cells(db, wb, sheet_id, rect)


@router.post("/{workbook_id}/ops")
def apply_ops(
    workbook_id: UUID,
    body: OpsIn,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    wb = service.get(db, ctx.require_org().id, workbook_id, lock=True)
    return service.apply(db, wb, ctx.user.id, body)


@router.post("/{workbook_id}/find")
def find(
    workbook_id: UUID,
    body: search.FindIn,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Buscar (Inicio → Buscar y seleccionar): las celdas de la hoja, de la selección o del libro que coinciden.
    Es una lectura; va por POST para que el texto buscado no quede en la dirección ni en los registros."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    settings = {**service.DEFAULT_SETTINGS, **(wb.settings or {})}
    return search.find(db, wb, service.live_sheets(db, wb.id), body, settings)


@router.post("/{workbook_id}/sheets/{sheet_id}/special")
def go_to_special(
    workbook_id: UUID,
    sheet_id: UUID,
    body: special.SpecialIn,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Ir a especial (Inicio → Buscar y seleccionar): las celdas que cumplen lo elegido, como áreas. Es una lectura;
    va por POST porque lleva la selección (que puede tener muchas áreas)."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    sheet = next((s for s in service.live_sheets(db, wb.id) if s.id == sheet_id), None)
    if sheet is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    settings = {**service.DEFAULT_SETTINGS, **(wb.settings or {})}
    return special.find(db, wb, sheet, body, settings)


@router.get("/{workbook_id}/history")
def history(
    workbook_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> list[dict[str, Any]]:
    return service.history(db, service.get(db, ctx.require_org().id, workbook_id), limit)


@router.get("/{workbook_id}/sheets/{sheet_id}/trace")
def trace(
    workbook_id: UUID,
    sheet_id: UUID,
    r: int = Query(ge=0),
    c: int = Query(ge=0),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Precedentes (lo que lee la fórmula de la celda) y dependientes (las fórmulas que leen la celda)."""
    return service.trace(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id, r, c)


@router.get("/{workbook_id}/watches")
def watches(
    workbook_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Ventana Inspección: las celdas que se vigilan en el libro, con su valor y su fórmula."""
    return service.watch_values(db, service.get(db, ctx.require_org().id, workbook_id))


@router.get("/{workbook_id}/sheets/{sheet_id}/charts")
def charts(
    workbook_id: UUID,
    sheet_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Los datos de los gráficos de la hoja, leídos de sus celdas (el navegador solo los dibuja)."""
    return service.chart_values(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id)


@router.get("/{workbook_id}/sheets/{sheet_id}/slicers")
def slicers(
    workbook_id: UUID,
    sheet_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Los botones de las segmentaciones de datos de la hoja: los elementos de su campo, cuáles están elegidos y
    cuáles tienen datos con los demás filtros (el navegador solo los dibuja)."""
    return service.slicer_values(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id)


class ChartPreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chart: dict[str, Any]


@router.post("/{workbook_id}/sheets/{sheet_id}/charts/preview")
def chart_preview(
    workbook_id: UUID,
    sheet_id: UUID,
    body: ChartPreviewIn,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Los datos de un gráfico que todavía no está en la hoja (vista previa de «Insertar gráfico»). No cambia nada."""
    return service.chart_preview(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id, body.chart)


class PivotSourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=600)


@router.post("/{workbook_id}/pivots/source")
def pivot_source(
    workbook_id: UUID,
    body: PivotSourceIn,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Los campos del origen de una tabla dinámica (títulos y tipo) y cuántos registros tiene. No cambia nada."""
    return service.pivot_source_info(db, service.get(db, ctx.require_org().id, workbook_id), body.source)


@router.get("/{workbook_id}/sheets/{sheet_id}/pivots/{pivot_id}/items")
def pivot_items(
    workbook_id: UUID,
    sheet_id: UUID,
    pivot_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,40}$"),
    field: str = Query(min_length=1, max_length=300),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Los elementos de un campo de una tabla dinámica, para su filtro (también los ocultos)."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    return service.pivot_items(db, wb, sheet_id, pivot_id, field)


@router.get("/{workbook_id}/sheets/{sheet_id}/evaluate")
def evaluate(
    workbook_id: UUID,
    sheet_id: UUID,
    r: int = Query(ge=0),
    c: int = Query(ge=0),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Evaluar fórmula: los pasos con los que se calcula la fórmula de la celda. Solo lee; no cambia el libro."""
    return service.evaluate_steps(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id, r, c)


@router.get("/{workbook_id}/sheets/{sheet_id}/region")
def region(
    workbook_id: UUID,
    sheet_id: UUID,
    r0: int = Query(ge=0),
    c0: int = Query(ge=0),
    r1: int = Query(ge=0),
    c1: int = Query(ge=0),
    expand: bool = Query(default=True),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """El rango que se ordenaría (con `expand`, el bloque de datos alrededor de la selección, como Excel), si
    parece tener encabezados y el título, el tipo de dato y los colores de cada columna (diálogo «Ordenar»)."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    sheet = next((s for s in service.live_sheets(db, wb.id) if s.id == sheet_id), None)
    if sheet is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    try:
        rect = Rect.of(r0, c0, r1, c1)
    except ValueError as e:
        raise ApiError(422, "sheet.invalid_range", str(e)) from e
    settings = {**service.DEFAULT_SETTINGS, **(wb.settings or {})}
    return {"revision": wb.revision, **sorting.describe(db, sheet, rect, settings, expand=expand)}


@router.get("/{workbook_id}/sheets/{sheet_id}/cleanup")
def cleanup_survey(
    workbook_id: UUID,
    sheet_id: UUID,
    r0: int = Query(ge=0),
    c0: int = Query(ge=0),
    r1: int = Query(ge=0),
    c1: int = Query(ge=0),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Limpieza automática: cuántas celdas del rango tienen espacios de más, caracteres invisibles o números guardados
    como texto, y cuántas filas repiten otra. Solo lee."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    try:
        rect = Rect.of(r0, c0, r1, c1)
    except ValueError as e:
        raise ApiError(422, "sheet.invalid_range", str(e)) from e
    return service.cleanup_survey(db, wb, sheet_id, rect)


class SpellingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: spelling.Language
    ignore: list[Annotated[str, Field(max_length=spelling.MAX_WORD)]] = Field(default_factory=list, max_length=5000)


@router.post("/{workbook_id}/sheets/{sheet_id}/spelling")
def check_spelling(
    workbook_id: UUID,
    sheet_id: UUID,
    body: SpellingIn,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Revisar → Ortografía: las palabras de la hoja que no están en el diccionario. Solo lee."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    sheet = service._live_sheet(db, wb, sheet_id)
    return {"revision": wb.revision, **spelling.check(db, sheet.id, body.language, {x.casefold() for x in body.ignore})}


@router.get("/spelling/suggestions")
def spelling_suggestions(
    word: str = Query(min_length=1, max_length=spelling.MAX_WORD),
    language: spelling.Language = Query(),
    ctx: AuthContext = Depends(require_permission("data.read")),
) -> dict[str, Any]:
    ctx.require_org()
    return {"word": word, "suggestions": list(spelling.suggest(word, language))}


@router.get("/{workbook_id}/sheets/{sheet_id}/column-stats")
def column_stats(
    workbook_id: UUID,
    sheet_id: UUID,
    c: int = Query(ge=0),
    r0: int = Query(ge=0),
    r1: int = Query(ge=0),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Estadísticas de una columna (o de un tramo de ella). Solo lee."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    try:
        rect = Rect.of(r0, c, r1, c)
    except ValueError as e:
        raise ApiError(422, "sheet.invalid_range", str(e)) from e
    return service.column_statistics(db, wb, sheet_id, rect)


@router.get("/{workbook_id}/sheets/{sheet_id}/filter/values")
def filter_values(
    workbook_id: UUID,
    sheet_id: UUID,
    col: int = Query(ge=0),
    table: str | None = Query(default=None, min_length=1, max_length=32),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """La lista del botón de una columna del filtro (como Excel): los valores, tal como se ven, de las filas que dejan
    pasar las otras columnas (y de los datos nuevos de justo debajo), si hay vacías, el tipo de dato que más hay y los
    colores de relleno y de fuente. Con `table` (su id), la del botón de un encabezado de esa tabla (sus filas de
    datos, sin la de totales)."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    sheet = next((s for s in service.live_sheets(db, wb.id) if s.id == sheet_id), None)
    if sheet is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    if table is not None:
        found = next((t for t in tbl.load(sheet.tables) if t.id == table), None)
        if found is None:
            raise ApiError(404, "sheet.table_not_found", "La tabla ya no existe.")
        if not found.filters:
            raise ApiError(422, "sheet.table_no_filter", "La tabla no tiene botones de filtro.")
        state = found.filter_state()
    else:
        loaded = filtering.load(sheet.auto_filter)
        if loaded is None:
            raise ApiError(422, "sheet.no_filter", "La hoja no tiene filtro.")
        state = loaded
        state.range = filtering.extend_down(db, sheet, state.rect).to_list()
    if not state.range[1] <= col <= state.range[3]:
        raise ApiError(422, "sheet.filter_column", "Esa columna no está en el filtro.")
    settings = {**service.DEFAULT_SETTINGS, **(wb.settings or {})}
    return {"revision": wb.revision, **filtering.column_values(db, sheet, state, col, settings)}


@router.get("/{workbook_id}/sheets/{sheet_id}/cond-formats")
def cond_format_rules(
    workbook_id: UUID,
    sheet_id: UUID,
    r: int = Query(default=0, ge=0, lt=MAX_ROWS),
    c: int = Query(default=0, ge=0, lt=MAX_COLS),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Las reglas de formato condicional de la hoja (Administrar reglas), con sus fórmulas escritas desde la celda
    activa."""
    return service.cond_format_rules(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id, r, c)


@router.get("/{workbook_id}/sheets/{sheet_id}/cond-formats/marks")
def cond_format_marks(
    workbook_id: UUID,
    sheet_id: UUID,
    r0: int = Query(ge=0),
    c0: int = Query(ge=0),
    r1: int = Query(ge=0),
    c1: int = Query(ge=0),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """El formato condicional de un bloque de celdas, ya calculado: lo que se suma al formato de cada celda, las
    barras de datos y los iconos."""
    wb = service.get(db, ctx.require_org().id, workbook_id)
    try:
        rect = Rect.of(r0, c0, r1, c1)
    except ValueError as e:
        raise ApiError(422, "sheet.invalid_range", str(e)) from e
    return service.cond_format_marks(db, wb, sheet_id, rect)


@router.get("/{workbook_id}/sheets/{sheet_id}/validation")
def validation_rule(
    workbook_id: UUID,
    sheet_id: UUID,
    r: int = Query(ge=0, lt=MAX_ROWS),
    c: int = Query(ge=0, lt=MAX_COLS),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """La regla de validación de datos de una celda, con sus fórmulas escritas desde esa celda (como las muestra el
    cuadro de Excel con esa celda activa)."""
    return service.validation_rule(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id, r, c)


@router.get("/{workbook_id}/sheets/{sheet_id}/validation/list")
def validation_list(
    workbook_id: UUID,
    sheet_id: UUID,
    r: int = Query(ge=0, lt=MAX_ROWS),
    c: int = Query(ge=0, lt=MAX_COLS),
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Los elementos de la lista desplegable de una celda (validación «Lista»), tal como se ven en su origen."""
    return service.validation_choices(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id, r, c)


@router.get("/{workbook_id}/sheets/{sheet_id}/validation/invalid")
def validation_invalid(
    workbook_id: UUID,
    sheet_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Rodear con un círculo datos no válidos: las celdas con datos que no cumplen la regla de su celda."""
    return service.validation_invalid(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id)


@router.get("/{workbook_id}/accessibility")
def accessibility(
    workbook_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Revisar → Comprobar accesibilidad: errores, advertencias y sugerencias del libro, con el lugar de cada uno."""
    return service.accessibility(db, service.get(db, ctx.require_org().id, workbook_id))


@router.get("/{workbook_id}/sheets/{sheet_id}/errors")
def errors(
    workbook_id: UUID,
    sheet_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> list[dict[str, Any]]:
    """Celdas con error de la hoja (Fórmulas → Comprobar errores)."""
    return service.cell_errors(db, service.get(db, ctx.require_org().id, workbook_id), sheet_id)


@router.post("/{workbook_id}/ai", status_code=201)
def ask_ai(
    workbook_id: UUID,
    body: ai_runs.AskIn,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Pregunta o pide una propuesta a la IA de la hoja. Nunca cambia el libro: eso lo hace `…/apply`."""
    org = ctx.require_org()
    wb = service.get(db, org.id, workbook_id)
    if not ai_limiter.hit(f"sheet-ai:{ctx.user.id}"):
        raise ApiError(429, "assistant.rate_limited", "Llegaste al límite por hora. Intenta más tarde.", {"limit": 60})
    out = ai_runs.create(db, wb, ctx.user.id, body)
    audit.record(
        db,
        "workbook.ai",
        organization_id=org.id,
        user_id=ctx.user.id,
        target_type="workbook",
        target_id=wb.id,
        details={"task": body.task, "run": out["id"], "model": out["result"]["engine"]["model"]},
    )
    return out


@router.get("/{workbook_id}/ai")
def ai_history(
    workbook_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.read")),
    db: Session = Depends(get_db, scope="function"),
) -> list[dict[str, Any]]:
    return ai_runs.history(db, service.get(db, ctx.require_org().id, workbook_id))


@router.post("/{workbook_id}/ai/{run_id}/apply")
def apply_ai(
    workbook_id: UUID,
    run_id: UUID,
    body: ai_runs.ApplyIn,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """Una persona con permiso de edición autoriza la propuesta: se aplica como cualquier cambio, con deshacer."""
    org = ctx.require_org()
    wb = service.get(db, org.id, workbook_id, lock=True)
    out = ai_runs.apply(db, wb, ctx.user.id, run_id, body)
    audit.record(
        db,
        "workbook.ai_apply",
        organization_id=org.id,
        user_id=ctx.user.id,
        target_type="workbook",
        target_id=wb.id,
        details={"run": str(run_id), "revision": out["revision"]},
    )
    return out


@router.post("/{workbook_id}/ai/{run_id}/discard", status_code=204)
def discard_ai(
    workbook_id: UUID,
    run_id: UUID,
    ctx: AuthContext = Depends(require_permission("data.write")),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    ai_runs.discard(db, service.get(db, ctx.require_org().id, workbook_id), run_id)
    return Response(status_code=204)
