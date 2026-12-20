import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import {
  CHART_DEFAULTS, chartOf, DEFAULT_SERIES, guessLayout, newChart, newPivotChart, niceScale, paletteColor, parseRangeRef, PIVOT_FAMILIES, position, rangeRef,
  recommended, seriesColor, seriesFrom, slices, stacked, variantById, variantOf, withVariant, type ChartSeries,
} from './charts';
import { ChartView, chartTitle } from '../ChartView';
import { normalizeRef } from '../ChartDialog';

const block = { r0: 0, c0: 0, r1: 4, c1: 2 }; // A1:C5: títulos arriba, meses en A, dos series

describe('chart ranges', () => {
  it('writes and reads references like Excel', () => {
    expect(rangeRef('Hoja1', { r0: 1, c0: 1, r1: 4, c1: 1 })).toBe('=Hoja1!$B$2:$B$5');
    expect(rangeRef('Hoja 1', { r0: 0, c0: 0, r1: 0, c1: 0 })).toBe("='Hoja 1'!$A$1");
    expect(rangeRef("Ventas'24", { r0: 0, c0: 0, r1: 1, c1: 0 })).toBe("='Ventas''24'!$A$1:$A$2");
    expect(rangeRef('A1', { r0: 0, c0: 0, r1: 1, c1: 0 })).toBe("='A1'!$A$1:$A$2"); // parece una celda: va entre comillas
    expect(parseRangeRef("='Hoja 1'!$C$9:$A$2")).toEqual({ sheet: 'Hoja 1', rect: { r0: 1, c0: 0, r1: 8, c1: 2 } });
    expect(parseRangeRef('=Hoja1!B3')).toEqual({ sheet: 'Hoja1', rect: { r0: 2, c0: 1, r1: 2, c1: 1 } });
    expect(parseRangeRef('=#REF!')).toBeNull();
    expect(parseRangeRef(null)).toBeNull();
  });

  it('normalizes what the person types in Select data', () => {
    expect(normalizeRef('B2:B5', 'Hoja 1')).toBe("='Hoja 1'!$B$2:$B$5");
    expect(normalizeRef("='Otra hoja'!a1:a3", 'Hoja 1')).toBe("='Otra hoja'!$A$1:$A$3");
    expect(normalizeRef('  ', 'Hoja 1')).toBe('');
    expect(normalizeRef('#REF!', 'Hoja 1')).toBe('=#REF!');
    expect(normalizeRef('Total', 'Hoja 1')).toBe('=Total'); // un nombre definido: lo revisa el servidor
  });
});

describe('series from a block', () => {
  it('guesses headers, categories and orientation like Excel', () => {
    expect(guessLayout(block, true, ['text', 'number', 'number'])).toEqual({ headRow: true, headCol: true, by: 'col' });
    expect(guessLayout(block, false, ['number', 'number', 'number'])).toEqual({ headRow: false, headCol: false, by: 'col' });
    // Más columnas que filas: cada fila es una serie.
    expect(guessLayout({ r0: 0, c0: 0, r1: 2, c1: 6 }, true, ['text', 'number']).by).toBe('row');
    expect(guessLayout({ r0: 0, c0: 0, r1: 5, c1: 0 }, false, ['text']).headCol).toBe(false); // una sola columna
  });

  it('builds one series per column with names and categories', () => {
    const s = seriesFrom('Hoja1', block, { headRow: true, headCol: true }, 'col', 'column');
    expect(s.map((x) => [x.name_ref, x.values, x.cats])).toEqual([
      ['=Hoja1!$B$1', '=Hoja1!$B$2:$B$5', '=Hoja1!$A$2:$A$5'],
      ['=Hoja1!$C$1', '=Hoja1!$C$2:$C$5', '=Hoja1!$A$2:$A$5'],
    ]);
  });

  it('builds one series per row when switched', () => {
    const s = seriesFrom('Hoja1', block, { headRow: true, headCol: true }, 'row', 'line');
    expect(s).toHaveLength(4);
    expect([s[0]!.name_ref, s[0]!.values, s[0]!.cats]).toEqual(['=Hoja1!$A$2', '=Hoja1!$B$2:$C$2', '=Hoja1!$B$1:$C$1']);
  });

  it('uses the first numeric column as X in scatter and pairs Y with size in bubbles', () => {
    const xy = seriesFrom('H', { r0: 0, c0: 0, r1: 3, c1: 2 }, { headRow: true, headCol: false }, 'col', 'scatter');
    expect(xy.map((x) => [x.cats, x.values])).toEqual([
      ['=H!$A$2:$A$4', '=H!$B$2:$B$4'],
      ['=H!$A$2:$A$4', '=H!$C$2:$C$4'],
    ]);
    const bub = seriesFrom('H', { r0: 0, c0: 0, r1: 3, c1: 2 }, { headRow: true, headCol: false }, 'col', 'bubble');
    expect(bub).toHaveLength(1);
    expect([bub[0]!.cats, bub[0]!.values, bub[0]!.sizes]).toEqual(['=H!$A$2:$A$4', '=H!$B$2:$B$4', '=H!$C$2:$C$4']);
  });

  it('keeps every series for single-series types (only the first is drawn) and nothing when there is no data', () => {
    expect(seriesFrom('H', block, { headRow: true, headCol: true }, 'col', 'pie')).toHaveLength(seriesFrom('H', block, { headRow: true, headCol: true }, 'col', 'column').length);
    expect(seriesFrom('H', { r0: 0, c0: 0, r1: 0, c1: 2 }, { headRow: true, headCol: true }, 'col', 'column')).toEqual([]);
  });

  it('recommends charts in the order Excel uses', () => {
    expect(recommended(1, 5, false).map((r) => r.chart)).toEqual(['column', 'pie', 'line', 'bar', 'area', 'waterfall']);
    expect(recommended(3, 20, true)).toContainEqual({ chart: 'column', grouping: 'stacked' });
    expect(recommended(3, 20, true).map((r) => r.chart)).toContain('scatter');
    expect(recommended(1, 40, false).map((r) => r.chart)).toContain('histogram');
  });
});

