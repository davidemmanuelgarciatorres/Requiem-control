import { toList } from './model/a1';
import { changeDecimals } from './model/numfmt';
import type { CellStyle, ExportFormat, Op, OpsResult, Rect, SheetMeta, StylePatch } from './model/types';
import type { Pos } from './Grid';

/** Todo lo que necesitan los comandos; la página lo construye con su estado actual. */
export type CommandContext = {
  sheet: SheetMeta;
  rect: Rect;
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
  dialog: (kind: 'info' | 'history' | 'settings' | 'shortcuts' | 'numberFormat' | 'import' | 'importInto' | 'export' | 'names' | 'defineName') => void;
  /** «Descargar» con un formato ya elegido (p. ej. Desarrollador → Exportar XML). */
  exportAs: (format: ExportFormat) => void;
  notify: (message: string) => void;
  zoom: (z: number | ((z: number) => number)) => void;
  zoomToSelection: () => void;
  toggle: (what: 'gridlines' | 'headings' | 'formulaBar' | 'showFormulas') => void;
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
  calc: (kind: 'now' | 'auto' | 'manual') => void;
  t: { goToPrompt: string; rowHeightPrompt: string; colWidthPrompt: string; invalidRef: string };
};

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
export function availableHandlers(ctx: CommandContext): Record<string, () => void> {
  const { sheet, rect, active, activeStyle: st } = ctx;
  const s = sheet.id;
  const rows = rect.r1 - rect.r0 + 1;
  const cols = rect.c1 - rect.c0 + 1;
  // Con columnas completas seleccionadas, «insertar fila» agrega una (no mil); igual con filas completas.
  const newRows = rect.r0 === 0 && rect.r1 >= sheet.row_count - 1 ? 1 : rows;
  const newCols = rect.c0 === 0 && rect.c1 >= sheet.col_count - 1 ? 1 : cols;
  const send = (...ops: Op[]) => void ctx.send(ops);
  const toggle = (k: 'b' | 'i' | 's' | 'wr') => ctx.style({ [k]: st?.[k] ? null : true });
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
    alignLeft: () => ctx.style({ ha: 'left' }),
    alignCenter: () => ctx.style({ ha: 'center' }),
    alignRight: () => ctx.style({ ha: 'right' }),
    alignTop: () => ctx.style({ va: 'top' }),
    alignMiddle: () => ctx.style({ va: 'middle' }),
    alignBottom: () => ctx.style({ va: null }),
    wrap: () => toggle('wr'),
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
    deleteRows: () => send({ type: 'delete_rows', sheet: s, at: rect.r0, count: rows }),
    deleteCols: () => send({ type: 'delete_cols', sheet: s, at: rect.c0, count: cols }),
    rowHeight: () => sizePrompt(ctx, 'row'),
    colWidth: () => sizePrompt(ctx, 'col'),
    hideRows: () => send({ type: 'hide', sheet: s, axis: 'row', start: rect.r0, end: rect.r1 }),
    unhideRows: () => send({ type: 'unhide', sheet: s, axis: 'row', start: Math.max(0, rect.r0 - 1), end: rect.r1 + 1 }),
    hideCols: () => send({ type: 'hide', sheet: s, axis: 'col', start: rect.c0, end: rect.c1 }),
    unhideCols: () => send({ type: 'unhide', sheet: s, axis: 'col', start: Math.max(0, rect.c0 - 1), end: rect.c1 + 1 }),
    clearAll: () => send({ type: 'clear', sheet: s, range: toList(rect), what: 'all' }),
    clearContents: () => send({ type: 'clear', sheet: s, range: toList(rect), what: 'contents' }),
    clearFormats: () => send({ type: 'clear', sheet: s, range: toList(rect), what: 'formats' }),
    fillDown: () => ctx.fill('down'),
    fillRight: () => ctx.fill('right'),
    goTo: () => ctx.ask(ctx.t.goToPrompt, '', (v) => {
      if (!ctx.selectRange(v)) ctx.notify(ctx.t.invalidRef);
    }),
    // Insertar y vista
    insertSheet: () => ctx.addSheet(),
    gridlines: () => ctx.toggle('gridlines'),
    headings: () => ctx.toggle('headings'),
    formulaBar: () => ctx.toggle('formulaBar'),
    zoomIn: () => ctx.zoom((z) => Math.min(2, Math.round((z + 0.1) * 10) / 10)),
    zoomOut: () => ctx.zoom((z) => Math.max(0.5, Math.round((z - 0.1) * 10) / 10)),
    zoom100: () => ctx.zoom(1),
    zoomSelection: () => ctx.zoomToSelection(),
    fullscreen: () => ctx.fullscreen(),
    freezePanes: () => send({ type: 'freeze', sheet: s, rows: active.r, cols: active.c }),
    freezeTopRow: () => send({ type: 'freeze', sheet: s, rows: 1, cols: 0 }),
    freezeFirstCol: () => send({ type: 'freeze', sheet: s, rows: 0, cols: 1 }),
    unfreeze: () => send({ type: 'freeze', sheet: s, rows: 0, cols: 0 }),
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
    showFormulas: () => ctx.toggle('showFormulas'),
    calcNow: () => ctx.calc('now'),
    calcSheet: () => ctx.calc('now'),
    calcAuto: () => ctx.calc('auto'),
    calcManual: () => ctx.calc('manual'),
  };
}
