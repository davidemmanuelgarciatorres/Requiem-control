import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { es, type Dictionary } from '../i18n/es';
import { en } from '../i18n/en';
import { readPreference, writePreference } from '../lib/storage';
import { DEFAULT_PLANET, isPlanet, type Planet } from '../config/ambient';

export type Language = 'es' | 'en';
export type MotionPreference = 'system' | 'reduced';

export const DICTIONARIES: Record<Language, Dictionary> = { es, en };
export const LANGUAGES: readonly Language[] = ['es', 'en'];

const LANG_KEY = 'rc.lang';
const MOTION_KEY = 'rc.motion';
const PLANET_KEY = 'rc.planet';

type PreferencesValue = {
  lang: Language;
  setLang: (lang: Language) => void;
  t: Dictionary;
  motion: MotionPreference;
  setMotion: (motion: MotionPreference) => void;
  /** Planeta que gira en el fondo (se guarda en este navegador). */
  planet: Planet;
  setPlanet: (planet: Planet) => void;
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

export function PreferencesProvider({ children, initialLang }: { children: ReactNode; initialLang?: Language }) {
  const [lang, setLangState] = useState<Language>(() => initialLang ?? initialLanguage());
  const [motion, setMotionState] = useState<MotionPreference>(initialMotion);
  const [planet, setPlanetState] = useState<Planet>(initialPlanet);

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

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  useEffect(() => {
    const root = document.documentElement;
    if (motion === 'reduced') root.dataset.motion = 'reduced';
    else delete root.dataset.motion;
  }, [motion]);

  const value = useMemo(
    () => ({ lang, setLang, t: DICTIONARIES[lang], motion, setMotion, planet, setPlanet }),
    [lang, setLang, motion, setMotion, planet, setPlanet],
  );
  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): PreferencesValue {
  const ctx = useContext(PreferencesContext);
  if (!ctx) throw new Error('usePreferences must be used within PreferencesProvider');
  return ctx;
}
