/** Texto en columnas: la misma lógica que `backend/app/sheets/textcols.py`, para la vista previa del cuadro. */

export type ColumnFormat = 'general' | 'text' | 'skip';

export function splitDelimited(text: string, delims: string, consecutive = false, qualifier = '"'): string[] {
  const out: string[] = [];
  let piece = '';
  let quoted = false;
  let opened = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i]!;
    if (quoted) {
      if (ch !== qualifier) piece += ch;
      else if (text[i + 1] === qualifier) {
        piece += ch;
        i += 1;
      } else quoted = false;
    } else if (qualifier && ch === qualifier && !piece && !opened) {
      quoted = true;
      opened = true;
    } else if (delims.includes(ch)) {
      if (!consecutive || piece || opened) out.push(piece);
      piece = '';
      opened = false;
    } else piece += ch;
  }
  if (piece || opened || !consecutive || !out.length) out.push(piece);
  return out;
}

export function splitFixed(text: string, breaks: readonly number[]): string[] {
  const cuts = [0, ...[...new Set(breaks)].filter((b) => b > 0 && b < text.length).sort((a, b) => a - b), text.length];
  return cuts.slice(1).map((end, i) => text.slice(cuts[i], end).trim());
}

/** El separador que parte más textos en el mismo número de columnas (tabulación si ninguno los parte). */
export function guessDelimiter(texts: readonly string[]): string {
  let best = '\t';
  let score = 0;
  for (const d of ['\t', ';', ',', '|', ' ']) {
    const counts = texts.map((x) => splitDelimited(x, d).length);
    const split = counts.filter((n) => n > 1).length;
    const same = Math.max(0, ...[...new Set(counts)].filter((n) => n > 1).map((n) => counts.filter((x) => x === n).length));
    if (split * 2 >= texts.length && split + same > score) {
      best = d;
      score = split + same;
    }
  }
  return best;
}

/** «5, 12, 20» → [5, 12, 20]; null si hay algo que no es una posición. */
export function parseBreaks(text: string): number[] | null {
  const parts = text.split(/[\s,;]+/).filter(Boolean);
  const nums = parts.map(Number);
  return parts.length && nums.every((n) => Number.isInteger(n) && n > 0 && n <= 32_767) ? nums : null;
}
