import { colLetters, parseRange } from './a1';
import { contrast } from './color';
import { filterOf, mergeSpans, type AutoFilter, type TableFilterState } from './filter';
import { TABLE_STYLE_DATA } from './tableStyleData';
import type { BorderSide, CellStyle, Rect, SheetMeta } from './types';

/**
 * Tablas (Insertar → Tabla, Inicio → Dar formato como tabla), como las de Excel. El servidor guarda cada tabla (su
 * rango, nombre, columnas, fila de totales, estilo y opciones; ver backend/app/sheets/tables.py); aquí se calcula cómo
 * se ve cada celda con el estilo de su tabla. El formato propio de la celda va encima del estilo y el formato
 * condicional encima de los dos, como en Excel.
 */

/** Lo que muestra una columna en la fila de totales (SUBTOTALES con su número; «custom», una fórmula propia). */
export type TotalFn = 'sum' | 'average' | 'count' | 'countNums' | 'max' | 'min' | 'stdDev' | 'var' | 'custom';
export type TableColumn = { name: string; total: TotalFn | null; label: string | null; formula: string | null };
export type Table = {
  id: string;
  name: string;
  /** Toda la tabla (encabezados, datos y totales): [fila, columna, fila final, columna final]. */
  range: [number, number, number, number];
  header: boolean;
  totals: boolean;
  /** Uno de los 60 estilos de Excel; null = «Ninguno». */
  style: string | null;
  banded_rows: boolean;
  banded_cols: boolean;
  first_col: boolean;
  last_col: boolean;
  filter_button: boolean;
  columns: TableColumn[];
  /** Su propio filtro (criterios y filas que oculta); solo filtra con encabezados y botón de filtro. */
  autofilter?: TableFilterState;
};

/** Partes de un estilo, en el orden en que se aplican (cada una cambia lo que puso la anterior). */
export const TABLE_PARTS = ['whole', 'colStripe1', 'colStripe2', 'rowStripe1', 'rowStripe2', 'lastCol', 'firstCol', 'header', 'totals'] as const;
export type TablePart = (typeof TABLE_PARTS)[number];
/** Formato de una parte: negrita, color de letra y de relleno (código de tema) y bordes («grosor código»). `bh` y `bv`
 * son las líneas de adentro de la parte (entre sus filas y entre sus columnas). */
export type TablePartLook = { b?: 1; fc?: string; bg?: string; bt?: string; bb?: string; bl?: string; br?: string; bh?: string; bv?: string };
export type TableStyleDef = Partial<Record<TablePart, TablePartLook>>;

export const DEFAULT_TABLE_STYLE = 'TableStyleMedium2';
export type TableFamily = 'light' | 'medium' | 'dark';
const family = (name: 'Light' | 'Medium' | 'Dark', n: number) => Array.from({ length: n }, (_, i) => `TableStyle${name}${i + 1}`);
/** La galería de estilos, como en Excel: claros, medios y oscuros. */
export const TABLE_STYLE_GROUPS: { family: TableFamily; names: string[] }[] = [
  { family: 'light', names: family('Light', 21) },
  { family: 'medium', names: family('Medium', 28) },
  { family: 'dark', names: family('Dark', 11) },
];

/** «TableStyleMedium2» → ['medium', 2] (para su nombre en pantalla: «Estilo de tabla medio 2»). */
export function styleParts(name: string): [TableFamily, number] | null {
  const m = /^TableStyle(Light|Medium|Dark)(\d+)$/.exec(name);
  return m ? [m[1]!.toLowerCase() as TableFamily, Number(m[2])] : null;
}

export const tablesOf = (sheet: SheetMeta | undefined): Table[] => sheet?.tables ?? [];

/** La tabla que tiene la celda (o undefined). */
export function tableAt(tables: readonly Table[], r: number, c: number): Table | undefined {
  return tables.find((t) => r >= t.range[0] && r <= t.range[2] && c >= t.range[1] && c <= t.range[3]);
}

export const tableRect = (t: Table): Rect => ({ r0: t.range[0], c0: t.range[1], r1: t.range[2], c1: t.range[3] });

