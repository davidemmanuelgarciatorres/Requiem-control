import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { es, type Dictionary } from '../i18n/es';
import { en } from '../i18n/en';
import { readPreference, writePreference } from '../lib/storage';
import { DEFAULT_PLANET, isPlanet, type Planet } from '../config/ambient';

export type Language = 'es' | 'en';
export type MotionPreference = 'system' | 'reduced';
/** Tema de color: el negro de siempre (predeterminado) o el blanco. */
export type Theme = 'dark' | 'light';
export const THEMES: readonly Theme[] = ['dark', 'light'];
export const isTheme = (value: unknown): value is Theme => value === 'dark' || value === 'light';

export const DICTIONARIES: Record<Language, Dictionary> = { es, en };
export const LANGUAGES: readonly Language[] = ['es', 'en'];

const LANG_KEY = 'rc.lang';
const MOTION_KEY = 'rc.motion';
const PLANET_KEY = 'rc.planet';
/** También lo lee index.html antes de dibujar la página (para no ver un destello del otro tema). */
export const THEME_KEY = 'rc.theme';
/** Color de la barra del navegador en el teléfono con cada tema (como --rc-bg). */
const THEME_COLOR: Record<Theme, string> = { dark: '#05070d', light: '#f4f5f7' };

/** Pone el tema en el documento: `data-theme`, el esquema de color de los controles del navegador y su barra. */
export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  if (theme === 'light') root.dataset.theme = 'light';
  else delete root.dataset.theme;
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', theme);
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', THEME_COLOR[theme]);
}

type PreferencesValue = {
  lang: Language;
  setLang: (lang: Language) => void;
  t: Dictionary;
  motion: MotionPreference;
  setMotion: (motion: MotionPreference) => void;
  /** Planeta que gira en el fondo (se guarda en este navegador). */
  planet: Planet;
  setPlanet: (planet: Planet) => void;
  /** Tema de color (se guarda en este navegador). El cambio animado lo hace `switchTheme` (lib/themeTransition). */
  theme: Theme;
  setTheme: (theme: Theme) => void;
};

const PreferencesContext = createContext<PreferencesValue | null>(null);

function initialLanguage(): Language {
  const stored = readPreference(LANG_KEY);
  if (stored === 'es' || stored === 'en') return stored;
  const nav = typeof navigator !== 'undefined' ? navigator.language.toLowerCase() : 'es';
  return nav.startsWith('en') ? 'en' : 'es';
}

function initialMotion(): MotionPreference {
  return readPreference(MOTION_KEY) === 'reduced' ? 'reduced' : 'system';
}

function initialPlanet(): Planet {
  const stored = readPreference(PLANET_KEY);
  return isPlanet(stored) ? stored : DEFAULT_PLANET;
}

function initialTheme(): Theme {
  const stored = readPreference(THEME_KEY);
  return isTheme(stored) ? stored : 'dark';
}

export function PreferencesProvider({ children, initialLang }: { children: ReactNode; initialLang?: Language }) {
  const [lang, setLangState] = useState<Language>(() => initialLang ?? initialLanguage());
  const [motion, setMotionState] = useState<MotionPreference>(initialMotion);
  const [planet, setPlanetState] = useState<Planet>(initialPlanet);
  const [theme, setThemeState] = useState<Theme>(initialTheme);

  const setLang = useCallback((next: Language) => {
    setLangState(next);
    writePreference(LANG_KEY, next);
  }, []);

  const setMotion = useCallback((next: MotionPreference) => {
    setMotionState(next);
    writePreference(MOTION_KEY, next);
  }, []);

  const setPlanet = useCallback((next: Planet) => {
    setPlanetState(next);
    writePreference(PLANET_KEY, next);
  }, []);

  const setTheme = useCallback((next: Theme) => {
    // El documento cambia en el acto (no en un efecto): así la transición animada captura ya el tema nuevo.
    applyTheme(next);
    setThemeState(next);
    writePreference(THEME_KEY, next);
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  useEffect(() => {
    const root = document.documentElement;
    if (motion === 'reduced') root.dataset.motion = 'reduced';
    else delete root.dataset.motion;
  }, [motion]);

  const value = useMemo(
    () => ({ lang, setLang, t: DICTIONARIES[lang], motion, setMotion, planet, setPlanet, theme, setTheme }),
    [lang, setLang, motion, setMotion, planet, setPlanet, theme, setTheme],
  );
  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): PreferencesValue {
  const ctx = useContext(PreferencesContext);
  if (!ctx) throw new Error('usePreferences must be used within PreferencesProvider');
  return ctx;
}
