import { describe, expect, it } from 'vitest';
import { addArea, cellCount, clampSelection, fromAreas, inAreas, selAreas, stepInAreas, type Selection } from './areas';

const one = (r: number, c: number): Selection => ({ active: { r, c }, anchor: { r, c }, focus: { r, c } });

describe('selección de varias áreas', () => {
  it('Ctrl+clic agrega un área y la actual queda al final', () => {
    let s: Selection = { active: { r: 0, c: 0 }, anchor: { r: 0, c: 0 }, focus: { r: 1, c: 1 } };
    s = addArea(s, { r: 5, c: 5 });
    s = addArea(s, { r: 0, c: 3 }, { r0: 0, c0: 3, r1: 999, c1: 3 }); // una columna completa
    expect(selAreas(s)).toEqual([{ r0: 0, c0: 0, r1: 1, c1: 1 }, { r0: 5, c0: 5, r1: 5, c1: 5 }, { r0: 0, c0: 3, r1: 999, c1: 3 }]);
    expect(s.active).toEqual({ r: 0, c: 3 });
    expect(inAreas(selAreas(s), 5, 5)).toBe(true);
    expect(inAreas(selAreas(s), 4, 4)).toBe(false);
    // Mover el foco (Mayús+clic) cambia solo el área actual.
    expect(selAreas({ ...s, focus: { r: 3, c: 4 } }).slice(0, 2)).toEqual(selAreas(s).slice(0, 2));
  });

  it('las celdas que están en dos áreas cuentan una vez', () => {
    expect(cellCount([{ r0: 0, c0: 0, r1: 1, c1: 1 }, { r0: 1, c0: 1, r1: 2, c1: 2 }])).toBe(7);
    expect(cellCount([{ r0: 0, c0: 0, r1: 9, c1: 9 }])).toBe(100);
  });

  it('el resultado de «Ir a especial» se vuelve la selección, con la celda activa en la última área', () => {
    const s = fromAreas([{ r0: 0, c0: 0, r1: 0, c1: 2 }, { r0: 4, c0: 1, r1: 6, c1: 1 }]);
    expect(s.active).toEqual({ r: 4, c: 1 });
    expect(selAreas(s)).toEqual([{ r0: 0, c0: 0, r1: 0, c1: 2 }, { r0: 4, c0: 1, r1: 6, c1: 1 }]);
    expect(fromAreas([{ r0: 3, c0: 3, r1: 3, c1: 3 }]).extra).toBeUndefined();
  });

  it('Enter recorre las celdas de cada área y pasa a la siguiente; Mayús+Enter vuelve', () => {
    let s = fromAreas([{ r0: 0, c0: 0, r1: 1, c1: 0 }, { r0: 5, c0: 2, r1: 5, c1: 3 }]);
    s = { ...s, ...addArea(s, { r: 9, c: 9 }) }; // tres áreas: A1:A2, C6:D6 y J10
    const visit: string[] = [];
    let cur: Selection = fromAreas(selAreas(s), { r: 0, c: 0 });
    cur = stepInAreas({ ...cur, active: { r: 9, c: 9 } }, false)!; // de J10 pasa a la primera área
    for (let i = 0; i < 5; i++) {
      visit.push(`${cur.active.r},${cur.active.c}`);
      cur = stepInAreas(cur, false)!;
    }
    expect(visit).toEqual(['0,0', '1,0', '5,2', '5,3', '9,9']);
    expect(selAreas(cur)).toHaveLength(3); // las áreas siguen todas
    const back = stepInAreas(cur, true)!; // desde A1 hacia atrás: la última celda del área anterior
    expect(back.active).toEqual({ r: 9, c: 9 });
  });

  it('Tab recorre por filas; con un solo rango vuelve al principio; con una celda, Enter baja normal', () => {
    const range: Selection = { active: { r: 0, c: 1 }, anchor: { r: 0, c: 0 }, focus: { r: 1, c: 1 } };
    expect(stepInAreas(range, false, true)!.active).toEqual({ r: 1, c: 0 });
    expect(stepInAreas({ ...range, active: { r: 1, c: 1 } }, false)!.active).toEqual({ r: 0, c: 0 });
    expect(stepInAreas({ ...range, active: { r: 0, c: 0 } }, true)!.active).toEqual({ r: 1, c: 1 });
    expect(stepInAreas(one(3, 3), false)).toBeNull();
  });

  it('después de eliminar filas, las áreas quedan dentro de la hoja', () => {
    const s = fromAreas([{ r0: 2, c0: 0, r1: 40, c1: 0 }, { r0: 60, c0: 0, r1: 70, c1: 0 }, { r0: 1, c0: 1, r1: 1, c1: 1 }]);
    const fixed = clampSelection(s, 50, 26);
    expect(selAreas(fixed)).toEqual([{ r0: 2, c0: 0, r1: 40, c1: 0 }, { r0: 1, c0: 1, r1: 1, c1: 1 }]);
  });
});

describe('lo que encontró «Ir a especial»', () => {
  it('la celda activa sigue si quedó dentro; si no, va a la primera celda encontrada', async () => {
    const { fromFound } = await import('./areas');
    const found = [{ r0: 0, c0: 0, r1: 0, c1: 0 }, { r0: 2, c0: 0, r1: 3, c1: 1 }, { r0: 7, c0: 2, r1: 7, c1: 2 }];
    const kept = fromFound(found, { r: 3, c: 1 });
    expect(kept.active).toEqual({ r: 3, c: 1 });
    expect(selAreas(kept)).toEqual([found[2], found[0], found[1]]); // el área de la activa es la actual; el orden sigue
    const moved = fromFound(found, { r: 9, c: 9 });
    expect(moved.active).toEqual({ r: 0, c: 0 });
    expect(selAreas(moved)).toEqual([found[1], found[2], found[0]]);
  });
});
