import type { Page } from '@playwright/test';
import { expect, test } from './fixtures';

/**
 * Tema negro o blanco. Al cambiar, el color nuevo se esparce desde el botón como un líquido (View Transitions +
 * clip-path animado; ver lib/themeTransition y lib/liquid). La preferencia se guarda en el navegador.
 */
const bg = (page: Page) => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--rc-bg').trim());
const themeColor = (page: Page) => page.locator('meta[name="theme-color"]').getAttribute('content');

/** La animación del recorte de la página nueva (la del líquido), si está corriendo: su primer cuadro. */
const liquidStart = (page: Page) => page.evaluate(() => {
  const anim = document.getAnimations().find((a) => (a.effect as KeyframeEffect | null)?.pseudoElement === '::view-transition-new(root)');
  if (!anim) return null;
  const first = (anim.effect as KeyframeEffect).getKeyframes()[0] as Keyframe & { clipPath?: string };
  return first.clipPath ?? null;
});

test.describe('Black or white theme', () => {
  test('the sun button spreads the white like a liquid from the button, it is remembered, and the moon brings the black back', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/');
    await page.waitForLoadState('networkidle');
    expect(await bg(page)).toBe('#030407');
    expect(await themeColor(page)).toBe('#05070d');

    const sun = page.getByRole('button', { name: 'Cambiar al tema blanco' });
    const box = (await sun.boundingBox())!;
    await sun.click();
    // Mientras corre: la transición está activa y la página nueva se recorta con la figura líquida, que nace en el botón.
    await expect(page.locator('html')).toHaveClass(/rc-theme-vt/);
    const start = await liquidStart(page);
    expect(start).toMatch(/^path\(/);
    const [x, y] = /M\s*([\d.]+)[\s,]+([\d.]+)/.exec(start!)!.slice(1).map(Number) as [number, number];
    expect(Math.abs(x - (box.x + box.width / 2))).toBeLessThan(1.5);
    expect(Math.abs(y - (box.y + box.height / 2))).toBeLessThan(1.5);
    // Varias figuras: la mancha, las salpicaduras y las gotas que quedan atrás.
    expect(start!.match(/M/g)!.length).toBeGreaterThan(10);

    // Al terminar: tema blanco aplicado, sin capas de la transición.
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await expect(page.locator('html')).not.toHaveClass(/rc-theme-vt/, { timeout: 5_000 });
    expect(await bg(page)).toBe('#f4f5f7');
    expect(await themeColor(page)).toBe('#f4f5f7');
    await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(244, 245, 247)');
    await expect(page.locator('body')).toHaveCSS('color', 'rgb(11, 14, 20)');

    // Se recuerda: el tema está puesto antes de que arranque la app (sin destello del negro).
    await page.reload({ waitUntil: 'domcontentloaded' });
    expect(await page.evaluate(() => document.documentElement.dataset.theme)).toBe('light');
    const moon = page.getByRole('button', { name: 'Cambiar al tema negro' });
    await moon.click();
    await expect(page.locator('html')).not.toHaveAttribute('data-theme', 'light');
    await expect(page.locator('html')).not.toHaveClass(/rc-theme-vt/, { timeout: 5_000 });
    expect(await bg(page)).toBe('#030407');
    await page.reload();
    await expect(page.getByRole('button', { name: 'Cambiar al tema blanco' })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('Settings → Theme chooses black or white; with reduced motion it switches at once, without the liquid', async ({ page }) => {
    await page.goto('/settings');
    await page.getByRole('group', { name: 'Movimiento' }).getByRole('button', { name: 'Reducido' }).click();
    const themes = page.getByRole('group', { name: 'Tema' });
    await expect(themes.getByRole('button', { name: 'Negro' })).toHaveAttribute('aria-pressed', 'true');
    await themes.getByRole('button', { name: 'Blanco' }).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    expect(await page.evaluate(() => document.getAnimations().filter((a) => (a.effect as KeyframeEffect | null)?.pseudoElement?.startsWith('::view-transition')).length)).toBe(0);
    await expect(page.locator('html')).not.toHaveClass(/rc-theme-vt/);
    await expect(themes.getByRole('button', { name: 'Blanco' })).toHaveAttribute('aria-pressed', 'true');
    await themes.getByRole('button', { name: 'Negro' }).click();
    await expect(page.locator('html')).not.toHaveAttribute('data-theme', 'light');
  });

  test('in white the spreadsheet is a white page and tables keep their exact Excel colors', async ({ page }) => {
    await page.addInitScript(() => window.localStorage.setItem('rc.theme', 'light'));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const nameBox = page.getByLabel('Celda o rango', { exact: true });
    const goTo = async (ref: string) => {
      await nameBox.fill(ref);
      await nameBox.press('Enter');
      await expect(page.getByRole('grid')).toBeFocused();
    };
    for (const [j, values] of [['Producto', 'Lapiz', 'Cuaderno', 'Goma'], ['Cantidad', '3', '5', '2']].entries()) {
      await goTo(`${'AB'[j]}1`);
      for (const v of values) {
        await page.keyboard.type(v);
        await page.keyboard.press('Enter');
      }
    }
    const cell = (r: number, c: number) => page.locator(`[role="gridcell"][aria-rowindex="${r}"][aria-colindex="${c}"]`);
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--rc-sheet-bg').trim())).toMatch(/^#fff(fff)?$/i);
    await expect(cell(2, 1)).toHaveCSS('color', 'rgb(11, 14, 20)'); // texto automático oscuro sobre la hoja blanca

    await goTo('A2');
    await page.getByRole('navigation', { name: 'Menús' }).getByRole('button', { name: 'Insertar', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Tabla', exact: true }).click();
    await page.getByRole('dialog', { name: 'Crear tabla' }).getByRole('button', { name: 'Aceptar' }).click();
    // Estilo de tabla medio 2, como en Excel: encabezado #4472C4 con letra blanca, bandas #DAE3F3 y texto negro.
    await expect(cell(1, 1)).toHaveCSS('background-color', 'rgb(68, 114, 196)');
    await expect(cell(1, 1)).toHaveCSS('color', 'rgb(255, 255, 255)');
    await expect(cell(2, 1)).toHaveCSS('background-color', 'rgb(218, 227, 243)');
    await expect(cell(3, 1)).toHaveCSS('color', 'rgb(0, 0, 0)');
  });
});
