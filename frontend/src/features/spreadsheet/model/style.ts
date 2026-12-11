import type { CellStyle, StylePatch } from './types';

/** Igual que `merge_style` del servidor: una clave con valor la establece; `null`/`false` la quita. */
export function mergeStyle(old: CellStyle | null | undefined, patch: StylePatch): CellStyle | null {
  const out: Record<string, unknown> = { ...(old ?? {}) };
  for (const [k, v] of Object.entries(patch)) {
    if (v === undefined) continue;
    if (v === null || v === false || (k === 'rot' && v === 0)) delete out[k];
    else out[k] = v;
  }
  // Girado o vertical: en Excel es una sola propiedad; gana lo que se pidió (igual que en el servidor).
  if ('rot' in out && 'vt' in out) delete out[patch.vt !== undefined ? 'rot' : 'vt'];
  return Object.keys(out).length ? (out as CellStyle) : null;
}
