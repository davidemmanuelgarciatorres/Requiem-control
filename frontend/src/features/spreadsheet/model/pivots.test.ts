import { describe, expect, it } from 'vitest';
import {
  addField, addTo, areaOf, headLevels, isFiltered, isUsed, levelsOf, marksOf, moveField, newPivot, nextPivotName, optionsOf, pivotAt, putOp, removeField,
  removeSlot, setOptions, shiftField, toggleItem, VALUES, valueCaption, type Pivot,
} from './pivots';
import type { SheetMeta } from './types';

const base = (): Pivot => ({
  ...newPivot("='Datos'!$A$1:$D$7", 2, 0, 'TablaDinámica1'),
  heads: ['Región', 'Producto', 'Ventas', 'Fecha'],
  kinds: ['t', 't', 'n', 'd'],
});
const sheet = (pivots: Pivot[], name = 'Hoja 1'): SheetMeta => ({
  id: name, name, position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0, col_widths: {}, row_heights: {},
  hidden_rows: [], hidden_cols: [], merges: [], pivots,
});
const PREFIX = { sum: 'Suma de', count: 'Cuenta de', average: 'Promedio de', max: 'Máx. de', min: 'Mín. de', product: 'Producto de', countNums: 'Contar números de',
  stdDev: 'Desvest de', stdDevp: 'Desvestp de', var: 'Var de', varp: 'Varp de' } as const;

describe('tablas dinámicas (modelo)', () => {
  it('marcar campos: los números van a Valores y lo demás a Filas, como Excel', () => {
    let p = addField(base(), 'Región');
    p = addField(p, 'Ventas');
    expect(p.rows).toEqual(['Región']);
    expect(p.values).toEqual([{ field: 'Ventas', fn: 'sum', show: 'normal', base: null, name: '', fmt: null }]);
    expect(isUsed(p, 'región') && isUsed(p, 'Ventas') && !isUsed(p, 'Fecha')).toBe(true);
    expect(valueCaption(p.values[0]!, PREFIX)).toBe('Suma de Ventas');
    // Con dos campos de valores aparece «Σ Valores» en columnas; al quitar uno, desaparece.
    p = addField(p, 'Ventas');
    expect(p.cols).toEqual([VALUES]);
    p = removeSlot(p, { area: 'values', index: 1 });
    expect(p.cols).toEqual([]);
    p = removeField(p, 'Región');
    expect(p.rows).toEqual([]);
    // Un campo de texto que se arrastra a Valores se cuenta.
    expect(addTo(p, 'Producto', 'values').values.at(-1)?.fn).toBe('count');
  });

  it('mover entre áreas: un campo solo está en filas, columnas o filtros; «Σ Valores» no va a filtros', () => {
    let p = addField(addField(addField(base(), 'Región'), 'Producto'), 'Ventas');
    p = moveField(p, { area: 'rows', index: 1 }, 'cols');
    expect([p.rows, p.cols]).toEqual([['Región'], ['Producto']]);
    p = moveField(p, { area: 'rows', index: 0 }, 'filters');
    expect(areaOf(p, 'Región')).toBe('filters');
    p = addTo(p, 'Región', 'rows', 0); // arrastrar desde la lista: sale de filtros
    expect([p.rows, p.filters]).toEqual([['Región'], []]);
    p = moveField(p, { area: 'values', index: 0 }, 'rows'); // de Valores a Filas
    expect([p.values.length, p.rows]).toEqual([0, ['Región', 'Ventas']]);
    p = shiftField(p, { area: 'rows', index: 1 }, -1);
    expect(p.rows).toEqual(['Ventas', 'Región']);
    expect(shiftField(p, { area: 'rows', index: 0 }, -1)).toBe(p);
    p = addField(addField(p, 'Ventas'), 'Ventas');
    expect(p.cols).toEqual(['Producto', VALUES]);
    const iv = p.cols.indexOf(VALUES);
    expect(moveField(p, { area: 'cols', index: iv }, 'filters')).toBe(p);
    expect(moveField(p, { area: 'cols', index: iv }, 'rows').rows).toEqual(['Ventas', 'Región', VALUES]);
    expect(removeSlot(p, { area: 'cols', index: iv })).toBe(p); // «Σ Valores» sigue a los valores
  });

  it('opciones de campo, contraer, niveles de fechas agrupadas y filtros de encabezado', () => {
    let p = addField(addField(base(), 'Fecha'), 'Región');
    p = setOptions(p, 'Fecha', { group: { kind: 'date', by: ['years', 'months'], start: null, end: null, step: 10 } });
    expect(levelsOf(p, 'Fecha')).toEqual(['Fecha|years', 'Fecha']);
    expect(headLevels(p, 'rows')).toEqual(['Fecha|years', 'Fecha', 'Región']);
    expect(headLevels(p, 'Región')).toEqual(['Región']);
    p = toggleItem(p, 'Fecha|years', 'y:2026', true);
    expect(optionsOf(p, 'Fecha|years').collapsed).toEqual(['y:2026']);
    expect(toggleItem(p, 'Fecha|years', 'y:2026', false).fields['Fecha|years']?.collapsed).toEqual([]);
    expect(isFiltered(p, ['Región'])).toBe(false);
    expect(isFiltered(setOptions(p, 'Región', { hidden: ['s:sur'] }), headLevels(p, 'rows'))).toBe(true);
    expect(optionsOf(p, 'región').sort).toBe('asc'); // sin distinguir mayúsculas
  });

  it('dónde está, nombres nuevos y la operación (sin lo que calcula el servidor)', () => {
    const p: Pivot = { ...base(), range: [2, 0, 6, 1], marks: [[0, 0, 'h', 'rows'], [1, 0, 'r', 'Región', 's:norte', false], [5, 1, 'x'], [0, 2, 'f', 'Producto']] };
    const s1 = sheet([p]);
    expect(pivotAt(s1, 4, 1)?.id).toBe(p.id);
    expect(pivotAt(s1, 7, 1)).toBeUndefined();
    const m = marksOf(s1);
    expect(m.get('2:0')?.mark).toEqual({ kind: 'head', level: 'rows' });
    expect(m.get('3:0')?.mark).toEqual({ kind: 'item', axis: 'r', level: 'Región', key: 's:norte', collapsed: false });
    expect(m.get('2:2')?.mark).toEqual({ kind: 'filter', level: 'Producto' });
    expect(m.has('7:1')).toBe(false); // una marca desconocida se ignora
    expect(nextPivotName([s1, sheet([{ ...p, name: 'tabladinámica2' }], 'Hoja 2')], 'TablaDinámica')).toBe('TablaDinámica3');
    const op = putOp('new', p, true);
    expect(op).toMatchObject({ type: 'pivot_put', sheet: 'new', overwrite: true });
    expect(Object.keys(op.pivot as object)).not.toContain('marks');
    expect(Object.keys(op.pivot as object)).not.toContain('range');
    // Lo que dibuja su gráfico dinámico también lo calcula el servidor.
    expect(Object.keys(putOp('s1', { ...p, chart: { cats: [[1, ['Norte']]], series: [[1, 'Suma']], col: 0 } }).pivot as object)).not.toContain('chart');
  });
});
