import { api, downloadFile, uploadFile } from '../../lib/api';
import type { AIHistoryItem, AIRequest, AIRun } from './model/ai';
import type { ChartData, ChartFields } from './model/charts';
import type { CfMark, CfRule } from './model/condformat';
import type { EvalResult } from './model/evaluate';
import type { FindRequest, FindResult } from './model/find';
import type { FunctionInfo } from './model/formula';
import type { FilterValues } from './model/filter';
import type { PivotItem } from './model/pivots';
import type { SlicerData } from './model/slicers';
import type { SpellIssue, SpellLang } from './model/spelling';
import type { SortRegion } from './model/sort';
import type { SpecialRequest, SpecialResult } from './model/special';
import type { ListChoice, ValidationRule } from './model/validation';
import type { WatchItem } from './model/watches';
import type {
  A11yReport, Cell, CellError, CleanupSurvey, ColumnStats, ExportFormat, HistoryEntry, ImportIntoResult, ImportPlace, ImportResult, Op, OpsResult, Rect, TraceResult, Workbook, WorkbookSettings,
  WorkbookSummary,
} from './model/types';

const base = '/workbooks';

export const sheetsApi = {
  list: (trash = false) => api<WorkbookSummary[]>(`${base}${trash ? '?trash=true' : ''}`),
  create: (name?: string) => api<Workbook>(base, { method: 'POST', body: { name } }),
  get: (id: string) => api<Workbook>(`${base}/${id}`),
  update: (id: string, body: { name?: string; settings?: Partial<WorkbookSettings> }) => api<Workbook>(`${base}/${id}`, { method: 'PATCH', body }),
  duplicate: (id: string, name?: string) => api<Workbook>(`${base}/${id}/duplicate`, { method: 'POST', body: { name } }),
  trash: (id: string) => api<void>(`${base}/${id}`, { method: 'DELETE' }),
  purge: (id: string) => api<void>(`${base}/${id}?permanent=true`, { method: 'DELETE' }),
  restore: (id: string) => api<Workbook>(`${base}/${id}/restore`, { method: 'POST' }),
  cells: (id: string, sheet: string, r: Rect, signal?: AbortSignal) =>
    api<{ revision: number; cells: Cell[]; used: [number, number] | null; truncated: boolean }>(
      `${base}/${id}/sheets/${sheet}/cells?r0=${r.r0}&c0=${r.c0}&r1=${r.r1}&c1=${r.c1}`, { signal }),
  ops: (id: string, ops: Op[], baseRevision: number, kind: 'edit' | 'undo' | 'redo' = 'edit') =>
    api<OpsResult>(`${base}/${id}/ops`, { method: 'POST', body: { ops, base_revision: baseRevision, kind } }),
  history: (id: string) => api<HistoryEntry[]>(`${base}/${id}/history`),
  /** Buscar (Inicio → Buscar y seleccionar). POST para que lo buscado no quede en la dirección. */
  find: (id: string, body: FindRequest) => api<FindResult>(`${base}/${id}/find`, { method: 'POST', body }),
  /** Inicio → Buscar y seleccionar → Ir a especial: las celdas que cumplen lo elegido, como áreas (es una lectura; va
   * por POST porque lleva la selección). */
  special: (id: string, sheet: string, body: SpecialRequest) =>
    api<SpecialResult>(`${base}/${id}/sheets/${sheet}/special`, { method: 'POST', body }),
  functions: () => api<FunctionInfo[]>(`${base}/functions`),
  trace: (id: string, sheet: string, r: number, c: number) => api<TraceResult>(`${base}/${id}/sheets/${sheet}/trace?r=${r}&c=${c}`),
  /** Fórmulas → Evaluar fórmula: los pasos con los que se calcula la fórmula de la celda. */
  evaluate: (id: string, sheet: string, r: number, c: number) => api<EvalResult>(`${base}/${id}/sheets/${sheet}/evaluate?r=${r}&c=${c}`),
  /** Fórmulas → Ventana Inspección: las celdas que se vigilan en el libro, con su valor y su fórmula. */
  spelling: (id: string, sheet: string, language: SpellLang, ignore: string[]) =>
    api<{ revision: number; issues: SpellIssue[]; truncated: boolean }>(`${base}/${id}/sheets/${sheet}/spelling`, { method: 'POST', body: { language, ignore } }),
  suggestions: (word: string, language: SpellLang) =>
    api<{ word: string; suggestions: string[] }>(`${base}/spelling/suggestions?word=${encodeURIComponent(word)}&language=${language}`),
  askAI: (id: string, body: AIRequest) => api<AIRun>(`${base}/${id}/ai`, { method: 'POST', body }),
  applyAI: (id: string, run: string, items?: string[]) => api<OpsResult>(`${base}/${id}/ai/${run}/apply`, { method: 'POST', body: { items: items ?? null } }),
  discardAI: (id: string, run: string) => api<void>(`${base}/${id}/ai/${run}/discard`, { method: 'POST' }),
  aiHistory: (id: string) => api<AIHistoryItem[]>(`${base}/${id}/ai`),
  watches: (id: string) => api<{ revision: number; watches: WatchItem[] }>(`${base}/${id}/watches`),
  /** Insertar → Imagen: sube la imagen al libro (el servidor la revisa y la vuelve a codificar); después la usa un objeto. */
  uploadImage: (id: string, file: File) => uploadFile<{ id: string; width: number; height: number; mime: string }>(`${base}/${id}/images`, file),
  /** Los datos de los gráficos de la hoja (los lee y calcula el servidor), por identificador del gráfico. */
  charts: (id: string, sheet: string) =>
    api<{ revision: number; charts: Record<string, ChartData>; truncated: boolean }>(`${base}/${id}/sheets/${sheet}/charts`),
  /** Los datos de un gráfico que todavía no está en la hoja (la vista previa de Insertar gráfico y Seleccionar datos). */
  chartPreview: (id: string, sheet: string, chart: Partial<ChartFields>) =>
    api<{ revision: number; chart: ChartData; truncated: boolean }>(`${base}/${id}/sheets/${sheet}/charts/preview`, { method: 'POST', body: { chart } }),
  /** Los botones de las segmentaciones de datos de la hoja (elementos, elegidos y con datos; los arma el servidor). */
  slicers: (id: string, sheet: string) => api<{ revision: number; slicers: SlicerData[] }>(`${base}/${id}/sheets/${sheet}/slicers`),
  /** Crear tabla dinámica: revisa el origen (sus campos, si son números, fechas o texto, y cuántos registros tiene). */
  pivotSource: (id: string, source: string) =>
    api<{ revision: number; source: string; sheet: string; range: [number, number, number, number]; heads: string[]; kinds: string[]; records: number }>(
      `${base}/${id}/pivots/source`, { method: 'POST', body: { source } }),
  /** Los elementos de un campo de una tabla dinámica (su botón de filtro), con los que están ocultos. */
  pivotItems: (id: string, sheet: string, pivot: string, field: string) =>
    api<{ revision: number; items: PivotItem[]; truncated: boolean }>(
      `${base}/${id}/sheets/${sheet}/pivots/${encodeURIComponent(pivot)}/items?field=${encodeURIComponent(field)}`),
  errors: (id: string, sheet: string) => api<CellError[]>(`${base}/${id}/sheets/${sheet}/errors`),
  /** Revisar → Comprobar accesibilidad de todo el libro. */
  accessibility: (id: string) => api<A11yReport>(`${base}/${id}/accessibility`),
  /** Ordenar: el rango que se ordenaría (con `expand`, el bloque de datos de la selección), encabezados y títulos. */
  region: (id: string, sheet: string, r: Rect, expand: boolean) =>
    api<SortRegion>(`${base}/${id}/sheets/${sheet}/region?r0=${r.r0}&c0=${r.c0}&r1=${r.r1}&c1=${r.c1}&expand=${expand}`),
  /** Limpieza automática: qué se puede arreglar en un rango. */
  cleanup: (id: string, sheet: string, r: Rect) =>
    api<CleanupSurvey>(`${base}/${id}/sheets/${sheet}/cleanup?r0=${r.r0}&c0=${r.c0}&r1=${r.r1}&c1=${r.c1}`),
  /** Estadísticas de una columna, de la fila `r0` a la `r1`. */
  columnStats: (id: string, sheet: string, c: number, r0: number, r1: number) =>
    api<ColumnStats>(`${base}/${id}/sheets/${sheet}/column-stats?c=${c}&r0=${r0}&r1=${r1}`),
  /** La lista del botón de una columna del filtro (valores, vacías, tipo de dato y colores). */
  /** La lista «Por valores» de una columna del filtro de la hoja o, con `table`, del filtro de esa tabla. */
  filterValues: (id: string, sheet: string, col: number, table?: string) =>
    api<FilterValues>(`${base}/${id}/sheets/${sheet}/filter/values?col=${col}${table ? `&table=${encodeURIComponent(table)}` : ''}`),
  /** Validación de datos: la regla de una celda, con sus fórmulas escritas desde esa celda (como las muestra el diálogo). */
  validationRule: (id: string, sheet: string, r: number, c: number) =>
    api<{ revision: number; rule: ValidationRule | null }>(`${base}/${id}/sheets/${sheet}/validation?r=${r}&c=${c}`),
  /** Los elementos de la lista desplegable de una celda (como se ven en su origen y lo que se escribe al elegirlos). */
  validationList: (id: string, sheet: string, r: number, c: number) =>
    api<{ revision: number; items: ListChoice[]; truncated: boolean }>(`${base}/${id}/sheets/${sheet}/validation/list?r=${r}&c=${c}`),
  /** «Rodear con un círculo datos no válidos»: las celdas con datos que no cumplen su regla. */
  validationInvalid: (id: string, sheet: string) =>
    api<{ revision: number; cells: [number, number][]; truncated: boolean }>(`${base}/${id}/sheets/${sheet}/validation/invalid`),
  /** Formato condicional: las reglas de la hoja con sus fórmulas escritas desde la celda (r, c) (Administrar reglas). */
  condRules: (id: string, sheet: string, r: number, c: number) =>
    api<{ revision: number; rules: CfRule[] }>(`${base}/${id}/sheets/${sheet}/cond-formats?r=${r}&c=${c}`),
  /** Cómo se ven las celdas de un bloque con el formato condicional (lo calcula el servidor). */
  condMarks: (id: string, sheet: string, r: Rect) =>
    api<{ revision: number; marks: CfMark[] }>(`${base}/${id}/sheets/${sheet}/cond-formats/marks?r0=${r.r0}&c0=${r.c0}&r1=${r.r1}&c1=${r.c1}`),
  importFile: (file: File) => uploadFile<ImportResult>(`${base}/import`, file),
  importInto: (id: string, file: File, place: ImportPlace, baseRevision: number) =>
    uploadFile<ImportIntoResult>(`${base}/${id}/import`, file, {
      mode: place.mode, sheet: place.sheet, r: String(place.r), c: String(place.c), base_revision: String(baseRevision),
    }),
  exportFile: (id: string, format: ExportFormat, sheet?: string) =>
    downloadFile(`${base}/${id}/export?format=${format}${sheet ? `&sheet=${sheet}` : ''}`),
};
