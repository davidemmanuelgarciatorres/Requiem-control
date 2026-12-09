import { useEffect, useState } from 'react';
import { apiGet, apiSend, STATIC_MODE } from '../api/client';
import { ErrorState } from '../components/States';
import AuditPanel from './staff/AuditPanel';
import ContentPanel from './staff/ContentPanel';
import ReportsPanel from './staff/ReportsPanel';
import VerificationsPanel from './staff/VerificationsPanel';

const TABS = [
  { id: 'reportes', label: 'Reportes', roles: ['moderador', 'admin'] },
  { id: 'verificaciones', label: 'Verificaciones', roles: ['editor', 'admin'] },
  { id: 'contenido', label: 'Documentos, alertas y transparencia', roles: ['editor', 'admin'] },
  { id: 'auditoria', label: 'Auditoría y retención', roles: ['admin'] },
];

function Login({ onLogin }) {
  const [form, setForm] = useState({ username: '', password: '' });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  return (
    <section className="card" style={{ maxWidth: 440, margin: '2rem auto' }}>
      <h1>Acceso del equipo</h1>
      <p className="muted">Solo para moderación, edición y administración. La ciudadanía no necesita cuenta.</p>
      {STATIC_MODE && <div className="notice warning">No disponible en la versión estática.</div>}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError(null);
          try {
            const r = await apiSend('/api/auth/login', { json: form });
            sessionStorage.setItem('mv_token', r.token);
            onLogin(r.user);
          } catch (err) {
            setError(err);
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="field">
          <label htmlFor="username">Usuario</label>
          <input id="username" type="text" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required />
        </div>
        <div className="field">
          <label htmlFor="password">Contraseña</label>
          <input id="password" type="password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
        </div>
        {error && <ErrorState error={error} />}
        <button className="btn primary" type="submit" disabled={busy || STATIC_MODE}>
          Entrar
        </button>
      </form>
    </section>
  );
}

export default function StaffPage() {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(Boolean(sessionStorage.getItem('mv_token')));
  const [tab, setTab] = useState(null);

  useEffect(() => {
    if (!sessionStorage.getItem('mv_token')) return;
    apiGet('/api/auth/me', { auth: true })
      .then(setUser)
      .catch(() => sessionStorage.removeItem('mv_token'))
      .finally(() => setChecking(false));
  }, []);

  if (checking) return <p className="muted">Verificando sesión…</p>;
  if (!user) return <Login onLogin={setUser} />;
  const tabs = TABS.filter((t) => t.roles.includes(user.role));
  const active = tab || tabs[0]?.id;

  return (
    <div className="stack">
      <div className="row">
        <h1 style={{ margin: 0 }}>Panel del equipo</h1>
        <span className="badge emerald">
          {user.username} · {user.role}
        </span>
        <span className="spacer" />
        <button
          className="btn"
          type="button"
          onClick={async () => {
            await apiSend('/api/auth/logout', { auth: true }).catch(() => {});
            sessionStorage.removeItem('mv_token');
            setUser(null);
          }}
        >
          Cerrar sesión
        </button>
      </div>
      <div className="notice info">
        Toda acción queda en la bitácora de auditoría. No contacte, investigue ni exponga a personas mencionadas en los reportes.
      </div>
      <div className="tabs" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={active === t.id} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      {active === 'reportes' && <ReportsPanel />}
      {active === 'verificaciones' && <VerificationsPanel />}
      {active === 'contenido' && <ContentPanel />}
      {active === 'auditoria' && <AuditPanel />}
    </div>
  );
}
