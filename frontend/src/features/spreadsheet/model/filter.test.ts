import { describe, expect, it } from 'vitest';
import {
  checkedFrom, conditionChoices, conditionCriteria, conditionFrom, emptyCondition, filterApplyOp, filterColumnOp, filterCounts, filteredOut,
  filteredRowsOf, filterOf, filterToggleOp, fromDateInput, hiddenRowsOf, inSpans, isFiltering, isPeriod, mergeSpans, toDateInput, touchesFiltered, valuesCriteria,
  visibleBands, type AutoFilter, type ConditionForm, type FilterCriteria,
} from './filter';
import type { SheetMeta } from './types';

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
};
/** A1:C11 (títulos y 10 registros); el criterio de la columna A oculta las filas 3-4 y 8. */
const FILTER: AutoFilter = { range: [0, 0, 10, 2], columns: { 0: { kind: 'values', items: ['a'], blanks: false } }, hidden: [[3, 4], [8, 8]] };
const items = (...t: string[]) => t.map((text) => ({ text, count: 1 }));
const form = (patch: Partial<ConditionForm>): ConditionForm => ({ ...emptyCondition(), ...patch });

describe('filtro: el estado que manda el servidor', () => {
  it('lee el filtro de la hoja solo si tiene rango', () => {
    expect(filterOf(undefined)).toBeNull();
    expect(filterOf(SHEET)).toBeNull();
    expect(filterOf({ ...SHEET, auto_filter: {} })).toBeNull();
    expect(filterOf({ ...SHEET, auto_filter: FILTER })).toEqual(FILTER);
    expect(isFiltering(FILTER)).toBe(true);
    expect(isFiltering({ ...FILTER, columns: {}, hidden: [] })).toBe(false);
    expect(isFiltering(null)).toBe(false);
  });

  it('une las filas ocultas a mano con las que oculta el filtro', () => {
    expect(mergeSpans([[5, 6], [1, 2]], [[3, 3], [9, 12], [10, 11]])).toEqual([[1, 3], [5, 6], [9, 12]]);
    expect(mergeSpans([[5, 6], [1, 2]], [[3, 4]])).toEqual([[1, 6]]);
    expect(mergeSpans([[4, 2]])).toEqual([[2, 4]]);
    expect(hiddenRowsOf({ ...SHEET, hidden_rows: [[6, 6]] })).toEqual([[6, 6]]);
    expect(hiddenRowsOf({ ...SHEET, hidden_rows: [[5, 6]], auto_filter: FILTER })).toEqual([[3, 6], [8, 8]]);
  });

  it('suma las filas que oculta el filtro de cada tabla a las del filtro de la hoja', () => {
    const table = (id: string, hidden: [number, number][]) => ({
      id, name: id, range: [20, 0, 30, 2] as [number, number, number, number], header: true, totals: false, style: null, banded_rows: true,
      banded_cols: false, first_col: false, last_col: false, filter_button: true, columns: [], autofilter: { columns: {}, hidden },
    });
    expect(filteredRowsOf(undefined)).toEqual([]);
    expect(filteredRowsOf(SHEET)).toEqual([]);
    expect(filteredRowsOf({ ...SHEET, auto_filter: FILTER })).toEqual([[3, 4], [8, 8]]);
    const both = { ...SHEET, hidden_rows: [[0, 0]] as [number, number][], auto_filter: FILTER, tables: [table('a', [[22, 23]]), table('b', [[5, 7], [25, 25]])] };
    expect(filteredRowsOf(both)).toEqual([[3, 8], [22, 23], [25, 25]]);
    // Las ocultas a mano no son del filtro, pero tampoco se ven.
    expect(hiddenRowsOf(both)).toEqual([[0, 0], [3, 8], [22, 23], [25, 25]]);
    // Una tabla de antes del filtro de tablas no trae `autofilter`.
    const old = { ...table('c', []), autofilter: undefined };
    expect(filteredRowsOf({ ...SHEET, tables: [old] })).toEqual([]);
  });

  it('busca filas en los tramos ocultos', () => {
    const spans: [number, number][] = [[1, 2], [5, 5], [9, 20], [40, 41]];
    const hits = Array.from({ length: 45 }, (_, i) => i).filter((i) => inSpans(spans, i));
    expect(hits).toEqual([1, 2, 5, ...Array.from({ length: 12 }, (_, i) => 9 + i), 40, 41]);
    expect(inSpans([], 3)).toBe(false);
    expect(filteredOut(FILTER.hidden, 4)).toBe(true);
    expect(filteredOut(FILTER.hidden, 5)).toBe(false);
    expect(filteredOut([], 4)).toBe(false);
  });

  it('cuenta los registros que se ven (sin la fila de títulos)', () => {
    expect(filterCounts(FILTER)).toEqual({ shown: 7, total: 10 });
    expect(filterCounts({ ...FILTER, hidden: [] })).toEqual({ shown: 10, total: 10 });
  });

  it('parte una selección en los tramos que se ven', () => {
    expect(visibleBands(1, 10, FILTER.hidden)).toEqual([[1, 2], [5, 7], [9, 10]]);
    expect(visibleBands(3, 4, FILTER.hidden)).toEqual([]);
    expect(visibleBands(4, 6, FILTER.hidden)).toEqual([[5, 6]]);
    expect(visibleBands(1, 10, [])).toEqual([[1, 10]]);
    expect(touchesFiltered({ r0: 4, c0: 0, r1: 4, c1: 0 }, FILTER.hidden)).toBe(true);
    expect(touchesFiltered({ r0: 5, c0: 0, r1: 7, c1: 9 }, FILTER.hidden)).toBe(false);
  });

  it('arma las operaciones del filtro', () => {
    expect(filterToggleOp('s-1', { r0: 0, c0: 1, r1: 9, c1: 3 })).toEqual({ type: 'filter', sheet: 's-1', range: [0, 1, 9, 3] });
    expect(filterToggleOp('s-1', null)).toEqual({ type: 'filter', sheet: 's-1', range: null });
    expect(filterColumnOp('s-1', 2, { kind: 'average', below: true })).toEqual({ type: 'filter_column', sheet: 's-1', col: 2, criteria: { kind: 'average', below: true } });
    expect(filterColumnOp('s-1', 2, null)).toEqual({ type: 'filter_column', sheet: 's-1', col: 2, criteria: null });
    expect(filterApplyOp('s-1')).toEqual({ type: 'filter_apply', sheet: 's-1', clear: false });
    expect(filterApplyOp('s-1', true)).toEqual({ type: 'filter_apply', sheet: 's-1', clear: true });
    // El filtro de una tabla lleva su identificador.
    expect(filterColumnOp('s-1', 2, null, 't-1')).toEqual({ type: 'filter_column', sheet: 's-1', col: 2, criteria: null, table: 't-1' });
    expect(filterApplyOp('s-1', false, 't-1')).toEqual({ type: 'filter_apply', sheet: 's-1', clear: false, table: 't-1' });
  });
});

