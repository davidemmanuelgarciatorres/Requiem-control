import type { CellValue, WorkbookSettings } from './types';

/**
 * Formatos numéricos con códigos de Excel/Google Sheets: «General», «#,##0.00», «$#,##0.00», «0%», «0.00E+00»,
 * «dd/mm/yyyy», «hh:mm», «@», secciones «positivo;negativo;cero;texto», texto entre comillas, «_x» (espacio)
 * y «*x» (relleno). Las fechas son números de serie de Excel (1 = 1900-01-01).
 */

type Opts = Pick<WorkbookSettings, 'locale' | 'decimal'>;

const MONTHS = {
  es: ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'],
  en: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
};
const DAYS = {
  es: ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'],
  en: ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'],
};

export function boolText(v: boolean, locale: string): string {
  if (locale.startsWith('en')) return v ? 'TRUE' : 'FALSE';
  return v ? 'VERDADERO' : 'FALSO';
}

/** Formato «General»: hasta 11 cifras significativas, como Excel. */
export function general(n: number, decimal: string): string {
  if (!Number.isFinite(n)) return '#NUM!';
  if (n === 0) return '0';
  const abs = Math.abs(n);
  let text: string;
  if (abs >= 1e11 || abs < 1e-9) {
    const [m = '0', e = '0'] = n.toExponential(5).split('e');
    const exp = Number(e);
    text = `${m.replace(/\.?0+$/, '')}E${exp < 0 ? '-' : '+'}${String(Math.abs(exp)).padStart(2, '0')}`;
  } else {
    text = String(Number(n.toPrecision(11)));
    if (/e/i.test(text)) text = Number(n.toPrecision(11)).toFixed(15).replace(/0+$/, '').replace(/\.$/, '');
  }
  return decimal === ',' ? text.replace('.', ',') : text;
}

function splitSections(fmt: string): string[] {
  const out: string[] = [];
  let cur = '';
  let quoted = false;
  for (let i = 0; i < fmt.length; i++) {
    const ch = fmt.charAt(i);
    if (ch === '"') quoted = !quoted;
    if (ch === '\\' && i + 1 < fmt.length) {
      cur += ch + fmt.charAt(++i);
      continue;
    }
    if (ch === ';' && !quoted) {
      out.push(cur);
      cur = '';
    } else cur += ch;
  }
  out.push(cur);
  return out;
}

type Token = { kind: 'lit'; text: string } | { kind: 'num'; text: string } | { kind: 'date'; text: string } | { kind: 'text' } | { kind: 'pct' };

