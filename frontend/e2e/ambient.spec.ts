import type { Page } from '@playwright/test';
import { PLANET_VIEW, SATURN_RINGS, planetRadius } from '../src/config/ambient';
import { viewFromPlanet } from '../src/components/planets/planetMath';
import { expect, test } from './fixtures';

/**
 * Fondo: un planeta girando (WebGL2): la Tierra, Saturno o Marte, a elección de cada persona. El reloj del
 * navegador se controla con page.clock para fijar la fase de rotación (derivada del reloj de pared).
 */
const T0 = Date.UTC(2026, 10, 26, 0, 0, 0); // múltiplo exacto de 120 s → fase 0

async function frameAt(page: Page, time: number): Promise<string> {
  await page.clock.setFixedTime(time);
  await page.clock.runFor(100); // deja pasar al menos un fotograma
  await page.waitForTimeout(150);
  return page.locator('.rc-planet__canvas').evaluate((c: HTMLCanvasElement) => c.toDataURL('image/png'));
}

async function openGlobe(page: Page, planet?: 'earth' | 'saturn' | 'mars') {
  await page.clock.install({ time: T0 });
  if (planet) await page.addInitScript((p) => window.localStorage.setItem('rc.planet', p), planet);
  await page.goto('/login');
  await page.clock.runFor(200);
  await expect(page.locator('.rc-planet')).toHaveAttribute('data-status', 'ready', { timeout: 15_000 });
}

/** Analiza el disco: brillo medio de la mitad derecha (día) y píxeles de luces de ciudad en la izquierda (noche). */
function analyse(page: Page) {
  return page.locator('.rc-planet__canvas').evaluate((c: HTMLCanvasElement) => {
    const ctx = Object.assign(document.createElement('canvas'), { width: c.width, height: c.height }).getContext('2d')!;
    ctx.drawImage(c, 0, 0);
    const { data, width, height } = ctx.getImageData(0, 0, c.width, c.height);
    const r = Math.min(width, height) * 0.44;
    const cx = width / 2;
    const cy = height / 2;
    let dayLum = 0, dayN = 0, cityLights = 0, nightLum = 0, nightN = 0;
    for (let y = 0; y < height; y += 2) {
      for (let x = 0; x < width; x += 2) {
        const dx = (x - cx) / r, dy = (y - cy) / r;
        if (dx * dx + dy * dy > 0.85) continue; // sin el borde atmosférico
        const i = (y * width + x) * 4;
        const R = data[i]!, G = data[i + 1]!, B = data[i + 2]!;
        const lum = 0.2126 * R + 0.7152 * G + 0.0722 * B;
        if (dx > 0.45) { dayLum += lum; dayN++; }
        if (dx < -0.35) {
          nightLum += lum; nightN++;
          if (R > 110 && R > B + 40 && G > B) cityLights++; // punto cálido brillante
        }
      }
    }
    return { day: dayLum / dayN, night: nightLum / nightN, cityLights };
  });
}

test.describe('Earth background', () => {
  test('renders with WebGL2 and documents its 120 s cycle', async ({ anonPage: page }) => {
    await openGlobe(page);
    await expect(page.getByTestId('ambient')).toHaveAttribute('data-cycle-seconds', '120');
    await expect(page.getByTestId('planet-canvas')).toHaveAttribute('data-cycle-ms', '120000');
  });

  test('rotates and returns to exactly the same frame after 120 s', async ({ anonPage: page }) => {
    await openGlobe(page);
    const start = await frameAt(page, T0);
    const quarter = await frameAt(page, T0 + 30_000);
    const full = await frameAt(page, T0 + 120_000);
    expect(quarter).not.toBe(start);
    expect(full).toBe(start);
  });

  test('day side is lit; night side is dark with city lights', async ({ anonPage: page }) => {
    await openGlobe(page);
    // Fase 0: África al centro (día); América en el lado izquierdo (noche).
    await frameAt(page, T0);
    const m = await analyse(page);
    expect(m.day).toBeGreaterThan(40);
    expect(m.night).toBeLessThan(m.day / 3);
    expect(m.cityLights).toBeGreaterThan(40);
  });

  test('reduced motion (OS): a single still frame, no rotation', async ({ browser }) => {
    const ctx = await browser.newContext({ reducedMotion: 'reduce', locale: 'es-MX' });
    const page = await ctx.newPage();
    await openGlobe(page);
    const a = await frameAt(page, T0 + 5_000);
    const b = await frameAt(page, T0 + 35_000);
    expect(b).toBe(a);
    await ctx.close();
  });

  test('in-app reduced-motion preference also stops the rotation', async ({ page }) => {
    await page.clock.install({ time: T0 });
    await page.goto('/settings');
    await page.clock.runFor(200);
    await page.getByRole('button', { name: /^(Reducido|Reduced)$/ }).click();
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-status', 'ready', { timeout: 15_000 });
    const a = await frameAt(page, T0 + 5_000);
    const b = await frameAt(page, T0 + 35_000);
    expect(b).toBe(a);
  });
});

