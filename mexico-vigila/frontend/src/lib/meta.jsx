import { createContext, useContext } from 'react';
import { useApi } from './useApi';

const MetaContext = createContext(null);

export function MetaProvider({ children }) {
  const meta = useApi('/api/meta');
  return <MetaContext.Provider value={meta}>{children}</MetaContext.Provider>;
}

/** Catálogos del servidor (estados, categorías, niveles de riesgo, conjunto de datos activo). */
export function useMeta() {
  return useContext(MetaContext) || { data: null, loading: true, error: null };
}
