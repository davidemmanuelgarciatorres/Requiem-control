import { describe, expect, it } from 'vitest';
import { allGroups, groupsAt, hasOutline, hideTarget, levelAt, maxLevel, showTarget, spansOf, summaryAfter, type Outline } from './outline';

// Filas 2-3 (nivel 2) dentro de 1-5 (nivel 1), con 6 de resumen; filas 8-9 de nivel 1 contraídas (10 de resumen).
const O: Outline = {
  rows: [[1, 1, 1], [2, 3, 2], [4, 5, 1], [8, 9, 1]],
  cols: [[1, 2, 1]],
  rows_closed: [[8, 1]],
};

describe('esquema', () => {
  it('lee niveles y grupos como el servidor', () => {
    const rows = spansOf(O, 'row');
    expect(maxLevel(rows)).toBe(2);
    expect([0, 1, 2, 3, 4, 6, 8].map((i) => levelAt(rows, i))).toEqual([0, 1, 2, 2, 1, 0, 1]);
    expect(groupsAt(rows, 1)).toEqual([[1, 5], [8, 9]]);
    expect(groupsAt(rows, 2)).toEqual([[2, 3]]);
    expect(hasOutline(O)).toBe(true);
    expect(hasOutline({})).toBe(false);
    expect(hasOutline(undefined)).toBe(false);
  });

  it('ordena los grupos y ubica su fila de resumen', () => {
    expect(allGroups(O, 'row', 100)).toEqual([
      { start: 1, end: 5, level: 1, closed: false, summary: 6 },
      { start: 2, end: 3, level: 2, closed: false, summary: 4 },
      { start: 8, end: 9, level: 1, closed: true, summary: 10 },
    ]);
    // Resumen arriba: la fila anterior; si el grupo empieza en la primera fila, no tiene.
    const above: Outline = { rows: [[0, 2, 1], [5, 6, 1]], below: false };
    expect(summaryAfter(above, 'row')).toBe(false);
    expect(allGroups(above, 'row', 100).map((g) => g.summary)).toEqual([null, 4]);
    // Un grupo que llega a la última fila tampoco tiene resumen debajo.
    expect(allGroups({ rows: [[98, 99, 1]] }, 'row', 100)[0]!.summary).toBeNull();
    expect(allGroups(O, 'col', 10)).toEqual([{ start: 1, end: 2, level: 1, closed: false, summary: 3 }]);
  });

  it('elige el grupo para Ocultar y Mostrar detalle', () => {
    // Desde una fila de detalle se contrae el grupo más adentro; desde la fila de resumen, el grupo que resume.
    expect(hideTarget(O, 'row', 2, 100)).toMatchObject({ start: 2, level: 2 });
    expect(hideTarget(O, 'row', 5, 100)).toMatchObject({ start: 1, level: 1 });
    expect(hideTarget(O, 'row', 4, 100)).toMatchObject({ start: 2, level: 2 });
    // Dos grupos que terminan juntos: primero el de adentro, después el de afuera.
    const nested: Outline = { rows: [[1, 1, 1], [2, 3, 2]] };
    expect(hideTarget(nested, 'row', 4, 100)).toMatchObject({ start: 2, level: 2 });
    expect(hideTarget({ ...nested, rows_closed: [[2, 2]] }, 'row', 4, 100)).toMatchObject({ start: 1, level: 1 });
    expect(hideTarget(O, 'row', 6, 100)).toMatchObject({ start: 1, level: 1 });
    expect(hideTarget(O, 'row', 8, 100)).toBeNull(); // ya contraído
    expect(hideTarget(O, 'row', 20, 100)).toBeNull();
    // Mostrar: desde la fila de resumen del grupo contraído, o desde dentro.
    expect(showTarget(O, 'row', 10, 100)).toMatchObject({ start: 8, level: 1 });
    expect(showTarget(O, 'row', 9, 100)).toMatchObject({ start: 8, level: 1 });
    expect(showTarget(O, 'row', 2, 100)).toBeNull();
  });
});
