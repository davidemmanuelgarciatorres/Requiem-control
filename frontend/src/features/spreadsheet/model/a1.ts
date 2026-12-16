import type { Rect } from './types';

export const MAX_ROWS = 1_048_576;
export const MAX_COLS = 16_384;

/** 0 → A, 25 → Z, 26 → AA. */
export function colLetters(col: number): string {
  let n = col + 1;
  let out = '';
  while (n > 0) {
    const rem = (n - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

export function colIndex(letters: string): number {
  let n = 0;
  for (const ch of letters.toUpperCase()) {
    if (ch < 'A' || ch > 'Z') return -1;
    n = n * 26 + (ch.charCodeAt(0) - 64);
  }
  return n - 1;
}

export const a1 = (r: number, c: number): string => `${colLetters(c)}${r + 1}`;

/** «B12» → {r: 11, c: 1}; también acepta «$B$12». Devuelve null si no es una dirección válida. */
export function parseA1(text: string): { r: number; c: number } | null {
  const m = /^\$?([A-Za-z]{1,3})\$?(\d{1,7})$/.exec(text.trim());
  if (!m || !m[1] || !m[2]) return null;
  const c = colIndex(m[1]);
  const r = Number(m[2]) - 1;
  if (c < 0 || c >= MAX_COLS || r < 0 || r >= MAX_ROWS) return null;
  return { r, c };
}

/** «A1:C5», «C5», «A:A» o «3:3» (con las dimensiones de la hoja para columnas y filas completas). */
export function parseRange(text: string, rows: number, cols: number): Rect | null {
  const parts = text.trim().split(':');
  if (parts.length === 1) {
    const p = parseA1(parts[0] ?? '');
    return p ? { r0: p.r, c0: p.c, r1: p.r, c1: p.c } : null;
  }
  if (parts.length !== 2) return null;
  const a = parts[0] ?? '';
  const b = parts[1] ?? '';
  if (/^[A-Za-z]{1,3}$/.test(a) && /^[A-Za-z]{1,3}$/.test(b)) return norm({ r0: 0, c0: colIndex(a), r1: rows - 1, c1: colIndex(b) });
  if (/^\d+$/.test(a) && /^\d+$/.test(b)) return norm({ r0: Number(a) - 1, c0: 0, r1: Number(b) - 1, c1: cols - 1 });
  const p = parseA1(a);
  const q = parseA1(b);
  return p && q ? norm({ r0: p.r, c0: p.c, r1: q.r, c1: q.c }) : null;
}

/** El rango con referencias fijas, como lo muestra Excel en sus cuadros: «$A$1:$C$7» (o «$B$2»). */
export function absRange(r: Rect): string {
  const one = (row: number, col: number) => `$${colLetters(col)}$${row + 1}`;
  return r.r0 === r.r1 && r.c0 === r.c1 ? one(r.r0, r.c0) : `${one(r.r0, r.c0)}:${one(r.r1, r.c1)}`;
}

export function norm(r: Rect): Rect {
  return { r0: Math.min(r.r0, r.r1), c0: Math.min(r.c0, r.c1), r1: Math.max(r.r0, r.r1), c1: Math.max(r.c0, r.c1) };
}

export const area = (r: Rect): number => (r.r1 - r.r0 + 1) * (r.c1 - r.c0 + 1);
export const contains = (r: Rect, row: number, col: number): boolean => row >= r.r0 && row <= r.r1 && col >= r.c0 && col <= r.c1;
export const intersects = (a: Rect, b: Rect): boolean => !(b.r0 > a.r1 || b.r1 < a.r0 || b.c0 > a.c1 || b.c1 < a.c0);

export function rectLabel(r: Rect, rows: number, cols: number): string {
  if (r.r0 === 0 && r.r1 === rows - 1 && !(r.c0 === 0 && r.c1 === cols - 1)) return `${colLetters(r.c0)}:${colLetters(r.c1)}`;
  if (r.c0 === 0 && r.c1 === cols - 1 && !(r.r0 === 0 && r.r1 === rows - 1)) return `${r.r0 + 1}:${r.r1 + 1}`;
  return area(r) === 1 ? a1(r.r0, r.c0) : `${a1(r.r0, r.c0)}:${a1(r.r1, r.c1)}`;
}

export const toList = (r: Rect): [number, number, number, number] => [r.r0, r.c0, r.r1, r.c1];
export const key = (r: number, c: number): string => `${r}:${c}`;

/** ¿Está el índice dentro de algún intervalo oculto? */
export const isHidden = (spans: [number, number][], i: number): boolean => spans.some(([s, e]) => i >= s && i <= e);
