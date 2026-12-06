/**
 * Impresión (Diseño de página): la configuración de cada hoja con sus valores predeterminados, cómo se reparte la hoja
 * en páginas (como Excel: hacia abajo y luego a la derecha, con escala o «ajustar a N páginas», filas y columnas que
 * se repiten y saltos manuales) y los códigos de encabezado y pie (&P, &N, &D, &T, &A, &F). La impresión y el PDF
 * los hace el navegador con lo que aquí se calcula.
 */
import { colLetters, colIndex } from './a1';
import type { Rect, SheetMeta } from './types';
import { hiddenRowsOf, inSpans } from './filter';

export type Paper = 'letter' | 'legal' | 'tabloid' | 'a3' | 'a4' | 'a5';
export type HeaderFooter = { left: string; center: string; right: string };
export type Margins = { top: number; bottom: number; left: number; right: number; header: number; footer: number };
export type PageSetup = {
  orientation: 'portrait' | 'landscape';
  paper: Paper;
  margins: Margins;
  scale: number;
  fit: boolean;
  fit_width: number;
  fit_height: number;
  print_area: [number, number, number, number] | null;
  title_rows: [number, number] | null;
  title_cols: [number, number] | null;
  gridlines: boolean;
  headings: boolean;
  center_h: boolean;
  center_v: boolean;
  header: HeaderFooter;
  footer: HeaderFooter;
  row_breaks: number[];
  col_breaks: number[];
};

/** Pulgadas (ancho × alto en vertical), como backend/app/sheets/page.py. */
export const PAPERS: Record<Paper, [number, number]> = {
  letter: [8.5, 11], legal: [8.5, 14], tabloid: [11, 17], a3: [11.69, 16.54], a4: [8.27, 11.69], a5: [5.83, 8.27],
};
export const MARGIN_PRESETS: Record<'normal' | 'wide' | 'narrow', Margins> = {
  normal: { top: 0.75, bottom: 0.75, left: 0.7, right: 0.7, header: 0.3, footer: 0.3 },
  wide: { top: 1, bottom: 1, left: 1, right: 1, header: 0.5, footer: 0.5 },
  narrow: { top: 0.75, bottom: 0.75, left: 0.25, right: 0.25, header: 0.3, footer: 0.3 },
};
const EMPTY_HF: HeaderFooter = { left: '', center: '', right: '' };
export const DEFAULT_SETUP: PageSetup = {
  orientation: 'portrait', paper: 'letter', margins: MARGIN_PRESETS.normal, scale: 100, fit: false, fit_width: 1, fit_height: 0,
  print_area: null, title_rows: null, title_cols: null, gridlines: false, headings: false, center_h: false, center_v: false,
  header: EMPTY_HF, footer: EMPTY_HF, row_breaks: [], col_breaks: [],
};
/** Pixeles CSS por pulgada (así se dibuja una página en la vista previa y al imprimir). */
export const PX_PER_IN = 96;
/** Más que esto no se prepara para imprimir en el navegador (se pide un área de impresión). */
export const MAX_PRINT_CELLS = 200_000;
export const MAX_PRINT_PAGES = 300;

/** La configuración guardada (solo lo distinto a lo predeterminado) completa. */
export function fullSetup(raw: Partial<PageSetup> | undefined | null): PageSetup {
  const r = raw ?? {};
  return {
    ...DEFAULT_SETUP, ...r,
    margins: { ...DEFAULT_SETUP.margins, ...(r.margins ?? {}) },
    header: { ...EMPTY_HF, ...(r.header ?? {}) },
    footer: { ...EMPTY_HF, ...(r.footer ?? {}) },
    row_breaks: [...(r.row_breaks ?? [])],
    col_breaks: [...(r.col_breaks ?? [])],
  };
}

/** Ancho y alto de la hoja de papel en pulgadas, según la orientación. */
export function paperSize(s: PageSetup): { w: number; h: number } {
  const [w, h] = PAPERS[s.paper];
  return s.orientation === 'landscape' ? { w: h, h: w } : { w, h };
}

