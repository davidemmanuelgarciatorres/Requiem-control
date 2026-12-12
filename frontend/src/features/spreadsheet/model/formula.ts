/**
 * Ayudas para escribir fórmulas en el navegador (el cálculo se hace en el servidor):
 * F4 sobre una referencia, convertir todas las referencias, sugerencias de funciones y la sintaxis de la función
 * en la que está el cursor.
 */

export type FunctionInfo = {
  name: string; es: string; family: string; volatile: boolean;
  description: { es: string; en: string }; args: { es: string; en: string };
};

const REF = /(?:'(?:[^']|'')+'!|[A-Za-z_À-ɏ][\w.À-ɏ]*!)?(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})(?::(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7}))?(?![\w(])/g;

/** Dónde cierra el corchete que abre en `i` (con los anidados; «'» escapa el carácter siguiente, como Excel). */
function closing(text: string, i: number): number {
  let depth = 0;
  for (let j = i; j < text.length; j++) {
    const ch = text.charAt(j);
    if (ch === "'") j++;
    else if (ch === '[') depth++;
    else if (ch === ']' && --depth === 0) return j;
  }
  return text.length;
}

/** Tramos del texto que están entre comillas o entre los corchetes de una referencia a una tabla (`Tabla1[Q1]`):
 * ahí no hay referencias ni funciones. */
function quoted(text: string): [number, number][] {
  const out: [number, number][] = [];
  let start = -1;
  for (let i = 0; i < text.length; i++) {
    if (start < 0 && text.charAt(i) === '[') {
      const end = closing(text, i);
      out.push([i, end]);
      i = end;
      continue;
    }
    if (text.charAt(i) !== '"') continue;
    if (start < 0) start = i;
    else if (text.charAt(i + 1) === '"') i++;
    else {
      out.push([start, i]);
      start = -1;
    }
  }
  if (start >= 0) out.push([start, text.length]);
  return out;
}

const inside = (spans: [number, number][], i: number) => spans.some(([a, b]) => i > a && i <= b);

type Abs = [boolean, boolean]; // [$columna, $fila]
const CYCLE: Abs[] = [[false, false], [true, true], [false, true], [true, false]];

function cell(col: string, row: string, [ac, ar]: Abs): string {
  return `${ac ? '$' : ''}${col.toUpperCase()}${ar ? '$' : ''}${row}`;
}

/** Lo que va antes de la celda («Hoja1!», «'Mi hoja'!» o nada): se calcula por la longitud de la parte de celda. */
function sheetPrefix(whole: string, g: (string | undefined)[]): string {
  const body = (g[0] ?? '') + (g[1] ?? '') + (g[2] ?? '') + (g[3] ?? '') + (g[5] ? `:${g[4] ?? ''}${g[5]}${g[6] ?? ''}${g[7] ?? ''}` : '');
  return whole.slice(0, whole.length - body.length);
}

/** F4: la referencia donde está el cursor pasa por A1 → $A$1 → A$1 → $A1 → A1 (un rango cambia completo). */
export function toggleRefAt(text: string, caret: number): { text: string; caret: number } | null {
  if (!text.startsWith('=')) return null;
  const spans = quoted(text);
  for (const m of text.matchAll(REF)) {
    const start = m.index ?? 0;
    const end = start + m[0].length;
    if (caret < start || caret > end || inside(spans, start)) continue;
    const prefix = sheetPrefix(m[0], m.slice(1));
    const current: Abs = [!!m[1], !!m[3]];
    const i = CYCLE.findIndex(([c, r]) => c === current[0] && r === current[1]);
    const next = CYCLE[(i + 1) % CYCLE.length] ?? CYCLE[0]!;
    let ref = prefix + cell(m[2] ?? '', m[4] ?? '', next);
    if (m[6]) ref += `:${cell(m[6], m[8] ?? '', next)}`;
    return { text: text.slice(0, start) + ref + text.slice(end), caret: start + ref.length };
  }
  return null;
}

