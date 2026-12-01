import { useEffect, useState } from 'react';
import { sheetsApi } from './api';
import type { FunctionInfo } from './model/formula';

let cache: Promise<FunctionInfo[]> | null = null;

/** Funciones que el servidor sabe calcular (se piden una vez por sesión). */
export function useFunctions(): FunctionInfo[] {
  const [fns, setFns] = useState<FunctionInfo[]>([]);
  useEffect(() => {
    let alive = true;
    cache ??= sheetsApi.functions().catch(() => {
      cache = null;
      return [];
    });
    void cache.then((list) => {
      if (alive) setFns(list);
    });
    return () => {
      alive = false;
    };
  }, []);
  return fns;
}

const RECENT = 'rc-sheet-recent-functions';

/** Funciones usadas hace poco (solo en este navegador; si el almacenamiento no está disponible, no pasa nada). */
export function recentFunctions(): string[] {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT) ?? '[]') as unknown;
    return Array.isArray(list) ? list.filter((x): x is string => typeof x === 'string').slice(0, 10) : [];
  } catch {
    return [];
  }
}

export function rememberFunction(name: string): void {
  try {
    localStorage.setItem(RECENT, JSON.stringify([name, ...recentFunctions().filter((n) => n !== name)].slice(0, 10)));
  } catch {
    // sin almacenamiento: no se recuerdan
  }
}
