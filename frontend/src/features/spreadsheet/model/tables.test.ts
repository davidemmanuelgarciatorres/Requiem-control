import { describe, expect, it } from 'vitest';
import { TABLE_STYLE_DATA } from './tableStyleData';
import type { SheetMeta } from './types';
import {
  absRange, dataRect, escapeColumn, filtersOf, hasFilterButtons, parseTableRange, tableFilterOf, shownAxis, styleParts, subtotalFormula, TABLE_STYLE_GROUPS, tableAt, tableLook, themeColor, tint,
  totalChoiceOf, totalsCellAt, underTable, type Table,
} from './tables';

const table = (over: Partial<Table> = {}): Table => ({
  id: 't1', name: 'Tabla1', range: [0, 0, 3, 2], header: true, totals: false, style: 'TableStyleMedium2',
  banded_rows: true, banded_cols: false, first_col: false, last_col: false, filter_button: true,
  columns: [{ name: 'A', total: null, label: null, formula: null }, { name: 'B', total: null, label: null, formula: null }, { name: 'C', total: null, label: null, formula: null }],
  ...over,
});

describe('table styles', () => {
  it('has the 60 Excel styles, each with its header and totals rows', () => {
    const names = TABLE_STYLE_GROUPS.flatMap((g) => g.names);
    expect(names).toHaveLength(60);
    expect(Object.keys(TABLE_STYLE_DATA).sort()).toEqual([...names].sort());
    for (const name of names) {
      expect(TABLE_STYLE_DATA[name]!.header, name).toBeDefined();
      expect(TABLE_STYLE_DATA[name]!.totals, name).toBeDefined();
    }
    expect(styleParts('TableStyleMedium2')).toEqual(['medium', 2]);
    expect(styleParts('Otro')).toBeNull();
  });

  it('tints theme colors like the server does on import', () => {
    // Los mismos resultados que `_tint` de backend/app/sheets/files/xlsx_read.py.
    expect(tint('#4472C4', 0.8)).toBe('#DAE3F3');
    expect(tint('#4472C4', 0.4)).toBe('#8FAADC');
    expect(tint('#FFFFFF', -0.15)).toBe('#D9D9D9');
    expect(tint('#000000', 0.45)).toBe('#737373');
    expect(tint('#ED7D31', -0.25)).toBe('#C55A11');
    expect(tint('#70AD47', 0.8)).toBe('#E2F0D9');
    expect(themeColor('4')).toBe('#4472C4');
    expect(themeColor('0-0.15')).toBe('#D9D9D9');
  });

  it('skips hidden rows or columns', () => {
    const ax = shownAxis([[2, 3], [7, 7]]);
    expect(ax.next(1)).toBe(4);
    expect(ax.next(4)).toBe(5);
    expect(ax.next(6)).toBe(8);
    expect(ax.prev(4)).toBe(1);
    expect(ax.prev(8)).toBe(6);
    expect(ax.prev(0)).toBe(-1);
    expect([0, 2, 3, 4, 7, 8, 20].map(ax.hiddenBefore)).toEqual([0, 0, 1, 2, 2, 3, 3]);
  });
});

