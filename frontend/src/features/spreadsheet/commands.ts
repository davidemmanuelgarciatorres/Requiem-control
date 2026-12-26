import { interpolate } from '../../lib/format';
import { a1, rectLabel, toList } from './model/a1';
import { filteredRowsOf, visibleBands } from './model/filter';
import { changeDecimals } from './model/numfmt';
import { fullSetup } from './model/print';
import type { CellStyle, ExportFormat, Op, OpsResult, Rect, SheetMeta, StylePatch } from './model/types';
import type { Pos } from './Grid';
import type { SpecialKind } from './model/special';

/** Insertar → Tabla dinámica, Diseño de tabla → Resumir con tabla dinámica y las pestañas «Analizar tabla dinámica» y
 * «Diseño de tabla dinámica» (cada id es el del menú). */
export const PIVOT_COMMANDS = [
  'pivotTable', 'summarizePivot', 'pivotRename', 'pivotOptions', 'pivotFieldSettings', 'pivotExpandField', 'pivotCollapseField', 'pivotRefresh',
  'pivotRefreshAll', 'pivotChangeSource', 'pivotClear', 'pivotMove', 'pivotDelete', 'pivotFieldList', 'pivotHeaders', 'pivotSubtotalsOff',
  'pivotSubtotalsBottom', 'pivotSubtotalsTop', 'pivotGrandOff', 'pivotGrandOn', 'pivotGrandRows', 'pivotGrandCols', 'pivotCompact', 'pivotOutline',
  'pivotTabular', 'pivotStyleLight', 'pivotStyleMedium', 'pivotStyleNone', 'pivotChart',
] as const;
export type PivotCommand = (typeof PIVOT_COMMANDS)[number];
/** Segmentaciones de datos: Insertar (y Datos, Diseño de tabla y Analizar tabla dinámica) → Segmentación de datos, y la
 * pestaña contextual «Segmentación» con una segmentación elegida. */
export const SLICER_COMMANDS = ['slicers', 'slicerSettings', 'slicerItems', 'slicerClear'] as const;
export type SlicerCommand = (typeof SLICER_COMMANDS)[number];
/** Herramientas de datos (Inicio → Relleno rápido, Datos y Diseño de tabla; cada id es el del menú). */
export const DATA_COMMANDS = ['removeDuplicates', 'textToColumns', 'splitText', 'trimSpaces', 'autoClean', 'columnStats', 'consolidate', 'flashFill'] as const;
/** Menú IA (cada id es el del menú). */
export const AI_COMMANDS = ['aiAssistant', 'aiFormula', 'aiAnalyze', 'aiClean', 'aiReport', 'aiExplain', 'aiHistory'] as const;
export type AICommand = (typeof AI_COMMANDS)[number];
export type DataCommand = (typeof DATA_COMMANDS)[number];
export type ChartAction = 'insert' | 'changeType' | 'selectData' | 'switchRowCol' | 'elements' | 'colors' | 'saveImage';
export type ObjectAction =
  | 'image' | 'shapes' | 'icons' | 'textBox' | 'select' | 'align' | 'group' | 'ungroup' | 'pane' | 'format' | 'editText' | 'altText'
  | 'front' | 'forward' | 'backward' | 'back' | 'rotateRight' | 'rotateLeft' | 'flipV' | 'flipH' | 'duplicate' | 'delete';

