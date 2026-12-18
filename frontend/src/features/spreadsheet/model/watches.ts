import { area } from './a1';
import type { CellStyle, CellValue, Op, Rect } from './types';

/** Fórmulas → Ventana Inspección: las celdas que se vigilan (backend/app/sheets/watches.py). Son del libro: cada hoja
 * las guarda y se mueven con sus celdas al insertar o eliminar filas o columnas. */
export const MAX_WATCHES = 500; // por hoja, como el servidor

export type WatchItem = {
  sheet: string; sheet_name: string; r: number; c: number;
  /** El nombre definido que apunta solo a esa celda, si hay. */
  name: string | null;
  i: string | null; v: CellValue | null; s: CellStyle | null;
};

/** Las celdas de la hoja con las de `rect` agregadas al final (sin repetir). `null` si pasan del máximo. */
export function addWatches(current: [number, number][], rect: Rect): [number, number][] | null {
  if (area(rect) > MAX_WATCHES) return null;
  const out = current.map(([r, c]) => [r, c] as [number, number]);
  const seen = new Set(out.map(([r, c]) => `${r}:${c}`));
  for (let r = rect.r0; r <= rect.r1; r++) {
    for (let c = rect.c0; c <= rect.c1; c++) {
      if (!seen.has(`${r}:${c}`)) {
        seen.add(`${r}:${c}`);
        out.push([r, c]);
      }
    }
  }
  return out.length > MAX_WATCHES ? null : out;
}

/** Las celdas de la hoja sin las elegidas en la ventana. */
export function removeWatches(current: [number, number][], remove: { r: number; c: number }[]): [number, number][] {
  const gone = new Set(remove.map((x) => `${x.r}:${x.c}`));
  return current.filter(([r, c]) => !gone.has(`${r}:${c}`));
}

export const watchOp = (sheet: string, cells: [number, number][]): Op => ({ type: 'watches', sheet, cells });

export const watchKey = (w: { sheet: string; r: number; c: number }): string => `${w.sheet}:${w.r}:${w.c}`;