/** Las filas de datos (sin encabezados ni totales). */
export function dataRect(t: Table): Rect {
  return { r0: t.range[0] + (t.header ? 1 : 0), c0: t.range[1], r1: t.range[2] - (t.totals ? 1 : 0), c1: t.range[3] };
}

/** ¿La tabla muestra los botones de filtro? (como Excel, solo con la fila de encabezado). */
export const hasFilterButtons = (t: Table): boolean => t.header && t.filter_button;

/** El filtro de la tabla visto como el de la hoja: del encabezado a la última fila de datos (la fila de totales no se
 * filtra), con sus criterios y las filas que oculta. null si la tabla no muestra botones de filtro. */
export function tableFilterOf(t: Table): AutoFilter | null {
  if (!hasFilterButtons(t)) return null;
  return { range: [t.range[0], t.range[1], dataRect(t).r1, t.range[3]], columns: t.autofilter?.columns ?? {}, hidden: t.autofilter?.hidden ?? [] };
}

/** Un filtro que se ve en la hoja: el de Datos → Filtrar (`table` null) o el de una tabla con botones. */
export type SheetFilter = { table: Table | null; filter: AutoFilter };

/** Los filtros de la hoja: primero el de la hoja y después el de cada tabla con botones. */
export function filtersOf(sheet: SheetMeta | undefined): SheetFilter[] {
  const out: SheetFilter[] = [];
  const f = filterOf(sheet);
  if (f) out.push({ table: null, filter: f });
  for (const t of tablesOf(sheet)) {
    const tf = tableFilterOf(t);
    if (tf) out.push({ table: t, filter: tf });
  }
  return out;
}

/** El rango con referencias fijas, como lo muestra Excel en «Crear tabla»: «$A$1:$C$7». */
export function absRange(r: Rect): string {
  const one = (row: number, col: number) => `$${colLetters(col)}$${row + 1}`;
  return r.r0 === r.r1 && r.c0 === r.c1 ? one(r.r0, r.c0) : `${one(r.r0, r.c0)}:${one(r.r1, r.c1)}`;
}

/** Lo que se escribe en «¿Dónde están los datos de la tabla?»: «=$A$1:$C$7», «A1:C7» o con el nombre de esta hoja
 * («Ventas!A1:C7»). null si no es un rango de esta hoja. */
export function parseTableRange(text: string, sheetName: string, rows: number, cols: number): Rect | null {
  let ref = text.trim().replace(/^=/, '');
  const bang = ref.lastIndexOf('!');
  if (bang >= 0) {
    const prefix = ref.slice(0, bang).replace(/^'(.*)'$/, (_, name: string) => name.replace(/''/g, "'"));
    if (prefix.toLowerCase() !== sheetName.toLowerCase()) return null;
    ref = ref.slice(bang + 1);
  }
  return parseRange(ref.split('$').join(''), rows, cols);
}

// --------------------------------------------------------------------------- fila de totales

/** Las funciones de la lista de la fila de totales, en el orden de Excel. */
export const TOTAL_CHOICES = ['average', 'count', 'countNums', 'max', 'min', 'sum', 'stdDev', 'var'] as const;
export type TotalChoice = (typeof TOTAL_CHOICES)[number];
/** Función → número de SUBTOTALES; los de 101 en adelante no cuentan las filas ocultas (igual que el servidor). */
const SUBTOTAL_CODES: Record<TotalChoice, number> = { average: 101, countNums: 102, count: 103, max: 104, min: 105, stdDev: 107, sum: 109, var: 110 };

/** Un nombre de columna dentro de una referencia de tabla: los caracteres especiales llevan «'» antes, como en Excel
 * (Tabla1[Precio '[MXN']]). */
export function escapeColumn(name: string): string {
  let out = '';
  for (const ch of name) out += "'[]#@".includes(ch) ? `'${ch}` : ch;
  return out;
}

/** La fórmula que Excel pone en la fila de totales: =SUBTOTALES(109;Tabla1[Ventas]) (en inglés, SUBTOTAL). */
export function subtotalFormula(table: string, column: string, fn: TotalChoice, lang: 'es' | 'en', separator: string): string {
  return `=${lang === 'es' ? 'SUBTOTALES' : 'SUBTOTAL'}(${SUBTOTAL_CODES[fn]}${separator}${table}[${escapeColumn(column)}])`;
}

