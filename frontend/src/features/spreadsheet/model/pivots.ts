/**
 * Tablas dinámicas (Insertar → Tabla dinámica), como las de Excel. El servidor guarda cada una con su hoja, la calcula
 * con los datos de su origen y escribe el resultado en las celdas (ver backend app/sheets/pivots.py y pivot_engine.py).
 * Aquí está lo que necesita la interfaz: leerlas de la hoja, cambiar sus campos (la lista de campos con sus cuatro
 * áreas) y sus opciones, y dónde van los botones de la hoja (contraer, expandir y filtrar).
 */
import { newId } from './drawings';
import type { Op, Rect, SheetMeta } from './types';

/** «Σ Valores»: el lugar de los campos de valores en filas o columnas cuando hay dos o más. */
export const VALUES = '#values';
export const MAX_AREA = 64;
export const PIVOT_FUNCS = ['sum', 'count', 'average', 'max', 'min', 'product', 'countNums', 'stdDev', 'stdDevp', 'var', 'varp'] as const;
export const PIVOT_SHOW = [
  'normal', 'pct_grand', 'pct_col', 'pct_row', 'pct_parent_row', 'pct_parent_col', 'running', 'pct_running', 'rank_asc', 'rank_desc',
] as const;
export const DATE_LEVELS = ['years', 'quarters', 'months', 'days'] as const;
export const PIVOT_FORMS = ['compact', 'outline', 'tabular'] as const;
export const PIVOT_STYLES = ['PivotStyleLight16', 'PivotStyleMedium9', 'none'] as const;
export type PivotFn = (typeof PIVOT_FUNCS)[number];
export type PivotShow = (typeof PIVOT_SHOW)[number];
export type DateLevel = (typeof DATE_LEVELS)[number];
export type PivotForm = (typeof PIVOT_FORMS)[number];
export type PivotStyle = (typeof PIVOT_STYLES)[number];
/** Los «Mostrar valores como» que se calculan siguiendo un campo base (acumulado y clasificación). */
export const NEEDS_BASE: ReadonlySet<PivotShow> = new Set<PivotShow>(['running', 'pct_running', 'rank_asc', 'rank_desc']);

/** Un campo del área Valores (Configuración de campo de valor). */
export type ValueField = { field: string; fn: PivotFn; show: PivotShow; base: string | null; name: string; fmt: string | null };
/** Agrupar: fechas por años, trimestres, meses o días, o números en intervalos (desde, hasta y cada cuánto). */
export type Grouping = { kind: 'date' | 'number'; by: DateLevel[]; start: number | null; end: number | null; step: number };
/** Lo propio de un campo (o de un nivel de un campo de fechas agrupado): elementos ocultos y contraídos, orden,
 * subtotales y agrupamiento. Las claves de los elementos las da el servidor (ver `pivotsApi.items`). */
export type FieldOptions = { hidden: string[]; collapsed: string[]; sort: 'asc' | 'desc'; sort_by: number | null; subtotals: boolean; group: Grouping | null };
export const DEFAULT_OPTIONS: FieldOptions = { hidden: [], collapsed: [], sort: 'asc', sort_by: null, subtotals: true, group: null };

export type Pivot = {
  id: string; name: string; source: string; r: number; c: number;
  rows: string[]; cols: string[]; values: ValueField[]; filters: string[];
  fields: Record<string, Partial<FieldOptions>>;
  form: PivotForm; grand_rows: boolean; grand_cols: boolean; subtotals_top: boolean; headers: boolean; empty: string; style: PivotStyle; autofit: boolean;
  /** Lo que dejó el último cálculo: el rango que ocupa, los títulos del origen y si cada campo es de números (n), de
   * fechas (d) o de texto (t), y dónde van los botones (relativo a la esquina). */
  range: [number, number, number, number] | null; heads: string[]; kinds: string[]; marks: unknown[][];
  /** Lo que dibuja su gráfico dinámico: las filas de categorías y las columnas de series (relativas a la esquina). */
  chart?: { cats?: [number, string[]][]; series?: [number, string][]; col?: number };
};
/** Un elemento de un campo (su botón de filtro): la clave con la que lo guarda el servidor, cómo se ve y si está oculto. */
export type PivotItem = { key: string; label: string; hidden: boolean };
export type Area = 'filters' | 'cols' | 'rows' | 'values';
export const AREAS: readonly Area[] = ['filters', 'cols', 'rows', 'values'];

