import { useState } from 'react';
import { apiSend } from '../../api/client';
import { Empty, ErrorState, Loading } from '../../components/States';
import { useMeta } from '../../lib/meta';
import { useApi } from '../../lib/useApi';

const NEW = { claim: '', speaker: '', speaker_role: '', claim_date: '', venue_type: '', original_source_url: '', original_source_title: '', claim_kind: 'factual' };
const SOURCE = { title: '', url: '', publisher: '', source_type: 'oficial', locator: '', accessed_on: '', excerpt: '' };

function errorText(err) {
  const d = err?.detail;
  if (d?.missing) return d.missing.join(' · ');
  if (Array.isArray(d)) return d.map((x) => `${x.field}: ${x.message}`).join(' · ');
  return err?.message;
}

function Input({ id, label, value, onChange, type = 'text', textarea = false, ...rest }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {textarea ? (
        <textarea id={id} value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...rest} />
      ) : (
        <input id={id} type={type} value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...rest} />
      )}
    </div>
  );
}

function Editor({ id, onDone }) {
  const meta = useMeta();
  const v = useApi(`/api/staff/verifications/${id}`, { auth: true });
  const [edit, setEdit] = useState({});
  const [src, setSrc] = useState(SOURCE);
  const [assist, setAssist] = useState(null);
  const [msg, setMsg] = useState(null);
  if (v.loading) return <Loading />;
  if (v.error) return <ErrorState error={v.error} />;
  const d = { ...v.data, ...edit };
  const set = (k) => (val) => setEdit((s) => ({ ...s, [k]: val }));
  const act = async (fn, ok) => {
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: ok });
      setEdit({});
      v.reload();
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    }
  };
  return (
    <div className="stack">
      <div className="row">
        <h2 style={{ margin: 0 }}>Verificación #{id}</h2>
        <span className="badge">{v.data.status}</span>
        <span className="spacer" />
        <button className="btn ghost" type="button" onClick={onDone}>
          Volver
        </button>
      </div>
      <p className="quote">«{v.data.claim}»</p>
      <p className="hint">
        {v.data.speaker} · {v.data.claim_kind_label} · fuente original: {v.data.original_source_title}
      </p>
      <section className="card">
        <h3>Lista de verificación (obligatoria para publicar)</h3>
        <ul className="list">
          {v.data.checklist.map((c) => (
            <li key={c.step}>
              {c.ok ? '✓' : '✗'} {c.step} {!c.ok && c.hint && <span className="hint">— {c.hint}</span>}
            </li>
          ))}
        </ul>
      </section>
      <form
        className="card"
        onSubmit={(e) => {
          e.preventDefault();
          act(() => apiSend(`/api/staff/verifications/${id}`, { method: 'PUT', json: edit, auth: true }), 'Cambios guardados.');
        }}
      >
        <h3>Análisis</h3>
        <Input id="ve-period" label="5. Periodo revisado" value={d.period_checked} onChange={set('period_checked')} />
        <Input id="ve-stats" label="4. Estadísticas comparadas" textarea value={d.statistics_compared} onChange={set('statistics_compared')} />
        <Input id="ve-contra" label="6. Contradicciones (o «Ninguna detectada»)" textarea value={d.contradictions} onChange={set('contradictions')} />
        <div className="field">
          <label htmlFor="ve-rating">Calificación</label>
          <select id="ve-rating" value={d.rating || ''} onChange={(e) => set('rating')(e.target.value)}>
            <option value="">Sin calificar</option>
            {Object.entries(meta.data?.ratings || {}).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
          {d.rating && <span className="hint">{meta.data?.rating_definitions?.[d.rating]}</span>}
        </div>
        <Input id="ve-summary" label="Resumen (≥ 30 caracteres)" value={d.summary} onChange={set('summary')} maxLength={600} />
        <Input id="ve-analysis" label="8. Análisis y conclusión (≥ 200 caracteres)" textarea value={d.analysis} onChange={set('analysis')} />
        {v.data.status === 'publicada' && <Input id="ve-note" label="Nota pública de corrección (obligatoria)" value={edit.change_note} onChange={set('change_note')} />}
        <button className="btn primary" type="submit" disabled={!Object.keys(edit).length}>
          Guardar
        </button>
      </form>
      <section className="card">
        <h3>7. Fuentes ({v.data.sources.length})</h3>
        <ul className="list">
          {v.data.sources.map((s) => (
            <li key={s.id}>
              {s.title} · {s.source_type_label.split(' (')[0]} · {s.locator}
            </li>
          ))}
        </ul>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            act(async () => {
              await apiSend(`/api/staff/verifications/${id}/sources`, { json: { ...src, locator: src.locator || null, excerpt: src.excerpt || null }, auth: true });
              setSrc(SOURCE);
            }, 'Fuente agregada.');
          }}
        >
          <div className="filters">
            <Input id="vs-title" label="Título" value={src.title} onChange={(x) => setSrc({ ...src, title: x })} required />
            <Input id="vs-url" label="URL (https)" type="url" value={src.url} onChange={(x) => setSrc({ ...src, url: x })} required />
            <Input id="vs-pub" label="Institución" value={src.publisher} onChange={(x) => setSrc({ ...src, publisher: x })} required />
            <div className="field">
              <label htmlFor="vs-type">Tipo</label>
              <select id="vs-type" value={src.source_type} onChange={(e) => setSrc({ ...src, source_type: e.target.value })}>
                {Object.entries(meta.data?.source_types || {}).map(([k, l]) => (
                  <option key={k} value={k}>
                    {l}
                  </option>
                ))}
              </select>
            </div>
            <Input id="vs-loc" label="Página o apartado" value={src.locator} onChange={(x) => setSrc({ ...src, locator: x })} />
            <Input id="vs-date" label="Consultado el" type="date" value={src.accessed_on} onChange={(x) => setSrc({ ...src, accessed_on: x })} required />
          </div>
          <Input id="vs-ex" label="Extracto textual" textarea value={src.excerpt} onChange={(x) => setSrc({ ...src, excerpt: x })} style={{ minHeight: 70 }} />
          <button className="btn" type="submit">
            Agregar fuente
          </button>
        </form>
      </section>
      <section className="card">
        <h3>Asistente documental</h3>
        <p className="hint">Busca pasajes y cifras relacionadas en los documentos importados. Es un apoyo; la calificación la decide una persona.</p>
        <button
          className="btn"
          type="button"
          onClick={() => act(async () => setAssist(await apiSend('/api/staff/verifications/assist', { json: { claim: v.data.claim }, auth: true })), 'Búsqueda terminada.')}
        >
          Buscar evidencia
        </button>
        {assist && (
          <div className="stack">
            <p className="hint">{assist.disclaimer}</p>
            <ul className="list">
              {assist.passages.map((p, i) => (
                <li key={i}>
                  <strong>{p.title}</strong> p. {p.page}: <span className="muted">{p.snippet}</span>
                </li>
              ))}
            </ul>
            {assist.comparisons.map((c, i) => (
              <div key={i} className={`notice ${c.kind === 'possible_inconsistencies' ? 'warning' : 'info'}`}>
                {c.indicator}: afirmación {c.a.text} vs. «{c.title}» p. {c.b.page}: {c.b.text}
              </div>
            ))}
          </div>
        )}
      </section>
      {msg && <div className={`notice ${msg.ok ? 'info' : 'danger'}`} role="status">{msg.text}</div>}
      {v.data.status !== 'publicada' && (
        <button className="btn primary" type="button" onClick={() => act(() => apiSend(`/api/staff/verifications/${id}/publish`, { auth: true }), 'Publicada.')}>
          Publicar verificación
        </button>
      )}
    </div>
  );
}