/** Color de un píxel del lienzo del planeta (coordenadas del lienzo, y hacia abajo). */
function canvasPixels(page: Page, points: [number, number][]) {
  return page.locator('.rc-planet__canvas').evaluate((c: HTMLCanvasElement, pts: [number, number][]) => {
    const ctx = Object.assign(document.createElement('canvas'), { width: c.width, height: c.height }).getContext('2d')!;
    ctx.drawImage(c, 0, 0);
    return { width: c.width, height: c.height, px: pts.map(([x, y]) => [...ctx.getImageData(Math.round(x), Math.round(y), 1, 1).data]) };
  }, points);
}

/** Promedio de color de una esquina de la pantalla (sin contenido encima), con las animaciones detenidas. */
async function cornerColor(page: Page): Promise<[number, number, number]> {
  const png = (await page.screenshot({ clip: { x: 0, y: 0, width: 60, height: 60 }, animations: 'disabled' })).toString('base64');
  return page.evaluate(async (b64) => {
    const img = new Image();
    img.src = `data:image/png;base64,${b64}`;
    await img.decode();
    const ctx = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height }).getContext('2d')!;
    ctx.drawImage(img, 0, 0);
    const d = ctx.getImageData(0, 0, img.width, img.height).data;
    const sum = [0, 0, 0];
    for (let i = 0; i < d.length; i += 4) for (let k = 0; k < 3; k++) sum[k]! += d[i + k]!;
    const n = d.length / 4;
    return [sum[0]! / n, sum[1]! / n, sum[2]! / n] as [number, number, number];
  }, png);
}