export const pivotsOf = (sheet: SheetMeta | undefined): Pivot[] => (Array.isArray(sheet?.pivots) ? (sheet.pivots as Pivot[]) : []);
export const pivotRect = (p: Pivot): Rect | null => (p.range ? { r0: p.range[0], c0: p.range[1], r1: p.range[2], c1: p.range[3] } : null);
export function pivotAt(sheet: SheetMeta | undefined, r: number, c: number): Pivot | undefined {
  return pivotsOf(sheet).find((p) => {
    const b = pivotRect(p);
    return !!b && r >= b.r0 && r <= b.r1 && c >= b.c0 && c <= b.c1;
  });
}
/** El primer nombre libre «TablaDinámica1», «TablaDinámica2»… (entre todas las del libro, sin distinguir mayúsculas). */
export function nextPivotName(sheets: SheetMeta[], base: string): string {
  const taken = new Set(sheets.flatMap((s) => pivotsOf(s).map((p) => p.name.toLowerCase())));
  let n = 1;
  while (taken.has(`${base}${n}`.toLowerCase())) n++;
  return `${base}${n}`;
}

export function newPivot(source: string, r: number, c: number, name: string): Pivot {
  return {
    id: newId(), name, source, r, c, rows: [], cols: [], values: [], filters: [], fields: {}, form: 'compact', grand_rows: true, grand_cols: true,
    subtotals_top: true, headers: true, empty: '', style: 'PivotStyleLight16', autofit: true, range: null, heads: [], kinds: [], marks: [],
  };
}

const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
/** Si el campo del origen es de números («n»), fechas («d») o texto («t»). */
export function kindOf(p: Pivot, field: string): string {
  const i = p.heads.findIndex((h) => same(h, field));
  return i < 0 ? 't' : p.kinds[i] ?? 't';
}
/** El área de filas, columnas o filtros donde está el campo (un campo solo puede estar en una), o null. */
export function areaOf(p: Pivot, field: string): Exclude<Area, 'values'> | null {
  for (const a of ['rows', 'cols', 'filters'] as const) if (p[a].some((x) => same(x, field))) return a;
  return null;
}
/** Si el campo está en la tabla dinámica (en cualquier área): la casilla de la lista de campos. */
export const isUsed = (p: Pivot, field: string) => !!areaOf(p, field) || p.values.some((v) => same(v.field, field));
export function optionsOf(p: Pivot, level: string): FieldOptions {
  const own = p.fields[level] ?? Object.entries(p.fields).find(([k]) => same(k, level))?.[1];
  return { ...DEFAULT_OPTIONS, ...own };
}

/** Como el servidor: con dos o más campos de valores, «Σ Valores» va en columnas (si no está ya en filas o columnas);
 * con menos, se quita. */
function normalized(p: Pivot): Pivot {
  const many = p.values.length >= 2;
  const has = p.rows.includes(VALUES) || p.cols.includes(VALUES);
  if (many && !has) return { ...p, cols: [...p.cols, VALUES] };
  if (!many && has) return { ...p, rows: p.rows.filter((x) => x !== VALUES), cols: p.cols.filter((x) => x !== VALUES) };
  return p;
}
const valueFor = (p: Pivot, field: string): ValueField => ({
  // Como Excel: los números se suman y lo demás se cuenta.
  field, fn: kindOf(p, field) === 'n' ? 'sum' : 'count', show: 'normal', base: null, name: '', fmt: null,
});

/** Marcar un campo en la lista: como Excel, los números van a Valores y el texto y las fechas, a Filas. */
export function addField(p: Pivot, field: string): Pivot {
  if (kindOf(p, field) === 'n') {
    if (p.values.length >= MAX_AREA) return p;
    return normalized({ ...p, values: [...p.values, valueFor(p, field)] });
  }
  if (areaOf(p, field) || p.rows.length >= MAX_AREA) return p;
  return normalized({ ...p, rows: [...p.rows, field] });
}
/** Desmarcar un campo: sale de todas las áreas. */
export function removeField(p: Pivot, field: string): Pivot {
  const out = (xs: string[]) => xs.filter((x) => !same(x, field));
  return normalized({ ...p, rows: out(p.rows), cols: out(p.cols), filters: out(p.filters), values: p.values.filter((v) => !same(v.field, field)) });
}

