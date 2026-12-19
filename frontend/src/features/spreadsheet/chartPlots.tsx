/**
 * Las áreas de trazado de los gráficos (SVG): con ejes (columnas, barras, líneas, áreas, dispersión, burbujas,
 * histograma, Pareto y cascada), circular y anillo, radial y embudo. Los números ya vienen calculados del servidor; aquí
 * solo se reparten en el espacio, como los dibuja Excel. Ver ChartView.tsx para el marco, el título y la leyenda.
 */
import type { ReactNode } from 'react';
import { formatValue } from './model/numfmt';
import type { WorkbookSettings } from './model/types';
import {
  ACCENTS, drawnSeries, niceScale, paletteColor, position, seriesColor, slices, stacked,
  type ChartData, type ChartFields, type ChartSeries, type Scale, type SeriesData,
} from './model/charts';

export type Area = { x: number; y: number; w: number; h: number };
export type PlotText = { increase: string; decrease: string; total: string; trend: (kind: string, series: string) => string };
type Fmt = Pick<WorkbookSettings, 'locale' | 'decimal'>;
export type PlotProps = { chart: ChartFields; data: ChartData; area: Area; settings: Fmt; font: number; color: string };

const AXIS_LINE = '#BFBFBF';
const GRID_LINE = '#D9D9D9';
const charW = (size: number) => size * 0.55;

export function fmtNum(v: number, nf: string | null | undefined, settings: Fmt): string {
  return formatValue({ t: 'n', v }, nf ?? undefined, settings);
}

function clip(text: string, width: number, size: number): string {
  const max = Math.max(1, Math.floor(width / charW(size)));
  return text.length > max ? text.slice(0, Math.max(1, max - 1)) + '…' : text;
}

const visible = (chart: ChartFields, data: ChartData) =>
  drawnSeries(chart).map((i) => ({ spec: chart.series[i]!, d: data.series[i], i })).filter((x): x is { spec: ChartSeries; d: SeriesData; i: number } => !!x.d);

function marker(cx: number, cy: number, color: string, key: string, title: string): ReactNode {
  return <circle key={key} cx={cx} cy={cy} r={3.5} fill={color} stroke="#FFFFFF" strokeWidth={0.75}><title>{title}</title></circle>;
}

function path(points: [number, number][], smooth: boolean): string {
  if (!points.length) return '';
  if (!smooth || points.length < 3) return points.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(' ');
  // Catmull-Rom → Bézier, como la «línea suavizada» de Excel
  let d = `M${points[0]![0].toFixed(2)},${points[0]![1].toFixed(2)}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[i - 1] ?? points[i]!;
    const p1 = points[i]!;
    const p2 = points[i + 1]!;
    const p3 = points[i + 2] ?? p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${c1[0]!.toFixed(2)},${c1[1]!.toFixed(2)} ${c2[0]!.toFixed(2)},${c2[1]!.toFixed(2)} ${p2[0].toFixed(2)},${p2[1].toFixed(2)}`;
  }
  return d;
}

/** Los tramos de una línea: un valor vacío la corta, salvo «unir los puntos» (`span`). */
function runs(points: ([number, number] | null)[], span: boolean): [number, number][][] {
  const out: [number, number][][] = [[]];
  for (const p of points) {
    if (p) out[out.length - 1]!.push(p);
    else if (!span && out[out.length - 1]!.length) out.push([]);
  }
  return out.filter((r) => r.length);
}

// ---- con ejes

type Group = { kind: 'column' | 'bar' | 'line' | 'area'; axis2: boolean; items: { spec: ChartSeries; d: SeriesData; i: number }[] };

export function cartesianLegendKinds(chart: ChartFields, spec: ChartSeries): 'box' | 'line' {
  const kind = chart.chart === 'column' || chart.chart === 'line' || chart.chart === 'area' ? (spec.type ?? chart.chart) : chart.chart;
  return kind === 'line' || ((kind === 'scatter' || kind === 'radar') && spec.lw > 0) ? 'line' : 'box';
}

