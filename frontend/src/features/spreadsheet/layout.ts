import { hiddenRowsOf, mergeSpans } from './model/filter';
import type { SheetMeta } from './model/types';

export const DEFAULT_COL_WIDTH = 100;
export const DEFAULT_ROW_HEIGHT = 24;
export const HEADER_WIDTH = 46;
export const HEADER_HEIGHT = 24;

/** Posiciones acumuladas de filas y columnas (con tamaños propios, ocultas y zoom) y búsqueda binaria. */
export class Axis {
  readonly starts: Float64Array;

  constructor(
    readonly count: number,
    sizes: Record<string, number>,
    hidden: [number, number][],
    readonly fallback: number,
    readonly zoom: number,
  ) {
    this.starts = new Float64Array(count + 1);
    // Los tramos ocultos en orden: se recorren junto con las filas (un filtro puede ocultar miles de tramos).
    const spans = mergeSpans(hidden);
    let k = 0;
    let acc = 0;
    for (let i = 0; i < count; i++) {
      this.starts[i] = acc;
      while (k < spans.length && spans[k]![1] < i) k++;
      const off = k < spans.length && spans[k]![0] <= i;
      acc += off ? 0 : Math.round((sizes[String(i)] ?? fallback) * zoom);
    }
    this.starts[count] = acc;
  }

  start(i: number): number {
    return this.starts[Math.max(0, Math.min(i, this.count))] ?? 0;
  }

  size(i: number): number {
    return this.start(i + 1) - this.start(i);
  }

  get total(): number {
    return this.start(this.count);
  }

  /** Índice de la fila o columna que contiene el píxel `px` (desde el inicio). */
  at(px: number): number {
    let lo = 0;
    let hi = this.count - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.start(mid) <= px) lo = mid;
      else hi = mid - 1;
    }
    return lo;
  }

  /** Siguiente índice visible en la dirección dada (salta filas/columnas ocultas). */
  step(i: number, dir: 1 | -1): number {
    let j = i + dir;
    while (j >= 0 && j < this.count && this.size(j) === 0) j += dir;
    return j < 0 || j >= this.count ? i : j;
  }
}

export function axes(sheet: SheetMeta, zoom: number) {
  return {
    rows: new Axis(sheet.row_count, sheet.row_heights, hiddenRowsOf(sheet), DEFAULT_ROW_HEIGHT, zoom),
    cols: new Axis(sheet.col_count, sheet.col_widths, sheet.hidden_cols, DEFAULT_COL_WIDTH, zoom),
  };
}