/** Todas las referencias de la fórmula en un mismo estilo (menú Fórmulas → absoluta, relativa o mixta). */
export function setAllRefs(text: string, kind: 'absolute' | 'relative' | 'mixed'): string {
  if (!text.startsWith('=')) return text;
  const spans = quoted(text);
  const abs: Abs = kind === 'absolute' ? [true, true] : kind === 'mixed' ? [false, true] : [false, false];
  return text.replace(REF, (whole: string, ...rest: unknown[]) => {
    const offset = rest[rest.length - 2] as number;
    if (inside(spans, offset)) return whole;
    const g = rest.slice(0, 8) as (string | undefined)[];
    let ref = sheetPrefix(whole, g) + cell(g[1] ?? '', g[3] ?? '', abs);
    if (g[5]) ref += `:${cell(g[5], g[7] ?? '', abs)}`;
    return ref;
  });
}

const plain = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase();

/** Fragmento de nombre de función que se está escribiendo justo antes del cursor (o null). */
export function fragmentAt(text: string, caret: number): { start: number; word: string } | null {
  if (!text.startsWith('=')) return null;
  const before = text.slice(0, caret);
  if (inside(quoted(text), caret)) return null;
  const m = /([A-Za-z_À-ɏ][\w.À-ɏ]*)$/.exec(before);
  if (!m) return null;
  const start = caret - (m[1]?.length ?? 0);
  const prev = before.charAt(start - 1);
  if (prev && !'=(;,+-*/^&<> '.includes(prev)) return null; // por ejemplo «Hoja1!A»
  if (/^\$?[A-Za-z]{1,3}\$?\d+$/.test(m[1] ?? '')) return null; // ya es una referencia
  return { start, word: m[1] ?? '' };
}

/** Sugerencias para el fragmento: primero las que empiezan igual, en el idioma de la interfaz. */
export function suggestions(fns: FunctionInfo[], word: string, lang: 'es' | 'en', max = 8): FunctionInfo[] {
  const w = plain(word);
  if (!w) return [];
  const shown = (f: FunctionInfo) => plain(lang === 'es' ? f.es : f.name);
  const other = (f: FunctionInfo) => plain(lang === 'es' ? f.name : f.es);
  const first = fns.filter((f) => shown(f).startsWith(w));
  const second = fns.filter((f) => !shown(f).startsWith(w) && other(f).startsWith(w));
  return [...first.sort((a, b) => shown(a).localeCompare(shown(b))), ...second].slice(0, max);
}

/** La función cuyos paréntesis contienen el cursor (para mostrar su sintaxis). */
export function activeFunction(text: string, caret: number): string | null {
  if (!text.startsWith('=')) return null;
  const spans = quoted(text);
  let depth = 0;
  for (let i = caret - 1; i > 0; i--) {
    if (inside(spans, i)) continue;
    const ch = text.charAt(i);
    if (ch === ')') depth++;
    else if (ch === '(') {
      if (depth === 0) {
        const m = /([A-Za-z_À-ɏ][\w.À-ɏ]*)$/.exec(text.slice(0, i));
        return m?.[1] ?? null;
      }
      depth--;
    }
  }
  return null;
}

export function findFunction(fns: FunctionInfo[], name: string): FunctionInfo | undefined {
  const n = plain(name);
  return fns.find((f) => plain(f.name) === n || plain(f.es) === n);
}

/** Inserta «FUNCIÓN(» (o solo el nombre definido, con `call` en false) en lugar del fragmento escrito. */
export function acceptSuggestion(
  text: string, frag: { start: number; word: string }, name: string, call = true,
): { text: string; caret: number } {
  const insert = call ? `${name}(` : name;
  const end = frag.start + frag.word.length;
  const rest = text.slice(end);
  return { text: text.slice(0, frag.start) + insert + (call && rest.startsWith('(') ? rest.slice(1) : rest), caret: frag.start + insert.length };
}

/** Rango de números contiguos arriba (o a la izquierda) de una celda, para Autosuma. */
export function autosumRange(isNumber: (r: number, c: number) => boolean, r: number, c: number): [number, number, number, number] | null {
  let top = r - 1;
  while (top >= 0 && isNumber(top, c)) top--;
  if (top < r - 1) return [top + 1, c, r - 1, c];
  let left = c - 1;
  while (left >= 0 && isNumber(r, left)) left--;
  if (left < c - 1) return [r, left + 1, r, c - 1];
  return null;
}
