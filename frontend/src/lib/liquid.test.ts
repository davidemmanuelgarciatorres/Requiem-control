import { describe, expect, it } from 'vitest';
import { createLiquid, DROP_POINTS, farthestCorner, LEFTOVERS, liquidFrames, RIM_POINTS, seededRandom, SPLASHES, spread, type Point } from './liquid';

const VIEW = { origin: { x: 1180, y: 40 }, width: 1280, height: 800 };
const PHONE = { origin: { x: 300, y: 36 }, width: 412, height: 915 };

/** ¿El punto está dentro del polígono? (regla par-impar; la mancha no se cruza a sí misma). */
function inside(p: Point, poly: Point[]): boolean {
  let inn = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i]!;
    const b = poly[j]!;
    if (a.y > p.y !== b.y > p.y && p.x < ((b.x - a.x) * (p.y - a.y)) / (b.y - a.y) + a.x) inn = !inn;
  }
  return inn;
}

const center = (pts: Point[]) => ({ x: pts.reduce((s, p) => s + p.x, 0) / pts.length, y: pts.reduce((s, p) => s + p.y, 0) / pts.length });
const radius = (pts: Point[]) => {
  const c = center(pts);
  return Math.max(...pts.map((p) => Math.hypot(p.x - c.x, p.y - c.y)));
};
/** Área con signo (fórmula del cordón): el signo dice el sentido de giro. */
const area = (pts: Point[]) => pts.reduce((s, p, i) => {
  const q = pts[(i + 1) % pts.length]!;
  return s + p.x * q.y - q.x * p.y;
}, 0) / 2;

describe('liquid theme transition geometry', () => {
  it('is deterministic for a seed and changes with the seed', () => {
    const a = seededRandom(7);
    const b = seededRandom(7);
    expect([a(), a(), a()]).toEqual([b(), b(), b()]);
    expect(createLiquid({ ...VIEW, seed: 3 }).path(0.4)).toBe(createLiquid({ ...VIEW, seed: 3 }).path(0.4));
    expect(createLiquid({ ...VIEW, seed: 3 }).path(0.4)).not.toBe(createLiquid({ ...VIEW, seed: 4 }).path(0.4));
  });

  it('spreads fast at first and slows down until it covers everything', () => {
    expect(spread(0)).toBe(0);
    expect(spread(1)).toBe(1);
    expect(spread(0.25)).toBeGreaterThan(0.38);
    for (let t = 0; t < 1; t += 0.05) expect(spread(t + 0.05)).toBeGreaterThan(spread(t));
  });

  it('every frame has the same commands, so the browser can interpolate between them', () => {
    const frames = liquidFrames({ ...VIEW, seed: 11 }, 36);
    expect(frames).toHaveLength(36);
    const shapes = 1 + SPLASHES + LEFTOVERS;
    const skeleton = (f: string) => f.replace(/-?\d+(\.\d+)?/g, '#');
    for (const f of frames) {
      expect(f.match(/M/g)).toHaveLength(shapes);
      expect(f.match(/Z/g)).toHaveLength(shapes);
      expect(f.match(/L/g)).toHaveLength(RIM_POINTS - 1 + (SPLASHES + LEFTOVERS) * (DROP_POINTS - 1));
      expect(skeleton(f)).toBe(skeleton(frames[0]!));
      expect(f).not.toMatch(/NaN|Infinity/);
    }
  });

  it('starts as a point on the button and ends covering the whole screen with no drops of the old color left', () => {
    for (const opts of [VIEW, PHONE]) {
      const liquid = createLiquid({ ...opts, seed: 5 });
      const start = liquid.shape(0);
      expect(radius(start.rim)).toBe(0);
      expect(start.rim[0]).toEqual(opts.origin);
      for (const d of [...start.splashes, ...start.leftovers]) expect(radius(d)).toBeCloseTo(0, 6);

      const end = liquid.shape(1);
      const corners = [{ x: 0, y: 0 }, { x: opts.width, y: 0 }, { x: 0, y: opts.height }, { x: opts.width, y: opts.height }];
      for (const c of corners) expect(inside(c, end.rim)).toBe(true);
      for (const g of end.leftovers) expect(radius(g)).toBeCloseTo(0, 6);
      expect(liquid.cover).toBeGreaterThan(farthestCorner(opts));
    }
  });

  it('throws splashes ahead of the edge that it later swallows', () => {
    const liquid = createLiquid({ ...VIEW, seed: 9 });
    let ahead = 0;
    for (let t = 0.05; t <= 0.95; t += 0.05) {
      const s = liquid.shape(t);
      ahead += s.splashes.filter((d) => radius(d) > 1 && !inside(center(d), s.rim)).length;
    }
    expect(ahead).toBeGreaterThan(3);
    const end = liquid.shape(1);
    // Al final las salpicaduras que caen dentro de la pantalla ya quedaron bajo la mancha.
    for (const d of end.splashes) {
      const c = center(d);
      if (c.x >= 0 && c.y >= 0 && c.x <= VIEW.width && c.y <= VIEW.height) expect(inside(c, end.rim)).toBe(true);
    }
  });

  it('leaves drops of the old color behind, always inside the new color, and they dry up', () => {
    for (const seed of [1, 2, 3, 4, 5, 6]) {
      const liquid = createLiquid({ ...PHONE, seed });
      let seen = 0;
      for (let t = 0; t <= 1.0001; t += 0.02) {
        const s = liquid.shape(t);
        for (const g of s.leftovers) {
          if (radius(g) < 1e-6) continue; // sin tamaño: no se dibuja
          seen++;
          // Un agujero fuera de la mancha se pintaría (regla «nonzero»): nunca sale de ella.
          for (const p of g) expect(inside(p, s.rim)).toBe(true);
        }
      }
      expect(seen).toBeGreaterThan(0);
    }
    // La mancha y las salpicaduras giran en un sentido y las gotas del color anterior en el otro (son agujeros).
    const mid = createLiquid({ ...VIEW, seed: 2 }).shape(0.6);
    const hole = mid.leftovers.find((g) => radius(g) > 1)!;
    const splash = mid.splashes.find((d) => radius(d) > 1)!;
    expect(Math.sign(area(mid.rim))).toBe(Math.sign(area(splash)));
    expect(Math.sign(area(hole))).toBe(-Math.sign(area(mid.rim)));
  });
});
