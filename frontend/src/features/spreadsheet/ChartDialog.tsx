/**
 * Los cuadros de los gráficos: «Insertar gráfico» (y «Cambiar tipo de gráfico»), con los recomendados para los datos y
 * todos los tipos con sus subtipos, y «Seleccionar origen de datos» (el rango, cambiar fila/columna, las series una por
 * una y qué hacer con las celdas ocultas y vacías). Las vistas previas usan los datos reales de la hoja: los lee el
 * servidor sin cambiar nada (POST /charts/preview).
 */
import { useEffect, useMemo, useState, type ComponentType } from 'react';
import {
  ArrowDown, ArrowUp, ChartArea, ChartBar, ChartBarStacked, ChartColumn, ChartColumnBig, ChartColumnDecreasing, ChartColumnIncreasing,
  ChartColumnStacked, ChartLine, ChartNoAxesCombined, ChartPie, ChartRadar, ChartScatter, ChartSpline, Donut, Funnel, Map as MapIcon, Mountain,
  Plus, Trash2,
} from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { errorMessage } from '../auth/errors';
import { sheetsApi } from './api';
import { ChartView, type ChartText } from './ChartView';
import { Modal } from './Chrome';
import {
  CHART_H, CHART_W, FAMILIES, guessLayout, parseRangeRef, PIVOT_FAMILIES, rangeRef, seriesFrom, type ChartData, type ChartFields, type ChartSeries,
} from './model/charts';
import type { Rect, WorkbookSettings } from './model/types';

type IconType = ComponentType<{ size?: number; 'aria-hidden'?: boolean }>;
const ICON: Record<string, IconType> = {
  columnClustered: ChartColumn, columnStacked: ChartColumnStacked, columnPercent: ChartColumnStacked, barClustered: ChartBar,
  barStacked: ChartBarStacked, barPercent: ChartBarStacked, line: ChartLine, lineMarkers: ChartLine, lineStacked: ChartLine, linePercent: ChartLine,
  area: ChartArea, areaStacked: ChartArea, areaPercent: ChartArea, pie: ChartPie, doughnut: Donut, scatter: ChartScatter, scatterSmooth: ChartSpline,
  scatterLines: ChartSpline, scatterLinesOnly: ChartSpline, bubble: ChartScatter, radar: ChartRadar, radarMarkers: ChartRadar,
  histogram: ChartColumnBig, pareto: ChartColumnDecreasing, waterfall: ChartColumnIncreasing, funnel: Funnel, comboLine: ChartNoAxesCombined,
  comboLine2: ChartNoAxesCombined,
};
const FAMILY_ICON: Record<string, IconType> = {
  column: ChartColumn, line: ChartLine, pie: ChartPie, bar: ChartBar, area: ChartArea, scatter: ChartScatter, radar: ChartRadar,
  histogram: ChartColumnBig, waterfall: ChartColumnIncreasing, funnel: Funnel, combo: ChartNoAxesCombined, surface: Mountain, map: MapIcon,
};
/** Tipos que todavía no se dibujan: se ven en la lista como «Próximamente». */
const SOON = ['surface', 'map'] as const;

type Fmt = Pick<WorkbookSettings, 'locale' | 'decimal'>;

function useErrorText() {
  const { t } = usePreferences();
  return (e: unknown) => (e instanceof ApiError ? ((t.sheets.errors as Record<string, string>)[e.code] ?? errorMessage(t, e)) : errorMessage(t, e));
}
type SheetRef = { id: string; name: string };

