import { useState } from 'react';
import { apiSend } from '../../api/client';
import { ErrorState, Loading } from '../../components/States';
import { useApi } from '../../lib/useApi';

export default function AuditPanel() {
  const log = useApi('/api/admin/audit?limit=200', { auth: true });
  const users = useApi('/api/admin/users', { auth: true });
  const [purge, setPurge] = useState(null);
  return (
    <div className="grid grid-2" style={{ alignItems: 'start' }}>
      <section className="card">
        <h2>Bitácora de auditoría</h2>
        <p className="hint">Registra quién hizo qué y cuándo. Nunca contiene el contenido de los reportes.</p>
        {log.loading && <Loading />}
        {log.error && <ErrorState error={log.error} />}
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)" style={{ maxHeight: 480, overflowY: 'auto' }}>
          <table>
            <thead>
              <tr>
                <th>Fecha</th>
                <th>Usuario</th>
                <th>Acción</th>
                <th>Objeto</th>
              </tr>
            </thead>
            <tbody>
              {log.data?.items.map((e) => (
                <tr key={e.id}>
                  <td>{e.at.replace('T', ' ').slice(0, 19)}</td>
                  <td>{e.actor_id ?? '—'}</td>
                  <td>{e.action}</td>
                  <td>
                    {e.target_type} {e.target_id} {e.detail}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <div className="stack">
        <section className="card">
          <h2>Retención</h2>
          <p className="hint">Elimina reportes cerrados que superaron el plazo de retención, con sus evidencias cifradas.</p>
          <button
            className="btn danger"
            type="button"
            onClick={async () => {
              if (!window.confirm('¿Aplicar ahora la política de retención? La eliminación es definitiva.')) return;
              setPurge(await apiSend('/api/admin/retention/purge', { auth: true }));
              log.reload();
            }}
          >
            Aplicar retención
          </button>
          {purge && (
            <p role="status">
              Reportes eliminados: {purge.reports_deleted} · evidencias: {purge.evidence_deleted} · sesiones: {purge.sessions_deleted}
            </p>
          )}
        </section>
        <section className="card">
          <h2>Cuentas</h2>
          <p className="hint">Cree cuentas con scripts/create_user.py o la API (/api/admin/users).</p>
          <ul className="list">
            {users.data?.items.map((u) => (
              <li key={u.id}>
                #{u.id} {u.username} · {u.role} {u.active ? '' : '(inactiva)'}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
