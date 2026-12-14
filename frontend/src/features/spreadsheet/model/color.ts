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
