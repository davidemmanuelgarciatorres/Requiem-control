import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, test } from './fixtures';

/** La celda dibujada en la cuadrícula (por su dirección A1). */
function cell(page: Page, ref: string) {
  const m = /^([A-Z]+)(\d+)$/.exec(ref)!;
  const col = m[1]!.split('').reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
  return page.locator(`[role="gridcell"][aria-rowindex="${m[2]}"][aria-colindex="${col}"]`);
}

/** Selecciona con el cuadro de nombre (funciona igual en escritorio y en el teléfono). */
async function goTo(page: Page, ref: string) {
  const box = page.getByRole('textbox', { name: 'Celda o rango' });
  await box.fill(ref);
  await box.press('Enter');
  await expect(page.getByRole('grid')).toBeFocused();
}

async function typeIn(page: Page, ref: string, text: string) {
  await goTo(page, ref);
  await page.keyboard.type(text);
  await page.keyboard.press('Enter');
}

const menu = (page: Page, name: string) => page.getByRole('navigation', { name: 'Menús' }).getByRole('button', { name, exact: true });

test.describe('REQUIEM Spreadsheet (real API + PostgreSQL)', () => {
  test('create a workbook, type, format, insert a row, undo, copy and paste, and keep everything after reloading', async ({ page, isMobile }) => {
    test.setTimeout(90_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text());
    });

    await page.goto('/sheets');
    await expect(page.getByText('Todavía no tienes libros')).toBeVisible();
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Libro sin título' })).toBeVisible();

    // Escribir: el servidor interpreta números, moneda y porcentajes como Excel.
    await typeIn(page, 'A1', 'Producto');
    await typeIn(page, 'B1', '$1,200.50');
    await typeIn(page, 'B2', '15%');
    await typeIn(page, 'A2', 'Martillo');
    await expect(cell(page, 'B1')).toHaveText('$1,200.50');
    await expect(cell(page, 'B2')).toHaveText('15%');
    await expect(cell(page, 'A2')).toHaveText('Martillo');

    // Formato.
    await goTo(page, 'A1');
    await page.getByRole('button', { name: 'Negrita' }).click();
    await expect(cell(page, 'A1')).toHaveCSS('font-weight', '700');

    // Insertar una fila arriba mueve todo; deshacer lo regresa exactamente.
    await goTo(page, 'A1');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Insertar fila arriba' }).click();
    await expect(cell(page, 'A2')).toHaveText('Producto');
    await expect(cell(page, 'B3')).toHaveText('15%');
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A1')).toHaveText('Producto');
    await expect(cell(page, 'B2')).toHaveText('15%');

    // Copiar y pegar con el teclado: viajan valores y formato.
    await goTo(page, 'A1:B1');
    await page.keyboard.press('Control+C');
    await goTo(page, 'A5');
    await page.keyboard.press('Control+V');
    await expect(cell(page, 'A5')).toHaveText('Producto');
    await expect(cell(page, 'B5')).toHaveText('$1,200.50');
    await expect(cell(page, 'A5')).toHaveCSS('font-weight', '700');

    // Estadísticas de la selección (en el teléfono no hay espacio para mostrarlas).
    if (!isMobile) {
      await goTo(page, 'B1:B2');
      await expect(page.getByRole('group', { name: 'Barra de estado' })).toContainText('Suma: 1,200.65');
    }

    // Lo que todavía no existe se ve desactivado y lo dice.
    await menu(page, 'Insertar').click();
    await expect(page.getByRole('menuitem', { name: 'Gráfico Próximamente' })).toBeDisabled();
    await page.keyboard.press('Escape');

    // Otra hoja; al volver, los datos siguen ahí.
    await page.getByRole('button', { name: 'Agregar hoja' }).click();
    await expect(page.getByRole('tab', { name: 'Hoja 2' })).toHaveAttribute('aria-selected', 'true');
    await expect(cell(page, 'A1')).toHaveText('');
    await page.getByRole('tab', { name: 'Hoja 1' }).click();
    await expect(cell(page, 'A1')).toHaveText('Producto');

    // Todo quedó guardado en el servidor.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A1')).toHaveText('Producto');
    await expect(cell(page, 'B1')).toHaveText('$1,200.50');
    await expect(cell(page, 'A1')).toHaveCSS('font-weight', '700');
    await expect(cell(page, 'A5')).toHaveText('Producto');
    await expect(page.getByRole('tab', { name: 'Hoja 2' })).toBeVisible();

    // Sin desborde horizontal, sin errores y sin problemas graves de accesibilidad.
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
    const axe = await new AxeBuilder({ page }).exclude('canvas').disableRules(['region']).analyze();
    const serious = axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
    expect(serious.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('formulas: compute on the server, recalculate, suggest, F4, insert function, autosum, show formulas, trace and check errors', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text());
    });
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const bar = page.getByRole('textbox', { name: 'Barra de fórmulas' });

    await typeIn(page, 'A1', '10');
    await typeIn(page, 'A2', '20');
    await typeIn(page, 'A3', '30');
    // Se escribe en minúsculas; el servidor la guarda normalizada y devuelve el resultado.
    await typeIn(page, 'B1', '=a1*2');
    await expect(cell(page, 'B1')).toHaveText('20');
    await goTo(page, 'B1');
    await expect(bar).toHaveValue('=A1*2');

    // Cambiar un precedente recalcula sus dependientes.
    await typeIn(page, 'A1', '40');
    await expect(cell(page, 'B1')).toHaveText('80');

    // Sugerencias al escribir: una sola lista, junto a la celda; Tab usa la primera.
    await goTo(page, 'C1');
    await page.keyboard.type('=SUM');
    const options = page.getByRole('listbox').getByRole('option');
    await expect(options.first().locator('b')).toHaveText('SUMA');
    await expect(page.getByRole('listbox')).toHaveCount(1);
    const axeOpen = await new AxeBuilder({ page }).exclude('canvas').disableRules(['region']).analyze();
    expect(axeOpen.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await page.keyboard.press('Tab');
    await expect(page.getByRole('textbox', { name: 'C1' })).toHaveValue('=SUMA(');
    await page.keyboard.type('A1:A3)');
    await page.keyboard.press('Enter');
    await expect(cell(page, 'C1')).toHaveText('90');

    // F4 convierte la referencia en absoluta.
    await goTo(page, 'D1');
    await page.keyboard.type('=A1');
    await page.keyboard.press('F4');
    await expect(page.getByRole('textbox', { name: 'D1' })).toHaveValue('=$A$1');
    await page.keyboard.press('Enter');
    await expect(cell(page, 'D1')).toHaveText('40');

    // Insertar función: buscar, ver la sintaxis e insertarla en la celda.
    await goTo(page, 'E1');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Insertar función' }).click();
    const fnDialog = page.getByRole('dialog', { name: 'Insertar función' });
    await fnDialog.getByRole('textbox', { name: 'Buscar función o descripción' }).fill('promedio');
    const fnOptions = fnDialog.getByRole('listbox', { name: 'Insertar función' }).getByRole('option');
    await expect(fnOptions.first()).toHaveAttribute('aria-selected', 'true');
    await expect(fnOptions.first().locator('b')).toHaveText('PROMEDIO');
    await expect(fnDialog).toContainText('PROMEDIO(');
    await fnDialog.getByRole('button', { name: 'Insertar', exact: true }).click();
    await expect(page.getByRole('textbox', { name: 'E1' })).toHaveValue('=PROMEDIO(');
    await page.keyboard.type('A1:A3)');
    await page.keyboard.press('Enter');
    await expect(cell(page, 'E1')).toHaveText('30');

    // Autosuma (Alt+=) propone el rango de números de arriba.
    await goTo(page, 'A4');
    await page.keyboard.press('Alt+Equal');
    await expect(page.getByRole('textbox', { name: 'A4' })).toHaveValue('=SUMA(A1:A3)');
    await page.keyboard.press('Enter');
    await expect(cell(page, 'A4')).toHaveText('90');

    // Mostrar fórmulas en lugar de resultados, y volver.
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Mostrar fórmulas' }).click();
    await expect(cell(page, 'B1')).toHaveText('=A1*2');
    await expect(cell(page, 'A1')).toHaveText('40');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Mostrar fórmulas' }).click();
    await expect(cell(page, 'B1')).toHaveText('80');

    // Errores de Excel: se ven en la celda y el diálogo los explica y lleva a cada uno.
    await typeIn(page, 'F1', '=1/0');
    await typeIn(page, 'F2', '=NOEXISTE(1)');
    await expect(cell(page, 'F1')).toHaveText('#DIV/0!');
    await expect(cell(page, 'F2')).toHaveText('#NAME?');
    await expect(cell(page, 'F1')).toHaveClass(/is-error/);
    await goTo(page, 'H8');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Comprobar errores' }).click();
    const errDialog = page.getByRole('dialog', { name: 'Comprobar errores' });
    await expect(errDialog).toContainText('F1 · #DIV/0!');
    await expect(errDialog).toContainText('división entre cero');
    await errDialog.getByRole('listitem').filter({ hasText: 'F2 · #NAME?' }).getByRole('button', { name: 'Ir' }).click();
    await expect(errDialog).toHaveCount(0);
    await expect(page.getByRole('textbox', { name: 'Celda o rango' })).toHaveValue('F2');

    // Precedentes y dependientes de B1.
    await goTo(page, 'B1');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Rastrear precedentes' }).click();
    const traceDialog = page.getByRole('dialog', { name: 'Precedentes y dependientes · B1' });
    await expect(traceDialog).toContainText('=A1*2');
    await expect(traceDialog.getByRole('listitem').filter({ hasText: 'A1' }).first()).toBeVisible();
    await expect(traceDialog).toContainText('Ninguna fórmula lee esta celda.');
    await page.keyboard.press('Escape');
    await expect(traceDialog).toHaveCount(0);

    // Todo se calculó y guardó en el servidor.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'B1')).toHaveText('80');
    await expect(cell(page, 'C1')).toHaveText('90');
    await expect(cell(page, 'E1')).toHaveText('30');
    await expect(cell(page, 'A4')).toHaveText('90');
    await expect(cell(page, 'F1')).toHaveText('#DIV/0!');
    expect(errors).toEqual([]);
  });

  test('the workbook list: rename, duplicate, trash and restore', async ({ page }) => {
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await page.getByRole('link', { name: 'Volver a mis libros' }).click();
    await page.getByRole('button', { name: 'Cambiar nombre: Libro sin título' }).click();
    await page.getByRole('textbox', { name: 'Nombre del libro' }).fill('Inventario');
    await page.getByRole('button', { name: 'Aplicar' }).click();
    await expect(page.getByRole('link', { name: 'Inventario', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Duplicar: Inventario' }).click();
    await expect(page.getByRole('link', { name: 'Copia de Inventario' })).toBeVisible();
    await page.getByRole('button', { name: 'Mover a la papelera: Copia de Inventario' }).click();
    await expect(page.getByRole('link', { name: 'Copia de Inventario' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Ver papelera' }).click();
    await expect(page.getByText('Copia de Inventario')).toBeVisible();
    await page.getByRole('button', { name: 'Restaurar' }).click();
    await expect(page.getByText('La papelera está vacía.')).toBeVisible();
    await page.getByRole('button', { name: 'Ver mis libros' }).click();
    await expect(page.getByRole('link', { name: 'Copia de Inventario' })).toBeVisible();
  });
});