/** Arrastrar un campo de la lista a un área: en Valores se suma otro resumen (aunque ya esté); en filas, columnas o
 * filtros, el campo sale de la que tenía. */
export function addTo(p: Pivot, field: string, area: Area, index?: number): Pivot {
  if (area === 'values') {
    if (p.values.length >= MAX_AREA) return p;
    const values = [...p.values];
    values.splice(Math.min(index ?? values.length, values.length), 0, valueFor(p, field));
    return normalized({ ...p, values });
  }
  const out = (xs: string[]) => xs.filter((x) => !same(x, field));
  const next: Pivot = { ...p, rows: out(p.rows), cols: out(p.cols), filters: out(p.filters) };
  if (next[area].length >= MAX_AREA) return p;
  next[area].splice(Math.min(index ?? next[area].length, next[area].length), 0, field);
  return normalized(next);
}

/** Un elemento de un área de la lista de campos (su posición). */
export type Slot = { area: Area; index: number };
/** El nombre del campo de un lugar (en Valores, el campo que resume). */
export function slotField(p: Pivot, s: Slot): string | undefined {
  return s.area === 'values' ? p.values[s.index]?.field : p[s.area][s.index];
}
/** Mover un campo a otra área (o a otro lugar de la misma), como arrastrarlo en la lista de campos de Excel. «Σ Valores»
 * solo va en filas o columnas. Un campo de filas, columnas o filtros que pasa a Valores deja su área (y al revés). */
export function moveField(p: Pivot, from: Slot, to: Area, index?: number): Pivot {
  const field = slotField(p, from);
  if (field === undefined) return p;
  if (field === VALUES && (to === 'values' || to === 'filters')) return p;
  const next: Pivot = { ...p, rows: [...p.rows], cols: [...p.cols], filters: [...p.filters], values: [...p.values] };
  let removed: ValueField | undefined;
  if (from.area === 'values') removed = next.values.splice(from.index, 1)[0];
  else next[from.area].splice(from.index, 1);
  if (to === 'values') {
    const at = Math.min(index ?? next.values.length, next.values.length);
    if (next.values.length >= MAX_AREA) return p;
    next.values.splice(at, 0, removed ?? valueFor(p, field));
    return normalized(next);
  }
  // Un campo de filas, columnas o filtros solo puede estar en una de ellas.
  for (const a of ['rows', 'cols', 'filters'] as const) next[a] = next[a].filter((x) => !same(x, field));
  const list = next[to];
  if (list.length >= MAX_AREA) return p;
  list.splice(Math.min(index ?? list.length, list.length), 0, field);
  return normalized(next);
}
/** Quitar un elemento de un área (en Valores, solo ese resumen; «Σ Valores» no se quita: sigue a los valores). */
export function removeSlot(p: Pivot, slot: Slot): Pivot {
  if (slot.area === 'values') return normalized({ ...p, values: p.values.filter((_, i) => i !== slot.index) });
  const field = p[slot.area][slot.index];
  if (field === undefined || field === VALUES) return p;
  return normalized({ ...p, [slot.area]: p[slot.area].filter((_, i) => i !== slot.index) });
}
/** Subir o bajar un campo dentro de su área. */
export function shiftField(p: Pivot, from: Slot, delta: -1 | 1): Pivot {
  const len = from.area === 'values' ? p.values.length : p[from.area].length;
  const to = from.index + delta;
  if (to < 0 || to >= len) return p;
  return moveField(p, from, from.area, to);
}
export function setOptions(p: Pivot, level: string, patch: Partial<FieldOptions>): Pivot {
  return { ...p, fields: { ...p.fields, [level]: { ...optionsOf(p, level), ...patch } } };
}
export function setValue(p: Pivot, index: number, patch: Partial<ValueField>): Pivot {
  return { ...p, values: p.values.map((v, i) => (i === index ? { ...v, ...patch } : v)) };
}
/** Contraer o expandir un elemento (el botón «−» o «+» de su etiqueta). */
export function toggleItem(p: Pivot, level: string, key: string, collapse: boolean): Pivot {
  const now = optionsOf(p, level).collapsed.filter((k) => k !== key);
  return setOptions(p, level, { collapsed: collapse ? [...now, key] : now });
}
/** Los niveles de un campo: el propio campo o, con fechas agrupadas, uno por parte («Fecha|years»… y el último, «Fecha»). */
export function levelsOf(p: Pivot, field: string): string[] {
  const g = optionsOf(p, field).group;
  if (!g || g.kind !== 'date' || g.by.length < 2) return [field];
  return g.by.map((part, i) => (i === g.by.length - 1 ? field : `${field}|${part}`));
}
/** El campo de un nivel («Fecha|years» → «Fecha»). */
export const fieldOfLevel = (level: string) => level.split('|')[0] ?? level;

