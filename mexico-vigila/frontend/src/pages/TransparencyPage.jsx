import { useMemo, useState } from 'react';
import { apiGet, STATIC_MODE } from '../api/client';
import SourceNote from '../components/SourceNote';
import Sparkline from '../components/Sparkline';
import { Empty, ErrorState, Loading } from '../components/States';
import { fmtMoney, fmtNumber, fmtPct } from '../lib/format';
import { useApi } from '../lib/useApi';

const fmtAmount = (n, unit) => (unit === 'pesos' ? fmtMoney(n) : `${fmtNumber(n)} ${unit}`);

export default function TransparencyPage() {
  const facets = useApi('/api/transparency/facets');
  const records = useApi('/api/transparency/records');
  const [category, setCategory] = useState('');
  const [entity, setEntity] = useState('');
  const [concept, setConcept] = useState('');
  const [periods, setPeriods] = useState({ a: '', b: '' });
  const [cmp, setCmp] = useState(null);
  const [error, setError] = useState(null);

  const rows = useMemo(
    () =>
      (records.data?.items || []).filter(
        (r) => (!category || r.category === category) && (!entity || r.entity === entity) && (!concept || r.concept === concept),
      ),
    [records.data, category, entity, concept],
  );
  const concepts = useMemo(() => [...new Set((facets.data?.concepts || []).filter((c) => !entity || c.entity === entity).map((c) => c.concept))], [facets.data, entity]);
  const available = [...new Set(rows.map((r) => r.period))].sort();

  // En modo estático se compara en el navegador con los mismos registros.
  async function compare(e) {
    e.preventDefault();
    setError(null);
    try {
      if (STATIC_MODE) {
        const a = rows.find((r) => r.period === periods.a);
        const b = rows.find((r) => r.period === periods.b);
        setCmp({ a: [a], b: [b], difference: b.amount - a.amount, change_pct: a.amount ? ((b.amount - a.amount) / a.amount) * 100 : null, unit: a.unit, note: records.data.note, warnings: [] });
      } else {
        const q = new URLSearchParams({ entity, concept, period_a: periods.a, period_b: periods.b });
        setCmp(await apiGet(`/api/transparency/compare?${q}`));
      }
    } catch (err) {
      setError(err);
    }
  }

  return (
    <div className="stack">
      <section>
        <h1>Observatorio de transparencia</h1>
        <p className="muted">Presupuestos, contratos, auditorías, informes y resultados institucionales, cada dato con su fuente.</p>
        {facets.data && <div className="notice info">{facets.data.note}</div>}
      </section>
      {(facets.loading || records.loading) && <Loading />}
      {(facets.error || records.error) && <ErrorState error={facets.error || records.error} />}
      {facets.data && (
        <div className="card filters" role="search">
          <div className="field">
            <label htmlFor="t-cat">Categoría</label>
            <select id="t-cat" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Todas</option>
              {Object.entries(facets.data.categories).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="t-ent">Institución</label>
            <select id="t-ent" value={entity} onChange={(e) => { setEntity(e.target.value); setConcept(''); setCmp(null); }}>
              <option value="">Todas</option>
              {facets.data.entities.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="t-con">Concepto</label>
            <select id="t-con" value={concept} onChange={(e) => { setConcept(e.target.value); setCmp(null); }}>
              <option value="">Todos</option>
              {concepts.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </div>
        </div>
      )}
      {entity && concept && available.length > 1 && (
        <section className="card">
          <h2>Comparar periodos</h2>
          <Sparkline values={rows.map((r) => r.amount)} label={`Serie de ${concept}`} />
          <form className="filters" onSubmit={compare}>
            {['a', 'b'].map((k) => (
              <div className="field" key={k}>
                <label htmlFor={`p-${k}`}>Periodo {k.toUpperCase()}</label>
                <select id={`p-${k}`} value={periods[k]} onChange={(e) => setPeriods((s) => ({ ...s, [k]: e.target.value }))}>
                  <option value="">Seleccione…</option>
                  {available.map((p) => (
                    <option key={p}>{p}</option>
                  ))}
                </select>
              </div>
            ))}
            <button className="btn primary" type="submit" disabled={!periods.a || !periods.b || periods.a === periods.b}>
              Comparar
            </button>
          </form>
          {error && <ErrorState error={error} />}
          {cmp && (
            <div aria-live="polite" className="stack">
              {cmp.difference !== undefined && (
                <p style={{ fontSize: '1.15rem' }}>
                  {periods.a}: <strong>{fmtAmount(cmp.a[0].amount, cmp.unit)}</strong> → {periods.b}: <strong>{fmtAmount(cmp.b[0].amount, cmp.unit)}</strong> · variación{' '}
                  <strong>{fmtPct(cmp.change_pct)}</strong>
                </p>
              )}
              {cmp.warnings.map((w) => (
                <div className="notice warning" key={w}>
                  {w}
                </div>
              ))}
              <div className="notice info">{cmp.note}</div>
            </div>
          )}
        </section>
      )}
      {records.data && (
        <section className="card">
          <h2>Registros ({rows.length})</h2>
          {rows.length === 0 && <Empty>No hay registros con estos filtros.</Empty>}
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)">
            <table>
              <thead>
                <tr>
                  <th>Institución</th>
                  <th>Concepto</th>
                  <th>Periodo</th>
                  <th className="num">Cantidad</th>
                  <th>Fuente</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>
                      {r.entity} {r.is_demo && <span className="badge demo">Ficticio</span>}
                    </td>
                    <td>{r.concept}</td>
                    <td>{r.period}</td>
                    <td className="num">{fmtAmount(r.amount, r.unit)}</td>
                    <td>
                      <a href={r.source_url} target="_blank" rel="noopener noreferrer">
                        {r.source_title}
                      </a>
                      {r.locator && <div className="hint">{r.locator}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <SourceNote source="Cada registro enlaza a su documento de origen" />
        </section>
      )}
    </div>
  );
}
