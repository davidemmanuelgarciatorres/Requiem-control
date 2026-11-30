import type { CellStyle } from './types';

/**
 * Portapapeles compatible con Excel y Google Sheets: texto separado por tabuladores (TSV) y una tabla HTML.
 * Al pegar se prefiere la tabla HTML (trae negritas y colores); si no hay, se usa el texto.
 */

const needsQuotes = (s: string) => /[\t\n\r"]/.test(s);

export function toTSV(rows: string[][]): string {
  return rows.map((row) => row.map((v) => (needsQuotes(v) ? `"${v.replace(/"/g, '""')}"` : v)).join('\t')).join('\n');
}

/** Lee TSV como lo escribe Excel: campos entre comillas pueden tener tabuladores y saltos de línea. */
export function parseTSV(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cur = '';
  let quoted = false;
  let atStart = true;
  const src = text.replace(/\r\n?/g, '\n').replace(/\n$/, '');
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (quoted) {
      if (ch === '"' && src[i + 1] === '"') {
        cur += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cur += ch;
      continue;
    }
    if (ch === '"' && atStart) {
      quoted = true;
      atStart = false;
    } else if (ch === '\t') {
      row.push(cur);
      cur = '';
      atStart = true;
    } else if (ch === '\n') {
      row.push(cur);
      rows.push(row);
      row = [];
      cur = '';
      atStart = true;
    } else {
      cur += ch;
      atStart = false;
    }
  }
  row.push(cur);
  rows.push(row);
  return rows;
}

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function css(style: CellStyle | null): string {
  if (!style) return '';
  const parts: string[] = [];
  if (style.b) parts.push('font-weight:bold');
  if (style.i) parts.push('font-style:italic');
  if (style.u || style.s) parts.push(`text-decoration:${[style.u ? 'underline' : '', style.s ? 'line-through' : ''].join(' ').trim()}`);
  if (style.fc) parts.push(`color:${style.fc}`);
  if (style.bg) parts.push(`background-color:${style.bg}`);
  if (style.ha) parts.push(`text-align:${style.ha}`);
  if (style.fs) parts.push(`font-size:${style.fs}pt`);
  return parts.join(';');
}

export function toHTML(rows: { text: string; style: CellStyle | null }[][], clipId?: string): string {
  const body = rows
    .map((row) => `<tr>${row.map((c) => `<td${c.style ? ` style="${esc(css(c.style))}"` : ''}>${esc(c.text).replace(/\n/g, '<br>')}</td>`).join('')}</tr>`)
    .join('');
  return `<meta charset="utf-8"><table data-requiem="1"${clipId ? ` data-clip="${esc(clipId)}"` : ''}>${body}</table>`;
}

const HEX = /^#[0-9a-f]{6}$/i;

function toHex(color: string): string | undefined {
  if (HEX.test(color)) return color.toUpperCase();
  const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)/i.exec(color);
  if (!m) return undefined;
  return `#${[m[1], m[2], m[3]].map((n) => Number(n).toString(16).padStart(2, '0')).join('')}`.toUpperCase();
}

/** Toma la primera tabla del HTML pegado. Devuelve null si no hay tabla. */
export function parseHTML(html: string): { text: string; style: CellStyle | null }[][] | null {
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const table = doc.querySelector('table');
  if (!table) return null;
  const out: { text: string; style: CellStyle | null }[][] = [];
  table.querySelectorAll('tr').forEach((tr) => {
    const row: { text: string; style: CellStyle | null }[] = [];
    tr.querySelectorAll('td, th').forEach((cell) => {
      const el = cell as HTMLElement;
      el.querySelectorAll('br').forEach((br) => br.replaceWith('\n'));
      const style: CellStyle = {};
      const st = el.style;
      const weight = st.fontWeight;
      if (weight === 'bold' || Number(weight) >= 600 || el.querySelector('b, strong')) style.b = true;
      if (st.fontStyle === 'italic' || el.querySelector('i, em')) style.i = true;
      const fc = st.color && toHex(st.color);
      if (fc) style.fc = fc;
      const bg = st.backgroundColor && toHex(st.backgroundColor);
      if (bg && bg !== '#FFFFFF') style.bg = bg;
      const span = Number(el.getAttribute('colspan') ?? 1);
      row.push({ text: (el.textContent ?? '').replace(/\u00a0/g, ' '), style: Object.keys(style).length ? style : null });
      for (let k = 1; k < span && k < 1000; k++) row.push({ text: '', style: null });
    });
    out.push(row);
  });
  return out.length ? out : null;
}

export function transpose<T>(rows: T[][], fill: T): T[][] {
  const width = Math.max(0, ...rows.map((r) => r.length));
  return Array.from({ length: width }, (_, c) => rows.map((r) => r[c] ?? fill));
}
