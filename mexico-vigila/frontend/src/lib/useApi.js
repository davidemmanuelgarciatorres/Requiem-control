import { useCallback, useEffect, useState } from 'react';
import { apiGet } from '../api/client';

/** Carga datos de la API con estados de carga y error. `path` null = no cargar. */
export function useApi(path, { auth = false } = {}) {
  const [state, setState] = useState({ data: null, error: null, loading: Boolean(path) });
  const [nonce, setNonce] = useState(0);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  useEffect(() => {
    if (!path) return undefined;
    let alive = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    apiGet(path, { auth })
      .then((data) => alive && setState({ data, error: null, loading: false }))
      .catch((error) => alive && setState({ data: null, error, loading: false }));
    return () => {
      alive = false;
    };
  }, [path, auth, nonce]);
  return { ...state, reload };
}