describe('tableLook', () => {
  it('draws Medium 2 like Excel: header, banded rows and lines drawn once', () => {
    const t = table();
    const line = { s: 'thin', c: '#8FAADC' };
    // Encabezado: negrita, blanco sobre el acento 1, con la línea de arriba y la de la izquierda (es la orilla).
    expect(tableLook(t, 0, 0)).toEqual({ b: true, bg: '#4472C4', fc: '#FFFFFF', bb: line, bt: line, bl: line });
    expect(tableLook(t, 0, 1)).toEqual({ b: true, bg: '#4472C4', fc: '#FFFFFF', bb: line, bt: line });
    expect(tableLook(t, 0, 2)).toEqual({ b: true, bg: '#4472C4', fc: '#FFFFFF', bb: line, bt: line, br: line });
    // Primera fila de datos: la banda clara con texto negro (se lee); la línea de arriba la pone el encabezado.
    expect(tableLook(t, 1, 1)).toEqual({ bg: '#DAE3F3', fc: '#000000', bb: line });
    // Segunda: sin relleno; en la hoja oscura el negro de «Texto 1» no se leería y queda el automático.
    expect(tableLook(t, 2, 1)).toEqual({ bb: line });
    expect(tableLook(t, 2, 1, { paint: 'paper' })).toEqual({ fc: '#000000', bb: line });
    // Última fila: la orilla de abajo de la tabla.
    expect(tableLook(t, 3, 0)).toEqual({ bg: '#DAE3F3', fc: '#000000', bb: line, bl: line });
  });

  it('the totals row puts its double line over the last data row', () => {
    const t = table({ range: [0, 0, 4, 2], totals: true });
    expect(tableLook(t, 3, 1)?.bb).toEqual({ s: 'double', c: '#4472C4' });
    expect(tableLook(t, 4, 1)).toEqual({ b: true, bb: { s: 'thin', c: '#8FAADC' } });
    expect(tableLook(t, 4, 1, { paint: 'paper' })).toMatchObject({ b: true, fc: '#000000' });
  });

  it('bands alternate over the rows that show, and options add their parts', () => {
    const t = table({ range: [0, 0, 5, 2] });
    const rows = shownAxis([[2, 2]]);
    // Filas de datos 1, 3, 4 y 5 (la 2 está oculta): bandas 1, 2, 1, 2.
    expect([1, 3, 4, 5].map((r) => tableLook(t, r, 0, { rows })?.bg)).toEqual(['#DAE3F3', undefined, '#DAE3F3', undefined]);
    // La línea de abajo de la fila 1 se dibuja hacia la siguiente que se ve.
    expect(tableLook(t, 1, 0, { rows })?.bb).toEqual({ s: 'thin', c: '#8FAADC' });
    expect(tableLook(table({ banded_rows: false }), 1, 0)?.bg).toBeUndefined();
    const cols = table({ banded_rows: false, banded_cols: true, first_col: true, last_col: true });
    expect(tableLook(cols, 1, 0)).toMatchObject({ b: true, bg: '#DAE3F3' });
    expect(tableLook(cols, 1, 1)?.bg).toBeUndefined();
    expect(tableLook(cols, 1, 2)).toMatchObject({ b: true, bg: '#DAE3F3' });
  });

  it('turns black lines gray on the dark sheet and keeps them black on paper', () => {
    const t = table({ style: 'TableStyleLight1' });
    expect(tableLook(t, 0, 0)?.bt).toEqual({ s: 'thin', c: '#8590A3' });
    expect(tableLook(t, 0, 0, { paint: 'paper' })?.bt).toEqual({ s: 'thin', c: '#000000' });
    expect(tableLook(t, 1, 0)).toMatchObject({ bg: '#D9D9D9', fc: '#000000' });
  });

  it('has no look without a style, and the cell format goes on top', () => {
    expect(tableLook(table({ style: null }), 0, 0)).toBeNull();
    expect(underTable(null, { b: true })).toEqual({ b: true });
    expect(underTable({ b: true, bg: '#4472C4' }, { bg: '#FCD34D' })).toEqual({ b: true, bg: '#FCD34D' });
    expect(underTable({ b: true }, null)).toEqual({ b: true });
  });

  it('reads and writes the range of «Create table» like Excel', () => {
    expect(absRange({ r0: 0, c0: 0, r1: 6, c1: 2 })).toBe('$A$1:$C$7');
    expect(absRange({ r0: 4, c0: 27, r1: 4, c1: 27 })).toBe('$AB$5');
    expect(parseTableRange('=$A$1:$C$7', 'Ventas', 100, 26)).toEqual({ r0: 0, c0: 0, r1: 6, c1: 2 });
    expect(parseTableRange(' b2:d9 ', 'Ventas', 100, 26)).toEqual({ r0: 1, c0: 1, r1: 8, c1: 3 });
    expect(parseTableRange("='Mis ventas'!A1:B2", 'Mis ventas', 100, 26)).toEqual({ r0: 0, c0: 0, r1: 1, c1: 1 });
    expect(parseTableRange('ventas!A1', 'Ventas', 100, 26)).toEqual({ r0: 0, c0: 0, r1: 0, c1: 0 });
    expect(parseTableRange('Otra!A1:B2', 'Ventas', 100, 26)).toBeNull();
    expect(parseTableRange('Tabla1', 'Ventas', 100, 26)).toBeNull();
  });

  it('finds the table of a cell and its data rows', () => {
    const t = table({ range: [2, 1, 6, 3], totals: true });
    expect(tableAt([t], 2, 1)).toBe(t);
    expect(tableAt([t], 7, 1)).toBeUndefined();
    expect(dataRect(t)).toEqual({ r0: 3, c0: 1, r1: 5, c1: 3 });
  });
});

