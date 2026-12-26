import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, test } from './fixtures';

/** IA en la hoja y Ortografía, con la API y la base de datos reales. En las pruebas no hay un modelo configurado:
 * contestan las reglas, y la página lo dice. */
function cell(page: Page, ref: string) {
  const m = /^([A-Z]+)(\d+)$/.exec(ref)!;
  const col = m[1]!.split('').reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
  return page.locator(`[role="gridcell"][aria-rowindex="${m[2]}"][aria-colindex="${col}"]`);
}
async function goTo(page: Page, ref: string) {
  const box = page.getByLabel('Celda o rango', { exact: true });
  await box.fill(ref);
  await box.press('Enter');
  await expect(page.getByRole('grid')).toBeFocused();
}
async function start(page: Page, rows: string[][]) {
  await page.goto('/sheets');
  await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
  await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
  for (const [r, row] of rows.entries()) {
    await goTo(page, `A${r + 1}`);
    for (const text of row) {
      await page.keyboard.type(text);
      await page.keyboard.press('Tab');
    }
  }
  await expect(cell(page, `A${rows.length}`)).not.toHaveText('');
}
const command = async (page: Page, menu: string, name: string) => {
  await page.getByRole('navigation', { name: 'Menús' }).getByRole('button', { name: menu, exact: true }).click();
  await page.getByRole('menuitem', { name, exact: true }).click();
};
const noBadAxe = async (page: Page) => {
  const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
};
test.use({ actionTimeout: 15_000 });
const SALES = [['Fecha', 'Zona', 'Venta', 'Costo'], ['05/01/2026', 'Norte', '100', '60'], ['20/01/2026', 'Sur', '50', '20'], ['03/02/2026', 'Norte', '80', '30'], ['15/02/2026', 'Sur', '120', '70']];

test('AI panel: a question becomes a formula that is written only when accepted; row calculation, undo, history and reload', async ({ page }) => {
  test.setTimeout(120_000);
  await start(page, SALES);
  await goTo(page, 'F2');
  await command(page, 'IA', 'Panel de IA');
  const panel = page.getByRole('dialog', { name: 'IA en la hoja' });
  await goTo(page, 'B2');
  await panel.getByRole('textbox', { name: 'Tu petición' }).fill('¿Cuánto vendió Norte?');
  await panel.getByRole('textbox').press('Enter');
  await expect(panel.getByText('La suma de «Venta» donde «Zona» es «Norte»: 180.')).toBeVisible();
  await expect(panel.getByText('Calculado con reglas, sin usar un modelo de IA.')).toBeVisible();
  await noBadAxe(page);
  await expect(cell(page, 'F1')).toHaveText('');
  await panel.getByRole('button', { name: 'Escribir en F1' }).click();
  await expect(panel.getByText('Listo, cambio aplicado.')).toBeVisible();
  await expect(cell(page, 'F1')).toHaveText('180');

  // Quién vendió más, y lo que no se entiende se dice con ejemplos.
  await panel.getByRole('textbox').fill('¿Qué zona vendió más?');
  await panel.getByRole('textbox').press('Enter');
  await expect(panel.getByText('es de «Norte»: 180', { exact: false })).toBeVisible();
  await panel.getByRole('textbox').fill('¿Cuánto gastamos en publicidad?');
  await panel.getByRole('textbox').press('Enter');
  await expect(panel.getByText('No entendí esa petición con tus datos.')).toBeVisible();
  await panel.getByRole('button', { name: 'suma de Venta', exact: true }).click();
  await expect(panel.getByText('La suma de «Venta»: 350.')).toBeVisible();

  await panel.getByRole('button', { name: 'Fórmula', exact: true }).click();
  await panel.getByRole('textbox').fill('venta menos costo');
  await panel.getByRole('button', { name: 'Proponer fórmula' }).click();
  await panel.getByRole('button', { name: 'Llenar E2:E5' }).click();
  await expect(cell(page, 'E5')).toHaveText('50');
  await panel.getByRole('button', { name: 'Deshacer' }).click();
  await expect(cell(page, 'E5')).toHaveText('');
  await expect(panel).toBeHidden();

  await command(page, 'IA', 'Cambios hechos por IA');
  const log = page.getByRole('dialog', { name: 'Cambios hechos por IA' });
  await expect(log.getByText('Fórmula · Deshecho')).toBeVisible();
  await expect(log.getByText('Preguntar · Aplicado')).toBeVisible();
  await noBadAxe(page);
  await page.reload();
  await expect(cell(page, 'F1')).toHaveText('180');
});

test('AI panel: analyze, clean only what is chosen, explain and a report on a new sheet', async ({ page }) => {
  test.setTimeout(120_000);
  await start(page, [['Zona', 'Venta'], ['Norte', '100'], ['norte', '50'], ['Sur', '80'], ['Norte', '100']]);
  await goTo(page, 'A2');
  await command(page, 'IA', 'Analizar con IA');
  const panel = page.getByRole('dialog', { name: 'IA en la hoja' });
  await expect(panel.getByText(/Datos: 'Hoja 1'!A1:B5/)).toBeVisible();
  await expect(panel.getByRole('listitem').first()).toBeVisible();

  await panel.getByRole('button', { name: 'Limpiar', exact: true }).click();
  await panel.getByRole('checkbox', { name: /repet/i }).uncheck();
  await panel.getByRole('button', { name: 'Aplicar lo elegido' }).click();
  await expect(cell(page, 'A3')).toHaveText('Norte');
  await expect(cell(page, 'A5')).toHaveText('Norte');

  await goTo(page, 'B4');
  await panel.getByRole('button', { name: 'Explicar', exact: true }).first().click();
  await expect(panel.getByText('B4 es «Venta»', { exact: false })).toBeVisible();

  await panel.getByRole('button', { name: 'Informe', exact: true }).click();
  await noBadAxe(page);
  await panel.getByRole('button', { name: 'Crear la hoja' }).click();
  await expect(page.getByRole('tab', { name: 'Informe' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('gridcell', { name: /Total de Venta/ }).first()).toBeVisible();
});

test('spelling: change all, add to the dictionary, undo and reload', async ({ page }) => {
  test.setTimeout(90_000);
  await start(page, [['Ventas de cliemte', 'otro cliemte'], ['Facturacion', 'Zyxela']]);
  await command(page, 'Revisar', 'Ortografía');
  const dialog = page.getByRole('dialog', { name: 'Ortografía' });
  await expect(dialog.getByRole('textbox', { name: 'Cambiar «cliemte» por' })).toHaveValue('cliente');
  await noBadAxe(page);
  await dialog.getByRole('button', { name: 'Cambiar todas' }).click();
  await expect(dialog.getByRole('textbox', { name: 'Cambiar «Facturacion» por' })).toHaveValue('Facturación');
  await dialog.getByRole('button', { name: 'Cambiar', exact: true }).click();
  await dialog.getByRole('button', { name: 'Agregar al diccionario' }).click();
  await expect(dialog.getByText('Revisión terminada. Palabras cambiadas: 3.')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(cell(page, 'B1')).toHaveText('otro cliente');
  await page.getByRole('button', { name: 'Deshacer' }).click();
  await expect(cell(page, 'A2')).toHaveText('Facturacion');
  await page.reload();
  await expect(cell(page, 'A1')).toHaveText('Ventas de cliente');
  await command(page, 'Herramientas', 'Ortografía');
  await dialog.getByRole('button', { name: 'Omitir', exact: true }).click();
  await expect(dialog.getByText('No hay más palabras por revisar.')).toBeVisible();
});
