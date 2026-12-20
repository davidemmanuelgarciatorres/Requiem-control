/**
 * Gráficos (Insertar → Gráfico). Ver backend/app/sheets/charts.py y chart_data.py: el gráfico se guarda como un objeto
 * de dibujo con sus series (rangos de la hoja escritos como en Excel, `='Hoja 1'!$B$2:$B$9`) y el servidor lee los
 * valores y calcula lo que no está en las celdas (histograma, Pareto, cascada, líneas de tendencia). Aquí está lo que
 * no depende de React: armar las series de un rango como Excel, la escala de los ejes, las paletas y los colores.
 */
import { colLetters } from './a1';
import type { Rect } from './types';

export const CHART_TYPES = [
  'column', 'bar', 'line', 'area', 'pie', 'doughnut', 'scatter', 'bubble', 'radar', 'histogram', 'pareto', 'waterfall', 'funnel',
] as const;
export type ChartType = (typeof CHART_TYPES)[number];
export const COMBO_TYPES = ['column', 'line', 'area'] as const;
export type ComboType = (typeof COMBO_TYPES)[number];
export type Grouping = 'clustered' | 'stacked' | 'percent';
export type LegendPos = 'none' | 'right' | 'left' | 'top' | 'bottom';
export const TRENDS = ['linear', 'exp', 'log', 'poly', 'power', 'movavg'] as const;
export type TrendKind = (typeof TRENDS)[number];
export const PALETTES = ['colorful1', 'colorful2', 'colorful3', 'colorful4', 'mono1', 'mono2', 'mono3', 'mono4', 'mono5', 'mono6'] as const;
export type Palette = (typeof PALETTES)[number];
/** Tipos que dibujan una sola serie, la primera (Excel también: las demás se conservan para volver a otro tipo). */
export const SINGLE_SERIES: ReadonlySet<ChartType> = new Set(['pie', 'histogram', 'pareto', 'waterfall', 'funnel']);
/** Los índices de las series que se dibujan: la primera en los tipos de una serie, las no ocultas en los demás. */
export function drawnSeries(chart: Pick<ChartFields, 'chart' | 'series'>): number[] {
  if (SINGLE_SERIES.has(chart.chart)) return chart.series.length ? [0] : [];
  return chart.series.flatMap((s, i) => (s.hide ? [] : [i]));
}
/** Tipos con ejes X e Y. */
export const CARTESIAN: ReadonlySet<ChartType> = new Set(['column', 'bar', 'line', 'area', 'scatter', 'bubble', 'histogram', 'pareto', 'waterfall']);
/** Tipos que aceptan líneas de tendencia (Excel no las tiene en circular, anillo, radial y los de Office 2016). */
export const WITH_TRENDS: ReadonlySet<ChartType> = new Set(['column', 'bar', 'line', 'area', 'scatter', 'bubble']);

export type Trend = { kind: TrendKind; order: number; period: number; forward: number; backward: number; eq: boolean; r2: boolean; name: string; color: string | null };
export type ChartSeries = {
  name: string; name_ref: string | null; values: string; cats: string | null; sizes: string | null; type: ComboType | null; axis2: boolean;
  color: string | null; lw: number; marker: boolean; smooth: boolean; labels: boolean | null; trend: Trend | null; hide: boolean;
};
export type ChartAxis = { show: boolean; title: string; min: number | null; max: number | null; major: number | null; log: boolean; reverse: boolean; grid: boolean; fmt: string | null };
export type Bins = { width: number | null; count: number | null; over: number | null; under: number | null };
/** Lo propio de un gráfico (el objeto de dibujo agrega ancla, tamaño, nombre y texto alternativo). */
export type ChartFields = {
  chart: ChartType; grouping: Grouping; series: ChartSeries[]; title: string | null; legend: LegendPos; labels: boolean;
  axis_x: ChartAxis; axis_y: ChartAxis; axis_y2: ChartAxis; palette: Palette; fill: string | null; plot_fill: string | null;
  border: string | null; text_color: string; gap: number; overlap: number; hole: number; bins: Bins; totals: number[];
  hidden_data: boolean; blanks: 'gap' | 'zero' | 'span'; src: string | null; by: 'col' | 'row';
  /** Gráfico dinámico: el identificador de su tabla dinámica (el servidor arma sus series con lo que ella muestra). */
  pivot?: string | null;
};

