import { absRange, parseRange } from './a1';
import { quoteSheet } from './names';
import type { Op, Rect, SheetMeta } from './types';

/**
 * Filtro automático (Datos → Filtrar), como Excel: uno por hoja y, aparte, el de cada tabla con botones de filtro, con
 * la fila de títulos (con su botón) y un criterio por columna. El servidor decide qué filas se ocultan
 * (backend/app/sheets/filtering.py); aquí están los tipos, las operaciones y las ayudas de la ventana del filtro.
 */

export type RuleOp = 'eq' | 'ne' | 'gt' | 'ge' | 'lt' | 'le' | 'begins' | 'not_begins' | 'ends' | 'not_ends' | 'contains' | 'not_contains';
export type RelPeriod =
  | 'today' | 'yesterday' | 'tomorrow' | 'this_week' | 'last_week' | 'next_week' | 'this_month' | 'last_month' | 'next_month'
  | 'this_quarter' | 'last_quarter' | 'next_quarter' | 'this_year' | 'last_year' | 'next_year' | 'year_to_date';
export type Period = RelPeriod | `m${number}` | `q${number}`;
export type FilterRule = { op: RuleOp; value: string };

export type FilterCriteria =
  | { kind: 'values'; items: string[]; blanks: boolean }
  | { kind: 'custom'; rules: FilterRule[]; any: boolean }
  | { kind: 'top'; n: number; percent: boolean; bottom: boolean }
  | { kind: 'average'; below: boolean }
  | { kind: 'color'; by: 'fill' | 'font'; color: string | null }
  | { kind: 'dynamic'; period: Period };

/** Lo que recuerda un filtro avanzado (Datos → Avanzadas) para «Volver a aplicar»: su rango de criterios (en
 * `criteria_sheet`, o en la hoja del filtro), si deja solo registros únicos y si sus criterios se perdieron. */
export type AdvancedSpec = { criteria: [number, number, number, number] | null; criteria_sheet: string | null; unique: boolean; lost: boolean };

/** El filtro de una hoja: rango (su primera fila son los títulos), criterios por columna y filas que oculta. Con
 * `advanced` es un filtro avanzado: sin botones (sus criterios están en celdas de la hoja). */
export type AutoFilter = {
  range: [number, number, number, number]; columns: Record<string, FilterCriteria>; hidden: [number, number][]; advanced?: AdvancedSpec | null;
};
/** El filtro de una tabla (su rango es el de la tabla): criterios por columna (absoluta) y filas de datos que oculta. */
export type TableFilterState = { columns: Record<string, FilterCriteria>; hidden: [number, number][] };

export type FilterItem = { text: string; count: number };
export type ValueKind = 'text' | 'number' | 'date';
/** La lista del botón de una columna (GET …/filter/values). */
export type FilterValues = {
  revision: number; items: FilterItem[]; blanks: number; kind: ValueKind; colors: { fill: string[]; font: string[] }; truncated: boolean; rows: number;
};

export const MAX_RULE_CHARS = 255;
export const MAX_TOP = 500;
export const REL_PERIODS: RelPeriod[] = [
  'tomorrow', 'today', 'yesterday', 'next_week', 'this_week', 'last_week', 'next_month', 'this_month', 'last_month',
  'next_quarter', 'this_quarter', 'last_quarter', 'next_year', 'this_year', 'last_year', 'year_to_date',
];
export const TEXT_OPS: RuleOp[] = ['eq', 'ne', 'begins', 'not_begins', 'ends', 'not_ends', 'contains', 'not_contains'];
export const NUMBER_OPS: RuleOp[] = ['eq', 'ne', 'gt', 'ge', 'lt', 'le'];
export const DATE_OPS: RuleOp[] = ['eq', 'ne', 'lt', 'le', 'gt', 'ge'];

export function filterOf(sheet: SheetMeta | undefined): AutoFilter | null {
  const f = sheet?.auto_filter;
  return f && Array.isArray(f.range) ? (f as AutoFilter) : null;
}

export const filterRect = (f: AutoFilter): Rect => ({ r0: f.range[0], c0: f.range[1], r1: f.range[2], c1: f.range[3] });

/** ¿El filtro tiene algún criterio? (si no, solo están los botones y no oculta nada). Un filtro avanzado siempre filtra. */
export const isFiltering = (f: AutoFilter | null): boolean => !!f && (Object.keys(f.columns).length > 0 || !!f.advanced);

/** ¿Es un filtro avanzado (sin botones)? */
export const isAdvanced = (f: AutoFilter | null | undefined): boolean => !!f?.advanced;

