import { describe, expect, it } from 'vitest';
import { centerLongitude, nightFactor, planetFromView, ringExtent, ringOpening, rotationAt, viewFromPlanet } from '../components/planets/planetMath';
import { PLANET_SPECS } from '../components/planets/specs';
import {
  AMBIENT_CYCLE_MS, AMBIENT_CYCLE_SECONDS, DEFAULT_PLANET, PLANETS, SATURN_FLATTENING, SATURN_RINGS, SUN_DIRECTION, isPlanet,
} from './ambient';

describe('Earth background — 120-second rotation', () => {
  it('one full rotation lasts exactly 120 s', () => {
    expect(AMBIENT_CYCLE_SECONDS).toBe(120);
    expect(AMBIENT_CYCLE_MS).toBe(120_000);
  });

  it('rotation is periodic: the globe returns to its original state after 120 s', () => {
    for (const t of [0, 1234, 59_999, 1_700_000_000_123]) {
      expect(rotationAt(t + AMBIENT_CYCLE_MS)).toBeCloseTo(rotationAt(t), 10);
    }
    expect(rotationAt(0)).toBe(0);
    expect(rotationAt(30_000)).toBeCloseTo(Math.PI / 2, 10); // un cuarto de vuelta en 30 s
    expect(rotationAt(60_000)).toBeCloseTo(Math.PI, 10);
  });

  it('every longitude passes through the centre during one cycle (all continents are shown)', () => {
    const seen = new Set<number>();
    for (let t = 0; t < AMBIENT_CYCLE_MS; t += 500) seen.add(Math.floor((centerLongitude(rotationAt(t)) + 180) / 10) % 36);
    expect(seen.size).toBe(36); // 36 franjas de 10°
  });

  it('city lights only at night: night factor is 0 in daylight and 1 in darkness', () => {
    expect(nightFactor(1)).toBe(0); // sol en el cenit
    expect(nightFactor(0.2)).toBe(0);
    expect(nightFactor(-0.5)).toBe(1);
    expect(nightFactor(-0.05)).toBeGreaterThan(0);
    expect(nightFactor(-0.05)).toBeLessThan(1); // crepúsculo gradual
  });

  it('sun direction is a unit vector', () => {
    expect(Math.hypot(...SUN_DIRECTION)).toBeCloseTo(1, 10);
  });
});

describe('Planet background without WebGL', () => {
  it('falls back to a static background instead of crashing, for every planet', async () => {
    const { render } = await import('@testing-library/react');
    const { PreferencesProvider } = await import('../app/preferences');
    const { AmbientBackground } = await import('../components/layout/AmbientBackground');
    for (const planet of PLANETS) {
      window.localStorage.setItem('rc.planet', planet);
      const { container, unmount } = render(<PreferencesProvider><AmbientBackground /></PreferencesProvider>);
      const globe = container.querySelector('.rc-planet')!;
      await new Promise((r) => setTimeout(r, 0));
      expect(globe.getAttribute('data-planet')).toBe(planet);
      expect(globe.getAttribute('data-status')).toBe('fallback');
      expect(container.querySelector('.rc-planet__fallback')).not.toBeNull();
      expect(container.querySelector('[data-testid="ambient"]')!.getAttribute('data-planet')).toBe(planet);
      unmount();
    }
  });
});

describe('Planet preference', () => {
  it('is the Earth unless this browser chose another planet', async () => {
    const { renderHook, act } = await import('@testing-library/react');
    const { PreferencesProvider, usePreferences } = await import('../app/preferences');
    const wrapper = ({ children }: { children: React.ReactNode }) => <PreferencesProvider>{children}</PreferencesProvider>;
    expect(renderHook(() => usePreferences(), { wrapper }).result.current.planet).toBe(DEFAULT_PLANET);
    window.localStorage.setItem('rc.planet', 'pluto'); // valor desconocido: se ignora
    const { result } = renderHook(() => usePreferences(), { wrapper });
    expect(result.current.planet).toBe('earth');
    act(() => result.current.setPlanet('mars'));
    expect(result.current.planet).toBe('mars');
    expect(window.localStorage.getItem('rc.planet')).toBe('mars');
    expect(renderHook(() => usePreferences(), { wrapper }).result.current.planet).toBe('mars'); // se recuerda
    expect(isPlanet('saturn') && isPlanet('earth') && !isPlanet('pluto') && !isPlanet(null)).toBe(true);
  });
});

