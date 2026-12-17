/** Luminancia relativa (WCAG) de un color «#RRGGBB»; undefined si no es un color así. */
export function luminance(color: string): number | undefined {
  const m = /^#([0-9a-f]{6})$/i.exec(color.trim());
  if (!m) return undefined;
  const n = parseInt(m[1]!, 16);
  const lin = (v: number) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * lin(n >> 16) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255);
}

/** Contraste WCAG entre dos colores «#RRGGBB» (de 1 a 21); 21 si alguno no se entiende (no se corrige nada). */
export function contrast(a: string, b: string): number {
  const la = luminance(a);
  const lb = luminance(b);
  if (la === undefined || lb === undefined) return 21;
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/**
 * Color «automático» del texto sobre un relleno: oscuro sobre rellenos claros y claro sobre rellenos oscuros, para
 * que se lea siempre (la hoja tiene fondo oscuro y el texto automático es claro; sobre un relleno claro no se vería).
 * Solo se usa cuando la celda no tiene un color de fuente propio.
 */
export function autoTextColor(fill: string): string | undefined {
  const l = luminance(fill);
  if (l === undefined) return undefined;
  // Por encima de ~0.18 el texto oscuro contrasta más que el claro.
  return l > 0.179 ? '#14171C' : '#F4F6FA';
}

/** Fondo de la hoja en el tema oscuro (--rc-sheet-bg en styles/spreadsheet.css). */
export const SCREEN_PAGE = '#0A0D13';

function hsl(color: string): [number, number, number] | undefined {
  const m = /^#([0-9a-f]{6})$/i.exec(color.trim());
  if (!m) return undefined;
  const n = parseInt(m[1]!, 16);
  const [r, g, b] = [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
  const hi = Math.max(r, g, b);
  const lo = Math.min(r, g, b);
  const l = (hi + lo) / 2;
  if (hi === lo) return [0, 0, l];
  const d = hi - lo;
  const s = l > 0.5 ? d / (2 - hi - lo) : d / (hi + lo);
  const h = hi === r ? (g - b) / d + (g < b ? 6 : 0) : hi === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h / 6, s, l];
}

function hex(h: number, s: number, l: number): string {
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const part = (t: number) => {
    const x = t < 0 ? t + 1 : t > 1 ? t - 1 : t;
    const v = x < 1 / 6 ? p + (q - p) * 6 * x : x < 1 / 2 ? q : x < 2 / 3 ? p + (q - p) * (2 / 3 - x) * 6 : p;
    return Math.round(v * 255).toString(16).padStart(2, '0');
  };
  return `#${part(h + 1 / 3)}${part(h)}${part(h - 1 / 3)}`.toUpperCase();
}

/**
 * El color de una letra sin relleno sobre el fondo de la hoja: si casi no se lee (contraste menor que 3, como el
 * gris azulado de «Título» o el negro sobre la hoja oscura), el mismo tono más claro (u oscuro) hasta leerse bien
 * (4.5). Solo cambia lo que se ve en pantalla; la celda guarda su color.
 */
export function readableOn(color: string, back: string): string {
  if (contrast(color, back) >= 3) return color;
  const c = hsl(color);
  const b = luminance(back);
  if (!c || b === undefined) return color;
  const [h, s, l] = c;
  const step = b < 0.5 ? 0.01 : -0.01;
  for (let k = l + step; k >= 0 && k <= 1; k += step) {
    const out = hex(h, s, k);
    if (contrast(out, back) >= 4.5) return out;
  }
  return b < 0.5 ? '#FFFFFF' : '#000000';
}