/** Tramos ordenados y unidos (los contiguos o encimados se juntan). */
export function mergeSpans(...lists: [number, number][][]): [number, number][] {
  const all = lists.flat().map(([a, b]) => [Math.min(a, b), Math.max(a, b)] as [number, number]).sort((x, y) => x[0] - y[0]);
  const out: [number, number][] = [];
  for (const [a, b] of all) {
    const last = out[out.length - 1];
    if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
}

/** Filas que ocultan los filtros: el de la hoja y el de cada tabla (ordenadas y unidas), como `filtered_spans` del
 * servidor. Es lo que saltan la suma de la barra de estado, dar formato y eliminar solo lo visible. */
export function filteredRowsOf(sheet: SheetMeta | undefined): [number, number][] {
  const lists: [number, number][][] = [];
  const f = filterOf(sheet);
  if (f?.hidden.length) lists.push(f.hidden);
  for (const t of sheet?.tables ?? []) if (t.autofilter?.hidden.length) lists.push(t.autofilter.hidden);
  return lists.length > 1 ? mergeSpans(...lists) : lists[0] ?? [];
}

/** Filas que no se ven: las ocultas a mano y las que ocultan los filtros. */
export function hiddenRowsOf(sheet: SheetMeta): [number, number][] {
  const filtered = filteredRowsOf(sheet);
  return filtered.length ? mergeSpans(sheet.hidden_rows, filtered) : sheet.hidden_rows;
}

/** ¿`i` está en alguno de los tramos? (ordenados y sin encimarse: búsqueda binaria). */
export function inSpans(spans: [number, number][], i: number): boolean {
  let lo = 0;
  let hi = spans.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const [a, b] = spans[mid]!;
    if (i < a) hi = mid - 1;
    else if (i > b) lo = mid + 1;
    else return true;
  }
  return false;
}

/** ¿La fila está oculta por un filtro? (`spans`: los de `filteredRowsOf`, en orden). */
export const filteredOut = (spans: [number, number][], r: number): boolean => inSpans(spans, r);

/** Registros (filas de datos) que se ven y que hay: «X de Y registros encontrados». */
export function filterCounts(f: AutoFilter): { shown: number; total: number } {
  const total = f.range[2] - f.range[0];
  const hidden = f.hidden.reduce((n, [a, b]) => n + b - a + 1, 0);
  return { shown: total - hidden, total };
}

/** Los tramos de filas de `r0`..`r1` que los filtros dejan ver (para eliminar solo filas visibles, como Excel).
 * `spans`: las filas filtradas, ordenadas y sin encimarse (`filteredRowsOf`). */
export function visibleBands(r0: number, r1: number, spans: [number, number][]): [number, number][] {
  if (!spans.length) return [[r0, r1]];
  const out: [number, number][] = [];
  let start = r0;
  for (const [a, b] of spans) {
    if (b < start) continue;
    if (a > r1) break;
    if (a > start) out.push([start, a - 1]);
    start = b + 1;
  }
  if (start <= r1) out.push([start, r1]);
  return out;
}

/** ¿El rectángulo toca filas que oculta un filtro? */
export const touchesFiltered = (rect: Rect, spans: [number, number][]): boolean => spans.some(([a, b]) => a <= rect.r1 && b >= rect.r0);

// ---- operaciones

export const filterToggleOp = (sheet: string, rect: Rect | null): Op => ({ type: 'filter', sheet, range: rect ? [rect.r0, rect.c0, rect.r1, rect.c1] : null });
/** El criterio de una columna (`table`: el identificador de la tabla; sin él, el filtro de la hoja). */
export const filterColumnOp = (sheet: string, col: number, criteria: FilterCriteria | null, table?: string): Op =>
  ({ type: 'filter_column', sheet, col, criteria, ...(table ? { table } : null) });
/** Volver a aplicar (o, con `clear`, borrar todos los criterios) del filtro de la hoja o de una tabla. */
export const filterApplyOp = (sheet: string, clear = false, table?: string): Op => ({ type: 'filter_apply', sheet, clear, ...(table ? { table } : null) });

// ---- la ventana del filtro

const fold = (s: string) => s.toLocaleLowerCase();

/** Lo que aparece marcado en «Por valores» al abrir: lo que pide el criterio de valores, o todo. */
export function checkedFrom(criteria: FilterCriteria | undefined, items: FilterItem[]): { checked: Set<string>; blanks: boolean } {
  if (criteria?.kind !== 'values') return { checked: new Set(items.map((x) => x.text)), blanks: true };
  const wanted = new Set(criteria.items.map(fold));
  return { checked: new Set(items.filter((x) => wanted.has(fold(x.text))).map((x) => x.text)), blanks: criteria.blanks };
}

/** El criterio de «Por valores»: null (sin filtro) si está todo marcado. */
export function valuesCriteria(items: FilterItem[], checked: ReadonlySet<string>, blanks: boolean, hasBlanks: boolean): FilterCriteria | null {
  const all = items.every((x) => checked.has(x.text)) && (blanks || !hasBlanks);
  if (all) return null;
  return { kind: 'values', items: items.filter((x) => checked.has(x.text)).map((x) => x.text), blanks };
}

