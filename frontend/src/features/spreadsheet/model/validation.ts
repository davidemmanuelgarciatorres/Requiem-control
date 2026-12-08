import type { Rect, SheetMeta } from './types';

type Pos = { r: number; c: number };

/**
 * Validación de datos (Datos → Validación de datos), como Excel. Las reglas viven en el servidor (que es quien revisa
 * lo que se escribe); aquí solo se leen las de la hoja para saber qué celda tiene lista desplegable o mensaje de entrada
 * y qué preguntar al abrir el cuadro de diálogo. Ver backend/app/sheets/validation.py.
 */

export type ValidationKind = 'any' | 'whole' | 'decimal' | 'list' | 'date' | 'time' | 'length' | 'custom';
export type ValidationOp = 'between' | 'not_between' | 'eq' | 'ne' | 'gt' | 'lt' | 'ge' | 'le';
export type ErrorStyle = 'stop' | 'warning' | 'information';

/** Lo que se elige en el cuadro de diálogo (Configuración, Mensaje de entrada y Mensaje de error). */
export type RuleSpec = {
  kind: ValidationKind;
  op: ValidationOp;
  /** Mínimo, valor, origen de la lista o fórmula; con «=», una fórmula escrita desde la celda activa. */
  f1: string | null;
  /** Máximo (solo «entre» y «no está entre»). */
  f2: string | null;
  /** «Omitir blancos». */
  allow_blank: boolean;
  /** «Celda con lista desplegable» (solo listas). */
  dropdown: boolean;
  show_input: boolean;
  input_title: string | null;
  input_message: string | null;
  /** Sin el mensaje de error se acepta cualquier valor (como en Excel). */
  show_error: boolean;
  error_style: ErrorStyle;
  error_title: string | null;
  error_message: string | null;
};

/** Una regla de la hoja con las celdas donde vale ([fila, columna, fila final, columna final]). */
export type ValidationRule = RuleSpec & { ranges: [number, number, number, number][] };

/** Elemento de la lista desplegable: lo que se ve y lo que se escribe en la celda al elegirlo. */
export type ListChoice = { text: string; input: string };

export const KINDS: readonly ValidationKind[] = ['any', 'whole', 'decimal', 'list', 'date', 'time', 'length', 'custom'];
export const OPS: readonly ValidationOp[] = ['between', 'not_between', 'eq', 'ne', 'gt', 'lt', 'ge', 'le'];
export const STYLES: readonly ErrorStyle[] = ['stop', 'warning', 'information'];
/** Los mismos máximos que Excel (y que el servidor). */
export const LIMITS = { title: 32, input: 255, error: 225, list: 255, formula: 8192 } as const;

export const BLANK_RULE: RuleSpec = {
  kind: 'any', op: 'between', f1: null, f2: null, allow_blank: true, dropdown: true, show_input: true, input_title: null,
  input_message: null, show_error: true, error_style: 'stop', error_title: null, error_message: null,
};

/** Tipos que comparan con un mínimo y un máximo (el resto: lista, personalizada o cualquier valor). */
export const BOUNDED: ReadonlySet<ValidationKind> = new Set(['whole', 'decimal', 'date', 'time', 'length']);
export const twoBounds = (op: ValidationOp) => op === 'between' || op === 'not_between';

/** Los campos de valor que pide el tipo elegido: mínimo y máximo, uno solo o ninguno. */
export function fieldsFor(kind: ValidationKind, op: ValidationOp): ('f1' | 'f2')[] {
  if (kind === 'any') return [];
  return BOUNDED.has(kind) && twoBounds(op) ? ['f1', 'f2'] : ['f1'];
}

export const rulesOf = (sheet: SheetMeta | undefined): ValidationRule[] => sheet?.validations ?? [];
export const ruleRects = (rule: ValidationRule): Rect[] => rule.ranges.map(([r0, c0, r1, c1]) => ({ r0, c0, r1, c1 }));

const overlaps = (a: Rect, b: Rect) => a.r0 <= b.r1 && b.r0 <= a.r1 && a.c0 <= b.c1 && b.c0 <= a.c1;

/** La regla de una celda (una celda tiene a lo sumo una). */
export function ruleAt(rules: readonly ValidationRule[], r: number, c: number): ValidationRule | undefined {
  return rules.find((x) => x.ranges.some(([r0, c0, r1, c1]) => r >= r0 && r <= r1 && c >= c0 && c <= c1));
}

