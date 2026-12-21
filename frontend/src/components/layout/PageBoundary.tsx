import { Component, type ErrorInfo, type ReactNode } from 'react';
import { CircleAlert, RefreshCw } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { Button } from '../ui/Button';

/** Tras publicar una versión nueva, los fragmentos de la anterior ya no existen en el servidor. */
export function isChunkLoadError(error: unknown): boolean {
  const msg = error instanceof Error ? `${error.name} ${error.message}` : String(error);
  return /dynamically imported module|Importing a module script failed|error loading dynamically|ChunkLoadError|Unable to preload CSS/i.test(msg);
}

function PageError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = usePreferences();
  const stale = isChunkLoadError(error);
  return (
    <div className="rc-state rc-state--error" role="alert">
      <span className="rc-state__icon" aria-hidden="true"><CircleAlert size={22} /></span>
      <p className="rc-state__title">{stale ? t.common.newVersion : t.common.pageError}</p>
      <p className="rc-state__body">{stale ? t.common.newVersionBody : t.common.pageErrorBody}</p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
        {!stale && <Button variant="glass" size="sm" onClick={onRetry}>{t.common.retry}</Button>}
        <Button variant="glass" size="sm" icon={<RefreshCw size={14} />} onClick={() => window.location.reload()}>{t.common.reload}</Button>
      </div>
    </div>
  );
}

/**
 * Atrapa los errores de una página para que no dejen la aplicación en blanco: el menú y la barra superior siguen
 * funcionando. Se reinicia al cambiar de ruta (resetKey).
 */
export class PageBoundary extends Component<{ resetKey: string; children: ReactNode }, { error: unknown }> {
  state: { error: unknown } = { error: null };

  static getDerivedStateFromError(error: unknown) {
    return { error };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error('Error en la página', error, info.componentStack);
  }

  componentDidUpdate(prev: { resetKey: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (this.state.error) return <PageError error={this.state.error} onRetry={() => this.setState({ error: null })} />;
    return this.props.children;
  }
}
