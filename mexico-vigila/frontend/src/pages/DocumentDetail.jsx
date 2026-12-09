import { Link, useParams } from 'react-router-dom';
import SourceNote from '../components/SourceNote';
import { ErrorState, Loading } from '../components/States';
import { fmtNumber } from '../lib/format';
import { useApi } from '../lib/useApi';

export function AnalysisView({ analysis }) {
  const c = analysis.classification;
  return (
    <div className="stack">
      <div className="notice info">{analysis.disclaimer}</div>
      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <section>
          <h3>Resumen (citas textuales)</h3>
          {analysis.summary.length === 0 && <p className="muted">Sin oraciones suficientes para resumir.</p>}
          {analysis.summary.map((s, i) => (
            <p className="quote" key={i}>
              {s.text} <span className="badge">p. {s.page}</span>
            </p>
          ))}
          <h3>Clasificación</h3>
          <p>
            {c.type} · confianza {c.confidence_label} ({c.confidence}){c.matched?.length > 0 && ` · términos: ${c.matched.join(', ')}`}
          </p>
          <p className="hint">{c.note}</p>
        </section>
        <section>
          <h3>Información faltante</h3>
          <ul className="list">
            {analysis.missing_information.map((m) => (
              <li key={m.field}>
                {m.present ? '✓' : '✗'} {m.label} {!m.present && <span className="badge warn">No encontrado</span>}
              </li>
            ))}
          </ul>
        </section>
      </div>
      <section>
        <h3>Fechas identificadas ({analysis.dates.length})</h3>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)">
          <table>
            <thead>
              <tr>
                <th>Texto</th>
                <th>Interpretación</th>
                <th className="num">Página</th>
              </tr>
            </thead>
            <tbody>
              {analysis.dates.slice(0, 40).map((d, i) => (
                <tr key={i}>
                  <td>{d.text}</td>
                  <td>{d.normalized}</td>
                  <td className="num">{d.page}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section>
        <h3>Cifras identificadas ({analysis.figures.length})</h3>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)">
          <table>
            <thead>
              <tr>
                <th>Cifra</th>
                <th>Indicador</th>
                <th>Periodo</th>
                <th className="num">Página</th>
                <th>Contexto</th>
              </tr>
            </thead>
            <tbody>
              {analysis.figures.slice(0, 60).map((f, i) => (
                <tr key={i}>
                  <td>
                    {f.text}
                    <div className="hint">{fmtNumber(f.value)} {f.unit}</div>
                  </td>
                  <td>{f.indicator || '—'}</td>
                  <td>{f.period || '—'}</td>
                  <td className="num">{f.page}</td>
                  <td className="hint">{f.context}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export default function DocumentDetail() {
  const { id } = useParams();
  const d = useApi(`/api/documents/${Number(id)}`);
  if (d.loading) return <Loading />;
  if (d.error) return <ErrorState error={d.error} />;
  const doc = d.data;
  return (
    <article className="stack">
      <Link to="/documentos">← Documentos</Link>
      <header className="card">
        <div className="row">
          <span className="badge">{doc.source_type_label}</span>
          {doc.doc_type_label && <span className="badge">{doc.doc_type_label}</span>}
          {doc.is_demo && <span className="badge demo">Documento ficticio</span>}
        </div>
        <h1>{doc.title}</h1>
        <SourceNote source={doc.publisher} url={doc.source_url || undefined} updated={doc.published_on}>
          {doc.pages} páginas · huella SHA-256 {doc.sha256.slice(0, 16)}…
        </SourceNote>
      </header>
      <section className="card">
        <AnalysisView analysis={doc.analysis} />
      </section>
    </article>
  );
}
