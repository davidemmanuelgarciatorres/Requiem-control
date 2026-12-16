/**
 * Geometría del cambio de tema «líquido»: el color nuevo nace en un punto (el botón que se tocó), se esparce por toda
 * la pantalla con una orilla ondulada y deja gotas al pasar:
 *
 * - **Salpicaduras** del color nuevo que salen disparadas por delante de la orilla y luego quedan cubiertas.
 * - **Gotas del color anterior** que quedan atrás, ya dentro del color nuevo, y se secan (se encogen hasta desaparecer).
 *
 * Todo es una sola figura por instante: un trazado SVG con la mancha, las salpicaduras (mismo sentido de giro) y las
 * gotas que quedan atrás (sentido contrario, como agujeros; regla de relleno «nonzero»). Todos los instantes tienen
 * exactamente los mismos comandos, para que el navegador pueda interpolar entre ellos (`clip-path: path(...)`).
 *
 * Es puro y determinista (semilla): se prueba sin navegador. Lo usa lib/themeTransition.
 */

export type Point = { x: number; y: number };

export type LiquidOptions = {
  /** Donde nace el color (en píxeles de la ventana). */
  origin: Point;
  width: number;
  height: number;
  /** Semilla del azar (la forma cambia con cada semilla y es siempre la misma para la misma semilla). */
  seed?: number;
};

/** Puntos de la orilla de la mancha, de cada salpicadura y de cada gota. */
export const RIM_POINTS = 180;
export const DROP_POINTS = 12;
export const SPLASHES = 14;
export const LEFTOVERS = 12;