/** Elección de «Por condición»: una regla, «entre», los 10 mejores, el promedio o un periodo de fechas. */
export type ConditionChoice = '' | RuleOp | 'between' | 'top' | 'above' | 'below' | Period;
export type ConditionForm = {
  choice: ConditionChoice; value: string; value2: string;
  /** Segunda regla (opcional) unida con «Y» (`any` false) u «O». */
  second: '' | RuleOp; secondValue: string; any: boolean;
  top: { n: string; percent: boolean; bottom: boolean };
};

export const emptyCondition = (): ConditionForm => ({ choice: '', value: '', value2: '', second: '', secondValue: '', any: false, top: { n: '10', percent: false, bottom: false } });

const RULE_OPS = new Set<string>(['eq', 'ne', 'gt', 'ge', 'lt', 'le', 'begins', 'not_begins', 'ends', 'not_ends', 'contains', 'not_contains']);
export const isRuleOp = (c: string): c is RuleOp => RULE_OPS.has(c);
export const isPeriod = (c: string): c is Period => (REL_PERIODS as string[]).includes(c) || /^m(?:[1-9]|1[0-2])$/.test(c) || /^q[1-4]$/.test(c);

/** El formulario de «Por condición» a partir del criterio guardado (para volver a abrirlo como estaba). */
export function conditionFrom(criteria: FilterCriteria | undefined, kind: ValueKind): ConditionForm {
  const form = emptyCondition();
  if (!criteria) return form;
  if (criteria.kind === 'top') return { ...form, choice: 'top', top: { n: String(criteria.n), percent: criteria.percent, bottom: criteria.bottom } };
  if (criteria.kind === 'average') return { ...form, choice: criteria.below ? 'below' : 'above' };
  if (criteria.kind === 'dynamic') return { ...form, choice: criteria.period };
  if (criteria.kind !== 'custom') return form;
  const [a, b] = criteria.rules;
  if (!a) return form;
  if (b && kind !== 'text' && !criteria.any && a.op === 'ge' && b.op === 'le') return { ...form, choice: 'between', value: a.value, value2: b.value };
  return { ...form, choice: a.op, value: a.value, second: b?.op ?? '', secondValue: b?.value ?? '', any: criteria.any };
}

export type ConditionError = 'value' | 'top' | null;

/** El criterio de «Por condición» (null = ninguna condición) o qué falta. */
export function conditionCriteria(form: ConditionForm): { criteria: FilterCriteria | null; error: ConditionError } {
  const c = form.choice;
  if (c === '') return { criteria: null, error: null };
  if (c === 'above' || c === 'below') return { criteria: { kind: 'average', below: c === 'below' }, error: null };
  if (c === 'top') {
    const n = Number(form.top.n);
    const max = form.top.percent ? 100 : MAX_TOP;
    if (!Number.isInteger(n) || n < 1 || n > max) return { criteria: null, error: 'top' };
    return { criteria: { kind: 'top', n, percent: form.top.percent, bottom: form.top.bottom }, error: null };
  }
  if (c === 'between') {
    if (!form.value.trim() || !form.value2.trim()) return { criteria: null, error: 'value' };
    return { criteria: { kind: 'custom', rules: [{ op: 'ge', value: form.value.trim() }, { op: 'le', value: form.value2.trim() }], any: false }, error: null };
  }
  if (isPeriod(c)) return { criteria: { kind: 'dynamic', period: c }, error: null };
  // «Es igual a» o «No es igual a» vacío eligen las vacías (o las que tienen algo); las demás necesitan un valor.
  const needs = (op: RuleOp, v: string) => op !== 'eq' && op !== 'ne' && !v.trim();
  if (needs(c, form.value)) return { criteria: null, error: 'value' };
  const rules: FilterRule[] = [{ op: c, value: form.value.slice(0, MAX_RULE_CHARS) }];
  if (form.second) {
    if (needs(form.second, form.secondValue)) return { criteria: null, error: 'value' };
    rules.push({ op: form.second, value: form.secondValue.slice(0, MAX_RULE_CHARS) });
  }
  return { criteria: { kind: 'custom', rules, any: rules.length > 1 && form.any }, error: null };
}

/** Las condiciones que se ofrecen según lo que más hay en la columna (como los «Filtros de texto, de número o de
 * fecha» de Excel). */
export function conditionChoices(kind: ValueKind): ConditionChoice[] {
  if (kind === 'number') return [...NUMBER_OPS, 'between', 'top', 'above', 'below'];
  if (kind === 'date') return [...DATE_OPS, 'between', ...REL_PERIODS, 'q1', 'q2', 'q3', 'q4', ...Array.from({ length: 12 }, (_, i) => `m${i + 1}` as Period)];
  return TEXT_OPS;
}