/** Lo que se imprime: el área de impresión o, si no hay, de A1 a la última celda con contenido. */
export function printRange(s: PageSetup, used: [number, number] | null): Rect | null {
  if (s.print_area) {
    const [r0, c0, r1, c1] = s.print_area;
    return { r0, c0, r1, c1 };
  }
  return used ? { r0: 0, c0: 0, r1: used[0], c1: used[1] } : null;
}

export type PageBox = { rows: [number, number]; cols: [number, number] };
export type Pagination = { scale: number; pages: PageBox[]; titleRows: number[]; titleCols: number[] };

/** Cortes de una dimensión: tramos que caben en `avail` (px de página), con saltos manuales. Las páginas que no
 * incluyen los títulos (`titleEnd` = último índice de título, o -1) dejan su espacio para repetirlos. */
function bands(
  sizes: (i: number) => number, from: number, to: number, avail: number, scale: number, breaks: Set<number>, reserve: number, titleEnd: number,
): [number, number][] {
  const out: [number, number][] = [];
  let start = from;
  let used = 0;
  for (let i = from; i <= to; i++) {
    const size = sizes(i) * scale;
    const room = avail + 0.5 - (start > titleEnd ? reserve : 0); // medio píxel de tolerancia por redondeo
    if (i > start && (breaks.has(i) || used + size > room)) {
      out.push([start, i - 1]);
      start = i;
      used = 0;
    }
    used += size;
  }
  out.push([start, to]);
  return out;
}

/**
 * Reparte el rango en páginas. `width(c)` y `height(r)` en px a 100 % (0 = oculta). Como Excel: «ajustar» solo
 * reduce (hasta 10 %), los títulos se repiten en las páginas que no los incluyen y el orden es hacia abajo y luego a la
 * derecha.
 */
export function paginate(s: PageSetup, range: Rect, width: (c: number) => number, height: (r: number) => number): Pagination {
  const { w, h } = paperSize(s);
  const availW = Math.max(1, (w - s.margins.left - s.margins.right) * PX_PER_IN);
  const availH = Math.max(1, (h - s.margins.top - s.margins.bottom) * PX_PER_IN);
  const sum = (a: number, b: number, size: (i: number) => number) => {
    let t = 0;
    for (let i = a; i <= b; i++) t += size(i);
    return t;
  };
  const titleRows = s.title_rows ? range0(s.title_rows[0], s.title_rows[1]) : [];
  const titleCols = s.title_cols ? range0(s.title_cols[0], s.title_cols[1]) : [];
  const titleH = titleRows.reduce((a, r) => a + height(r), 0);
  const titleW = titleCols.reduce((a, c) => a + width(c), 0);
  let scale = s.scale / 100;
  if (s.fit) {
    const totalW = sum(range.c0, range.c1, width) + (s.fit_width > 1 ? titleW * (s.fit_width - 1) : 0);
    const totalH = sum(range.r0, range.r1, height) + (s.fit_height > 1 ? titleH * (s.fit_height - 1) : 0);
    const byW = s.fit_width > 0 && totalW > 0 ? (availW * s.fit_width) / totalW : Infinity;
    const byH = s.fit_height > 0 && totalH > 0 ? (availH * s.fit_height) / totalH : Infinity;
    scale = Math.max(0.1, Math.min(1, byW, byH));
  }
  const colBands = bands(width, range.c0, range.c1, availW, scale, new Set(s.col_breaks), titleW * scale, s.title_cols?.[1] ?? -1);
  const rowBands = bands(height, range.r0, range.r1, availH, scale, new Set(s.row_breaks), titleH * scale, s.title_rows?.[1] ?? -1);
  const pages: PageBox[] = [];
  for (const cols of colBands) for (const rows of rowBands) pages.push({ rows, cols });
  return { scale, pages, titleRows, titleCols };
}

