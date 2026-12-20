/**
 * Objetos de dibujo de una hoja (Insertar → Imagen, Formas, Íconos, Cuadro de texto). Ver backend/app/sheets/drawings.py:
 * cada objeto se ancla a una celda (`r`, `c`) con un desplazamiento (`x`, `y`) y un tamaño (`w`, `h`) en píxeles al
 * 100 %; la lista va de abajo hacia arriba (el último se ve encima). Aquí está lo que no depende de React: la geometría
 * de las formas, pasar de la posición en pantalla al ancla, alinear, distribuir, agrupar y cambiar el orden.
 */
import type { Axis } from '../layout';
import { chartOf, type ChartFields } from './charts';
import { slicerOf, type SlicerFields } from './slicers';
import type { Op } from './types';

export const SHAPES = [
  'rect', 'roundRect', 'ellipse', 'triangle', 'rtTriangle', 'diamond', 'parallelogram', 'trapezoid', 'pentagon', 'hexagon',
  'octagon', 'star5', 'star4', 'heart', 'rightArrow', 'leftArrow', 'upArrow', 'downArrow', 'leftRightArrow', 'chevron',
  'homePlate', 'mathPlus', 'cloud', 'wedgeRectCallout', 'wedgeEllipseCallout', 'can', 'cube', 'smileyFace', 'lightningBolt',
  'line', 'arrow',
] as const;
export type ShapeName = (typeof SHAPES)[number];
export const LINES: ReadonlySet<string> = new Set(['line', 'arrow']);
/** Grupos de la galería de formas, como en Excel. */
export const SHAPE_GROUPS: { id: 'lines' | 'basic' | 'arrows' | 'stars' | 'callouts'; shapes: ShapeName[] }[] = [
  { id: 'lines', shapes: ['line', 'arrow'] },
  { id: 'basic', shapes: ['rect', 'roundRect', 'ellipse', 'triangle', 'rtTriangle', 'diamond', 'parallelogram', 'trapezoid', 'pentagon', 'hexagon', 'octagon', 'can', 'cube', 'heart', 'smileyFace', 'lightningBolt', 'cloud', 'mathPlus'] },
  { id: 'arrows', shapes: ['rightArrow', 'leftArrow', 'upArrow', 'downArrow', 'leftRightArrow', 'chevron', 'homePlate'] },
  { id: 'stars', shapes: ['star5', 'star4'] },
  { id: 'callouts', shapes: ['wedgeRectCallout', 'wedgeEllipseCallout'] },
];

export type DrawingFont = { sz: number; b: boolean; i: boolean; u: boolean; color: string; align: 'left' | 'center' | 'right'; valign: 'top' | 'middle' | 'bottom' };
type Base = {
  id: string; name: string; alt: string; r: number; c: number; x: number; y: number; w: number; h: number; rot: number;
  fh: boolean; fv: boolean; hidden: boolean; group: string | null;
};
export type ImageDrawing = Base & { kind: 'image'; image: string; line: string | null; lw: number };
export type ShapeDrawing = Base & {
  kind: 'shape' | 'text'; shape: ShapeName; fill: string | null; line: string | null; lw: number; text: string; font: DrawingFont;
};
export type IconDrawing = Base & { kind: 'icon'; icon: string; fill: string; image: string | null };
/** Un gráfico (ver `charts.ts`). */
export type ChartDrawing = Base & ChartFields & { kind: 'chart' };
/** Una segmentación de datos (ver `slicers.ts`). */
export type SlicerDrawing = Base & SlicerFields & { kind: 'slicer' };
export type Drawing = ImageDrawing | ShapeDrawing | IconDrawing | ChartDrawing | SlicerDrawing;

export const MAX_OBJECTS = 500;
export const MAX_PX = 20000;
export const DEFAULT_FONT: DrawingFont = { sz: 11, b: false, i: false, u: false, color: '#000000', align: 'center', valign: 'middle' };
const BASE_DEFAULTS = { name: '', alt: '', x: 0, y: 0, rot: 0, fh: false, fv: false, hidden: false, group: null };