describe('filtro: «Por valores»', () => {
  it('marca lo que pide el criterio (sin distinguir mayúsculas) o todo', () => {
    const list = items('Pera', 'Manzana', 'Uva');
    expect(checkedFrom(undefined, list)).toEqual({ checked: new Set(['Pera', 'Manzana', 'Uva']), blanks: true });
    expect(checkedFrom({ kind: 'values', items: ['pera', 'UVA'], blanks: false }, list)).toEqual({ checked: new Set(['Pera', 'Uva']), blanks: false });
    expect(checkedFrom({ kind: 'average', below: false }, list).checked.size).toBe(3);
  });

  it('todo marcado quita el criterio; si no, guarda lo marcado', () => {
    const list = items('Pera', 'Manzana');
    expect(valuesCriteria(list, new Set(['Pera', 'Manzana']), true, true)).toBeNull();
    // Sin celdas vacías en la columna, «(Vacías)» no cuenta.
    expect(valuesCriteria(list, new Set(['Pera', 'Manzana']), false, false)).toBeNull();
    expect(valuesCriteria(list, new Set(['Pera', 'Manzana']), false, true)).toEqual({ kind: 'values', items: ['Pera', 'Manzana'], blanks: false });
    expect(valuesCriteria(list, new Set(['Manzana']), true, true)).toEqual({ kind: 'values', items: ['Manzana'], blanks: true });
  });
});

