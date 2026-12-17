/**
 * Hipervínculos (Insertar → Vínculo, Ctrl+K), como Excel: una dirección web o de correo, o un lugar de este libro.
 * El vínculo vive en el formato de la celda (`lk`); el servidor (`app/sheets/links.py`) decide qué direcciones se
 * aceptan con las mismas reglas que aquí, y la hoja solo abre las que pasan `safeHref`.
 */
import { colIndex, MAX_COLS, MAX_ROWS } from './a1';
import { findName, nameTarget } from './names';
import type { CellLink, DefinedName, Rect, SheetMeta } from './types';

export const SCHEMES = ['http', 'https', 'mailto', 'ftp', 'tel'] as const;
export const MAX_ADDRESS = 2048;
export const MAX_TIP = 255;
/** El estilo «Hipervínculo» de Office 2013+ (color `hlink` del tema y subrayado), como lo pone Excel al insertar. */
export const LINK_COLOR = '#0563C1';
export const VISITED_COLOR = '#954F72';
export const LINK_LOOK = { fc: LINK_COLOR, u: 'single' } as const;

const SCHEME = /^([A-Za-z][A-Za-z0-9+.-]*):/;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\x00-\x1f\x7f]/;
const EMAIL = /^[^@\s/:]+@[^@\s/:]+\.[^@\s/:]+$/;
const HOST = /^(www\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+([/:?#].*)?$/;

/** La dirección como la guarda el servidor, o null si no se puede abrir sin riesgo. Como Excel, `ana@ejemplo.com` es
 *  un correo y `www.ejemplo.com` una página (con https). */
export function linkAddress(raw: string): string | null {
  let text = raw.trim();
  if (!text || text.length > MAX_ADDRESS || CONTROL.test(text)) return null;
  text = text.replaceAll(' ', '%20');
  const m = SCHEME.exec(text);
  if (m) {
    const scheme = (m[1] ?? '').toLowerCase();
    if (!(SCHEMES as readonly string[]).includes(scheme)) return null;
    const rest = text.slice(m[0].length);
    if ((scheme === 'http' || scheme === 'https' || scheme === 'ftp') && !rest.startsWith('//')) return null;
    return `${scheme}:${rest}`;
  }
  if (EMAIL.test(text)) return `mailto:${text}`;
  if (HOST.test(text)) return `https://${text}`;
  return null;
}

/** El `href` que la hoja puede abrir (en otra pestaña), o null. Vuelve a revisar lo que llega del servidor. */
export function safeHref(link: CellLink | undefined | null): string | null {
  if (!link?.u) return null;
  const ok = linkAddress(link.u);
  return ok === link.u ? ok : null;
}

/** Correo con asunto, como el cuadro de Excel: mailto:ana@ejemplo.com?subject=Hola. */
export function mailto(email: string, subject: string): string | null {
  const to = email.trim().replace(/^mailto:/i, '');
  if (!EMAIL.test(to)) return null;
  const s = subject.trim();
  return `mailto:${to}${s ? `?subject=${encodeURIComponent(s)}` : ''}`;
}

const PLACE = /^(?:(?:'((?:[^']|'')+)'|([^'!]+))!)?\$?([A-Za-z]{1,3})\$?(\d{1,7})(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?$/;

/** A dónde lleva un lugar del libro (`Hoja2!A1`, `'Mis datos'!B2:C4`, `C5` en la hoja actual o un nombre
 *  definido), o null si ya no existe (una hoja borrada, por ejemplo: Excel tampoco cambia el vínculo). */
export function placeTarget(
  place: string, sheets: SheetMeta[], names: DefinedName[], current: SheetMeta,
): { sheet: SheetMeta; rect: Rect } | null {
  const text = place.trim().replace(/^#/, '');
  const m = PLACE.exec(text);
  if (m) {
    const named = (m[1] ?? '').replaceAll("''", "'") || m[2];
    const sheet = named === undefined ? current : sheets.find((s) => s.name.toLowerCase() === named.trim().toLowerCase());
    if (!sheet) return null;
    const c0 = colIndex(m[3] ?? '');
    const r0 = Number(m[4]) - 1;
    const c1 = m[5] ? colIndex(m[5]) : c0;
    const r1 = m[6] ? Number(m[6]) - 1 : r0;
    const rect = { r0: Math.min(r0, r1), c0: Math.min(c0, c1), r1: Math.max(r0, r1), c1: Math.max(c0, c1) };
    if (rect.r0 < 0 || rect.c0 < 0 || rect.r1 >= MAX_ROWS || rect.c1 >= MAX_COLS) return null;
    return { sheet, rect };
  }
  const name = findName(names, text, current.id);
  return name ? nameTarget(name, sheets) : null;
}

/** Lo que muestra la tarjeta del vínculo: la dirección sin `mailto:` o el lugar del libro. */
export function linkLabel(link: CellLink): string {
  if (link.u) return link.u.replace(/^mailto:/i, '');
  return link.l ?? '';
}