export function CartesianPlot({ chart, data, area, settings, font, color, text }: PlotProps & { text: PlotText }) {
  const kind = chart.chart;
  const horizontal = kind === 'bar';
  const xy = kind === 'scatter' || kind === 'bubble';
  const series = visible(chart, data);
  const derived = data.derived;
  const first = data.series[0];
  // Categorías
  let cats: string[];
  if (kind === 'histogram' || kind === 'pareto') cats = derived?.cats ?? [];
  else {
    const n = Math.max(0, ...series.map((s) => s.d.values.length));
    cats = Array.from({ length: n }, (_, k) => first?.cats?.[k] ?? String(k + 1));
  }
  const n = cats.length;
  // Grupos (un combinado tiene uno por tipo y eje)
  const groups: Group[] = [];
  if (!xy && kind !== 'histogram' && kind !== 'pareto' && kind !== 'waterfall') {
    for (const s of series) {
      const k = (horizontal ? 'bar' : (s.spec.type ?? kind)) as Group['kind'];
      const g = groups.find((x) => x.kind === k && x.axis2 === s.spec.axis2);
      if (g) g.items.push(s);
      else groups.push({ kind: k, axis2: s.spec.axis2, items: [s] });
    }
  }
  const stackedOf = (g: Group) => chart.grouping !== 'clustered' && g.kind === (horizontal ? 'bar' : kind);
  const stacks = new Map<Group, ReturnType<typeof stacked>>();
  for (const g of groups) if (stackedOf(g)) stacks.set(g, stacked(g.items.map((s) => s.d.values), chart.grouping === 'percent'));
  // Extensión de los valores de cada eje
  const ext = [{ lo: Infinity, hi: -Infinity }, { lo: Infinity, hi: -Infinity }];
  const see = (axis: number, v: number | null | undefined) => {
    if (v == null || !Number.isFinite(v)) return;
    ext[axis]!.lo = Math.min(ext[axis]!.lo, v);
    ext[axis]!.hi = Math.max(ext[axis]!.hi, v);
  };
  for (const g of groups) {
    const st = stacks.get(g);
    if (st) st.forEach((pts) => pts.forEach((p) => { see(g.axis2 ? 1 : 0, p.lo); see(g.axis2 ? 1 : 0, p.hi); }));
    else g.items.forEach((s) => s.d.values.forEach((v) => see(g.axis2 ? 1 : 0, v)));
  }
  if (kind === 'histogram' || kind === 'pareto') (derived?.values ?? []).forEach((v) => see(0, v));
  if (kind === 'waterfall') { (derived?.start ?? []).forEach((v) => see(0, v)); (derived?.end ?? []).forEach((v) => see(0, v)); }
  if (xy) series.forEach((s) => s.d.values.forEach((v) => see(0, v)));
  // Las burbujas ocupan espacio: los ejes se abren un poco para que la más grande quepa (Excel también)
  const pad = (e: { lo: number; hi: number }) => {
    if (kind !== 'bubble' || e.lo === Infinity) return;
    const m = (e.hi - e.lo || Math.abs(e.hi) || 1) * 0.15;
    e.lo -= m;
    e.hi += m;
  };
  pad(ext[0]!);
  series.forEach((s) => s.d.trend?.points.forEach((p) => see(s.spec.axis2 ? 1 : 0, p[1])));
  const percent = chart.grouping === 'percent' && groups.some(stackedOf);
  const zeroAlways = kind !== 'line' && kind !== 'scatter' && kind !== 'bubble';
  const y1 = niceScale(ext[0]!.lo === Infinity ? 0 : ext[0]!.lo, ext[0]!.hi === -Infinity ? 1 : ext[0]!.hi, {
    target: Math.max(2, Math.round((horizontal ? area.w : area.h) / 50)), zero: zeroAlways ? true : undefined, axis: chart.axis_y,
  });
  const hasY2 = kind === 'pareto' || groups.some((g) => g.axis2);
  const y2 = kind === 'pareto'
    ? niceScale(0, 1, { axis: { min: 0, max: 1, major: 0.1 } })
    : niceScale(ext[1]!.lo === Infinity ? 0 : ext[1]!.lo, ext[1]!.hi === -Infinity ? 1 : ext[1]!.hi, { target: Math.max(2, Math.round(area.h / 50)), zero: zeroAlways ? true : undefined, axis: chart.axis_y2 });
  // Eje X numérico (dispersión y burbujas)
  let xs: Scale | null = null;
  if (xy) {
    let lo = Infinity;
    let hi = -Infinity;
    series.forEach((s) => (s.d.x ?? []).forEach((v) => { lo = Math.min(lo, v); hi = Math.max(hi, v); }));
    series.forEach((s) => s.d.trend?.points.forEach((p) => { lo = Math.min(lo, p[0]); hi = Math.max(hi, p[0]); }));
    const e = { lo, hi };
    pad(e);
    ({ lo, hi } = e);
    xs = niceScale(lo === Infinity ? 0 : lo, hi === -Infinity ? 1 : hi, { target: Math.max(2, Math.round(area.w / 70)), axis: chart.axis_x });
  }
  const yFmt = percent ? '0%' : (chart.axis_y.fmt ?? series[0]?.d.fmt ?? null);
  const y2Fmt = kind === 'pareto' ? '0%' : (chart.axis_y2.fmt ?? series.find((s) => s.spec.axis2)?.d.fmt ?? null);
  const xFmt = chart.axis_x.fmt ?? series[0]?.d.x_fmt ?? null;
  const small = font * 0.9;
  // Márgenes para los textos de los ejes
  const valLabels = (s: Scale, nf: string | null) => s.ticks.map((t) => fmtNum(t, nf, settings));
  const y1Labels = chart.axis_y.show ? valLabels(y1, yFmt) : [];
  const y2Labels = hasY2 && chart.axis_y2.show ? valLabels(y2, y2Fmt) : [];
  const widest = (ls: string[]) => Math.max(0, ...ls.map((l) => l.length)) * charW(small);
  const catLabelW = horizontal ? Math.min(area.w * 0.35, widest(cats)) : 0;
  const titleSpace = (t: string) => (t ? font + 6 : 0);
  const left = horizontal
    ? 6 + titleSpace(chart.axis_x.title) + (chart.axis_x.show ? catLabelW + 6 : 0)
    : 6 + titleSpace(chart.axis_y.title) + (y1Labels.length ? widest(y1Labels) + 6 : 0);
  const right = Math.min(area.w * 0.3, 8 + (y2Labels.length ? widest(y2Labels) + 6 : 0) + (hasY2 && chart.axis_y2.title ? font + 6 : 0));
  const bottom = horizontal
    ? 4 + titleSpace(chart.axis_y.title) + (y1Labels.length ? small + 6 : 0)
    : 4 + titleSpace(chart.axis_x.title) + (chart.axis_x.show ? small + 8 : 0);
  const top = 8;
  const plot = { x: area.x + left, y: area.y + top, w: Math.max(10, area.w - left - right), h: Math.max(10, area.h - top - bottom) };
  const out: ReactNode[] = [];
  if (chart.plot_fill) out.push(<rect key="pf" x={plot.x} y={plot.y} width={plot.w} height={plot.h} fill={chart.plot_fill} />);
  // Posiciones
  const slot = (horizontal ? plot.h : plot.w) / Math.max(n, 1);
  const catRev = chart.axis_x.reverse;
  const catCenter = (k: number) => {
    const t = (catRev ? n - 1 - k : k) + 0.5;
    return horizontal ? plot.y + plot.h - t * slot : plot.x + t * slot; // en barras, la primera categoría va abajo (Excel)
  };
  const catAt = (xv: number) => catCenter(xv - 1); // x = 1, 2, 3… (líneas de tendencia en ejes de categorías)
  const valPx = (v: number, axis2 = false) => {
    const s = axis2 ? y2 : y1;
    const t = position(s, s.log ? Math.max(v, s.min) : v, (axis2 ? chart.axis_y2 : chart.axis_y).reverse);
    const tt = Math.max(-0.05, Math.min(1.05, t));
    return horizontal ? plot.x + tt * plot.w : plot.y + plot.h - tt * plot.h;
  };
  const xPx = (v: number) => plot.x + Math.max(-0.05, Math.min(1.05, position(xs!, v, chart.axis_x.reverse))) * plot.w;
  const pt = (k: number, v: number, axis2 = false): [number, number] => (horizontal ? [valPx(v, axis2), catCenter(k)] : [catCenter(k), valPx(v, axis2)]);
  // Cuadrícula y ejes
  const valTicks = (s: Scale, axis2: boolean) => s.ticks.map((t) => ({ t, px: valPx(t, axis2) }));
  if (chart.axis_y.grid) {
    for (const { px } of valTicks(y1, false)) {
      out.push(horizontal
        ? <line key={`g${px}`} x1={px} x2={px} y1={plot.y} y2={plot.y + plot.h} stroke={GRID_LINE} strokeWidth={0.75} />
        : <line key={`g${px}`} x1={plot.x} x2={plot.x + plot.w} y1={px} y2={px} stroke={GRID_LINE} strokeWidth={0.75} />);
    }
  }
  if (chart.axis_x.grid) {
    if (xs) xs.ticks.forEach((t) => out.push(<line key={`gx${t}`} x1={xPx(t)} x2={xPx(t)} y1={plot.y} y2={plot.y + plot.h} stroke={GRID_LINE} strokeWidth={0.75} />));
    else for (let k = 0; k <= n; k++) {
      const p = horizontal ? plot.y + k * slot : plot.x + k * slot;
      out.push(horizontal
        ? <line key={`gx${k}`} x1={plot.x} x2={plot.x + plot.w} y1={p} y2={p} stroke={GRID_LINE} strokeWidth={0.75} />
        : <line key={`gx${k}`} x1={p} x2={p} y1={plot.y} y2={plot.y + plot.h} stroke={GRID_LINE} strokeWidth={0.75} />);
    }
  }
  // Etiquetas del eje de valores
  y1Labels.forEach((label, k) => {
    const px = valPx(y1.ticks[k]!, false);
    out.push(horizontal
      ? <text key={`yl${k}`} x={px} y={plot.y + plot.h + small + 3} fontSize={small} fill={color} textAnchor="middle">{label}</text>
      : <text key={`yl${k}`} x={plot.x - 5} y={px + small * 0.35} fontSize={small} fill={color} textAnchor="end">{label}</text>);
  });
  y2Labels.forEach((label, k) => {
    const px = valPx(y2.ticks[k]!, true);
    out.push(<text key={`y2l${k}`} x={plot.x + plot.w + 5} y={px + small * 0.35} fontSize={small} fill={color} textAnchor="start">{label}</text>);
  });
  // Eje de categorías (o X)
  const baseVal = Math.max(y1.min, Math.min(y1.max, 0));
  const axisAt = y1.log ? (horizontal ? plot.x : plot.y + plot.h) : valPx(baseVal);
  out.push(horizontal
    ? <line key="ax" x1={axisAt} x2={axisAt} y1={plot.y} y2={plot.y + plot.h} stroke={AXIS_LINE} strokeWidth={0.75} />
    : <line key="ax" x1={plot.x} x2={plot.x + plot.w} y1={axisAt} y2={axisAt} stroke={AXIS_LINE} strokeWidth={0.75} />);
  if (chart.axis_x.show) {
    if (xs) {
      xs.ticks.forEach((t, k) => out.push(<text key={`xl${k}`} x={xPx(t)} y={plot.y + plot.h + small + 4} fontSize={small} fill={color} textAnchor="middle">{fmtNum(t, xFmt, settings)}</text>));
    } else if (horizontal) {
      cats.forEach((c, k) => out.push(<text key={`xl${k}`} x={plot.x - 5} y={catCenter(k) + small * 0.35} fontSize={small} fill={color} textAnchor="end">{clip(c, catLabelW, small)}</text>));
    } else {
      const widestCat = Math.max(1, ...cats.map((c) => c.length)) * charW(small);
      const every = Math.max(1, Math.ceil((Math.min(widestCat, 140) + 6) / Math.max(slot, 1)));
      cats.forEach((c, k) => {
        if (k % every) return;
        out.push(<text key={`xl${k}`} x={catCenter(k)} y={plot.y + plot.h + small + 4} fontSize={small} fill={color} textAnchor="middle">{clip(c, slot * every - 4, small)}</text>);
      });
    }
  }
  // Títulos de los ejes
  const vTitle = (t: string, x: number, key: string) => <text key={key} x={x} y={plot.y + plot.h / 2} fontSize={font} fill={color} textAnchor="middle" transform={`rotate(-90 ${x} ${plot.y + plot.h / 2})`}>{t}</text>;
  const hTitle = (t: string, key: string) => <text key={key} x={plot.x + plot.w / 2} y={area.y + area.h - 4} fontSize={font} fill={color} textAnchor="middle">{t}</text>;
  if (horizontal) {
    if (chart.axis_x.title) out.push(vTitle(chart.axis_x.title, area.x + font * 0.8, 'tx'));
    if (chart.axis_y.title) out.push(hTitle(chart.axis_y.title, 'ty'));
  } else {
    if (chart.axis_x.title) out.push(hTitle(chart.axis_x.title, 'tx'));
    if (chart.axis_y.title) out.push(vTitle(chart.axis_y.title, area.x + font * 0.8, 'ty'));
    if (hasY2 && chart.axis_y2.title) out.push(vTitle(chart.axis_y2.title, area.x + area.w - font * 0.4, 'ty2'));
  }
  const labelOf = (s: { spec: ChartSeries }) => s.spec.labels ?? chart.labels;
  const tip = (name: string, cat: string, v: number, nf: string | null) => `${name}${cat ? ` · ${cat}` : ''}: ${fmtNum(v, nf, settings)}`;
  // Series
  const barKinds = groups.filter((g) => g.kind === 'column' || g.kind === 'bar');
  for (const g of barKinds) {
    const st = stacks.get(g);
    const count = st ? 1 : g.items.length;
    const ov = st ? 1 : chart.overlap / 100;
    const bw = slot / (count - (count - 1) * ov + chart.gap / 100);
    g.items.forEach((s, j) => {
      const col = seriesColor(chart, s.i);
      // En barras la primera serie queda abajo de su grupo, junto al eje (como Excel).
      const offset = st ? 0 : (horizontal ? count - 1 - j : j) * bw * (1 - ov);
      const span = bw * (count - (count - 1) * ov);
      s.d.values.forEach((v, k) => {
        if (v == null && !st) return;
        const lo = st ? st[j]![k]!.lo : Math.min(0, v!);
        const hi = st ? st[j]![k]!.hi : Math.max(0, v!);
        if (st && lo === hi) return;
        const a = valPx(lo, g.axis2);
        const b = valPx(hi, g.axis2);
        const c0 = catCenter(k) - span / 2 + offset;
        const rect = horizontal
          ? { x: Math.min(a, b), y: c0, width: Math.abs(b - a), height: bw }
          : { x: c0, y: Math.min(a, b), width: bw, height: Math.abs(b - a) };
        const title = tip(s.d.name, cats[k] ?? '', v ?? 0, percent ? null : s.d.fmt);
        out.push(<rect key={`b${s.i}-${k}`} {...rect} fill={col}><title>{title}</title></rect>);
        if (labelOf(s) && v != null) {
          const label = percent ? fmtNum(hi - lo, '0%', settings) : fmtNum(v, s.d.fmt, settings);
          const lx = horizontal ? (st ? (a + b) / 2 : Math.max(a, b) + 3) : rect.x + bw / 2;
          const ly = horizontal ? rect.y + bw / 2 + small * 0.35 : st ? (a + b) / 2 + small * 0.35 : Math.min(a, b) - 3;
          out.push(<text key={`bl${s.i}-${k}`} x={lx} y={ly} fontSize={small} fill={st ? '#FFFFFF' : color} textAnchor={horizontal && !st ? 'start' : 'middle'}>{label}</text>);
        }
      });
    });
  }
  for (const g of groups.filter((x) => x.kind === 'area')) {
    const st = stacks.get(g);
    g.items.forEach((s, j) => {
      const col = seriesColor(chart, s.i);
      const top: [number, number][] = s.d.values.map((v, k) => pt(k, st ? st[j]![k]!.hi : (v ?? 0), g.axis2));
      const base: [number, number][] = s.d.values.map((_, k) => pt(k, st ? st[j]![k]!.lo : Math.max(y1.min, Math.min(0, y1.max)), g.axis2)).reverse();
      if (!top.length) return;
      out.push(<path key={`a${s.i}`} d={`${path(top, false)} ${base.map((p) => `L${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(' ')} Z`} fill={col} fillOpacity={0.85}><title>{s.d.name}</title></path>);
    });
  }
  for (const g of groups.filter((x) => x.kind === 'line')) {
    const st = stacks.get(g);
    g.items.forEach((s, j) => {
      const col = seriesColor(chart, s.i);
      const pts = s.d.values.map((v, k) => (v == null && !st ? null : pt(k, st ? st[j]![k]!.hi : v!, g.axis2)));
      if (s.spec.lw > 0) runs(pts, chart.blanks === 'span').forEach((r, q) => out.push(<path key={`l${s.i}-${q}`} d={path(r, s.spec.smooth)} fill="none" stroke={col} strokeWidth={(s.spec.lw * 4) / 3} strokeLinejoin="round" strokeLinecap="round" />));
      pts.forEach((p, k) => {
        if (!p) return;
        const v = s.d.values[k] ?? 0;
        if (s.spec.marker || s.spec.lw === 0) out.push(marker(p[0], p[1], col, `m${s.i}-${k}`, tip(s.d.name, cats[k] ?? '', v, s.d.fmt)));
        else out.push(<circle key={`h${s.i}-${k}`} cx={p[0]} cy={p[1]} r={4} fill="transparent"><title>{tip(s.d.name, cats[k] ?? '', v, s.d.fmt)}</title></circle>);
        if (labelOf(s)) out.push(<text key={`ll${s.i}-${k}`} x={p[0]} y={p[1] - 6} fontSize={small} fill={color} textAnchor="middle">{fmtNum(v, s.d.fmt, settings)}</text>);
      });
    });
  }
  if (xy && xs) {
    const sizeOf = (s: (typeof series)[number], k: number) => (s.d.sizes ? s.d.sizes[k] : 1);
    const sizes = series.flatMap((s) => s.d.values.map((_, k) => sizeOf(s, k)).filter((v): v is number => v != null && v > 0));
    const maxSize = Math.max(1, ...sizes);
    const maxR = Math.min(plot.w, plot.h) / 8;
    series.forEach((s) => {
      const col = seriesColor(chart, s.i);
      const pts = s.d.values.map((v, k) => (v == null || s.d.x?.[k] == null ? null : ([xPx(s.d.x[k]!), valPx(v)] as [number, number])));
      if (kind === 'scatter' && s.spec.lw > 0) runs(pts, chart.blanks === 'span').forEach((r, q) => out.push(<path key={`sl${s.i}-${q}`} d={path(r, s.spec.smooth)} fill="none" stroke={col} strokeWidth={(s.spec.lw * 4) / 3} />));
      pts.forEach((p, k) => {
        if (!p) return;
        const title = `${s.d.name}: (${fmtNum(s.d.x![k]!, xFmt, settings)}; ${fmtNum(s.d.values[k]!, s.d.fmt, settings)})`;
        if (kind === 'bubble') {
          const size = sizeOf(s, k);
          if (size == null || size <= 0) return;
          out.push(<circle key={`bb${s.i}-${k}`} cx={p[0]} cy={p[1]} r={Math.sqrt(size / maxSize) * maxR} fill={col} fillOpacity={0.75} stroke={col}><title>{title}</title></circle>);
        } else if (s.spec.marker || s.spec.lw === 0) out.push(marker(p[0], p[1], col, `sm${s.i}-${k}`, title));
        if (labelOf(s)) out.push(<text key={`sll${s.i}-${k}`} x={p[0]} y={p[1] - 6} fontSize={small} fill={color} textAnchor="middle">{fmtNum(s.d.values[k]!, s.d.fmt, settings)}</text>);
      });
    });
  }
  if ((kind === 'histogram' || kind === 'pareto') && derived?.values) {
    const col = seriesColor(chart, 0);
    const bw = slot / (1 + chart.gap / 100);
    derived.values.forEach((v, k) => {
      const a = valPx(0);
      const b = valPx(v);
      out.push(<rect key={`h${k}`} x={catCenter(k) - bw / 2} y={Math.min(a, b)} width={bw} height={Math.abs(b - a)} fill={col}><title>{`${cats[k] ?? ''}: ${fmtNum(v, null, settings)}`}</title></rect>);
      if (chart.labels) out.push(<text key={`hl${k}`} x={catCenter(k)} y={Math.min(a, b) - 3} fontSize={small} fill={color} textAnchor="middle">{fmtNum(v, null, settings)}</text>);
    });
    if (kind === 'pareto' && derived.cum) {
      const line = paletteColor(chart.palette, 1);
      const pts = derived.cum.map((v, k) => [catCenter(k), valPx(v, true)] as [number, number]);
      out.push(<path key="pc" d={path(pts, false)} fill="none" stroke={line} strokeWidth={2.25 * 4 / 3} />);
      pts.forEach((p, k) => out.push(marker(p[0], p[1], line, `pm${k}`, `${cats[k] ?? ''}: ${fmtNum(derived.cum![k]!, '0%', settings)}`)));
    }
  }
  if (kind === 'waterfall' && derived?.start && derived.end && first) {
    const totals = new Set(chart.totals);
    const bw = slot / (1 + Math.min(chart.gap, 150) / 100);
    derived.start.forEach((a0, k) => {
      const b0 = derived.end![k]!;
      const v = first.values[k] ?? 0;
      const fill = totals.has(k) ? ACCENTS[2] : v >= 0 ? ACCENTS[0] : ACCENTS[1];
      const a = valPx(a0);
      const b = valPx(b0);
      const x = catCenter(k) - bw / 2;
      out.push(<rect key={`w${k}`} x={x} y={Math.min(a, b)} width={bw} height={Math.max(0.5, Math.abs(b - a))} fill={fill}><title>{`${cats[k] ?? ''}: ${fmtNum(v, first.fmt, settings)}`}</title></rect>);
      if (k + 1 < derived.start!.length) out.push(<line key={`wc${k}`} x1={x + bw} x2={catCenter(k + 1) - bw / 2} y1={b} y2={b} stroke={AXIS_LINE} strokeWidth={0.75} />);
      if (chart.labels) out.push(<text key={`wl${k}`} x={catCenter(k)} y={Math.min(a, b) - 3} fontSize={small} fill={color} textAnchor="middle">{fmtNum(v, first.fmt, settings)}</text>);
    });
  }
  // Líneas de tendencia
  series.forEach((s) => {
    const tr = s.d.trend;
    if (!tr || !s.spec.trend || !tr.points.length) return;
    const col = s.spec.trend.color ?? seriesColor(chart, s.i);
    const pts = tr.points.map(([x, y]) => (xy ? [xPx(x), valPx(y)] : horizontal ? [valPx(y, s.spec.axis2), catCenter(x - 1)] : [catAt(x), valPx(y, s.spec.axis2)]) as [number, number]);
    out.push(<path key={`t${s.i}`} d={path(pts, s.spec.trend.kind !== 'linear' && s.spec.trend.kind !== 'movavg')} fill="none" stroke={col} strokeWidth={1.5} strokeDasharray="4 3"><title>{text.trend(s.spec.trend.kind, s.d.name)}</title></path>);
    const lines = [s.spec.trend.eq && tr.eq ? tr.eq : '', s.spec.trend.r2 && tr.r2 != null ? `R² = ${fmtNum(tr.r2, '0.0000', settings)}` : ''].filter(Boolean);
    const end = pts[pts.length - 1]!;
    lines.forEach((l, q) => out.push(<text key={`te${s.i}-${q}`} x={Math.min(end[0], plot.x + plot.w) - 2} y={Math.max(plot.y + small, end[1] - 6 - (lines.length - 1 - q) * (small + 2))} fontSize={small} fill={color} textAnchor="end" data-trend-label="">{l}</text>));
  });
  return <g className="rc-chart__plot">{out}</g>;
}

// ---- circular y anillo

export function PiePlot({ chart, data, area, settings, font, color }: PlotProps) {
  const series = visible(chart, data);
  const out: ReactNode[] = [];
  const cx = area.x + area.w / 2;
  const cy = area.y + area.h / 2;
  const r = Math.max(4, Math.min(area.w, area.h) / 2 - 6);
  const rings = chart.chart === 'doughnut' ? series : series.slice(0, 1);
  const inner = chart.chart === 'doughnut' ? (r * chart.hole) / 100 : 0;
  const ringW = (r - inner) / Math.max(rings.length, 1);
  const small = font * 0.9;
  const arc = (r0: number, r1: number, a0: number, a1: number) => {
    const p = (rad: number, a: number) => [cx + rad * Math.sin(a), cy - rad * Math.cos(a)];
    if (a1 - a0 >= Math.PI * 2 - 1e-9) a1 = a0 + Math.PI * 2 - 1e-4;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const [x0, y0] = p(r1, a0);
    const [x1, y1] = p(r1, a1);
    if (r0 <= 0) return `M${cx},${cy} L${x0},${y0} A${r1},${r1} 0 ${large} 1 ${x1},${y1} Z`;
    const [x2, y2] = p(r0, a1);
    const [x3, y3] = p(r0, a0);
    return `M${x0},${y0} A${r1},${r1} 0 ${large} 1 ${x1},${y1} L${x2},${y2} A${r0},${r0} 0 ${large} 0 ${x3},${y3} Z`;
  };
  rings.forEach((s, ring) => {
    const r0 = inner + ring * ringW;
    const r1 = r0 + ringW;
    const parts = slices(s.d.values);
    parts.forEach((p, k) => {
      if (p.share <= 0) return;
      const fill = paletteColor(chart.palette, k, parts.length);
      const v = s.d.values[k] ?? 0;
      const cat = s.d.cats?.[k] ?? String(k + 1);
      out.push(<path key={`p${ring}-${k}`} d={arc(r0, r1, p.a0, p.a1)} fill={fill} stroke="#FFFFFF" strokeWidth={1}><title>{`${cat}: ${fmtNum(v, s.d.fmt, settings)} (${fmtNum(p.share, '0%', settings)})`}</title></path>);
      if (s.spec.labels ?? chart.labels) {
        const mid = (p.a0 + p.a1) / 2;
        const rad = r0 > 0 ? (r0 + r1) / 2 : r1 * 0.65;
        out.push(<text key={`pl${ring}-${k}`} x={cx + rad * Math.sin(mid)} y={cy - rad * Math.cos(mid) + small * 0.35} fontSize={small} fill="#FFFFFF" textAnchor="middle">{fmtNum(p.share, '0%', settings)}</text>);
      }
    });
  });
  void color;
  return <g className="rc-chart__plot">{out}</g>;
}

// ---- radial

export function RadarPlot({ chart, data, area, settings, font, color }: PlotProps) {
  const series = visible(chart, data);
  const first = data.series[0];
  const n = Math.max(0, ...series.map((s) => s.d.values.length));
  const cats = Array.from({ length: n }, (_, k) => first?.cats?.[k] ?? String(k + 1));
  const small = font * 0.9;
  const cx = area.x + area.w / 2;
  const cy = area.y + area.h / 2;
  const r = Math.max(4, Math.min(area.w / 2 - 40, area.h / 2 - small - 10));
  let hi = 0;
  let lo = 0;
  series.forEach((s) => s.d.values.forEach((v) => { if (v != null) { hi = Math.max(hi, v); lo = Math.min(lo, v); } }));
  const scale = niceScale(lo, hi || 1, { target: 4, zero: true, axis: chart.axis_y });
  const at = (k: number, v: number): [number, number] => {
    const a = (k / Math.max(n, 1)) * Math.PI * 2;
    const t = Math.max(0, Math.min(1, position(scale, v)));
    return [cx + r * t * Math.sin(a), cy - r * t * Math.cos(a)];
  };
  const out: ReactNode[] = [];
  scale.ticks.forEach((t, q) => {
    if (n < 3) return;
    const ring = Array.from({ length: n }, (_, k) => at(k, t));
    out.push(<path key={`rg${q}`} d={path(ring, false) + ' Z'} fill="none" stroke={GRID_LINE} strokeWidth={0.75} />);
    if (chart.axis_y.show) out.push(<text key={`rl${q}`} x={cx - 4} y={at(0, t)[1] + small * 0.35} fontSize={small * 0.9} fill={color} textAnchor="end">{fmtNum(t, chart.axis_y.fmt ?? series[0]?.d.fmt, settings)}</text>);
  });
  for (let k = 0; k < n; k++) {
    const [x, y] = at(k, scale.max);
    out.push(<line key={`rs${k}`} x1={cx} y1={cy} x2={x} y2={y} stroke={GRID_LINE} strokeWidth={0.75} />);
    const a = (k / n) * Math.PI * 2;
    const lx = cx + (r + 8) * Math.sin(a);
    const ly = cy - (r + 8) * Math.cos(a);
    // Arriba y abajo la etiqueta queda fuera del círculo entero (su línea base sobre él o debajo de él)
    const cos = Math.cos(a);
    const top = cos > 0.8 ? ly - 2 : cos < -0.8 ? ly + small * 0.8 : ly + small * 0.35;
    out.push(<text key={`rc${k}`} x={lx} y={top} fontSize={small} fill={color} textAnchor={Math.abs(Math.sin(a)) < 0.2 ? 'middle' : Math.sin(a) > 0 ? 'start' : 'end'}>{clip(cats[k]!, 80, small)}</text>);
  }
  series.forEach((s) => {
    const col = seriesColor(chart, s.i);
    const pts = s.d.values.map((v, k) => at(k, v ?? 0));
    if (pts.length > 1 && s.spec.lw > 0) out.push(<path key={`rp${s.i}`} d={path(pts, false) + ' Z'} fill="none" stroke={col} strokeWidth={(s.spec.lw * 4) / 3} />);
    pts.forEach((p, k) => out.push(s.spec.marker || s.spec.lw === 0
      ? marker(p[0], p[1], col, `rm${s.i}-${k}`, `${s.d.name} · ${cats[k]}: ${fmtNum(s.d.values[k] ?? 0, s.d.fmt, settings)}`)
      : <circle key={`rh${s.i}-${k}`} cx={p[0]} cy={p[1]} r={4} fill="transparent"><title>{`${s.d.name} · ${cats[k]}: ${fmtNum(s.d.values[k] ?? 0, s.d.fmt, settings)}`}</title></circle>));
  });
  return <g className="rc-chart__plot">{out}</g>;
}

// ---- embudo

export function FunnelPlot({ chart, data, area, settings, font, color }: PlotProps) {
  const s = visible(chart, data)[0];
  if (!s) return null;
  const small = font * 0.9;
  const cats = s.d.values.map((_, k) => s.d.cats?.[k] ?? String(k + 1));
  const labelW = Math.min(area.w * 0.3, Math.max(0, ...cats.map((c) => c.length)) * charW(small) + 8);
  const plot = { x: area.x + labelW, y: area.y + 4, w: Math.max(10, area.w - labelW - 6), h: Math.max(10, area.h - 8) };
  const n = s.d.values.length;
  const slot = plot.h / Math.max(n, 1);
  const bh = slot / (1 + chart.gap / 400);
  const max = Math.max(1e-9, ...s.d.values.map((v) => Math.abs(v ?? 0)));
  const col = seriesColor(chart, s.i);
  const out: ReactNode[] = [];
  s.d.values.forEach((v, k) => {
    const w = (Math.abs(v ?? 0) / max) * plot.w;
    const y = plot.y + k * slot + (slot - bh) / 2;
    const x = plot.x + (plot.w - w) / 2;
    out.push(<rect key={`f${k}`} x={x} y={y} width={Math.max(0.5, w)} height={bh} fill={col}><title>{`${cats[k]}: ${fmtNum(v ?? 0, s.d.fmt, settings)}`}</title></rect>);
    out.push(<text key={`fc${k}`} x={plot.x - 6} y={y + bh / 2 + small * 0.35} fontSize={small} fill={color} textAnchor="end">{clip(cats[k]!, labelW - 8, small)}</text>);
    if (s.spec.labels ?? chart.labels) out.push(<text key={`fl${k}`} x={plot.x + plot.w / 2} y={y + bh / 2 + small * 0.35} fontSize={small} fill="#FFFFFF" textAnchor="middle">{v == null ? '' : fmtNum(v, s.d.fmt, settings)}</text>);
  });
  return <g className="rc-chart__plot">{out}</g>;
}
