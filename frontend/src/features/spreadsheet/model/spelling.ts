import type { Op } from './types';

/** Una palabra que no está en el diccionario: su celda, el texto completo y dónde empieza en él. */
export type SpellIssue = { r: number; c: number; input: string; word: string; start: number };
export type SpellLang = 'es' | 'en';

const KEY = 'rc.sheets.dictionary';
const MAX_PERSONAL = 5000;

/** El diccionario personal vive en este navegador (como el CUSTOM.DIC de Excel, que vive en la computadora). */
export function personalWords(): string[] {
  try {
    const got: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(got) ? got.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}
export function addPersonalWord(word: string): string[] {
  const next = [...new Set([...personalWords(), word.toLowerCase()])].slice(-MAX_PERSONAL);
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    // Sin almacenamiento (modo privado): vale mientras esté abierto el cuadro.
  }
  return next;
}

/** El orden de lectura: por filas y, dentro de la celda, de izquierda a derecha. */
export const after = (a: SpellIssue, b: { r: number; c: number; start: number }) => a.r - b.r || a.c - b.c || a.start - b.start;

/** Los cambios de «Cambiar» o «Cambiar todas»: el texto de cada celda con sus palabras reemplazadas (de atrás a adelante,
 * para que no se muevan las posiciones). */
export function replaceWords(sheet: string, issues: SpellIssue[], to: string): Op {
  const byCell = new Map<string, SpellIssue[]>();
  for (const x of issues) byCell.set(`${x.r},${x.c}`, [...(byCell.get(`${x.r},${x.c}`) ?? []), x]);
  return {
    type: 'set_cells', sheet,
    cells: [...byCell.values()].map((list) => ({
      r: list[0]!.r, c: list[0]!.c,
      input: [...list].sort((a, b) => b.start - a.start).reduce((s, x) => s.slice(0, x.start) + to + s.slice(x.start + x.word.length), list[0]!.input),
    })),
  };
}
