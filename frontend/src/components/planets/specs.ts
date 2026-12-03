import { PLANET_VIEW, planetRadius, type Planet } from '../../config/ambient';
import { assetUrl } from '../../lib/env';
import { EARTH_FRAGMENT } from './earthShader';
import { MARS_FRAGMENT, MARS_SURFACE } from './marsShader';
import { SATURN_FRAGMENT, SATURN_SURFACE } from './saturnShader';

/** Cómo se dibuja cada planeta del fondo con el mismo motor (PlanetGlobe). */
export type PlanetSpec = {
  /** Fragment shader de cada fotograma (uniformes comunes: uResolution, uRadius, uRotation, uTilt, uPitch, uSun). */
  fragment: string;
  /** Imágenes que se cargan como texturas, con el nombre de su sampler (la Tierra: fotografías de la NASA). */
  images: readonly { sampler: string; url: string }[];
  /** Superficie que se genera una sola vez en la GPU (mapa equirectangular) para el sampler `uSurface`. */
  bake?: { fragment: string; width: number; height: number };
  /** Radio del planeta en píxeles para un lienzo de `w` × `h`. */
  radius: (w: number, h: number) => number;
  tilt: number;
  pitch: number;
};

export const PLANET_SPECS: Record<Planet, PlanetSpec> = {
  earth: {
    fragment: EARTH_FRAGMENT,
    images: [
      { sampler: 'uDay', url: assetUrl('earth/earth-day.webp') },
      { sampler: 'uNight', url: assetUrl('earth/earth-night.webp') },
      { sampler: 'uMasks', url: assetUrl('earth/earth-masks.webp') },
    ],
    radius: (w, h) => planetRadius('earth', w, h),
    ...PLANET_VIEW.earth,
  },
  saturn: {
    fragment: SATURN_FRAGMENT,
    images: [],
    bake: { fragment: SATURN_SURFACE, width: 1024, height: 512 },
    // Lienzo apaisado: los anillos (2.27 radios) caben a lo ancho y su elipse inclinada, a lo alto.
    radius: (w, h) => planetRadius('saturn', w, h),
    ...PLANET_VIEW.saturn,
  },
  mars: {
    fragment: MARS_FRAGMENT,
    images: [],
    bake: { fragment: MARS_SURFACE, width: 2048, height: 1024 },
    radius: (w, h) => planetRadius('mars', w, h),
    ...PLANET_VIEW.mars,
  },
};
