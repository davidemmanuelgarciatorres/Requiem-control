import { Link, useParams } from 'react-router-dom';
import { ErrorState, Loading } from '../components/States';
import { fmtDate } from '../lib/format';
import { useApi } from '../lib/useApi';

export default function VerificationDetail() {
  const { slug } = useParams();
  const v = useApi(`/api/verifications/${encodeURIComponent(slug)}`);
  if (v.loading) return <Loading />;
  if (v.error) return <ErrorState error={v.error} />;
  const d = v.data;
  return (
    <article className="stack">
      <Link to="/verificador">← Verificador</Link>
      {d.is_demo && <div className="notice warning">Ejemplo FICTICIO para mostrar el formato. No se refiere a ninguna persona ni dato real.</div>}
      <header className="card">
        <div className="row">
          <span className="badge emerald" style={{ fontSize: '1rem' }}>
            {d.rating_label}
          </span>
          <span className="badge">{d.venue_label}</span>
        </div>
        <p className="quote" style={{ fontSize: '1.2rem' }}>
          «{d.claim}»
        </p>
        <p className="hint">
          {d.speaker}
          {d.speaker_role ? `, ${d.speaker_role}` : ''} · {fmtDate(d.claim_date)} · Fuente original:{' '}
          <a href={d.original_source_url} target="_blank" rel="noopener noreferrer">
            {d.original_source_title}
          </a>
        </p>
        <p>
          <strong>{d.rating_label}:</strong> {d.rating_definition}
        </p>
      </header>
      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <section className="card stack">
          <h2>Conclusión</h2>
          <p>{d.summary}</p>
          <h3>Periodo revisado</h3>
          <p>{d.period_checked}</p>
          <h3>Estadísticas comparadas</h3>
          <p>{d.statistics_compared || '—'}</p>
          <h3>Contradicciones</h3>
          <p>{d.contradictions}</p>
          <h3>Análisis</h3>
          {d.analysis.split(/\n+/).map((p, i) => (
            <p key={i}>{p}</p>
          ))}
        </section>
        <aside className="stack">
          <section className="card">
            <h2>Fuentes</h2>
            <ol>
              {d.sources.map((s) => (
                <li key={s.id} style={{ marginBottom: '0.6rem' }}>
                  <a href={s.url} target="_blank" rel="noopener noreferrer">
                    {s.title}
                  </a>
                  <div className="hint">
                    {s.publisher} · {s.source_type_label.split(' (')[0]} · {s.locator || 'sin apartado'} · consultado el {fmtDate(s.accessed_on)}
                  </div>
                  {s.excerpt && <div className="quote">{s.excerpt}</div>}
                </li>
              ))}
            </ol>
          </section>
          <section className="card">
            <h2>Historial de cambios</h2>
            <ul className="list">
              {d.revisions.map((r, i) => (
                <li key={i}>
                  {fmtDate(r.at)} — {r.note || 'Edición'}
                </li>
              ))}
            </ul>
            <p className="hint">Publicado el {fmtDate(d.published_at)}. Las correcciones quedan registradas y son públicas.</p>
          </section>
        </aside>
      </div>
    </article>
  );
}