const SUBTOTAL_INPUT = /^=\s*SUBTOTAL(?:ES)?\s*\(\s*(\d{3})\s*[,;]\s*([^[\]]*)\[((?:[^[\]']|'.)+)\]\s*\)\s*$/i;

/** La función de la lista que muestra una celda de la fila de totales (como la reconoce el servidor) o null si muestra
 * otra cosa: nada, un texto o una fórmula propia. */
export function totalChoiceOf(input: string | null | undefined, table: string, column: string): TotalChoice | null {
  const m = SUBTOTAL_INPUT.exec(input ?? '');
  if (!m) return null;
  const named = m[2]!.trim();
  const col = m[3]!.replace(/'(.)/g, '$1');
  if ((named && named.toLowerCase() !== table.toLowerCase()) || col.toLowerCase() !== column.toLowerCase()) return null;
  return TOTAL_CHOICES.find((k) => SUBTOTAL_CODES[k] === Number(m[1])) ?? null;
}

/** La tabla y la columna de una celda de la fila de totales (null si la celda no está en una). */
export function totalsCellAt(tables: readonly Table[], r: number, c: number): { table: Table; column: TableColumn } | null {
  const t = tableAt(tables, r, c);
  const column = t?.totals && r === t.range[2] ? t.columns[c - t.range[1]] : undefined;
  return t && column ? { table: t, column } : null;
}

// --------------------------------------------------------------------------- colores del tema

/** Tema de Office (2013–2022), el mismo que usa el servidor cuando un archivo no trae el suyo: fondo 1, texto 1,
 * fondo 2, texto 2, acentos 1 a 6 e hipervínculos. */
export const OFFICE_THEME = ['#FFFFFF', '#000000', '#E7E6E6', '#44546A', '#4472C4', '#ED7D31', '#A5A5A5', '#FFC000', '#5B9BD5', '#70AD47', '#0563C1', '#954F72'];

function rgbToHls(r: number, g: number, b: number): [number, number, number] {
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  if (max === min) return [0, l, 0];
  const range = max - min;
  const s = l <= 0.5 ? range / (max + min) : range / (2 - max - min);
  const rc = (max - r) / range;
  const gc = (max - g) / range;
  const bc = (max - b) / range;
  const h = r === max ? bc - gc : g === max ? 2 + rc - bc : 4 + gc - rc;
  return [(((h / 6) % 1) + 1) % 1, l, s];
}

function hlsToRgb(h: number, l: number, s: number): [number, number, number] {
  if (s === 0) return [l, l, l];
  const m2 = l <= 0.5 ? l * (1 + s) : l + s - l * s;
  const m1 = 2 * l - m2;
  const v = (hue: number) => {
    const x = ((hue % 1) + 1) % 1;
    if (x < 1 / 6) return m1 + (m2 - m1) * x * 6;
    if (x < 0.5) return m2;
    if (x < 2 / 3) return m1 + (m2 - m1) * (2 / 3 - x) * 6;
    return m1;
  };
  return [v(h + 1 / 3), v(h), v(h - 1 / 3)];
}

/** Aclara (tinte > 0) u oscurece (tinte < 0) un color como Excel: sobre la luminosidad en HLS (igual que el servidor
 * al importar; ver `_tint` en backend/app/sheets/files/xlsx_read.py). */
export function tint(color: string, amount: number): string {
  const hex = color.replace('#', '').toUpperCase();
  if (!amount) return `#${hex}`;
  const n = parseInt(hex, 16);
  const [h, l0, s] = rgbToHls(((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255);
  const l = Math.min(1, Math.max(0, amount < 0 ? l0 * (1 + amount) : l0 * (1 - amount) + amount));
  return `#${hlsToRgb(h, l, s).map((x) => Math.round(x * 255).toString(16).padStart(2, '0')).join('').toUpperCase()}`;
}

const themeCache = new Map<string, string>();
/** Código de color de un estilo («4», «4+0.8», «0-0.15») → «#RRGGBB». */
export function themeColor(code: string): string {
  const hit = themeCache.get(code);
  if (hit) return hit;
  const m = /^(\d+)([+-][\d.]+)?$/.exec(code);
  const base = (m && OFFICE_THEME[Number(m[1])]) || '#000000';
  const out = m?.[2] ? tint(base, Number(m[2])) : base;
  themeCache.set(code, out);
  return out;
}

// --------------------------------------------------------------------------- filas y columnas que se ven

/** Las filas (o columnas) ocultas de la hoja: las bandas de una tabla alternan entre las que se ven (como Excel al
 * filtrar) y cada línea se dibuja entre celdas que se ven. */
export type Shown = {
  /** Siguiente y anterior que se ven (pueden caer fuera de la hoja). */
  next: (i: number) => number;
  prev: (i: number) => number;
  /** Cuántas hay ocultas antes de `i`. */
  hiddenBefore: (i: number) => number;
};

export function shownAxis(hidden: [number, number][]): Shown {
  const spans = mergeSpans(hidden);
  const before: number[] = [0];
  for (const [a, b] of spans) before.push(before[before.length - 1]! + b - a + 1);
  /** Índice del último tramo que empieza en `i` o antes (-1 si ninguno). */
  const last = (i: number) => {
    let lo = 0;
    let hi = spans.length - 1;
    let out = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (spans[mid]![0] <= i) {
        out = mid;
        lo = mid + 1;
      } else hi = mid - 1;
    }
    return out;
  };
  const spanOf = (i: number) => {
    const k = last(i);
    return k >= 0 && spans[k]![1] >= i ? spans[k]! : null;
  };
  return {
    next: (i) => (spanOf(i + 1)?.[1] ?? i) + 1,
    prev: (i) => (spanOf(i - 1)?.[0] ?? i) - 1,
    hiddenBefore: (i) => {
      const k = last(i - 1);
      if (k < 0) return 0;
      const [a, b] = spans[k]!;
      return before[k]! + Math.min(b, i - 1) - a + 1;
    },
  };
}

export const ALL_SHOWN: Shown = shownAxis([]);

// --------------------------------------------------------------------------- cómo se ve cada celda

/**
 * `screen`: la cuadrícula, con fondo oscuro. Los rellenos y las líneas de color son los del estilo; un color de letra
 * que no se leería sobre lo que tiene detrás (como el negro de «Texto 1» sin relleno) se cambia por el automático, y
 * las líneas negras por el gris de los bordes de la hoja. `paper`: la impresión, el PDF y la hoja blanca del tema
 * blanco, exactamente como Excel.
 */
export type TablePaint = 'screen' | 'paper';
/** Fondo de la hoja (--rc-sheet-bg en styles/spreadsheet.css) y color de borde automático (el de Inicio → Bordes). */
const PAGE = '#0A0D13';
const SCREEN_LINE = '#8590A3';

type Box = { r0: number; c0: number; r1: number; c1: number };

/** El rectángulo de la parte del estilo que contiene la celda (o null si esa parte no la toca). */
function partBox(t: Table, part: TablePart, r: number, c: number, rows: Shown, cols: Shown): Box | null {
  const [r0, c0, r1, c1] = t.range;
  if (r < r0 || r > r1 || c < c0 || c > c1) return null;
  const dr0 = r0 + (t.header ? 1 : 0);
  const dr1 = r1 - (t.totals ? 1 : 0);
  const data = r >= dr0 && r <= dr1;
  switch (part) {
    case 'whole':
      return { r0, c0, r1, c1 };
    case 'header':
      return t.header && r === r0 ? { r0, c0, r1: r0, c1 } : null;
    case 'totals':
      return t.totals && r === r1 ? { r0: r1, c0, r1, c1 } : null;
    case 'firstCol':
      return t.first_col && c === c0 ? { r0, c0, r1, c1: c0 } : null;
    case 'lastCol':
      return t.last_col && c === c1 ? { r0, c0: c1, r1, c1 } : null;
    case 'rowStripe1':
    case 'rowStripe2': {
      if (!t.banded_rows || !data) return null;
      const n = r - dr0 - (rows.hiddenBefore(r) - rows.hiddenBefore(dr0));
      return n % 2 === (part === 'rowStripe1' ? 0 : 1) ? { r0: r, c0, r1: r, c1 } : null;
    }
    default: {
      if (!t.banded_cols || !data) return null;
      const n = c - c0 - (cols.hiddenBefore(c) - cols.hiddenBefore(c0));
      return n % 2 === (part === 'colStripe1' ? 0 : 1) ? { r0: dr0, c0: c, r1: dr1, c1: c } : null;
    }
  }
}

const sameBox = (a: Box, b: Box) => a.r0 === b.r0 && a.c0 === b.c0 && a.r1 === b.r1 && a.c1 === b.c1;

/** La línea entre dos celdas vecinas (`a` arriba o a la izquierda; una de las dos puede quedar fuera de la tabla): la
 * de la última parte que la define. Dentro de una parte es su línea de adentro; en su orilla, la de esa orilla. */
function edge(t: Table, def: TableStyleDef, a: [number, number] | null, b: [number, number] | null, vertical: boolean, rows: Shown, cols: Shown): string | undefined {
  let out: string | undefined;
  for (const part of TABLE_PARTS) {
    const look = def[part];
    if (!look) continue;
    const boxA = a && partBox(t, part, a[0], a[1], rows, cols);
    const boxB = b && partBox(t, part, b[0], b[1], rows, cols);
    if (boxA && boxB && sameBox(boxA, boxB)) {
      out = (vertical ? look.bv : look.bh) ?? out;
      continue;
    }
    if (boxA) out = (vertical ? look.br : look.bb) ?? out;
    if (boxB) out = (vertical ? look.bl : look.bt) ?? out;
  }
  return out;
}

function line(code: string | undefined, paint: TablePaint): BorderSide | undefined {
  if (!code) return undefined;
  const [s, color] = code.split(' ') as [BorderSide['s'], string];
  const c = themeColor(color);
  return { s, c: paint === 'screen' && contrast(c, PAGE) < 1.6 ? SCREEN_LINE : c };
}

/**
 * Cómo se ve la celda con el estilo de su tabla (null si la tabla no tiene estilo). Cada línea se dibuja una sola vez:
 * la de abajo y la de la derecha las pone la celda; la de arriba y la de la izquierda, solo la primera fila y la primera
 * columna de la tabla que se ven (las demás las pone la celda vecina).
 */
export function tableLook(t: Table, r: number, c: number, opts: { rows?: Shown; cols?: Shown; paint?: TablePaint } = {}): CellStyle | null {
  const def = t.style ? TABLE_STYLE_DATA[t.style] : undefined;
  if (!def) return null;
  const rows = opts.rows ?? ALL_SHOWN;
  const cols = opts.cols ?? ALL_SHOWN;
  const paint = opts.paint ?? 'screen';
  const out: CellStyle = {};
  let fc: string | undefined;
  for (const part of TABLE_PARTS) {
    const look = def[part];
    if (!look || !partBox(t, part, r, c, rows, cols)) continue;
    if (look.b) out.b = true;
    if (look.fc) fc = look.fc;
    if (look.bg) out.bg = themeColor(look.bg);
  }
  if (fc) {
    const color = themeColor(fc);
    if (paint === 'paper' || contrast(color, out.bg ?? PAGE) >= 3) out.fc = color;
  }
  const [r0, c0, r1, c1] = t.range;
  const inside = (rr: number, cc: number) => rr >= r0 && rr <= r1 && cc >= c0 && cc <= c1;
  const up = rows.prev(r);
  const down = rows.next(r);
  const left = cols.prev(c);
  const right = cols.next(c);
  const bb = line(edge(t, def, [r, c], inside(down, c) ? [down, c] : null, false, rows, cols), paint);
  const br = line(edge(t, def, [r, c], inside(r, right) ? [r, right] : null, true, rows, cols), paint);
  const bt = inside(up, c) ? undefined : line(edge(t, def, null, [r, c], false, rows, cols), paint);
  const bl = inside(r, left) ? undefined : line(edge(t, def, null, [r, c], true, rows, cols), paint);
  if (bb) out.bb = bb;
  if (br) out.br = br;
  if (bt) out.bt = bt;
  if (bl) out.bl = bl;
  return Object.keys(out).length ? out : null;
}

/** El formato con el que se dibuja la celda: el estilo de la tabla debajo y lo propio de la celda encima. */
export function underTable(look: CellStyle | null, own: CellStyle | null): CellStyle | null {
  if (!look) return own;
  return own ? { ...look, ...own } : look;
}