/** Los objetos de una hoja tal como llegan (con los valores predeterminados escritos). */
export function objectsOf(raw: unknown): Drawing[] {
  return Array.isArray(raw)
    ? (raw as Drawing[]).map((o) => (o.kind === 'chart' ? chartOf({ ...BASE_DEFAULTS, ...o }) : o.kind === 'slicer' ? slicerOf({ ...BASE_DEFAULTS, ...o })
      : { ...BASE_DEFAULTS, ...o }) as Drawing)
    : [];
}

export const newId = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);

/** «Rectángulo 3», «Imagen 2»: el siguiente número libre para ese nombre. */
export function nextName(objs: readonly Drawing[], base: string): string {
  const used = new Set(objs.map((o) => o.name));
  let n = 1;
  while (used.has(`${base} ${n}`)) n++;
  return `${base} ${n}`;
}

// ---- posición

export type Box = { left: number; top: number; width: number; height: number };

/** Dónde se dibuja el objeto (px con zoom, desde la esquina de la hoja). */
export function boxOf(o: Pick<Base, 'r' | 'c' | 'x' | 'y' | 'w' | 'h'>, rows: Axis, cols: Axis): Box {
  const z = cols.zoom;
  return { left: cols.start(o.c) + o.x * z, top: rows.start(o.r) + o.y * z, width: o.w * z, height: o.h * z };
}

/** El ancla (celda + desplazamiento al 100 %) de un punto de la hoja en px con zoom. */
export function anchorAt(left: number, top: number, rows: Axis, cols: Axis): Pick<Base, 'r' | 'c' | 'x' | 'y'> {
  const z = cols.zoom || 1;
  const c = cols.at(Math.max(0, left));
  const r = rows.at(Math.max(0, top));
  const round = (v: number) => Math.max(0, Math.min(MAX_PX, Math.round(v * 100) / 100));
  return { r, c, x: round((Math.max(0, left) - cols.start(c)) / z), y: round((Math.max(0, top) - rows.start(r)) / z) };
}

/** El objeto llevado a otra caja (px con zoom): nueva ancla y tamaño. */
export function placed<T extends Drawing>(o: T, box: Box, rows: Axis, cols: Axis): T {
  const z = cols.zoom || 1;
  const size = (v: number) => Math.max(1, Math.min(MAX_PX, Math.round((v / z) * 100) / 100));
  return { ...o, ...anchorAt(box.left, box.top, rows, cols), w: size(box.width), h: size(box.height) };
}

/** La caja que encierra varias cajas. */
export function bounds(boxes: readonly Box[]): Box {
  const left = Math.min(...boxes.map((b) => b.left));
  const top = Math.min(...boxes.map((b) => b.top));
  const right = Math.max(...boxes.map((b) => b.left + b.width));
  const bottom = Math.max(...boxes.map((b) => b.top + b.height));
  return { left, top, width: right - left, height: bottom - top };
}

export type ResizeHandle = 'n' | 's' | 'e' | 'w' | 'ne' | 'nw' | 'se' | 'sw';

/** Arrastrar un controlador de tamaño `dx`, `dy` px. `keep`: mantener la proporción (en las esquinas). */
export function resized(box: Box, handle: ResizeHandle, dx: number, dy: number, keep: boolean): Box {
  let { left, top, width, height } = box;
  if (handle.includes('e')) width += dx;
  if (handle.includes('w')) { left += dx; width -= dx; }
  if (handle.includes('s')) height += dy;
  if (handle.includes('n')) { top += dy; height -= dy; }
  if (keep && handle.length === 2 && box.width > 0 && box.height > 0) {
    const ratio = box.width / box.height;
    if (Math.abs(width / box.width) >= Math.abs(height / box.height)) {
      const h = width / ratio;
      if (handle.includes('n')) top += height - h;
      height = h;
    } else {
      const w = height * ratio;
      if (handle.includes('w')) left += width - w;
      width = w;
    }
  }
  // Un objeto no queda con tamaño negativo: si se arrastra más allá del lado opuesto, se detiene en 2 px.
  if (width < 2) { if (handle.includes('w')) left -= 2 - width; width = 2; }
  if (height < 2) { if (handle.includes('n')) top -= 2 - height; height = 2; }
  return { left, top, width, height };
}

