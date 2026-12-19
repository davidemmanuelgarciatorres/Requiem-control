/**
 * Las secciones del panel «Formato» con un gráfico elegido (como el panel Formato del gráfico de Excel): elementos
 * (título, leyenda, etiquetas, ejes y líneas de división), colores y fondo, la serie (color, línea, marcadores, tipo en
 * un combinado, eje secundario, ocultarla y su línea de tendencia), los ejes (mínimo, máximo, unidad, escala
 * logarítmica, orden inverso y formato de número) y las opciones del tipo (intervalo, superposición, agujero, rangos del
 * histograma y totales de la cascada). Cada cambio es una operación con deshacer.
 */
import { useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { ColorField, NumField, OptNumField, TextField } from './DrawingFields';
import {
  CARTESIAN, COMBO_TYPES, PALETTES, SINGLE_SERIES, TRENDS, WITH_TRENDS, DEFAULT_TREND, paletteColor, seriesColor,
  type ChartAxis, type ChartData, type ChartSeries, type ComboType, type LegendPos, type TrendKind,
} from './model/charts';
import type { ChartDrawing } from './model/drawings';

const LEGENDS: LegendPos[] = ['none', 'right', 'left', 'top', 'bottom'];
const LINED = new Set(['line', 'scatter', 'radar']);

export function ChartFormat({ chart, data, readOnly: ro, onChange }: {
  chart: ChartDrawing; data: ChartData | null; readOnly: boolean; onChange: (next: ChartDrawing) => void;
}) {
  const { t } = usePreferences();
  const c = t.sheets.charts;
  const f = c.format;
  const [pick, setPick] = useState(0);
  const set = (patch: Partial<ChartDrawing>) => onChange({ ...chart, ...patch });
  const setAxis = (key: 'axis_x' | 'axis_y' | 'axis_y2', patch: Partial<ChartAxis>) => set({ [key]: { ...chart[key], ...patch } });
  const kind = chart.chart;
  const cart = CARTESIAN.has(kind);
  const xy = kind === 'scatter' || kind === 'bubble';
  const bar = kind === 'bar';
  const si = Math.min(pick, chart.series.length - 1);
  const s = chart.series[si];
  const setSeries = (patch: Partial<ChartSeries>) => set({ series: chart.series.map((x, i) => (i === si ? { ...x, ...patch } : x)) });
  const seriesName = (i: number) => data?.series[i]?.name || chart.series[i]?.name || c.data.seriesN.replace('{n}', String(i + 1));
  const sType: ComboType | 'line' | string = s?.type ?? kind;
  const lined = !!s && (LINED.has(kind) || s.type === 'line');
  const hasY2 = chart.series.some((x) => x.axis2);
  const id = (k: string) => `rc-chart-${k}`;
  const axisLabels = { x: bar ? f.axisY : f.axisX, y: bar ? f.axisX : f.axisY };

  const axisFields = (key: 'axis_x' | 'axis_y' | 'axis_y2', numeric: boolean) => {
    const a = chart[key];
    return (
      <>
        <label className="rc-check">
          <input type="checkbox" checked={a.show} disabled={ro} onChange={(e) => setAxis(key, { show: e.target.checked })} />
          <span>{f.show}</span>
        </label>
        {numeric && (
          <div className="rc-draw-format__row rc-draw-format__wrap">
            <OptNumField id={id(`${key}-min`)} label={f.min} value={a.min} disabled={ro} onSet={(v) => setAxis(key, { min: v })} />
            <OptNumField id={id(`${key}-max`)} label={f.max} value={a.max} disabled={ro} onSet={(v) => setAxis(key, { max: v })} />
            <OptNumField id={id(`${key}-major`)} label={f.major} value={a.major} min={1e-9} disabled={ro} onSet={(v) => setAxis(key, { major: v })} />
          </div>
        )}
        {numeric && <small className="rc-form__hint">{f.autoHint}</small>}
        {numeric && (
          <label className="rc-check">
            <input type="checkbox" checked={a.log} disabled={ro} onChange={(e) => setAxis(key, { log: e.target.checked })} />
            <span>{f.log}</span>
          </label>
        )}
        <label className="rc-check">
          <input type="checkbox" checked={a.reverse} disabled={ro} onChange={(e) => setAxis(key, { reverse: e.target.checked })} />
          <span>{f.reverse}</span>
        </label>
        {numeric && (
          <TextField id={id(`${key}-fmt`)} label={f.numFmt} value={a.fmt ?? ''} disabled={ro} max={255} hint={f.numFmtHint}
            onSet={(v) => setAxis(key, { fmt: v.trim() || null })} />
        )}
      </>
    );
  };

  const optional = (label: string, value: string | null, fallback: string, onSet: (v: string | null) => void, noneLabel = f.none) => (
    <div className="rc-draw-format__row">
      <ColorField label={label} value={value ?? fallback} disabled={ro || value === null} onPick={(v) => onSet(v)} />
      <label className="rc-check">
        <input type="checkbox" checked={value === null} disabled={ro} onChange={(e) => onSet(e.target.checked ? null : fallback)} />
        <span>{noneLabel}</span>
      </label>
    </div>
  );

  const trend = s?.trend ?? null;
  const setTrend = (patch: Partial<NonNullable<ChartSeries['trend']>>) => setSeries({ trend: { ...(trend ?? DEFAULT_TREND), ...patch } });
  const derivedCats = kind === 'waterfall' ? (data?.series[0]?.cats ?? data?.series[0]?.values.map((_, k) => String(k + 1)) ?? null) : null;

  return (
    <>
      <fieldset id={id('elements')} className="rc-draw-format__set">
        <legend>{f.elements}</legend>
        <label className="rc-check">
          <input type="checkbox" checked={chart.title !== null} disabled={ro} onChange={(e) => set({ title: e.target.checked ? '' : null })} />
          <span>{f.titleShow}</span>
        </label>
        {chart.title !== null && (
          <TextField id={id('title')} label={f.titleText} value={chart.title} disabled={ro} max={255} hint={f.titleAuto} onSet={(v) => set({ title: v })} />
        )}
        <div className="rc-draw-format__row">
          <label className="rc-form__field">
            <span>{f.legend}</span>
            <select className="rc-input" value={chart.legend} disabled={ro} onChange={(e) => set({ legend: e.target.value as LegendPos })}>
              {LEGENDS.map((p) => <option key={p} value={p}>{f.legendPos[p]}</option>)}
            </select>
          </label>
        </div>
        <label className="rc-check">
          <input type="checkbox" checked={chart.labels} disabled={ro} onChange={(e) => set({ labels: e.target.checked })} />
          <span>{f.labels}</span>
        </label>
        {cart && (
          <>
            <TextField id={id('xtitle')} label={`${f.axisTitle}: ${axisLabels.x}`} value={chart.axis_x.title} disabled={ro} max={255}
              onSet={(v) => setAxis('axis_x', { title: v })} />
            <TextField id={id('ytitle')} label={`${f.axisTitle}: ${axisLabels.y}`} value={chart.axis_y.title} disabled={ro} max={255}
              onSet={(v) => setAxis('axis_y', { title: v })} />
            {hasY2 && (
              <TextField id={id('y2title')} label={`${f.axisTitle}: ${f.axisY2}`} value={chart.axis_y2.title} disabled={ro} max={255}
                onSet={(v) => setAxis('axis_y2', { title: v })} />
            )}
            <label className="rc-check">
              <input type="checkbox" checked={bar ? chart.axis_x.grid : chart.axis_y.grid} disabled={ro}
                onChange={(e) => setAxis(bar ? 'axis_x' : 'axis_y', { grid: e.target.checked })} />
              <span>{f.gridY}</span>
            </label>
            <label className="rc-check">
              <input type="checkbox" checked={bar ? chart.axis_y.grid : chart.axis_x.grid} disabled={ro}
                onChange={(e) => setAxis(bar ? 'axis_y' : 'axis_x', { grid: e.target.checked })} />
              <span>{f.gridX}</span>
            </label>
          </>
        )}
      </fieldset>

      <fieldset id={id('colors')} className="rc-draw-format__set">
        <legend>{f.style}</legend>
        <div className="rc-chart-palettes" role="radiogroup" aria-label={f.palette}>
          {PALETTES.map((p) => (
            <button key={p} type="button" role="radio" aria-checked={chart.palette === p} className="rc-chart-palette" disabled={ro}
              title={f.palettes[p]} aria-label={f.palettes[p]} onClick={() => set({ palette: p, series: chart.series.map((x) => ({ ...x, color: null })) })}>
              {Array.from({ length: 6 }, (_, k) => <span key={k} style={{ background: paletteColor(p, k, 6) }} />)}
            </button>
          ))}
        </div>
        {optional(f.background, chart.fill, '#FFFFFF', (v) => set({ fill: v }))}
        {optional(f.plotFill, chart.plot_fill, '#F2F2F2', (v) => set({ plot_fill: v }))}
        {optional(f.border, chart.border, '#D9D9D9', (v) => set({ border: v }))}
        <div className="rc-draw-format__row">
          <ColorField label={f.textColor} value={chart.text_color} disabled={ro} onPick={(v) => set({ text_color: v })} />
        </div>
      </fieldset>

      {s && (
        <fieldset className="rc-draw-format__set">
          <legend>{f.series}</legend>
          {chart.series.length > 1 && (
            <label className="rc-form__field">
              <span>{f.pickSeries}</span>
              <select className="rc-input" value={si} onChange={(e) => setPick(Number(e.target.value))}>
                {chart.series.map((_, i) => <option key={i} value={i}>{seriesName(i)}</option>)}
              </select>
            </label>
          )}
          {kind !== 'pie' && kind !== 'doughnut' && kind !== 'waterfall' && kind !== 'funnel' && (
            optionalSeriesColor()
          )}
          {lined && (
            <div className="rc-draw-format__row rc-draw-format__wrap">
              <NumField label={f.lineWidth} value={s.lw} min={0} max={20} step={0.25} disabled={ro} onSet={(v) => setSeries({ lw: v })} />
              <label className="rc-check">
                <input type="checkbox" checked={s.marker} disabled={ro} onChange={(e) => setSeries({ marker: e.target.checked })} />
                <span>{f.markers}</span>
              </label>
              {kind !== 'radar' && (
                <label className="rc-check">
                  <input type="checkbox" checked={s.smooth} disabled={ro} onChange={(e) => setSeries({ smooth: e.target.checked })} />
                  <span>{f.smooth}</span>
                </label>
              )}
            </div>
          )}
          <label className="rc-form__field">
            <span>{f.seriesLabels}</span>
            <select className="rc-input" value={s.labels === null ? 'inherit' : s.labels ? 'on' : 'off'} disabled={ro}
              onChange={(e) => setSeries({ labels: e.target.value === 'inherit' ? null : e.target.value === 'on' })}>
              <option value="inherit">{f.labelsInherit}</option>
              <option value="on">{f.on}</option>
              <option value="off">{f.off}</option>
            </select>
          </label>
          {(COMBO_TYPES as readonly string[]).includes(kind) && (
            <div className="rc-draw-format__row rc-draw-format__wrap">
              <label className="rc-form__field">
                <span>{f.type}</span>
                <select className="rc-input" value={sType} disabled={ro}
                  onChange={(e) => setSeries({ type: e.target.value === kind ? null : (e.target.value as ComboType) })}>
                  {COMBO_TYPES.map((k) => <option key={k} value={k}>{c.families[k]}</option>)}
                </select>
              </label>
              <label className="rc-check">
                <input type="checkbox" checked={s.axis2} disabled={ro} onChange={(e) => setSeries({ axis2: e.target.checked })} />
                <span>{f.secondary}</span>
              </label>
            </div>
          )}
          {!SINGLE_SERIES.has(kind) && (
            <label className="rc-check">
              <input type="checkbox" checked={s.hide} disabled={ro} onChange={(e) => setSeries({ hide: e.target.checked })} />
              <span>{f.hide}</span>
            </label>
          )}
          {WITH_TRENDS.has(kind) && (
            <>
              <label className="rc-form__field">
                <span>{f.trend}</span>
                <select className="rc-input" value={trend?.kind ?? ''} disabled={ro}
                  onChange={(e) => setSeries({ trend: e.target.value ? { ...(trend ?? DEFAULT_TREND), kind: e.target.value as TrendKind } : null })}>
                  <option value="">{f.trendNone}</option>
                  {TRENDS.map((k) => <option key={k} value={k}>{c.trendNames[k]}</option>)}
                </select>
              </label>
              {trend && (
                <>
                  <div className="rc-draw-format__row rc-draw-format__wrap">
                    {trend.kind === 'poly' && <NumField label={f.order} value={trend.order} min={2} max={6} step={1} disabled={ro} onSet={(v) => setTrend({ order: Math.round(v) })} />}
                    {trend.kind === 'movavg' && <NumField label={f.period} value={trend.period} min={2} max={255} step={1} disabled={ro} onSet={(v) => setTrend({ period: Math.round(v) })} />}
                    {trend.kind !== 'movavg' && (
                      <>
                        <NumField label={f.forward} value={trend.forward} min={0} max={1000} step={1} disabled={ro} onSet={(v) => setTrend({ forward: v })} />
                        <NumField label={f.backward} value={trend.backward} min={0} max={1000} step={1} disabled={ro} onSet={(v) => setTrend({ backward: v })} />
                      </>
                    )}
                  </div>
                  {trend.kind !== 'movavg' && (
                    <>
                      <label className="rc-check">
                        <input type="checkbox" checked={trend.eq} disabled={ro} onChange={(e) => setTrend({ eq: e.target.checked })} />
                        <span>{f.eq}</span>
                      </label>
                      <label className="rc-check">
                        <input type="checkbox" checked={trend.r2} disabled={ro} onChange={(e) => setTrend({ r2: e.target.checked })} />
                        <span>{f.r2}</span>
                      </label>
                    </>
                  )}
                  <TextField id={id('trend-name')} label={f.trendName} value={trend.name} disabled={ro} max={255} onSet={(v) => setTrend({ name: v })} />
                </>
              )}
            </>
          )}
        </fieldset>
      )}

      {cart && kind !== 'histogram' && kind !== 'pareto' && (
        <fieldset className="rc-draw-format__set">
          <legend>{f.axes}</legend>
          <h3 className="rc-draw-format__sub">{axisLabels.y}</h3>
          {axisFields('axis_y', true)}
          <h3 className="rc-draw-format__sub">{axisLabels.x}</h3>
          {axisFields('axis_x', xy)}
          {hasY2 && (
            <>
              <h3 className="rc-draw-format__sub">{f.axisY2}</h3>
              {axisFields('axis_y2', true)}
            </>
          )}
        </fieldset>
      )}

      {(kind === 'column' || kind === 'bar' || kind === 'histogram' || kind === 'pareto' || kind === 'waterfall' || kind === 'doughnut' || kind === 'funnel') && (
        <fieldset className="rc-draw-format__set">
          <legend>{f.options}</legend>
          {kind !== 'doughnut' && (
            <div className="rc-draw-format__row rc-draw-format__wrap">
              <NumField label={f.gap} value={chart.gap} min={0} max={500} step={1} disabled={ro} onSet={(v) => set({ gap: Math.round(v) })} />
              {(kind === 'column' || kind === 'bar') && chart.series.length > 1 && (
                <NumField label={f.overlap} value={chart.overlap} min={-100} max={100} step={1} disabled={ro} onSet={(v) => set({ overlap: Math.round(v) })} />
              )}
            </div>
          )}
          {kind === 'doughnut' && (
            <NumField label={f.hole} value={chart.hole} min={10} max={90} step={1} disabled={ro} onSet={(v) => set({ hole: Math.round(v) })} />
          )}
          {kind === 'histogram' && (
            <>
              <label className="rc-form__field">
                <span>{f.bins}</span>
                <select className="rc-input" value={chart.bins.width != null ? 'width' : chart.bins.count != null ? 'count' : 'auto'} disabled={ro}
                  onChange={(e) => set({ bins: { ...chart.bins, width: e.target.value === 'width' ? 1 : null, count: e.target.value === 'count' ? 5 : null } })}>
                  <option value="auto">{f.binsAuto}</option>
                  <option value="width">{f.binsWidth}</option>
                  <option value="count">{f.binsCount}</option>
                </select>
              </label>
              {chart.bins.width != null && (
                <OptNumField id={id('bin-width')} label={f.binsWidth} value={chart.bins.width} min={1e-9} disabled={ro} onSet={(v) => set({ bins: { ...chart.bins, width: v } })} />
              )}
              {chart.bins.count != null && (
                <NumField label={f.binsCount} value={chart.bins.count} min={1} max={1000} step={1} disabled={ro} onSet={(v) => set({ bins: { ...chart.bins, count: Math.round(v) } })} />
              )}
              <OptNumField id={id('bin-over')} label={f.overflow} value={chart.bins.over} disabled={ro} onSet={(v) => set({ bins: { ...chart.bins, over: v } })} />
              <OptNumField id={id('bin-under')} label={f.underflow} value={chart.bins.under} disabled={ro} onSet={(v) => set({ bins: { ...chart.bins, under: v } })} />
            </>
          )}
          {kind === 'waterfall' && (
            <fieldset className="rc-draw-format__set">
              <legend>{f.totals}</legend>
              {!derivedCats && <p className="rc-sheet-find__status">{f.noTotals}</p>}
              {derivedCats?.map((name, k) => (
                <label key={k} className="rc-check">
                  <input type="checkbox" checked={chart.totals.includes(k)} disabled={ro}
                    onChange={(e) => set({ totals: e.target.checked ? [...chart.totals, k].sort((a, b) => a - b) : chart.totals.filter((x) => x !== k) })} />
                  <span>{name}</span>
                </label>
              ))}
            </fieldset>
          )}
        </fieldset>
      )}
    </>
  );

  function optionalSeriesColor() {
    if (!s) return null;
    return (
      <div className="rc-draw-format__row">
        <ColorField label={f.color} value={seriesColor(chart, si)} disabled={ro} onPick={(v) => setSeries({ color: v })} />
        <label className="rc-check">
          <input type="checkbox" checked={s.color === null} disabled={ro} onChange={(e) => setSeries({ color: e.target.checked ? null : seriesColor(chart, si) })} />
          <span>{f.autoColor}</span>
        </label>
      </div>
    );
  }
}