test.describe('Choosing the planet', () => {
  test('Settings switches between Earth, Saturn and Mars and the choice is remembered', async ({ page }) => {
    await page.goto('/settings');
    const group = page.getByRole('group', { name: 'Fondo' });
    await expect(group.getByRole('button', { name: 'Tierra' })).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('ambient')).toHaveAttribute('data-planet', 'earth');
    await group.getByRole('button', { name: 'Saturno' }).click();
    await expect(group.getByRole('button', { name: 'Saturno' })).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-planet', 'saturn');
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-status', 'ready', { timeout: 15_000 });
    await page.reload();
    await expect(page.getByTestId('ambient')).toHaveAttribute('data-planet', 'saturn');
    await expect(page.getByRole('group', { name: 'Fondo' }).getByRole('button', { name: 'Saturno' })).toHaveAttribute('aria-pressed', 'true');
    await page.getByRole('group', { name: 'Fondo' }).getByRole('button', { name: 'Marte' }).click();
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-planet', 'mars');
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-status', 'ready', { timeout: 15_000 });
    await page.getByRole('group', { name: 'Fondo' }).getByRole('button', { name: 'Tierra' }).click();
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-planet', 'earth');
    expect(await page.evaluate(() => window.localStorage.getItem('rc.planet'))).toBe('earth');
  });

  test('Saturn turns in 120 s and its rings show the Cassini division', async ({ anonPage: page }) => {
    await openGlobe(page, 'saturn');
    const start = await frameAt(page, T0);
    const later = await frameAt(page, T0 + 30_000);
    const full = await frameAt(page, T0 + 120_000);
    expect(later).not.toBe(start); // las tormentas y la turbulencia de las bandas se desplazan
    expect(full).toBe(start);
    // Puntos sobre el eje mayor de los anillos (fuera del disco del planeta): anillo B y división de Cassini.
    const spec = PLANET_VIEW.saturn;
    const size = await canvasPixels(page, []);
    const r = planetRadius('saturn', size.width, size.height);
    let best = { phi: 0, d: 0 };
    for (let i = 0; i < 360; i++) {
      const phi = (i / 360) * Math.PI * 2;
      const v = viewFromPlanet(spec.tilt, spec.pitch, [Math.cos(phi), 0, Math.sin(phi)]);
      if (Math.hypot(v[0], v[1]) > best.d && v[2] > 0) best = { phi, d: Math.hypot(v[0], v[1]) }; // lado cercano
    }
    const at = (rho: number): [number, number] => {
      const v = viewFromPlanet(spec.tilt, spec.pitch, [rho * Math.cos(best.phi), 0, rho * Math.sin(best.phi)]);
      return [size.width / 2 + v[0] * r, size.height / 2 - v[1] * r];
    };
    const { px } = await canvasPixels(page, [at(1.8), at((SATURN_RINGS.cassiniInner + SATURN_RINGS.cassiniOuter) / 2), at(2.15), at(2.6)]);
    const [ringB, cassini, ringA, outside] = px as [number[], number[], number[], number[]];
    // getImageData devuelve colores sin premultiplicar: la luz que se ve es color × opacidad.
    const lum = (p: number[]) => (0.2126 * p[0]! + 0.7152 * p[1]! + 0.0722 * p[2]!) * (p[3]! / 255);
    expect(ringB[3]).toBeGreaterThan(200); // el anillo B casi opaco
    expect(lum(ringB)).toBeGreaterThan(90);
    expect(ringA[3]).toBeGreaterThan(90);
    expect(lum(cassini)).toBeLessThan(lum(ringB) / 2); // la división se ve oscura
    expect(outside[3]).toBeLessThan(ringA[3]!); // más allá del anillo A solo queda el halo
  });

  test('Mars is rust-colored on its lit side and turns in 120 s', async ({ anonPage: page }) => {
    await openGlobe(page, 'mars');
    const a = await frameAt(page, T0);
    expect(await frameAt(page, T0 + 40_000)).not.toBe(a);
    expect(await frameAt(page, T0 + 120_000)).toBe(a);
    const rgb = await page.locator('.rc-planet__canvas').evaluate((c: HTMLCanvasElement) => {
      const ctx = Object.assign(document.createElement('canvas'), { width: c.width, height: c.height }).getContext('2d')!;
      ctx.drawImage(c, 0, 0);
      const { data, width, height } = ctx.getImageData(0, 0, c.width, c.height);
      const r = Math.min(width, height) * 0.44;
      const sum = [0, 0, 0];
      let n = 0;
      for (let y = 0; y < height; y += 3) {
        for (let x = 0; x < width; x += 3) {
          const dx = (x - width / 2) / r, dy = (y - height / 2) / r;
          if (dx * dx + dy * dy > 0.8 || dx < 0.45) continue; // lado iluminado, sin el borde
          const i = (y * width + x) * 4;
          for (let k = 0; k < 3; k++) sum[k]! += data[i + k]!;
          n++;
        }
      }
      return sum.map((v) => v / n);
    });
    const [R, G, B] = rgb as [number, number, number];
    expect(R).toBeGreaterThan(90);
    expect(R).toBeGreaterThan(G * 1.35); // rojo óxido…
    expect(G).toBeGreaterThan(B); // …anaranjado, no rosa ni morado
  });

  test('Saturn and Mars tint the whole screen faintly; the Earth does not', async ({ anonPage: page }) => {
    await openGlobe(page); // la Tierra (predeterminada); luego se cambia la preferencia y se recarga
    const earth = await cornerColor(page);
    await page.evaluate(() => window.localStorage.setItem('rc.planet', 'saturn'));
    await page.reload();
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-planet', 'saturn');
    const saturn = await cornerColor(page);
    await page.evaluate(() => window.localStorage.setItem('rc.planet', 'mars'));
    await page.reload();
    await expect(page.locator('.rc-planet')).toHaveAttribute('data-planet', 'mars');
    const mars = await cornerColor(page);
    const delta = (c: number[]) => c.map((v, i) => v - earth[i]!);
    const [sr, sg, sb] = delta(saturn) as [number, number, number];
    const [mr, mg, mb] = delta(mars) as [number, number, number];
    // Visible en la esquina más lejana…
    expect(sb).toBeGreaterThan(5);
    expect(sr).toBeGreaterThan(3);
    expect(mr).toBeGreaterThan(5);
    // …púrpura en Saturno y rojo anaranjado en Marte…
    expect(sb).toBeGreaterThan(sg);
    expect(sr).toBeGreaterThan(sg);
    expect(mr).toBeGreaterThan(mg);
    expect(mg).toBeGreaterThan(mb - 1);
    // …y tenue: no aclara el fondo lo suficiente para restar contraste al contenido.
    for (const v of [sr, sg, sb, mr, mg, mb]) expect(v).toBeLessThan(30);
  });

  test('with reduced motion the glow stays still', async ({ browser }) => {
    const ctx = await browser.newContext({ reducedMotion: 'reduce', locale: 'es-MX' });
    const page = await ctx.newPage();
    await openGlobe(page, 'saturn');
    const anim = await page.getByTestId('ambient-glow').evaluate((el) => getComputedStyle(el, '::before').animationName);
    expect(anim).toBe('none');
    const a = await frameAt(page, T0 + 5_000);
    expect(await frameAt(page, T0 + 35_000)).toBe(a);
    await ctx.close();
  });
});