/** Como `resized`, para un objeto girado `rot` grados: el arrastre se lleva a los ejes del objeto y el lado (o la
 * esquina) opuesto queda en su lugar en la pantalla. */
export function resizedRotated(box: Box, handle: ResizeHandle, dx: number, dy: number, keep: boolean, rot: number): Box {
  if (!rot) return resized(box, handle, dx, dy, keep);
  const a = (rot * Math.PI) / 180;
  const cos = Math.cos(a);
  const sin = Math.sin(a);
  const next = resized(box, handle, dx * cos + dy * sin, -dx * sin + dy * cos, keep);
  // El centro se movió `d` sin girar; girado, ese movimiento es R·d: se corrige la diferencia.
  const d = { x: next.left + next.width / 2 - (box.left + box.width / 2), y: next.top + next.height / 2 - (box.top + box.height / 2) };
  const rd = { x: d.x * cos - d.y * sin, y: d.x * sin + d.y * cos };
  return { ...next, left: next.left + rd.x - d.x, top: next.top + rd.y - d.y };
}

/** El ángulo (grados, en el sentido del reloj, 0 hacia arriba) del puntero respecto al centro de la caja. */
export function angleTo(box: Box, x: number, y: number, snap: boolean): number {
  const cx = box.left + box.width / 2;
  const cy = box.top + box.height / 2;
  let deg = (Math.atan2(x - cx, cy - y) * 180) / Math.PI;
  if (snap) deg = Math.round(deg / 15) * 15;
  deg = Math.round(deg * 10) / 10;
  return deg > 180 ? deg - 360 : deg <= -180 ? deg + 360 : deg;
}

// ---- alinear y distribuir

export type AlignMode = 'left' | 'center' | 'right' | 'top' | 'middle' | 'bottom' | 'distributeH' | 'distributeV';

/** Las cajas nuevas de los objetos (por identificador) al alinearlos entre sí, como Excel (Alinear objetos). */
export function aligned(items: readonly { id: string; box: Box }[], mode: AlignMode): Map<string, Box> {
  const out = new Map<string, Box>();
  if (items.length < 2) return out;
  const all = bounds(items.map((i) => i.box));
  if (mode === 'distributeH' || mode === 'distributeV') {
    if (items.length < 3) return out;
    const horizontal = mode === 'distributeH';
    const sorted = [...items].sort((a, b) => (horizontal ? a.box.left - b.box.left : a.box.top - b.box.top));
    const used = sorted.reduce((acc, i) => acc + (horizontal ? i.box.width : i.box.height), 0);
    const gap = ((horizontal ? all.width : all.height) - used) / (sorted.length - 1);
    let at = horizontal ? all.left : all.top;
    for (const i of sorted) {
      out.set(i.id, horizontal ? { ...i.box, left: at } : { ...i.box, top: at });
      at += (horizontal ? i.box.width : i.box.height) + gap;
    }
    return out;
  }
  for (const { id, box } of items) {
    const next = { ...box };
    if (mode === 'left') next.left = all.left;
    if (mode === 'center') next.left = all.left + (all.width - box.width) / 2;
    if (mode === 'right') next.left = all.left + all.width - box.width;
    if (mode === 'top') next.top = all.top;
    if (mode === 'middle') next.top = all.top + (all.height - box.height) / 2;
    if (mode === 'bottom') next.top = all.top + all.height - box.height;
    out.set(id, next);
  }
  return out;
}

// ---- selección, grupos y orden

/** Al elegir un objeto se eligen también los de su grupo. */
export function withGroups(objs: readonly Drawing[], ids: Iterable<string>): string[] {
  const chosen = new Set(ids);
  const groups = new Set(objs.filter((o) => chosen.has(o.id) && o.group).map((o) => o.group));
  return objs.filter((o) => chosen.has(o.id) || (o.group && groups.has(o.group))).map((o) => o.id);
}