function tokenize(section: string): Token[] {
  const tokens: Token[] = [];
  const lit = (text: string) => {
    const last = tokens[tokens.length - 1];
    if (last?.kind === 'lit') last.text += text;
    else tokens.push({ kind: 'lit', text });
  };
  const at = (i: number) => section.charAt(i);
  for (let i = 0; i < section.length; i++) {
    const ch = at(i);
    const next = at(i + 1);
    if (ch === '"') {
      const end = section.indexOf('"', i + 1);
      lit(section.slice(i + 1, end < 0 ? undefined : end));
      i = end < 0 ? section.length : end;
    } else if (ch === '\\') {
      lit(at(++i));
    } else if (ch === '_') {
      lit(' ');
      i++;
    } else if (ch === '*') {
      lit(' '); // relleno («$* #,##0»): se muestra como un espacio
      i++;
    } else if (ch === '[') {
      const end = section.indexOf(']', i);
      i = end < 0 ? section.length : end; // colores y condiciones: se ignoran por ahora
    } else if (ch === '@') {
      tokens.push({ kind: 'text' });
    } else if (ch === '%') {
      tokens.push({ kind: 'pct' }); // se muestra «%» y multiplica por 100
    } else if ('0#?'.includes(ch) || ('.,'.includes(ch) && next !== '' && '0#?'.includes(next))
      || ((ch === 'E' || ch === 'e') && next !== '' && '+-'.includes(next) && tokens.some((t) => t.kind === 'num'))) {
      let run = ch;
      if (ch === 'E' || ch === 'e') run += at(++i);
      while (i + 1 < section.length && /[0#?.,]/.test(at(i + 1))) run += at(++i);
      const last = tokens[tokens.length - 1];
      if (last?.kind === 'num' && !last.text.includes('E')) last.text += run;
      else tokens.push({ kind: 'num', text: run });
    } else if (section.slice(i, i + 5).toUpperCase() === 'AM/PM') {
      tokens.push({ kind: 'date', text: 'AM/PM' });
      i += 4;
    } else if (section.slice(i, i + 3).toLowerCase() === 'a/p') {
      tokens.push({ kind: 'date', text: 'A/P' });
      i += 2;
    } else if (/[dmyhs]/i.test(ch)) {
      let run = ch;
      while (i + 1 < section.length && at(i + 1).toLowerCase() === ch.toLowerCase()) run += at(++i);
      tokens.push({ kind: 'date', text: run.toLowerCase() });
    } else {
      lit(ch);
    }
  }
  return tokens;
}

const group = (intPart: string, sep: string): string => intPart.replace(/\B(?=(\d{3})+(?!\d))/g, sep);

function renderNumber(n: number, pattern: string, o: Opts): string {
  const thousandsSep = o.decimal === ',' ? '.' : ',';
  let p = pattern;
  let value = n;
  const expMatch = /E([+-])([0#]+)$/i.exec(p);
  // Comas al final escalan por mil («#,##0,» → miles).
  while (p.endsWith(',') && !expMatch) {
    value /= 1000;
    p = p.slice(0, -1);
  }
  const mantissa = expMatch ? p.slice(0, expMatch.index) : p;
  const [intPat = '', decPat = ''] = mantissa.split('.');
  const decimals = decPat.replace(/[^0#?]/g, '').length;
  const minInt = (intPat.match(/0/g) ?? []).length;
  const grouping = intPat.includes(',');
  let exponent = 0;
  if (expMatch) {
    exponent = value === 0 ? 0 : Math.floor(Math.log10(Math.abs(value)));
    value /= 10 ** exponent;
  }
  let fixed = Math.abs(value).toFixed(decimals);
  if (decPat && /#/.test(decPat)) {
    const required = (decPat.match(/0/g) ?? []).length;
    const [whole = '', frac = ''] = fixed.split('.');
    let trimmed = frac;
    while (trimmed.length > required && trimmed.endsWith('0')) trimmed = trimmed.slice(0, -1);
    fixed = trimmed ? `${whole}.${trimmed}` : whole;
  }
  const parts = fixed.split('.');
  let ip = parts[0] ?? '';
  const dp = parts[1];
  if (ip === '0' && minInt === 0) ip = '';
  ip = ip.padStart(minInt, '0');
  if (grouping) ip = group(ip, thousandsSep);
  let out = dp !== undefined ? `${ip}${o.decimal}${dp}` : ip;
  if (expMatch) {
    const digits = (expMatch[2] ?? '00').length;
    const sign = exponent < 0 ? '-' : expMatch[1] === '+' ? '+' : '';
    out += `E${sign}${String(Math.abs(exponent)).padStart(digits, '0')}`;
  }
  return out;
}

const pad = (n: number, w = 2) => String(n).padStart(w, '0');

function renderDate(serial: number, tokens: Token[], o: Opts): string {
  const lang = o.locale.startsWith('en') ? 'en' : 'es';
  const d = new Date(Math.round((serial - 25569) * 86400) * 1000); // 25569 = 1970-01-01
  const hasAmPm = tokens.some((t) => t.kind === 'date' && (t.text === 'AM/PM' || t.text === 'A/P'));
  const dateTokens = tokens.flatMap((t) => (t.kind === 'date' ? [t.text] : []));
  const H = d.getUTCHours();
  const month = MONTHS[lang][d.getUTCMonth()] ?? '';
  const day = DAYS[lang][d.getUTCDay()] ?? '';
  let out = '';
  let pos = 0;
  for (const t of tokens) {
    if (t.kind === 'lit') {
      out += t.text;
      continue;
    }
    if (t.kind !== 'date') continue;
    const k = t.text;
    const before = dateTokens[pos - 1] ?? '';
    const after = dateTokens[pos + 1] ?? '';
    pos++;
    const isMinute = (k === 'm' || k === 'mm') && (before.startsWith('h') || after.startsWith('s'));
    if (k === 'yyyy' || k === 'yyy') out += d.getUTCFullYear();
    else if (k.startsWith('y')) out += pad(d.getUTCFullYear() % 100);
    else if (isMinute) out += k === 'mm' ? pad(d.getUTCMinutes()) : d.getUTCMinutes();
    else if (k === 'mmmmm') out += month.charAt(0).toUpperCase();
    else if (k === 'mmmm') out += month;
    else if (k === 'mmm') out += month.slice(0, 3);
    else if (k === 'mm') out += pad(d.getUTCMonth() + 1);
    else if (k === 'm') out += d.getUTCMonth() + 1;
    else if (k === 'dddd') out += day;
    else if (k === 'ddd') out += day.slice(0, 3);
    else if (k === 'dd') out += pad(d.getUTCDate());
    else if (k === 'd') out += d.getUTCDate();
    else if (k.startsWith('h')) {
      const h = hasAmPm ? ((H + 11) % 12) + 1 : H;
      out += k === 'hh' ? pad(h) : h;
    } else if (k.startsWith('s')) out += k === 'ss' ? pad(d.getUTCSeconds()) : d.getUTCSeconds();
    else if (k === 'AM/PM') out += H < 12 ? 'AM' : 'PM';
    else if (k === 'A/P') out += H < 12 ? 'A' : 'P';
  }
  return out;
}

/** Texto que se muestra en la celda para un valor y un formato. */
export function formatValue(value: CellValue | null, nf: string | undefined, o: Opts): string {
  if (!value) return '';
  if (value.t === 'e') return value.v;
  if (value.t === 'b') return boolText(value.v, o.locale);
  const fmt = nf && nf.toLowerCase() !== 'general' ? nf : '';
  const sections = fmt ? splitSections(fmt) : [];
  if (value.t === 's') {
    const textSection = sections.length >= 4 ? sections[3] : sections.find((s) => s.includes('@'));
    if (!textSection) return value.v;
    return tokenize(textSection).map((t) => (t.kind === 'lit' ? t.text : t.kind === 'text' ? value.v : '')).join('');
  }
  const n = value.v;
  if (!fmt) return general(n, o.decimal);
  let section = sections[0] ?? '';
  let abs = false;
  if (n < 0 && sections.length >= 2 && sections[1]) {
    section = sections[1];
    abs = true;
  } else if (n === 0 && sections.length >= 3 && sections[2]) {
    section = sections[2];
  }
  const tokens = tokenize(section);
  if (tokens.some((t) => t.kind === 'date')) return n < 0 ? '#####' : renderDate(n, tokens, o);
  const value2 = (abs ? Math.abs(n) : n) * 100 ** tokens.filter((t) => t.kind === 'pct').length;
  const pattern = tokens.flatMap((t) => (t.kind === 'num' ? [t.text] : [])).join('');
  if (!pattern) return tokens.map((t) => (t.kind === 'lit' ? t.text : t.kind === 'pct' ? '%' : '')).join('');
  const numberText = renderNumber(Math.abs(value2), pattern, o);
  let out = '';
  let placed = false;
  for (const t of tokens) {
    if (t.kind === 'lit') out += t.text;
    else if (t.kind === 'pct') out += '%';
    else if (t.kind === 'num' && !placed) {
      out += numberText;
      placed = true;
    }
  }
  // Como Excel: con una sola sección, el signo negativo va al principio («-$5.00»).
  return value2 < 0 && /[1-9]/.test(numberText) ? `-${out}` : out;
}

/** Formatos del menú «Formato de número» (los mismos códigos que Excel y Google Sheets). */
export const NUMBER_FORMATS = {
  general: 'General',
  number: '#,##0.00',
  currency: '$#,##0.00',
  accounting: '_-$* #,##0.00_-;-$* #,##0.00_-;_-$* "-"??_-;_-@_-',
  percent: '0.00%',
  scientific: '0.00E+00',
  dateShort: 'dd/mm/yyyy',
  dateLong: 'dddd, d "de" mmmm "de" yyyy',
  time: 'hh:mm:ss',
  dateTime: 'dd/mm/yyyy hh:mm',
  text: '@',
} as const;

/** Sube o baja un decimal en el formato (botones «Aumentar/Disminuir decimales»). */
export function changeDecimals(nf: string | undefined, delta: 1 | -1): string {
  const base = !nf || nf === 'General' ? '0' : nf;
  return splitSections(base)
    .map((s) => {
      const m = /([0#,]*[0#])(?:\.([0#]*))?/.exec(s);
      if (!m) return s;
      const decimals = (m[2] ?? '').length + delta;
      const intPart = m[1] ?? '0';
      const replacement = decimals > 0 ? `${intPart}.${'0'.repeat(decimals)}` : intPart;
      return s.slice(0, m.index) + replacement + s.slice(m.index + m[0].length);
    })
    .join(';');
}