export default function VerificationsPanel() {
  const meta = useMeta();
  const list = useApi('/api/staff/verifications', { auth: true });
  const [selected, setSelected] = useState(null);
  const [form, setForm] = useState(NEW);
  const [error, setError] = useState(null);
  if (selected) return <Editor id={selected} onDone={() => { setSelected(null); list.reload(); }} />;
  const set = (k) => (x) => setForm({ ...form, [k]: x });
  return (
    <div className="grid grid-2" style={{ alignItems: 'start' }}>
      <section className="card">
        <h2>Verificaciones</h2>
        {list.loading && <Loading />}
        {list.data?.items.length === 0 && <Empty>No hay verificaciones.</Empty>}
        <ul className="list">
          {list.data?.items.map((v) => (
            <li key={v.id}>
              <button type="button" className="btn ghost" style={{ textAlign: 'left', justifyContent: 'flex-start', width: '100%' }} onClick={() => setSelected(v.id)}>
                [{v.status}] {v.claim.slice(0, 90)}
              </button>
            </li>
          ))}
        </ul>
      </section>
      <form
        className="card"
        onSubmit={async (e) => {
          e.preventDefault();
          setError(null);
          try {
            const created = await apiSend('/api/staff/verifications', { json: { ...form, speaker_role: form.speaker_role || null }, auth: true });
            setForm(NEW);
            setSelected(created.id);
          } catch (err) {
            setError(err);
          }
        }}
      >
        <h2>Nueva verificación</h2>
        <Input id="nv-claim" label="1. Afirmación (textual)" textarea value={form.claim} onChange={set('claim')} required style={{ minHeight: 80 }} />
        <div className="field">
          <label htmlFor="nv-kind">Tipo de afirmación</label>
          <select id="nv-kind" value={form.claim_kind} onChange={(e) => set('claim_kind')(e.target.value)}>
            {Object.entries(meta.data?.claim_kinds || {}).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
        </div>
        <Input id="nv-speaker" label="Persona servidora pública" value={form.speaker} onChange={set('speaker')} required />
        <Input id="nv-role" label="Cargo" value={form.speaker_role} onChange={set('speaker_role')} />
        <Input id="nv-date" label="Fecha de la afirmación" type="date" value={form.claim_date} onChange={set('claim_date')} required />
        <div className="field">
          <label htmlFor="nv-venue">Contexto</label>
          <select id="nv-venue" value={form.venue_type} onChange={(e) => set('venue_type')(e.target.value)} required>
            <option value="">Seleccione…</option>
            {Object.entries(meta.data?.venue_types || {}).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
        </div>
        <Input id="nv-src" label="2. URL de la fuente original (https)" type="url" value={form.original_source_url} onChange={set('original_source_url')} required />
        <Input id="nv-srct" label="Título de la fuente original" value={form.original_source_title} onChange={set('original_source_title')} required />
        {error && <div className="notice danger">{errorText(error)}</div>}
        <button className="btn primary" type="submit">
          Crear borrador
        </button>
      </form>
    </div>
  );
}
