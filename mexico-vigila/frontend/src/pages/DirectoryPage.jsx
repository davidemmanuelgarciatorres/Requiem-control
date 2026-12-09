import { useMemo, useState } from 'react';
import SourceNote from '../components/SourceNote';
import { ErrorState, Loading } from '../components/States';
import { useMeta } from '../lib/meta';
import { useApi } from '../lib/useApi';

const CATEGORY_LABEL = {
  emergencia: 'Emergencias',
  denuncia: 'Denuncia anónima',
  fiscalia: 'Fiscalía federal',
  fiscalia_estatal: 'Fiscalía estatal',
  busqueda: 'Búsqueda de personas',
  comision_local_busqueda: 'Comisión local de búsqueda',
  victimas: 'Atención a víctimas',
  proteccion_civil: 'Protección civil',
};

function Institution({ inst }) {
  return (
    <article className="card" aria-labelledby={`inst-${inst.id}`}>
      <div className="row" style={{ marginBottom: '0.4rem' }}>
        <span className="badge">{CATEGORY_LABEL[inst.category] || inst.category}</span>
        <span className="badge">{inst.coverage}</span>
        {inst.contact_status === 'verificado' ? (
          <span className="badge emerald">Contacto verificado</span>
        ) : (
          <span className="badge warn">Contacto pendiente de verificación</span>
        )}
      </div>
      <h3 id={`inst-${inst.id}`}>{inst.name}</h3>
      <p className="muted">{inst.competence}</p>
      {inst.contacts.length > 0 ? (
        <ul className="list">
          {inst.contacts.map((c) => (
            <li key={c.value}>
              {c.type === 'telefono' ? (
                <a className="btn primary" href={`tel:${c.value.replace(/\s/g, '')}`}>
                  Llamar al {c.value}
                </a>
              ) : (
                <a href={c.value} target="_blank" rel="noopener noreferrer">
                  {c.value}
                </a>
              )}
              {c.note && <div className="hint">{c.note}</div>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="notice warning">
          El contacto oficial aún no ha sido verificado por el equipo, por eso no se muestra. Mientras tanto: emergencias{' '}
          <a href="tel:911">911</a> · denuncia anónima <a href="tel:089">089</a>.
        </p>
      )}
      {inst.official_name_verified === false && <p className="hint">Nombre oficial de la institución por confirmar.</p>}
      <details>
        <summary>Procedimiento de atención</summary>
        <ol className="steps" style={{ marginTop: '0.6rem' }}>
          {inst.procedure.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ol>
        {inst.hours && <p className="hint">Horario: {inst.hours}</p>}
      </details>
    </article>
  );
}

export default function DirectoryPage() {
  const meta = useMeta();
  const [state, setState] = useState('');
  const [category, setCategory] = useState('');
  const dir = useApi('/api/directory');
  const items = useMemo(() => {
    const all = dir.data?.items || [];
    return all.filter((i) => (!state || i.state_code === null || i.state_code === state) && (!category || i.category === category))
      .filter((i) => state || i.state_code === null || category);
  }, [dir.data, state, category]);

  return (
    <div className="stack">
      <section>
        <h1>Directorio de protección y denuncia</h1>
        <p className="muted">
          En una emergencia, priorice siempre el contacto directo con las autoridades. Solo mostramos contactos verificados contra
          fuentes oficiales; los demás aparecen como pendientes.
        </p>
        <div className="grid grid-2">
          <a className="card" href="tel:911" style={{ textDecoration: 'none', color: 'inherit', borderColor: '#7f1d1d' }}>
            <strong style={{ fontSize: '1.8rem' }}>911</strong>
            <div>Emergencias · 24 horas · gratuito</div>
          </a>
          <a className="card" href="tel:089" style={{ textDecoration: 'none', color: 'inherit' }}>
            <strong style={{ fontSize: '1.8rem' }}>089</strong>
            <div>Denuncia anónima · gratuito</div>
          </a>
        </div>
      </section>
      <div className="card filters" role="search">
        <div className="field">
          <label htmlFor="dir-state">Estado</label>
          <select id="dir-state" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="">Instituciones nacionales</option>
            {meta.data?.states.map((s) => (
              <option key={s.code} value={s.code}>
                {s.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="dir-cat">Tipo</label>
          <select id="dir-cat" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">Todos</option>
            {Object.entries(CATEGORY_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>
      </div>
      {dir.loading && <Loading />}
      {dir.error && <ErrorState error={dir.error} onRetry={dir.reload} />}
      <div className="grid grid-3">
        {items.map((inst) => (
          <Institution inst={inst} key={inst.id} />
        ))}
      </div>
      {dir.data && <SourceNote source="Revisión del equipo de MÉXICO VIGILA contra sitios oficiales" updated={dir.data.updated_at}>{dir.data.policy}</SourceNote>}
    </div>
  );
}