/** Lo que manda el servidor por cada serie (ya leído de las celdas). */
export type SeriesData = {
  name: string; values: (number | null)[]; fmt: string | null; missing: boolean; cats?: string[]; x?: number[]; x_fmt?: string | null;
  sizes?: (number | null)[]; trend?: { points: [number, number][]; eq: string | null; r2: number | null } | null;
};
export type ChartData = {
  series: SeriesData[];
  derived?: { cats?: string[]; values?: number[]; cum?: number[]; start?: number[]; end?: number[] };
  /** De un gráfico dinámico: su tabla dinámica, o que ya no está. */
  pivot?: { sheet: string; name: string };
  pivot_missing?: boolean;
};

export const DEFAULT_AXIS: ChartAxis = { show: true, title: '', min: null, max: null, major: null, log: false, reverse: false, grid: false, fmt: null };
export const DEFAULT_TREND: Trend = { kind: 'linear', order: 2, period: 2, forward: 0, backward: 0, eq: false, r2: false, name: '', color: null };
export const DEFAULT_SERIES: Omit<ChartSeries, 'values'> = {
  name: '', name_ref: null, cats: null, sizes: null, type: null, axis2: false, color: null, lw: 2.25, marker: false, smooth: false,
  labels: null, trend: null, hide: false,
};
export const CHART_DEFAULTS: Omit<ChartFields, 'series'> = {
  chart: 'column', grouping: 'clustered', title: '', legend: 'bottom', labels: false, axis_x: DEFAULT_AXIS,
  axis_y: { ...DEFAULT_AXIS, grid: true }, axis_y2: DEFAULT_AXIS, palette: 'colorful1', fill: '#FFFFFF', plot_fill: null,
  border: '#D9D9D9', text_color: '#595959', gap: 219, overlap: 0, hole: 75, bins: { width: null, count: null, over: null, under: null },
  totals: [], hidden_data: false, blanks: 'gap', src: null, by: 'col',
};
/** Tamaño de un gráfico nuevo (el de Excel: 12.7 × 7.6 cm). */
export const CHART_W = 480;
export const CHART_H = 288;

/** Un gráfico como llega, con lo que falte escrito como el servidor. */
export function chartOf<T extends Partial<ChartFields>>(o: T): T & ChartFields {
  const series = (o.series ?? []).map((s) => ({ ...DEFAULT_SERIES, ...s }));
  return { ...CHART_DEFAULTS, ...o, series } as T & ChartFields;
}

// ---- colores (tema de Office 2013–2022, el de los libros de REQUIEM)

export const ACCENTS = ['#4472C4', '#ED7D31', '#A5A5A5', '#FFC000', '#5B9BD5', '#70AD47'] as const;
const ORDERS: Record<string, number[]> = {
  colorful1: [0, 1, 2, 3, 4, 5],
  colorful2: [1, 3, 5, 0, 2, 4],
  colorful3: [2, 4, 0, 1, 3, 5],
  colorful4: [5, 4, 3, 2, 1, 0],
};

function mix(hex: string, toward: number, amount: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.round(v + (toward - v) * amount));
  return '#' + ch.map((v) => v.toString(16).padStart(2, '0')).join('').toUpperCase();
}

/** El color de la serie (o del punto, en circular y embudo) número `i` de una paleta. Después de seis se repiten
 * más oscuros y luego más claros, como Excel. */
