/**
 * Segmentaciones de datos (Insertar → Segmentación de datos). Ver backend/app/sheets/slicers.py: una segmentación es un
 * objeto de dibujo de un campo de una tabla dinámica (`pivot`, su identificador) o de una columna de una tabla (`table`,
 * su nombre). Lo elegido no se guarda en el objeto sino en el filtro de ese campo o columna; sus botones (elementos,
 * cuáles están elegidos y cuáles tienen datos) los arma el servidor. Aquí: el modelo, los 12 estilos de Excel, qué
 * queda elegido con cada clic y las operaciones.
 */
import type { Pivot } from './pivots';
import type { Table } from './tables';
import type { Op } from './types';

export const SLICER_STYLES = [
  'SlicerStyleLight1', 'SlicerStyleLight2', 'SlicerStyleLight3', 'SlicerStyleLight4', 'SlicerStyleLight5', 'SlicerStyleLight6',
  'SlicerStyleDark1', 'SlicerStyleDark2', 'SlicerStyleDark3', 'SlicerStyleDark4', 'SlicerStyleDark5', 'SlicerStyleDark6',
] as const;
export type SlicerStyle = (typeof SLICER_STYLES)[number];

export type SlicerFields = {
  pivot: string | null; table: string | null; field: string; caption: string; header: boolean; cols: number; sort: 'asc' | 'desc'; style: SlicerStyle;
};
/** Un botón: la clave con la que se elige, cómo se ve, si está elegido y si tiene datos con los demás filtros. */
export type SlicerItem = { key: string; label: string; selected: boolean; data: boolean };
/** Lo que dibuja una segmentación (GET …/slicers). `missing`: su tabla dinámica o tabla («target») o su campo
 * («field») ya no están. */
export type SlicerData = {
  id: string; name?: string; items: SlicerItem[]; truncated: boolean; filtered: boolean; missing: 'target' | 'field' | null; error?: string;
};

export const SLICER_W = 180;
export const SLICER_H = 250;
export const MAX_COLS = 20;
export const SLICER_DEFAULTS: Omit<SlicerFields, 'pivot' | 'table' | 'field'> = {
  caption: '', header: true, cols: 1, sort: 'asc', style: 'SlicerStyleLight1',
};

/** La segmentación con sus valores predeterminados (como la guarda el servidor). */
export function slicerOf<T extends Partial<SlicerFields>>(o: T): T & SlicerFields {
  return { pivot: null, table: null, field: '', ...SLICER_DEFAULTS, ...o };
}

// ---- estilos (los colores de énfasis del tema de Office 2013 en adelante, como las tablas)

const ACCENTS = ['#4472C4', '#ED7D31', '#A5A5A5', '#FFC000', '#5B9BD5', '#70AD47'];

/** Mezcla un color con blanco (`t` = cuánto blanco, 0 a 1). */
function tint(hex: string, t: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = (v: number) => Math.round(v + (255 - v) * t).toString(16).padStart(2, '0');
  return `#${ch((n >> 16) & 255)}${ch((n >> 8) & 255)}${ch(n & 255)}`.toUpperCase();
}
/** Mezcla un color con negro (`t` = cuánto negro, 0 a 1). */
function shade(hex: string, t: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = (v: number) => Math.round(v * (1 - t)).toString(16).padStart(2, '0');
  return `#${ch((n >> 16) & 255)}${ch((n >> 8) & 255)}${ch(n & 255)}`.toUpperCase();
}

export type SlicerColors = {
  /** El marco y el encabezado. */
  bg: string; border: string; head: string;
  /** Un botón elegido, uno sin elegir y uno sin datos (atenuado). */
  on: { bg: string; fg: string; border: string };
  off: { bg: string; fg: string; border: string };
  empty: { bg: string; fg: string; border: string };
};

/** Los colores de un estilo: los claros, con el botón elegido en un tono suave del color; los oscuros, en el color. */
export function slicerColors(style: SlicerStyle): SlicerColors {
  const i = SLICER_STYLES.indexOf(style);
  const accent = ACCENTS[(i < 0 ? 0 : i) % 6]!;
  const dark = i >= 6;
  const fgOn = dark ? (i % 6 === 2 || i % 6 === 3 ? '#000000' : '#FFFFFF') : '#000000';
  return {
    bg: '#FFFFFF',
    border: dark ? accent : tint(accent, 0.4),
    head: dark ? shade(accent, 0.25) : '#000000',
    on: { bg: dark ? accent : tint(accent, 0.6), fg: fgOn, border: dark ? shade(accent, 0.25) : tint(accent, 0.2) },
    off: { bg: '#FFFFFF', fg: '#000000', border: '#D9D9D9' },
    empty: { bg: '#FFFFFF', fg: '#A6A6A6', border: '#E7E7E7' },
  };
}

// ---- elegir

/**
 * Lo que queda elegido después de un clic, como Excel: un clic elige solo ese elemento; con «Selección múltiple» (o
 * Ctrl + clic) el elemento se agrega o se quita. Devuelve las claves elegidas, null si quedan todas (sin filtro: lo mismo
 * que «Borrar filtro»; también si se quita el último, como Excel) o undefined si no cambia nada.
 */
export function pickKeys(items: readonly SlicerItem[], key: string, multi: boolean): string[] | null | undefined {
  const current = items.filter((x) => x.selected).map((x) => x.key);
  let next: string[];
  if (!multi) next = [key];
  else if (current.includes(key)) next = current.filter((k) => k !== key);
  else next = [...current, key];
  if (!next.length || next.length >= items.length) return current.length >= items.length ? undefined : null;
  const same = next.length === current.length && next.every((k) => current.includes(k));
  return same ? undefined : next;
}

export const selectOp = (sheet: string, id: string, keys: string[] | null, overwrite = false): Op =>
  ({ type: 'slicer_select', sheet, id, keys, ...(overwrite ? { overwrite: true } : {}) });

// ---- insertar

/** Los campos que puede tener una segmentación: los del origen de la tabla dinámica (menos los agrupados por fechas en
 * un área, que Excel tampoco ofrece) o las columnas de la tabla. */
export function slicerFields(target: { pivot: Pivot } | { table: Table }): string[] {
  if ('table' in target) return target.table.columns.map((c) => c.name);
  const p = target.pivot;
  const placed = new Set([...p.rows, ...p.cols, ...p.filters].map((f) => f.toLowerCase()));
  return p.heads.filter((h) => !(placed.has(h.toLowerCase()) && p.fields[h]?.group?.kind === 'date'));
}

/** El nombre de una segmentación nueva, como Excel: el del campo («Producto») y, si ya se usa, «Producto 1», «Producto 2»… */
export function slicerName(names: readonly string[], field: string): string {
  const used = new Set(names);
  if (!used.has(field)) return field;
  let n = 1;
  while (used.has(`${field} ${n}`)) n++;
  return `${field} ${n}`;
}

/** Cuántas filas de botones caben (para dibujar): todas las que hacen falta con `cols` columnas. */
export const rowsFor = (n: number, cols: number) => Math.ceil(n / Math.max(1, cols));