/** Generador pseudoaleatorio pequeño y determinista (mulberry32). */
export function seededRandom(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const TAU = Math.PI * 2;
const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const smooth = (v: number) => {
  const x = clamp01(v);
  return x * x * (3 - 2 * x);
};

type Wave = { k: number; amp: number; phase: number; speed: number };
type Finger = { angle: number; width: number; amp: number; peak: number };
type Splash = { angle: number; start: number; reach: number; radius: number };
type Leftover = { angle: number; dist: number; radius: number; life: number };

export type Liquid = {
  /** Radio que cubre toda la ventana (con margen para la orilla ondulada). */
  readonly cover: number;
  /** La figura en el instante `t` (0 → 1), como listas de puntos: la mancha, las salpicaduras y las gotas. */
  shape(t: number): { rim: Point[]; splashes: Point[][]; leftovers: Point[][] };
  /** La misma figura como trazado SVG (todas las coordenadas con un decimal). */
  path(t: number): string;
};

/** Distancia desde el origen hasta la esquina más lejana de la ventana. */
export function farthestCorner({ origin, width, height }: LiquidOptions): number {
  const dx = Math.max(origin.x, width - origin.x);
  const dy = Math.max(origin.y, height - origin.y);
  return Math.hypot(dx, dy);
}

/** Cuánto ha avanzado la orilla (0 → 1): arranca rápido, como un líquido derramado, y se frena al cubrirlo todo. */
export function spread(t: number): number {
  const x = clamp01(t);
  return 1 - (1 - x) ** 1.9;
}

export function createLiquid(opts: LiquidOptions): Liquid {
  const rnd = seededRandom(opts.seed ?? 1);
  const { origin } = opts;
  const far = Math.max(1, farthestCorner(opts));
  // Al final la orilla (con su ondulación ya apagada) debe pasar la esquina más lejana.
  const cover = far * 1.08 + 24;

  const waves: Wave[] = [3, 5, 8, 13, 21].map((k, i) => ({ k, amp: [0.055, 0.04, 0.026, 0.016, 0.008][i]!, phase: rnd() * TAU, speed: (rnd() - 0.5) * 4 }));
  const fingers: Finger[] = Array.from({ length: 9 }, () => ({
    angle: rnd() * TAU,
    width: 0.07 + rnd() * 0.1,
    amp: 0.08 + rnd() * 0.17,
    peak: 0.2 + rnd() * 0.45,
  }));
  const splashes: Splash[] = Array.from({ length: SPLASHES }, (_, i) => ({
    angle: ((i + rnd() * 0.8) / SPLASHES) * TAU,
    start: 0.06 + rnd() * 0.5,
    reach: 0.12 + rnd() * 0.22,
    radius: (0.008 + rnd() * 0.018) * far,
  }));
  // Las gotas que quedan atrás caen dentro de la ventana (repartidas en franjas para que no se amontonen).
  const leftovers: Leftover[] = Array.from({ length: LEFTOVERS }, (_, i) => {
    const x = opts.width * (0.08 + 0.84 * ((i + rnd()) / LEFTOVERS));
    const y = opts.height * (0.1 + 0.8 * rnd());
    const dx = x - origin.x;
    const dy = y - origin.y;
    return { angle: Math.atan2(dy, dx), dist: Math.max(24, Math.hypot(dx, dy)), radius: (0.01 + rnd() * 0.022) * far, life: 0.2 + rnd() * 0.22 };
  });

  /** Ondulación de la orilla en cada ángulo (proporción del radio); se apaga al final para cubrirlo todo. */
  const wobble = (angle: number, t: number) => {
    const calm = 1 - smooth((t - 0.55) / 0.45);
    let w = 0;
    for (const wave of waves) w += wave.amp * Math.sin(wave.k * angle + wave.phase + wave.speed * t);
    for (const f of fingers) {
      let d = Math.abs(angle - f.angle) % TAU;
      if (d > Math.PI) d = TAU - d;
      // Lenguas de líquido que se adelantan, crecen y luego las alcanza el resto de la orilla.
      const life = Math.exp(-(((t - f.peak) / 0.22) ** 2));
      w += f.amp * life * Math.exp(-((d / f.width) ** 2));
    }
    return w * calm;
  };

  const radiusAt = (t: number) => spread(t) * cover;

  const circle = (cx: number, cy: number, r: number, clockwise: boolean): Point[] =>
    Array.from({ length: DROP_POINTS }, (_, i) => {
      const a = ((clockwise ? -i : i) / DROP_POINTS) * TAU;
      return { x: cx + Math.cos(a) * r, y: cy + Math.sin(a) * r };
    });

  const shape = (t: number) => {
    const R = radiusAt(t);
    const rim: Point[] = [];
    let rmin = Infinity;
    for (let i = 0; i < RIM_POINTS; i++) {
      const a = (i / RIM_POINTS) * TAU;
      const r = Math.max(0, R * (1 + wobble(a, t)));
      rmin = Math.min(rmin, r);
      rim.push({ x: origin.x + Math.cos(a) * r, y: origin.y + Math.sin(a) * r });
    }

    // Salpicaduras: salen de la orilla en `start`, vuelan hacia afuera frenándose y la orilla las alcanza después.
    const drops = splashes.map((s) => {
      const age = (t - s.start) / 0.2;
      if (age <= 0) return circle(origin.x, origin.y, 0, false);
      const from = radiusAt(s.start) * (1 + wobble(s.angle, s.start));
      const fly = 1 - (1 - clamp01(age)) ** 3;
      const d = from + fly * s.reach * cover;
      const r = s.radius * smooth(age * 2.5) * (0.75 + 0.25 * (1 - fly));
      return circle(origin.x + Math.cos(s.angle) * d, origin.y + Math.sin(s.angle) * d, r, false);
    });

    // Gotas del color anterior: aparecen cuando la orilla ya las pasó (siempre dentro de la mancha) y se secan.
    const holes = leftovers.map((g) => {
      const cx = origin.x + Math.cos(g.angle) * g.dist;
      const cy = origin.y + Math.sin(g.angle) * g.dist;
      // Radio máximo que cabe dentro de la mancha (con margen): la gota nunca toca la orilla.
      const room = rmin * 0.94 - g.dist;
      if (room <= 0) return circle(cx, cy, 0, true);
      const passed = spread(t) - g.dist / cover; // cuánto hace que la orilla pasó por ahí
      // Al terminar no queda ninguna (la página nueva aparece entera).
      const fade = Math.min(1 - smooth(passed / g.life), 1 - smooth((t - 0.78) / 0.2));
      return circle(cx, cy, Math.max(0, Math.min(g.radius * fade, room)), true);
    });

    return { rim, splashes: drops, leftovers: holes };
  };

  const ring = (pts: Point[]) => {
    let out = '';
    pts.forEach((p, i) => {
      out += `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)} ${p.y.toFixed(1)} `;
    });
    return `${out}Z`;
  };

  return {
    cover,
    shape,
    path(t) {
      const s = shape(t);
      return [ring(s.rim), ...s.splashes.map(ring), ...s.leftovers.map(ring)].join(' ');
    },
  };
}

/** Los cuadros de la animación (n ≥ 2): del instante 0 al 1, repartidos por igual. */
export function liquidFrames(opts: LiquidOptions, n = 36): string[] {
  const liquid = createLiquid(opts);
  return Array.from({ length: n }, (_, i) => liquid.path(i / (n - 1)));
}
