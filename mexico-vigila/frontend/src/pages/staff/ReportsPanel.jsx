import { useState } from 'react';
import { apiDownload, apiSend } from '../../api/client';
import { Empty, ErrorState, Loading } from '../../components/States';
import { fmtDate } from '../../lib/format';
import { useMeta } from '../../lib/meta';
import { useApi } from '../../lib/useApi';

function Detail({ id, onChanged }) {
  const meta = useMeta();
  const r = useApi(`/api/staff/reports/${id}`, { auth: true });
  const [form, setForm] = useState({ status: '', public_note: '', internal_note: '' });
  const [error, setError] = useState(null);
  if (r.loading) return <Loading />;
  if (r.error) return <ErrorState error={r.error} />;
  const d = r.data;
  return (
    <div className="stack">
      <div className="row">
        <h2 style={{ margin: 0 }}>{d.public_ref}</h2>
        <span className="badge">{d.status_label}</span>
        {d.victims_at_risk && <span className="badge danger">Personas en riesgo</span>}
        <span className="badge">{meta.data?.urgency?.[d.urgency]}</span>
      </div>
      <p className="hint">
        {d.category_label} (sugerencia automática: {meta.data?.report_categories?.[d.suggested_category]}) · {d.state_name} ·{' '}
        {d.municipality || 's/municipio'} · {d.locality || 's/localidad'} · fecha del hecho {fmtDate(d.incident_date)}
      </p>
      {/* Texto ciudadano mostrado como texto plano: React escapa cualquier HTML. */}
      <div className="card" style={{ whiteSpace: 'pre-wrap' }}>
        {d.description}
      </div>
      {d.evidence.length > 0 && (
        <div>
          <h3>Evidencias</h3>
          <ul className="list">
            {d.evidence.map((e) => (
              <li key={e.id} className="row">
                <span>
                  {e.kind} · {e.mime} · {(e.size / 1024).toFixed(0)} KB · {e.metadata_stripped ? 'metadatos eliminados' : 'metadatos NO eliminados'}
                </span>
                <button
                  className="btn"
                  type="button"
                  onClick={async () => {
                    const blob = await apiDownload(`/api/staff/reports/${id}/evidence/${e.id}`);
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = `evidencia-${id}-${e.id}`;
                    a.click();
                    setTimeout(() => URL.revokeObjectURL(url), 1000);
                  }}
                >
                  Descargar (queda registrado)
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <h3>Historial</h3>
        <ol className="steps">
          {d.history.map((h, i) => (
            <li key={i}>
              <strong>{h.status_label}</strong> — {fmtDate(h.at)}
              {h.public_note && <div>Nota pública: {h.public_note}</div>}
              {h.internal_note && <div className="muted">Nota interna: {h.internal_note}</div>}
            </li>
          ))}
        </ol>
      </div>
      {d.allowed_transitions.length > 0 && (
        <form
          className="card"
          onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              await apiSend(`/api/staff/reports/${id}/status`, { json: form, auth: true });
              setForm({ status: '', public_note: '', internal_note: '' });
              r.reload();
              onChanged();
            } catch (err) {
              setError(err);
            }
          }}
        >
          <h3>Cambiar estado</h3>
          <div className="field">
            <label htmlFor="new-status">Nuevo estado</label>
            <select id="new-status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })} required>
              <option value="">Seleccione…</option>
              {d.allowed_transitions.map((s) => (
                <option key={s} value={s}>
                  {meta.data?.report_status?.[s]}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="public-note">Nota visible para quien reportó</label>
            <textarea id="public-note" style={{ minHeight: 70 }} value={form.public_note} onChange={(e) => setForm({ ...form, public_note: e.target.value })} maxLength={1000} />
          </div>
          <div className="field">
            <label htmlFor="internal-note">Nota interna {form.status === 'canalizada' && '(obligatoria: autoridad y medio)'}</label>
            <textarea id="internal-note" style={{ minHeight: 70 }} value={form.internal_note} onChange={(e) => setForm({ ...form, internal_note: e.target.value })} maxLength={4000} />
          </div>
          {error && <ErrorState error={error} />}
          <button className="btn primary" type="submit">
            Guardar
          </button>
        </form>
      )}
    </div>
  );
}

export default function ReportsPanel() {
  const meta = useMeta();
  const [filter, setFilter] = useState('');
  const [selected, setSelected] = useState(null);
  const list = useApi(`/api/staff/reports${filter ? `?status_filter=${filter}` : ''}`, { auth: true });
  return (
    <div className="grid grid-2" style={{ alignItems: 'start' }}>
      <section className="card">
        <div className="field">
          <label htmlFor="rf">Filtrar por estado</label>
          <select id="rf" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">Todos</option>
            {Object.entries(meta.data?.report_status || {}).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>
        {list.loading && <Loading />}
        {list.error && <ErrorState error={list.error} />}
        {list.data?.items.length === 0 && <Empty>No hay reportes.</Empty>}
        <ul className="list">
          {list.data?.items.map((r) => (
            <li key={r.id}>
              <button type="button" className="btn ghost" style={{ width: '100%', justifyContent: 'flex-start', textAlign: 'left' }} onClick={() => setSelected(r.id)} aria-pressed={selected === r.id}>
                <span>
                  {r.urgency === 'critica' && <span className="badge danger">Crítica</span>} {r.victims_at_risk && <span className="badge danger">Riesgo</span>}{' '}
                  {r.public_ref} · {r.category_label} · {r.state_name} · {r.status_label}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      <section className="card">{selected ? <Detail key={selected} id={selected} onChanged={list.reload} /> : <p className="muted">Seleccione un reporte.</p>}</section>
    </div>
  );
}