/** Fecha del libro (dd/mm/aaaa o mm/dd/aaaa) ↔ valor de un campo de fecha (aaaa-mm-dd). */
export function toDateInput(text: string, dmy: boolean): string {
  const iso = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(text.trim()); // así llegan las fechas de un filtro importado
  if (iso) return `${iso[1]}-${iso[2]!.padStart(2, '0')}-${iso[3]!.padStart(2, '0')}`;
  const m = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/.exec(text.trim());
  if (!m) return '';
  const [d, mo] = dmy ? [m[1]!, m[2]!] : [m[2]!, m[1]!];
  return `${m[3]}-${mo.padStart(2, '0')}-${d.padStart(2, '0')}`;
}
export function fromDateInput(value: string, dmy: boolean): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!m) return '';
  return dmy ? `${m[3]}/${m[2]}/${m[1]}` : `${m[2]}/${m[3]}/${m[1]}`;
}

// --------------------------------------------------------------------------- filtro avanzado (Datos → Avanzadas)

/** Un rango de una hoja del libro. */
export type SheetRange = { sheet: string; rect: Rect };
type SheetInfo = Pick<SheetMeta, 'id' | 'name' | 'row_count' | 'col_count'>;

/** Lo que se escribe en los cuadros del filtro avanzado: «$A$1:$C$3», «A1:C3», «A1» o con la hoja («'Hoja 2'!A1:C3»;
 * puede empezar con «=»). null si no es un rango o la hoja no existe. */
export function parseSheetRange(text: string, sheets: readonly SheetInfo[], current: string): SheetRange | null {
  let ref = text.trim().replace(/^=/, '').trim();
  if (!ref) return null;
  let sheet = sheets.find((x) => x.id === current);
  const bang = ref.lastIndexOf('!');
  if (bang >= 0) {
    const name = ref.slice(0, bang).trim().replace(/^'(.*)'$/s, (_, inner: string) => inner.replace(/''/g, "'"));
    sheet = sheets.find((x) => x.name.toLowerCase() === name.toLowerCase());
    ref = ref.slice(bang + 1);
  }
  if (!sheet) return null;
  const rect = parseRange(ref.split('$').join(''), sheet.row_count, sheet.col_count);
  return rect ? { sheet: sheet.id, rect } : null;
}

/** Un rango como lo escribe Excel en sus cuadros: «$A$1:$C$3» (con la hoja si no es la actual). */
export function sheetRangeText(ref: SheetRange, sheets: readonly SheetInfo[], current: string): string {
  const name = ref.sheet === current ? null : sheets.find((x) => x.id === ref.sheet)?.name;
  return `${name ? `${quoteSheet(name)}!` : ''}${absRange(ref.rect)}`;
}

export type AdvancedAction = 'filter' | 'copy';
export type AdvancedRequest = {
  sheet: string; action: AdvancedAction; list: SheetRange; criteria: SheetRange | null; copyTo: Rect | null; unique: boolean; overwrite?: boolean;
};

const box = (r: Rect): [number, number, number, number] => [r.r0, r.c0, r.r1, r.c1];

/** La operación de Datos → Avanzadas. Al copiar, el destino es de la hoja activa (como Excel) y la lista puede ser de
 * otra hoja; al filtrar en el lugar, la lista es de la hoja activa. */
export function advancedFilterOp(q: AdvancedRequest): Op {
  return {
    type: 'advanced_filter', sheet: q.sheet, action: q.action, range: box(q.list.rect),
    criteria: q.criteria ? box(q.criteria.rect) : null,
    ...(q.criteria && q.criteria.sheet !== q.sheet ? { criteria_sheet: q.criteria.sheet } : null),
    ...(q.action === 'copy' && q.copyTo ? { copy_to: box(q.copyTo), ...(q.list.sheet !== q.sheet ? { list_sheet: q.list.sheet } : null) } : null),
    unique: q.unique, ...(q.overwrite ? { overwrite: true } : null),
  };
}

export type AdvancedError = 'list' | 'criteria' | 'copyTo' | 'listSheet' | 'copySheet' | null;

/** Revisa lo escrito en el cuadro antes de mandarlo (lo demás lo revisa el servidor). */
export function checkAdvanced(q: { action: AdvancedAction; list: SheetRange | null; criteriaText: string; criteria: SheetRange | null; copyTo: SheetRange | null }, current: string): AdvancedError {
  if (!q.list) return 'list';
  if (q.criteriaText.trim() && !q.criteria) return 'criteria';
  if (q.action === 'filter') return q.list.sheet === current ? null : 'listSheet';
  if (!q.copyTo) return 'copyTo';
  return q.copyTo.sheet === current ? null : 'copySheet';
}
