/**
 * Relleno rápido (Ctrl+E): aprende de uno o varios ejemplos cómo sale un texto de las otras columnas de su fila y lo
 * repite en las demás. No usa IA ni inventa valores: un programa es una lista de partes (una celda completa, una
 * palabra de una celda, sus primeras letras o un texto fijo) y solo vale si da exactamente todos los ejemplos.
 */

const CASES = ['same', 'upper', 'lower', 'title', 'plain'] as const;
type Case = (typeof CASES)[number];
export type Part =
  | { kind: 'const'; text: string }
  | { kind: 'whole'; col: number; as: Case }
  /** La palabra `index` (desde el final con `fromEnd`); con `take`, solo sus primeras letras. */
  | { kind: 'word'; col: number; index: number; fromEnd: boolean; as: Case; take?: number };
export type Example = { row: readonly string[]; output: string };

const MAX_STEPS = 20_000;
const MAX_TAKE = 4;
const wordsOf = (text: string) => text.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
const LETTER = /\p{L}/u;

function cased(text: string, as: Case): string {
  if (as === 'upper') return text.toUpperCase();
  if (as === 'lower') return text.toLowerCase();
  if (as === 'title') return text.toLowerCase().replace(/(^|[^\p{L}\p{N}])(\p{L})/gu, (_, a: string, b: string) => a + b.toUpperCase());
  if (as === 'plain') return text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, ''); // como en un correo: «José» → «jose»
  return text;
}

function partText(part: Part, row: readonly string[]): string | null {
  if (part.kind === 'const') return part.text;
  const cell = row[part.col] ?? '';
  if (part.kind === 'whole') return cell ? cased(cell, part.as) : null;
  const word = wordsOf(cell).at(part.fromEnd ? -1 - part.index : part.index);
  if (!word) return null;
  return cased(part.take ? [...word].slice(0, part.take).join('') : word, part.as);
}

/** Lo que da el programa en una fila, o null si le falta algún dato (esa fila se queda vacía). */
export function run(program: readonly Part[], row: readonly string[]): string | null {
  let out = '';
  for (const part of program) {
    const text = partText(part, row);
    if (text === null) return null;
    out += text;
  }
  return out;
}

type Candidate = { part: Part; text: string; rank: number };

function candidates(row: readonly string[]): Candidate[] {
  const out: Candidate[] = [];
  const add = (part: Part, rank: number) => {
    const text = partText(part, row);
    if (text) out.push({ part, text, rank });
  };
  row.forEach((cell, col) => {
    const count = wordsOf(cell).length;
    CASES.forEach((as, k) => {
      add({ kind: 'whole', col, as }, k);
      for (let i = 0; i < count; i += 1) {
        // Las palabras de las orillas (nombre, último apellido) son más probables que «la tercera».
        for (const fromEnd of [false, true]) {
          const rank = 10 + i * 100 + k * 2 + (fromEnd ? 1 : 0);
          add({ kind: 'word', col, index: i, fromEnd, as }, rank);
          for (let take = 1; take <= MAX_TAKE; take += 1) add({ kind: 'word', col, index: i, fromEnd, as, take }, 10_000 + rank);
        }
      }
    });
  });
  return out.sort((a, b) => b.text.length - a.text.length || a.rank - b.rank);
}

/** Un programa que da exactamente todos los ejemplos, o null si no se encuentra uno que tenga sentido. */
export function learn(examples: readonly Example[]): Part[] | null {
  const first = examples[0];
  if (!first?.output) return null;
  const target = first.output;
  const options = candidates(first.row);
  let steps = 0;
  // Una letra fija pegada a una letra que sale de los datos («b» + «ana» + «na») es una coincidencia, no un patrón.
  const glued = (a: string | undefined, b: string | undefined) => !!a && !!b && LETTER.test(a) && LETTER.test(b);
  const search = (at: number, parts: Part[]): Part[] | null => {
    steps += 1;
    if (steps > MAX_STEPS) return null;
    if (at === target.length) return parts.some((p) => p.kind !== 'const') && examples.every((x) => run(parts, x.row) === x.output) ? parts : null;
    const last = parts.at(-1);
    for (const c of options) {
      if (!target.startsWith(c.text, at) || (last?.kind === 'const' && glued(target[at - 1], target[at]))) continue;
      const found = search(at + c.text.length, [...parts, c.part]);
      if (found) return found;
    }
    if (last && last.kind !== 'const' && glued(target[at - 1], target[at])) return null;
    const ch = String.fromCodePoint(target.codePointAt(at)!);
    const next: Part[] = last?.kind === 'const' ? [...parts.slice(0, -1), { kind: 'const', text: last.text + ch }] : [...parts, { kind: 'const', text: ch }];
    return search(at + ch.length, next);
  };
  return search(0, []);
}
