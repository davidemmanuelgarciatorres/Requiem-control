/**
 * Nombres definidos (Fórmulas → Administrador de nombres): reglas para escribirlos, la referencia de la selección y
 * a qué celdas lleva un nombre. El servidor vuelve a validar todo y es quien los guarda y los calcula.
 */
import { a1, colIndex, MAX_COLS, MAX_ROWS } from './a1';
import type { DefinedName, Rect, SheetMeta } from './types';

const NAME = /^[A-Za-z_À-ɏ][\w.À-ɏ]{0,254}$/;
const CELL_LIKE = /^\$?[A-Za-z]{1,3}\$?\d{1,7}$/;
const R1C1_LIKE = /^(?:[RrCc]|[Rr]\d*[Cc]\d*)$/;
const LOGICAL = new Set(['TRUE', 'FALSE', 'VERDADERO', 'FALSO']);
const PLAIN_SHEET = /^[A-Za-z_À-ɏ][\w.À-ɏ]*$/;

/** Como Excel: empieza con letra o _, sin espacios, y no puede parecer una celda (A1, R1C1) ni un valor lógico. */
export function isValidName(name: string): boolean {
  const n = name.trim();
  return NAME.test(n) && !CELL_LIKE.test(n) && !R1C1_LIKE.test(n) && !LOGICAL.has(n.toUpperCase());
}

/** Nombre de hoja como va en una fórmula: con comillas si hace falta (espacios, signos o si parece una celda). */
export function quoteSheet(name: string): string {
  return PLAIN_SHEET.test(name) && !CELL_LIKE.test(name) && !LOGICAL.has(name.toUpperCase()) ? name : `'${name.replaceAll("'", "''")}'`;
}

/** Referencia fija a la selección, lista para «Se refiere a»: ='Hoja 1'!$A$1:$B$3. */
export function selectionRef(sheet: string, r: Rect): string {
  const cell = (row: number, col: number) => {
    const ref = a1(row, col);
    const split = /^([A-Z]+)(\d+)$/.exec(ref);
    return split ? `$${split[1]}$${split[2]}` : ref;
  };
  const single = r.r0 === r.r1 && r.c0 === r.c1;
  return `=${quoteSheet(sheet)}!${cell(r.r0, r.c0)}${single ? '' : `:${cell(r.r1, r.c1)}`}`;
}

/** El nombre que vale en esa hoja (el de la hoja gana al del libro), sin distinguir mayúsculas. */
export function findName(names: DefinedName[], text: string, sheetId: string): DefinedName | undefined {
  const n = text.trim().toUpperCase();
  const same = names.filter((x) => x.name.toUpperCase() === n);
  return same.find((x) => x.scope === sheetId) ?? same.find((x) => x.scope === null);
}

/** Nombres que se pueden usar en las fórmulas de esa hoja (sin repetir los que la hoja redefine). */
export function visibleNames(names: DefinedName[], sheetId: string): DefinedName[] {
  const own = new Set(names.filter((x) => x.scope === sheetId).map((x) => x.name.toUpperCase()));
  return names.filter((x) => x.scope === sheetId || (x.scope === null && !own.has(x.name.toUpperCase())));
}

const plain = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase();

/** Nombres que empiezan como el fragmento que se está escribiendo en una fórmula. */
export function nameSuggestions(names: DefinedName[], word: string, max = 4): DefinedName[] {
  const w = plain(word);
  if (!w) return [];
  return names.filter((n) => plain(n.name).startsWith(w)).sort((a, b) => a.name.localeCompare(b.name)).slice(0, max);
}

const REF = /^=(?:'((?:[^']|'')+)'|([A-Za-z_À-ɏ][\w.À-ɏ]*))!\$?([A-Za-z]{1,3})\$?(\d{1,7})(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?$/;

/** Si el nombre es solo un rango de celdas, a qué hoja y celdas lleva (para «Ir a» y el cuadro de nombres). */
export function nameTarget(name: DefinedName, sheets: SheetMeta[]): { sheet: SheetMeta; rect: Rect } | null {
  const m = REF.exec(name.formula.trim());
  if (!m) return null;
  const sheetName = (m[1] ?? '').replaceAll("''", "'") || m[2] || '';
  const sheet = sheets.find((s) => s.name.toLowerCase() === sheetName.toLowerCase());
  if (!sheet) return null;
  const c0 = colIndex(m[3] ?? '');
  const r0 = Number(m[4]) - 1;
  const c1 = m[5] ? colIndex(m[5]) : c0;
  const r1 = m[6] ? Number(m[6]) - 1 : r0;
  const rect = { r0: Math.min(r0, r1), c0: Math.min(c0, c1), r1: Math.max(r0, r1), c1: Math.max(c0, c1) };
  if (rect.c0 < 0 || rect.c1 >= MAX_COLS || rect.r0 < 0 || rect.r1 >= MAX_ROWS) return null;
  return { sheet, rect };
}