/** La vista previa de un gráfico con los datos reales (se piden de nuevo, con una pausa, cuando el gráfico cambia). */
function ChartPreview({ workbookId, sheetId, chart, settings, text, onError }: {
  workbookId: string; sheetId: string; chart: ChartFields; settings: Fmt; text: ChartText; onError?: (bad: boolean) => void;
}) {
  const { t } = usePreferences();
  const errorText = useErrorText();
  const [state, setState] = useState<{ key: string; data: ChartData | null; error: unknown }>({ key: '', data: null, error: null });
  const key = JSON.stringify(chart);
  useEffect(() => {
    let alive = true;
    const timer = setTimeout(() => {
      sheetsApi.chartPreview(workbookId, sheetId, JSON.parse(key) as ChartFields).then(
        (res) => { if (alive) setState({ key, data: res.chart, error: null }); },
        (e: unknown) => { if (alive) setState({ key, data: null, error: e ?? new Error('preview') }); },
      );
    }, 180);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [workbookId, sheetId, key]);
  useEffect(() => {
    if (state.key === key) onError?.(!!state.error);
  }, [state, key, onError]);
  const current = state.key === key;
  return (
    <figure className="rc-chart-preview" aria-label={t.sheets.charts.preview} aria-busy={!current}>
      <ChartView chart={chart} data={state.data} width={CHART_W} height={CHART_H} settings={settings} text={text} />
      {!current && <figcaption className="rc-chart-preview__note">{t.sheets.charts.loading}</figcaption>}
      {current && !!state.error && <figcaption className="rc-chart-preview__note rc-chart-preview__note--error" role="alert">{errorText(state.error)}</figcaption>}
    </figure>
  );
}

/** Insertar → Gráfico (con `base` armado de los datos elegidos) o Cambiar tipo de gráfico (con el gráfico elegido). Un
 * gráfico dinámico (`pivot`) solo ofrece los tipos que admite y se titula «Insertar gráfico dinámico». */
export function ChartTypeDialog({ mode, workbookId, sheetId, make, initial, recommended, settings, text, onOk, onClose, pivot = false }: {
  mode: 'insert' | 'change'; workbookId: string; sheetId: string;
  /** El gráfico con un subtipo (al insertar, las series se arman de nuevo: en dispersión la primera columna es X). */
  make: (variant: string) => ChartFields;
  initial: string; recommended: string[]; settings: Fmt; text: ChartText;
  onOk: (fields: ChartFields) => void; onClose: () => void; pivot?: boolean;
}) {
  const { t } = usePreferences();
  const c = t.sheets.charts;
  const families = pivot ? PIVOT_FAMILIES : FAMILIES;
  const [tab, setTab] = useState<'recommended' | 'all'>(mode === 'insert' && recommended.length ? 'recommended' : 'all');
  const [chosen, setChosen] = useState(initial);
  const [family, setFamily] = useState(() => families.find((f) => f.variants.includes(initial))?.id ?? 'column');
  const [error, setError] = useState(false);
  const candidate = useMemo(() => make(chosen), [make, chosen]);
  const pick = (id: string) => setChosen(id);
  const famVariants = families.find((f) => f.id === family)?.variants ?? [];

  const variantButton = (id: string, big = false) => {
    const Icon = ICON[id] ?? ChartColumn;
    const label = c.variants[id as keyof typeof c.variants] ?? id;
    return (
      <button key={id} type="button" className={`rc-chart-type${big ? ' rc-chart-type--wide' : ''}`} aria-pressed={chosen === id} title={label}
        onClick={() => pick(id)} onDoubleClick={() => { pick(id); if (!error) onOk(make(id)); }}>
        <Icon size={big ? 22 : 26} aria-hidden />
        {big && <span>{label}</span>}
        {!big && <span className="sr-only">{label}</span>}
      </button>
    );
  };

  const footer = (
    <>
      <button type="button" className="rc-btn rc-btn--ghost" onClick={onClose}>{t.sheets.cancel}</button>
      <button type="button" className="rc-btn rc-btn--primary" disabled={error} onClick={() => onOk(candidate)}>{t.sheets.apply}</button>
    </>
  );
  return (
    <Modal title={mode === 'change' ? c.changeTitle : pivot ? c.pivotTitle : c.insertTitle} onClose={onClose} wide footer={footer}>
      <div className="rc-chart-dialog">
        <div className="rc-chart-dialog__tabs" role="tablist" aria-label={c.types}>
          {mode === 'insert' && recommended.length > 0 && (
            <button type="button" role="tab" aria-selected={tab === 'recommended'} className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setTab('recommended')}>
              {c.recommended}
            </button>
          )}
          <button type="button" role="tab" aria-selected={tab === 'all'} className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setTab('all')}>{c.all}</button>
        </div>
        <div className="rc-chart-dialog__body">
          {tab === 'recommended' ? (
            <div className="rc-chart-dialog__list" role="group" aria-label={c.recommended}>
              {recommended.map((id) => variantButton(id, true))}
            </div>
          ) : (
            <div className="rc-chart-dialog__families">
              <div className="rc-chart-dialog__list" role="group" aria-label={c.types}>
                {families.map((f) => {
                  const Icon = FAMILY_ICON[f.id] ?? ChartColumn;
                  return (
                    <button key={f.id} type="button" className="rc-chart-type rc-chart-type--wide" aria-pressed={family === f.id}
                      onClick={() => { setFamily(f.id); if (!f.variants.includes(chosen)) pick(f.variants[0]!); }}>
                      <Icon size={20} aria-hidden />
                      <span>{c.families[f.id as keyof typeof c.families]}</span>
                    </button>
                  );
                })}
                {!pivot && SOON.map((id) => {
                  const Icon = FAMILY_ICON[id]!;
                  return (
                    <button key={id} type="button" className="rc-chart-type rc-chart-type--wide" disabled aria-describedby={`rc-chart-soon-${id}`}>
                      <Icon size={20} aria-hidden />
                      <span>{c.families[id]}</span>
                      <small id={`rc-chart-soon-${id}`} className="rc-chart-type__soon">{c.soon}</small>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          <div className="rc-chart-dialog__main">
            {tab === 'all' && (
              <div className="rc-chart-dialog__variants" role="group" aria-label={c.families[family as keyof typeof c.families]}>
                {famVariants.map((id) => variantButton(id))}
              </div>
            )}
            <p className="rc-chart-dialog__name">{c.variants[chosen as keyof typeof c.variants]}</p>
            <ChartPreview workbookId={workbookId} sheetId={sheetId} chart={candidate} settings={settings} text={text} onError={setError} />
          </div>
        </div>
      </div>
    </Modal>
  );
}

/** Una referencia escrita por la persona, como la guarda el gráfico (`='Hoja 1'!$B$2:$B$6`): sin hoja, la del gráfico. */
export function normalizeRef(text: string, sheet: string): string {
  const raw = text.trim().replace(/^=/, '');
  if (!raw) return '';
  if (/^#REF!$/i.test(raw)) return '=#REF!';
  const withSheet = raw.includes('!') ? raw : `'${sheet.replace(/'/g, "''")}'!${raw}`;
  const p = parseRangeRef(withSheet);
  return p ? rangeRef(p.sheet, p.rect) : `=${raw}`;
}
const shown = (ref: string | null) => (ref ?? '').replace(/^=/, '');

/**
 * Las series de un rango (Seleccionar datos y Cambiar entre filas y columnas), como Excel: el servidor dice dónde
 * están los datos y si la primera fila son títulos; cada serie nueva conserva el formato de la que tenía su número.
 */
export async function seriesForRange(workbookId: string, sheets: SheetRef[], ref: string, by: 'col' | 'row', chart: ChartFields):
  Promise<{ series: ChartSeries[]; src: string; by: 'col' | 'row' } | 'bad' | 'empty'> {
  const p = parseRangeRef(ref);
  const target = p && sheets.find((x) => x.name.toLowerCase() === p.sheet.toLowerCase());
  if (!p || !target) return 'bad';
  const reg = await sheetsApi.region(workbookId, target.id, p.rect, false);
  if (reg.empty) return 'empty';
  const [r0, c0, r1, c1] = reg.range;
  const block: Rect = { r0, c0, r1, c1 };
  const fresh = seriesFrom(target.name, block, guessLayout(block, reg.header, reg.kinds), by, chart.chart);
  if (!fresh.length) return 'empty';
  const series = fresh.map((x, i) => {
    const old = chart.series[i];
    return old ? { ...old, name: '', name_ref: x.name_ref, values: x.values, cats: x.cats, sizes: x.sizes } : x;
  });
  return { series, src: rangeRef(target.name, block), by };
}

/** Diseño de gráfico → Seleccionar datos. */
export function SelectDataDialog({ workbookId, sheet, sheets, chart, settings, text, onOk, onClose }: {
  workbookId: string; sheet: SheetRef; sheets: SheetRef[]; chart: ChartFields; settings: Fmt; text: ChartText;
  onOk: (fields: ChartFields) => void; onClose: () => void;
}) {
  const { t } = usePreferences();
  const c = t.sheets.charts;
  const d = c.data;
  const [draft, setDraft] = useState<ChartFields>(chart);
  const [range, setRange] = useState(shown(chart.src));
  const [pick, setPick] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);
  const errorText = useErrorText();
  const xy = draft.chart === 'scatter' || draft.chart === 'bubble';
  const si = Math.min(pick, draft.series.length - 1);
  const s = draft.series[si];

  /** Arma las series de un rango (y de qué lado van), conservando el formato de cada serie por su número. */
  const fromRange = async (text0: string, by: 'col' | 'row') => {
    setBusy(true);
    try {
      const res = await seriesForRange(workbookId, sheets, normalizeRef(text0, sheet.name), by, draft);
      if (res === 'bad' || res === 'empty') {
        setNote(res === 'bad' ? d.badRange : d.empty);
        return;
      }
      setNote(null);
      setRange(shown(res.src));
      setDraft({ ...draft, ...res });
      setPick(0);
    } catch (e) {
      setNote(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const editSeries = (patch: Partial<ChartSeries>) =>
    setDraft({ ...draft, src: null, series: draft.series.map((x, i) => (i === si ? { ...x, ...patch } : x)) });
  const move = (dir: -1 | 1) => {
    const j = si + dir;
    if (j < 0 || j >= draft.series.length) return;
    const list = [...draft.series];
    [list[si], list[j]] = [list[j]!, list[si]!];
    setDraft({ ...draft, src: null, series: list });
    setPick(j);
  };
  const add = () => {
    const last = draft.series[draft.series.length - 1];
    const next: ChartSeries = { ...(last ?? draft.series[0]!), name: '', name_ref: null, color: null, trend: null, hide: false, values: last?.values ?? '=#REF!' };
    setDraft({ ...draft, src: null, series: [...draft.series, next] });
    setPick(draft.series.length);
  };
  const remove = () => {
    if (draft.series.length <= 1) {
      setNote(d.noSeries);
      return;
    }
    setDraft({ ...draft, src: null, series: draft.series.filter((_, i) => i !== si) });
    setPick(Math.max(0, si - 1));
  };

  const nameText = s ? (s.name_ref ? `=${shown(s.name_ref)}` : s.name) : '';
  const footer = (
    <>
      <button type="button" className="rc-btn rc-btn--ghost" onClick={onClose}>{t.sheets.cancel}</button>
      <button type="button" className="rc-btn rc-btn--primary" disabled={error || busy} onClick={() => onOk(draft)}>{t.sheets.apply}</button>
    </>
  );
  return (
    <Modal title={d.title} onClose={onClose} wide footer={footer}>
      <div className="rc-chart-data">
        <div className="rc-form__field">
          <label htmlFor="rc-chart-range">{d.range}</label>
          <div className="rc-chart-data__row">
            <input id="rc-chart-range" className="rc-input" value={range} spellCheck={false} aria-describedby="rc-chart-range-hint"
              onChange={(e) => setRange(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void fromRange(range, draft.by); } }} />
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy || !range.trim()} onClick={() => void fromRange(range, draft.by)}>{d.apply}</button>
          </div>
          <small id="rc-chart-range-hint" className="rc-form__hint">{d.rangeHint}</small>
        </div>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy || !range.trim()}
          onClick={() => void fromRange(range, draft.by === 'col' ? 'row' : 'col')}>{d.switch}</button>
        {note && <p className="rc-sheet-find__status" role="status">{note}</p>}
        <div className="rc-chart-data__grid">
          <div>
            <div className="rc-sheet-find__head">
              <h3 className="rc-draw-format__sub" id="rc-chart-series-title">{d.series}</h3>
              <div className="rc-chart-data__row">
                <button type="button" className="rc-sheet-tool" aria-label={d.add} title={d.add} onClick={add}><Plus size={16} /></button>
                <button type="button" className="rc-sheet-tool" aria-label={d.remove} title={d.remove} onClick={remove}><Trash2 size={16} /></button>
                <button type="button" className="rc-sheet-tool" aria-label={d.up} title={d.up} disabled={si <= 0} onClick={() => move(-1)}><ArrowUp size={16} /></button>
                <button type="button" className="rc-sheet-tool" aria-label={d.down} title={d.down} disabled={si >= draft.series.length - 1} onClick={() => move(1)}><ArrowDown size={16} /></button>
              </div>
            </div>
            <ul className="rc-draw-pane" aria-labelledby="rc-chart-series-title">
              {draft.series.map((x, i) => (
                <li key={i} className={`rc-draw-pane__row${i === si ? ' is-selected' : ''}`}>
                  <button type="button" className="rc-draw-pane__name" aria-pressed={i === si} onClick={() => setPick(i)}>
                    {x.name || (x.name_ref ? shown(x.name_ref) : d.seriesN.replace('{n}', String(i + 1)))}
                  </button>
                </li>
              ))}
            </ul>
          </div>
          {s && (
            <div key={si}>
              <RefField id="rc-chart-sname" label={d.name} hint={d.nameHint} value={nameText}
                onSet={(v) => (v.trim().startsWith('=') ? editSeries({ name: '', name_ref: normalizeRef(v, sheet.name) || null }) : editSeries({ name: v.trim().slice(0, 255), name_ref: null }))} />
              <RefField id="rc-chart-svalues" label={xy ? d.y : d.values} value={shown(s.values)} onSet={(v) => editSeries({ values: normalizeRef(v, sheet.name) || '=#REF!' })} />
              <RefField id="rc-chart-scats" label={xy ? d.x : d.cats} value={shown(s.cats)} onSet={(v) => editSeries({ cats: normalizeRef(v, sheet.name) || null })} />
              {draft.chart === 'bubble' && (
                <RefField id="rc-chart-ssizes" label={d.sizes} value={shown(s.sizes)} onSet={(v) => editSeries({ sizes: normalizeRef(v, sheet.name) || null })} />
              )}
            </div>
          )}
        </div>
        <fieldset className="rc-draw-format__set">
          <legend>{d.blanks}</legend>
          <div className="rc-draw-format__row rc-draw-format__wrap" role="radiogroup" aria-label={d.blanks}>
            {(['gap', 'zero', 'span'] as const).map((b) => (
              <label key={b} className="rc-check">
                <input type="radio" name="rc-chart-blanks" checked={draft.blanks === b} onChange={() => setDraft({ ...draft, blanks: b })} />
                <span>{b === 'gap' ? d.blankGap : b === 'zero' ? d.blankZero : d.blankSpan}</span>
              </label>
            ))}
          </div>
          <label className="rc-check">
            <input type="checkbox" checked={draft.hidden_data} onChange={(e) => setDraft({ ...draft, hidden_data: e.target.checked })} />
            <span>{d.hidden}</span>
          </label>
        </fieldset>
        <ChartPreview workbookId={workbookId} sheetId={sheet.id} chart={draft} settings={settings} text={text} onError={setError} />
      </div>
    </Modal>
  );
}

/** Un campo de referencia que se aplica al salir de él o con Intro. */
function RefField({ id, label, hint, value, onSet }: { id: string; label: string; hint?: string; value: string; onSet: (v: string) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const done = () => {
    if (draft === null) return;
    setDraft(null);
    if (draft !== value) onSet(draft);
  };
  return (
    <div className="rc-form__field">
      <label htmlFor={id}>{label}</label>
      <input id={id} className="rc-input" value={draft ?? value} spellCheck={false} maxLength={1000} aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(e) => setDraft(e.target.value)} onBlur={done} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); done(); } }} />
      {hint && <small id={`${id}-hint`} className="rc-form__hint">{hint}</small>}
    </div>
  );
}