/** Todo lo que necesitan los comandos; la página lo construye con su estado actual. */
export type CommandContext = {
  sheet: SheetMeta;
  rect: Rect;
  /** Todas las áreas elegidas (una sola, salvo con Ctrl+clic o «Ir a especial»); `rect` es la última. */
  areas: Rect[];
  active: Pos;
  activeStyle: CellStyle | null;
  send: (ops: Op[]) => Promise<OpsResult | null>;
  style: (patch: StylePatch) => void;
  clipboard: (action: 'cut' | 'copy') => void;
  paste: (mode: 'all' | 'values' | 'formats' | 'transposed') => void;
  painter: () => void;
  undo: () => void;
  redo: () => void;
  go: (path: string) => void;
  newWindow: () => void;
  ask: (label: string, initial: string, onOk: (value: string) => void) => void;
  dialog: (kind: 'info' | 'history' | 'settings' | 'shortcuts' | 'numberFormat' | 'import' | 'importInto' | 'export' | 'names' | 'defineName' | 'print' | 'orientation') => void;
  /** Diseño de página → Configurar página, abierto en una sección. */
  pageSetup: (section: 'page' | 'margins' | 'headerFooter' | 'sheet') => void;
  /** Vista normal o con los saltos de página dibujados en la hoja. */
  pageView: (mode: 'normal' | 'pageBreak') => void;
  /** «Descargar» con un formato ya elegido (p. ej. Desarrollador → Exportar XML). */
  exportAs: (format: ExportFormat) => void;
  notify: (message: string) => void;
  zoom: (z: number | ((z: number) => number)) => void;
  zoomToSelection: () => void;
  toggle: (what: 'gridlines' | 'headings' | 'formulaBar' | 'showFormulas' | 'outlineSymbols') => void;
  fullscreen: () => void;
  selectRange: (text: string) => boolean;
  workbook: { create: () => void; rename: () => void; duplicate: (open: boolean) => void; trash: () => void; save: () => void };
  addSheet: () => void;
  fill: (dir: 'down' | 'right') => void;
  /** Diálogo «Insertar función» (opcionalmente filtrado por familia o «recientes»). */
  functions: (family?: string) => void;
  autosum: () => void;
  refStyle: (kind: 'absolute' | 'relative' | 'mixed') => void;
  trace: () => void;
  errorCheck: () => void;
  /** Fórmulas → Evaluar fórmula: el cuadro con los pasos de la fórmula de la celda activa. */
  evaluateFormula: () => void;
  /** Fórmulas → Ventana Inspección: abre o cierra el panel con las celdas que se vigilan. */
  watchWindow: () => void;
  /** Inicio → Buscar y seleccionar → Ir a especial (el cuadro) o una de sus opciones directo (Fórmulas, Constantes,
   * Formato condicional y Validación de datos). */
  special: (kind?: SpecialKind) => void;
  /** Vista → Dividir ventana: divide la hoja en paneles arriba y a la izquierda de la celda activa, o quita la división. */
  split: () => void;
  customViews: () => void;
  symbol: () => void;
  accessibility: () => void;
  /** Revisar → Ortografía. */
  spelling: () => void;
  alternatingColors: () => void;
  checkbox: () => void;
  imageInCell: () => void;
  /** Inicio → Buscar y seleccionar: el panel «Buscar» o «Reemplazar». */
  findReplace: (mode: 'find' | 'replace') => void;
  /** Ordenar de A a Z, de Z a A (por la columna de la celda activa) o el diálogo «Ordenar». */
  sort: (mode: 'asc' | 'desc' | 'dialog') => void;
  /** Datos → Filtrar (activar o quitar), Borrar (los criterios) y Volver a aplicar. */
  filter: (action: 'toggle' | 'clear' | 'reapply') => void;
  /** Datos → Filtro avanzado (el cuadro con la lista, los criterios y, si se copia, el destino). */
  advancedFilter: () => void;
  /** Datos → Validación de datos (el diálogo, o empezando con una lista), Rodear con un círculo datos no válidos y Borrar
   * círculos de validación. */
  validation: (action: 'dialog' | 'list' | 'circle' | 'clearCircles') => void;
  /** Inicio → Formato condicional (reglas rápidas, galerías, nueva regla, borrar y administrar). */
  condFormat: () => void;
  /** Inicio → Estilos de celda (la galería de estilos integrados). */
  cellStyles: () => void;
  /** Insertar → Hipervínculo (Ctrl+K): el cuadro para insertar o modificar el vínculo de la celda activa. */
  link: () => void;
  /** Insertar → Tabla (el cuadro «Crear tabla»), Inicio → Dar formato como tabla (la galería de estilos) y, en Diseño de
   * tabla, cambiar el nombre o el tamaño de la tabla activa o convertirla en rango. */
  tables: (action: 'insert' | 'format' | 'rename' | 'resize' | 'convert') => void;
  /** Diseño de tabla → Opciones de estilo: activa o desactiva una opción de la tabla activa. */
  tableOption: (option: TableOption) => void;
  /** Inicio → Insertar celdas o Eliminar celdas (el diálogo; con filas o columnas completas, directo). */
  shiftCells: (mode: ShiftMode) => void;
  /** Datos → Agrupar y Desagrupar (con filas o columnas completas, directo; si no, pregunta), Mostrar u Ocultar detalle
   * (el grupo de la celda activa), Borrar esquema y Configuración del esquema. */
  outline: (action: OutlineAction) => void;
  /** Datos → Subtotales: el cuadro con la lista de la celda activa. */
  subtotals: () => void;
  calc: (kind: 'now' | 'auto' | 'manual') => void;
  /** Objetos de dibujo: Insertar → Imagen, Formas, Íconos y Cuadro de texto; Inicio → Seleccionar objetos; Diseño de
   * página → Alinear, Agrupar, Desagrupar y Panel de selección; y la pestaña «Formato de forma» del objeto elegido. */
  objects: (action: ObjectAction) => void;
  /** Insertar → Gráfico y la pestaña Diseño de gráfico. */
  charts: (action: ChartAction) => void;
  /** Tablas dinámicas (ver PIVOT_COMMANDS). */
  pivots: (command: PivotCommand) => void;
  /** Segmentaciones de datos (ver SLICER_COMMANDS). */
  slicers: (command: SlicerCommand) => void;
  /** Herramientas de datos (ver DATA_COMMANDS). */
  dataTools: (command: DataCommand) => void;
  /** IA en la hoja (ver AI_COMMANDS). */
  ai: (command: AICommand) => void;
  t: {
    goToPrompt: string; rowHeightPrompt: string; colWidthPrompt: string; invalidRef: string; printAreaSet: string; pageBreakAdded: string; pageBreakHint: string;
    tooManyBands: string;
  };
};

