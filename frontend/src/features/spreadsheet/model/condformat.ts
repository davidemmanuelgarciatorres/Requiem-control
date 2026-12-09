import type { BorderSide, CellStyle, Rect, SheetMeta } from './types';

/**
 * Formato condicional (Inicio → Formato condicional), como Excel. Las reglas viven en el servidor, que es quien calcula
 * cómo se ve cada celda: aquí se leen las reglas de la hoja, se arman las reglas rápidas de los menús y se dibuja lo
 * que manda el servidor (el formato que se suma al de la celda, la barra de datos y el icono). Ver
 * backend/app/sheets/condformat.py.
 */

export type CfType =
  | 'cell' | 'text' | 'date' | 'blanks' | 'no_blanks' | 'errors' | 'no_errors' | 'duplicate' | 'unique' | 'top' | 'average' | 'formula'
  | 'scale' | 'bar' | 'icons';
export type CfCellOp = 'between' | 'not_between' | 'eq' | 'ne' | 'gt' | 'lt' | 'ge' | 'le';
export type CfTextOp = 'contains' | 'not_contains' | 'begins' | 'ends';
export type CfPeriod = 'yesterday' | 'today' | 'tomorrow' | 'last_7_days' | 'last_week' | 'this_week' | 'next_week' | 'last_month' | 'this_month' | 'next_month';
export type PointKind = 'auto' | 'min' | 'max' | 'num' | 'percent' | 'percentile' | 'formula';
export type ThresholdKind = 'num' | 'percent' | 'percentile' | 'formula';
export type IconSetName =
  | '3Arrows' | '3ArrowsGray' | '3Flags' | '3TrafficLights1' | '3TrafficLights2' | '3Signs' | '3Symbols' | '3Symbols2' | '3Stars' | '3Triangles'
  | '4Arrows' | '4ArrowsGray' | '4RedToBlack' | '4Rating' | '4TrafficLights' | '5Arrows' | '5ArrowsGray' | '5Rating' | '5Quarters' | '5Boxes';

/** El formato que aplica una regla: como en Excel, sin fuente ni tamaño. `false` quita lo que tenga la celda. */
export type CondStyle = {
  b?: boolean; i?: boolean; u?: 'single' | 'double'; s?: boolean; fc?: string; bg?: string; nf?: string;
  bt?: BorderSide; bb?: BorderSide; bl?: BorderSide; br?: BorderSide;
};
/** Un punto de una escala de color o un extremo de una barra de datos. */
export type CfPoint = { kind: PointKind; value?: string | null; color?: string | null };
export type CfBar = {
  color: string; gradient: boolean; negative: string; axis: 'auto' | 'middle' | 'none'; show_value: boolean; low: CfPoint; high: CfPoint;
};
/** Desde dónde se muestra un icono (los umbrales van de menor a mayor; el primer icono queda por debajo del primero). */
export type CfThreshold = { kind: ThresholdKind; value: string; gte: boolean };
export type CfIcons = { set: IconSetName; points: CfThreshold[]; reverse: boolean; show_value: boolean };

/** Lo que se elige en «Nueva regla de formato». */
export type CfSpec = {
  type: CfType;
  op?: CfCellOp | CfTextOp | null;
  /** Valor o fórmula (con «=», escrita desde la celda activa). */
  f1?: string | null;
  f2?: string | null;
  period?: CfPeriod | null;
  rank?: number | null;
  percent?: boolean;
  bottom?: boolean;
  below?: boolean;
  equal?: boolean;
  std_dev?: number;
  style?: CondStyle | null;
  /** «Detener si es verdad». */
  stop?: boolean;
  scale?: CfPoint[] | null;
  bar?: CfBar | null;
  icons?: CfIcons | null;
};
/** Una regla de la hoja: su identificador, lo que hace y dónde vale ([fila, columna, fila final, columna final]). */
export type CfRule = CfSpec & { id: string; ranges: [number, number, number, number][] };

export type CfBarMark = { x0: number; x1: number; c: string; g: boolean; ax?: number };
/** Cómo se ve una celda con el formato condicional (lo calcula el servidor). `hide`: «Mostrar solo la barra/el icono». */
export type CfMark = { r: number; c: number; s?: CondStyle; bar?: CfBarMark; icon?: { set: IconSetName; i: number }; hide?: boolean };

