import { useState } from 'react';
import { apiSend } from '../../api/client';
import { useMeta } from '../../lib/meta';

function useAction() {
  const [msg, setMsg] = useState(null);
  const run = async (fn, ok) => {
    setMsg(null);
    try {
      const r = await fn();
      setMsg({ ok: true, text: typeof ok === 'function' ? ok(r) : ok });
      return true;
    } catch (err) {
      const d = err.detail;
      const text = d?.errors ? d.errors.map((x) => `Fila ${x.row}: ${x.error}`).join(' · ') : Array.isArray(d) ? d.map((x) => x.message).join(' · ') : err.message;
      setMsg({ ok: false, text });
      return false;
    }
  };
  const view = msg && (
    <div className={`notice ${msg.ok ? 'info' : 'danger'}`} role="status">
      {msg.text}
    </div>
  );
  return [run, view];
}

function DocumentImport() {
  const meta = useMeta();
  const [run, view] = useAction();
  return (
    <form
      className="card"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        for (const k of ['source_url', 'published_on', 'doc_type']) if (!form.get(k)) form.delete(k);
        run(() => apiSend('/api/staff/documents', { form, auth: true }), (r) => `Documento importado (#${r.id}).`).then((ok) => ok && e.target.reset());
      }}
    >
      <h2>Importar documento oficial</h2>
      <div className="field">
        <label htmlFor="d-file">Archivo (PDF con texto, TXT o MD)</label>
        <input id="d-file" name="file" type="file" accept=".pdf,.txt,.md" required />
      </div>
      <div className="field">
        <label htmlFor="d-title">Título</label>
        <input id="d-title" name="title" type="text" required minLength={3} />
      </div>
      <div className="field">
        <label htmlFor="d-pub">Institución emisora</label>
        <input id="d-pub" name="publisher" type="text" list="publishers" required />
        <datalist id="publishers">
          {meta.data?.document_publishers.map((p) => (
            <option key={p} value={p} />
          ))}
        </datalist>
      </div>
      <div className="field">
        <label htmlFor="d-st">Tipo de fuente</label>
        <select id="d-st" name="source_type" required defaultValue="oficial">
          {Object.entries(meta.data?.source_types || {}).map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="d-dt">Tipo de documento (opcional: se detecta)</label>
        <select id="d-dt" name="doc_type" defaultValue="">
          <option value="">Detectar automáticamente</option>
          {Object.entries(meta.data?.document_types || {}).map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="d-url">URL oficial (https)</label>
        <input id="d-url" name="source_url" type="url" />
      </div>
      <div className="field">
        <label htmlFor="d-date">Fecha de publicación</label>
        <input id="d-date" name="published_on" type="date" />
      </div>
      {view}
      <button className="btn primary" type="submit">
        Importar
      </button>
    </form>
  );
}

function AlertForm() {
  const meta = useMeta();
  const [run, view] = useAction();
  return (
    <form
      className="card"
      onSubmit={(e) => {
        e.preventDefault();
        const f = Object.fromEntries(new FormData(e.currentTarget));
        const json = { ...f, state_code: f.state_code || null, expires_on: f.expires_on || null, summary: f.summary || null };
        run(() => apiSend('/api/staff/alerts', { json, auth: true }), 'Alerta publicada.').then((ok) => ok && e.target.reset());
      }}
    >
      <h2>Publicar alerta oficial</h2>
      <p className="hint">Solo alertas emitidas por una institución oficial, con enlace a la publicación original.</p>
      <div className="field">
        <label htmlFor="a-title">Título</label>
        <input id="a-title" name="title" type="text" required minLength={5} />
      </div>
      <div className="field">
        <label htmlFor="a-issuer">Institución emisora</label>
        <input id="a-issuer" name="issuer" type="text" required />
      </div>
      <div className="field">
        <label htmlFor="a-kind">Tipo</label>
        <select id="a-kind" name="kind" required>
          {Object.entries(meta.data?.alert_kinds || {}).map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="a-state">Estado</label>
        <select id="a-state" name="state_code">
          <option value="">Nacional</option>
          {meta.data?.states.map((s) => (
            <option key={s.code} value={s.code}>
              {s.name}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="a-issued">Fecha de emisión</label>
        <input id="a-issued" name="issued_on" type="date" required />
      </div>
      <div className="field">
        <label htmlFor="a-exp">Vigencia hasta</label>
        <input id="a-exp" name="expires_on" type="date" />
      </div>
      <div className="field">
        <label htmlFor="a-url">URL oficial (https)</label>
        <input id="a-url" name="url" type="url" required />
      </div>
      <div className="field">
        <label htmlFor="a-sum">Resumen</label>
        <textarea id="a-sum" name="summary" style={{ minHeight: 70 }} maxLength={1000} />
      </div>
      {view}
      <button className="btn primary" type="submit">
        Publicar
      </button>
    </form>
  );
}

function TransparencyImport() {
  const [run, view] = useAction();
  return (
    <form
      className="card"
      onSubmit={(e) => {
        e.preventDefault();
        run(() => apiSend('/api/staff/transparency/import-csv', { form: new FormData(e.currentTarget), auth: true }), (r) => `${r.inserted} registros importados.`);
      }}
    >
      <h2>Importar registros de transparencia (CSV)</h2>
      <p className="hint">
        Columnas: entity, concept, category, period (AAAA, AAAA-MM, AAAA-T1…), amount, unit, source_title, source_url (https), locator,
        notes. Si una fila tiene error no se importa nada.
      </p>
      <div className="field">
        <label htmlFor="t-file">Archivo CSV</label>
        <input id="t-file" name="file" type="file" accept=".csv,text/csv" required />
      </div>
      {view}
      <button className="btn primary" type="submit">
        Importar
      </button>
    </form>
  );
}

export default function ContentPanel() {
  return (
    <div className="grid grid-3" style={{ alignItems: 'start' }}>
      <DocumentImport />
      <AlertForm />
      <TransparencyImport />
    </div>
  );
}