describe('filtro: «Por condición»', () => {
  it('ofrece condiciones de texto, número o fecha', () => {
    expect(conditionChoices('text')).toContain('contains');
    expect(conditionChoices('text')).not.toContain('top');
    expect(conditionChoices('number')).toEqual(expect.arrayContaining(['gt', 'between', 'top', 'above', 'below']));
    const dates = conditionChoices('date');
    expect(dates).toEqual(expect.arrayContaining(['between', 'today', 'year_to_date', 'q4', 'm12']));
    expect(dates.every((c) => c !== 'contains')).toBe(true);
    expect(isPeriod('m12') && isPeriod('q1') && isPeriod('last_week')).toBe(true);
    expect(isPeriod('m13') || isPeriod('q5') || isPeriod('gt')).toBe(false);
  });

  it('convierte el formulario en un criterio', () => {
    expect(conditionCriteria(emptyCondition())).toEqual({ criteria: null, error: null });
    expect(conditionCriteria(form({ choice: 'contains', value: 'ma*' })).criteria).toEqual({ kind: 'custom', rules: [{ op: 'contains', value: 'ma*' }], any: false });
    expect(conditionCriteria(form({ choice: 'gt', value: '5', second: 'lt', secondValue: '9', any: true })).criteria)
      .toEqual({ kind: 'custom', rules: [{ op: 'gt', value: '5' }, { op: 'lt', value: '9' }], any: true });
    expect(conditionCriteria(form({ choice: 'between', value: ' 1 ', value2: '3' })).criteria)
      .toEqual({ kind: 'custom', rules: [{ op: 'ge', value: '1' }, { op: 'le', value: '3' }], any: false });
    expect(conditionCriteria(form({ choice: 'below' })).criteria).toEqual({ kind: 'average', below: true });
    expect(conditionCriteria(form({ choice: 'q3' })).criteria).toEqual({ kind: 'dynamic', period: 'q3' });
    expect(conditionCriteria(form({ choice: 'top', top: { n: '25', percent: true, bottom: true } })).criteria).toEqual({ kind: 'top', n: 25, percent: true, bottom: true });
    // «Es igual a» vacío elige las celdas vacías.
    expect(conditionCriteria(form({ choice: 'eq', value: '' })).criteria).toEqual({ kind: 'custom', rules: [{ op: 'eq', value: '' }], any: false });
    // El texto se recorta al máximo que acepta el servidor.
    const long = conditionCriteria(form({ choice: 'contains', value: 'x'.repeat(300) })).criteria;
    expect(long?.kind === 'custom' && long.rules[0]!.value.length).toBe(255);
  });

  it('avisa qué falta en vez de mandar un criterio incompleto', () => {
    expect(conditionCriteria(form({ choice: 'gt', value: ' ' })).error).toBe('value');
    expect(conditionCriteria(form({ choice: 'eq', value: 'a', second: 'begins', secondValue: '' })).error).toBe('value');
    expect(conditionCriteria(form({ choice: 'between', value: '1', value2: '' })).error).toBe('value');
    expect(conditionCriteria(form({ choice: 'top', top: { n: '0', percent: false, bottom: false } })).error).toBe('top');
    expect(conditionCriteria(form({ choice: 'top', top: { n: '501', percent: false, bottom: false } })).error).toBe('top');
    expect(conditionCriteria(form({ choice: 'top', top: { n: '101', percent: true, bottom: false } })).error).toBe('top');
    expect(conditionCriteria(form({ choice: 'top', top: { n: '2.5', percent: false, bottom: false } })).error).toBe('top');
  });

  it('vuelve a abrir el formulario como estaba', () => {
    const between: FilterCriteria = { kind: 'custom', rules: [{ op: 'ge', value: '1' }, { op: 'le', value: '3' }], any: false };
    expect(conditionFrom(between, 'number')).toMatchObject({ choice: 'between', value: '1', value2: '3' });
    // En texto no hay «entre»: son dos reglas.
    expect(conditionFrom(between, 'text')).toMatchObject({ choice: 'ge', value: '1', second: 'le', secondValue: '3' });
    expect(conditionFrom({ kind: 'top', n: 7, percent: false, bottom: true }, 'number')).toMatchObject({ choice: 'top', top: { n: '7', percent: false, bottom: true } });
    expect(conditionFrom({ kind: 'average', below: false }, 'number').choice).toBe('above');
    expect(conditionFrom({ kind: 'dynamic', period: 'this_month' }, 'date').choice).toBe('this_month');
    expect(conditionFrom({ kind: 'values', items: [], blanks: true }, 'text')).toEqual(emptyCondition());
    // Ida y vuelta: el criterio que sale del formulario abre el mismo formulario.
    const f = form({ choice: 'ends', value: 'z', second: 'not_contains', secondValue: 'q', any: true });
    expect(conditionFrom(conditionCriteria(f).criteria!, 'text')).toEqual(f);
  });

  it('pasa fechas del libro al campo de fecha y de vuelta', () => {
    expect(toDateInput('5/3/2026', true)).toBe('2026-03-05');
    expect(toDateInput('5/3/2026', false)).toBe('2026-05-03');
    expect(toDateInput('ayer', true)).toBe('');
    // Las fechas de un filtro importado de Excel llegan en ISO y valen con cualquier orden de día y mes.
    expect(toDateInput('2026-01-15', true)).toBe('2026-01-15');
    expect(toDateInput('2026-1-5', false)).toBe('2026-01-05');
    expect(fromDateInput('2026-03-05', true)).toBe('05/03/2026');
    expect(fromDateInput('2026-03-05', false)).toBe('03/05/2026');
    expect(fromDateInput('', true)).toBe('');
  });
});