export const CELL_OPS: readonly CfCellOp[] = ['between', 'not_between', 'eq', 'ne', 'gt', 'lt', 'ge', 'le'];
export const TEXT_OPS: readonly CfTextOp[] = ['contains', 'not_contains', 'begins', 'ends'];
export const PERIODS: readonly CfPeriod[] = [
  'yesterday', 'today', 'tomorrow', 'last_7_days', 'last_week', 'this_week', 'next_week', 'last_month', 'this_month', 'next_month',
];
export const twoValues = (op: CfSpec['op']) => op === 'between' || op === 'not_between';

/** Tipos que dan formato (relleno, fuente, bordes…); el resto dibuja escalas, barras o iconos. */
export const STYLE_TYPES: ReadonlySet<CfType> = new Set([
  'cell', 'text', 'date', 'blanks', 'no_blanks', 'errors', 'no_errors', 'duplicate', 'unique', 'top', 'average', 'formula',
]);

/** Los conjuntos de iconos agrupados como en la galería de Excel (direccionales, formas, indicadores y valoraciones). */
export const ICON_GROUPS: readonly { id: 'directional' | 'shapes' | 'indicators' | 'ratings'; sets: readonly IconSetName[] }[] = [
  { id: 'directional', sets: ['3Arrows', '3ArrowsGray', '3Triangles', '4Arrows', '4ArrowsGray', '5Arrows', '5ArrowsGray'] },
  { id: 'shapes', sets: ['3TrafficLights1', '3TrafficLights2', '3Signs', '4TrafficLights', '4RedToBlack'] },
  { id: 'indicators', sets: ['3Symbols', '3Symbols2', '3Flags'] },
  { id: 'ratings', sets: ['3Stars', '4Rating', '5Rating', '5Quarters', '5Boxes'] },
];
export const ICON_SETS: readonly IconSetName[] = ICON_GROUPS.flatMap((g) => g.sets);
export const iconCount = (set: IconSetName) => Number(set[0]);

/** Umbrales iniciales de un conjunto de iconos (como Excel: partes iguales en porcentaje). */
export function defaultThresholds(set: IconSetName): CfThreshold[] {
  const n = iconCount(set);
  return Array.from({ length: n - 1 }, (_, i) => ({ kind: 'percent', value: String(Math.round(((i + 1) * 100) / n)), gte: true }));
}

/** Formatos rápidos de «Resaltar reglas de celdas» (el texto rojo es más claro que el de Excel: la hoja es oscura). */
const RED_LINE: BorderSide = { s: 'thin', c: '#E5484D' };
export const STYLE_PRESETS = [
  { id: 'redFill', style: { bg: '#FFC7CE', fc: '#9C0006' } },
  { id: 'yellowFill', style: { bg: '#FFEB9C', fc: '#9C5700' } },
  { id: 'greenFill', style: { bg: '#C6EFCE', fc: '#006100' } },
  { id: 'lightRedFill', style: { bg: '#FFC7CE' } },
  { id: 'redText', style: { fc: '#E5484D' } },
  { id: 'redBorder', style: { bt: RED_LINE, bb: RED_LINE, bl: RED_LINE, br: RED_LINE } },
] as const satisfies readonly { id: string; style: CondStyle }[];
export type StylePresetId = (typeof STYLE_PRESETS)[number]['id'];

/** Escalas de color de la galería: los colores van del valor más alto al más bajo (como sus nombres en Excel). */
export const COLOR_SCALES = [
  { id: 'gyr', colors: ['#63BE7B', '#FFEB84', '#F8696B'] },
  { id: 'ryg', colors: ['#F8696B', '#FFEB84', '#63BE7B'] },
  { id: 'gwr', colors: ['#63BE7B', '#FCFCFF', '#F8696B'] },
  { id: 'rwg', colors: ['#F8696B', '#FCFCFF', '#63BE7B'] },
  { id: 'bwr', colors: ['#5A8AC6', '#FCFCFF', '#F8696B'] },
  { id: 'rwb', colors: ['#F8696B', '#FCFCFF', '#5A8AC6'] },
  { id: 'wr', colors: ['#FCFCFF', '#F8696B'] },
  { id: 'rw', colors: ['#F8696B', '#FCFCFF'] },
  { id: 'gw', colors: ['#63BE7B', '#FCFCFF'] },
  { id: 'wg', colors: ['#FCFCFF', '#63BE7B'] },
  { id: 'gy', colors: ['#63BE7B', '#FFEF9C'] },
  { id: 'yg', colors: ['#FFEF9C', '#63BE7B'] },
] as const;

