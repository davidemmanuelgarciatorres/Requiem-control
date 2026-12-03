import { describe, expect, it } from 'vitest';
import { matchAt, stepMatch, type Spot } from './find';

const order = ['s1', 's2'];
// Como las devuelve el servidor por filas: hoja por hoja y, en cada hoja, fila por fila.
const byRows: Spot[] = [
  { sheet: 's1', r: 0, c: 2 }, { sheet: 's1', r: 3, c: 0 }, { sheet: 's1', r: 3, c: 5 }, { sheet: 's2', r: 1, c: 1 },
];

describe('buscar siguiente / anterior', () => {
  it('va a la coincidencia que sigue a la celda activa y da la vuelta al final', () => {
    expect(stepMatch(byRows, order, { sheet: 's1', r: 0, c: 0 }, 'rows', 1)).toBe(0);
    expect(stepMatch(byRows, order, { sheet: 's1', r: 0, c: 2 }, 'rows', 1)).toBe(1); // ya está en una: la siguiente
    expect(stepMatch(byRows, order, { sheet: 's1', r: 3, c: 1 }, 'rows', 1)).toBe(2);
    expect(stepMatch(byRows, order, { sheet: 's1', r: 9, c: 9 }, 'rows', 1)).toBe(3); // pasa a la hoja siguiente
    expect(stepMatch(byRows, order, { sheet: 's2', r: 5, c: 0 }, 'rows', 1)).toBe(0); // y vuelve a empezar
  });

  it('«Anterior» recorre al revés y también da la vuelta', () => {
    expect(stepMatch(byRows, order, { sheet: 's1', r: 3, c: 5 }, 'rows', -1)).toBe(1);
    expect(stepMatch(byRows, order, { sheet: 's1', r: 0, c: 0 }, 'rows', -1)).toBe(3);
  });

  it('por columnas el orden es columna por columna', () => {
    const byCols: Spot[] = [{ sheet: 's1', r: 3, c: 0 }, { sheet: 's1', r: 0, c: 2 }, { sheet: 's1', r: 3, c: 5 }];
    expect(stepMatch(byCols, order, { sheet: 's1', r: 9, c: 0 }, 'cols', 1)).toBe(1);
    expect(stepMatch(byCols, order, { sheet: 's1', r: 0, c: 3 }, 'cols', 1)).toBe(2);
  });

  it('sin coincidencias no hay a dónde ir; matchAt encuentra la de la celda activa', () => {
    expect(stepMatch([], order, { sheet: 's1', r: 0, c: 0 }, 'rows', 1)).toBe(-1);
    expect(matchAt(byRows, { sheet: 's1', r: 3, c: 5 })).toBe(2);
    expect(matchAt(byRows, { sheet: 's2', r: 3, c: 5 })).toBe(-1);
  });
});