export function paletteColor(palette: Palette, i: number, count = 6): string {
  if (palette.startsWith('mono')) {
    const base = ACCENTS[Number(palette.slice(4)) - 1] ?? ACCENTS[0];
    const n = Math.max(count, 1);
    const t = n === 1 ? 0 : (i % n) / (n - 1); // del más oscuro al más claro
    return t < 0.5 ? mix(base, 0, 0.5 - t) : mix(base, 255, (t - 0.5) * 1.2);
  }
  const order = ORDERS[palette] ?? ORDERS.colorful1!;
  const base = ACCENTS[order[i % 6] ?? 0]!;
  const round = Math.floor(i / 6) % 3;
  return round === 0 ? base : round === 1 ? mix(base, 0, 0.4) : mix(base, 255, 0.4);
}

export function seriesColor(chart: Pick<ChartFields, 'palette' | 'series'>, i: number): string {
  return chart.series[i]?.color ?? paletteColor(chart.palette, i, chart.series.length);
}

// ---- armar las series de un rango (Insertar gráfico y Seleccionar datos)

/** `='Hoja 1'!$B$2:$B$9` (una celda sin «:»), como escribe Excel los rangos de un gráfico. */
export function rangeRef(sheet: string, r: Rect): string {
  const quoted = /^[A-Za-z_À-ɏ][\w.À-ɏ]*$/.test(sheet) && !/^[A-Za-z]{1,3}\d+$/.test(sheet) && !/^(TRUE|FALSE|VERDADERO|FALSO)$/i.test(sheet)
    ? sheet
    : `'${sheet.replace(/'/g, "''")}'`;
  const cell = (row: number, col: number) => `$${colLetters(col)}$${row + 1}`;
  const single = r.r0 === r.r1 && r.c0 === r.c1;
  return `=${quoted}!${cell(r.r0, r.c0)}${single ? '' : ':' + cell(r.r1, r.c1)}`;
}

/** El rango de una referencia de gráfico (hoja y rectángulo), o null si no es un rango simple. */
export function parseRangeRef(ref: string | null | undefined): { sheet: string; rect: Rect } | null {
  if (!ref) return null;
  const m = /^=?(?:'((?:[^']|'')+)'|([^'!]+))!\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?$/.exec(ref.trim());
  if (!m) return null;
  const sheet = m[1] !== undefined ? m[1].replace(/''/g, "'") : (m[2] ?? '');
  const col = (s: string) => [...s.toUpperCase()].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1;
  const r0 = Number(m[4]) - 1;
  const c0 = col(m[3]!);
  const r1 = m[6] ? Number(m[6]) - 1 : r0;
  const c1 = m[5] ? col(m[5]) : c0;
  return { sheet, rect: { r0: Math.min(r0, r1), c0: Math.min(c0, c1), r1: Math.max(r0, r1), c1: Math.max(c0, c1) } };
}

export type Layout = {
  /** La primera fila son los nombres de las series (o de las categorías, en filas). */
  headRow: boolean;
  /** La primera columna son las categorías (o los nombres de las series, en filas). */
  headCol: boolean;
};

/**
 * Las series de un bloque de datos, como Excel: con más filas que columnas, cada columna es una serie (y al revés); la
 * fila de títulos da los nombres y una primera columna de texto, las categorías. En dispersión y burbujas la primera
 * columna son los valores X (y, en burbujas, cada par de columnas siguiente es Y y tamaño).
 */