export const BAR_COLORS = [
  { id: 'blue', color: '#638EC6' }, { id: 'green', color: '#63C384' }, { id: 'red', color: '#FF555A' },
  { id: 'orange', color: '#FFB628' }, { id: 'lightBlue', color: '#008AEF' }, { id: 'purple', color: '#D6007B' },
] as const;

export const DEFAULT_BAR: CfBar = {
  color: '#638EC6', gradient: true, negative: '#FF0000', axis: 'auto', show_value: true, low: { kind: 'auto' }, high: { kind: 'auto' },
};

/** Escala de la galería (colores del más alto al más bajo): mínimo, percentil 50 (en las de tres colores) y máximo. */
export function scaleSpec(colors: readonly string[]): CfSpec {
  const [hi, mid, lo] = colors.length === 3 ? colors : [colors[0], null, colors[1]];
  const scale: CfPoint[] = [{ kind: 'min', color: lo ?? null }];
  if (mid) scale.push({ kind: 'percentile', value: '50', color: mid });
  scale.push({ kind: 'max', color: hi ?? null });
  return { type: 'scale', scale };
}
export const barSpec = (color: string, gradient: boolean): CfSpec => ({ type: 'bar', bar: { ...DEFAULT_BAR, color, gradient } });
export const iconSpec = (set: IconSetName): CfSpec => ({
  type: 'icons', icons: { set, points: defaultThresholds(set), reverse: false, show_value: true },
});

/** Regla vacía de cada tipo (lo que muestra «Nueva regla» al elegirlo). */
export function blankSpec(type: CfType): CfSpec {
  switch (type) {
    case 'cell': return { type, op: 'between', f1: '', f2: '', style: null };
    case 'text': return { type, op: 'contains', f1: '', style: null };
    case 'date': return { type, period: 'yesterday', style: null };
    case 'top': return { type, rank: 10, percent: false, bottom: false, style: null };
    case 'average': return { type, below: false, equal: false, std_dev: 0, style: null };
    case 'formula': return { type, f1: '', style: null };
    case 'scale': return scaleSpec(COLOR_SCALES[0].colors);
    case 'bar': return { type, bar: { ...DEFAULT_BAR } };
    case 'icons': return iconSpec('3TrafficLights1');
    default: return { type, style: null };
  }
}

export const rulesOf = (sheet: SheetMeta | undefined): CfRule[] => sheet?.cond_formats ?? [];
export const ruleRects = (rule: { ranges: [number, number, number, number][] }): Rect[] =>
  rule.ranges.map(([r0, c0, r1, c1]) => ({ r0, c0, r1, c1 }));
const overlaps = (a: Rect, b: Rect) => a.r0 <= b.r1 && b.r0 <= a.r1 && a.c0 <= b.c1 && b.c0 <= a.c1;
/** Las reglas que tocan un rango (Administrar reglas → «Selección actual»). */
export const rulesIn = (rules: readonly CfRule[], rect: Rect) => rules.filter((x) => ruleRects(x).some((y) => overlaps(y, rect)));

/** El formato de la celda con lo que suma el formato condicional (lo de la regla gana; `false` quita). */
export function markedStyle(base: CellStyle | null, mark: CondStyle | undefined): CellStyle | null {
  if (!mark) return base;
  return { ...base, ...mark };
}

/** Solo lo que se elige en el diálogo (sin identificador ni rangos). */
export function specOf(rule: CfRule): CfSpec {
  const out: CfSpec & Partial<Pick<CfRule, 'id' | 'ranges'>> = { ...rule };
  delete out.id;
  delete out.ranges;
  return out;
}