describe('filtro de la tabla', () => {
  const SHEET: SheetMeta = {
    id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
    col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
  };

  it('va del encabezado a la última fila de datos (la de totales no se filtra), como Excel', () => {
    const criteria = { kind: 'values' as const, items: ['a'], blanks: false };
    const t = table({ range: [2, 1, 9, 3], totals: true, autofilter: { columns: { 2: criteria }, hidden: [[4, 5]] } });
    expect(hasFilterButtons(t)).toBe(true);
    expect(tableFilterOf(t)).toEqual({ range: [2, 1, 8, 3], columns: { 2: criteria }, hidden: [[4, 5]] });
    // Sin `autofilter` (tablas de antes) filtra igual, sin criterios.
    expect(tableFilterOf(table())).toEqual({ range: [0, 0, 3, 2], columns: {}, hidden: [] });
    // Sin botón de filtro, o sin fila de encabezado (ahí van los botones), no hay filtro.
    expect(tableFilterOf(table({ filter_button: false }))).toBeNull();
    expect(hasFilterButtons(table({ header: false }))).toBe(false);
    expect(tableFilterOf(table({ header: false }))).toBeNull();
  });

  it('lista los filtros de la hoja: primero el de Datos → Filtrar y después el de cada tabla con botones', () => {
    const a = table({ id: 'a', range: [10, 0, 14, 2] });
    const b = table({ id: 'b', range: [20, 0, 24, 2], filter_button: false });
    const sheetFilter = { range: [0, 0, 5, 1] as [number, number, number, number], columns: {}, hidden: [] };
    expect(filtersOf(undefined)).toEqual([]);
    expect(filtersOf({ ...SHEET, tables: [a, b] }).map((f) => f.table?.id)).toEqual(['a']);
    const all = filtersOf({ ...SHEET, auto_filter: sheetFilter, tables: [a, b] });
    expect(all.map((f) => f.table?.id ?? null)).toEqual([null, 'a']);
    expect(all[0]!.filter).toEqual(sheetFilter);
    expect(all[1]!.filter.range).toEqual([10, 0, 14, 2]);
  });
});

describe('fila de totales', () => {
  it('writes the SUBTOTAL formula Excel puts in the total row', () => {
    expect(subtotalFormula('Ventas', 'Importe', 'sum', 'es', ';')).toBe('=SUBTOTALES(109;Ventas[Importe])');
    expect(subtotalFormula('Ventas', 'Importe', 'average', 'en', ',')).toBe('=SUBTOTAL(101,Ventas[Importe])');
    expect(subtotalFormula('T', 'Precio [MXN]', 'count', 'es', ',')).toBe("=SUBTOTALES(103,T[Precio '[MXN']])");
    expect(escapeColumn("#1 d'Or @x")).toBe("'#1 d''Or '@x");
  });

  it('recognizes what a total cell shows, like the server', () => {
    expect(totalChoiceOf('=SUBTOTALES(109;Ventas[Importe])', 'ventas', 'IMPORTE')).toBe('sum');
    expect(totalChoiceOf('=subtotal(104, [Importe])', 'Ventas', 'Importe')).toBe('max');
    expect(totalChoiceOf("=SUBTOTAL(103,T[Precio '[MXN']])", 'T', 'Precio [MXN]')).toBe('count');
    // Otra tabla, otra columna, los números que cuentan las filas ocultas, un texto o una fórmula propia: no son de la lista.
    expect(totalChoiceOf('=SUBTOTAL(109,Otra[Importe])', 'Ventas', 'Importe')).toBeNull();
    expect(totalChoiceOf('=SUBTOTAL(109,Ventas[Otra])', 'Ventas', 'Importe')).toBeNull();
    expect(totalChoiceOf('=SUBTOTAL(9,Ventas[Importe])', 'Ventas', 'Importe')).toBeNull();
    expect(totalChoiceOf('Total', 'Ventas', 'Importe')).toBeNull();
    expect(totalChoiceOf('=SUMA(B2:B9)', 'Ventas', 'Importe')).toBeNull();
    expect(totalChoiceOf(null, 'Ventas', 'Importe')).toBeNull();
  });

  it('finds the table and column of a total row cell', () => {
    const t = table({ range: [0, 0, 4, 2], totals: true });
    expect(totalsCellAt([t], 4, 1)).toEqual({ table: t, column: t.columns[1] });
    expect(totalsCellAt([t], 3, 1)).toBeNull();
    expect(totalsCellAt([table()], 3, 1)).toBeNull();
  });
});
