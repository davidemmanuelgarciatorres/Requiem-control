import type { CfRule } from './condformat';
import type { AutoFilter } from './filter';
import type { Outline } from './outline';
import type { PageSetup } from './print';
import type { Table } from './tables';
import type { ValidationRule } from './validation';

/** Tipos de REQUIEM Spreadsheet (coinciden con la API /api/workbooks). Filas y columnas empiezan en 0. */

export type CellValue = { t: 'n'; v: number } | { t: 's'; v: string } | { t: 'b'; v: boolean } | { t: 'e'; v: string };

export type BorderSide = { s: 'thin' | 'medium' | 'thick' | 'dashed' | 'dotted' | 'double'; c: string };

/** Formato de celda (solo lo distinto a lo predeterminado). Ver backend/app/sheets/styles.py. */
export type CellStyle = {
  b?: boolean; i?: boolean; u?: 'single' | 'double'; s?: boolean; ff?: string; fs?: number; fc?: string; bg?: string;
  ha?: 'left' | 'center' | 'right' | 'justify'; va?: 'top' | 'middle' | 'bottom'; wr?: boolean; ind?: number; nf?: string;
  bt?: BorderSide; bb?: BorderSide; bl?: BorderSide; br?: BorderSide;
  /** Subíndice o superíndice (toda la celda) · texto girado en grados (-90 a 90, positivo hacia arriba, como Excel) ·
   *  texto vertical (letras una debajo de otra) · reducir hasta ajustar. */
  ts?: 'sub' | 'super'; rot?: number; vt?: boolean; sh?: boolean;
  /** Estilo de celda aplicado (Inicio → Estilos de celda; su nombre en inglés, como lo guarda Excel). */
  cn?: string;
  /** Hipervínculo (Insertar → Vínculo): viaja con la celda, como su formato. Ver model/links.ts. */
  lk?: CellLink;
  /** Imagen en la celda (Insertar → Imagen en celda): una imagen del libro, ajustada a la celda sin deformarse. */
  im?: { id: string; alt?: string };
  /** Casilla (Insertar → Casilla): VERDADERO se ve marcada; FALSO o vacía, sin marcar. */
  cb?: boolean;
};
/** Una dirección (`u`: web, correo, teléfono…) o un lugar de este libro (`l`: `Hoja2!A1` o un nombre), con su
 *  información en pantalla (`t`). */
export type CellLink = { u?: string; l?: string; t?: string };
export type StylePatch = { [K in keyof CellStyle]?: CellStyle[K] | null };

export type Cell = { r: number; c: number; i: string | null; v: CellValue | null; s: CellStyle | null };

export type SheetMeta = {
  id: string; name: string; position: number; color: string | null; hidden: boolean;
  row_count: number; col_count: number; frozen_rows: number; frozen_cols: number;
  col_widths: Record<string, number>; row_heights: Record<string, number>;
  hidden_rows: [number, number][]; hidden_cols: [number, number][]; merges: [number, number, number, number][];
  /** Diseño de página (solo lo distinto a lo predeterminado; ver model/print.ts). */
  page_setup?: Partial<PageSetup>;
  /** Filtro de la hoja (Datos → Filtrar); vacío si no tiene. Ver model/filter.ts. */
  auto_filter?: Partial<AutoFilter>;
  /** Reglas de validación de datos (Datos → Validación de datos). Ver model/validation.ts. */
  validations?: ValidationRule[];
  /** Reglas de formato condicional, en orden de prioridad (Inicio → Formato condicional). Ver model/condformat.ts. */
  cond_formats?: CfRule[];
  /** Tablas de la hoja (Insertar → Tabla). Ver model/tables.ts. */
  tables?: Table[];
  /** Esquema (Datos → Agrupar): niveles de filas y columnas y grupos contraídos. Ver model/outline.ts. */
  outline?: Outline;
  /** Fórmulas → Ventana Inspección: las celdas de la hoja que se vigilan, [fila, columna]. Ver model/watches.ts. */
  watches?: [number, number][];
  /** Objetos de dibujo (imágenes, formas, cuadros de texto e íconos), de abajo hacia arriba. Ver model/drawings.ts. */
  objects?: unknown[];
  /** Tablas dinámicas que están en la hoja (Insertar → Tabla dinámica). Ver model/pivots.ts. */
  pivots?: unknown[];
};

/** Nombre definido: `scope` es la hoja donde vale (null = todo el libro). La fórmula lleva hoja y referencias fijas. */
export type DefinedName = { name: string; scope: string | null; formula: string; comment: string | null };

/** Vista personalizada (Vista → Vistas personalizadas): cómo se ve el libro, con un nombre. `null` en lo de cada hoja:
 * la vista no lo incluye (las dos casillas al agregarla). */
export type CustomSheetView = {
  sheet: string; active: [number, number]; sel: [number, number, number, number]; top: [number, number]; frozen: [number, number];
  hidden_rows: number[][] | null; hidden_cols: number[][] | null; auto_filter: Record<string, unknown> | null; page_setup: Record<string, unknown> | null;
};
export type CustomView = {
  name: string; sheet: string; zoom: number; gridlines: boolean; headings: boolean; formulas: boolean; print: boolean; hidden: boolean;
  sheets: CustomSheetView[];
};

export type WorkbookSettings = { locale: 'es-MX' | 'es-ES' | 'en-US'; decimal: '.' | ','; dmy: boolean; timezone: string; calc: 'auto' | 'manual' };

export type Workbook = {
  id: string; name: string; revision: number; settings: WorkbookSettings; created_at: string; updated_at: string;
  deleted_at: string | null; sheets: SheetMeta[]; names: DefinedName[];
  /** Vistas personalizadas del libro (las ve todo el que lo abre). */
  views?: CustomView[];
  /** Al abrir, quien puede editar pide recalcular: libros de antes del motor de cálculo o con HOY(), AHORA()… */
  needs_recalc?: 'all' | 'volatile' | null;
};