/** Comandos que trabajan sobre un solo rango: con varias áreas elegidas, Excel avisa «no se puede usar con selecciones
 * múltiples» en lugar de hacerlos en una sola área. Los demás usan todas las áreas (formato, estilos, borrar, ocultar,
 * formato condicional y validación) o no dependen de la selección. */
export const SINGLE_AREA_ONLY: ReadonlySet<string> = new Set([
  'printArea', 'cut', 'copy', 'paste', 'pasteValues', 'pasteFormats', 'pasteTransposed', 'formatPainter', 'merge', 'unmerge',
  'insertRowAbove', 'insertRowBelow', 'insertColLeft', 'insertColRight', 'deleteRows', 'deleteCols', 'insertCells', 'deleteCells',
  'rowHeight', 'colWidth', 'unhideRows', 'unhideCols', 'fillDown', 'fillRight', 'sortAsc', 'sortDesc', 'sort', 'filter', 'advancedFilter',
  'link', 'formatAsTable', 'table', 'group', 'ungroup', 'subtotals', 'zoomSelection', 'autosum', 'chart', 'pivotTable', 'summarizePivot',
  'defineName', 'slicers', 'removeDuplicates', 'textToColumns', 'splitText', 'autoClean', 'columnStats', 'consolidate', 'flashFill',
]);

/** Tramos de filas visibles que se eliminan de una vez (cada uno es una operación del lote). */
const MAX_BANDS = 150;

export type ShiftMode = 'insert' | 'delete';
export type OutlineAction = 'group' | 'ungroup' | 'showDetail' | 'hideDetail' | 'clear' | 'settings';
/** Las casillas de «Opciones de estilo de tabla» que ya funcionan (el botón de filtro llega con los filtros de tabla). */
export type TableOption = 'header' | 'totals' | 'banded_rows' | 'banded_cols' | 'first_col' | 'last_col' | 'filter_button';
/** Lo que se elige en «Insertar celdas» o «Eliminar celdas»: hacia dónde se desplazan las demás, o filas o columnas
 * completas. */
export type ShiftChoice = 'down' | 'right' | 'up' | 'left' | 'row' | 'col';

