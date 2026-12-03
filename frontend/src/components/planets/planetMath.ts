import { AMBIENT_CYCLE_MS } from '../../config/ambient';

const TAU = Math.PI * 2;

/**
 * Ángulo de rotación (radianes, 0–2π) en el instante `ms` (reloj de pared).
 * Periódico con periodo exacto AMBIENT_CYCLE_MS: rotationAt(t) === rotationAt(t + 120 000).
 * Usar el reloj de pared hace que el globo esté en la misma posición en todas las pestañas.
 */
export function rotationAt(ms: number, periodMs = AMBIENT_CYCLE_MS): number {
  const phase = (((ms % periodMs) + periodMs) % periodMs) / periodMs;
  return phase * TAU;
}

/** Longitud (grados, −180…180) que queda en el centro de la vista con una rotación dada. */
export function centerLongitude(rotation: number): number {
  const deg = (-rotation * 180) / Math.PI;
  return ((((deg + 180) % 360) + 360) % 360) - 180;
}

/**
 * Factor de noche (0 = pleno día, 1 = noche cerrada) según el coseno del ángulo
 * con el sol. Debe coincidir con `nightFactor` del shader.
 */
export function nightFactor(cosSun: number): number {
  return smoothstep(0.08, -0.22, cosSun);
}

export function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

// ---- geometría de la vista (la misma que usan los shaders)

export type Vec3 = [number, number, number];

/** Rotaciones como las de GLSL (`rotX`, `rotZ` de glsl.ts), aplicadas a un vector. */
function rotX(a: number, [x, y, z]: Vec3): Vec3 {
  const c = Math.cos(a), s = Math.sin(a);
  return [x, c * y - s * z, s * y + c * z];
}
function rotZ(a: number, [x, y, z]: Vec3): Vec3 {
  const c = Math.cos(a), s = Math.sin(a);
  return [c * x - s * y, s * x + c * y, z];
}

/** Vista → planeta (sin el giro diario): `rotZ(tilt) * rotX(pitch)`, como en los shaders. */
export function planetFromView(tilt: number, pitch: number, v: Vec3): Vec3 {
  return rotZ(tilt, rotX(pitch, v));
}

/** Planeta → vista (la inversa: las rotaciones se deshacen en orden contrario). */
export function viewFromPlanet(tilt: number, pitch: number, v: Vec3): Vec3 {
  return rotX(-pitch, rotZ(-tilt, v));
}

/** Ángulo (radianes) con el que se ven abiertos los anillos: 0 = de canto. */
export function ringOpening(tilt: number, pitch: number): number {
  return Math.asin(Math.abs(planetFromView(tilt, pitch, [0, 0, 1])[1]));
}

/** Medio ancho y media altura en pantalla (en radios del planeta) de un anillo de radio `rho`. */
export function ringExtent(tilt: number, pitch: number, rho: number): { x: number; y: number } {
  let x = 0, y = 0;
  for (let i = 0; i < 720; i++) {
    const phi = (i / 720) * Math.PI * 2;
    const v = viewFromPlanet(tilt, pitch, [rho * Math.cos(phi), 0, rho * Math.sin(phi)]);
    x = Math.max(x, Math.abs(v[0]));
    y = Math.max(y, Math.abs(v[1]));
  }
  return { x, y };
}