export function seriesFrom(sheet: string, block: Rect, layout: Layout, by: 'col' | 'row', type: ChartType): ChartSeries[] {
  const { headRow, headCol } = layout;
  const rows = { r0: block.r0 + (headRow ? 1 : 0), r1: block.r1 };
  const cols = { c0: block.c0 + (headCol ? 1 : 0), c1: block.c1 };
  const xy = type === 'scatter' || type === 'bubble';
  const out: ChartSeries[] = [];
  if (by === 'col') {
    if (rows.r0 > rows.r1) return [];
    let first = cols.c0;
    let catRef = headCol ? rangeRef(sheet, { r0: rows.r0, c0: block.c0, r1: rows.r1, c1: block.c0 }) : null;
    if (xy && !headCol && cols.c1 > cols.c0) {
      catRef = rangeRef(sheet, { r0: rows.r0, c0: cols.c0, r1: rows.r1, c1: cols.c0 });
      first = cols.c0 + 1;
    }
    const step = type === 'bubble' ? 2 : 1;
    for (let c = first; c <= cols.c1; c += step) {
      out.push({
        ...DEFAULT_SERIES,
        values: rangeRef(sheet, { r0: rows.r0, c0: c, r1: rows.r1, c1: c }),
        cats: catRef,
        name_ref: headRow ? rangeRef(sheet, { r0: block.r0, c0: c, r1: block.r0, c1: c }) : null,
        sizes: type === 'bubble' && c + 1 <= cols.c1 ? rangeRef(sheet, { r0: rows.r0, c0: c + 1, r1: rows.r1, c1: c + 1 }) : null,
      });
    }
  } else {
    if (cols.c0 > cols.c1) return [];
    let first = rows.r0;
    let catRef = headRow ? rangeRef(sheet, { r0: block.r0, c0: cols.c0, r1: block.r0, c1: cols.c1 }) : null;
    if (xy && !headRow && rows.r1 > rows.r0) {
      catRef = rangeRef(sheet, { r0: rows.r0, c0: cols.c0, r1: rows.r0, c1: cols.c1 });
      first = rows.r0 + 1;
    }
    const step = type === 'bubble' ? 2 : 1;
    for (let r = first; r <= rows.r1; r += step) {
      out.push({
        ...DEFAULT_SERIES,
        values: rangeRef(sheet, { r0: r, c0: cols.c0, r1: r, c1: cols.c1 }),
        cats: catRef,
        name_ref: headCol ? rangeRef(sheet, { r0: r, c0: block.c0, r1: r, c1: block.c0 }) : null,
        sizes: type === 'bubble' && r + 1 <= rows.r1 ? rangeRef(sheet, { r0: r + 1, c0: cols.c0, r1: r + 1, c1: cols.c1 }) : null,
      });
    }
  }
  return out.slice(0, 255);
}

/** Lo que propone Excel para un bloque: títulos arriba si la primera fila es texto sobre números, categorías si la
 * primera columna es texto, y las series en columnas si hay más filas que columnas. */
export function guessLayout(block: Rect, header: boolean, kinds: readonly string[]): Layout & { by: 'col' | 'row' } {
  const width = block.c1 - block.c0 + 1;
  const headCol = width > 1 && kinds[0] === 'text';
  const headRow = header;
  const dataRows = block.r1 - block.r0 + 1 - (headRow ? 1 : 0);
  const dataCols = width - (headCol ? 1 : 0);
  return { headRow, headCol, by: dataRows >= dataCols ? 'col' : 'row' };
}

/** Las recomendaciones de «Insertar gráfico» para unos datos, en el orden de Excel. */
export function recommended(series: number, points: number, xy: boolean): { chart: ChartType; grouping?: Grouping }[] {
  const out: { chart: ChartType; grouping?: Grouping }[] = [{ chart: 'column' }];
  if (series === 1 && points <= 12) out.push({ chart: 'pie' });
  out.push({ chart: 'line' }, { chart: 'bar' });
  if (series > 1) out.push({ chart: 'column', grouping: 'stacked' });
  if (xy) out.push({ chart: 'scatter' });
  out.push({ chart: 'area' });
  if (series === 1 && points > 12) out.push({ chart: 'histogram' });
  if (series === 1) out.push({ chart: 'waterfall' });
  return out.slice(0, 7);
}

// ---- ejes

export type Scale = { min: number; max: number; major: number; ticks: number[]; log: boolean };

