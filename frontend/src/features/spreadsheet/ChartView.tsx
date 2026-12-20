/**
 * Un gráfico dibujado en SVG: el marco (relleno y borde), el título, la leyenda y el área de trazado de su tipo
 * (`chartPlots.tsx`). Se dibuja al 100 % (`viewBox` del tamaño del objeto) y el navegador lo escala con el zoom. Sin
 * datos todavía (o mientras llegan) se ve el marco con su título.
 */
import type { ReactNode } from 'react';
import { CartesianPlot, FunnelPlot, PiePlot, RadarPlot, cartesianLegendKinds, type Area, type PlotText } from './chartPlots';
import { ACCENTS, CARTESIAN, drawnSeries, paletteColor, seriesColor, type ChartData, type ChartFields } from './model/charts';
import type { WorkbookSettings } from './model/types';

export type ChartText = PlotText & { title: string; legendTitle?: string; pivotEmpty?: string; pivotMissing?: string };
type Entry = { label: string; color: string; kind: 'box' | 'line' | 'dash' };

const TITLE = 18.6; // 14 pt, como Excel
const FONT = 13.3; // 10 pt
const charW = (size: number) => size * 0.55;

/** El título que se ve: el escrito, o (automático) el nombre de la única serie o «Título del gráfico». */
export function chartTitle(chart: ChartFields, data: ChartData | null, fallback: string): string | null {
  if (chart.title === null) return null;
  if (chart.title) return chart.title;
  const shown = drawnSeries(chart);
  return shown.length === 1 ? (data?.series[shown[0]!]?.name ?? fallback) : fallback;
}

function legendEntries(chart: ChartFields, data: ChartData, text: ChartText): Entry[] {
  if (chart.chart === 'pie' || chart.chart === 'doughnut') {
    const first = data.series[0];
    const n = first?.values.length ?? 0;
    return Array.from({ length: n }, (_, k) => ({ label: first?.cats?.[k] ?? String(k + 1), color: paletteColor(chart.palette, k, n), kind: 'box' }));
  }
  if (chart.chart === 'waterfall') {
    return [
      { label: text.increase, color: ACCENTS[0], kind: 'box' },
      { label: text.decrease, color: ACCENTS[1], kind: 'box' },
      { label: text.total, color: ACCENTS[2], kind: 'box' },
    ];
  }
  const out: Entry[] = [];
  drawnSeries(chart).forEach((i) => {
    const s = chart.series[i]!;
    const d = data.series[i];
    if (!d) return;
    out.push({ label: d.name, color: seriesColor(chart, i), kind: cartesianLegendKinds(chart, s) });
    if (s.trend && d.trend) out.push({ label: s.trend.name || text.trend(s.trend.kind, d.name), color: s.trend.color ?? seriesColor(chart, i), kind: 'dash' });
  });
  return out;
}

function Legend({ entries, box, vertical, color }: { entries: Entry[]; box: Area; vertical: boolean; color: string }) {
  const size = FONT * 0.9;
  const items: ReactNode[] = [];
  const swatch = (e: Entry, x: number, y: number, k: number) =>
    e.kind === 'box'
      ? <rect key={`s${k}`} x={x} y={y - size * 0.65} width={size * 0.7} height={size * 0.7} fill={e.color} />
      : <line key={`s${k}`} x1={x - 2} x2={x + size * 0.9} y1={y - size * 0.3} y2={y - size * 0.3} stroke={e.color} strokeWidth={2.5} strokeDasharray={e.kind === 'dash' ? '4 2' : undefined} />;
  if (vertical) {
    const lineH = size + 6;
    const y0 = box.y + Math.max(0, (box.h - entries.length * lineH) / 2) + size;
    entries.forEach((e, k) => {
      const y = y0 + k * lineH;
      if (y > box.y + box.h) return;
      items.push(swatch(e, box.x, y, k));
      items.push(<text key={`t${k}`} x={box.x + size + 4} y={y} fontSize={size} fill={color}>{e.label}</text>);
    });
  } else {
    const widths = entries.map((e) => size + 6 + e.label.length * charW(size) + 12);
    const rows: number[][] = [[]];
    let used = 0;
    widths.forEach((w, k) => {
      if (used + w > box.w && rows[rows.length - 1]!.length) { rows.push([]); used = 0; }
      rows[rows.length - 1]!.push(k);
      used += w;
    });
    rows.slice(0, 2).forEach((row, q) => {
      const total = row.reduce((a, k) => a + widths[k]!, 0);
      let x = box.x + Math.max(0, (box.w - total) / 2);
      const y = box.y + size + q * (size + 6);
      row.forEach((k) => {
        const e = entries[k]!;
        items.push(swatch(e, x, y, k));
        items.push(<text key={`t${k}`} x={x + size + 4} y={y} fontSize={size} fill={color}>{e.label}</text>);
        x += widths[k]!;
      });
    });
  }
  return <g className="rc-chart__legend">{items}</g>;
}

