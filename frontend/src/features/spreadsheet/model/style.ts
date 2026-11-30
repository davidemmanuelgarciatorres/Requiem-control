import type { CellStyle, StylePatch } from './types';

/** Igual que `merge_style` del servidor: una clave con valor la establece; `null`/`false` la quita. */
export function mergeStyle(old: CellStyle | null | undefined, patch: StylePatch): CellStyle | null {
  const out: Record<string, unknown> = { ...(old ?? {}) };
  for (const [k, v] of Object.entries(patch)) {
    if (v === undefined) continue;
    if (v === null || v === false) delete out[k];
    else out[k] = v;
  }
  return Object.keys(out).length ? (out as CellStyle) : null;
}