/** Agrupar: los objetos quedan juntos (en el lugar del que estaba más arriba) y con un mismo grupo. */
export function grouped(objs: readonly Drawing[], ids: readonly string[], group: string): Drawing[] | null {
  const chosen = new Set(ids);
  if (chosen.size < 2) return null;
  const members = objs.filter((o) => chosen.has(o.id)).map((o) => ({ ...o, group }));
  const top = Math.max(...objs.map((o, i) => (chosen.has(o.id) ? i : -1)));
  const before = objs.slice(0, top + 1).filter((o) => !chosen.has(o.id));
  const after = objs.slice(top + 1);
  return [...before, ...members, ...after];
}

export type OrderMode = 'front' | 'back' | 'forward' | 'backward';

/** El orden nuevo (identificadores, de abajo hacia arriba) al traer adelante o enviar atrás los elegidos. */
export function reordered(objs: readonly Drawing[], ids: readonly string[], mode: OrderMode): string[] {
  const chosen = new Set(ids);
  const list = objs.map((o) => o.id);
  if (mode === 'front') return [...list.filter((x) => !chosen.has(x)), ...list.filter((x) => chosen.has(x))];
  if (mode === 'back') return [...list.filter((x) => chosen.has(x)), ...list.filter((x) => !chosen.has(x))];
  const out = [...list];
  if (mode === 'forward') {
    for (let i = out.length - 2; i >= 0; i--) {
      if (chosen.has(out[i]!) && !chosen.has(out[i + 1]!)) [out[i], out[i + 1]] = [out[i + 1]!, out[i]!];
    }
  } else {
    for (let i = 1; i < out.length; i++) {
      if (chosen.has(out[i]!) && !chosen.has(out[i - 1]!)) [out[i], out[i - 1]] = [out[i - 1]!, out[i]!];
    }
  }
  return out;
}

export const putOp = (sheet: string, objects: Drawing[], at?: number): Op => ({ type: 'objects_put', sheet, objects, ...(at === undefined ? {} : { at }) });
export const deleteOp = (sheet: string, ids: string[]): Op => ({ type: 'objects_delete', sheet, ids });
export const orderOp = (sheet: string, ids: string[]): Op => ({ type: 'objects_order', sheet, ids });

/** El objeto copiado (Duplicar): otro identificador, otro nombre y un poco más abajo a la derecha. */
export function duplicated(objs: readonly Drawing[], chosen: readonly Drawing[], rows: Axis, cols: Axis): Drawing[] {
  const taken = [...objs];
  const groupMap = new Map<string, string>();
  return chosen.map((o) => {
    const box = boxOf(o, rows, cols);
    const shift = 12 * (cols.zoom || 1);
    const base = o.name.replace(/\s+\d+$/, '') || o.kind;
    const copy = {
      ...placed(o, { ...box, left: box.left + shift, top: box.top + shift }, rows, cols),
      id: newId(), name: nextName(taken, base),
      group: o.group ? (groupMap.get(o.group) ?? groupMap.set(o.group, newId()).get(o.group)!) : null,
    } as Drawing;
    taken.push(copy);
    return copy;
  });
}

// ---- geometría de las formas (px de la caja del objeto, sin girar ni voltear)

const pts = (list: [number, number][]) => `M${list.map(([x, y]) => `${round2(x)},${round2(y)}`).join(' L')} Z`;
const round2 = (v: number) => Math.round(v * 100) / 100;
const scaled = (w: number, h: number, list: [number, number][]) => pts(list.map(([x, y]) => [x * w, y * h]));

function ellipsePath(cx: number, cy: number, rx: number, ry: number): string {
  return `M${round2(cx - rx)},${round2(cy)} A${round2(rx)},${round2(ry)} 0 1 1 ${round2(cx + rx)},${round2(cy)} A${round2(rx)},${round2(ry)} 0 1 1 ${round2(cx - rx)},${round2(cy)} Z`;
}

function star(w: number, h: number, points: number, inner: number): string {
  const list: [number, number][] = [];
  for (let i = 0; i < points * 2; i++) {
    const a = -Math.PI / 2 + (i * Math.PI) / points;
    const k = i % 2 ? inner : 1;
    list.push([w / 2 + (w / 2) * k * Math.cos(a), h / 2 + (h / 2) * k * Math.sin(a)]);
  }
  return pts(list);
}

