/** Formato → Colores alternos: filas de dos colores (con encabezado y pie si se piden) hechos con reglas de formato
 * condicional, para que se vean igual en la hoja, al imprimir y en XLSX y ODS. */
import { autoTextColor } from './color';
import type { CfRule, CfSpec } from './condformat';
import type { Op, Rect } from './types';

export type BandColors = { head: string; c1: string; c2: string; foot: string };
export type Banding = { rect: Rect; header: boolean; footer: boolean; colors: BandColors };

/** Los estilos predeterminados (como los de Hojas de cálculo de Google): encabezado oscuro y dos tonos claros. */
export const BAND_PRESETS: BandColors[] = [
  { head: '#5B6770', c1: '#FFFFFF', c2: '#E8EAED', foot: '#D0D4D9' },
  { head: '#2F5597', c1: '#FFFFFF', c2: '#DEEAF6', foot: '#BDD7EE' },
  { head: '#38761D', c1: '#FFFFFF', c2: '#E2EFDA', foot: '#C6E0B4' },
  { head: '#C55A11', c1: '#FFFFFF', c2: '#FBE5D6', foot: '#F8CBAD' },
  { head: '#7030A0', c1: '#FFFFFF', c2: '#EADCF4', foot: '#D5B9EA' },
  { head: '#0B7A75', c1: '#FFFFFF', c2: '#DDF1F0', foot: '#B7E1DE' },
  { head: '#B4232A', c1: '#FFFFFF', c2: '#F9DEDC', foot: '#F2B8B5' },
  { head: '#7F6000', c1: '#FFFFFF', c2: '#FFF2CC', foot: '#FFE699' },
];

const BAND = /^=MOD\(ROW\(\)[,;]2\)=[01]$/i;
const ALWAYS = /^=TRUE$/i;

/** ¿La regla es de colores alternos? (las que agrega este cuadro: encabezado o pie siempre, o filas pares e impares). */
export const isBandRule = (r: CfSpec) => r.type === 'formula' && !!r.f1 && (BAND.test(r.f1) || ALWAYS.test(r.f1)) && !!r.style?.bg;

const overlaps = (a: Rect, r: [number, number, number, number]) => a.r0 <= r[2] && r[0] <= a.r1 && a.c0 <= r[3] && r[1] <= a.c1;

/** Las reglas de colores alternos que tocan el rango (las que se quitan o se reemplazan). */
export const bandRulesIn = (rules: CfRule[] | undefined, rect: Rect) =>
  (rules ?? []).filter((r) => isBandRule(r) && r.ranges.some((x) => overlaps(rect, x)));

/** Las operaciones que aplican los colores alternos (quitando antes los que ya había en el rango). Con encabezado, la
 * primera fila; con pie, la última; el resto alterna empezando por el primer color. Null si no queda ninguna fila de
 * datos (un rango de una fila con encabezado y pie). */
export function bandingOps(sheet: string, b: Banding, existing: CfRule[] | undefined, sep = ','): Op[] | null {
  const { rect, header, footer, colors } = b;
  const d0 = rect.r0 + (header ? 1 : 0);
  const d1 = rect.r1 - (footer ? 1 : 0);
  if (d1 < d0) return null;
  const ops: Op[] = [];
  const old = bandRulesIn(existing, rect).map((r) => r.id);
  if (old.length) ops.push({ type: 'cf_delete', sheet, ids: old });
  const add = (r0: number, r1: number, f1: string, bg: string, bold = false) => {
    const fc = autoTextColor(bg);
    ops.push({
      type: 'cf_add', sheet, ranges: [[r0, rect.c0, r1, rect.c1]], at: [r0, rect.c0],
      rule: { type: 'formula', f1, style: { bg, ...(bold ? { b: true } : {}), ...(fc ? { fc } : {}) } },
    });
  };
  // La paridad de la fila (no la distancia al inicio) para que siga alternando al insertar o borrar filas. cf_add pone
  // cada regla nueva con la prioridad más alta: primero las filas, luego encabezado y pie.
  const first = (d0 + 1) % 2;
  add(d0, d1, `=MOD(ROW()${sep}2)=${1 - first}`, colors.c2);
  add(d0, d1, `=MOD(ROW()${sep}2)=${first}`, colors.c1);
  if (header) add(rect.r0, rect.r0, '=TRUE', colors.head, true);
  if (footer) add(rect.r1, rect.r1, '=TRUE', colors.foot, true);
  return ops;
}
