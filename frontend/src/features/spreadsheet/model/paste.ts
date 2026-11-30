import { transpose } from './clipboard';
import { formatValue } from './numfmt';
import { mergeStyle } from './style';
import type { Cell, CellStyle, Rect, StylePatch, WorkbookSettings } from './types';

/** Máximo de celdas por copia (igual que el máximo de celdas por cambio en el servidor). */
export const MAX_COPY = 50_000;

export type ClipCell = { text: string; style: CellStyle | null };
export type PasteMode = 'all' | 'values' | 'formats' | 'transposed';
/** Cambio de una celda tal como lo recibe la operación `set_cells`. */
export type CellPatch = { r: number; c: number; input?: string | null; style?: StylePatch | null };

/** Lo que se ve en un rango (texto con formato numérico y estilo) para el portapapeles del sistema. */
export function captureRange(
  getCell: (r: number, c: number) => Cell | undefined,
  rect: Rect,
  settings: Pick<WorkbookSettings, 'locale' | 'decimal'>,
): { rows: ClipCell[][]; formulas: boolean } {
  const rows: ClipCell[][] = [];
  let formulas = false;
  for (let r = rect.r0; r <= rect.r1; r++) {
    const row: ClipCell[] = [];
    for (let c = rect.c0; c <= rect.c1; c++) {
      const cell = getCell(r, c);
      if (cell?.i?.startsWith('=')) formulas = true;
      row.push({ text: cell?.v ? formatValue(cell.v, cell.s?.nf, settings) : cell?.i ?? '', style: cell?.s ?? null });
    }
    rows.push(row);
  }
  return { rows, formulas };
}

/** Lo que trae una tabla HTML pegada (ver `parseHTML`); el resto del formato del destino se conserva. */
const PASTED_STYLE_KEYS = ['b', 'i', 'fc', 'bg'] as const;

function pastedStyle(s: CellStyle | null): StylePatch {
  const patch: StylePatch = {};
  for (const k of PASTED_STYLE_KEYS) (patch as Record<string, unknown>)[k] = s?.[k] ?? null;
  return patch;
}

/** Celdas a escribir al pegar desde otra aplicación (texto separado por tabuladores o tabla HTML). */
export function externalPaste(rows: ClipCell[][], at: { r: number; c: number }, mode: PasteMode, withStyles: boolean): { cells: CellPatch[]; rect: Rect } {
  const grid = mode === 'transposed' ? transpose(rows, { text: '', style: null }) : rows;
  const width = Math.max(1, ...grid.map((r) => r.length));
  const cells: CellPatch[] = [];
  grid.forEach((row, i) => {
    for (let j = 0; j < width; j++) {
      const src = row[j] ?? { text: '', style: null };
      const out: CellPatch = { r: at.r + i, c: at.c + j };
      if (mode !== 'formats') out.input = src.text;
      if (withStyles && mode !== 'values') out.style = pastedStyle(src.style);
      if ('input' in out || 'style' in out) cells.push(out);
    }
  });
  return { cells, rect: { r0: at.r, c0: at.c, r1: at.r + grid.length - 1, c1: at.c + width - 1 } };
}

/** Cómo se verán las celdas mientras el servidor confirma el cambio (el valor tipado llega con la respuesta). */
export function optimisticCells(patches: CellPatch[], getCell: (r: number, c: number) => Cell | undefined): Cell[] {
  return patches.map((p) => {
    const prev = getCell(p.r, p.c);
    const i = p.input !== undefined ? p.input || null : prev?.i ?? null;
    const s = p.style !== undefined ? (p.style === null ? null : mergeStyle(prev?.s, p.style)) : prev?.s ?? null;
    return { r: p.r, c: p.c, i, v: p.input !== undefined ? null : prev?.v ?? null, s };
  });
}

/** Vista inmediata de un cambio de formato sobre un rango (solo si es pequeño). */
export function optimisticStyle(rect: Rect, patch: StylePatch, getCell: (r: number, c: number) => Cell | undefined, max = 5000): Cell[] | undefined {
  if ((rect.r1 - rect.r0 + 1) * (rect.c1 - rect.c0 + 1) > max) return undefined;
  const out: Cell[] = [];
  for (let r = rect.r0; r <= rect.r1; r++) {
    for (let c = rect.c0; c <= rect.c1; c++) {
      const prev = getCell(r, c);
      out.push({ r, c, i: prev?.i ?? null, v: prev?.v ?? null, s: mergeStyle(prev?.s, patch) });
    }
  }
  return out;
}
