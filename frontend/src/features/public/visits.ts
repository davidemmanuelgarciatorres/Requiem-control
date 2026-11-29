import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { api } from '../../lib/api';
import { IS_DEMO } from '../../lib/env';

/** Páginas que se cuentan (las mismas que acepta el servidor). Cualquier otra ruta no envía nada. */
const COUNTED = new Set(['/', '/privacy', '/terms', '/login', '/register', '/forgot-password']);

function optedOut(): boolean {
  const n = navigator as Navigator & { doNotTrack?: string | null; globalPrivacyControl?: boolean };
  return n.doNotTrack === '1' || n.globalPrivacyControl === true;
}

/**
 * Cuenta una visita anónima por página y por sesión del navegador: sin cookies ni identificadores.
 * Del sitio de origen solo se envía el dominio, y solo en la primera página de la sesión.
 * Respeta «No rastrear» y Global Privacy Control; no corre en la demostración.
 */
export function useVisitBeacon(): void {
  const { pathname } = useLocation();
  useEffect(() => {
    if (IS_DEMO || !COUNTED.has(pathname) || optedOut()) return;
    let first: boolean;
    try {
      if (sessionStorage.getItem(`rc-visit:${pathname}`)) return;
      first = !sessionStorage.getItem('rc-visit:entry');
      sessionStorage.setItem(`rc-visit:${pathname}`, '1');
      sessionStorage.setItem('rc-visit:entry', '1');
    } catch {
      return; // sin almacenamiento de sesión no se puede evitar contar de más: mejor no contar
    }
    let referrer = '';
    if (first && document.referrer) {
      try {
        referrer = new URL(document.referrer).origin;
      } catch {
        referrer = '';
      }
    }
    void api('/metrics/visit', { method: 'POST', body: { path: pathname, referrer } }).catch(() => undefined);
  }, [pathname]);
}
