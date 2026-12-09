import { useCallback, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { STATIC_MODE } from '../api/client';
import MexicoMap from '../components/MexicoMap';
import RiskLegend from '../components/RiskLegend';
import SourceNote from '../components/SourceNote';
import Sparkline from '../components/Sparkline';
import { ErrorState, Loading } from '../components/States';
import { fmtNumber, fmtPeriod } from '../lib/format';
import { useMeta } from '../lib/meta';
import { TREND_LABEL } from '../lib/risk';
import { useApi } from '../lib/useApi';

export function buildRiskQuery({ indicators, end, months, source }) {
  const q = new URLSearchParams({ indicators: [...indicators].sort().join(',') });
  if (!STATIC_MODE) {
    if (end) q.set('end', end);
    if (months && months !== 12) q.set('months', String(months));
    if (source) q.set('source', source);
  }
  return `/api/stats/risk?${q}`;
}

function StatePanel({ code, risk, indicators, months, meta }) {
  const st = risk?.states?.[code];
  const first = indicators[0];
  const series = useApi(code ? `/api/stats/series/${code}?indicator=${first}` : null);
  const municipal = useApi(code && !STATIC_MODE ? `/api/stats/municipal/${code}?indicator=${first}&months=${months}` : null);
  if (!code) return <p className="muted">Toque un estado en el mapa o elíjalo en el filtro para ver su explicación.</p>;
  if (!st) return <Loading />;
  return (
    <div className="stack">
      <div>
        <h2>{st.state_name}</h2>
        <span className="badge">{st.label}</span>
      </div>
      <p>{st.explanation}</p>
      {Object.values(st.indicators).map((e) => (
        <div key={e.indicator} className="card" style={{ padding: '0.75rem' }}>
          <strong>{meta?.indicators?.[e.indicator]}</strong>
          {e.rate_per_100k !== undefined ? (
            <ul style={{ margin: '0.3rem 0 0', paddingLeft: '1.1rem' }}>
              <li>
                Tasa: {e.rate_per_100k} por 100 mil hab. (IC 95%: {e.ci95_per_100k.join('–')})
              </li>
              <li>Nacional: {e.national_rate_per_100k} · razón {e.ratio_to_national}×</li>
              <li>Registros: {fmtNumber(e.events)} en {e.months_with_data} de {e.months_expected} meses</li>
              <li>Tendencia: {TREND_LABEL[e.trend?.direction] || '—'}</li>
              {!e.level_is_stable && <li>La clasificación es poco estable por el margen de error.</li>}
            </ul>
          ) : (
            <p className="hint">
              {fmtNumber(e.events)} registros en {e.months_with_data} de {e.months_expected} meses. Sin tasa calculable.
            </p>
          )}
        </div>
      ))}
      {series.data?.series?.length > 1 && (
        <div>
          <strong>Serie mensual: {meta?.indicators?.[first]}</strong>
          <Sparkline values={series.data.series.map((p) => p.count)} label={`Serie mensual de ${meta?.indicators?.[first]} en ${st.state_name}`} />
          <span className="hint">
            {fmtPeriod(series.data.series[0].period)} – {fmtPeriod(series.data.series.at(-1).period)}
          </span>
        </div>
      )}
      <div>
        <h3>Estadísticas municipales</h3>
        {STATIC_MODE && <p className="hint">Disponibles solo con servidor.</p>}
        {municipal.data && !municipal.data.available && <p className="hint">{municipal.data.note}</p>}
        {municipal.data?.available && (
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)">
            <table>
              <caption className="visually-hidden">Registros por municipio</caption>
              <thead>
                <tr>
                  <th>Municipio</th>
                  <th className="num">Registros</th>
                </tr>
              </thead>
              <tbody>
                {municipal.data.rows.slice(0, 15).map((r) => (
                  <tr key={r.mun_code}>
                    <td>{r.mun_name}</td>
                    <td className="num">{fmtNumber(r.count)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="hint">{municipal.data.note}</p>
          </div>
        )}
      </div>
    </div>
  );
}

export default function MapPage() {
  const meta = useMeta();
  const [params, setParams] = useSearchParams();
  const [indicators, setIndicators] = useState(['homicidios']);
  const [end, setEnd] = useState('');
  const [months, setMonths] = useState(12);
  const [source, setSource] = useState('');
  const [showAlerts, setShowAlerts] = useState(true);
  const [showCivil, setShowCivil] = useState(true);
  const selected = params.get('estado');
  const setSelected = useCallback((code) => setParams(code ? { estado: code } : {}), [setParams]);

  const query = buildRiskQuery({ indicators, end, months, source });
  const risk = useApi(query);
  const alerts = useApi('/api/alerts');
  const shownAlerts = useMemo(
    () => (alerts.data?.items || []).filter((a) => (a.kind === 'proteccion_civil' ? showCivil : showAlerts)),
    [alerts.data, showAlerts, showCivil],
  );
  const ds = meta.data?.dataset;
  const toggleIndicator = (k) =>
    setIndicators((cur) => (cur.includes(k) ? (cur.length > 1 ? cur.filter((x) => x !== k) : cur) : [...cur, k]));

  if (meta.loading) return <Loading />;
  if (meta.error) return <ErrorState error={meta.error} onRetry={meta.reload} />;

  const counts = risk.data
    ? Object.values(risk.data.states).reduce((acc, s) => ({ ...acc, [s.level]: (acc[s.level] || 0) + 1 }), {})
    : {};

  return (
    <div className="stack">
      <section>
        <h1>Mapa nacional de seguridad</h1>
        <p className="muted">
          Evaluación territorial basada en registros oficiales históricos. Describe lo que se denunció en el pasado; no predice
          hechos ni califica a las personas que viven en cada lugar.
        </p>
        <div className="notice warning">
          <strong>Ningún territorio es completamente seguro.</strong> Esta herramienta no ofrece rutas libres de violencia y no
          muestra ubicaciones de víctimas ni de denunciantes.
        </div>
      </section>

      <form className="card filters" aria-label="Filtros del mapa" onSubmit={(e) => e.preventDefault()}>
        <fieldset style={{ gridColumn: '1 / -1', margin: 0 }}>
          <legend>Tipo de delito (capas)</legend>
          <div className="row">
            {Object.entries(meta.data.indicators).map(([k, v]) => (
              <label key={k} className="check">
                <input type="checkbox" checked={indicators.includes(k)} onChange={() => toggleIndicator(k)} />
                <span>{v}</span>
              </label>
            ))}
          </div>
          {indicators.length > 1 && <p className="hint">Con varias capas se usa un índice combinado (media geométrica de las razones contra la tasa nacional).</p>}
        </fieldset>
        <div className="field">
          <label htmlFor="f-estado">Estado</label>
          <select id="f-estado" value={selected || ''} onChange={(e) => setSelected(e.target.value)}>
            <option value="">Todo el país</option>
            {meta.data.states.map((s) => (
              <option key={s.code} value={s.code}>
                {s.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="f-end">Periodo: mes final</label>
          <input id="f-end" type="month" value={end} disabled={STATIC_MODE} onChange={(e) => setEnd(e.target.value)} max={ds?.latest_period || undefined} />
        </div>
        <div className="field">
          <label htmlFor="f-months">Ventana</label>
          <select id="f-months" value={months} disabled={STATIC_MODE} onChange={(e) => setMonths(Number(e.target.value))}>
            {[3, 6, 12, 24].map((m) => (
              <option key={m} value={m}>
                {m} meses
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="f-source">Institución de origen</label>
          <select id="f-source" value={source} disabled={STATIC_MODE} onChange={(e) => setSource(e.target.value)}>
            <option value="">Todas</option>
            {(ds?.available_sources || []).map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <span className="label">Otras capas</span>
          <label className="check">
            <input type="checkbox" checked={showAlerts} onChange={(e) => setShowAlerts(e.target.checked)} />
            <span>Alertas oficiales</span>
          </label>
          <label className="check">
            <input type="checkbox" checked={showCivil} onChange={(e) => setShowCivil(e.target.checked)} />
            <span>Protección civil</span>
          </label>
        </div>
      </form>

      <div className="map-layout">
        <div>
          {risk.error && <ErrorState error={risk.error} onRetry={risk.reload} />}
          <MexicoMap risk={risk.data} selected={selected} onSelect={setSelected} alerts={shownAlerts} label="Mapa interactivo de riesgo estadístico por estado" />
          {risk.data && (
            <p className="hint" aria-live="polite">
              Periodo: {risk.data.period ? `${risk.data.period.months} meses al ${fmtPeriod(risk.data.period.end)}` : 'sin datos'} · Elevado:{' '}
              {counts.elevado || 0} · Moderado: {counts.moderado || 0} · Bajo: {counts.bajo || 0} · Información insuficiente:{' '}
              {counts.insuficiente || 0}
            </p>
          )}
          <SourceNote source={ds?.sources?.[0]?.name || '—'} url={ds?.sources?.[0]?.url || undefined} updated={ds?.updated_at} demo={ds?.is_demo}>
            Mapa base © OpenStreetMap. Geometría estatal: Natural Earth (dominio público). Alertas: emisor indicado en cada una.
          </SourceNote>
        </div>
        <aside className="stack">
          <section className="card" aria-labelledby="h-leyenda">
            <h2 id="h-leyenda">¿Qué significa cada color?</h2>
            <RiskLegend levels={meta.data.risk_levels} />
          </section>
          <section className="card" aria-live="polite" aria-labelledby="h-detalle">
            <h2 id="h-detalle" className="visually-hidden">
              Detalle del estado
            </h2>
            <StatePanel code={selected} risk={risk.data} indicators={indicators} months={months} meta={meta.data} />
          </section>
          {risk.data && (
            <section className="card">
              <h2>Tabla de estados</h2>
              <p className="hint">Alternativa accesible al mapa.</p>
              <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)" style={{ maxHeight: 320, overflowY: 'auto' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Estado</th>
                      <th>Clasificación</th>
                      <th className="num">Razón</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.values(risk.data.states).map((s) => (
                      <tr key={s.state_code}>
                        <td>
                          <button type="button" className="btn ghost" style={{ minHeight: 32, padding: '0.1rem 0.4rem' }} onClick={() => setSelected(s.state_code)}>
                            {s.state_name}
                          </button>
                        </td>
                        <td>{s.label}</td>
                        <td className="num">{s.composite_ratio ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
