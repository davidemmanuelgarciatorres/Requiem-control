import type { ReactNode } from 'react';
import type { IconSetName } from './model/condformat';

/**
 * Iconos de los conjuntos de iconos del formato condicional, dibujados para REQUIEM (no son los de Excel). El índice 0
 * es el del valor más bajo. Se leen sobre la hoja oscura y sobre los rellenos claros.
 */

const GREEN = '#34C26B';
const YELLOW = '#F2B53A';
const RED = '#EF5350';
const GRAY = '#9AA3B2';
const PINK = '#F4A3A8';
const DARK = '#2A303B';
const RIM = '#C9D1DE';
const GOLD = '#F5B83D';

/** Flecha hacia arriba (girada: 90 a la derecha, 180 hacia abajo, 45 en diagonal). */
const arrow = (color: string, turn: number) => (
  <path d="M8 1.5 14 8h-3.6v6.5H5.6V8H2z" fill={color} transform={`rotate(${turn} 8 8)`} />
);
const circle = (color: string, rim = false) => <circle cx="8" cy="8" r="6" fill={color} stroke={rim ? RIM : undefined} strokeWidth={rim ? 1.2 : undefined} />;
const flag = (color: string) => (
  <>
    <rect x="3" y="1.5" width="1.6" height="13" rx="0.6" fill={GRAY} />
    <path d="M4.6 2h8.4l-2.2 3.2L13 8.4H4.6z" fill={color} />
  </>
);
const light = (color: string) => (
  <>
    <rect x="1.5" y="1.5" width="13" height="13" rx="3.5" fill={DARK} stroke={RIM} strokeWidth="1" />
    <circle cx="8" cy="8" r="4.3" fill={color} />
  </>
);
const check = (color: string) => <path d="M3.2 8.4 6.6 11.6 12.8 4.6" fill="none" stroke={color} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />;
const cross = (color: string) => <path d="M4 4l8 8M12 4l-8 8" stroke={color} strokeWidth="2.4" strokeLinecap="round" />;
const bang = (color: string) => (
  <>
    <path d="M8 3v6" stroke={color} strokeWidth="2.4" strokeLinecap="round" />
    <circle cx="8" cy="12.6" r="1.4" fill={color} />
  </>
);
const inCircle = (color: string, mark: (c: string) => ReactNode) => (
  <>
    {circle(color)}
    <g transform="translate(8 8) scale(0.72) translate(-8 -8)">{mark('#FFFFFF')}</g>
  </>
);
const STAR = 'M8 1.4l1.95 4.1 4.45.55-3.3 3.05.85 4.45L8 11.4l-3.95 2.15.85-4.45-3.3-3.05 4.45-.55z';
const HALF_STAR = 'M8 1.4V11.4l-3.95 2.15.85-4.45-3.3-3.05 4.45-.55z';
const star = (fill: 'none' | 'half' | 'full') => (
  <>
    <path d={STAR} fill={fill === 'full' ? GOLD : 'none'} stroke={GOLD} strokeWidth="1.2" strokeLinejoin="round" />
    {fill === 'half' && <path d={HALF_STAR} fill={GOLD} />}
  </>
);
/** Barras de señal: `on` de `total` llenas. */
const bars = (on: number, total: 4) => (
  <>
    {Array.from({ length: total }, (_, i) => (
      <rect key={i} x={1.5 + i * 3.4} y={12.5 - (i + 1) * 2.6} width="2.6" height={(i + 1) * 2.6 + 1} rx="0.5" fill={i < on ? '#5B8DEF' : 'none'} stroke="#5B8DEF" strokeWidth="0.9" />
    ))}
  </>
);
/** Círculo lleno en cuartos (0 a 4). */
const quarters = (q: number) => {
  const c = '#9AA3B2';
  if (q === 4) return circle(c);
  const end = (q / 4) * 2 * Math.PI;
  const x = 8 + 6 * Math.sin(end);
  const y = 8 - 6 * Math.cos(end);
  return (
    <>
      <circle cx="8" cy="8" r="6" fill="none" stroke={c} strokeWidth="1.2" />
      {q > 0 && <path d={`M8 8V2A6 6 0 ${q > 2 ? 1 : 0} 1 ${x.toFixed(2)} ${y.toFixed(2)}z`} fill={c} />}
    </>
  );
};
/** Cuatro cuadros (2×2), `on` llenos. */
const boxes = (on: number) => (
  <>
    {[[1.5, 1.5], [8.5, 1.5], [1.5, 8.5], [8.5, 8.5]].map(([x, y], i) => (
      <rect key={i} x={x} y={y} width="6" height="6" rx="1" fill={i < on ? '#5B8DEF' : 'none'} stroke="#5B8DEF" strokeWidth="1" />
    ))}
  </>
);
const triangle = (color: string, up: boolean) => <path d={up ? 'M8 3l5.5 9h-11z' : 'M8 13 2.5 4h11z'} fill={color} />;
const dash = (color: string) => <rect x="3" y="6.8" width="10" height="2.4" rx="1" fill={color} />;