export type WorkbookSummary = { id: string; name: string; sheet_count: number; updated_at: string; updated_by: string | null; deleted_at: string | null };

/** Operación del motor (se valida en el servidor). `inverse` de cada respuesta sirve para deshacer. */
export type Op = { type: string; sheet?: string; [key: string]: unknown };

export type OpsResult = {
  revision: number; op_id: number; inverse: Op[]; stale: boolean; new_sheet: string | null; refetch: string[];
  cells: (Cell & { sheet: string })[]; sheets: SheetMeta[]; names: DefinedName[]; views?: CustomView[];
  /** Datos extra de algunas operaciones (Reemplazar: cuántas veces, en cuántas celdas y cuántas se saltaron;
   * Ordenar: cuántas filas o columnas cambiaron de lugar; Insertar → Tabla: la tabla nueva; Convertir en rango: si la
   * tabla era demasiado grande para conservar su estilo como formato de las celdas). */
  info?: { replaced?: number; cells?: number; skipped?: number; moved?: number; table?: { id: string; name: string }; table_plain?: boolean;
    /** Filtro avanzado: cuántos registros pasan y, al copiar, dónde quedó el resultado (con sus títulos). */
    advanced?: { shown: number; total: number; range?: [number, number, number, number] };
    /** Datos → Subtotal: cuántos grupos se agregaron (o cuántas filas de subtotales se quitaron) y dónde quedó la lista. */
    subtotals?: { groups?: number; removed?: number; range: [number, number, number, number] };
    /** Tabla dinámica: la que se guardó (con el rango que ocupa) y cuántas se actualizaron. */
    pivot?: { id: string; name: string; range: [number, number, number, number] };
    pivots_refreshed?: number;
    /** Herramientas de datos: filas quitadas y únicas, celdas partidas (filas y columnas), celdas limpias y tamaño consolidado. */
    removed?: number; unique?: number; split_rows?: number; split_cols?: number; cleaned?: number; consolidated?: [number, number];
    /** Vista → Vistas personalizadas → Mostrar: lo que pone la página (la hoja activa, el zoom y lo que se muestra). */
    view?: { name: string; sheet: string; zoom: number; gridlines: boolean; headings: boolean; formulas: boolean };
  };
};

export type HistoryEntry = { id: number; revision: number; kind: string; by: string | null; at: string; summary: Record<string, number> };

/** Rectángulo inclusivo y normalizado. */
export type Rect = { r0: number; c0: number; r1: number; c1: number };

/** Rastreo de una celda: lo que lee su fórmula y las fórmulas que la leen. */
export type TraceResult = {
  formula: string | null;
  precedents: { sheet: string | null; name: string | null; label: string; range: [number, number, number, number] | null }[];
  dependents: { sheet: string; name: string; r: number; c: number }[];
};

/** Datos → Limpieza automática: cuántas celdas necesitan cada arreglo y cuántas filas repiten otra. */
export type CleanFix = 'trim' | 'nonprinting' | 'numbers';
export type CleanupSurvey = Record<CleanFix | 'duplicates' | 'cells' | 'revision', number> & { truncated: boolean };
/** Datos → Estadísticas de columna (`range` null: la columna está vacía). */
export type ColumnStats = {
  revision: number; col: number; range: [number, number, number, number] | null; truncated: boolean; rows: number; filled: number; empty: number; unique: number;
  kinds: { number: number; text: number; logical: number; error: number };
  numbers: { sum: number; average: number; median: number; min: number; max: number } | null;
  top: { value: string; count: number }[];
};

export type CellError = { r: number; c: number; i: string | null; error: string };
/** Revisar → Comprobar accesibilidad (lo calcula el servidor; ver backend/app/sheets/accessibility.py). */
export type A11yCode = 'alt_text' | 'table_header' | 'contrast' | 'merged' | 'link_text' | 'sheet_name';
export type A11yIssue = {
  code: A11yCode; severity: 'error' | 'warning' | 'tip'; sheet: string; sheet_name: string;
  r?: number; c?: number; r1?: number; c1?: number; object?: string; name?: string;
};
export type A11yReport = { issues: A11yIssue[]; counts: { error: number; warning: number; tip: number }; truncated: boolean };

export type ExportFormat = 'xlsx' | 'ods' | 'xml' | 'csv' | 'tsv' | 'txt' | 'json' | 'html' | 'sql';
/** Formatos que llevan el libro completo (los demás, solo la hoja actual). */
export const BOOK_FORMATS: ReadonlySet<ExportFormat> = new Set(['xlsx', 'ods', 'xml']);
export type ImportWarning = { code: string; count: number; sheets: string[]; items: string[] };
export type ImportReport = {
  format: 'xlsx' | 'xls' | 'ods' | 'xml' | 'html' | 'csv' | 'tsv';
  sheets: { name: string; cells: number; formulas: number; hidden: boolean }[];
  warnings: ImportWarning[];
  details: { delimiter?: string; encoding?: string; date1904?: boolean };
  /** Fórmulas comparadas con el resultado que guardó el archivo, sin comparar y distintas. */
  checked: number;
  unverified: number;
  mismatch_count: number;
  mismatches: { sheet: string; cell: string; formula: string; file: string; requiem: string }[];
};
export type ImportResult = { workbook: Workbook; report: ImportReport };
/** Importar al libro abierto: un lote más (con su inversa para deshacer) y el informe. */
export type ImportIntoResult = OpsResult & { report: ImportReport };
export type ImportPlace = { mode: 'sheets' | 'here'; sheet: string; r: number; c: number };