/** El nombre de un campo de valores («Suma de Ventas» si no tiene uno propio). */
export const valueCaption = (v: ValueField, prefix: Record<PivotFn, string>) => v.name || `${prefix[v.fn]} ${v.field}`;

/** El cambio que guarda la tabla dinámica (el servidor la vuelve a calcular). `sheet` «new»: la hoja que agrega un
 * `sheet_add` antes en el mismo cambio. Lo calculado no se manda: lo escribe el servidor. */
export function putOp(sheet: string, p: Pivot, overwrite = false): Op {
  const spec: Partial<Pivot> = { ...p };
  delete spec.range;
  delete spec.heads;
  delete spec.kinds;
  delete spec.marks;
  delete spec.chart;
  return { type: 'pivot_put', sheet, pivot: spec, overwrite };
}

/** Lo que va en una celda de la tabla dinámica: el botón de filtro de un campo (en el área de filtros o en un
 * encabezado: `level` es el nivel, «rows» o «cols»), el «+»/«−» de un elemento, o el aviso de una tabla sin campos. */
export type Mark =
  | { kind: 'filter' | 'head'; level: string }
  | { kind: 'item'; axis: 'r' | 'c'; level: string; key: string; collapsed: boolean }
  | { kind: 'placeholder' };
export type PlacedMark = { pivot: Pivot; r: number; c: number; mark: Mark };

function parseMark(m: unknown[]): Mark | null {
  const kind = m[2];
  if ((kind === 'f' || kind === 'h') && typeof m[3] === 'string') return { kind: kind === 'f' ? 'filter' : 'head', level: m[3] };
  if ((kind === 'r' || kind === 'c') && typeof m[3] === 'string' && typeof m[4] === 'string') {
    return { kind: 'item', axis: kind, level: m[3], key: m[4], collapsed: !!m[5] };
  }
  if (kind === 'p') return { kind: 'placeholder' };
  return null;
}
/** Los botones de las tablas dinámicas de la hoja, por celda («fila:columna»). */
export function marksOf(sheet: SheetMeta | undefined): Map<string, PlacedMark> {
  const out = new Map<string, PlacedMark>();
  for (const p of pivotsOf(sheet)) {
    for (const m of p.marks ?? []) {
      if (!Array.isArray(m) || typeof m[0] !== 'number' || typeof m[1] !== 'number') continue;
      const mark = parseMark(m);
      if (!mark) continue;
      const r = p.r + m[0];
      const c = p.c + m[1];
      out.set(`${r}:${c}`, { pivot: p, r, c, mark });
    }
  }
  return out;
}
/** Los niveles que filtra el botón de un encabezado: en el diseño compacto, «Etiquetas de fila» abre los de todos los
 * campos de filas (y «Etiquetas de columna», los de columnas), como Excel con su «Seleccionar campo». */
export function headLevels(p: Pivot, level: string): string[] {
  if (level !== 'rows' && level !== 'cols') return [level];
  return p[level].filter((f) => f !== VALUES).flatMap((f) => levelsOf(p, f));
}
/** Si un nivel tiene elementos ocultos (el botón se ve como embudo). */
export const isFiltered = (p: Pivot, levels: string[]) => levels.some((l) => optionsOf(p, l).hidden.length > 0);