/** Las reglas que tocan un rango. */
export const rulesIn = (rules: readonly ValidationRule[], rect: Rect) => rules.filter((x) => ruleRects(x).some((y) => overlaps(y, rect)));

/** Lo que queda de `a` sin el hueco (hasta cuatro rectángulos: arriba, abajo, izquierda y derecha). */
function subtract(a: Rect, hole: Rect): Rect[] {
  if (!overlaps(a, hole)) return [a];
  const out: Rect[] = [];
  if (hole.r0 > a.r0) out.push({ ...a, r1: hole.r0 - 1 });
  if (hole.r1 < a.r1) out.push({ ...a, r0: hole.r1 + 1 });
  const r0 = Math.max(a.r0, hole.r0);
  const r1 = Math.min(a.r1, hole.r1);
  if (hole.c0 > a.c0) out.push({ r0, r1, c0: a.c0, c1: hole.c0 - 1 });
  if (hole.c1 < a.c1) out.push({ r0, r1, c0: hole.c1 + 1, c1: a.c1 });
  return out;
}

/** Si todas las celdas del rango tienen esa regla (al abrir el diálogo: si no, se pregunta si ampliarla). */
export function covers(rule: ValidationRule, rect: Rect): boolean {
  let left: Rect[] = [rect];
  for (const hole of ruleRects(rule)) {
    left = left.flatMap((x) => subtract(x, hole));
    if (!left.length) return true;
    if (left.length > 10_000) return false; // demasiado fragmentado para contarlo aquí: se trata como «no cubre»
  }
  return left.length === 0;
}

/** La primera celda (por filas) del rango que tiene la regla. */
export function firstCellIn(rule: ValidationRule, rect: Rect): Pos | null {
  let best: Pos | null = null;
  for (const x of ruleRects(rule)) {
    if (!overlaps(x, rect)) continue;
    const p = { r: Math.max(x.r0, rect.r0), c: Math.max(x.c0, rect.c0) };
    if (!best || p.r < best.r || (p.r === best.r && p.c < best.c)) best = p;
  }
  return best;
}

/** Solo lo que se elige en el diálogo (sin los rangos). */
export function specOf(rule: RuleSpec): RuleSpec {
  const out = { ...BLANK_RULE };
  for (const k of Object.keys(BLANK_RULE) as (keyof RuleSpec)[]) (out as Record<string, unknown>)[k] = rule[k];
  return out;
}

const text = (v: string | null) => (v && v.trim() ? v.trim() : null);

/** Como lo manda «Aceptar»: textos sin espacios a los lados (vacíos = sin texto) y solo los valores que pide el tipo. */
export function cleanSpec(spec: RuleSpec): RuleSpec {
  const fields = fieldsFor(spec.kind, spec.op);
  return {
    ...spec,
    f1: fields.includes('f1') ? text(spec.f1) : null,
    f2: fields.includes('f2') ? text(spec.f2) : null,
    input_title: text(spec.input_title),
    input_message: text(spec.input_message),
    error_title: text(spec.error_title),
    error_message: text(spec.error_message),
  };
}

/** «Cualquier valor» sin mensajes: es quitar la validación (lo que hace «Borrar todos» y «Aceptar» en Excel). */
export function isBlank(spec: RuleSpec): boolean {
  const s = cleanSpec(spec);
  return s.kind === 'any' && !s.input_title && !s.input_message && !s.error_title && !s.error_message;
}

/** El mensaje que se muestra al seleccionar una celda con la regla (si tiene). */
export function inputTip(rule: RuleSpec | undefined): { title: string | null; text: string | null } | null {
  if (!rule?.show_input) return null;
  const title = text(rule.input_title);
  const message = text(rule.input_message);
  return title || message ? { title, text: message } : null;
}

/** Si la celda muestra la flecha de su lista desplegable. */
export const hasList = (rule: RuleSpec | undefined) => !!rule && rule.kind === 'list' && rule.dropdown;

/** Separador de una lista escrita a mano: el de los argumentos del libro («,» o, con coma decimal, «;»). */
export const listSeparator = (decimal: '.' | ',') => (decimal === ',' ? ';' : ',');