function range0(a: number, b: number): number[] {
  return Array.from({ length: b - a + 1 }, (_, i) => a + i);
}

/** Ancho y alto (px a 100 %) de cada columna y fila de la hoja, con las ocultas en 0 (también las que oculta el
 * filtro: como en Excel, no se imprimen). */
export function sizesOf(sheet: SheetMeta, defaults: { col: number; row: number }) {
  const hidden = (spans: [number, number][], i: number) => spans.some(([a, b]) => i >= a && i <= b);
  const rows = hiddenRowsOf(sheet);
  return {
    width: (c: number) => (hidden(sheet.hidden_cols, c) ? 0 : sheet.col_widths[String(c)] ?? defaults.col),
    height: (r: number) => (inSpans(rows, r) ? 0 : sheet.row_heights[String(r)] ?? defaults.row),
  };
}

// ---- encabezado y pie

export type CodeContext = { page: number; pages: number; date: string; time: string; sheet: string; book: string };
const CODES: Record<string, keyof CodeContext> = { P: 'page', N: 'pages', D: 'date', T: 'time', A: 'sheet', F: 'book' };

/** Texto de encabezado o pie con sus códigos de Excel resueltos (&P página, &N páginas, && un «&»). */
export function renderCodes(text: string, ctx: CodeContext): string {
  return text.replace(/&(&|[PNDTAF])|&"[^"]*"|&\d+|&[BIUSEXY]/g, (_m: string, code?: string) => {
    if (code === '&') return '&';
    const key = code ? CODES[code] : undefined;
    return key ? String(ctx[key]) : ''; // los códigos de fuente (&"Arial,Bold", &12, &B…) no se muestran
  });
}

/** Códigos de Excel ↔ etiquetas legibles para editarlos (`&P` ↔ `&[Página]`). */
export type CodeLabels = Record<keyof CodeContext, string>;
export function codesToLabels(text: string, labels: CodeLabels): string {
  return text.replace(/&(&|[PNDTAF])/g, (_m: string, code: string) => (code === '&' ? '&' : `&[${labels[CODES[code]!]}]`));
}
export function labelsToCodes(text: string, labels: CodeLabels): string {
  const byLabel = new Map(Object.entries(CODES).map(([code, key]) => [labels[key].toLowerCase(), code]));
  // Primero los «&» sueltos se duplican; luego cada etiqueta vuelve a su código.
  return text.replace(/&(?!\[)/g, '&&').replace(/&\[([^\]]+)\]/g, (m: string, label: string) => {
    const code = byLabel.get(label.toLowerCase());
    return code ? `&${code}` : m.replace('&', '&&');
  });
}

// ---- área y títulos escritos por la persona

/** «A1:D20» → rect; «1:2» → filas; «A:B» → columnas. null si no es válido. */
export function parseSpan(text: string, kind: 'rows' | 'cols'): [number, number] | null {
  const m = /^\$?([A-Za-z]{1,3}|\d{1,7})(?::\$?([A-Za-z]{1,3}|\d{1,7}))?$/.exec(text.trim());
  if (!m) return null;
  const a = m[1] ?? '';
  const b = m[2] ?? a;
  if (kind === 'rows') {
    if (!/^\d+$/.test(a) || !/^\d+$/.test(b)) return null;
    const x = Number(a) - 1;
    const y = Number(b) - 1;
    return x >= 0 && y >= 0 ? [Math.min(x, y), Math.max(x, y)] : null;
  }
  if (!/^[A-Za-z]+$/.test(a) || !/^[A-Za-z]+$/.test(b)) return null;
  const x = colIndex(a);
  const y = colIndex(b);
  return x >= 0 && y >= 0 ? [Math.min(x, y), Math.max(x, y)] : null;
}

export function spanText(span: [number, number] | null, kind: 'rows' | 'cols'): string {
  if (!span) return '';
  return kind === 'rows' ? `${span[0] + 1}:${span[1] + 1}` : `${colLetters(span[0])}:${colLetters(span[1])}`;
}