const GLYPHS: Record<IconSetName, () => ReactNode[]> = {
  '3Arrows': () => [arrow(RED, 180), arrow(YELLOW, 90), arrow(GREEN, 0)],
  '3ArrowsGray': () => [arrow(GRAY, 180), arrow(GRAY, 90), arrow(GRAY, 0)],
  '3Triangles': () => [triangle(RED, false), dash(YELLOW), triangle(GREEN, true)],
  '4Arrows': () => [arrow(RED, 180), arrow(YELLOW, 135), arrow(YELLOW, 45), arrow(GREEN, 0)],
  '4ArrowsGray': () => [arrow(GRAY, 180), arrow(GRAY, 135), arrow(GRAY, 45), arrow(GRAY, 0)],
  '5Arrows': () => [arrow(RED, 180), arrow(YELLOW, 135), arrow(YELLOW, 90), arrow(YELLOW, 45), arrow(GREEN, 0)],
  '5ArrowsGray': () => [arrow(GRAY, 180), arrow(GRAY, 135), arrow(GRAY, 90), arrow(GRAY, 45), arrow(GRAY, 0)],
  '3TrafficLights1': () => [circle(RED), circle(YELLOW), circle(GREEN)],
  '3TrafficLights2': () => [light(RED), light(YELLOW), light(GREEN)],
  '3Signs': () => [<path key="d" d="M8 1.8 14.2 8 8 14.2 1.8 8z" fill={RED} />, triangle(YELLOW, true), circle(GREEN)],
  '4TrafficLights': () => [circle(DARK, true), circle(RED), circle(YELLOW), circle(GREEN)],
  '4RedToBlack': () => [circle(DARK, true), circle(GRAY), circle(PINK), circle(RED)],
  '3Symbols': () => [inCircle(RED, cross), inCircle(YELLOW, bang), inCircle(GREEN, check)],
  '3Symbols2': () => [cross(RED), bang(YELLOW), check(GREEN)],
  '3Flags': () => [flag(RED), flag(YELLOW), flag(GREEN)],
  '3Stars': () => [star('none'), star('half'), star('full')],
  '4Rating': () => [bars(1, 4), bars(2, 4), bars(3, 4), bars(4, 4)],
  '5Rating': () => [bars(0, 4), bars(1, 4), bars(2, 4), bars(3, 4), bars(4, 4)],
  '5Quarters': () => [quarters(0), quarters(1), quarters(2), quarters(3), quarters(4)],
  '5Boxes': () => [boxes(0), boxes(1), boxes(2), boxes(3), boxes(4)],
};

/** Un icono de un conjunto (decorativo: el valor de la celda o el nombre del conjunto se dicen aparte). */
export function CfIcon({ set, i, className }: { set: IconSetName; i: number; className?: string }) {
  const all = GLYPHS[set]?.() ?? [];
  const glyph = all[Math.max(0, Math.min(all.length - 1, i))];
  return (
    <svg className={className} viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      {glyph}
    </svg>
  );
}

/** Los iconos de un conjunto, del más alto al más bajo (como los muestra la galería). */
export function CfIconRow({ set }: { set: IconSetName }) {
  const n = Number(set[0]);
  return (
    <span className="rc-cf-iconrow" aria-hidden="true">
      {Array.from({ length: n }, (_, k) => <CfIcon key={k} set={set} i={n - 1 - k} />)}
    </span>
  );
}