describe('scales', () => {
  it('picks round steps and starts at zero like Excel', () => {
    const s = niceScale(3, 97);
    expect([s.min, s.max, s.major]).toEqual([0, 100, 20]);
    const far = niceScale(950, 1010); // lejos del cero: no empieza en 0
    expect(far.min).toBeGreaterThan(0);
    expect(far.ticks[0]).toBe(far.min);
    expect(niceScale(950, 1010, { zero: true }).min).toBe(0);
    const neg = niceScale(-42, 18);
    expect(neg.min).toBeLessThanOrEqual(-42);
    expect(neg.max).toBeGreaterThanOrEqual(18);
    expect(neg.ticks).toContain(0);
  });

  it('respects fixed bounds and the major unit, and log axes', () => {
    const s = niceScale(0, 97, { axis: { min: 10, max: 50, major: 10 } });
    expect(s.ticks).toEqual([10, 20, 30, 40, 50]);
    const log = niceScale(3, 4500, { axis: { log: true } });
    expect(log.ticks).toEqual([1, 10, 100, 1000, 10000]);
    expect(position(log, 100)).toBeCloseTo(0.5);
    expect(position(s, 30)).toBeCloseTo(0.5);
    expect(position(s, 30, true)).toBeCloseTo(0.5);
    expect(position(s, 10, true)).toBe(1);
    const flat = niceScale(5, 5);
    expect(flat.max).toBeGreaterThan(flat.min);
  });

  it('stacks positives up and negatives down, and normalizes 100 % stacks', () => {
    expect(stacked([[2, -1], [3, -2]], false)).toEqual([[{ lo: 0, hi: 2 }, { lo: -1, hi: 0 }], [{ lo: 2, hi: 5 }, { lo: -3, hi: -1 }]]);
    const pct = stacked([[1, 0], [3, 0]], true);
    expect(pct[0]![0]).toEqual({ lo: 0, hi: 0.25 });
    expect(pct[1]![0]).toEqual({ lo: 0.25, hi: 1 });
    expect(pct[0]![1]).toEqual({ lo: 0, hi: 0 }); // todo en cero: sin dividir entre cero
  });

  it('splits a pie into slices from the top, ignoring negatives and blanks', () => {
    const sl = slices([1, null, 3, -2]);
    expect(sl.map((x) => x.share)).toEqual([0.25, 0, 0.75, 0]);
    expect(sl[0]!.a0).toBe(0);
    expect(sl[2]!.a1).toBeCloseTo(Math.PI * 2);
  });
});

