import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { E2E_PASSWORD } from './global-setup.js';

const PAGES = ['/', '/reportar', '/seguimiento', '/directorio', '/mapa', '/verificador', '/documentos', '/transparencia', '/metodologia', '/equipo'];

async function noHorizontalOverflow(page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
}

test('inicio: emergencias visibles, mapa con 32 estados, fuentes y aviso de datos ficticios', async ({ page }) => {
  await page.goto('/#/');
  await expect(page.getByRole('link', { name: /Llamar al 911/ }).first()).toBeVisible();
  await expect(page.getByText(/FICTICIOS/).first()).toBeVisible();
  await expect(page.locator('path.mv-state')).toHaveCount(32, { timeout: 15_000 });
  await expect(page.getByText('Homicidios dolosos').first()).toBeVisible();
  await expect(page.locator('.source-note').first()).toContainText('Fuente');
  await noHorizontalOverflow(page);
});

for (const path of PAGES) {
  test(`accesibilidad sin fallas graves: ${path}`, async ({ page }) => {
    await page.goto(`/#${path}`);
    await page.waitForLoadState('networkidle');
    await expect(page.locator('main h1').first()).toBeVisible();
    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).exclude('.leaflet-container').analyze();
    const serious = results.violations.filter((v) => ['serious', 'critical'].includes(v.impact));
    expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(', ')}`)).toEqual([]);
    await noHorizontalOverflow(page);
  });
}

test('reporte anónimo de principio a fin y consulta por código', async ({ page }) => {
  await page.goto('/#/reportar');
  await page.getByLabel('Estado *').selectOption('14');
  await page.getByLabel(/Fecha/).fill('2026-11-01');
  await page.getByLabel('Tipo de incidente *').selectOption('amenaza');
  await page.getByLabel(/¿Qué ocurrió/).fill('Prueba e2e con datos ficticios: un vehículo desconocido ronda la escuela a la salida.');
  await page.getByText(/^Crítica/).click();
  await expect(page.getByTestId('urgent-notice')).toBeVisible();
  await page.getByLabel(/Entiendo que este registro/).check();
  await page.getByRole('button', { name: /Enviar registro anónimo/ }).click();
  const code = (await page.getByTestId('followup-code').textContent()).trim();
  expect(code).toMatch(/^[A-Z0-9]{4}(-[A-Z0-9]{4}){3}$/);
  await expect(page.getByText(/NO es una denuncia formal/)).toBeVisible();
  await expect(page.getByRole('alert').filter({ hasText: '911' }).first()).toBeVisible();

  await page.goto('/#/seguimiento');
  await page.getByLabel('Código de seguimiento').fill(code);
  await page.getByRole('button', { name: 'Consultar' }).click();
  await expect(page.getByRole('heading', { name: /Estado: Información inicial/ })).toBeVisible();
  // El código nunca aparece en la URL.
  expect(page.url()).not.toContain(code);
});

test('moderación: el equipo ve el reporte y lo canaliza', async ({ page }) => {
  await page.goto('/#/equipo');
  await page.getByLabel('Usuario').fill('moderacion-e2e');
  await page.getByLabel('Contraseña').fill(E2E_PASSWORD);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page.getByRole('heading', { name: 'Panel del equipo' })).toBeVisible();
  await page.locator('.list button').first().click();
  await expect(page.getByText(/Prueba e2e con datos ficticios/)).toBeVisible();
  await page.getByLabel('Nuevo estado').selectOption('pendiente_verificacion');
  await page.getByLabel('Nota visible para quien reportó').fill('Estamos revisando la información.');
  await page.getByRole('button', { name: 'Guardar' }).click();
  await expect(page.getByText('Nota pública: Estamos revisando la información.')).toBeVisible();
});

test('mapa: filtros y explicación de un estado', async ({ page }) => {
  await page.goto('/#/mapa');
  await expect(page.locator('path.mv-state')).toHaveCount(32, { timeout: 15_000 });
  await page.getByLabel('Estado', { exact: true }).selectOption('09');
  await expect(page.getByRole('heading', { name: 'Ciudad de México' })).toBeVisible();
  await expect(page.getByText(/veces la tasa nacional/).first()).toBeVisible();
  await page.getByLabel('Extorsiones').check();
  await expect(page.getByText(/índice combinado/).first()).toBeVisible();
  await expect(page.getByText('Ningún territorio es completamente seguro.')).toBeVisible();
});

test('navegación móvil con el menú', async ({ page, isMobile }) => {
  test.skip(!isMobile, 'Solo en teléfono');
  await page.goto('/#/');
  await page.getByRole('button', { name: 'Menú' }).click();
  await page.getByRole('navigation', { name: 'Principal' }).getByRole('link', { name: 'Directorio' }).click();
  await expect(page.getByRole('heading', { name: /Directorio de protección/ })).toBeVisible();
  const box = await page.getByRole('link', { name: /Llamar al 911/ }).first().boundingBox();
  expect(box.height).toBeGreaterThanOrEqual(20);
});

test('verificador y documentos: fuentes con página y comparación', async ({ page }) => {
  await page.goto('/#/verificador');
  await page.getByRole('link', { name: 'Ver análisis y fuentes' }).first().click();
  await expect(page.getByText(/p\. 1, párrafo 3/)).toBeVisible();
  await page.goto('/#/documentos');
  await page.getByLabel('Documento A', { exact: true }).selectOption({ index: 1 });
  await page.getByLabel('Documento B', { exact: true }).selectOption({ index: 2 });
  await page.getByRole('button', { name: 'Comparar' }).click();
  await expect(page.getByText(/Posibles inconsistencias \(1\)/)).toBeVisible();
});