/** Lo que propone Excel según la forma de la selección: con más filas que columnas, desplazar hacia un lado; si no,
 * hacia abajo al insertar y hacia arriba al eliminar. */
export const defaultShift = (mode: ShiftMode, rect: Rect): ShiftChoice =>
  rect.r1 - rect.r0 > rect.c1 - rect.c0 ? (mode === 'insert' ? 'right' : 'left') : mode === 'insert' ? 'down' : 'up';

/** Con filas (o columnas) completas seleccionadas, Excel inserta o elimina filas (o columnas) sin preguntar. */
export function wholeLines(sheet: SheetMeta, rect: Rect): 'row' | 'col' | null {
  if (rect.c0 === 0 && rect.c1 >= sheet.col_count - 1) return 'row';
  if (rect.r0 === 0 && rect.r1 >= sheet.row_count - 1) return 'col';
  return null;
}

/** Eliminar filas: como Excel, con un filtro (el de la hoja o el de una tabla) ocultando filas solo se eliminan las
 * que se ven (de abajo hacia arriba). null: son demasiados tramos para un solo cambio. */
function deleteRowsOps(sheet: SheetMeta, rect: Rect): Op[] | null {
  const bands = visibleBands(rect.r0, rect.r1, filteredRowsOf(sheet)).reverse();
  if (bands.length > MAX_BANDS) return null;
  return bands.map(([a, b]) => ({ type: 'delete_rows', sheet: sheet.id, at: a, count: b - a + 1 }));
}

/** Las operaciones de Insertar o Eliminar celdas con lo elegido (null: el filtro deja demasiados tramos de filas). Con
 * columnas completas, «toda la fila» inserta una (no mil); igual al revés, como los comandos de filas y columnas. */
export function shiftOps(sheet: SheetMeta, rect: Rect, mode: ShiftMode, choice: ShiftChoice): Op[] | null {
  const s = sheet.id;
  if (choice === 'row') {
    if (mode === 'delete') return deleteRowsOps(sheet, rect);
    const count = rect.r0 === 0 && rect.r1 >= sheet.row_count - 1 ? 1 : rect.r1 - rect.r0 + 1;
    return [{ type: 'insert_rows', sheet: s, at: rect.r0, count }];
  }
  if (choice === 'col') {
    if (mode === 'delete') return [{ type: 'delete_cols', sheet: s, at: rect.c0, count: rect.c1 - rect.c0 + 1 }];
    const count = rect.c0 === 0 && rect.c1 >= sheet.col_count - 1 ? 1 : rect.c1 - rect.c0 + 1;
    return [{ type: 'insert_cols', sheet: s, at: rect.c0, count }];
  }
  return [{ type: mode === 'insert' ? 'insert_cells' : 'delete_cells', sheet: s, range: toList(rect), shift: choice }];
}

const sizePrompt = (ctx: CommandContext, axis: 'row' | 'col') => {
  const { sheet, rect } = ctx;
  const current = axis === 'row' ? sheet.row_heights[String(rect.r0)] ?? 24 : sheet.col_widths[String(rect.c0)] ?? 100;
  ctx.ask(axis === 'row' ? ctx.t.rowHeightPrompt : ctx.t.colWidthPrompt, String(current), (v) => {
    const n = Math.round(Number(v));
    const [lo, hi] = axis === 'row' ? [4, 800] : [16, 2000];
    if (!Number.isFinite(n) || n < lo || n > hi) return;
    const [start, end] = axis === 'row' ? [rect.r0, rect.r1] : [rect.c0, rect.c1];
    void ctx.send([{ type: 'resize', sheet: sheet.id, axis, start, end, size: n }]);
  });
};

