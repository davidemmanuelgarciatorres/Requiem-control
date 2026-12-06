/** Ordenar (Datos → Ordenar, Inicio → Ordenar y filtrar): el rango que se ordena, sus niveles y las listas. */

import { colLetters } from './a1';
import type { Op, Rect } from './types';

export type SortBy = 'values' | 'fill' | 'color';
export type SortKind = 'text' | 'number' | 'date';

/** Un nivel del diálogo: columna (o fila), qué se compara y en qué sentido. */
export type SortLevel = {
  index: number;
  by: SortBy;
  descending: boolean;
  /** Ordenar por color: el color que va arriba (o abajo); null = sin color. */
  color: string | null;
  /** Lista personalizada (meses, días o una propia). */
  order: string[] | null;
};

/** Lo que el servidor sabe del rango (GET …/region). */
export type SortRegion = {
  revision: number;
  range: [number, number, number, number];
  empty: boolean;
  header: boolean;
  labels: string[];
  kinds: SortKind[];
  colors: Record<string, { fill: string[]; font: string[] }>;
};

export type SortSpec = {
  range: Rect;
  header: boolean;
  orientation: 'rows' | 'cols';
  caseSensitive: boolean;
  levels: SortLevel[];
};

export const MAX_LEVELS = 64;
export const MAX_LIST = 1000;

export const rectOf = (v: [number, number, number, number]): Rect => ({ r0: v[0], c0: v[1], r1: v[2], c1: v[3] });

export const level = (index: number): SortLevel => ({ index, by: 'values', descending: false, color: null, order: null });

/** La operación que se envía al servidor. */
export function sortOp(sheet: string, spec: SortSpec): Op {
  const rows = spec.orientation === 'rows';
  return {
    type: 'sort',
    sheet,
    range: [spec.range.r0, spec.range.c0, spec.range.r1, spec.range.c1],
    header: rows && spec.header,
    orientation: spec.orientation,
    case_sensitive: spec.caseSensitive,
    keys: spec.levels.map((l) => ({
      index: l.index,
      by: l.by,
      descending: l.descending,
      ...(l.by !== 'values' ? { color: l.color } : {}),
      ...(l.by === 'values' && l.order ? { order: l.order } : {}),
    })),
  };
}

/** Índice del primer nivel que repite columna y criterio de otro anterior (Excel no lo permite), o -1. */
export function duplicateLevel(levels: SortLevel[]): number {
  const seen = new Set<string>();
  for (let i = 0; i < levels.length; i++) {
    const l = levels[i]!;
    const id = `${l.index}|${l.by}|${l.by === 'values' ? '' : (l.color ?? '').toUpperCase()}`;
    if (seen.has(id)) return i;
    seen.add(id);
  }
  return -1;
}

/** Hay datos junto a la selección (a sus lados): Excel pregunta si ampliarla antes de ordenar. */
export const dataBeside = (sel: Rect, region: Rect): boolean => region.c0 < sel.c0 || region.c1 > sel.c1;

/** Nombre de una columna (o fila) en el diálogo: su título si hay encabezados; si no, «Columna B» / «Fila 3». */
export function lineLabel(
  index: number, spec: Pick<SortSpec, 'range' | 'header' | 'orientation'>, labels: string[], t: { column: string; row: string },
): string {
  if (spec.orientation === 'cols') return `${t.row} ${index + 1}`;
  const title = spec.header ? labels[index - spec.range.c0]?.trim() : '';
  return title || `${t.column} ${colLetters(index)}`;
}

/** Una lista escrita por la persona: separada por comas o renglones, sin vacíos ni repetidos. */
export function parseList(text: string): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const raw of text.split(/[,\n]/)) {
    const item = raw.trim();
    const k = item.toLocaleLowerCase();
    if (item && !seen.has(k) && out.length < MAX_LIST) {
      seen.add(k);
      out.push(item.slice(0, 255));
    }
  }
  return out;
}

/** Listas personalizadas predefinidas (como las de Excel), en el idioma de la interfaz. */
export function builtinLists(lang: 'es' | 'en'): string[][] {
  return lang === 'en'
    ? [
        ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
        ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'],
        ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
        ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
      ]
    : [
        ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'],
        ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'],
        ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'],
        ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'],
      ];
}

/** Texto corto de una lista para el diálogo («enero, febrero, marzo, …»). */
export const listText = (items: string[], max = 4): string => (items.length > max ? `${items.slice(0, max).join(', ')}, …` : items.join(', '));