describe('colors, types and titles', () => {
  it('uses the Office theme accents and their variations', () => {
    expect(paletteColor('colorful1', 0)).toBe('#4472C4');
    expect(paletteColor('colorful1', 1)).toBe('#ED7D31');
    expect(paletteColor('colorful2', 0)).toBe('#ED7D31');
    expect(paletteColor('colorful1', 6)).not.toBe('#4472C4'); // después de seis, más oscuro
    const mono = [0, 1, 2].map((i) => paletteColor('mono1', i, 3));
    expect(new Set(mono).size).toBe(3);
    const chart = { palette: 'colorful1' as const, series: [{ ...DEFAULT_SERIES, values: '=A!$A$1', color: '#123456' }, { ...DEFAULT_SERIES, values: '=A!$B$1' }] };
    expect(seriesColor(chart, 0)).toBe('#123456');
    expect(seriesColor(chart, 1)).toBe('#ED7D31');
  });

  const two: ChartSeries[] = [{ ...DEFAULT_SERIES, values: '=H!$B$2:$B$5' }, { ...DEFAULT_SERIES, values: '=H!$C$2:$C$5' }];

  it('changes the type keeping the data, like Change chart type', () => {
    const col = newChart(two, variantById('columnClustered')!, '=H!$A$1:$C$5', 'col');
    expect([col.chart, col.grouping, col.gap, col.overlap, col.src]).toEqual(['column', 'clustered', 219, -27, '=H!$A$1:$C$5']);
    const combo = withVariant(col, variantById('comboLine2')!);
    expect(combo.series.map((s) => [s.type, s.axis2])).toEqual([[null, false], ['line', true]]);
    expect(variantOf(combo)).toBe('comboLine2');
    const back = withVariant(combo, variantById('columnStacked')!);
    expect(back.series.every((s) => s.type === null && !s.axis2)).toBe(true);
    expect([back.grouping, back.gap, back.overlap]).toEqual(['stacked', 150, 100]);
    const pie = withVariant(col, variantById('pie')!);
    expect(pie.series).toHaveLength(col.series.length);
    expect(withVariant(pie, variantById('columnClustered')!).series).toHaveLength(col.series.length);
    const hist = withVariant(col, variantById('histogram')!);
    expect([hist.legend, hist.gap]).toEqual(['none', 0]);
    expect(withVariant(hist, variantById('columnClustered')!).legend).toBe('bottom');
    expect(withVariant(col, variantById('funnel')!).labels).toBe(true);
    const sc = withVariant(col, variantById('scatter')!);
    expect(sc.series.every((s) => s.lw === 0 && s.marker)).toBe(true);
    expect(variantOf(sc)).toBe('scatter');
    expect(variantOf(withVariant(sc, variantById('scatterSmooth')!))).toBe('scatterSmooth');
    expect(withVariant(sc, variantById('line')!).series[0]!.lw).toBe(2.25); // la línea vuelve a verse
    expect(variantOf(withVariant(col, variantById('lineMarkers')!))).toBe('lineMarkers');
    expect(variantOf(withVariant(col, variantById('barPercent')!))).toBe('barPercent');
    const trend = { ...col, series: [{ ...two[0]!, trend: { kind: 'linear' as const, order: 2, period: 2, forward: 0, backward: 0, eq: false, r2: false, name: '', color: null } }] };
    expect(withVariant(trend, variantById('radar')!).series[0]!.trend).toBeNull(); // sin tendencias en radial
  });

  it('fills in what a stored chart leaves out', () => {
    const c = chartOf({ chart: 'line', series: [{ values: '=H!$B$2:$B$5' } as ChartSeries] });
    expect(c.legend).toBe(CHART_DEFAULTS.legend);
    expect(c.series[0]!.lw).toBe(2.25);
  });

  it('shows the automatic title like Excel', () => {
    const one = newChart([two[0]!], variantById('columnClustered')!, null, 'col');
    const data = { series: [{ name: 'Ventas', values: [1], fmt: null, missing: false }] };
    expect(chartTitle(one, data, 'Título del gráfico')).toBe('Ventas');
    expect(chartTitle(newChart(two, variantById('line')!, null, 'col'), null, 'Título del gráfico')).toBe('Título del gráfico');
    expect(chartTitle({ ...one, title: 'Mío' }, data, 'x')).toBe('Mío');
    expect(chartTitle({ ...one, title: null }, data, 'x')).toBeNull();
  });
});

describe('pivot charts', () => {
  it('offers the types Excel allows and keeps the subtype in each series slot', () => {
    expect(PIVOT_FAMILIES.map((f) => f.id)).toEqual(['column', 'line', 'pie', 'bar', 'area', 'radar', 'combo']);
    const empty = newPivotChart('p1', variantById('columnClustered')!, 0);
    expect([empty.pivot, empty.series, empty.src, empty.chart]).toEqual(['p1', [], null, 'column']);
    // Las series las arma el servidor: aquí solo van sus lugares con lo que pone el subtipo.
    const markers = newPivotChart('p1', variantById('lineMarkers')!, 2);
    expect(markers.series.map((s) => [s.values, s.marker])).toEqual([['=#REF!', true], ['=#REF!', true]]);
    const combo = newPivotChart('p1', variantById('comboLine2')!, 2);
    expect(combo.series.map((s) => [s.type, s.axis2])).toEqual([[null, false], ['line', true]]);
    expect(variantOf(combo)).toBe('comboLine2');
  });

  it('says why a pivot chart has nothing to draw', () => {
    const text = { title: 'Título', increase: '', decrease: '', total: '', trend: () => '', pivotEmpty: 'Agrega un valor', pivotMissing: 'Ya no está' };
    const settings = { locale: 'es-MX', decimal: '.' } as const;
    const chart = newPivotChart('p1', variantById('columnClustered')!, 0);
    const draw = (data: Parameters<typeof ChartView>[0]['data']) =>
      renderToStaticMarkup(createElement(ChartView, { chart, data, width: 480, height: 288, settings, text }));
    expect(draw({ series: [] })).toContain('Agrega un valor');
    expect(draw({ series: [], pivot_missing: true })).toContain('Ya no está');
    expect(draw(null)).not.toContain('Agrega un valor'); // mientras llegan los datos, solo el marco
    // Un gráfico normal sin datos no dice nada de tablas dinámicas.
    expect(renderToStaticMarkup(createElement(ChartView, { chart: { ...chart, pivot: null }, data: { series: [] }, width: 480, height: 288, settings, text })))
      .not.toContain('Agrega un valor');
  });
});