/** Comandos disponibles (los mismos ids que `menus.ts`; una prueba exige que cada opción disponible tenga el suyo). */
/** Tramos [inicio, fin] ordenados y sin encimarse (los que se tocan se juntan). */
export function mergeSpans(list: [number, number][]): [number, number][] {
  const out: [number, number][] = [];
  for (const [a, b] of [...list].sort((x, y) => x[0] - y[0])) {
    const last = out[out.length - 1];
    if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
}

export function availableHandlers(ctx: CommandContext): Record<string, () => void> {
  const { sheet, rect, areas, active, activeStyle: st } = ctx;
  const s = sheet.id;
  // Borrar con varias áreas: una sola operación (un solo deshacer).
  const where = areas.length > 1 ? { ranges: areas.map(toList) } : { range: toList(rect) };
  // Ocultar filas o columnas de varias áreas: cada tramo (sin repetir) es una operación del mismo cambio.
  const hideAll = (axis: 'row' | 'col') => {
    const spans = mergeSpans(areas.map((x) => (axis === 'row' ? [x.r0, x.r1] : [x.c0, x.c1]) as [number, number]));
    if (spans.length > MAX_BANDS) return ctx.notify(ctx.t.tooManyBands);
    send(...spans.map(([start, end]) => ({ type: 'hide', sheet: s, axis, start, end })));
  };
  const rows = rect.r1 - rect.r0 + 1;
  const cols = rect.c1 - rect.c0 + 1;
  // Con columnas completas seleccionadas, «insertar fila» agrega una (no mil); igual con filas completas.
  const newRows = rect.r0 === 0 && rect.r1 >= sheet.row_count - 1 ? 1 : rows;
  const newCols = rect.c0 === 0 && rect.c1 >= sheet.col_count - 1 ? 1 : cols;
  const send = (...ops: Op[]) => void ctx.send(ops);
  const toggle = (k: 'b' | 'i' | 's' | 'wr' | 'sh') => ctx.style({ [k]: st?.[k] ? null : true });
  return {
    // Archivo
    new: () => ctx.workbook.create(),
    open: () => ctx.go('/sheets'),
    recent: () => ctx.go('/sheets'),
    save: () => ctx.workbook.save(),
    saveAs: () => ctx.workbook.duplicate(true),
    saveCopy: () => ctx.workbook.duplicate(false),
    rename: () => ctx.workbook.rename(),
    info: () => ctx.dialog('info'),
    import: () => ctx.dialog('import'),
    export: () => ctx.dialog('export'),
    download: () => ctx.dialog('export'),
    print: () => ctx.dialog('print'),
    printPreview: () => ctx.dialog('print'),
    printView: () => ctx.dialog('print'),
    margins: () => ctx.pageSetup('margins'),
    pageOrientation: () => ctx.pageSetup('page'),
    paperSize: () => ctx.pageSetup('page'),
    scale: () => ctx.pageSetup('page'),
    fitToPage: () => ctx.pageSetup('page'),
    header: () => ctx.pageSetup('headerFooter'),
    footer: () => ctx.pageSetup('headerFooter'),
    // Como Excel: «Área de impresión» usa la selección; «Saltos de página» empieza una página en la celda activa.
    printArea: () => {
      const setup = { ...fullSetup(sheet.page_setup), print_area: toList(rect) };
      void ctx.send([{ type: 'page_setup', sheet: s, setup }]).then((res) => {
        if (res) ctx.notify(interpolate(ctx.t.printAreaSet, { ref: rectLabel(rect, sheet.row_count, sheet.col_count) }));
      });
    },
    pageBreaks: () => {
      if (active.r === 0 && active.c === 0) {
        ctx.notify(ctx.t.pageBreakHint);
        return;
      }
      const cur = fullSetup(sheet.page_setup);
      const add = (list: number[], at: number) => (at > 0 ? [...new Set([...list, at])].sort((x, y) => x - y) : list);
      const setup = { ...cur, row_breaks: add(cur.row_breaks, active.r), col_breaks: add(cur.col_breaks, active.c) };
      void ctx.send([{ type: 'page_setup', sheet: s, setup }]).then((res) => {
        if (res) ctx.notify(interpolate(ctx.t.pageBreakAdded, { ref: a1(active.r, active.c) }));
      });
    },
    normalView: () => ctx.pageView('normal'),
    pageBreakPreview: () => ctx.pageView('pageBreak'),
    xmlImport: () => ctx.dialog('import'),
    getData: () => ctx.dialog('importInto'),
    importData: () => ctx.dialog('importInto'),
    xmlExport: () => ctx.exportAs('xml'),
    nameManager: () => ctx.dialog('names'),
    defineName: () => ctx.dialog('defineName'),
    history: () => ctx.dialog('history'),
    settings: () => ctx.dialog('settings'),
    trash: () => ctx.workbook.trash(),
    account: () => ctx.go('/settings'),
    helpLink: () => ctx.go('/help'),
    reportProblem: () => ctx.go('/help'),
    exit: () => ctx.go('/sheets'),
    // Portapapeles
    cut: () => ctx.clipboard('cut'),
    copy: () => ctx.clipboard('copy'),
    paste: () => ctx.paste('all'),
    pasteValues: () => ctx.paste('values'),
    pasteFormats: () => ctx.paste('formats'),
    pasteTransposed: () => ctx.paste('transposed'),
    formatPainter: () => ctx.painter(),
    // Fuente y alineación
    bold: () => toggle('b'),
    italic: () => toggle('i'),
    underline: () => ctx.style({ u: st?.u === 'single' ? null : 'single' }),
    doubleUnderline: () => ctx.style({ u: st?.u === 'double' ? null : 'double' }),
    strike: () => toggle('s'),
    subscript: () => ctx.style({ ts: st?.ts === 'sub' ? null : 'sub' }),
    superscript: () => ctx.style({ ts: st?.ts === 'super' ? null : 'super' }),
    alignLeft: () => ctx.style({ ha: 'left' }),
    alignCenter: () => ctx.style({ ha: 'center' }),
    alignRight: () => ctx.style({ ha: 'right' }),
    alignTop: () => ctx.style({ va: 'top' }),
    alignMiddle: () => ctx.style({ va: 'middle' }),
    alignBottom: () => ctx.style({ va: null }),
    wrap: () => toggle('wr'),
    orientation: () => ctx.dialog('orientation'),
    shrink: () => toggle('sh'),
    indentMore: () => ctx.style({ ind: Math.min(15, (st?.ind ?? 0) + 1) }),
    indentLess: () => ctx.style({ ind: (st?.ind ?? 0) > 1 ? (st?.ind ?? 1) - 1 : null }),
    merge: () => send({ type: 'merge', sheet: s, range: toList(rect) }),
    unmerge: () => send({ type: 'unmerge', sheet: s, range: toList(rect) }),
    numberFormat: () => ctx.dialog('numberFormat'),
    decimalsMore: () => ctx.style({ nf: changeDecimals(st?.nf, 1) }),
    decimalsLess: () => ctx.style({ nf: changeDecimals(st?.nf, -1) }),
    // Filas y columnas
    insertRowAbove: () => send({ type: 'insert_rows', sheet: s, at: rect.r0, count: newRows }),
    insertRowBelow: () => send({ type: 'insert_rows', sheet: s, at: rect.r1 + 1, count: newRows }),
    insertColLeft: () => send({ type: 'insert_cols', sheet: s, at: rect.c0, count: newCols }),
    insertColRight: () => send({ type: 'insert_cols', sheet: s, at: rect.c1 + 1, count: newCols }),
    deleteRows: () => {
      const ops = deleteRowsOps(sheet, rect);
      if (!ops) return ctx.notify(ctx.t.tooManyBands);
      if (ops.length) send(...ops);
    },
    deleteCols: () => send({ type: 'delete_cols', sheet: s, at: rect.c0, count: cols }),
    insertCells: () => ctx.shiftCells('insert'),
    deleteCells: () => ctx.shiftCells('delete'),
    rowHeight: () => sizePrompt(ctx, 'row'),
    colWidth: () => sizePrompt(ctx, 'col'),
    hideRows: () => hideAll('row'),
    unhideRows: () => send({ type: 'unhide', sheet: s, axis: 'row', start: Math.max(0, rect.r0 - 1), end: rect.r1 + 1 }),
    hideCols: () => hideAll('col'),
    unhideCols: () => send({ type: 'unhide', sheet: s, axis: 'col', start: Math.max(0, rect.c0 - 1), end: rect.c1 + 1 }),
    // `visible`: como Excel, las filas que oculta el filtro no se borran.
    clearAll: () => send({ type: 'clear', sheet: s, ...where, what: 'all', visible: true }),
    clearContents: () => send({ type: 'clear', sheet: s, ...where, what: 'contents', visible: true }),
    clearFormats: () => send({ type: 'clear', sheet: s, ...where, what: 'formats', visible: true }),
    fillDown: () => ctx.fill('down'),
    fillRight: () => ctx.fill('right'),
    find: () => ctx.findReplace('find'),
    replace: () => ctx.findReplace('replace'),
    sortAsc: () => ctx.sort('asc'),
    sortDesc: () => ctx.sort('desc'),
    sort: () => ctx.sort('dialog'),
    filter: () => ctx.filter('toggle'),
    clearFilter: () => ctx.filter('clear'),
    reapplyFilter: () => ctx.filter('reapply'),
    advancedFilter: () => ctx.advancedFilter(),
    validation: () => ctx.validation('dialog'),
    dropdown: () => ctx.validation('list'),
    circleInvalid: () => ctx.validation('circle'),
    clearCircles: () => ctx.validation('clearCircles'),
    conditionalFormat: () => ctx.condFormat(),
    cellStyles: () => ctx.cellStyles(),
    link: () => ctx.link(),
    formatAsTable: () => ctx.tables('format'),
    table: () => ctx.tables('insert'),
    // Diseño de tabla (menú contextual)
    renameTable: () => ctx.tables('rename'),
    resizeTable: () => ctx.tables('resize'),
    convertToRange: () => ctx.tables('convert'),
    tableStyles: () => ctx.tables('format'),
    tableHeaderRow: () => ctx.tableOption('header'),
    tableTotalRow: () => ctx.tableOption('totals'),
    tableBandedRows: () => ctx.tableOption('banded_rows'),
    tableBandedCols: () => ctx.tableOption('banded_cols'),
    tableFirstCol: () => ctx.tableOption('first_col'),
    tableLastCol: () => ctx.tableOption('last_col'),
    tableFilterButton: () => ctx.tableOption('filter_button'),
    // Esquema y subtotales
    group: () => ctx.outline('group'),
    ungroup: () => ctx.outline('ungroup'),
    showDetail: () => ctx.outline('showDetail'),
    hideDetail: () => ctx.outline('hideDetail'),
    clearOutline: () => ctx.outline('clear'),
    outlineSettings: () => ctx.outline('settings'),
    subtotals: () => ctx.subtotals(),
    goToSpecial: () => ctx.special(),
    selectFormulas: () => ctx.special('formulas'),
    selectConstants: () => ctx.special('constants'),
    selectCondFormats: () => ctx.special('cond_formats'),
    selectValidation: () => ctx.special('validation'),
    goTo: () => ctx.ask(ctx.t.goToPrompt, '', (v) => {
      if (!ctx.selectRange(v)) ctx.notify(ctx.t.invalidRef);
    }),
    // Insertar y vista
    insertSheet: () => ctx.addSheet(),
    gridlines: () => ctx.toggle('gridlines'),
    headings: () => ctx.toggle('headings'),
    formulaBar: () => ctx.toggle('formulaBar'),
    outlineSymbols: () => ctx.toggle('outlineSymbols'),
    zoomIn: () => ctx.zoom((z) => Math.min(2, Math.round((z + 0.1) * 10) / 10)),
    zoomOut: () => ctx.zoom((z) => Math.max(0.5, Math.round((z - 0.1) * 10) / 10)),
    zoom100: () => ctx.zoom(1),
    zoomSelection: () => ctx.zoomToSelection(),
    fullscreen: () => ctx.fullscreen(),
    freezePanes: () => send({ type: 'freeze', sheet: s, rows: active.r, cols: active.c }),
    freezeTopRow: () => send({ type: 'freeze', sheet: s, rows: 1, cols: 0 }),
    freezeFirstCol: () => send({ type: 'freeze', sheet: s, rows: 0, cols: 1 }),
    unfreeze: () => send({ type: 'freeze', sheet: s, rows: 0, cols: 0 }),
    split: () => ctx.split(),
    customViews: () => ctx.customViews(),
    symbol: () => ctx.symbol(),
    accessibility: () => ctx.accessibility(),
    spelling: () => ctx.spelling(),
    alternatingColors: () => ctx.alternatingColors(),
    checkbox: () => ctx.checkbox(),
    imageInCell: () => ctx.imageInCell(),
    newWindow: () => ctx.newWindow(),
    shortcuts: () => ctx.dialog('shortcuts'),
    // Fórmulas (fase 2)
    autosum: () => ctx.autosum(),
    function: () => ctx.functions(),
    insertFunction: () => ctx.functions(),
    functionLibrary: () => ctx.functions(),
    functionList: () => ctx.functions(),
    recentFunctions: () => ctx.functions('recent'),
    fnFinancial: () => ctx.functions('finance'),
    fnLogical: () => ctx.functions('logic'),
    fnText: () => ctx.functions('text'),
    fnDate: () => ctx.functions('date'),
    fnLookup: () => ctx.functions('lookup'),
    fnMath: () => ctx.functions('math'),
    fnStats: () => ctx.functions('stats'),
    fnEngineering: () => ctx.functions('engineering'),
    fnInfo: () => ctx.functions('info'),
    fnDatabase: () => ctx.functions('database'),
    refAbsolute: () => ctx.refStyle('absolute'),
    refRelative: () => ctx.refStyle('relative'),
    refMixed: () => ctx.refStyle('mixed'),
    tracePrecedents: () => ctx.trace(),
    traceDependents: () => ctx.trace(),
    errorCheck: () => ctx.errorCheck(),
    evaluate: () => ctx.evaluateFormula(),
    watchWindow: () => ctx.watchWindow(),
    showFormulas: () => ctx.toggle('showFormulas'),
    calcNow: () => ctx.calc('now'),
    calcSheet: () => ctx.calc('now'),
    calcAuto: () => ctx.calc('auto'),
    calcManual: () => ctx.calc('manual'),
    // Objetos de dibujo
    image: () => ctx.objects('image'),
    imageOverCells: () => ctx.objects('image'),
    shapes: () => ctx.objects('shapes'),
    icons: () => ctx.objects('icons'),
    textBox: () => ctx.objects('textBox'),
    selectObjects: () => ctx.objects('select'),
    alignObjects: () => ctx.objects('align'),
    groupObjects: () => ctx.objects('group'),
    ungroupObjects: () => ctx.objects('ungroup'),
    selectionPane: () => ctx.objects('pane'),
    objectFormat: () => ctx.objects('format'),
    editText: () => ctx.objects('editText'),
    altText: () => ctx.objects('altText'),
    bringToFront: () => ctx.objects('front'),
    bringForward: () => ctx.objects('forward'),
    sendBackward: () => ctx.objects('backward'),
    sendToBack: () => ctx.objects('back'),
    rotateRight: () => ctx.objects('rotateRight'),
    rotateLeft: () => ctx.objects('rotateLeft'),
    flipVertical: () => ctx.objects('flipV'),
    flipHorizontal: () => ctx.objects('flipH'),
    duplicateObjects: () => ctx.objects('duplicate'),
    deleteObjects: () => ctx.objects('delete'),
    chart: () => ctx.charts('insert'),
    changeChartType: () => ctx.charts('changeType'),
    selectData: () => ctx.charts('selectData'),
    switchRowCol: () => ctx.charts('switchRowCol'),
    chartElements: () => ctx.charts('elements'),
    chartColors: () => ctx.charts('colors'),
    saveChartImage: () => ctx.charts('saveImage'),
    ...Object.fromEntries(PIVOT_COMMANDS.map((id) => [id, () => ctx.pivots(id)])),
    ...Object.fromEntries(SLICER_COMMANDS.map((id) => [id, () => ctx.slicers(id)])),
    ...Object.fromEntries(DATA_COMMANDS.map((id) => [id, () => ctx.dataTools(id)])),
    ...Object.fromEntries(AI_COMMANDS.map((id) => [id, () => ctx.ai(id)])),
  };
}
