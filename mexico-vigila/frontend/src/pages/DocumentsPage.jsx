import { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiGet, apiSend, STATIC_MODE } from '../api/client';
import { Empty, ErrorState, Loading } from '../components/States';
import { fmtDate } from '../lib/format';
import { useApi } from '../lib/useApi';
import { AnalysisView } from './DocumentDetail';

function Highlight({ text }) {
  // El servidor marca coincidencias con «»; se muestran como <mark> sin insertar HTML.
  const parts = text.split(/(«[^»]*»)/g);
  return parts.map((p, i) => (p.startsWith('«') ? <mark key={i}>{p.slice(1, -1)}</mark> : <span key={i}>{p}</span>));
}

export default function DocumentsPage() {
  const docs = useApi('/api/documents');
  const [q, setQ] = useState('');
  const [results, setResults] = useState(null);
  const [cmp, setCmp] = useState({ a: '', b: '' });
  const [comparison, setComparison] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const run = async (fn) => {
    setError(null);
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <section>
        <h1>Inteligencia documental</h1>
        <p className="muted">
          Documentos oficiales analizados localmente: fechas, cifras, resúmenes con cita de página, comparaciones y datos
          faltantes. Distinguimos información oficial, declaraciones públicas y reportes ciudadanos.
        </p>
      </section>
      {error && <ErrorState error={error} />}
      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <section className="card">
          <h2>Buscar en los documentos</h2>
          <form
            className="row"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => setResults(await apiGet(`/api/documents-search?q=${encodeURIComponent(q)}`)));
            }}
          >
            <label htmlFor="doc-q" className="visually-hidden">
              Términos de búsqueda
            </label>
            <input id="doc-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="p. ej. homicidio 2025" style={{ flex: 1 }} disabled={STATIC_MODE} />
            <button className="btn primary" type="submit" disabled={!q.trim() || busy || STATIC_MODE}>
              Buscar
            </button>
          </form>
          {results && (
            <ul className="list" aria-live="polite">
              {results.results.length === 0 && <li className="muted">Sin resultados.</li>}
              {results.results.map((r, i) => (
                <li key={i}>
                  <Link to={`/documentos/${r.document_id}`}>{r.title}</Link> <span className="badge">p. {r.page}</span>
                  <div className="hint">
                    <Highlight text={r.snippet} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="card">
          <h2>Analizar un documento propio</h2>
          <p className="hint">PDF con texto, TXT o MD (máx. 25 MB). El archivo no se guarda.</p>
          <input
            type="file"
            accept=".pdf,.txt,.md,application/pdf,text/plain"
            aria-label="Documento a analizar"
            disabled={STATIC_MODE || busy}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const form = new FormData();
              form.append('file', f);
              run(async () => setAnalysis(await apiSend('/api/documents/analyze', { form })));
            }}
          />
          {busy && <Loading label="Analizando…" />}
        </section>
      </div>
      {analysis && (
        <section className="card">
          <div className="card-head">
            <h2>Resultado del análisis</h2>
            <button className="btn ghost" type="button" onClick={() => setAnalysis(null)}>
              Cerrar
            </button>
          </div>
          <AnalysisView analysis={analysis} />
        </section>
      )}
      <section className="card">
        <h2>Documentos importados</h2>
        {docs.loading && <Loading />}
        {docs.error && <ErrorState error={docs.error} onRetry={docs.reload} />}
        {docs.data?.items.length === 0 && <Empty>No hay documentos importados.</Empty>}
        {docs.data?.items.length > 0 && (
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)">
            <table>
              <thead>
                <tr>
                  <th>Documento</th>
                  <th>Institución</th>
                  <th>Tipo de fuente</th>
                  <th>Publicación</th>
                  <th className="num">Páginas</th>
                </tr>
              </thead>
              <tbody>
                {docs.data.items.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <Link to={`/documentos/${d.id}`}>{d.title}</Link> {d.is_demo && <span className="badge demo">Ficticio</span>}
                    </td>
                    <td>{d.publisher}</td>
                    <td>{d.source_type_label.split(' (')[0]}</td>
                    <td>{fmtDate(d.published_on)}</td>
                    <td className="num">{d.pages}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section className="card">
        <h2>Comparar cifras entre dos documentos</h2>
        <form
          className="filters"
          onSubmit={(e) => {
            e.preventDefault();
            run(async () => setComparison(await apiSend('/api/documents/compare', { json: { a: Number(cmp.a), b: Number(cmp.b) } })));
          }}
        >
          {['a', 'b'].map((k) => (
            <div className="field" key={k}>
              <label htmlFor={`cmp-${k}`}>Documento {k.toUpperCase()}</label>
              <select id={`cmp-${k}`} value={cmp[k]} onChange={(e) => setCmp((s) => ({ ...s, [k]: e.target.value }))}>
                <option value="">Seleccione…</option>
                {docs.data?.items.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title}
                  </option>
                ))}
              </select>
            </div>
          ))}
          <button className="btn primary" type="submit" disabled={!cmp.a || !cmp.b || cmp.a === cmp.b || busy || STATIC_MODE}>
            Comparar
          </button>
        </form>
        {comparison && (
          <div className="stack" aria-live="polite">
            <div className="notice info">{comparison.note}</div>
            <h3>Posibles inconsistencias ({comparison.possible_inconsistencies.length})</h3>
            {comparison.possible_inconsistencies.length === 0 && <p className="muted">No se encontraron diferencias entre cifras comparables.</p>}
            <ul className="list">
              {comparison.possible_inconsistencies.map((p, i) => (
                <li key={i}>
                  <strong>{p.indicator}</strong> ({p.period || 'periodo no identificado'}) — A: {p.a.text} (p. {p.a.page}) · B: {p.b.text} (p.{' '}
                  {p.b.page}) · diferencia {(p.relative_difference * 100).toFixed(1)}% · confianza {p.confidence_label}
                  <div className="hint">A: «{p.a.context}»</div>
                  <div className="hint">B: «{p.b.context}»</div>
                </li>
              ))}
            </ul>
            <h3>Cifras coincidentes ({comparison.consistent.length})</h3>
            <ul className="list">
              {comparison.consistent.map((p, i) => (
                <li key={i}>
                  {p.indicator}: {p.a.text} (A p. {p.a.page}) = {p.b.text} (B p. {p.b.page})
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}
