import { CELL_STYLE_DATA } from './cellStyleData';
import type { CellStyle, StylePatch } from './types';

/**
 * Inicio → Estilos de celda: los estilos integrados de Excel. Cada uno cambia solo las partes del formato que
 * incluye (número, alineación, fuente, bordes, relleno); lo demás de la celda se queda. El servidor
 * (backend/app/sheets/cell_styles.py) tiene el catálogo y hace el cambio; aquí está lo mismo para la galería y para
 * ver el cambio antes de que responda.
 */
export type CellStylePart = 'number' | 'alignment' | 'font' | 'border' | 'fill';
export type CellStyleGroup = 'goodBad' | 'dataModel' | 'titles' | 'themed' | 'number';
export type CellStyleDef = { name: string; group: CellStyleGroup; includes: CellStylePart[]; look: CellStyle };

/** Las claves de formato de cada parte (las mismas que PARTS en el servidor). */
export const CELL_STYLE_PARTS: Record<CellStylePart, (keyof CellStyle)[]> = {
  number: ['nf'],
  alignment: ['ha', 'va', 'wr', 'ind', 'rot', 'vt', 'sh'],
  font: ['b', 'i', 'u', 's', 'ff', 'fs', 'fc', 'ts'],
  border: ['bt', 'bb', 'bl', 'br'],
  fill: ['bg'],
};

/** Los grupos de la galería, en el orden de Excel. */
export const CELL_STYLE_GROUPS: CellStyleGroup[] = ['goodBad', 'dataModel', 'titles', 'themed', 'number'];

export const CELL_STYLES: readonly CellStyleDef[] = CELL_STYLE_DATA;
const BY_NAME = new Map(CELL_STYLES.map((s) => [s.name, s]));

export function cellStyle(name: string): CellStyleDef | undefined {
  return BY_NAME.get(name);
}

export function cellStylesIn(group: CellStyleGroup): CellStyleDef[] {
  return CELL_STYLES.filter((s) => s.group === group);
}

/** El cambio de formato que hace el estilo (como patch_for del servidor); null si no existe. */
export function cellStylePatch(name: string): StylePatch | null {
  const def = BY_NAME.get(name);
  if (!def) return null;
  const patch: Record<string, unknown> = {};
  for (const part of def.includes) for (const key of CELL_STYLE_PARTS[part]) patch[key] = def.look[key] ?? null;
  patch.cn = name === 'Normal' ? null : name;
  return patch as StylePatch;
}

/** «20% - Accent3» → ['20%', 3]; «Accent3» → [null, 3]; otro nombre → null. */
export function accentParts(name: string): [string | null, number] | null {
  const m = /^(?:(\d0%) - )?Accent(\d)$/.exec(name);
  return m ? [m[1] ?? null, Number(m[2])] : null;
}