// lightningBolt de Office (presetShapeDefinitions, en un espacio de 21600)
const BOLT: [number, number][] = [[8472, 0], [12860, 6080], [11050, 6797], [16577, 12007], [14767, 12877], [21600, 21600], [10012, 14915], [12222, 13987], [5022, 9705], [7602, 8382], [0, 3890]];

/** El trazo SVG de una forma en una caja de `w` × `h` px: `d` (relleno y contorno) y `extra` (solo contorno). */
export function shapePath(shape: string, w: number, h: number): { d: string; extra?: string } {
  const ss = Math.min(w, h);
  switch (shape) {
    case 'roundRect': {
      const r = ss * 0.1667;
      return { d: `M${r},0 H${w - r} A${r},${r} 0 0 1 ${w},${r} V${h - r} A${r},${r} 0 0 1 ${w - r},${h} H${r} A${r},${r} 0 0 1 0,${h - r} V${r} A${r},${r} 0 0 1 ${r},0 Z` };
    }
    case 'ellipse': return { d: ellipsePath(w / 2, h / 2, w / 2, h / 2) };
    case 'triangle': return { d: pts([[w / 2, 0], [w, h], [0, h]]) };
    case 'rtTriangle': return { d: pts([[0, 0], [w, h], [0, h]]) };
    case 'diamond': return { d: pts([[w / 2, 0], [w, h / 2], [w / 2, h], [0, h / 2]]) };
    case 'parallelogram': { const o = ss * 0.25; return { d: pts([[o, 0], [w, 0], [w - o, h], [0, h]]) }; }
    case 'trapezoid': { const o = ss * 0.25; return { d: pts([[o, 0], [w - o, 0], [w, h], [0, h]]) }; }
    case 'pentagon': return { d: scaled(w, h, [[0.5, 0], [1, 0.382], [0.809, 1], [0.191, 1], [0, 0.382]]) };
    case 'hexagon': { const o = ss * 0.25; return { d: pts([[o, 0], [w - o, 0], [w, h / 2], [w - o, h], [o, h], [0, h / 2]]) }; }
    case 'octagon': { const o = ss * 0.2929; return { d: pts([[o, 0], [w - o, 0], [w, o], [w, h - o], [w - o, h], [o, h], [0, h - o], [0, o]]) }; }
    case 'star5': return { d: star(w, h, 5, 0.382) };
    case 'star4': return { d: star(w, h, 4, 0.3) };
    case 'heart':
      return { d: `M${w / 2},${h * 0.25} C${w / 2},0 0,0 0,${h * 0.3} C0,${h * 0.6} ${w / 2},${h * 0.8} ${w / 2},${h} C${w / 2},${h * 0.8} ${w},${h * 0.6} ${w},${h * 0.3} C${w},0 ${w / 2},0 ${w / 2},${h * 0.25} Z` };
    case 'rightArrow': { const k = Math.min(w, ss * 0.5); return { d: pts([[0, h * 0.25], [w - k, h * 0.25], [w - k, 0], [w, h / 2], [w - k, h], [w - k, h * 0.75], [0, h * 0.75]]) }; }
    case 'leftArrow': { const k = Math.min(w, ss * 0.5); return { d: pts([[w, h * 0.25], [k, h * 0.25], [k, 0], [0, h / 2], [k, h], [k, h * 0.75], [w, h * 0.75]]) }; }
    case 'downArrow': { const k = Math.min(h, ss * 0.5); return { d: pts([[w * 0.25, 0], [w * 0.25, h - k], [0, h - k], [w / 2, h], [w, h - k], [w * 0.75, h - k], [w * 0.75, 0]]) }; }
    case 'upArrow': { const k = Math.min(h, ss * 0.5); return { d: pts([[w * 0.25, h], [w * 0.25, k], [0, k], [w / 2, 0], [w, k], [w * 0.75, k], [w * 0.75, h]]) }; }
    case 'leftRightArrow': {
      const k = Math.min(w / 2, ss * 0.5);
      return { d: pts([[0, h / 2], [k, 0], [k, h * 0.25], [w - k, h * 0.25], [w - k, 0], [w, h / 2], [w - k, h], [w - k, h * 0.75], [k, h * 0.75], [k, h]]) };
    }
    case 'chevron': { const o = Math.min(w, ss * 0.5); return { d: pts([[0, 0], [w - o, 0], [w, h / 2], [w - o, h], [0, h], [o, h / 2]]) }; }
    case 'homePlate': { const o = Math.min(w, ss * 0.5); return { d: pts([[0, 0], [w - o, 0], [w, h / 2], [w - o, h], [0, h]]) }; }
    case 'mathPlus': {
      const t = ss * 0.24;
      const x0 = (w - t) / 2;
      const y0 = (h - t) / 2;
      const m = ss * 0.12;
      return { d: pts([[x0, m], [x0 + t, m], [x0 + t, y0], [w - m, y0], [w - m, y0 + t], [x0 + t, y0 + t], [x0 + t, h - m], [x0, h - m], [x0, y0 + t], [m, y0 + t], [m, y0], [x0, y0]]) };
    }
    case 'cloud': {
      const p = (x: number, y: number) => `${round2(x * w)},${round2(y * h)}`;
      return {
        d: `M${p(0.2, 0.85)} C${p(0.04, 0.85)} ${p(0, 0.62)} ${p(0.13, 0.55)} C${p(0.05, 0.35)} ${p(0.22, 0.2)} ${p(0.36, 0.28)} `
          + `C${p(0.42, 0.06)} ${p(0.66, 0.04)} ${p(0.72, 0.22)} C${p(0.9, 0.16)} ${p(1, 0.36)} ${p(0.92, 0.5)} `
          + `C${p(1.02, 0.62)} ${p(0.94, 0.86)} ${p(0.78, 0.84)} C${p(0.7, 1)} ${p(0.46, 1)} ${p(0.42, 0.88)} C${p(0.34, 0.96)} ${p(0.24, 0.94)} ${p(0.2, 0.85)} Z`,
      };
    }
    case 'wedgeRectCallout': {
      const b = h * 0.8;
      return { d: pts([[0, 0], [w, 0], [w, b], [w * 0.42, b], [w * 0.18, h], [w * 0.24, b], [0, b]]) };
    }
    case 'wedgeEllipseCallout': {
      const ry = h * 0.4;
      const cx = w / 2;
      const a1 = (110 * Math.PI) / 180;
      const a2 = (135 * Math.PI) / 180;
      const p1 = [cx + (w / 2) * Math.cos(a1), ry + ry * Math.sin(a1)];
      const p2 = [cx + (w / 2) * Math.cos(a2), ry + ry * Math.sin(a2)];
      return { d: `M${round2(p1[0]!)},${round2(p1[1]!)} A${round2(w / 2)},${round2(ry)} 0 1 0 ${round2(p2[0]!)},${round2(p2[1]!)} L${round2(w * 0.12)},${round2(h)} Z` };
    }
    case 'can': {
      const ry = Math.min(h * 0.25, ss * 0.25) / 2;
      return {
        d: `M0,${ry} A${w / 2},${ry} 0 0 1 ${w},${ry} V${h - ry} A${w / 2},${ry} 0 0 1 0,${h - ry} Z`,
        extra: `M0,${ry} A${w / 2},${ry} 0 0 0 ${w},${ry}`,
      };
    }
    case 'cube': {
      const d = ss * 0.25;
      return { d: pts([[0, d], [d, 0], [w, 0], [w, h - d], [w - d, h], [0, h]]), extra: `M0,${d} H${w - d} V${h} M${w - d},${d} L${w},0` };
    }
    case 'smileyFace': {
      const eye = (x: number) => ellipsePath(w * x, h * 0.37, w * 0.055, h * 0.055);
      return {
        d: `${ellipsePath(w / 2, h / 2, w / 2, h / 2)} ${eye(0.35)} ${eye(0.65)}`,
        extra: `M${w * 0.28},${h * 0.62} Q${w / 2},${h * 0.82} ${w * 0.72},${h * 0.62}`,
      };
    }
    case 'lightningBolt': return { d: pts(BOLT.map(([x, y]) => [(x / 21600) * w, (y / 21600) * h])) };
    case 'line':
    case 'arrow':
      return { d: `M0,0 L${w},${h}` };
    default:
      return { d: `M0,0 H${w} V${h} H0 Z` };
  }
}
