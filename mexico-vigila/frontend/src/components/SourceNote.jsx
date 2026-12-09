import { fmtDate } from '../lib/format';

/** Toda cifra o bloque informativo muestra su fuente y su fecha de actualización. */
export default function SourceNote({ source, updated, url, demo = false, children }) {
  return (
    <div className="source-note">
      {demo && <span className="badge demo" style={{ marginRight: '0.4rem' }}>Datos ficticios</span>}
      <strong>Fuente:</strong>{' '}
      {url ? (
        <a href={url} target="_blank" rel="noopener noreferrer">
          {source}
        </a>
      ) : (
        source
      )}
      {updated && (
        <>
          {' · '}
          <strong>Actualización:</strong> {fmtDate(updated)}
        </>
      )}
      {children && <div>{children}</div>}
    </div>
  );
}
