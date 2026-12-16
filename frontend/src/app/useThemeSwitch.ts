import { useCallback } from 'react';
import { usePreferences, type Theme } from './preferences';
import { originOf, switchTheme } from '../lib/themeTransition';

/**
 * Cambia el tema con la animación líquida, que nace en el elemento que se tocó (o en el centro de la pantalla).
 * Devuelve la función `(tema, desde) => void`; no hace nada si ya está ese tema.
 */
export function useThemeSwitch(): (next: Theme, from?: Element | null) => void {
  const { theme, setTheme } = usePreferences();
  return useCallback(
    (next: Theme, from?: Element | null) => {
      if (next === theme) return;
      switchTheme(() => setTheme(next), next, originOf(from));
    },
    [theme, setTheme],
  );
}
