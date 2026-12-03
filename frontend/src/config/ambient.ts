/**
 * Fondo ambiental: un planeta girando al centro (la Tierra, Saturno o Marte; lo elige cada persona en
 * Configuración).
 *
 * Una rotación completa dura EXACTAMENTE `AMBIENT_CYCLE_SECONDS` (120 s) en los tres: el planeta vuelve a su
 * estado original al terminar cada ciclo. El sol está fijo (arriba a la derecha); en la Tierra cada continente
 * pasa por el día —sin luces— y por la noche —con las luces de sus ciudades encendidas—.
 *
 * Esta constante es la única fuente de verdad para la duración.
 */
export const AMBIENT_CYCLE_SECONDS = 120;
export const AMBIENT_CYCLE_MS = AMBIENT_CYCLE_SECONDS * 1000;

/** Planetas disponibles para el fondo. La Tierra es la predeterminada. */
export const PLANETS = ['earth', 'saturn', 'mars'] as const;
export type Planet = (typeof PLANETS)[number];
export const DEFAULT_PLANET: Planet = 'earth';

export function isPlanet(value: unknown): value is Planet {
  return typeof value === 'string' && (PLANETS as readonly string[]).includes(value);
}

const deg = (d: number) => (d * Math.PI) / 180;

/** Inclinación del eje terrestre (23.44°) y del polo hacia el observador. */
export const EARTH_AXIAL_TILT_RAD = deg(23.44);
export const EARTH_VIEW_PITCH_RAD = deg(18);

/** Saturno: inclinación real del eje (26.73°) y achatamiento real (0.098: el radio polar es 9.8 % menor). */
export const SATURN_AXIAL_TILT_RAD = deg(26.73);
export const SATURN_FLATTENING = 0.098;
/**
 * Saturno se ve desde el sur con el eje inclinado hacia la izquierda: los anillos se ven abiertos (≈ 22°) y del
 * lado que ilumina el sol, y su parte más brillante cruza las esquinas superior derecha e inferior izquierda, lejos
 * de los títulos de página (arriba a la izquierda).
 */
export const SATURN_VIEW_PITCH_RAD = deg(25);
export const SATURN_VIEW_ROLL_RAD = -SATURN_AXIAL_TILT_RAD;

/**
 * Anillos de Saturno en radios ecuatoriales del planeta (60 268 km), con sus límites reales: anillo C
 * (1.239–1.527), anillo B (1.527–1.951), división de Cassini (1.951–2.027) y anillo A (2.027–2.269) con la
 * división de Encke (2.214).
 */
export const SATURN_RINGS = {
  cInner: 1.239,
  bInner: 1.527,
  cassiniInner: 1.951,
  cassiniOuter: 2.027,
  encke: 2.214,
  aOuter: 2.269,
} as const;

/** Marte: inclinación real del eje (25.19°). */
export const MARS_AXIAL_TILT_RAD = deg(25.19);
export const MARS_VIEW_PITCH_RAD = deg(18);

/**
 * Radio del planeta como fracción del lienzo (el resto es halo). La Tierra y Marte usan un lienzo cuadrado y la
 * fracción es del lado menor. Saturno usa un lienzo apaisado (16:10, ver ambient.css) y la fracción es del ancho,
 * con un tope por la altura: así sus anillos, inclinados, caben completos (lo comprueba ambient.test.tsx).
 */
export const PLANET_RADIUS_FRACTION: Record<Planet, number> = { earth: 0.44, saturn: 0.19, mars: 0.44 };
export const SATURN_HEIGHT_FRACTION = 0.31;

/** Radio del planeta en píxeles para un lienzo de `w` × `h`. */
export function planetRadius(planet: Planet, w: number, h: number): number {
  if (planet === 'saturn') return Math.min(w * PLANET_RADIUS_FRACTION.saturn, h * SATURN_HEIGHT_FRACTION);
  return Math.min(w, h) * PLANET_RADIUS_FRACTION[planet];
}

/** Orientación de cada planeta en la vista: inclinación del eje y polo hacia el observador. */
export const PLANET_VIEW: Record<Planet, { tilt: number; pitch: number }> = {
  earth: { tilt: EARTH_AXIAL_TILT_RAD, pitch: EARTH_VIEW_PITCH_RAD },
  saturn: { tilt: SATURN_VIEW_ROLL_RAD, pitch: SATURN_VIEW_PITCH_RAD },
  mars: { tilt: MARS_AXIAL_TILT_RAD, pitch: MARS_VIEW_PITCH_RAD },
};

/** Dirección hacia el sol en el espacio de la vista (x → derecha, y → arriba, z → observador). */
export const SUN_DIRECTION: readonly [number, number, number] = normalize([0.9, 0.34, 0.16]);

/** Fotogramas por segundo máximos: la rotación es lenta (3°/s), 30 fps es suficiente. */
export const EARTH_MAX_FPS = 30;

function normalize(v: [number, number, number]): [number, number, number] {
  const l = Math.hypot(...v);
  return [v[0] / l, v[1] / l, v[2] / l];
}