function niceStep(raw: number): number {
  const p = 10 ** Math.floor(Math.log10(raw));
  const f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

/**
 * La escala de un eje de valores, como la automática de Excel: un paso «redondo» (1, 2, 2.5 o 5 por una potencia de
 * 10) que deja unas `target` divisiones; el cero se incluye si los datos no están todos lejos de él (o siempre, en
 * columnas, barras y áreas). Lo que se fija en el eje (mínimo, máximo, unidad mayor) se respeta.
 */
export function niceScale(lo: number, hi: number, o: { target?: number; zero?: boolean; axis?: Partial<ChartAxis> } = {}): Scale {
  const axis = o.axis ?? {};
  const target = Math.max(2, o.target ?? 5);
  if (axis.log) {
    const min = axis.min ?? 10 ** Math.floor(Math.log10(lo > 0 ? lo : 1));
    let max = axis.max ?? 10 ** Math.ceil(Math.log10(hi > 0 ? hi : 10));
    if (max <= min) max = min * 10;
    const ticks: number[] = [];
    for (let v = min; v <= max * 1.0000001 && ticks.length < 40; v *= 10) ticks.push(v);
    return { min, max, major: 10, ticks, log: true };
  }
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) { lo = 0; hi = 1; }
  if (lo > hi) [lo, hi] = [hi, lo];
  if (o.zero !== false) {
    if (lo > 0 && (o.zero || lo < hi * (5 / 6))) lo = 0;
    if (hi < 0 && (o.zero || hi > lo * (5 / 6))) hi = 0;
  }
  if (axis.min != null) lo = axis.min;
  if (axis.max != null) hi = axis.max;
  if (hi === lo) { hi = lo === 0 ? 1 : lo + Math.abs(lo) * 0.1; if (lo > 0 && axis.min == null) lo = 0; }
  const major = axis.major ?? niceStep((hi - lo) / target);
  const min = axis.min ?? Math.floor(lo / major + 1e-9) * major;
  let max = axis.max ?? Math.ceil(hi / major - 1e-9) * major;
  if (max <= min) max = min + major;
  const ticks: number[] = [];
  const n = Math.min(200, Math.round((max - min) / major));
  for (let i = 0; i <= n; i++) ticks.push(Number((min + i * major).toPrecision(12)));
  return { min, max, major, ticks, log: false };
}

/** Dónde cae un valor en un eje (0 = abajo/izquierda, 1 = arriba/derecha). */
export function position(s: Scale, v: number, reverse = false): number {
  let t: number;
  if (s.log) t = v > 0 ? (Math.log10(v) - Math.log10(s.min)) / (Math.log10(s.max) - Math.log10(s.min)) : 0;
  else t = (v - s.min) / (s.max - s.min || 1);
  return reverse ? 1 - t : t;
}

// ---- lo que se dibuja

export type Stack = { lo: number; hi: number }[][]; // por serie, por punto

/** Columnas, barras y áreas apiladas (o al 100 %): dónde empieza y termina cada valor; los negativos se apilan hacia
 * abajo, como Excel. */
export function stacked(values: (number | null)[][], percent: boolean): Stack {
  const n = Math.max(0, ...values.map((v) => v.length));
  const out: Stack = values.map(() => []);
  for (let i = 0; i < n; i++) {
    const total = percent ? values.reduce((a, v) => a + Math.abs(v[i] ?? 0), 0) : 1;
    let up = 0;
    let down = 0;
    values.forEach((v, s) => {
      const raw = v[i] ?? 0;
      const x = percent ? (total ? raw / total : 0) : raw;
      if (x >= 0) { out[s]![i] = { lo: up, hi: up + x }; up += x; }
      else { out[s]![i] = { lo: down + x, hi: down }; down += x; }
    });
  }
  return out;
}

/** Los ángulos (radianes, desde arriba en el sentido del reloj) de cada porción de un circular o un anillo. */
export function slices(values: (number | null)[]): { a0: number; a1: number; share: number }[] {
  const vals = values.map((v) => (v != null && v > 0 ? v : 0));
  const total = vals.reduce((a, b) => a + b, 0);
  let a = 0;
  return vals.map((v) => {
    const share = total ? v / total : 0;
    const out = { a0: a, a1: a + share * Math.PI * 2, share };
    a = out.a1;
    return out;
  });
}

/** El nombre de una columna para los textos del cuadro «Seleccionar datos». */
export const columnName = (c: number) => colLetters(c);

// ---- tipos y subtipos (Insertar gráfico y Cambiar tipo de gráfico)