export function ChartView({ chart, data, width, height, settings, text, className }: {
  chart: ChartFields;
  data: ChartData | null;
  /** tamaño del objeto al 100 % */
  width: number;
  height: number;
  settings: Pick<WorkbookSettings, 'locale' | 'decimal'>;
  text: ChartText;
  className?: string;
}) {
  const color = chart.text_color;
  const title = chartTitle(chart, data, text.title);
  const out: ReactNode[] = [];
  const pad = 9;
  let area: Area = { x: pad, y: pad, w: width - pad * 2, h: height - pad * 2 };
  if (title) {
    out.push(<text key="title" x={width / 2} y={pad + TITLE * 0.85} fontSize={TITLE} fill={color} textAnchor="middle" className="rc-chart__title">{title}</text>);
    area = { ...area, y: area.y + TITLE + 8, h: area.h - TITLE - 8 };
  }
  if (data && chart.legend !== 'none') {
    const entries = legendEntries(chart, data, text);
    if (entries.length) {
      const size = FONT * 0.9;
      if (chart.legend === 'left' || chart.legend === 'right') {
        const w = Math.min(area.w * 0.35, size + 8 + Math.max(...entries.map((e) => e.label.length)) * charW(size));
        const box = { x: chart.legend === 'left' ? area.x : area.x + area.w - w, y: area.y, w, h: area.h };
        out.push(<Legend key="legend" entries={entries} box={box} vertical color={color} />);
        area = { ...area, x: chart.legend === 'left' ? area.x + w + 8 : area.x, w: area.w - w - 8 };
      } else {
        const lines = Math.min(2, Math.ceil(entries.reduce((a, e) => a + size + 18 + e.label.length * charW(size), 0) / Math.max(area.w, 1)));
        const h = lines * (size + 6) + 4;
        const box = { x: area.x, y: chart.legend === 'top' ? area.y : area.y + area.h - h, w: area.w, h };
        out.push(<Legend key="legend" entries={entries} box={box} vertical={false} color={color} />);
        area = { ...area, y: chart.legend === 'top' ? area.y + h + 4 : area.y, h: area.h - h - 4 };
      }
    }
  }
  // Un gráfico dinámico sin nada que dibujar (su tabla dinámica no tiene valores, o ya no está): lo dice en el centro.
  const note = chart.pivot && data && !data.series.length ? (data.pivot_missing ? text.pivotMissing : text.pivotEmpty) : undefined;
  if (note) {
    out.push(
      <text key="note" x={width / 2} y={area.y + area.h / 2} fontSize={FONT} fill={color} textAnchor="middle" className="rc-chart__note">{note}</text>,
    );
  } else if (data && area.w > 20 && area.h > 20) {
    const props = { chart, data, area, settings, font: FONT, color };
    if (CARTESIAN.has(chart.chart)) out.push(<CartesianPlot key="plot" {...props} text={text} />);
    else if (chart.chart === 'pie' || chart.chart === 'doughnut') out.push(<PiePlot key="plot" {...props} />);
    else if (chart.chart === 'radar') out.push(<RadarPlot key="plot" {...props} />);
    else out.push(<FunnelPlot key="plot" {...props} />);
  }
  return (
    <svg className={className ?? 'rc-chart'} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" width="100%" height="100%"
      fontFamily="Calibri, Carlito, 'Segoe UI', Arial, sans-serif" data-chart={chart.chart}>
      <rect x={0.5} y={0.5} width={width - 1} height={height - 1} fill={chart.fill ?? 'none'} stroke={chart.border ?? 'none'} strokeWidth={chart.border ? 1 : 0} />
      {out}
    </svg>
  );
}

/** El gráfico como imagen PNG (Guardar como imagen): el SVG que se ve, dibujado en un lienzo a `scale` veces su tamaño. */
export async function chartImage(svg: SVGSVGElement | null | undefined, width: number, height: number, scale = 2): Promise<Blob | null> {
  if (!svg) return null;
  try {
    const copy = svg.cloneNode(true) as SVGSVGElement;
    copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    copy.setAttribute('width', String(Math.round(width * scale)));
    copy.setAttribute('height', String(Math.round(height * scale)));
    copy.removeAttribute('class');
    const img = new Image();
    img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(copy))}`;
    await img.decode();
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const g = canvas.getContext('2d');
    if (!g) return null;
    g.drawImage(img, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob | null>((resolve) => canvas.toBlob((b) => resolve(b), 'image/png'));
  } catch {
    return null;
  }
}
