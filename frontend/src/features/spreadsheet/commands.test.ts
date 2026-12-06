import { describe, expect, it, vi } from 'vitest';
import { en } from '../../i18n/en';
import { es } from '../../i18n/es';
import { availableHandlers, type CommandContext } from './commands';
import { AVAILABLE_COMMANDS, MENUS } from './menus';
import type { SheetMeta } from './model/types';

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
};

/** Contexto donde cada acción es un espía: así se comprueba que ningún comando disponible queda sin efecto. */
function spyContext(rect = { r0: 2, c0: 1, r1: 4, c1: 3 }) {
  const calls: string[] = [];
  const spy = (name: string) => vi.fn(() => {
    calls.push(name);
    return Promise.resolve(null);
  });
  const ctx: CommandContext = {
    sheet: SHEET, rect, active: { r: rect.r0, c: rect.c0 }, activeStyle: { b: true, nf: '#,##0.00' },
    send: spy('send'), style: spy('style'), clipboard: spy('clipboard'), paste: spy('paste'), painter: spy('painter'), undo: spy('undo'),
    redo: spy('redo'), go: spy('go'), newWindow: spy('newWindow'), ask: spy('ask'), dialog: spy('dialog'), exportAs: spy('exportAs'),
    pageSetup: spy('pageSetup'), pageView: spy('pageView'),
    notify: spy('notify'), zoom: spy('zoom'),
    zoomToSelection: spy('zoomToSelection'), toggle: spy('toggle'), fullscreen: spy('fullscreen'), selectRange: vi.fn(() => true),
    workbook: { create: spy('create'), rename: spy('rename'), duplicate: spy('duplicate'), trash: spy('trash'), save: spy('save') },
    addSheet: spy('addSheet'), fill: spy('fill'), functions: spy('functions'), autosum: spy('autosum'), refStyle: spy('refStyle'),
    trace: spy('trace'), errorCheck: spy('errorCheck'), calc: spy('calc'), findReplace: spy('findReplace'), sort: spy('sort'),
    t: { goToPrompt: 'go', rowHeightPrompt: 'h', colWidthPrompt: 'w', invalidRef: 'bad', printAreaSet: 'area {ref}', pageBreakAdded: 'break {ref}', pageBreakHint: 'hint' },
  };
  return { ctx, calls };
}

describe('spreadsheet commands', () => {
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

  it('Buscar y Reemplazar abren el mismo panel en su modo', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.find!();
    h.replace!();
    expect((ctx.findReplace as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['find', 'replace']);
  });

  it('Ordenar de A a Z, de Z a A y el diálogo «Ordenar» usan el mismo flujo', () => {
    const { ctx } = spyContext();
    const h = availableHandlers(ctx);
    h.sortAsc!();
    h.sortDesc!();
    h.sort!();
    expect((ctx.sort as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(['asc', 'desc', 'dialog']);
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
      { type: 'clear', sheet: 's-1', range: [2, 1, 4, 3], what: 'formats' },
    ]);
    h.bold!(); // ya está en negrita → la quita
    h.decimalsMore!();
    expect((ctx.style as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([{ b: null }, { nf: '#,##0.000' }]);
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
