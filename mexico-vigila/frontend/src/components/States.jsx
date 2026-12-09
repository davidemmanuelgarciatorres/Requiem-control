export function Loading({ label = 'Cargando…' }) {
  return (
    <div role="status" aria-live="polite" className="stack">
      <span className="visually-hidden">{label}</span>
      <div className="skeleton" style={{ width: '60%' }} />
      <div className="skeleton" style={{ width: '90%' }} />
      <div className="skeleton" style={{ width: '75%' }} />
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="notice danger" role="alert">
      <strong>No se pudo cargar la información.</strong> {error?.message || ''}
      {onRetry && (
        <div style={{ marginTop: '0.5rem' }}>
          <button className="btn" type="button" onClick={onRetry}>
            Reintentar
          </button>
        </div>
      )}
    </div>
  );
}

export function Empty({ children }) {
  return <p className="muted">{children}</p>;
}
