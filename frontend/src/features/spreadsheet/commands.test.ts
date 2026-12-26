import { describe, expect, it, vi } from 'vitest';
import { en } from '../../i18n/en';
import { es } from '../../i18n/es';
import { AI_COMMANDS, availableHandlers, DATA_COMMANDS, defaultShift, mergeSpans, PIVOT_COMMANDS, shiftOps, SINGLE_AREA_ONLY, SLICER_COMMANDS, wholeLines, type CommandContext } from './commands';
import { AVAILABLE_COMMANDS, MENUS } from './menus';
import type { Rect, SheetMeta } from './model/types';

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
};

/** Contexto donde cada acción es un espía: así se comprueba que ningún comando disponible queda sin efecto. */
function spyContext(rect = { r0: 2, c0: 1, r1: 4, c1: 3 }, extra: Rect[] = []) {
  const calls: string[] = [];
  const spy = (name: string) => vi.fn(() => {
    calls.push(name);
    return Promise.resolve(null);
  });
  const ctx: CommandContext = {
    sheet: SHEET, rect, areas: [...extra, rect], active: { r: rect.r0, c: rect.c0 }, activeStyle: { b: true, nf: '#,##0.00' },
    send: spy('send'), style: spy('style'), clipboard: spy('clipboard'), paste: spy('paste'), painter: spy('painter'), undo: spy('undo'),
    redo: spy('redo'), go: spy('go'), newWindow: spy('newWindow'), ask: spy('ask'), dialog: spy('dialog'), exportAs: spy('exportAs'),
    pageSetup: spy('pageSetup'), pageView: spy('pageView'),
    notify: spy('notify'), zoom: spy('zoom'),
    zoomToSelection: spy('zoomToSelection'), toggle: spy('toggle'), fullscreen: spy('fullscreen'), selectRange: vi.fn(() => true),
    workbook: { create: spy('create'), rename: spy('rename'), duplicate: spy('duplicate'), trash: spy('trash'), save: spy('save') },
    addSheet: spy('addSheet'), fill: spy('fill'), functions: spy('functions'), autosum: spy('autosum'), refStyle: spy('refStyle'),
    trace: spy('trace'), errorCheck: spy('errorCheck'), evaluateFormula: spy('evaluateFormula'), watchWindow: spy('watchWindow'), calc: spy('calc'), objects: spy('objects'), charts: spy('charts'), pivots: spy('pivots'), slicers: spy('slicers'), findReplace: spy('findReplace'), sort: spy('sort'),
    filter: spy('filter'), advancedFilter: spy('advancedFilter'), validation: spy('validation'), condFormat: spy('condFormat'), cellStyles: spy('cellStyles'), link: spy('link'), tables: spy('tables'), tableOption: spy('tableOption'),
    shiftCells: spy('shiftCells'), outline: spy('outline'), subtotals: spy('subtotals'), special: spy('special'), split: spy('split'), customViews: spy('customViews'), symbol: spy('symbol'), accessibility: spy('accessibility'), spelling: spy('spelling'), alternatingColors: spy('alternatingColors'), checkbox: spy('checkbox'), imageInCell: spy('imageInCell'), dataTools: spy('dataTools'), ai: spy('ai'),
    t: {
      goToPrompt: 'go', rowHeightPrompt: 'h', colWidthPrompt: 'w', invalidRef: 'bad', printAreaSet: 'area {ref}', pageBreakAdded: 'break {ref}', pageBreakHint: 'hint',
      tooManyBands: 'bands',
    },
  };
  return { ctx, calls };
}

