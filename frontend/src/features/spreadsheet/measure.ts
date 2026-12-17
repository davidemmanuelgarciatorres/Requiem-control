/**
 * Medir el texto de una celda con su fuente: ajuste automático de ancho y alto, texto girado o vertical y «Reducir
 * hasta ajustar». Las medidas son sin zoom (píxeles de la hoja al 100 %).
 */
import type { CellStyle } from './model/types';

/** Alto de línea de las celdas (el line-height de .rc-cell). */
export const LINE_HEIGHT = 1.25;

let canvas: HTMLCanvasElement | null = null;
function context2d(): CanvasRenderingContext2D | null {
  try {
    canvas ??= document.createElement('canvas');
    return canvas.getContext('2d');
  } catch {
    return null; // sin canvas (por ejemplo en pruebas): se estima por número de caracteres
  }
}

/** Tamaño de la fuente de la celda en píxeles (10 pt si no tiene otro). */
export const fontPx = (s: CellStyle | null | undefined) => (s?.fs ?? 10) * (4 / 3);

/** La fuente de la hoja (--rc-font en tokens.css); con otra fuente, la celda usa `'Fuente', sans-serif` (Grid.tsx). */
const SHEET_FONT = "'Inter Variable', 'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
const widths = new Map<string, number>();
// Cuando termina de cargar una fuente, lo medido antes (con la fuente de reemplazo) ya no vale.
if (typeof document !== 'undefined') document.fonts?.addEventListener?.('loadingdone', () => widths.clear());

/** Ancho de una línea de texto con la fuente de la celda. */
export function textWidth(text: string, s: CellStyle | null | undefined): number {
  const px = fontPx(s);
  const font = `${s?.i ? 'italic ' : ''}${s?.b ? 700 : 400} ${px}px ${s?.ff ? `'${s.ff}', sans-serif` : SHEET_FONT}`;
  const k = `${font}\u0000${text}`;
  const known = widths.get(k);
  if (known !== undefined) return known;
  const ctx = context2d();
  let w = text.length * px * 0.55;
  if (ctx) {
    ctx.font = font;
    w = ctx.measureText(text).width;
  }
  if (widths.size > 4000) widths.clear();
  widths.set(k, w);
  return w;
}

/** Lo que ocupa el texto (sus líneas) en la celda, girado o vertical si lo está: la caja que lo contiene. */
export function textBox(text: string, s: CellStyle | null | undefined): { w: number; h: number } {
  const lines = text.split('\n');
  const px = fontPx(s);
  if (s?.vt) {
    // Letras una debajo de otra (cada una ocupa 1 em de alto); cada línea es una columna.
    return { w: lines.length * px * LINE_HEIGHT, h: Math.max(...lines.map((l) => [...l].length)) * px };
  }
  const w = Math.max(...lines.map((l) => textWidth(l, s)));
  const h = lines.length * px * LINE_HEIGHT;
  if (!s?.rot) return { w, h };
  const a = (s.rot * Math.PI) / 180;
  const cos = Math.abs(Math.cos(a));
  const sin = Math.abs(Math.sin(a));
  return { w: w * cos + h * sin, h: w * sin + h * cos };
}

/** Ancho de columna que necesita el texto (ajuste automático). */
export const neededWidth = (text: string, s: CellStyle | null) => textBox(text, s).w + 14 + (s?.ind ?? 0) * 12;

/** Alto de fila que necesita el texto (ajuste automático): con «Ajustar texto», las líneas que ocupa en ese ancho. */
export function neededHeight(text: string, s: CellStyle | null, width: number): number {
  if (s?.rot || s?.vt) return textBox(text, s).h + 8;
  const line = Math.ceil(fontPx(s) * 1.35);
  let lines = 0;
  for (const part of text.split('\n')) lines += s?.wr ? Math.max(1, Math.ceil(textWidth(part, s) / Math.max(10, width - 10))) : 1;
  return lines * line + 8;
}

/**
 * La altura de fila que pide una letra de `fs` puntos en una línea (24 px con la de 10 pt), o null si cabe en la fila
 * predeterminada: «Título» (18 pt) pide 39 px; «Título 1» (15 pt), 33.
 */
export function rowHeightFor(fs: number, defaultHeight: number): number | null {
  const need = Math.ceil(fontPx({ fs }) * 1.35) + 6;
  return need > defaultHeight + 2 ? need : null;
}

/**
 * Alineación «General» del texto girado o vertical, como la muestra Excel (y como LibreOffice la fija al abrir un
 * XLSX): hacia arriba (1° a 89°) y a -90°, a la izquierda; hacia abajo, a 90° y el texto vertical, a la derecha.
 */
export function turnedAlign(s: CellStyle | null | undefined): 'left' | 'right' | undefined {
  if (s?.vt) return 'right';
  const rot = s?.rot ?? 0;
  if (!rot) return undefined;
  return (rot > 0 && rot < 90) || rot === -90 ? 'left' : 'right';
}

/**
 * «Reducir hasta ajustar»: la escala de la fuente (1 = sin cambio) para que el texto quepa en el espacio libre de la
 * celda (ya con el zoom). Sin «Ajustar texto», que tiene prioridad (como en Excel).
 */
export function shrinkScale(text: string, s: CellStyle | null | undefined, room: { w: number; h: number }, zoom: number): number {
  if (!s?.sh || s.wr || !text) return 1;
  const box = textBox(text, s);
  const byWidth = room.w / Math.max(1, box.w * zoom);
  const byHeight = room.h / Math.max(1, box.h * zoom);
  // Horizontal: que quepa a lo ancho; vertical: a lo alto; girado: las dos cosas.
  const k = s.vt ? byHeight : s.rot ? Math.min(byWidth, byHeight) : byWidth;
  return Math.max(0.1, Math.min(1, k));
}
