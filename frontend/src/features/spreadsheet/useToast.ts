import { useCallback, useEffect, useRef, useState } from 'react';

/** Cuánto tiempo se ve un aviso de la hoja antes de cerrarse solo. */
export const TOAST_MS = 6000;

export type Toast = { text: string; id: number };

/**
 * Lo que hace el temporizador de un aviso al vencer: cierra ese aviso y solo ese. Si mientras tanto llegó otro, lo
 * deja (el temporizador viejo puede dispararse cuando React ya tiene el aviso nuevo en camino pero todavía no lo
 * dibujó ni canceló el temporizador anterior).
 */
export const expire = (id: number) => (current: Toast | null): Toast | null => (current?.id === id ? null : current);

/**
 * El aviso de la hoja (abajo, `role="status"`). Cada aviso tiene su número: el mismo texto dos veces vuelve a contar
 * los segundos, y un aviso nuevo nunca se cierra con el tiempo del anterior.
 */
export function useToast() {
  const [toast, setToast] = useState<Toast | null>(null);
  const seq = useRef(0);
  const notify = useCallback((text: string) => {
    seq.current += 1;
    setToast({ text, id: seq.current });
  }, []);
  const dismiss = useCallback(() => setToast(null), []);
  useEffect(() => {
    if (!toast) return;
    const h = setTimeout(() => setToast(expire(toast.id)), TOAST_MS);
    return () => clearTimeout(h);
  }, [toast]);
  return { toast: toast?.text ?? null, notify, dismiss };
}
