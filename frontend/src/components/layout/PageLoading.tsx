import { usePreferences } from '../../app/preferences';
import { Skeleton } from '../ui/States';

/** Mientras se descarga la sección que se abrió. */
export function PageLoading() {
  const { t } = usePreferences();
  return (
    <div role="status" aria-live="polite" style={{ display: 'grid', gap: 12, padding: '8px 0' }}>
      <span className="sr-only">{t.common.loading}</span>
      <Skeleton width="40%" height={28} radius={8} />
      <Skeleton height={16} />
      <Skeleton width="80%" height={16} />
      <Skeleton height={160} radius={12} />
    </div>
  );
}
