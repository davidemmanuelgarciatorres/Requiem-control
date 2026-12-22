import { area, contains, intersects, norm } from './a1';
import type { Rect } from './types';

/** Selección de celdas, como Excel. `anchor` y `focus` son las esquinas del área actual (la última que se eligió) y
 * `active`, la celda activa. `extra` son las otras áreas de una selección múltiple (Ctrl+clic o «Ir a especial»), en el
 * orden en que se eligieron; sin `extra`, la selección es un solo rango. */
export type Pos = { r: number; c: number };
export type Selection = { active: Pos; anchor: Pos; focus: Pos; extra?: Rect[] };

/** Cuántas áreas puede tener una selección (las mismas que acepta el servidor). */
export const MAX_AREAS = 2000;

export const currentArea = (s: Selection): Rect => norm({ r0: s.anchor.r, c0: s.anchor.c, r1: s.focus.r, c1: s.focus.c });

/** Todas las áreas: las anteriores y, al final, la actual. */
export const selAreas = (s: Selection): Rect[] => (s.extra?.length ? [...s.extra, currentArea(s)] : [currentArea(s)]);

export const isMulti = (s: Selection): boolean => !!s.extra?.length;

/** Una selección con estas áreas; la celda activa queda en la esquina de la última (como al terminar «Ir a especial»). */
export function fromAreas(areas: Rect[], active?: Pos): Selection {
  const last = areas[areas.length - 1]!;
  const at = active && contains(last, active.r, active.c) ? active : { r: last.r0, c: last.c0 };
  const extra = areas.slice(0, -1);
  return { active: at, anchor: { r: last.r0, c: last.c0 }, focus: { r: last.r1, c: last.c1 }, ...(extra.length ? { extra } : {}) };
}

/** Lo que encontró «Ir a especial» como selección: si la celda activa quedó dentro, sigue siendo la activa (en su
 * área); si no, pasa a la primera celda de la primera área. El orden de las áreas se conserva (Enter las recorre así). */
export function fromFound(areas: Rect[], active: Pos): Selection {
  const i = Math.max(0, areas.findIndex((x) => contains(x, active.r, active.c)));
  const cur = areas[i]!;
  const extra = [...areas.slice(i + 1), ...areas.slice(0, i)];
  const at = contains(cur, active.r, active.c) ? active : { r: cur.r0, c: cur.c0 };
  return { active: at, anchor: { r: cur.r0, c: cur.c0 }, focus: { r: cur.r1, c: cur.c1 }, ...(extra.length ? { extra } : {}) };
}

/** Ctrl+clic: lo elegido sigue y empieza un área nueva en `at` (o con el rango `rect`, como una celda combinada o una
 * fila completa). Con demasiadas áreas, las más antiguas se dejan. */
export function addArea(s: Selection, at: Pos, rect?: Rect): Selection {
  const extra = selAreas(s).slice(-(MAX_AREAS - 1));
  const r = rect ?? { r0: at.r, c0: at.c, r1: at.r, c1: at.c };
  return { active: at, anchor: { r: r.r0, c: r.c0 }, focus: { r: r.r1, c: r.c1 }, extra };
}

/** La selección dentro de una hoja de `rows` × `cols` (por ejemplo, después de eliminar filas). */
export function clampSelection(s: Selection, rows: number, cols: number): Selection {
  const fix = (p: Pos) => ({ r: Math.min(p.r, rows - 1), c: Math.min(p.c, cols - 1) });
  const base = { active: fix(s.active), anchor: fix(s.anchor), focus: fix(s.focus) };
  if (!s.extra?.length) return base;
  const sheet = { r0: 0, c0: 0, r1: rows - 1, c1: cols - 1 };
  const extra = s.extra
    .filter((x) => intersects(x, sheet))
    .map((x) => ({ r0: x.r0, c0: x.c0, r1: Math.min(x.r1, rows - 1), c1: Math.min(x.c1, cols - 1) }));
  return extra.length ? { ...base, extra } : base;
}

export const inAreas = (areas: Rect[], r: number, c: number): boolean => areas.some((x) => contains(x, r, c));

/** Celdas elegidas, sin contar dos veces las que están en más de un área. */
export function cellCount(areas: Rect[]): number {
  if (areas.length === 1) return area(areas[0]!);
  let total = 0;
  areas.forEach((x, i) => {
    for (let r = x.r0; r <= x.r1; r++) {
      for (let c = x.c0; c <= x.c1; c++) if (!areas.slice(0, i).some((y) => contains(y, r, c))) total++;
    }
  });
  return total;
}

/** Enter (o Mayús+Enter) dentro de lo elegido, como Excel: baja por la columna, pasa a la siguiente y, al final del
 * área, sigue en la próxima área (con un solo rango, vuelve al principio). `byRow` (Tab y Mayús+Tab) recorre por filas.
 * `null` si hay una sola celda elegida: Enter baja como siempre. */
export function stepInAreas(s: Selection, back: boolean, byRow = false): Selection | null {
  const cur = currentArea(s);
  const extra = s.extra ?? [];
  if (!extra.length && area(cur) === 1) return null;
  let { r, c } = s.active;
  const d = back ? -1 : 1;
  if (byRow) {
    c += d;
    if (c > cur.c1 || c < cur.c0) [r, c] = [r + d, back ? cur.c1 : cur.c0];
  } else {
    r += d;
    if (r > cur.r1 || r < cur.r0) [r, c] = [back ? cur.r1 : cur.r0, c + d];
  }
  const past = byRow ? r > cur.r1 || r < cur.r0 : c > cur.c1 || c < cur.c0;
  if (!past) return { ...s, active: { r, c } };
  const corner = (x: Rect): Pos => (back ? { r: x.r1, c: x.c1 } : { r: x.r0, c: x.c0 });
  if (!extra.length) return { ...s, active: corner(cur) };
  // Se pasa a la siguiente área (o a la anterior); la actual queda al otro extremo, así el orden se conserva.
  const next = back ? extra[extra.length - 1]! : extra[0]!;
  const rest = back ? [cur, ...extra.slice(0, -1)] : [...extra.slice(1), cur];
  return { active: corner(next), anchor: { r: next.r0, c: next.c0 }, focus: { r: next.r1, c: next.c1 }, extra: rest };
}
