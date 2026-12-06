import { describe, expect, it } from 'vitest';
import { builtinLists, dataBeside, duplicateLevel, level, lineLabel, listText, parseList, rectOf, sortOp, type SortSpec } from './sort';

const RANGE = rectOf([0, 0, 6, 4]);
const T = { column: 'Columna', row: 'Fila' };

describe('ordenar: operación y ayudas del diálogo', () => {
  it('builds the sort operation: color only when sorting by color, list only by values', () => {
    const spec: SortSpec = {
      range: RANGE, header: true, orientation: 'rows', caseSensitive: true,
      levels: [
        { ...level(2), descending: true },
        { ...level(0), order: ['ene', 'feb'] },
        { ...level(0), by: 'fill', color: '#FF0000', order: ['ignorada'] },
        { ...level(1), by: 'color', color: null, descending: true },
      ],
    };
    expect(sortOp('s-1', spec)).toEqual({
      type: 'sort', sheet: 's-1', range: [0, 0, 6, 4], header: true, orientation: 'rows', case_sensitive: true,
      keys: [
        { index: 2, by: 'values', descending: true },
        { index: 0, by: 'values', descending: false, order: ['ene', 'feb'] },
        { index: 0, by: 'fill', descending: false, color: '#FF0000' },
        { index: 1, by: 'color', descending: true, color: null },
      ],
    });
    // De izquierda a derecha no hay fila de encabezados (como en Excel).
    expect(sortOp('s-1', { ...spec, orientation: 'cols', levels: [level(3)] })).toMatchObject({ header: false, orientation: 'cols' });
  });

  it('finds the first repeated level (same column and criterion; colors compare without case)', () => {
    expect(duplicateLevel([level(0), level(1)])).toBe(-1);
    expect(duplicateLevel([level(0), level(1), { ...level(0), descending: true }])).toBe(2);
    const red = { ...level(0), by: 'fill' as const, color: '#ff0000' };
    expect(duplicateLevel([red, { ...red, color: '#00FF00' }])).toBe(-1);
    expect(duplicateLevel([red, { ...red, color: '#FF0000' }])).toBe(1);
    expect(duplicateLevel([red, { ...red, by: 'color' }])).toBe(-1); // color de celda y de fuente son criterios distintos
  });

  it('warns only when there is data at the sides of the selection', () => {
    const sel = { r0: 1, c0: 1, r1: 4, c1: 1 };
    expect(dataBeside(sel, { r0: 0, c0: 0, r1: 6, c1: 4 })).toBe(true);
    expect(dataBeside(sel, { r0: 0, c0: 1, r1: 9, c1: 1 })).toBe(false); // solo arriba o abajo: las filas no se separan
  });

  it('names columns by their title when the data has headers', () => {
    const labels = ['Producto', '', 'Precio'];
    const spec = { range: RANGE, header: true, orientation: 'rows' as const };
    expect(lineLabel(0, spec, labels, T)).toBe('Producto');
    expect(lineLabel(1, spec, labels, T)).toBe('Columna B'); // título vacío
    expect(lineLabel(2, { ...spec, header: false }, labels, T)).toBe('Columna C');
    expect(lineLabel(27, { ...spec, range: rectOf([0, 27, 3, 28]) }, ['Total'], T)).toBe('Total');
    expect(lineLabel(4, { ...spec, orientation: 'cols' }, labels, T)).toBe('Fila 5');
  });

  it('reads a custom list written by hand: commas or lines, no blanks, no repeats', () => {
    expect(parseList(' alta, media\nbaja,,Alta\n\n media ')).toEqual(['alta', 'media', 'baja']);
    expect(parseList(' , \n')).toEqual([]);
    expect(parseList('x'.repeat(300))[0]).toHaveLength(255);
    expect(parseList(Array.from({ length: 1200 }, (_, i) => `v${i}`).join(','))).toHaveLength(1000);
  });

  it('offers the usual day and month lists in the interface language', () => {
    const es = builtinLists('es');
    expect(es.map((l) => l.length)).toEqual([7, 7, 12, 12]);
    expect(es[3]![0]).toBe('enero');
    expect(builtinLists('en')[1]![1]).toBe('Monday');
    expect(listText(es[3]!)).toBe('enero, febrero, marzo, abril, …');
    expect(listText(['a', 'b'])).toBe('a, b');
  });
});