/** «Por encima o por debajo del promedio»: las opciones del cuadro (como Excel) y lo que guarda cada una. */
export const AVERAGE_OPTIONS = [
  ['above', false, false, 0], ['below', true, false, 0], ['eqAbove', false, true, 0], ['eqBelow', true, true, 0],
  ['std1Above', false, false, 1], ['std2Above', false, false, 2], ['std3Above', false, false, 3],
  ['std1Below', true, false, 1], ['std2Below', true, false, 2], ['std3Below', true, false, 3],
] as const;
export type AverageOption = (typeof AVERAGE_OPTIONS)[number][0];
export function averageOption(v: CfSpec): AverageOption {
  const found = AVERAGE_OPTIONS.find(([, below, equal, std]) => below === !!v.below && std === (v.std_dev ?? 0) && (std > 0 || equal === !!v.equal));
  return found?.[0] ?? 'above';
}
export function averagePatch(id: AverageOption): Pick<CfSpec, 'below' | 'equal' | 'std_dev'> {
  const [, below, equal, std] = AVERAGE_OPTIONS.find((x) => x[0] === id) ?? AVERAGE_OPTIONS[0];
  return { below, equal, std_dev: std };
}

/** Tipos de punto que necesitan un valor escrito. */
export const needsValue = (kind: PointKind) => kind !== 'auto' && kind !== 'min' && kind !== 'max';
const filled = (x: string | null | undefined) => !!x && !!x.trim();

/** El primer dato que falta (para avisarlo junto al campo antes de enviar); null si está todo. */
export function missingField(v: CfSpec): 'f1' | 'f2' | 'rank' | 'scale' | 'bar' | 'icons' | null {
  switch (v.type) {
    case 'cell':
      if (!filled(v.f1)) return 'f1';
      return twoValues(v.op) && !filled(v.f2) ? 'f2' : null;
    case 'text': return filled(v.f1) ? null : 'f1';
    case 'formula': return filled(v.f1) ? null : 'f1';
    case 'top': return v.rank && v.rank > 0 ? null : 'rank';
    case 'scale': return (v.scale ?? []).some((x) => needsValue(x.kind) && !filled(x.value)) ? 'scale' : null;
    case 'bar': return [v.bar?.low, v.bar?.high].some((x) => x && needsValue(x.kind) && !filled(x.value)) ? 'bar' : null;
    case 'icons': return (v.icons?.points ?? []).some((x) => !filled(x.value)) ? 'icons' : null;
    default: return null;
  }
}

/** Como lo manda «Aceptar»: solo los datos que usa el tipo de regla (el servidor vuelve a revisar todo). */
export function cleanSpec(v: CfSpec): CfSpec {
  const out: CfSpec = { type: v.type };
  if (STYLE_TYPES.has(v.type)) {
    out.style = v.style && Object.keys(v.style).length ? v.style : null;
    out.stop = !!v.stop;
  }
  switch (v.type) {
    case 'cell':
      out.op = v.op ?? 'gt';
      out.f1 = v.f1?.trim() ?? '';
      if (twoValues(out.op)) out.f2 = v.f2?.trim() ?? '';
      break;
    case 'text':
      out.op = v.op ?? 'contains';
      out.f1 = v.f1 ?? '';
      break;
    case 'date': out.period = v.period ?? 'today'; break;
    case 'top': Object.assign(out, { rank: v.rank, percent: !!v.percent, bottom: !!v.bottom }); break;
    case 'average': Object.assign(out, { below: !!v.below, equal: !!v.equal && !v.std_dev, std_dev: v.std_dev ?? 0 }); break;
    case 'formula': out.f1 = v.f1?.trim() ?? ''; break;
    case 'scale': out.scale = v.scale ?? null; break;
    case 'bar': out.bar = v.bar ?? { ...DEFAULT_BAR }; break;
    case 'icons': out.icons = v.icons ?? null; break;
    default: break;
  }
  return out;
}

/** Escala de 2 o de 3 colores: al cambiar se agrega (o quita) el punto medio, como Excel. */
export function withScaleSize(points: readonly CfPoint[], size: 2 | 3): CfPoint[] {
  const first = points[0] ?? { kind: 'min', color: '#F8696B' };
  const last = points[points.length - 1] ?? { kind: 'max', color: '#63BE7B' };
  if (size === 2) return [first, last];
  const mid = points.length === 3 && points[1] ? points[1] : { kind: 'percentile' as const, value: '50', color: '#FFEB84' };
  return [first, mid, last];
}

/** «Se aplica a»: los rangos como se escriben (A1:B5, D1:D9). */
export function rangesText(ranges: readonly (readonly [number, number, number, number])[], label: (r: Rect) => string): string {
  return ranges.map(([r0, c0, r1, c1]) => label({ r0, c0, r1, c1 })).join(', ');
}