describe('spreadsheet commands', () => {
  it('con varias áreas, borrar y ocultar usan todas en un solo cambio', () => {
    const { ctx } = spyContext({ r0: 8, c0: 0, r1: 8, c1: 2 }, [{ r0: 1, c0: 0, r1: 2, c1: 0 }, { r0: 2, c0: 4, r1: 5, c1: 4 }]);
    const h = availableHandlers(ctx);
    h.clearContents!();
    h.hideRows!();
    h.hideCols!();
    const batches = (ctx.send as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0]);
    expect(batches).toEqual([
      [{ type: 'clear', sheet: 's-1', ranges: [[1, 0, 2, 0], [2, 4, 5, 4], [8, 0, 8, 2]], what: 'contents', visible: true }],
      // Las filas 2-3 y 3-6 se juntan; la 9 va aparte.
      [{ type: 'hide', sheet: 's-1', axis: 'row', start: 1, end: 5 }, { type: 'hide', sheet: 's-1', axis: 'row', start: 8, end: 8 }],
      [{ type: 'hide', sheet: 's-1', axis: 'col', start: 0, end: 2 }, { type: 'hide', sheet: 's-1', axis: 'col', start: 4, end: 4 }],
    ]);
    expect(mergeSpans([[5, 6], [0, 1], [2, 4], [9, 9]])).toEqual([[0, 6], [9, 9]]);
  });

  it('los comandos de un solo rango (copiar, ordenar, combinar…) avisan con varias áreas; el formato y borrar no', () => {
    for (const id of ['copy', 'cut', 'paste', 'sortAsc', 'merge', 'insertRowAbove', 'fillDown', 'table', 'chart', 'pivotTable']) expect(SINGLE_AREA_ONLY.has(id)).toBe(true);
    for (const id of ['bold', 'clearContents', 'clearAll', 'hideRows', 'conditionalFormat', 'validation', 'cellStyles', 'numberFormat', 'undo']) expect(SINGLE_AREA_ONLY.has(id)).toBe(false);
    const handlers = availableHandlers(spyContext().ctx);
    for (const id of SINGLE_AREA_ONLY) expect(handlers[id], id).toBeTypeOf('function');
  });

  it('every menu option marked as available has a handler that does something', () => {
    const handlers = availableHandlers(spyContext().ctx);
    expect(AVAILABLE_COMMANDS.length).toBeGreaterThan(90);
    for (const id of AVAILABLE_COMMANDS) {
      const { ctx, calls } = spyContext();
      const fn = availableHandlers(ctx)[id];
      expect(fn, id).toBeTypeOf('function');
      fn!();
      expect(calls.length, `${id} no hizo nada`).toBeGreaterThan(0);
    }
    // Y no hay comandos sueltos que ningún menú use.
    expect(Object.keys(handlers).sort()).toEqual([...AVAILABLE_COMMANDS].sort());
  });

  it('subíndice, superíndice y «Reducir hasta ajustar» se ponen y se quitan; Orientación abre su diálogo', () => {
    const { ctx } = spyContext();
    ctx.activeStyle = { ts: 'sub', sh: true };
    const h = availableHandlers(ctx);
    h.subscript!();
    h.superscript!();
    h.shrink!();
    h.orientation!();
    expect((ctx.style as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([{ ts: null }, { ts: 'super' }, { sh: null }]);
    expect((ctx.dialog as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['orientation']);
  });

  it('Buscar y Reemplazar abren el mismo panel en su modo', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.find!();
    h.replace!();
    expect((ctx.findReplace as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['find', 'replace']);
  });

  it('Agrupar, Desagrupar, Mostrar u Ocultar detalle, Borrar esquema, Configuración y Subtotales', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    for (const id of ['group', 'ungroup', 'showDetail', 'hideDetail', 'clearOutline', 'outlineSettings', 'subtotals', 'outlineSymbols']) h[id]!();
    expect((ctx.outline as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['group', 'ungroup', 'showDetail', 'hideDetail', 'clear', 'settings']);
    expect(ctx.subtotals).toHaveBeenCalledTimes(1);
    expect((ctx.toggle as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['outlineSymbols']);
    // Como Excel, en Datos con sus atajos y en Vista la casilla de los símbolos.
    const data = MENUS.data.filter((i) => 'id' in i);
    expect(data.find((i) => 'id' in i && i.id === 'group')).toMatchObject({ shortcut: 'Alt+Shift+→' });
    expect(data.find((i) => 'id' in i && i.id === 'ungroup')).toMatchObject({ shortcut: 'Alt+Shift+←' });
    expect(MENUS.view.find((i) => 'id' in i && i.id === 'outlineSymbols')).toMatchObject({ shortcut: 'Ctrl+8' });
  });

  it('Ordenar de A a Z, de Z a A y el diálogo «Ordenar» usan el mismo flujo', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.sortAsc!();
    h.sortDesc!();
    h.sort!();
    expect((ctx.sort as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['asc', 'desc', 'dialog']);
  });

  it('Inicio → Estilos de celda abre la galería', () => {
    const { ctx } = spyContext();
    availableHandlers(ctx).cellStyles!();
    expect(ctx.cellStyles).toHaveBeenCalledTimes(1);
  });

  it('Insertar → Hipervínculo abre el cuadro del vínculo', () => {
    const { ctx } = spyContext();
    availableHandlers(ctx).link!();
    expect(ctx.link).toHaveBeenCalledTimes(1);
  });

  it('Insertar → Tabla abre «Crear tabla» y Dar formato como tabla, la galería de estilos', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.table!();
    h.formatAsTable!();
    expect((ctx.tables as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['insert', 'format']);
  });

  it('Diseño de tabla: nombre, tamaño, convertir en rango, estilos y las casillas de opciones de estilo', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    for (const id of ['renameTable', 'resizeTable', 'convertToRange', 'tableStyles']) h[id]!();
    expect((ctx.tables as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['rename', 'resize', 'convert', 'format']);
    for (const id of ['tableHeaderRow', 'tableTotalRow', 'tableBandedRows', 'tableFirstCol', 'tableLastCol', 'tableBandedCols', 'tableFilterButton']) h[id]!();
    expect((ctx.tableOption as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0]))
      .toEqual(['header', 'totals', 'banded_rows', 'first_col', 'last_col', 'banded_cols', 'filter_button']);
    expect(h.slicers).toBeDefined();
    expect(h.pivotChart).toBeDefined();
  });

  it('tablas dinámicas: Insertar, «Resumir con tabla dinámica» y las pestañas Analizar y Diseño llaman a su comando', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    for (const id of PIVOT_COMMANDS) h[id]!();
    expect((ctx.pivots as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([...PIVOT_COMMANDS]);
    // Cada opción de las dos pestañas contextuales está en el menú y tiene su comando.
    for (const item of [...MENUS.pivotAnalyze, ...MENUS.pivotDesign]) {
      if ('id' in item && item.id !== 'slicers') expect(PIVOT_COMMANDS).toContain(item.id);
    }
  });

  it('segmentaciones: Insertar, Datos, Diseño de tabla, Analizar y la pestaña «Segmentación» llaman a su comando', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    for (const id of SLICER_COMMANDS) h[id]!();
    expect((ctx.slicers as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([...SLICER_COMMANDS]);
    for (const menu of ['insert', 'data', 'tableDesign', 'pivotAnalyze'] as const) {
      expect(MENUS[menu].some((i) => 'id' in i && i.id === 'slicers')).toBe(true);
    }
    for (const id of ['slicerSettings', 'slicerItems', 'slicerClear']) expect(MENUS.slicerTools.some((i) => 'id' in i && i.id === id)).toBe(true);
  });

  it('herramientas de datos: cada opción llama a su comando y Quitar duplicados también está en Diseño de tabla', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    for (const id of DATA_COMMANDS) h[id]!();
    expect((ctx.dataTools as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([...DATA_COMMANDS]);
    for (const id of AI_COMMANDS) h[id]!();
    expect((ctx.ai as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([...AI_COMMANDS]);
    expect(MENUS.tableDesign.some((i) => 'id' in i && i.id === 'removeDuplicates')).toBe(true);
    expect(MENUS.home.find((i) => 'id' in i && i.id === 'flashFill')).toMatchObject({ shortcut: 'Ctrl+E' });
  });

  it('Filtrar, Borrar y Volver a aplicar usan el mismo flujo', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.filter!();
    h.clearFilter!();
    h.reapplyFilter!();
    expect((ctx.filter as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['toggle', 'clear', 'reapply']);
    // Datos → Filtro avanzado abre su cuadro.
    h.advancedFilter!();
    expect(ctx.advancedFilter).toHaveBeenCalledTimes(1);
  });

  it('con el filtro ocultando filas, eliminar filas solo quita las visibles (de abajo hacia arriba)', () => {
    const { ctx } = spyContext({ r0: 1, c0: 0, r1: 8, c1: 2 });
    // Filtro A1:C10 que oculta las filas 3-4 y 7 (índices desde 0).
    ctx.sheet = { ...SHEET, auto_filter: { range: [0, 0, 9, 2], columns: { 0: { kind: 'values', items: ['x'], blanks: false } }, hidden: [[3, 4], [7, 7]] } };
    availableHandlers(ctx).deleteRows!();
    expect((ctx.send as ReturnType<typeof vi.fn>).mock.calls[0]![0]).toEqual([
      { type: 'delete_rows', sheet: 's-1', at: 8, count: 1 },
      { type: 'delete_rows', sheet: 's-1', at: 5, count: 2 },
      { type: 'delete_rows', sheet: 's-1', at: 1, count: 2 },
    ]);
    // Sin filtro, una sola operación.
    const plain = spyContext({ r0: 1, c0: 0, r1: 8, c1: 2 });
    availableHandlers(plain.ctx).deleteRows!();
    expect((plain.ctx.send as ReturnType<typeof vi.fn>).mock.calls[0]![0]).toEqual([{ type: 'delete_rows', sheet: 's-1', at: 1, count: 8 }]);
  });

  it('no intenta eliminar cientos de tramos sueltos de una vez', () => {
    const { ctx } = spyContext({ r0: 1, c0: 0, r1: 999, c1: 0 });
    const hidden = Array.from({ length: 400 }, (_, i) => [2 + i * 2, 2 + i * 2]);
    ctx.sheet = { ...SHEET, auto_filter: { range: [0, 0, 999, 0], columns: { 0: { kind: 'average', below: false } }, hidden: hidden as [number, number][] } };
    availableHandlers(ctx).deleteRows!();
    expect(ctx.send).not.toHaveBeenCalled();
    expect(ctx.notify).toHaveBeenCalledWith('bands');
  });

  it('Insertar y Eliminar celdas: lo que propone Excel, filas o columnas completas sin preguntar y las operaciones exactas', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.insertCells!();
    h.deleteCells!();
    expect((ctx.shiftCells as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['insert', 'delete']);
    // Una celda o una fila de celdas: hacia abajo (o arriba); más filas que columnas: hacia un lado.
    expect(defaultShift('insert', { r0: 1, c0: 1, r1: 1, c1: 1 })).toBe('down');
    expect(defaultShift('delete', { r0: 1, c0: 1, r1: 1, c1: 4 })).toBe('up');
    expect(defaultShift('insert', { r0: 1, c0: 1, r1: 5, c1: 2 })).toBe('right');
    expect(defaultShift('delete', { r0: 1, c0: 1, r1: 5, c1: 2 })).toBe('left');
    expect(wholeLines(SHEET, { r0: 3, c0: 0, r1: 4, c1: 25 })).toBe('row');
    expect(wholeLines(SHEET, { r0: 0, c0: 2, r1: 999, c1: 2 })).toBe('col');
    expect(wholeLines(SHEET, { r0: 0, c0: 0, r1: 998, c1: 24 })).toBeNull();
    const rect = { r0: 1, c0: 1, r1: 2, c1: 2 };
    expect(shiftOps(SHEET, rect, 'insert', 'down')).toEqual([{ type: 'insert_cells', sheet: 's-1', range: [1, 1, 2, 2], shift: 'down' }]);
    expect(shiftOps(SHEET, rect, 'delete', 'left')).toEqual([{ type: 'delete_cells', sheet: 's-1', range: [1, 1, 2, 2], shift: 'left' }]);
    expect(shiftOps(SHEET, rect, 'insert', 'row')).toEqual([{ type: 'insert_rows', sheet: 's-1', at: 1, count: 2 }]);
    expect(shiftOps(SHEET, rect, 'insert', 'col')).toEqual([{ type: 'insert_cols', sheet: 's-1', at: 1, count: 2 }]);
    expect(shiftOps(SHEET, rect, 'delete', 'col')).toEqual([{ type: 'delete_cols', sheet: 's-1', at: 1, count: 2 }]);
    // «Toda la fila» al eliminar con el filtro ocultando filas: solo las visibles, como «Eliminar filas».
    const filtered: SheetMeta = { ...SHEET, auto_filter: { range: [0, 0, 9, 2], columns: {}, hidden: [[2, 2]] } };
    expect(shiftOps(filtered, { r0: 1, c0: 0, r1: 3, c1: 0 }, 'delete', 'row')).toEqual([
      { type: 'delete_rows', sheet: 's-1', at: 3, count: 1 },
      { type: 'delete_rows', sheet: 's-1', at: 1, count: 1 },
    ]);
    // Con la hoja entera seleccionada, «toda la fila» inserta una, no mil.
    expect(shiftOps(SHEET, { r0: 0, c0: 0, r1: 999, c1: 25 }, 'insert', 'row')).toEqual([{ type: 'insert_rows', sheet: 's-1', at: 0, count: 1 }]);
  });

  it('every menu option has a label in Spanish and English', () => {
    const ids = new Set(Object.values(MENUS).flat().flatMap((i) => ('id' in i ? [i.id] : [])));
    for (const id of ids) {
      expect((es.sheets.cmd as Record<string, string>)[id], id).toBeTruthy();
      expect((en.sheets.cmd as Record<string, string>)[id], id).toBeTruthy();
    }
  });

  it('builds the exact operations for rows, columns, formats and freezing', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.insertRowAbove!();
    h.deleteCols!();
    h.merge!();
    h.freezePanes!();
    h.clearFormats!();
    const sent = (ctx.send as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0][0]);
    expect(sent).toEqual([
      { type: 'insert_rows', sheet: 's-1', at: 2, count: 3 },
      { type: 'delete_cols', sheet: 's-1', at: 1, count: 3 },
      { type: 'merge', sheet: 's-1', range: [2, 1, 4, 3] },
      { type: 'freeze', sheet: 's-1', rows: 2, cols: 1 },
      { type: 'clear', sheet: 's-1', range: [2, 1, 4, 3], what: 'formats', visible: true },
    ]);
    h.bold!(); // ya está en negrita → la quita
    h.decimalsMore!();
    expect((ctx.style as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([{ b: null }, { nf: '#,##0.000' }]);
  });

  it('Formulas → Evaluate Formula and Watch Window are available and open their windows', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.evaluate!();
    h.watchWindow!();
    expect(ctx.evaluateFormula).toHaveBeenCalledTimes(1);
    expect(ctx.watchWindow).toHaveBeenCalledTimes(1);
    expect(AVAILABLE_COMMANDS).toEqual(expect.arrayContaining(['evaluate', 'watchWindow']));
  });

  it('inserting rows with whole columns selected adds one row, not a thousand', () => {
    const { ctx } = spyContext({ r0: 0, c0: 0, r1: 999, c1: 1 });
    availableHandlers(ctx).insertRowAbove!();
    expect((ctx.send as ReturnType<typeof vi.fn>).mock.calls[0]![0]).toEqual([{ type: 'insert_rows', sheet: 's-1', at: 0, count: 1 }]);
  });

  it('size prompts validate the range before resizing', () => {
    const { ctx } = spyContext();
    availableHandlers(ctx).colWidth!();
    const onOk = (ctx.ask as ReturnType<typeof vi.fn>).mock.calls[0]![2] as (v: string) => void;
    onOk('5'); // demasiado angosta: no se envía
    onOk('150');
    expect((ctx.send as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0][0])).toEqual([{ type: 'resize', sheet: 's-1', axis: 'col', start: 1, end: 3, size: 150 }]);
  });
});
