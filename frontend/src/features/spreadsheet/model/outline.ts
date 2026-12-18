/**
 * Esquema de la hoja (Datos → Agrupar), como el de Excel. Lo guarda el servidor (`app/sheets/outline.py`): cada fila
 * o columna tiene un nivel de 0 a 7, en tramos `[inicio, fin, nivel]`. Un grupo de nivel N es un tramo seguido de
 * filas con nivel N o mayor; su fila de resumen (donde va el botón «−»/«+») es la de justo debajo, o la de arriba si los
 * resúmenes no van debajo. Contraer un grupo oculta sus filas y lo recuerda (`rows_closed`: su primer índice y su
 * nivel). Aquí solo se lee: dibujar el margen del esquema y saber a qué grupo se refiere un comando.
 */

export type OutlineAxis = 'row' | 'col';
export type OutlineSpan = [number, number, number];
export type Outline = {
  rows?: OutlineSpan[];
  cols?: OutlineSpan[];
  rows_closed?: [number, number][];
  cols_closed?: [number, number][];
  /** Dónde va el resumen de cada grupo: debajo (filas) y a la derecha (columnas), salvo que diga false. */
  below?: boolean;
  right?: boolean;
};
/** Un grupo: sus filas (o columnas), su nivel, si está contraído y su fila de resumen (null si cae fuera de la hoja). */
export type OutlineGroup = { start: number; end: number; level: number; closed: boolean; summary: number | null };

export const MAX_OUTLINE_LEVEL = 7;

export const spansOf = (o: Outline | undefined, axis: OutlineAxis): OutlineSpan[] => (axis === 'row' ? o?.rows : o?.cols) ?? [];
const closedOf = (o: Outline | undefined, axis: OutlineAxis): [number, number][] => (axis === 'row' ? o?.rows_closed : o?.cols_closed) ?? [];
/** Si el resumen va después del grupo (debajo o a la derecha). */
export const summaryAfter = (o: Outline | undefined, axis: OutlineAxis): boolean => (axis === 'row' ? o?.below : o?.right) !== false;

export const maxLevel = (spans: readonly OutlineSpan[]): number => spans.reduce((m, s) => Math.max(m, s[2]), 0);

export function hasOutline(o: Outline | undefined): boolean {
  return spansOf(o, 'row').length > 0 || spansOf(o, 'col').length > 0;
}

/** El nivel de una fila (o columna): 0 si no está en ningún grupo. */
export function levelAt(spans: readonly OutlineSpan[], i: number): number {
  for (const [a, b, n] of spans) {
    if (a > i) break;
    if (i <= b) return n;
  }
  return 0;
}

/** Los grupos de un nivel: tramos seguidos con ese nivel o más. */
export function groupsAt(spans: readonly OutlineSpan[], level: number): [number, number][] {
  const out: [number, number][] = [];
  for (const [a, b, n] of spans) {
    if (n < level) continue;
    const last = out[out.length - 1];
    if (last && last[1] + 1 === a) last[1] = b;
    else out.push([a, b]);
  }
  return out;
}

/** Todos los grupos, ordenados por inicio y, entre los que empiezan juntos, de afuera hacia adentro. `count`: cuántas
 * filas (o columnas) tiene la hoja, para saber si la de resumen existe. */
export function allGroups(o: Outline | undefined, axis: OutlineAxis, count: number): OutlineGroup[] {
  const spans = spansOf(o, axis);
  const after = summaryAfter(o, axis);
  const closed = closedOf(o, axis);
  const out: OutlineGroup[] = [];
  for (let level = 1; level <= maxLevel(spans); level++) {
    for (const [start, end] of groupsAt(spans, level)) {
      const s = after ? end + 1 : start - 1;
      out.push({ start, end, level, closed: closed.some(([i, n]) => n === level && i >= start && i <= end), summary: s >= 0 && s < count ? s : null });
    }
  }
  return out.sort((x, y) => x.start - y.start || x.level - y.level);
}

/** Datos → Ocultar detalle: el grupo que se contrae desde la fila (o columna) `i` (null si no hay ninguno abierto). Desde
 * una fila de resumen, el detalle que resume (el de más adentro primero); si no, el grupo más adentro que la contiene. */
export function hideTarget(o: Outline | undefined, axis: OutlineAxis, i: number, count: number): OutlineGroup | null {
  const groups = allGroups(o, axis, count).filter((g) => !g.closed);
  const summarized = groups.filter((g) => g.summary === i).sort((x, y) => y.level - x.level)[0];
  if (summarized) return summarized;
  return groups.filter((g) => g.start <= i && i <= g.end).sort((x, y) => y.level - x.level)[0] ?? null;
}

/** Datos → Mostrar detalle: el grupo contraído que se expande desde su fila de resumen `i` (o que la contiene). */
export function showTarget(o: Outline | undefined, axis: OutlineAxis, i: number, count: number): OutlineGroup | null {
  const groups = allGroups(o, axis, count).filter((g) => g.closed);
  const summarized = groups.filter((g) => g.summary === i).sort((x, y) => x.level - y.level)[0];
  if (summarized) return summarized;
  return groups.filter((g) => g.start <= i && i <= g.end).sort((x, y) => x.level - y.level)[0] ?? null;
}

/** Las funciones de Datos → Subtotal, en el orden del cuadro de Excel, con su número de SUBTOTAL. */
export const SUBTOTAL_FNS = [
  { key: 'sum', fn: 9 }, { key: 'count', fn: 3 }, { key: 'average', fn: 1 }, { key: 'max', fn: 4 }, { key: 'min', fn: 5 }, { key: 'product', fn: 6 },
  { key: 'countNums', fn: 2 }, { key: 'stdev', fn: 7 }, { key: 'stdevp', fn: 8 }, { key: 'var', fn: 10 }, { key: 'varp', fn: 11 },
] as const;
export type SubtotalFnKey = (typeof SUBTOTAL_FNS)[number]['key'];

/** Lo que se elige en el cuadro Subtotales (las columnas son índices de la hoja). */
export type SubtotalSpec = { by: number; fn: number; cols: number[]; replace: boolean; pageBreaks: boolean; below: boolean };

/** Lo que propone Excel al abrir el cuadro: por la primera columna, con Suma, en la última columna. */
export const defaultSubtotal = (list: { c0: number; c1: number }): SubtotalSpec => ({
  by: list.c0, fn: 9, cols: [list.c1], replace: true, pageBreaks: false, below: true,
});

export function subtotalOp(sheet: string, list: { r0: number; c0: number; r1: number; c1: number }, spec: SubtotalSpec) {
  return {
    type: 'subtotals', sheet, range: [list.r0, list.c0, list.r1, list.c1], by: spec.by, fn: spec.fn,
    cols: [...new Set(spec.cols)].sort((a, b) => a - b), replace: spec.replace, page_breaks: spec.pageBreaks, below: spec.below,
  };
}
