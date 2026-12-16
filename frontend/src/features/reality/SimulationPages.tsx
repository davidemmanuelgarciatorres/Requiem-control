import { useState, type FormEvent } from 'react';
import { FlaskConical, ListChecks, RefreshCw, ShieldAlert } from 'lucide-react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { LineChart } from '../../components/charts/LineChart';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { ErrorState, Skeleton } from '../../components/ui/States';
import { api, ApiError } from '../../lib/api';
import { formatCurrency, formatDate, formatPercent, interpolate } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';
import { PageHeader } from '../modules/PageHeader';
import { useFormatters } from './RealityPage';
import type { Kpis, ScenarioName, SimulationDetail } from './types';

const SCENARIOS: ScenarioName[] = ['conservative', 'expected', 'optimistic'];
// Colores del tema (cambian con el negro y el blanco; ver styles/tokens.css).
const COLORS: Record<ScenarioName, string> = { conservative: 'var(--rc-danger)', expected: 'var(--rc-accent)', optimistic: 'var(--rc-chart-2)' };

function useRealityError() {
  const { t } = usePreferences();
  return (e: unknown) => (e instanceof ApiError && (t.reality.errors as Record<string, string>)[e.code]) || errorMessage(t, e);
}

/** Lista + creación. Acepta ?template=…&o={json}&q=… (desde el asistente). */
export function SimulationsPage() {
  const { t, lang } = usePreferences();
  const r = t.reality;
  const { session, can } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const list = useApiResource<{ id: string; title: string; template: string; latest_version: number; updated_at: string }[]>('/simulations', session?.active_organization?.id);
  const [question, setQuestion] = useState(params.get('q') ?? '');
  const [template, setTemplate] = useState<string>(params.get('template') ?? '');
  const [overrides, setOverrides] = useState<Record<string, number>>(() => {
    try {
      return JSON.parse(params.get('o') ?? '{}') as Record<string, number>;
    } catch {
      return {};
    }
  });
  const [noMatch, setNoMatch] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errText = useRealityError();

  const interpret = async (e: FormEvent) => {
    e.preventDefault();
    setNoMatch(false);
    const res = await api<{ match: { template: string; overrides: Record<string, number> } | null }>('/simulations/interpret', { method: 'POST', body: { question } });
    if (res.match) {
      setTemplate(res.match.template);
      setOverrides(res.match.overrides);
    } else setNoMatch(true);
  };
  const create = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      const s = await api<SimulationDetail>('/simulations', {
        method: 'POST',
        body: { template, title: String(data.get('title') || (r.templates as Record<string, string>)[template]), question: question || null, overrides, horizon: Number(data.get('horizon')) },
      });
      navigate(`/simulations/${s.id}`);
    } catch (err) {
      setError(errText(err));
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader eyebrow={t.nav.sectionOperate} title={r.simTitle} lead={r.simLead} />
      <div className="rc-grid rc-grid--2">
        {can('agents.run') && (
          <Card className="rc-span-2" title={<span className="rc-inline-icon"><FlaskConical size={16} aria-hidden="true" />{r.askLabel}</span>}>
            <form className="rc-row rc-wrap" onSubmit={(e) => void interpret(e)}>
              <label className="sr-only" htmlFor="sim-q">{r.askLabel}</label>
              <input id="sim-q" className="rc-input" style={{ flex: '1 1 280px' }} value={question} maxLength={500}
                placeholder={r.askPlaceholder} onChange={(e) => setQuestion(e.target.value)} />
              <Button type="submit" variant="glass" disabled={!question.trim()}>{r.askSubmit}</Button>
            </form>
            {noMatch && <p className="rc-list__meta" role="status">{r.askNoMatch}</p>}
            <p className="rc-field__label">{r.orPick}</p>
            <div className="rc-chips" role="group" aria-label={r.orPick}>
              {Object.entries(r.templates).map(([k, v]) => (
                <button key={k} type="button" className="rc-chip" aria-pressed={template === k} onClick={() => { setTemplate(k); setOverrides({}); }}>{v}</button>
              ))}
            </div>
            {template && (
              <form className="rc-form--inline" onSubmit={(e) => void create(e)}>
                <div className="rc-field">
                  <label className="rc-field__label" htmlFor="sim-title">{r.titleLabel}</label>
                  <input id="sim-title" name="title" className="rc-input" maxLength={160} defaultValue={(r.templates as Record<string, string>)[template]} key={template} />
                </div>
                <div className="rc-field" style={{ flex: '0 0 120px' }}>
                  <label className="rc-field__label" htmlFor="sim-h">{r.horizon}</label>
                  <input id="sim-h" name="horizon" className="rc-input" type="number" min={3} max={36} defaultValue={12} />
                </div>
                <Button type="submit" variant="primary" loading={busy} style={{ marginBottom: 2 }}>{r.create}</Button>
              </form>
            )}
            {Object.keys(overrides).length > 0 && (
              <p className="rc-list__meta">{Object.entries(overrides).map(([k, v]) => `${(r.a as Record<string, string>)[k] ?? k}: ${v}`).join(' · ')}</p>
            )}
            {error && <p className="rc-form__error" role="alert">{error}</p>}
          </Card>
        )}
        <Card className="rc-span-2" title={r.recent}>
          {list.loading && <Skeleton height={80} />}
          {list.data?.length === 0 && <p className="rc-list__meta">{r.none}</p>}
          <ul className="rc-list">
            {list.data?.map((s) => (
              <li key={s.id} className="rc-list__item">
                <div className="rc-list__main">
                  <Link className="rc-list__title rc-link" to={`/simulations/${s.id}`}>{s.title}</Link>
                  <span className="rc-list__meta">{(r.templates as Record<string, string>)[s.template]} · {interpolate(r.version, { n: s.latest_version })} · {formatDate(new Date(s.updated_at), lang, { dateStyle: 'medium' })}</span>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}

function AssumptionsEditor({ sim, onDone }: { sim: SimulationDetail; onDone: (s: SimulationDetail) => void }) {
  const { t } = usePreferences();
  const r = t.reality;
  const { can } = useAuth();
  const errText = useRealityError();
  const fmt = useFormatters();
  // El componente se vuelve a montar por versión (key), así que el estado inicial sale de las props.
  const [vals, setVals] = useState(() =>
    Object.fromEntries(sim.current.inputs.assumptions.map((a) => [a.key, { low: a.low, base: a.base, high: a.high }])),
  );
  const [horizon, setHorizon] = useState(sim.current.inputs.horizon);
  const [refresh, setRefresh] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (key: string, part: 'low' | 'base' | 'high', raw: string) =>
    setVals((v) => {
      const cur = v[key] ?? { low: null, base: null, high: null };
      return { ...v, [key]: { ...cur, [part]: raw === '' ? null : Number(raw) } };
    });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const overrides: Record<string, { low?: number; base?: number; high?: number }> = {};
    for (const a of sim.current.inputs.assumptions) {
      const v = vals[a.key];
      if (!v || (v.low === a.low && v.base === a.base && v.high === a.high)) continue;
      overrides[a.key] = Object.fromEntries((['low', 'base', 'high'] as const).filter((p) => v[p] !== null && v[p] !== undefined).map((p) => [p, v[p] as number]));
    }
    setBusy(true);
    setError(null);
    try {
      onDone(await api<SimulationDetail>(`/simulations/${sim.id}/recalculate`, { method: 'POST', body: { overrides, horizon, refresh_data: refresh } }));
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  };
  const editable = can('agents.run');
  return (
    <Card className="rc-span-2" title={r.assumptions} subtitle={r.assumptionsHint}>
      <form onSubmit={(e) => void submit(e)}>
        <ul className="rc-assumptions">
          {sim.current.inputs.assumptions.map((a) => {
            const label = (r.a as Record<string, string>)[a.key] ?? a.key;
            const step = a.unit === 'pct' || a.unit === 'ratio' ? 0.01 : a.unit === 'money' ? 'any' : 1;
            return (
              <li key={a.key} className={`rc-assumption${a.required && a.base === null ? ' is-missing' : ''}`}>
                <div className="rc-assumption__head">
                  <span className="rc-assumption__label">{label}{a.required && ' *'}{a.unit === 'pct' && <span className="rc-list__meta"> (0.10 = 10 %)</span>}</span>
                  <Badge tone={a.source === 'missing' ? 'warning' : a.source === 'default' ? 'outline' : 'accent'}>{r.provenance[a.source]}</Badge>
                </div>
                {a.calibration && a.base !== null && (
                  <p className="rc-list__meta rc-calibration">
                    {interpolate(r.calibrationHint, { ratio: a.calibration.ratio, n: a.calibration.evidence })}{' '}
                    {editable && <button type="button" className="rc-link" onClick={() => set(a.key, 'base', String(Math.round((a.base ?? 0) * a.calibration!.ratio * 100) / 100))}>{r.applyCalibration}</button>}
                  </p>
                )}
                <div className="rc-assumption__inputs">
                  {(['low', 'base', 'high'] as const).map((p) => (
                    <label key={p} className="rc-assumption__input">
                      <span className="rc-list__meta">{r[p]}</span>
                      <input className="rc-input rc-input--sm" type="number" step={step} aria-label={`${label}: ${r[p]}`} disabled={!editable}
                        value={vals[a.key]?.[p] ?? ''} onChange={(e) => set(a.key, p, e.target.value)} />
                    </label>
                  ))}
                </div>
                {a.base !== null && a.unit === 'money' && <span className="sr-only">{fmt(a.base, 'money')}</span>}
              </li>
            );
          })}
        </ul>
        {editable && (
          <div className="rc-row rc-wrap" style={{ marginTop: 12 }}>
            <div className="rc-field" style={{ flex: '0 0 140px' }}>
              <label className="rc-field__label" htmlFor="h">{r.horizon}</label>
              <input id="h" className="rc-input" type="number" min={3} max={36} value={horizon} onChange={(e) => setHorizon(Number(e.target.value))} />
            </div>
            <label className="rc-service"><input type="checkbox" checked={refresh} onChange={(e) => setRefresh(e.target.checked)} /> {r.refreshData}</label>
            <Button type="submit" variant="primary" icon={<RefreshCw size={15} />} loading={busy}>{r.recalc}</Button>
          </div>
        )}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
      </form>
    </Card>
  );
}

function KpiValue({ k, field }: { k: Kpis; field: keyof Kpis }) {
  const { t, lang } = usePreferences();
  const r = t.reality;
  const v = k[field];
  if (field === 'payback_month' || field === 'first_negative_cash_month' || field === 'breakeven_month') {
    return <>{v ? interpolate(r.monthN, { n: v }) : field === 'first_negative_cash_month' ? '—' : r.never}</>;
  }
  if (field === 'roi') return <>{v === null ? '—' : formatPercent(v as number, lang)}</>;
  return <>{formatCurrency(v as number, lang)}</>;
}

export function SimulationPage() {
  const { simulationId } = useParams();
  const { t, lang } = usePreferences();
  const r = t.reality;
  const { session, can } = useAuth();
  const navigate = useNavigate();
  const errText = useRealityError();
  const [version, setVersion] = useState<number | null>(null);
  const res = useApiResource<SimulationDetail>(`/simulations/${simulationId}${version ? `?version=${version}` : ''}`, session?.active_organization?.id);
  const [local, setLocal] = useState<SimulationDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const s = local ?? res.data;
  const results = s?.current.results;

  const toPlan = async () => {
    setError(null);
    try {
      const p = await api<{ id: string }>(`/simulations/${s!.id}/plan`, { method: 'POST', body: { version: s!.current.version } });
      navigate(`/plans/${p.id}`);
    } catch (e) {
      setError(errText(e));
    }
  };

  return (
    <>
      <PageHeader eyebrow={r.simTitle} title={s?.title ?? r.simTitle} lead={s ? `${(r.templates as Record<string, string>)[s.template]} · ${interpolate(r.version, { n: s.current.version })}` : undefined} />
      {res.loading && !s && <Card><Skeleton height={240} /></Card>}
      {res.error != null && <Card><ErrorState title={errorMessage(t, res.error)} onRetry={res.reload} /></Card>}
      {s && results && (
        <div className="rc-grid rc-grid--2">
          <p className="rc-notice rc-span-2" role="note"><ShieldAlert size={16} aria-hidden="true" /><span>{r.estimateWarning}</span></p>
          {s.versions.length > 1 && (
            <div className="rc-row rc-wrap rc-span-2" role="group" aria-label={r.versions}>
              {s.versions.map((v) => (
                <button key={v.version} type="button" className="rc-chip" aria-pressed={v.version === s.current.version} onClick={() => { setLocal(null); setVersion(v.version); }}>
                  {interpolate(r.version, { n: v.version })}
                </button>
              ))}
            </div>
          )}
          {results.status === 'needs_input' && (
            <p className="rc-notice rc-notice--warning rc-span-2" role="alert">
              <span>{r.needsInput} <strong>{results.missing.map((k) => (r.a as Record<string, string>)[k] ?? k).join(', ')}</strong></span>
            </p>
          )}
          {results.status === 'ok' && (
            <>
              <Card className="rc-span-2" title={r.scenarioHint}>
                <div className="rc-table-wrap">
                  <table className="rc-table">
                    <thead><tr><th scope="col" />{SCENARIOS.map((sc) => <th key={sc} scope="col">{r.scenarios[sc]}</th>)}</tr></thead>
                    <tbody>
                      {(['incremental_profit', 'investment', 'payback_month', 'breakeven_month', 'roi', 'min_cash', 'first_negative_cash_month'] as const).map((f) => (
                        <tr key={f}><th scope="row">{r.kpi[f]}</th>{SCENARIOS.map((sc) => <td key={sc} className="rc-tabular"><KpiValue k={results.scenarios[sc].kpis} field={f} /></td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
              <Card className="rc-span-2" title={r.cashChart}>
                <LineChart
                  ariaLabel={r.cashChart}
                  labels={results.baseline.months.map((m) => String(m.month))}
                  formatValue={(v) => formatCurrency(v, lang, 'MXN', true)}
                  series={[
                    ...SCENARIOS.map((sc) => ({ name: r.scenarios[sc], values: results.scenarios[sc].months.map((m) => m.cash), color: COLORS[sc] })),
                    { name: r.baseline, values: results.baseline.months.map((m) => m.cash), color: 'var(--rc-text-muted)', dashed: true },
                  ]}
                />
              </Card>
              <Card title={r.sensitivity} subtitle={r.sensitivityHint}>
                <ul className="rc-sens">
                  {results.sensitivity.slice(0, 6).map((x) => {
                    const max = results.sensitivity[0]?.swing || 1;
                    return (
                      <li key={x.key}>
                        <span>{(r.a as Record<string, string>)[x.key] ?? x.key}</span>
                        <span className="rc-sens__bar"><span style={{ width: `${Math.max(4, (x.swing / max) * 100)}%` }} /></span>
                        <span className="rc-tabular">{formatCurrency(x.swing, lang, 'MXN', true)}</span>
                      </li>
                    );
                  })}
                </ul>
                {results.invalidators.length > 0 && (
                  <p className="rc-list__meta"><strong>{r.invalidators}:</strong> {interpolate(r.invalidatorsBody, { list: results.invalidators.map((k) => (r.a as Record<string, string>)[k] ?? k).join(', ') })}</p>
                )}
              </Card>
              <Card title={r.confidence} actions={<Badge tone={results.confidence.level === 'high' ? 'success' : results.confidence.level === 'medium' ? 'accent' : 'warning'}>{r.confidenceLevels[results.confidence.level]}</Badge>}>
                <ul className="rc-list__meta rc-ai-costs__list">
                  {results.confidence.reasons.map((x) => (
                    <li key={x.code}>{interpolate((r.reasons as Record<string, string>)[x.code] ?? x.code, { ...x.params, pct: formatPercent(x.params.share ?? 0, lang, 0) })}</li>
                  ))}
                </ul>
                <h3 className="rc-field__label">{r.montecarlo}</h3>
                {results.montecarlo.available ? (
                  <p className="rc-list__meta">
                    {interpolate(r.mcAvailable, {
                      runs: results.montecarlo.runs,
                      p10: formatCurrency(results.montecarlo.total_profit.p10, lang, 'MXN', true),
                      p50: formatCurrency(results.montecarlo.total_profit.p50, lang, 'MXN', true),
                      p90: formatCurrency(results.montecarlo.total_profit.p90, lang, 'MXN', true),
                      prob: formatPercent(results.montecarlo.prob_negative_cash, lang),
                    })} {r.mcNote}
                  </p>
                ) : <p className="rc-list__meta">{interpolate(r.mcUnavailable, { months: results.montecarlo.history_months })}</p>}
              </Card>
              <Card className="rc-span-2" title={r.dataUsed}>
                <ul className="rc-list__meta rc-ai-costs__list">
                  {results.data_used.map((d) => <li key={d.key}>{(r.fields as Record<string, string>)[d.key] ?? (r.nodes as Record<string, string>)[d.key] ?? d.key}: {String(d.value)} · {r.provenance[d.provenance]} ({d.source})</li>)}
                </ul>
                <details>
                  <summary className="rc-list__meta">{r.calculations}</summary>
                  <ul className="rc-list__meta rc-ai-costs__list">{results.calculations.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
                </details>
              </Card>
            </>
          )}
          <AssumptionsEditor key={s.current.id} sim={s} onDone={(n) => { setVersion(null); setLocal(n); }} />
          <div className="rc-row rc-wrap rc-span-2">
            {s.plan_id && <Link className="rc-btn rc-btn--glass" to={`/plans/${s.plan_id}`}>{r.viewPlan}</Link>}
            {results.status === 'ok' && can('agents.run') && (
              <Button variant="primary" icon={<ListChecks size={15} />} onClick={() => void toPlan()}>{r.createPlan}</Button>
            )}
          </div>
          {error && <p className="rc-form__error rc-span-2" role="alert">{error}</p>}
        </div>
      )}
    </>
  );
}
