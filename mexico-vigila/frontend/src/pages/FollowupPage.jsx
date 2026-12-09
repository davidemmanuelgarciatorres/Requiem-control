import { useState } from 'react';
import { apiSend } from '../api/client';
import { ErrorState } from '../components/States';
import { fmtDate } from '../lib/format';

export default function FollowupPage() {
  const [code, setCode] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e) {
    e.preventDefault();
    setError(null);
    setData(null);
    setBusy(true);
    try {
      // El código va en el cuerpo de la petición, nunca en la dirección (URL).
      setData(await apiSend('/api/reports/followup', { json: { code: code.trim() } }));
    } catch (err) {
      setError(err.status === 404 ? new Error('No encontramos un registro con ese código. Revise que esté completo.') : err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-2" style={{ alignItems: 'start' }}>
      <section className="card">
        <h1>Consultar un reporte</h1>
        <p className="muted">Escriba el código que recibió al registrar su reporte. No compartimos el contenido: solo el estado.</p>
        <form onSubmit={onSubmit}>
          <div className="field">
            <label htmlFor="code">Código de seguimiento</label>
            <input id="code" type="text" autoComplete="off" autoCapitalize="characters" spellCheck="false" value={code} onChange={(e) => setCode(e.target.value)} placeholder="XXXX-XXXX-XXXX-XXXX" required minLength={8} />
          </div>
          <button className="btn primary" type="submit" disabled={busy || code.trim().length < 8}>
            {busy ? 'Consultando…' : 'Consultar'}
          </button>
        </form>
        {error && <ErrorState error={error} />}
      </section>
      {data && (
        <section className="card" aria-live="polite">
          <h2>Estado: {data.status_label}</h2>
          <p className="hint">
            Referencia {data.public_ref} · {data.category_label} · recibido el {fmtDate(data.received_on)}
          </p>
          <ol className="steps">
            {data.history.map((h, i) => (
              <li key={i}>
                <strong>{h.status_label}</strong> — {fmtDate(h.at)}
                {h.note && <div className="muted">{h.note}</div>}
              </li>
            ))}
          </ol>
          <div className="notice warning">{data.notice}</div>
        </section>
      )}
    </div>
  );
}