export type Variant = {
  id: string;
  chart: ChartType;
  grouping?: Grouping;
  /** columnas + líneas (`2`: las líneas en el eje secundario) */
  combo?: 1 | 2;
  /** líneas, dispersión y radial: con marcadores, con líneas (grosor) y suavizadas */
  marker?: boolean;
  line?: boolean;
  smooth?: boolean;
};

export const VARIANTS: readonly Variant[] = [
  { id: 'columnClustered', chart: 'column', grouping: 'clustered' },
  { id: 'columnStacked', chart: 'column', grouping: 'stacked' },
  { id: 'columnPercent', chart: 'column', grouping: 'percent' },
  { id: 'barClustered', chart: 'bar', grouping: 'clustered' },
  { id: 'barStacked', chart: 'bar', grouping: 'stacked' },
  { id: 'barPercent', chart: 'bar', grouping: 'percent' },
  { id: 'line', chart: 'line', grouping: 'clustered', marker: false },
  { id: 'lineMarkers', chart: 'line', grouping: 'clustered', marker: true },
  { id: 'lineStacked', chart: 'line', grouping: 'stacked', marker: false },
  { id: 'linePercent', chart: 'line', grouping: 'percent', marker: false },
  { id: 'area', chart: 'area', grouping: 'clustered' },
  { id: 'areaStacked', chart: 'area', grouping: 'stacked' },
  { id: 'areaPercent', chart: 'area', grouping: 'percent' },
  { id: 'pie', chart: 'pie' },
  { id: 'doughnut', chart: 'doughnut' },
  { id: 'scatter', chart: 'scatter', marker: true, line: false, smooth: false },
  { id: 'scatterSmooth', chart: 'scatter', marker: true, line: true, smooth: true },
  { id: 'scatterLines', chart: 'scatter', marker: true, line: true, smooth: false },
  { id: 'scatterLinesOnly', chart: 'scatter', marker: false, line: true, smooth: false },
  { id: 'bubble', chart: 'bubble' },
  { id: 'radar', chart: 'radar', marker: false },
  { id: 'radarMarkers', chart: 'radar', marker: true },
  { id: 'histogram', chart: 'histogram' },
  { id: 'pareto', chart: 'pareto' },
  { id: 'waterfall', chart: 'waterfall' },
  { id: 'funnel', chart: 'funnel' },
  { id: 'comboLine', chart: 'column', grouping: 'clustered', combo: 1 },
  { id: 'comboLine2', chart: 'column', grouping: 'clustered', combo: 2 },
];
/** Las familias de «Todos los gráficos», en el orden de Excel. */
export const FAMILIES: readonly { id: string; variants: string[] }[] = [
  { id: 'column', variants: ['columnClustered', 'columnStacked', 'columnPercent'] },
  { id: 'line', variants: ['line', 'lineMarkers', 'lineStacked', 'linePercent'] },
  { id: 'pie', variants: ['pie', 'doughnut'] },
  { id: 'bar', variants: ['barClustered', 'barStacked', 'barPercent'] },
  { id: 'area', variants: ['area', 'areaStacked', 'areaPercent'] },
  { id: 'scatter', variants: ['scatter', 'scatterSmooth', 'scatterLines', 'scatterLinesOnly', 'bubble'] },
  { id: 'radar', variants: ['radar', 'radarMarkers'] },
  { id: 'histogram', variants: ['histogram', 'pareto'] },
  { id: 'waterfall', variants: ['waterfall'] },
  { id: 'funnel', variants: ['funnel'] },
  { id: 'combo', variants: ['comboLine', 'comboLine2'] },
];
export const variantById = (id: string) => VARIANTS.find((v) => v.id === id);
/** Los tipos de un gráfico dinámico (los que Excel permite: sin dispersión, burbujas ni los de Office 2016). */
export const PIVOT_FAMILIES = FAMILIES.filter((f) => ['column', 'line', 'pie', 'bar', 'area', 'radar', 'combo'].includes(f.id));

