import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Empty, ErrorState, Loading } from '../components/States';
import { fmtDate } from '../lib/format';
import { useApi } from '../lib/useApi';

export const PROCESS = [
  'Identificar la afirmación y distinguirla de una opinión.',
  'Encontrar la fuente original (video, versión estenográfica, comunicado).',
  'Buscar documentos oficiales del mismo tema.',
  'Comparar las estadísticas.',
  'Revisar que los periodos coincidan.',
  'Identificar contradicciones.',
  'Presentar las fuentes con página o apartado.',
  'Explicar la conclusión.',
];

export default function VerifierPage() {
  const [rating, setRating] = useState('');
  const [q, setQ] = useState('');
  const list = useApi(`/api/verifications${rating ? `?rating=${rating}` : ''}`);
  const items = (list.data?.items || []).filter((v) => !q || `${v.claim} ${v.speaker}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <div className="stack">
      <section>
        <h1>Verificador de declaraciones públicas</h1>
        <p className="muted">
          Contrastamos afirmaciones factuales de personas servidoras públicas con documentos oficiales. Evaluamos afirmaciones,
          no personas ni partidos. Las opiniones y promesas no se califican.
        </p>
      </section>
      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <section className="card">
          <h2>Cómo verificamos</h2>
          <ol className="steps">
            {PROCESS.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ol>
        </section>
        <section className="card">
          <h2>Calificaciones</h2>
          {list.data && (
            <dl>
              {Object.entries(list.data.ratings).map(([k, v]) => (
                <div key={k} style={{ marginBottom: '0.5rem' }}>
                  <dt>
                    <span className="badge emerald">{v}</span>
                  </dt>
                  <dd className="hint" style={{ margin: '0.2rem 0 0' }}>
                    {list.data.definitions[k]}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </section>
      </div>
      <div className="card filters" role="search">
        <div className="field">
          <label htmlFor="v-q">Buscar</label>
          <input id="v-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Afirmación o persona" />
        </div>
        <div className="field">
          <label htmlFor="v-rating">Calificación</label>
          <select id="v-rating" value={rating} onChange={(e) => setRating(e.target.value)}>
            <option value="">Todas</option>
            {Object.entries(list.data?.ratings || {}).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>
      </div>
      {list.loading && <Loading />}
      {list.error && <ErrorState error={list.error} onRetry={list.reload} />}
      {list.data && items.length === 0 && <Empty>No hay verificaciones que coincidan.</Empty>}
      <div className="grid grid-2">
        {items.map((v) => (
          <article className="card" key={v.id}>
            <div className="row">
              <span className="badge emerald">{v.rating_label}</span>
              <span className="badge">{v.venue_label}</span>
              {v.is_demo && <span className="badge demo">Ejemplo ficticio</span>}
            </div>
            <p className="quote">«{v.claim}»</p>
            <p className="hint">
              {v.speaker}
              {v.speaker_role ? `, ${v.speaker_role}` : ''} · {fmtDate(v.claim_date)}
            </p>
            <p>{v.summary}</p>
            <Link to={`/verificador/${v.slug}`}>Ver análisis y fuentes</Link>
          </article>
        ))}
      </div>
    </div>
  );
}