describe('Saturn and Mars', () => {
  const saturn = PLANET_SPECS.saturn;

  it('every planet turns once every 120 s and has a shader', () => {
    expect(PLANETS).toEqual(['earth', 'saturn', 'mars']);
    for (const p of PLANETS) expect(PLANET_SPECS[p].fragment).toContain('uniform float uRotation;');
    expect(PLANET_SPECS.earth.images.map((i) => i.sampler)).toEqual(['uDay', 'uNight', 'uMasks']);
    // Saturno y Marte no descargan imágenes: su superficie se genera en la GPU al iniciar.
    expect(saturn.images).toHaveLength(0);
    expect(PLANET_SPECS.mars.images).toHaveLength(0);
    expect(saturn.bake && PLANET_SPECS.mars.bake).toBeTruthy();
  });

  it('Saturn rings use the real boundaries (C, B, Cassini division, A and the Encke gap)', () => {
    expect(SATURN_RINGS.cInner).toBeLessThan(SATURN_RINGS.bInner);
    expect(SATURN_RINGS.bInner).toBeLessThan(SATURN_RINGS.cassiniInner);
    expect(SATURN_RINGS.cassiniOuter - SATURN_RINGS.cassiniInner).toBeCloseTo(0.076, 3); // 4 600 km / 60 268 km
    expect(SATURN_RINGS.encke).toBeGreaterThan(SATURN_RINGS.cassiniOuter);
    expect(SATURN_RINGS.aOuter).toBeCloseTo(136_775 / 60_268, 3);
    for (const v of Object.values(SATURN_RINGS)) expect(saturn.fragment).toContain(v.toFixed(4));
    expect(saturn.fragment).toContain(`const float FLAT = ${SATURN_FLATTENING.toFixed(4)};`);
  });

  it('Saturn shows its rings open and lit, and they fit inside its canvas', () => {
    const opening = (ringOpening(saturn.tilt, saturn.pitch) * 180) / Math.PI;
    expect(opening).toBeGreaterThan(18);
    expect(opening).toBeLessThan(26);
    // El sol y la persona quedan del mismo lado del plano de los anillos: se ve su cara iluminada.
    const viewer = planetFromView(saturn.tilt, saturn.pitch, [0, 0, 1]);
    const sun = planetFromView(saturn.tilt, saturn.pitch, [...SUN_DIRECTION]);
    expect(Math.sign(sun[1])).toBe(Math.sign(viewer[1]));
    // Lienzo apaisado 16:10 (ambient.css) en escritorio y uno más estrecho: el anillo A completo cabe dentro.
    for (const [w, h] of [[1350, 844], [1600, 1000], [1000, 625]] as const) {
      const r = saturn.radius(w, h);
      const ext = ringExtent(saturn.tilt, saturn.pitch, SATURN_RINGS.aOuter);
      expect(ext.x * r).toBeLessThan(w / 2);
      expect(ext.y * r).toBeLessThan(h / 2);
    }
    // planeta → vista → planeta es la identidad.
    const v = viewFromPlanet(saturn.tilt, saturn.pitch, planetFromView(saturn.tilt, saturn.pitch, [0.2, -0.5, 0.8]));
    expect(v[0]).toBeCloseTo(0.2, 10);
    expect(v[1]).toBeCloseTo(-0.5, 10);
    expect(v[2]).toBeCloseTo(0.8, 10);
  });

  it('Earth and Mars keep the square canvas size', () => {
    expect(PLANET_SPECS.earth.radius(800, 800)).toBeCloseTo(352, 6); // 0.44 del lado, como antes
    expect(PLANET_SPECS.mars.radius(800, 820)).toBeCloseTo(352, 6);
  });
});