const NO_LEGEND: ReadonlySet<ChartType> = new Set(['histogram', 'funnel']);
const gapOf = (chart: ChartType, grouping: Grouping) =>
  chart === 'histogram' || chart === 'pareto' ? 0 : chart === 'waterfall' ? 50 : chart === 'funnel' ? 6 : grouping === 'clustered' ? 219 : 150;

/** El gráfico con otro tipo (o subtipo), como «Cambiar tipo de gráfico» de Excel: se conservan los datos, los
 * títulos y los colores; lo que depende del tipo (separación, leyenda del histograma, marcadores…) toma su valor
 * normal. */
export function withVariant(c: ChartFields, v: Variant): ChartFields {
  const grouping = v.grouping ?? 'clustered';
  const legend = NO_LEGEND.has(v.chart) ? 'none' : NO_LEGEND.has(c.chart) && c.legend === 'none' ? 'bottom' : c.legend;
  const xy = v.chart === 'scatter' || v.chart === 'bubble';
  const series = c.series.map((s, i) => {
    const next: ChartSeries = { ...s, type: null, axis2: false };
    if (v.combo && i > 0) {
      next.type = 'line';
      next.axis2 = v.combo === 2;
    }
    if (v.marker !== undefined) next.marker = v.marker;
    if (v.line !== undefined) next.lw = v.line ? (s.lw > 0 ? s.lw : 2.25) : 0;
    else if (s.lw === 0 && !xy) next.lw = 2.25;
    if (v.smooth !== undefined) next.smooth = v.smooth;
    if (!WITH_TRENDS.has(v.chart)) next.trend = null;
    return next;
  });
  return {
    ...c, chart: v.chart, grouping, legend, series,
    gap: gapOf(v.chart, grouping), overlap: grouping === 'clustered' ? (v.chart === 'column' || v.chart === 'bar' ? -27 : 0) : 100,
    labels: v.chart === 'funnel' ? true : c.chart === 'funnel' ? false : c.labels,
    axis_x: { ...c.axis_x, grid: xy ? c.axis_x.grid : false },
  };
}

/** El subtipo de un gráfico (para marcarlo en «Cambiar tipo de gráfico»). */
export function variantOf(c: ChartFields): string {
  const rest = c.series.slice(1);
  if (c.chart === 'column' && rest.length && rest.every((s) => s.type === 'line')) return rest.every((s) => s.axis2) ? 'comboLine2' : 'comboLine';
  const s0 = c.series[0];
  if (c.chart === 'scatter') {
    if (!s0 || s0.lw === 0) return 'scatter';
    return !s0.marker ? 'scatterLinesOnly' : s0.smooth ? 'scatterSmooth' : 'scatterLines';
  }
  if (c.chart === 'line' && c.grouping === 'clustered') return s0?.marker ? 'lineMarkers' : 'line';
  if (c.chart === 'radar') return s0?.marker ? 'radarMarkers' : 'radar';
  const found = VARIANTS.find((v) => v.chart === c.chart && (v.grouping ?? 'clustered') === c.grouping && !v.combo);
  return found?.id ?? VARIANTS.find((v) => v.chart === c.chart)?.id ?? 'columnClustered';
}

/** Un gráfico nuevo con sus series y el subtipo elegido. */
export function newChart(series: ChartSeries[], v: Variant, src: string | null, by: 'col' | 'row'): ChartFields {
  return withVariant({ ...CHART_DEFAULTS, series, src, by, overlap: -27 }, v);
}

/** Un gráfico dinámico nuevo de la tabla dinámica `pivot`. Sus series las arma el servidor con lo que muestra la
 * tabla dinámica (`slots`, cuántas son ahora): aquí solo van sus lugares con lo que pone el subtipo (marcadores, la
 * línea de la combinación), que el servidor conserva por su lugar. */
export function newPivotChart(pivot: string, v: Variant, slots: number): ChartFields {
  const room = Array.from({ length: slots }, (): ChartSeries => ({ ...DEFAULT_SERIES, values: '=#REF!' }));
  return { ...withVariant({ ...CHART_DEFAULTS, series: room, src: null, by: 'col', overlap: -27 }, v), pivot };
}
