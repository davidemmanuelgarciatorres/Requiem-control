/** Buscar y reemplazar: el orden de las coincidencias y a cuál pasar con «Buscar siguiente» / «Anterior». */

export type FindBy = 'rows' | 'cols';
export type FindScope = 'sheet' | 'selection' | 'workbook';
export type FindMatch = { sheet: string; r: number; c: number; i: string; d: string };
export type FindResult = { revision: number; matches: FindMatch[]; truncated: boolean; incomplete: boolean };
export type FindRequest = {
  query: string; sheet: string; scope: 'sheet' | 'workbook'; range?: [number, number, number, number];
  look_in: 'formulas' | 'values'; match_case: boolean; whole_cell: boolean; by: FindBy;
};
export type Spot = { sheet: string; r: number; c: number };

/** Posición de una celda en el orden de búsqueda: hoja (orden de las pestañas) y luego por filas o por columnas. */
function rank(p: Spot, order: string[], by: FindBy): [number, number, number] {
  const s = order.indexOf(p.sheet);
  return by === 'rows' ? [s, p.r, p.c] : [s, p.c, p.r];
}

function compare(a: [number, number, number], b: [number, number, number]): number {
  return a[0] - b[0] || a[1] - b[1] || a[2] - b[2];
}

/**
 * Índice de la coincidencia que sigue (`dir` 1) o precede (`dir` -1) a la celda `at`, dando la vuelta al llegar al
 * final o al principio, como Excel. -1 si no hay coincidencias.
 */
export function stepMatch(matches: Spot[], order: string[], at: Spot, by: FindBy, dir: 1 | -1): number {
  if (!matches.length) return -1;
  const here = rank(at, order, by);
  if (dir === 1) {
    const i = matches.findIndex((m) => compare(rank(m, order, by), here) > 0);
    return i < 0 ? 0 : i;
  }
  for (let i = matches.length - 1; i >= 0; i--) if (compare(rank(matches[i]!, order, by), here) < 0) return i;
  return matches.length - 1;
}

/** Índice de la coincidencia que está en la celda `at` (o -1). */
export const matchAt = (matches: Spot[], at: Spot) => matches.findIndex((m) => m.sheet === at.sheet && m.r === at.r && m.c === at.c);
