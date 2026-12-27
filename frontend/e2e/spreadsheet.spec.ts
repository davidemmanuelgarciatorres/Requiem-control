import { readFile, writeFile } from 'node:fs/promises';
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, test } from './fixtures';

/** La celda dibujada en la cuadrícula (por su dirección A1). */
function cell(page: Page, ref: string) {
  const m = /^([A-Z]+)(\d+)$/.exec(ref)!;
  const col = m[1]!.split('').reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
  return page.locator(`[role="gridcell"][aria-rowindex="${m[2]}"][aria-colindex="${col}"]`);
}

/** El cuadro de nombre: un cuadro de texto, o una lista desplegable cuando el libro tiene nombres definidos. */
const nameBox = (page: Page) => page.getByLabel('Celda o rango', { exact: true });

/** Selecciona con el cuadro de nombre (funciona igual en escritorio y en el teléfono). */
async function goTo(page: Page, ref: string) {
  const box = nameBox(page);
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
    await expect(page.getByRole('menuitem', { name: 'Ecuación Próximamente' })).toBeDisabled();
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

  test('download as XLSX, ODS and CSV, then import XLSX and ODS back: same values and every formula checked', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Producto');
    await typeIn(page, 'B1', 'Monto');
    await typeIn(page, 'A2', 'Martillo');
    await typeIn(page, 'B2', '1200.5');
    await typeIn(page, 'A3', 'Taladro');
    await typeIn(page, 'B3', '$300.00');
    await typeIn(page, 'B4', '=SUMA(B2:B3)');
    await typeIn(page, 'B5', '=SI(B4>1000;"alto";"bajo")');
    await expect(cell(page, 'B4')).toHaveText('1500.5');
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();

    // Descargar el libro completo como XLSX.
    await menu(page, 'Archivo').click();
    await page.getByRole('menuitem', { name: 'Descargar' }).click();
    const dl = page.getByRole('dialog', { name: 'Descargar' });
    const axeDl = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeDl.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    const [xlsx] = await Promise.all([page.waitForEvent('download'), dl.getByRole('button', { name: 'Descargar' }).click()]);
    expect(xlsx.suggestedFilename()).toBe('Libro sin título.xlsx');
    const xlsxPath = test.info().outputPath('libro.xlsx');
    await xlsx.saveAs(xlsxPath);
    await expect(page.getByText('Descargado: Libro sin título.xlsx')).toBeVisible();

    // La hoja actual como CSV: valores como se ven.
    await menu(page, 'Archivo').click();
    await page.getByRole('menuitem', { name: 'Exportar' }).click();
    await page.getByRole('dialog', { name: 'Descargar' }).getByRole('radio', { name: /CSV/ }).check();
    const [csv] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('dialog', { name: 'Descargar' }).getByRole('button', { name: 'Descargar' }).click(),
    ]);
    expect(csv.suggestedFilename()).toBe('Libro sin título - Hoja 1.csv');
    const text = await readFile((await csv.path())!, 'utf-8');
    expect(text.replace('﻿', '').split('\r\n').slice(0, 5)).toEqual(['Producto,Monto', 'Martillo,1200.5', 'Taladro,$300.00', ',1500.5', ',alto']);

    // También como ODS (LibreOffice / OpenOffice).
    await menu(page, 'Archivo').click();
    await page.getByRole('menuitem', { name: 'Descargar' }).click();
    await page.getByRole('dialog', { name: 'Descargar' }).getByRole('radio', { name: /OpenDocument/ }).check();
    const [ods] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('dialog', { name: 'Descargar' }).getByRole('button', { name: 'Descargar' }).click(),
    ]);
    expect(ods.suggestedFilename()).toBe('Libro sin título.ods');
    const odsPath = test.info().outputPath('libro-ods.ods');
    await ods.saveAs(odsPath);

    // Importar el XLSX descargado: libro nuevo, mismas cifras, y cada fórmula coincide con el resultado guardado.
    await page.getByRole('link', { name: 'Volver a mis libros' }).click();
    await page.getByRole('button', { name: 'Importar' }).click();
    const imp = page.getByRole('dialog', { name: 'Importar archivo' });
    await imp.getByLabel('Archivo').setInputFiles(xlsxPath);
    await imp.getByRole('button', { name: 'Importar' }).click();
    await expect(imp.getByText('Se importaron 1 hoja con 8 celdas y 2 fórmulas.')).toBeVisible();
    await expect(imp.getByText('Comprobado: 2 fórmulas dan el mismo resultado que guardó el archivo.')).toBeVisible();
    const axeImp = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeImp.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await imp.getByRole('button', { name: 'Abrir libro' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'libro' })).toBeVisible();
    await expect(cell(page, 'B4')).toHaveText('1500.5');
    await expect(cell(page, 'B5')).toHaveText('alto');
    await expect(cell(page, 'B3')).toHaveText('$300.00');
    await goTo(page, 'B4');
    await expect(page.getByRole('textbox', { name: 'Barra de fórmulas' })).toHaveValue('=SUM(B2:B3)');

    // Y el ODS: mismas cifras y fórmulas comprobadas.
    await page.getByRole('link', { name: 'Volver a mis libros' }).click();
    await page.getByRole('button', { name: 'Importar' }).click();
    const imp2 = page.getByRole('dialog', { name: 'Importar archivo' });
    await imp2.getByLabel('Archivo').setInputFiles(odsPath);
    await imp2.getByRole('button', { name: 'Importar' }).click();
    await expect(imp2.getByText('Comprobado: 2 fórmulas dan el mismo resultado que guardó el archivo.')).toBeVisible();
    await imp2.getByRole('button', { name: 'Abrir libro' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'libro-ods' })).toBeVisible();
    await expect(cell(page, 'B4')).toHaveText('1500.5');
    await expect(cell(page, 'B3')).toHaveText('$300.00');
    expect(errors).toEqual([]);
  });

  test('more formats: JSON, SQL and Excel 2003 XML downloads, and a web page saved as .xls imports', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Producto');
    await typeIn(page, 'B1', 'Monto');
    await typeIn(page, 'A2', 'Martillo');
    await typeIn(page, 'B2', '1200.5');
    await typeIn(page, 'B3', '=B2*2');
    await expect(cell(page, 'B3')).toHaveText('2401');
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    const download = async (label: RegExp) => {
      await menu(page, 'Archivo').click();
      await page.getByRole('menuitem', { name: 'Descargar' }).click();
      const dialog = page.getByRole('dialog', { name: 'Descargar' });
      await dialog.getByRole('radio', { name: label }).check();
      const [file] = await Promise.all([page.waitForEvent('download'), dialog.getByRole('button', { name: 'Descargar' }).click()]);
      return file;
    };
    const json = await download(/JSON/);
    expect(json.suggestedFilename()).toBe('Libro sin título - Hoja 1.json');
    const doc = JSON.parse(await readFile((await json.path())!, 'utf-8')) as { columns: string[]; rows: unknown[] };
    expect(doc.columns).toEqual(['Producto', 'Monto']);
    expect(doc.rows).toEqual([{ Producto: 'Martillo', Monto: 1200.5 }, { Producto: null, Monto: 2401 }]);
    const sql = await download(/SQL/);
    const script = await readFile((await sql.path())!, 'utf-8');
    expect(script).toContain('CREATE TABLE "Hoja 1"');
    expect(script).toContain("('Martillo', 1200.5)");
    // Desarrollador → Exportar XML abre el mismo diálogo con el XML de Excel 2003 elegido.
    await menu(page, 'Desarrollador').click();
    await page.getByRole('menuitem', { name: 'Exportar XML' }).click();
    const dl = page.getByRole('dialog', { name: 'Descargar' });
    await expect(dl.getByRole('radio', { name: /XML de Excel 2003/ })).toBeChecked();
    const axeDl = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeDl.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    const [xml] = await Promise.all([page.waitForEvent('download'), dl.getByRole('button', { name: 'Descargar' }).click()]);
    expect(xml.suggestedFilename()).toBe('Libro sin título.xml');
    expect(await readFile((await xml.path())!, 'utf-8')).toContain('ss:Formula="=R[-1]C*2"');

    // Una «hoja de Excel» que en realidad es una página web (así la descargan muchos sistemas).
    const fake = test.info().outputPath('estado de cuenta.xls');
    await writeFile(fake, '<html><body><table><tr><th>Fecha</th><th>Importe</th></tr><tr><td>30/11/2026</td><td>$1,234.50</td></tr></table></body></html>');
    await page.getByRole('link', { name: 'Volver a mis libros' }).click();
    await page.getByRole('button', { name: 'Importar' }).click();
    const imp = page.getByRole('dialog', { name: 'Importar archivo' });
    await imp.getByLabel('Archivo').setInputFiles(fake);
    await imp.getByRole('button', { name: 'Importar' }).click();
    await expect(imp.getByText('Se importaron 1 hoja con 4 celdas y 0 fórmulas.')).toBeVisible();
    await imp.getByRole('button', { name: 'Abrir libro' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'estado de cuenta' })).toBeVisible();
    await expect(cell(page, 'B2')).toHaveText('$1,234.50');
    await expect(cell(page, 'A2')).toHaveText('30/11/2026');
    expect(errors).toEqual([]);
  });

  test('import data into the open workbook: as a new sheet or at the selected cell, and undo', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'mío');
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    const csv = test.info().outputPath('ventas.csv');
    await writeFile(csv, 'Producto,Monto\nMartillo,1200.5\nTaladro,300\n');
    const importData = async (where: RegExp) => {
      await menu(page, 'Datos').click();
      await page.getByRole('menuitem', { name: 'Importar datos' }).click();
      const dialog = page.getByRole('dialog', { name: 'Importar datos' });
      await dialog.getByLabel('Archivo', { exact: true }).setInputFiles(csv);
      await dialog.getByRole('radio', { name: where }).check();
      await dialog.getByRole('button', { name: 'Importar' }).click();
      await expect(dialog.getByText('Datos importados. Puedes deshacerlo con Deshacer.')).toBeVisible();
      await expect(dialog.getByText('Se importaron 1 hoja con 6 celdas y 0 fórmulas.')).toBeVisible();
      const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
      expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
      await dialog.getByRole('button', { name: 'Cerrar' }).last().click();
      await expect(dialog).toHaveCount(0);
    };

    // Como hoja nueva: aparece después de la actual y queda abierta.
    await importData(/Como hojas nuevas/);
    await expect(page.getByRole('tab', { name: 'ventas' })).toHaveAttribute('aria-selected', 'true');
    await expect(cell(page, 'B2')).toHaveText('1200.5');
    await page.keyboard.press('Control+z');
    await expect(page.getByRole('tab', { name: 'ventas' })).toHaveCount(0);
    await expect(cell(page, 'A1')).toHaveText('mío');

    // En la celda seleccionada, como si se pegara.
    await goTo(page, 'C3');
    await importData(/En la celda seleccionada \(C3\)/);
    await expect(cell(page, 'C3')).toHaveText('Producto');
    await expect(cell(page, 'D4')).toHaveText('1200.5');
    await goTo(page, 'D5');
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'C3')).toHaveText('');
    await expect(cell(page, 'A1')).toHaveText('mío');
    expect(errors).toEqual([]);
  });

  test('page setup and printing: orientation, footer codes, print area, preview, page breaks and a real PDF', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    // 100 filas de datos (con Importar datos, más rápido que escribirlas).
    const csv = test.info().outputPath('inventario.csv');
    await writeFile(csv, ['Producto,Existencia', ...Array.from({ length: 99 }, (_, i) => `Artículo ${i + 1},${i + 1}`)].join('\n'));
    await menu(page, 'Datos').click();
    await page.getByRole('menuitem', { name: 'Importar datos' }).click();
    const imp = page.getByRole('dialog', { name: 'Importar datos' });
    await imp.getByLabel('Archivo', { exact: true }).setInputFiles(csv);
    await imp.getByRole('button', { name: 'Importar' }).click();
    await imp.getByRole('button', { name: 'Cerrar' }).last().click();
    await expect(page.getByRole('tab', { name: 'inventario' })).toHaveAttribute('aria-selected', 'true');

    // Orientación horizontal y pie de página con «Página X de Y».
    await menu(page, 'Diseño de página').click();
    await page.getByRole('menuitem', { name: 'Orientación de página' }).click();
    const setup = page.getByRole('dialog', { name: 'Configurar página' });
    await setup.getByRole('radio', { name: 'Horizontal' }).check();
    const axeSetup = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeSetup.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await setup.getByRole('tab', { name: 'Encabezado y pie' }).click();
    const footer = setup.getByRole('group', { name: 'Pie de página' }).getByLabel('Centro');
    await footer.fill('Página ');
    await setup.getByRole('button', { name: 'Página', exact: true }).click();
    await footer.press('End');
    await footer.pressSequentially(' de ');
    await setup.getByRole('button', { name: 'Páginas', exact: true }).click();
    await expect(footer).toHaveValue('Página &[Página] de &[Páginas]');
    await setup.getByRole('button', { name: 'Guardar' }).click();
    await expect(setup).toHaveCount(0);

    // Área de impresión con la selección (A1:B40), como en Excel.
    await goTo(page, 'A1:B40');
    await menu(page, 'Diseño de página').click();
    await page.getByRole('menuitem', { name: 'Área de impresión' }).click();
    await expect(page.getByText('Área de impresión: A1:B40. Usa Deshacer para quitarla.')).toBeVisible();

    // Vista previa: 40 filas en carta horizontal (28 por página) son 2 páginas, con su pie.
    await menu(page, 'Archivo').click();
    await page.getByRole('menuitem', { name: 'Imprimir' }).click();
    const preview = page.getByRole('dialog', { name: 'Imprimir' });
    await expect(preview.getByText('2 páginas · Carta Horizontal · 100 %')).toBeVisible();
    await expect(preview.getByRole('region', { name: 'Página 1 de 2' })).toContainText('Página 1 de 2');
    await expect(preview.getByRole('region', { name: 'Página 2 de 2' })).toContainText('Artículo 39');
    const axePreview = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axePreview.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    // Imprimir: el navegador recibe las 2 páginas en tamaño real (aquí se guarda el PDF que daría «Guardar como PDF»).
    await page.evaluate(() => {
      const w = window as unknown as { __printed: number };
      w.__printed = 0;
      window.print = () => { w.__printed += 1; };
    });
    await preview.getByRole('button', { name: 'Imprimir o guardar PDF' }).click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __printed: number }).__printed)).toBe(1);
    await expect(page.locator('.rc-print-root')).toHaveAttribute('data-pages', '2');
    const pdf = (await page.pdf()).toString('latin1');
    expect(pdf.match(/\/Type\s*\/Page[^s]/g)?.length).toBe(2);
    await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
    await expect(page.locator('.rc-print-root')).toHaveCount(0);
    await preview.getByRole('button', { name: 'Cerrar' }).last().click();

    // Vista de saltos de página: marca el área y dónde empieza cada página; un salto manual en A21.
    await goTo(page, 'A21');
    await menu(page, 'Diseño de página').click();
    await page.getByRole('menuitem', { name: 'Saltos de página' }).click();
    await expect(page.getByText('Salto de página agregado en A21: ahí empieza una página nueva.')).toBeVisible();
    await menu(page, 'Vista').click();
    await page.getByRole('menuitem', { name: 'Vista previa de saltos de página' }).click();
    await expect(page.locator('.rc-grid-pages__area')).toHaveCount(1);
    await expect(page.locator('.rc-grid-pages__line.is-manual')).toHaveCount(1);
    await menu(page, 'Vista').click();
    await page.getByRole('menuitem', { name: 'Vista normal' }).click();
    await expect(page.locator('.rc-grid-pages__area')).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('defined names: define from the menu and the name box, suggest, rename everywhere, undo, delete and keep after reloading', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const bar = page.getByRole('textbox', { name: 'Barra de fórmulas' });
    await typeIn(page, 'A1', '10');
    await typeIn(page, 'A2', '20');
    await typeIn(page, 'A3', '30');
    await typeIn(page, 'B1', '0.16');
    await typeIn(page, 'C1', '=SUMA(Ventas)*(1+Tasa)');
    await expect(cell(page, 'C1')).toHaveText('#NAME?'); // todavía no existen

    // Fórmulas → Definir nombre, con el rango seleccionado: «Se refiere a» ya lo trae.
    await goTo(page, 'A1:A3');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Definir nombre' }).click();
    const define = page.getByRole('dialog', { name: 'Definir nombre' });
    await expect(define.getByLabel('Se refiere a')).toHaveValue("='Hoja 1'!$A$1:$A$3");
    await define.getByLabel('Nombre', { exact: true }).fill('Ventas');
    const axeDefine = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeDefine.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await define.getByRole('button', { name: 'Guardar' }).click();
    await expect(define).toHaveCount(0);

    // Como en Excel: escribir un nombre nuevo en el cuadro de nombres lo define para la selección.
    await goTo(page, 'B1');
    await nameBox(page).fill('Tasa');
    await nameBox(page).press('Enter');
    await expect(page.getByText("Nombre «Tasa» definido para 'Hoja 1'!$B$1.")).toBeVisible();
    await expect(cell(page, 'C1')).toHaveText('69.6'); // las fórmulas que ya los usaban se recalculan

    // Al escribir una fórmula se sugieren los nombres (antes que las funciones).
    await goTo(page, 'C2');
    await page.keyboard.type('=SUMA(ven');
    await expect(page.getByRole('listbox').getByRole('option').first().locator('b')).toHaveText('Ventas');
    await page.keyboard.press('Tab');
    await expect(page.getByRole('textbox', { name: 'C2' })).toHaveValue('=SUMA(Ventas');
    await page.keyboard.type(')');
    await page.keyboard.press('Enter');
    await expect(cell(page, 'C2')).toHaveText('60');
    await typeIn(page, 'A1', '100');
    await expect(cell(page, 'C1')).toHaveText('174');
    await expect(cell(page, 'C2')).toHaveText('150');

    // Renombrar en el administrador cambia el nombre en las fórmulas; deshacer lo devuelve.
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Administrador de nombres' }).click();
    let manager = page.getByRole('dialog', { name: 'Administrador de nombres' });
    await expect(manager.getByRole('listitem')).toHaveCount(2);
    const axeManager = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeManager.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await manager.getByRole('button', { name: 'Editar Ventas' }).click();
    const edit = page.getByRole('dialog', { name: 'Editar nombre' });
    await edit.getByLabel('Nombre', { exact: true }).fill('Ingresos');
    await edit.getByRole('button', { name: 'Guardar' }).click();
    manager = page.getByRole('dialog', { name: 'Administrador de nombres' });
    await expect(manager.getByRole('button', { name: 'Editar Ingresos' })).toBeVisible();
    await manager.getByRole('button', { name: 'Cerrar', exact: true }).last().click();
    await goTo(page, 'C2');
    await expect(bar).toHaveValue('=SUMA(Ingresos)');
    await expect(cell(page, 'C2')).toHaveText('150');
    await page.keyboard.press('Control+z');
    await expect(bar).toHaveValue('=SUMA(Ventas)');
    await expect(cell(page, 'C2')).toHaveText('150');

    // Eliminar un nombre: sus fórmulas muestran #NAME? hasta deshacer.
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Administrador de nombres' }).click();
    manager = page.getByRole('dialog', { name: 'Administrador de nombres' });
    await manager.getByRole('button', { name: 'Eliminar Tasa' }).click();
    await manager.getByRole('alert').getByRole('button', { name: 'Eliminar' }).click();
    await expect(manager.getByRole('listitem')).toHaveCount(1);
    await page.keyboard.press('Escape');
    await expect(cell(page, 'C1')).toHaveText('#NAME?');
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'C1')).toHaveText('174');

    // Ir a un nombre desde el cuadro de nombres, y todo sigue ahí al volver a abrir el libro.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'C1')).toHaveText('174');
    await goTo(page, 'E9');
    await goTo(page, 'ventas');
    await expect(nameBox(page)).toHaveValue('A1:A3');
    expect(errors).toEqual([]);
  });

  test('find and replace: next and previous, find all in the workbook, replace one, replace all with undo', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Martillo');
    await typeIn(page, 'A2', 'martillo rojo');
    await typeIn(page, 'B3', 'Pinza');
    await typeIn(page, 'B4', '=A1');
    await expect(cell(page, 'B4')).toHaveText('Martillo');
    await page.getByRole('button', { name: 'Agregar hoja' }).click();
    await expect(page.getByRole('tab', { name: 'Hoja 2' })).toHaveAttribute('aria-selected', 'true');
    await typeIn(page, 'C2', 'MARTILLO');
    await page.getByRole('tab', { name: 'Hoja 1' }).click();
    await goTo(page, 'A1');

    // Inicio → Buscar: un panel que no bloquea la hoja.
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: /^Buscar/ }).click();
    const panel = page.getByRole('dialog', { name: 'Buscar' });
    const query = panel.getByRole('textbox', { name: 'Buscar' });
    await expect(query).toBeFocused();
    await query.fill('martillo');
    await query.press('Enter'); // A1 ya coincide: la siguiente es A2
    await expect(nameBox(page)).toHaveValue('A2');
    await expect(panel.getByRole('status')).toHaveText('2 de 2');
    await query.press('Enter'); // da la vuelta
    await expect(nameBox(page)).toHaveValue('A1');
    await query.press('Shift+Enter');
    await expect(nameBox(page)).toHaveValue('A2');
    await expect(query).toBeFocused();

    // Buscar todos, en los valores de todo el libro: también B4 (=A1) y la otra hoja.
    await panel.getByText('Opciones').click();
    await panel.getByLabel('Dentro de').selectOption('workbook');
    await panel.getByLabel('Buscar en').selectOption('values');
    await panel.getByRole('button', { name: 'Buscar todos' }).click();
    await expect(panel.getByRole('status')).toHaveText('4 celdas encontradas.');
    const results = panel.getByRole('list', { name: 'Resultados' }).getByRole('button');
    await expect(results).toHaveText(['Hoja 1!A1Martillo', 'Hoja 1!A2martillo rojo', 'Hoja 1!B4Martillo=A1', 'Hoja 2!C2MARTILLO']);
    await results.nth(3).click();
    await expect(page.getByRole('tab', { name: 'Hoja 2' })).toHaveAttribute('aria-selected', 'true');
    await expect(nameBox(page)).toHaveValue('C2');
    const axe = await new AxeBuilder({ page }).include('.rc-sheet-find').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);

    // Reemplazar (Ctrl+H): solo la coincidencia actual, y luego pasa a la siguiente.
    await query.press('Control+h');
    const replacePanel = page.getByRole('dialog', { name: 'Buscar y reemplazar' });
    await replacePanel.getByLabel('Dentro de').selectOption('sheet');
    await replacePanel.getByLabel('Reemplazar con').fill('Mazo');
    await replacePanel.getByRole('button', { name: 'Reemplazar', exact: true }).click();
    await expect(cell(page, 'C2')).toHaveText('Mazo');
    await page.getByRole('tab', { name: 'Hoja 1' }).click();

    // Reemplazar todos en la hoja: un cambio con deshacer; la fórmula que leía A1 se recalcula.
    await replacePanel.getByLabel('Reemplazar con').fill('Pinza');
    await replacePanel.getByRole('button', { name: 'Reemplazar todos' }).click();
    await expect(replacePanel.getByRole('status')).toHaveText('Listo: 2 reemplazos en 2 celdas.');
    await expect(cell(page, 'A1')).toHaveText('Pinza');
    await expect(cell(page, 'A2')).toHaveText('Pinza rojo');
    await expect(cell(page, 'B4')).toHaveText('Pinza');
    await page.keyboard.press('Escape');
    await expect(replacePanel).toHaveCount(0);
    await expect(page.getByRole('grid')).toBeFocused();
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'A1')).toHaveText('Martillo');
    await expect(cell(page, 'B4')).toHaveText('Martillo');
    // Al volver a abrirlo recuerda lo último que se buscó.
    await page.keyboard.press('Control+f');
    await expect(page.getByRole('dialog', { name: 'Buscar' }).getByRole('textbox', { name: 'Buscar' })).toHaveValue('martillo');
    expect(errors).toEqual([]);
  });

  test('sort: A to Z from one cell, the dialog with two levels, the warning beside the selection, undo and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const columns = [
      ['Producto', 'Pinza', 'Clavos', 'Martillo', 'Ñandú'],
      ['Categoría', 'Herramienta', 'Ferretería', 'Herramienta', 'Juguete'],
      ['Precio', '12', '3', '25', '7'],
    ];
    for (const [j, values] of columns.entries()) {
      await goTo(page, `${'ABC'[j]}1`);
      for (const v of values) {
        // Enter baja a la celda siguiente y la hoja sigue lista para escribir (también si empieza con Ñ).
        await page.keyboard.type(v);
        await page.keyboard.press('Enter');
      }
      await expect(page.getByRole('grid')).toBeFocused();
    }
    await typeIn(page, 'D1', 'Doble');
    await typeIn(page, 'D2', '=C2*2');
    await expect(cell(page, 'D2')).toHaveText('24');
    await expect(cell(page, 'A5')).toHaveText('Ñandú');
    await expect(cell(page, 'C5')).toHaveText('7');
    const column = async (col: string) => Promise.all([2, 3, 4, 5].map((r) => cell(page, `${col}${r}`).innerText()));
    const sortMenu = async (item: string) => {
      await menu(page, 'Datos').click();
      await page.getByRole('menuitem', { name: item, exact: true }).click();
    };

    // Ordenar de A a Z con una sola celda: todo el bloque, sin el encabezado; la fórmula viaja con su fila.
    await goTo(page, 'A3');
    await sortMenu('Ordenar de A a Z');
    await expect(page.getByRole('status').filter({ hasText: 'Listo: se ordenó A2:D5.' })).toBeVisible();
    await expect(cell(page, 'A2')).toHaveText('Clavos');
    expect(await column('A')).toEqual(['Clavos', 'Martillo', 'Ñandú', 'Pinza']);
    expect(await column('C')).toEqual(['3', '25', '7', '12']);
    await expect(cell(page, 'D5')).toHaveText('24');
    await expect(cell(page, 'A1')).toHaveText('Producto');
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A2')).toHaveText('Pinza');
    await expect(cell(page, 'D2')).toHaveText('24');

    // Diálogo «Ordenar»: por categoría y, dentro de cada una, por precio de mayor a menor.
    await goTo(page, 'B2');
    await sortMenu('Ordenar');
    const dialog = page.getByRole('dialog', { name: 'Ordenar' });
    await expect(dialog.getByLabel('Columna')).toHaveValue('1');
    await expect(nameBox(page)).toHaveValue('A1:D5');
    await expect(dialog.getByRole('checkbox', { name: 'Mis datos tienen encabezados' })).toBeChecked();
    await dialog.getByRole('button', { name: 'Agregar nivel' }).click();
    const second = dialog.getByRole('listitem').nth(1);
    await expect(second.getByLabel('Columna')).toBeFocused();
    await second.getByLabel('Columna').selectOption({ label: 'Precio' });
    await second.getByLabel('Criterio de ordenación').selectOption({ label: 'De mayor a menor' });
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveText('Clavos');
    expect(await column('A')).toEqual(['Clavos', 'Martillo', 'Pinza', 'Ñandú']);

    // Solo la columna de precios, con datos al lado: la advertencia propone ampliar la selección.
    await goTo(page, 'C2:C5');
    await sortMenu('Ordenar de A a Z');
    const warn = page.getByRole('dialog', { name: 'Advertencia antes de ordenar' });
    await expect(warn.getByRole('radio', { name: 'Ampliar la selección' })).toBeChecked();
    await warn.getByRole('button', { name: 'Ordenar' }).click();
    await expect(warn).toHaveCount(0);
    await expect(nameBox(page)).toHaveValue('A1:D5');
    await expect(cell(page, 'A2')).toHaveText('Clavos');
    await expect(cell(page, 'A3')).toHaveText('Ñandú');
    expect(await column('C')).toEqual(['3', '7', '12', '25']);
    expect(await column('A')).toEqual(['Clavos', 'Ñandú', 'Pinza', 'Martillo']);
    await expect(cell(page, 'D4')).toHaveText('24');

    // Todo queda guardado en el servidor.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A5')).toHaveText('Martillo');
    await expect(cell(page, 'D4')).toHaveText('24');
    expect(errors).toEqual([]);
  });

  test('filter: buttons on the header row, by values and by condition, counts, visible-only delete, sort from the button and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const columns = [
      ['Producto', 'Pinza', 'Clavos', 'Martillo', 'Ñandú'],
      ['Categoría', 'Herramienta', 'Ferretería', 'Herramienta', 'Juguete'],
      ['Precio', '12', '3', '25', '7'],
    ];
    for (const [j, values] of columns.entries()) {
      await goTo(page, `${'ABC'[j]}1`);
      for (const v of values) {
        await page.keyboard.type(v);
        await page.keyboard.press('Enter');
      }
    }
    await expect(cell(page, 'C5')).toHaveText('7');
    const dataMenu = async (item: string | RegExp) => {
      await menu(page, 'Datos').click();
      await page.getByRole('menuitem', { name: item, exact: typeof item === 'string' }).click();
    };
    const toast = (text: string) => page.getByRole('status').filter({ hasText: text });
    const records = page.locator('.rc-sheet-status__filter');

    // Datos → Filtrar con una celda: el filtro toma todo el bloque y la fila 1 recibe un botón por columna.
    await goTo(page, 'B3');
    await dataMenu(/^Filtrar Ctrl\+Shift\+L$/);
    await expect(toast('Filtro activado en A1:C5.')).toBeVisible();
    await expect(page.getByRole('button', { name: /^Filtro de «/ })).toHaveCount(3);
    await expect(records).toHaveCount(0);

    // Por valores: sin «Herramienta».
    await page.getByRole('button', { name: 'Filtro de «Categoría»' }).click();
    let filter = page.getByRole('dialog', { name: 'Filtro de «Categoría»' });
    await expect(filter.getByRole('checkbox', { name: /Ferretería/ })).toBeChecked();
    await filter.getByRole('checkbox', { name: /Herramienta/ }).uncheck();
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await filter.getByRole('button', { name: 'Aceptar' }).click();
    await expect(filter).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveCount(0); // Pinza (Herramienta) queda oculta
    await expect(cell(page, 'A4')).toHaveCount(0);
    await expect(cell(page, 'A3')).toHaveText('Clavos');
    await expect(cell(page, 'A5')).toHaveText('Ñandú');
    await expect(records).toHaveText('2 de 4 registros');
    await expect(page.getByRole('button', { name: 'Filtro de «Categoría» (filtrando)' })).toBeVisible();

    // Por condición en los precios: mayor que 5.
    await page.getByRole('button', { name: 'Filtro de «Precio»' }).click();
    filter = page.getByRole('dialog', { name: 'Filtro de «Precio»' });
    await filter.getByRole('tab', { name: 'Por condición' }).click();
    await filter.getByLabel('Condición', { exact: true }).selectOption({ label: 'Mayor que' });
    await filter.getByLabel('Valor', { exact: true }).fill('5');
    await filter.getByRole('button', { name: 'Aceptar' }).click();
    await expect(filter).toHaveCount(0);
    await expect(cell(page, 'A3')).toHaveCount(0);
    await expect(cell(page, 'A5')).toHaveText('Ñandú');
    await expect(records).toHaveText('1 de 4 registros');

    // Borrar contenido con filas ocultas por el filtro solo borra lo que se ve (como Excel).
    await goTo(page, 'A2:C5');
    await page.keyboard.press('Delete');
    await expect(cell(page, 'A5')).toHaveText('');
    await dataMenu('Borrar filtro');
    await expect(toast('Se borraron los criterios del filtro.')).toBeVisible();
    await expect(records).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveText('Pinza');
    await expect(cell(page, 'A3')).toHaveText('Clavos');
    await expect(cell(page, 'A4')).toHaveText('Martillo');
    await expect(cell(page, 'C4')).toHaveText('25');

    // Ordenar desde el botón de la columna: el rango del filtro, sin los títulos (las vacías al final).
    await page.getByRole('button', { name: 'Filtro de «Producto»' }).click();
    filter = page.getByRole('dialog', { name: 'Filtro de «Producto»' });
    await filter.getByRole('button', { name: 'Ordenar de A a Z' }).click();
    await expect(filter).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveText('Clavos');
    await expect(cell(page, 'A4')).toHaveText('Pinza');
    await expect(cell(page, 'A5')).toHaveText('');
    await expect(cell(page, 'A1')).toHaveText('Producto');

    // El filtro se guarda con el libro; Datos → Filtrar otra vez lo quita.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('button', { name: 'Filtro de «Producto»' })).toBeVisible();
    await goTo(page, 'A1');
    await dataMenu(/^Filtrar Ctrl\+Shift\+L$/);
    await expect(toast('Se quitó el filtro.')).toBeVisible();
    await expect(page.getByRole('button', { name: /^Filtro de «/ })).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('data validation: a list with its dropdown and input message, the stop alert, circles, clear, undo and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const dataMenu = async (item: string | RegExp) => {
      await menu(page, 'Datos').click();
      await page.getByRole('menuitem', { name: item, exact: typeof item === 'string' }).click();
    };
    const toast = (text: string) => page.getByRole('status').filter({ hasText: text });
    const circles = page.locator('.rc-grid-circle');
    // Un dato que ya estaba antes de la regla: la validación solo revisa lo que se escribe después (como Excel).
    await typeIn(page, 'B1', 'Estado');
    await typeIn(page, 'B4', 'Perdido');
    await expect(cell(page, 'B4')).toHaveText('Perdido');

    // Datos → Validación de datos sobre B2:B6: una lista con mensaje de entrada.
    await goTo(page, 'B2:B6');
    await dataMenu('Validación de datos');
    const dialog = page.getByRole('dialog', { name: 'Validación de datos' });
    await dialog.getByRole('combobox', { name: 'Permitir' }).selectOption({ label: 'Lista' });
    await dialog.getByRole('textbox', { name: 'Origen' }).fill('Pendiente, Enviado, Entregado');
    await expect(dialog.getByRole('checkbox', { name: 'Celda con lista desplegable' })).toBeChecked();
    await dialog.getByRole('tab', { name: 'Mensaje de entrada' }).click();
    await dialog.getByRole('textbox', { name: 'Título' }).fill('Estado del pedido');
    await dialog.getByRole('textbox', { name: 'Mensaje de entrada' }).fill('Elige de la lista.');
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(toast('Validación de datos aplicada a B2:B6.')).toBeVisible();
    await expect(dialog).toHaveCount(0);

    // La celda activa muestra su mensaje de entrada y la flecha de la lista; elegir escribe el valor.
    await expect(page.getByRole('tooltip')).toContainText('Estado del pedido');
    await expect(page.getByRole('tooltip')).toContainText('Elige de la lista.');
    await page.getByRole('button', { name: 'Mostrar la lista de B2 (Alt+↓)' }).click();
    let list = page.getByRole('listbox', { name: 'Lista de B2' });
    await expect(list.getByRole('option')).toHaveText(['Pendiente', 'Enviado', 'Entregado']);
    await list.getByRole('option', { name: 'Enviado' }).click();
    await expect(list).toHaveCount(0);
    await expect(cell(page, 'B2')).toHaveText('Enviado');
    // Con el teclado: Alt+↓ abre la lista, Fin va al último y Enter lo elige.
    await goTo(page, 'B3');
    await page.keyboard.press('Alt+ArrowDown');
    list = page.getByRole('listbox', { name: 'Lista de B3' });
    await expect(list).toBeFocused();
    await page.keyboard.press('End');
    await page.keyboard.press('Enter');
    await expect(cell(page, 'B3')).toHaveText('Entregado');

    // Escribir algo fuera de la lista: «Detener» no lo guarda; Reintentar vuelve a la celda con lo escrito.
    await typeIn(page, 'B5', 'Cancelado');
    const alert = page.getByRole('dialog', { name: 'Valor no válido' });
    await expect(alert).toContainText('Este valor no coincide con las restricciones de validación de datos');
    await expect(alert).toContainText('En B5');
    await expect(cell(page, 'B5')).toHaveText('');
    await alert.getByRole('button', { name: 'Reintentar' }).click();
    const editor = page.getByRole('textbox', { name: 'B5' });
    await expect(editor).toHaveValue('Cancelado');
    await editor.fill('pendiente'); // la lista no distingue mayúsculas
    await editor.press('Enter');
    await expect(alert).toHaveCount(0);
    await expect(cell(page, 'B5')).toHaveText('pendiente');

    // Rodear con un círculo: B4 tenía un dato que la regla no permite. Borrar círculos los quita.
    await dataMenu('Rodear con un círculo datos no válidos');
    await expect(toast('1 celda con datos no válidos marcada con un círculo.')).toBeVisible();
    await expect(circles).toHaveCount(1);
    await expect(cell(page, 'B4')).toHaveAttribute('aria-invalid', 'true');
    await dataMenu('Borrar círculos de validación');
    await expect(toast('Se borraron los círculos de validación.')).toBeVisible();
    await expect(circles).toHaveCount(0);
    // Corregido desde la lista, el círculo se va solo.
    await dataMenu('Rodear con un círculo datos no válidos');
    await expect(circles).toHaveCount(1);
    await goTo(page, 'B4');
    await page.keyboard.press('Alt+ArrowDown');
    await page.getByRole('listbox', { name: 'Lista de B4' }).getByRole('option', { name: 'Pendiente' }).click();
    await expect(cell(page, 'B4')).toHaveText('Pendiente');
    await expect(circles).toHaveCount(0);
    await expect(cell(page, 'B4')).not.toHaveAttribute('aria-invalid', 'true');

    // Borrar todos en B6 quita la regla solo de esa celda; deshacer la devuelve.
    await goTo(page, 'B6');
    await expect(page.getByRole('button', { name: 'Mostrar la lista de B6 (Alt+↓)' })).toBeVisible();
    await dataMenu('Validación de datos');
    await expect(dialog.getByRole('combobox', { name: 'Permitir' })).toHaveValue('list');
    await expect(dialog.getByRole('textbox', { name: 'Origen' })).toHaveValue('Pendiente, Enviado, Entregado');
    await dialog.getByRole('button', { name: 'Borrar todos' }).click();
    await expect(dialog.getByRole('combobox', { name: 'Permitir' })).toHaveValue('any');
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(toast('Se quitó la validación de datos de B6.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Mostrar la lista de B6 (Alt+↓)' })).toHaveCount(0);
    await expect(page.getByRole('tooltip')).toHaveCount(0);
    await typeIn(page, 'B6', 'Libre');
    await expect(cell(page, 'B6')).toHaveText('Libre');
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'B6')).toHaveText('');
    await page.keyboard.press('Control+z');
    await goTo(page, 'B6');
    await expect(page.getByRole('button', { name: 'Mostrar la lista de B6 (Alt+↓)' })).toBeVisible();

    // La regla se guarda con el libro.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'B2')).toHaveText('Enviado');
    await goTo(page, 'B3');
    await expect(page.getByRole('tooltip')).toContainText('Estado del pedido');
    await expect(page.getByRole('button', { name: 'Mostrar la lista de B3 (Alt+↓)' })).toBeVisible();
    await typeIn(page, 'B3', 'Otro');
    await expect(page.getByRole('dialog', { name: 'Valor no válido' })).toBeVisible();
    await page.getByRole('dialog', { name: 'Valor no válido' }).getByRole('button', { name: 'Cancelar' }).click();
    await expect(cell(page, 'B3')).toHaveText('Entregado');
    expect(errors).toEqual([]);
  });

  test('conditional formatting: a quick rule, bars and icons from the galleries, a formula rule, the manager, undo, reload and clear', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const toast = (text: string) => page.getByRole('status').filter({ hasText: text });
    const cfMenu = async () => {
      await menu(page, 'Inicio').click();
      await page.getByRole('menuitem', { name: 'Formato condicional', exact: true }).click();
      await expect(page.getByRole('dialog', { name: 'Formato condicional' })).toBeVisible();
      // El título cambia al entrar a cada parte (Resaltar reglas de celdas, Barras de datos…).
      return page.getByRole('dialog');
    };
    const RED_FILL = 'rgb(255, 199, 206)';
    const values = [5, 12, 3, 9, -2, 7];
    for (const [i, v] of values.entries()) await typeIn(page, `A${i + 1}`, String(v));
    await expect(cell(page, 'A6')).toHaveText('7');

    // Resaltar reglas de celdas → Mayor que… sobre A1:A6: el servidor decide qué celdas llevan el formato.
    await goTo(page, 'A1:A6');
    let panel = await cfMenu();
    await panel.getByRole('button', { name: 'Resaltar reglas de celdas' }).click();
    await panel.getByRole('button', { name: 'Mayor que…' }).click();
    const quick = page.getByRole('dialog', { name: 'Mayor que' });
    await quick.getByRole('textbox', { name: 'Valor' }).fill('6');
    await expect(quick.getByRole('combobox', { name: 'con', exact: true })).toHaveValue('redFill');
    const axeQuick = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeQuick.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await quick.getByRole('button', { name: 'Aceptar' }).click();
    await expect(toast('Formato condicional aplicado a A1:A6.')).toBeVisible();
    for (const ref of ['A2', 'A4', 'A6']) await expect(cell(page, ref)).toHaveCSS('background-color', RED_FILL);
    for (const ref of ['A1', 'A3', 'A5']) await expect(cell(page, ref)).not.toHaveCSS('background-color', RED_FILL);
    // Al cambiar un valor, el formato se vuelve a calcular.
    await typeIn(page, 'A1', '8');
    await expect(cell(page, 'A1')).toHaveCSS('background-color', RED_FILL);

    // Galerías: barras de datos (el -2 va hacia el otro lado del eje) y un conjunto de iconos, al momento.
    await goTo(page, 'A1:A6');
    panel = await cfMenu();
    await panel.getByRole('button', { name: 'Barras de datos' }).click();
    const axeMenu = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeMenu.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await panel.getByRole('button', { name: 'Barra de datos, Relleno degradado: Verde' }).click();
    await expect(page.locator('.rc-cell__bar')).toHaveCount(6);
    await expect(page.locator('.rc-cell__axis')).toHaveCount(6);
    panel = await cfMenu();
    await panel.getByRole('button', { name: 'Conjuntos de iconos' }).click();
    await panel.getByRole('button', { name: 'Conjunto de iconos: 3 flechas de color' }).click();
    await expect(page.locator('.rc-cell__icon')).toHaveCount(6);

    // Nueva regla con una fórmula: tachado para los negativos.
    panel = await cfMenu();
    await panel.getByRole('button', { name: 'Nueva regla…' }).click();
    const rule = page.getByRole('dialog', { name: 'Nueva regla de formato' });
    await rule.getByRole('combobox', { name: 'Tipo de regla' }).selectOption({ label: 'Usar una fórmula para decidir qué celdas tienen formato' });
    await rule.getByRole('button', { name: 'Aceptar' }).click();
    await expect(rule.getByRole('alert')).toHaveText('Escribe el valor que falta.');
    await rule.getByRole('textbox', { name: 'Dar formato a las celdas donde esta fórmula sea verdadera' }).fill('=A1<0');
    await rule.getByRole('checkbox', { name: 'Tachado' }).check();
    const axeRule = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeRule.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await rule.getByRole('button', { name: 'Aceptar' }).click();
    await expect(rule).toHaveCount(0);
    await expect(cell(page, 'A5')).toHaveCSS('text-decoration-line', 'line-through');
    await expect(cell(page, 'A4')).not.toHaveCSS('text-decoration-line', 'line-through');

    // Administrar reglas: las cuatro en orden de prioridad (la última que se agregó va primero); eliminar y deshacer.
    panel = await cfMenu();
    await panel.getByRole('button', { name: 'Administrar reglas…' }).click();
    const manager = page.getByRole('dialog', { name: 'Administrar reglas de formato condicional' });
    const items = manager.getByRole('listitem');
    await expect(items).toHaveCount(4);
    await expect(items.nth(0)).toContainText('Fórmula: =A1<0');
    await expect(items.nth(1)).toContainText('Conjunto de iconos');
    await expect(items.nth(2)).toContainText('Barra de datos');
    await expect(items.nth(3)).toContainText('Valor de la celda mayor que 6');
    const axeManager = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axeManager.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await manager.getByRole('button', { name: 'Eliminar regla: Conjunto de iconos' }).click();
    await expect(items).toHaveCount(3);
    await expect(page.locator('.rc-cell__icon')).toHaveCount(0);
    await manager.getByRole('button', { name: 'Cerrar', exact: true }).last().click();
    await expect(manager).toHaveCount(0);
    await page.keyboard.press('Control+z');
    await expect(page.locator('.rc-cell__icon')).toHaveCount(6);

    // Las reglas se guardan con el libro.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A2')).toHaveCSS('background-color', RED_FILL);
    await expect(page.locator('.rc-cell__bar')).toHaveCount(6);
    await expect(page.locator('.rc-cell__icon')).toHaveCount(6);
    await expect(cell(page, 'A5')).toHaveCSS('text-decoration-line', 'line-through');

    // Borrar reglas → de toda la hoja.
    panel = await cfMenu();
    await panel.getByRole('button', { name: 'Borrar reglas' }).click();
    await panel.getByRole('button', { name: 'Borrar reglas de toda la hoja' }).click();
    await expect(toast('Se borraron las reglas de formato condicional de la hoja.')).toBeVisible();
    await expect(page.locator('.rc-cell__bar')).toHaveCount(0);
    await expect(page.locator('.rc-cell__icon')).toHaveCount(0);
    await expect(cell(page, 'A2')).not.toHaveCSS('background-color', RED_FILL);
    await expect(cell(page, 'A2')).toHaveText('12');
    expect(errors).toEqual([]);
  });

  test('insert and delete cells: shift down from the menu, shift left with Ctrl+-, whole rows without asking, undo and reload', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    // A1:C3 = 1…9 por filas; E1 suma la columna B y E2 lee B3.
    for (const [j, values] of [['1', '4', '7'], ['2', '5', '8'], ['3', '6', '9']].entries()) {
      await goTo(page, `${'ABC'[j]}1`);
      for (const v of values) {
        await page.keyboard.type(v);
        await page.keyboard.press('Enter');
      }
    }
    await typeIn(page, 'E1', '=SUMA(B1:B3)');
    await typeIn(page, 'E2', '=B3');
    await expect(cell(page, 'E1')).toHaveText('15');
    const homeMenu = async (item: string) => {
      await menu(page, 'Inicio').click();
      await page.getByRole('menuitem', { name: item, exact: true }).click();
    };

    // Inicio → Insertar celdas… con B2:C2: Excel propone desplazar hacia abajo; solo bajan las columnas B y C.
    await goTo(page, 'B2:C2');
    await homeMenu('Insertar celdas…');
    const insert = page.getByRole('dialog', { name: 'Insertar celdas' });
    await expect(insert.getByText('Celdas: B2:C2')).toBeVisible();
    await expect(insert.getByRole('radio', { name: 'Desplazar las celdas hacia abajo' })).toBeChecked();
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await insert.getByRole('button', { name: 'Aceptar' }).click();
    await expect(insert).toHaveCount(0);
    await expect(cell(page, 'B3')).toHaveText('5');
    await expect(cell(page, 'B2')).toHaveText('');
    await expect(cell(page, 'C4')).toHaveText('9');
    await expect(cell(page, 'A2')).toHaveText('4');
    await expect(cell(page, 'A3')).toHaveText('7');
    await expect(cell(page, 'E2')).toHaveText('8'); // la fórmula sigue a su celda: ahora lee B4
    await goTo(page, 'E1');
    await expect(page.getByRole('textbox', { name: 'Barra de fórmulas' })).toHaveValue('=SUMA(B1:B4)');
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'B2')).toHaveText('5');
    await expect(cell(page, 'B4')).toHaveText('');

    // Una fila completa seleccionada: se inserta la fila sin preguntar, como Excel.
    await goTo(page, 'A2:Z2');
    await homeMenu('Insertar celdas…');
    await expect(cell(page, 'A3')).toHaveText('4');
    await expect(cell(page, 'A2')).toHaveText('');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A2')).toHaveText('4');

    // Ctrl+- con A1:A3 (más alta que ancha): Excel propone desplazar hacia la izquierda; las filas 1 a 3 se corren.
    await goTo(page, 'A1:A3');
    await page.keyboard.press('Control+-');
    const remove = page.getByRole('dialog', { name: 'Eliminar celdas' });
    await expect(remove.getByRole('radio', { name: 'Desplazar las celdas hacia la izquierda' })).toBeChecked();
    await remove.getByRole('button', { name: 'Aceptar' }).click();
    await expect(remove).toHaveCount(0);
    await expect(cell(page, 'A1')).toHaveText('2');
    await expect(cell(page, 'B3')).toHaveText('9');
    await expect(cell(page, 'C1')).toHaveText('');
    await expect(cell(page, 'D1')).toHaveText('15'); // =SUMA(A1:A3), que se corrió de E1 a D1
    await expect(cell(page, 'D2')).toHaveText('8');

    // Todo queda guardado en el servidor.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A1')).toHaveText('2');
    await expect(cell(page, 'D1')).toHaveText('15');
    await goTo(page, 'D1');
    await expect(page.getByRole('textbox', { name: 'Barra de fórmulas' })).toHaveValue('=SUMA(A1:A3)');
    expect(errors).toEqual([]);
  });

  test('text layout: superscript and subscript, orientation dialog, vertical text and shrink to fit; undo and reload', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'm2');
    await typeIn(page, 'B1', 'Ventas del trimestre');
    await typeIn(page, 'C1', 'Total');
    await typeIn(page, 'D1', 'Un texto bastante largo que no cabe');
    const homeMenu = async (item: string) => {
      await menu(page, 'Inicio').click();
      await page.getByRole('menuitem', { name: item, exact: true }).click();
    };
    // Fila 1 más alta, como se suele hacer con encabezados girados.
    await goTo(page, 'A1');
    await homeMenu('Alto de fila…');
    await page.getByRole('dialog', { name: 'Alto de fila en píxeles (4 a 800)' }).getByRole('textbox').fill('110');
    await page.getByRole('button', { name: 'Aplicar' }).click();

    // Superíndice y subíndice: para toda la celda (como «Formato de celdas › Fuente» de Excel); uno quita al otro.
    await goTo(page, 'A1');
    await homeMenu('Superíndice');
    await expect(cell(page, 'A1').locator('sup')).toHaveText('m2');
    await homeMenu('Subíndice');
    await expect(cell(page, 'A1').locator('sub')).toHaveText('m2');
    await expect(cell(page, 'A1').locator('sup')).toHaveCount(0);

    // Orientación: ángulo ascendente, con vista previa.
    await goTo(page, 'B1');
    await homeMenu('Orientación del texto');
    const dialog = page.getByRole('dialog', { name: 'Orientación del texto' });
    await expect(dialog.getByRole('radio', { name: 'Horizontal (sin girar)' })).toBeChecked();
    await dialog.getByRole('radio', { name: 'Ángulo ascendente (45°)' }).check();
    await expect(dialog.locator('.rc-turned')).toHaveText('Texto');
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    const b1 = cell(page, 'B1').locator('.rc-turned');
    await expect(b1).toHaveText('Ventas del trimestre');
    await expect(b1).toHaveCSS('transform', /^matrix\(0\.7071\d*, -0\.7071/); // 45° hacia arriba
    // Con alineación «General», el texto que sube empieza abajo a la izquierda (como Excel); el que baja, a la derecha.
    const gap = (ref: string) => cell(page, ref).evaluate((el) => {
      const c = el.getBoundingClientRect();
      const t = el.querySelector('.rc-cell__text')!.getBoundingClientRect();
      return { left: t.left - c.left, right: c.right - t.right, bottom: c.bottom - t.bottom };
    });
    expect((await gap('B1')).left).toBeLessThan(8);
    expect((await gap('B1')).bottom).toBeLessThan(8);

    // Otro ángulo: fuera de -90…90 no se acepta; -30 baja hacia la derecha.
    await goTo(page, 'C1');
    await homeMenu('Orientación del texto');
    const degrees = dialog.getByLabel('Grados (−90 a 90)');
    await degrees.fill('120');
    await expect(dialog.getByRole('alert')).toHaveText('Escribe un número entero entre −90 y 90.');
    await expect(dialog.getByRole('button', { name: 'Aceptar' })).toBeDisabled();
    await degrees.fill('-30');
    await expect(dialog.getByRole('radio', { name: 'Otro ángulo' })).toBeChecked();
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(cell(page, 'C1').locator('.rc-turned')).toHaveCSS('transform', /^matrix\(0\.866\d*, 0\.5, -0\.5/);
    expect((await gap('C1')).right).toBeLessThan(8);

    // Texto vertical en lugar del giro (son una sola propiedad).
    await homeMenu('Orientación del texto');
    await expect(degrees).toHaveValue('-30');
    await dialog.getByRole('radio', { name: 'Texto vertical' }).check();
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(cell(page, 'C1').locator('.rc-cell__text--stacked')).toHaveCSS('writing-mode', 'vertical-rl');
    await expect(cell(page, 'C1').locator('.rc-turned')).toHaveCount(0);

    // Reducir hasta ajustar: la letra se achica hasta que el texto cabe en la celda (y ya no invade la siguiente).
    await goTo(page, 'D1');
    const d1 = cell(page, 'D1').locator('.rc-cell__text');
    const before = await d1.evaluate((el) => el.getBoundingClientRect().width);
    await homeMenu('Reducir hasta ajustar');
    await expect.poll(() => d1.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeLessThan(12);
    const [textW, cellW] = await d1.evaluate((el) => [el.getBoundingClientRect().width, el.parentElement!.getBoundingClientRect().width]);
    expect(textW).toBeLessThan(before);
    expect(textW).toBeLessThanOrEqual(cellW);

    // Deshacer quita lo último; todo lo demás queda guardado al recargar.
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect.poll(() => d1.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThan(13);
    await page.getByRole('button', { name: 'Rehacer' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A1').locator('sub')).toHaveText('m2');
    await expect(cell(page, 'B1').locator('.rc-turned')).toHaveCSS('transform', /^matrix\(0\.7071\d*, -0\.7071/);
    await expect(cell(page, 'C1').locator('.rc-cell__text--stacked')).toHaveText('Total');
    await expect.poll(() => cell(page, 'D1').locator('.rc-cell__text').evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeLessThan(12);
    expect(errors).toEqual([]);
  });

  test('tables: create one, restyle and undo, table design (resize, rename, totals row and its list, bands), convert to a range that keeps its look, and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    for (const [j, values] of [['Producto', 'Lapiz', 'Cuaderno', 'Goma'], ['Cantidad', '3', '5', '2'], ['Precio', '10', '40', '5']].entries()) {
      await goTo(page, `${'ABC'[j]}1`);
      for (const v of values) {
        await page.keyboard.type(v);
        await page.keyboard.press('Enter');
      }
    }
    const bar = page.getByRole('textbox', { name: 'Barra de fórmulas' });
    const toast = (text: string) => page.getByRole('status').filter({ hasText: text });
    const HEADER = 'rgb(68, 114, 196)'; // Estilo de tabla medio 2: encabezado #4472C4 y bandas #DAE3F3
    const BAND = 'rgb(218, 227, 243)';

    // Insertar → Tabla desde una celda: propone la región de datos que la rodea y ve que la primera fila son encabezados.
    await goTo(page, 'B2');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Tabla', exact: true }).click();
    const create = page.getByRole('dialog', { name: 'Crear tabla' });
    await expect(create.getByLabel('¿Dónde están los datos de la tabla?')).toHaveValue('=$A$1:$C$4');
    await expect(create.getByRole('checkbox', { name: 'La tabla tiene encabezados' })).toBeChecked();
    await create.getByRole('button', { name: 'Aceptar' }).click();
    await expect(toast('Se creó la tabla Tabla1 en A1:C4.')).toBeVisible();
    await expect(cell(page, 'A1')).toHaveCSS('background-color', HEADER);
    await expect(cell(page, 'A1')).toHaveCSS('color', 'rgb(255, 255, 255)');
    await expect(cell(page, 'A2')).toHaveCSS('background-color', BAND);
    await expect(cell(page, 'A3')).not.toHaveCSS('background-color', BAND);
    await typeIn(page, 'A8', '=SUMA(Tabla1[Cantidad])');
    await expect(cell(page, 'A8')).toHaveText('10');

    // Inicio → Dar formato como tabla, dentro de la tabla: cambia su estilo (y deshacer lo regresa).
    await goTo(page, 'B3');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Dar formato como tabla', exact: true }).click();
    const gallery = page.getByRole('dialog', { name: 'Dar formato como tabla' });
    await expect(gallery.getByText('El estilo se aplica a la tabla Tabla1.')).toBeVisible();
    await expect(gallery.getByRole('button', { name: 'Estilo de tabla medio 2', exact: true })).toHaveAttribute('aria-pressed', 'true');
    await gallery.getByRole('button', { name: 'Estilo de tabla medio 3', exact: true }).click();
    await expect(gallery).toHaveCount(0);
    await expect(cell(page, 'A1')).toHaveCSS('background-color', 'rgb(237, 125, 49)');
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A1')).toHaveCSS('background-color', HEADER);

    // «Diseño de tabla» solo aparece con la celda activa dentro de una tabla.
    const design = menu(page, 'Diseño de tabla');
    await goTo(page, 'E1');
    await expect(design).toHaveCount(0);
    const designItem = async (name: string) => {
      await goTo(page, 'B2');
      await design.click();
      await page.getByRole('menuitem', { name, exact: true }).click();
    };

    // Cambiar tamaño: el importe de al lado entra a la tabla y la columna toma su encabezado.
    for (const [i, v] of ['Importe', '=B2*C2', '=B3*C3', '=B4*C4'].entries()) await typeIn(page, `D${i + 1}`, v);
    await designItem('Cambiar tamaño de la tabla…');
    const resize = page.getByRole('dialog', { name: 'Cambiar el tamaño de la tabla' });
    const where = resize.getByLabel('Selecciona el nuevo rango de datos de la tabla');
    await expect(where).toHaveValue('=$A$1:$C$4');
    await expect(where).toHaveAccessibleDescription('Los encabezados deben quedarse en la misma fila y el rango nuevo debe incluir parte de la tabla.');
    await where.fill('=$A$2:$D$4');
    await resize.getByRole('button', { name: 'Aceptar' }).click();
    await expect(resize.getByRole('alert')).toHaveText('Los encabezados deben quedarse en la misma fila y el rango nuevo debe incluir parte de la tabla.');
    await where.fill('=$A$1:$D$4');
    await resize.getByRole('button', { name: 'Aceptar' }).click();
    await expect(resize).toHaveCount(0);
    await expect(toast('La tabla Tabla1 ahora ocupa A1:D4.')).toBeVisible();
    await expect(cell(page, 'D1')).toHaveCSS('background-color', HEADER);

    // Nombre de la tabla: las fórmulas que la usan cambian con ella.
    await designItem('Nombre de la tabla…');
    const naming = page.getByRole('dialog', { name: 'Nombre de la tabla' });
    await expect(naming.getByRole('textbox')).toHaveValue('Tabla1');
    await naming.getByRole('textbox').fill('Ventas');
    await naming.getByRole('button', { name: 'Aplicar' }).click();
    await expect(toast('La tabla ahora se llama Ventas.')).toBeVisible();
    await goTo(page, 'A8');
    await expect(bar).toHaveValue('=SUMA(Ventas[Cantidad])');

    // Las opciones de estilo son casillas: la fila de totales pone «Total» y la suma de la última columna.
    await goTo(page, 'B2');
    await design.click();
    const totalsBox = page.getByRole('menuitemcheckbox', { name: 'Fila de totales', exact: true });
    await expect(totalsBox).toHaveAttribute('aria-checked', 'false');
    await expect(page.getByRole('menuitemcheckbox', { name: 'Filas con bandas', exact: true })).toHaveAttribute('aria-checked', 'true');
    await expect(page.getByRole('menuitem', { name: 'Quitar duplicados', exact: true })).toBeEnabled();
    await expect(page.getByRole('menuitem', { name: 'Segmentaciones', exact: true })).toBeEnabled();
    const axe = await new AxeBuilder({ page }).include('[role="menu"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await totalsBox.click();
    await expect(toast('Fila de totales: activado en la tabla Ventas.')).toBeVisible();
    await expect(cell(page, 'A5')).toHaveText('Total');
    await expect(cell(page, 'D5')).toHaveText('240');

    // La lista de la fila de totales: la flecha de la celda (o Alt+↓) elige la función de esa columna.
    await goTo(page, 'B5');
    await page.getByRole('button', { name: 'Función de la fila de totales en B5' }).click();
    const fns = page.getByRole('listbox', { name: 'Funciones de la fila de totales' });
    await expect(fns.getByRole('option', { name: 'Ninguno' })).toHaveAttribute('aria-selected', 'true');
    await fns.getByRole('option', { name: 'Máx.' }).click();
    await expect(fns).toHaveCount(0);
    await expect(cell(page, 'B5')).toHaveText('5');
    await goTo(page, 'B5');
    await expect(bar).toHaveValue('=SUBTOTALES(104,Ventas[Cantidad])');
    await goTo(page, 'D5');
    await page.keyboard.press('Alt+ArrowDown');
    await expect(fns.getByRole('option', { name: 'Suma' })).toHaveAttribute('aria-selected', 'true');
    await page.keyboard.press('Escape');
    await expect(fns).toHaveCount(0);

    // La tabla (con su fila de totales) queda guardada.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A1')).toHaveCSS('background-color', HEADER);
    await expect(cell(page, 'B5')).toHaveText('5');
    await expect(cell(page, 'D5')).toHaveText('240');

    // Filas con bandas: se quitan y deshacer las regresa.
    await goTo(page, 'B2');
    await design.click();
    await page.getByRole('menuitemcheckbox', { name: 'Filas con bandas', exact: true }).click();
    await expect(cell(page, 'A2')).not.toHaveCSS('background-color', BAND);
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A2')).toHaveCSS('background-color', BAND);

    // Convertir en rango: las celdas conservan el aspecto y las fórmulas pasan a usar las celdas.
    await designItem('Convertir en rango');
    const confirm = page.getByRole('dialog', { name: 'Confirmar' });
    await expect(confirm).toContainText('¿Quieres convertir la tabla Ventas en un rango normal?');
    await confirm.getByRole('button', { name: 'Confirmar' }).click();
    await expect(toast('La tabla Ventas ahora es un rango normal.')).toBeVisible();
    await expect(design).toHaveCount(0);
    await expect(cell(page, 'A1')).toHaveCSS('background-color', HEADER);
    await expect(cell(page, 'A2')).toHaveCSS('background-color', BAND);
    await goTo(page, 'A8');
    await expect(bar).toHaveValue('=SUMA($B$2:$B$4)');
    await goTo(page, 'B5');
    await expect(bar).toHaveValue('=SUBTOTALES(104,$B$2:$B$4)');
    await expect(page.getByRole('button', { name: 'Función de la fila de totales en B5' })).toHaveCount(0);
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A1')).toHaveCSS('background-color', HEADER);
    await expect(cell(page, 'A1')).toHaveCSS('color', 'rgb(255, 255, 255)');
    await expect(cell(page, 'A2')).toHaveCSS('background-color', BAND);
    await expect(cell(page, 'D5')).toHaveText('240');
    expect(errors).toEqual([]);
  });

  test('table filter: header buttons filter only the table, the totals row counts what shows, clear, sort, toggle the buttons and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const columns = [
      ['Producto', 'Pinza', 'Clavos', 'Martillo', 'Ñandú'],
      ['Categoría', 'Herramienta', 'Ferretería', 'Herramienta', 'Juguete'],
      ['Precio', '12', '3', '25', '7'],
    ];
    for (const [j, values] of columns.entries()) {
      await goTo(page, `${'ABC'[j]}1`);
      for (const v of values) {
        await page.keyboard.type(v);
        await page.keyboard.press('Enter');
      }
    }
    await expect(cell(page, 'C5')).toHaveText('7');
    const toast = (text: string) => page.getByRole('status').filter({ hasText: text });
    const records = page.locator('.rc-sheet-status__filter');
    const design = menu(page, 'Diseño de tabla');
    const designBox = async (name: string) => {
      await goTo(page, 'B2');
      await design.click();
      await page.getByRole('menuitemcheckbox', { name, exact: true }).click();
    };
    const dataMenu = async (item: string | RegExp) => {
      await menu(page, 'Datos').click();
      await page.getByRole('menuitem', { name: item, exact: typeof item === 'string' }).click();
    };

    // Como Excel, la tabla nueva trae un botón de filtro en cada encabezado; con la fila de totales, la suma.
    await goTo(page, 'B2');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Tabla', exact: true }).click();
    await page.getByRole('dialog', { name: 'Crear tabla' }).getByRole('button', { name: 'Aceptar' }).click();
    await expect(toast('Se creó la tabla Tabla1 en A1:C5.')).toBeVisible();
    await expect(page.getByRole('button', { name: /^Filtro de «/ })).toHaveCount(3);
    await designBox('Fila de totales');
    await expect(cell(page, 'A6')).toHaveText('Total');
    await expect(cell(page, 'C6')).toHaveText('47');

    // Por valores, sin «Herramienta»: se ocultan sus filas y la fila de totales solo suma lo que se ve.
    await page.getByRole('button', { name: 'Filtro de «Categoría»' }).click();
    const filter = page.getByRole('dialog', { name: 'Filtro de «Categoría»' });
    await filter.getByRole('checkbox', { name: /Herramienta/ }).uncheck();
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await filter.getByRole('button', { name: 'Aceptar' }).click();
    await expect(filter).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveCount(0);
    await expect(cell(page, 'A4')).toHaveCount(0);
    await expect(cell(page, 'A3')).toHaveText('Clavos');
    await expect(cell(page, 'C6')).toHaveText('10');
    await expect(records).toHaveText('2 de 4 registros');
    await expect(page.getByRole('button', { name: 'Filtro de «Categoría» (filtrando)' })).toBeVisible();

    // Se guarda con el libro.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A3')).toHaveText('Clavos');
    await expect(cell(page, 'A2')).toHaveCount(0);
    await expect(cell(page, 'C6')).toHaveText('10');

    // Con la celda activa en la tabla, Datos → Borrar filtro es de la tabla: todo se ve otra vez.
    await goTo(page, 'B3');
    await dataMenu('Borrar filtro');
    await expect(toast('Se borraron los criterios del filtro.')).toBeVisible();
    await expect(records).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveText('Pinza');
    await expect(cell(page, 'C6')).toHaveText('47');

    // Ordenar desde el botón: solo las filas de datos (la fila de totales se queda abajo).
    await page.getByRole('button', { name: 'Filtro de «Producto»' }).click();
    const byName = page.getByRole('dialog', { name: 'Filtro de «Producto»' });
    await byName.getByRole('button', { name: 'Ordenar de A a Z' }).click();
    await expect(byName).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveText('Clavos');
    await expect(cell(page, 'A4')).toHaveText('Ñandú');
    await expect(cell(page, 'A5')).toHaveText('Pinza');
    await expect(cell(page, 'A6')).toHaveText('Total');

    // Datos → Filtrar dentro de la tabla quita sus botones (Diseño de tabla → Botón de filtro los regresa).
    await goTo(page, 'B3');
    await dataMenu(/^Filtrar Ctrl\+Shift\+L$/);
    await expect(toast('Botón de filtro: desactivado en la tabla Tabla1.')).toBeVisible();
    await expect(page.getByRole('button', { name: /^Filtro de «/ })).toHaveCount(0);
    await goTo(page, 'B2');
    await design.click();
    await expect(page.getByRole('menuitemcheckbox', { name: 'Botón de filtro', exact: true })).toHaveAttribute('aria-checked', 'false');
    await page.getByRole('menuitemcheckbox', { name: 'Botón de filtro', exact: true }).click();
    await expect(toast('Botón de filtro: activado en la tabla Tabla1.')).toBeVisible();
    await expect(page.getByRole('button', { name: /^Filtro de «/ })).toHaveCount(3);
    expect(errors).toEqual([]);
  });

  test('advanced filter: criteria range in place (no buttons), reapply, clear and undo, copy to another place with confirmation, and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    // Criterios en A1:B2 y la lista en A4:C10 (como en los ejemplos de Excel).
    const columns = [
      ['Tipo', 'Bebidas', 'Carne', 'Alimentos', 'Alimentos', 'Bebidas', 'Carne'],
      ['Vendedor', 'Suyama', 'Davolio', 'Buchanan', 'Davolio', 'David', 'davolio'],
      ['Ventas', '5122', '450', '6328', '6544', '300', '450'],
    ];
    for (const [j, values] of columns.entries()) {
      await goTo(page, `${'ABC'[j]}4`);
      for (const v of values) {
        await page.keyboard.type(v);
        await page.keyboard.press('Enter');
      }
    }
    await typeIn(page, 'A1', 'Tipo');
    await typeIn(page, 'A2', 'Alimentos');
    await typeIn(page, 'B1', 'Ventas');
    await typeIn(page, 'B2', '>6000');
    await expect(cell(page, 'C10')).toHaveText('450');
    const dataMenu = async (item: string | RegExp) => {
      await menu(page, 'Datos').click();
      await page.getByRole('menuitem', { name: item, exact: typeof item === 'string' }).click();
    };
    const toast = (text: string) => page.getByRole('status').filter({ hasText: text });
    const records = page.locator('.rc-sheet-status__filter');

    // Datos → Filtro avanzado desde una celda de la lista: el cuadro ya trae su rango.
    await goTo(page, 'B6');
    await dataMenu('Filtro avanzado');
    let dialog = page.getByRole('dialog', { name: 'Filtro avanzado' });
    await expect(dialog.getByLabel('Rango de la lista')).toHaveValue('$A$4:$C$10');
    await expect(dialog.getByLabel('Filtrar la lista en el mismo lugar')).toBeChecked();
    await dialog.getByLabel('Rango de criterios').fill('A1:B2');
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(toast('Filtro avanzado: 2 de 6 registros.')).toBeVisible();
    await expect(cell(page, 'A5')).toHaveCount(0); // Bebidas, oculta
    await expect(cell(page, 'B7')).toHaveText('Buchanan');
    await expect(cell(page, 'B8')).toHaveText('Davolio');
    await expect(cell(page, 'A10')).toHaveCount(0);
    await expect(page.getByRole('button', { name: /^Filtro de «/ })).toHaveCount(0); // sin botones, como en Excel
    await expect(records).toHaveText('2 de 6 registros');

    // Cambiar los criterios no vuelve a filtrar hasta «Volver a aplicar».
    await typeIn(page, 'A2', 'Bebidas');
    await typeIn(page, 'B2', '>5000');
    await expect(cell(page, 'A5')).toHaveCount(0);
    await dataMenu('Volver a aplicar');
    await expect(toast('Se volvió a aplicar el filtro: 1 de 6 registros.')).toBeVisible();
    await expect(cell(page, 'B5')).toHaveText('Suyama');
    await expect(cell(page, 'B7')).toHaveCount(0);

    // Borrar lo quita (se ve todo); deshacer lo devuelve.
    await dataMenu('Borrar filtro');
    await expect(toast('Se quitó el filtro avanzado: se ven todas las filas.')).toBeVisible();
    await expect(cell(page, 'B7')).toHaveText('Buchanan');
    await expect(records).toHaveCount(0);
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'B7')).toHaveCount(0);
    await expect(records).toHaveText('1 de 6 registros');

    // Copiar a otro lugar: solo valores y formato de las filas que pasan, con sus títulos.
    await goTo(page, 'A4');
    await dataMenu('Filtro avanzado');
    dialog = page.getByRole('dialog', { name: 'Filtro avanzado' });
    await expect(dialog.getByLabel('Rango de criterios')).toHaveValue('$A$1:$B$2'); // los del filtro que ya hay
    await dialog.getByLabel('Copiar a otro lugar').check();
    await dialog.getByLabel('Copiar a', { exact: true }).fill('E4');
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(toast('Se copiaron 1 de 6 registros a E4:G5.')).toBeVisible();
    await expect(cell(page, 'E4')).toHaveText('Tipo');
    await expect(cell(page, 'F5')).toHaveText('Suyama');
    await expect(cell(page, 'G5')).toHaveText('5122');

    // Otra vez al mismo lugar, ahora con dos registros: hay datos en el destino → pide confirmar.
    await typeIn(page, 'A2', 'Alimentos');
    await typeIn(page, 'B2', '>6000');
    await goTo(page, 'A4');
    await dataMenu('Filtro avanzado');
    dialog = page.getByRole('dialog', { name: 'Filtro avanzado' });
    await dialog.getByLabel('Copiar a otro lugar').check();
    await dialog.getByLabel('Copiar a', { exact: true }).fill('E4');
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog.getByRole('alert')).toContainText('El destino tiene datos que se reemplazarán');
    await dialog.getByRole('button', { name: 'Reemplazar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(toast('Se copiaron 2 de 6 registros a E4:G6.')).toBeVisible();
    await expect(cell(page, 'F5')).toHaveText('Buchanan');
    await expect(cell(page, 'G5')).toHaveText('6328'); // reemplazó al 5122 (la fila 6 la oculta el filtro de la lista)

    // Al recargar sigue el filtro avanzado (sin botones) y lo copiado.
    await page.reload();
    await expect(cell(page, 'B5')).toHaveText('Suyama');
    await expect(cell(page, 'B7')).toHaveCount(0);
    await expect(page.getByRole('button', { name: /^Filtro de «/ })).toHaveCount(0);
    await goTo(page, 'G5'); // en el teléfono la columna G queda fuera de la vista al abrir
    await expect(cell(page, 'G5')).toHaveText('6328');
    expect(errors).toEqual([]);
  });

  test('cell styles: the gallery from Home, Good keeps the number format, Comma and Percent, the active style, undo and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Ventas');
    await typeIn(page, 'A2', '1234.5');
    await typeIn(page, 'A3', '0.25');
    await typeIn(page, 'A4', 'Resumen');
    const gallery = page.getByRole('dialog', { name: 'Estilos de celda' });
    const pick = async (ref: string, name: string) => {
      await goTo(page, ref);
      await menu(page, 'Inicio').click();
      await page.getByRole('menuitem', { name: 'Estilos de celda', exact: true }).click();
      await expect(gallery).toBeVisible();
      await gallery.getByRole('button', { name, exact: true }).click();
      await expect(gallery).toHaveCount(0);
    };

    // «Bueno» cambia la fuente y el relleno (quita la negrita), pero no la alineación.
    await goTo(page, 'A1');
    await page.getByRole('button', { name: 'Negrita' }).click();
    await expect(cell(page, 'A1')).toHaveCSS('font-weight', '700');
    await page.getByRole('button', { name: 'Centrar', exact: true }).click();
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Estilos de celda', exact: true }).click();
    await expect(gallery.getByRole('group', { name: 'Bueno, malo y neutral' }).getByRole('button')).toHaveCount(4);
    await expect(gallery.getByRole('button', { name: 'Normal', exact: true })).toHaveAttribute('aria-pressed', 'true');
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await gallery.getByRole('button', { name: 'Bueno', exact: true }).click();
    await expect(cell(page, 'A1')).toHaveCSS('background-color', 'rgb(198, 239, 206)');
    await expect(cell(page, 'A1')).toHaveCSS('color', 'rgb(0, 97, 0)');
    await expect(cell(page, 'A1')).toHaveCSS('font-weight', '400');
    await expect(cell(page, 'A1')).toHaveCSS('justify-content', 'center');

    // Formato de número: «Millares» y «Porcentaje» cambian solo el número.
    await pick('A2', 'Millares');
    await expect(cell(page, 'A2')).toContainText('1,234.50');
    await pick('A3', 'Porcentaje');
    await expect(cell(page, 'A3')).toHaveText('25%');
    // «Título» en la hoja oscura: su gris azulado se aclara para leerse (la celda guarda el color de Excel).
    const plain = await cell(page, 'A4').evaluate((e) => getComputedStyle(e).color);
    await pick('A4', 'Título');
    await expect(cell(page, 'A4')).not.toHaveCSS('color', plain);
    await expect(cell(page, 'A4')).not.toHaveCSS('color', 'rgb(68, 84, 106)');
    // Como en Excel, la fila crece para que quepa la letra más grande (y deshacer la devuelve).
    const height = (ref: string) => cell(page, ref).evaluate((e) => e.getBoundingClientRect().height);
    const normal = await height('A3');
    await expect.poll(() => height('A4')).toBeGreaterThan(normal * 1.4);
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();

    // Deshacer devuelve el formato anterior.
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A4')).toHaveCSS('color', plain);
    await expect.poll(() => height('A4')).toBe(normal);
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A3')).toHaveText('0.25');

    // La galería marca el estilo de la celda activa y, al recargar, todo sigue.
    await page.reload();
    await expect(cell(page, 'A1')).toHaveCSS('background-color', 'rgb(198, 239, 206)');
    await expect(cell(page, 'A2')).toContainText('1,234.50');
    await expect(cell(page, 'A3')).toHaveText('0.25');
    await goTo(page, 'A1');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Estilos de celda', exact: true }).click();
    await expect(gallery.getByRole('button', { name: 'Bueno', exact: true })).toHaveAttribute('aria-pressed', 'true');
    await page.keyboard.press('Escape');
    await expect(gallery).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('hyperlinks: Ctrl+K inserts a web link with its tip, a place in the workbook followed with the card, Ctrl+click and Alt+Enter, edit, remove, undo and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Sitio');
    const dialog = page.getByRole('dialog', { name: 'Insertar hipervínculo' });
    const card = page.getByRole('group', { name: 'Hipervínculo de la celda' });

    // Ctrl+K, como Excel: el texto de la celda ya está y «www» se vuelve una página segura (https).
    await goTo(page, 'A1');
    await page.keyboard.press('Control+k');
    await expect(dialog).toBeVisible();
    await expect(dialog.getByLabel('Texto que se muestra')).toHaveValue('Sitio');
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByLabel('Dirección', { exact: true }).fill('javascript:alert(1)');
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog.getByRole('alert')).toContainText('no se puede abrir de forma segura');
    await dialog.getByLabel('Dirección', { exact: true }).fill('www.ejemplo.com');
    await dialog.getByLabel('Información en pantalla').fill('Abrir el sitio');
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(cell(page, 'A1')).toHaveText('Sitio');
    await expect(cell(page, 'A1')).toHaveCSS('text-decoration-line', 'underline');
    // La tarjeta bajo la celda: abre la página en otra pestaña (sin darle acceso a esta) y muestra la información.
    const go = card.getByRole('link', { name: 'https://www.ejemplo.com' });
    await expect(go).toHaveAttribute('href', 'https://www.ejemplo.com');
    await expect(go).toHaveAttribute('target', '_blank');
    await expect(go).toHaveAttribute('rel', 'noopener noreferrer');
    await expect(card).toContainText('Abrir el sitio');

    // Un lugar de este libro, desde Insertar → Hipervínculo en una celda vacía: la celda muestra el lugar.
    await goTo(page, 'A2');
    await expect(card).toHaveCount(0);
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: /^Hipervínculo/ }).click();
    await expect(dialog).toBeVisible();
    await dialog.getByRole('radio', { name: 'Lugar de este libro' }).check();
    await dialog.getByLabel('Referencia de celda').fill('c5');
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(cell(page, 'A2')).toHaveText("'Hoja 1'!C5");
    await card.getByRole('button', { name: "'Hoja 1'!C5" }).click();
    await expect(nameBox(page)).toHaveValue('C5');
    // Ctrl+clic en la celda y Alt+Intro también siguen el vínculo.
    await cell(page, 'A2').click({ modifiers: ['ControlOrMeta'] });
    await expect(nameBox(page)).toHaveValue('C5');
    await goTo(page, 'A2');
    await page.keyboard.press('Alt+Enter');
    await expect(nameBox(page)).toHaveValue('C5');

    // Modificar desde la tarjeta: el cuadro trae lo que la celda tiene.
    await goTo(page, 'A1');
    await card.getByRole('button', { name: 'Modificar hipervínculo' }).click();
    const edit = page.getByRole('dialog', { name: 'Modificar hipervínculo' });
    await expect(edit.getByLabel('Dirección', { exact: true })).toHaveValue('https://www.ejemplo.com');
    await edit.getByLabel('Dirección', { exact: true }).fill('https://ejemplo.com/precios');
    await edit.getByRole('button', { name: 'Aceptar' }).click();
    await expect(edit).toHaveCount(0);
    await expect(card.getByRole('link', { name: 'https://ejemplo.com/precios' })).toBeVisible();
    await expect(cell(page, 'A1')).toHaveText('Sitio');

    // Quitar: la celda conserva su texto pero deja de verse como vínculo; deshacer lo devuelve.
    await card.getByRole('button', { name: 'Quitar hipervínculo' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Se quitó el hipervínculo de A1.' })).toBeVisible();
    await expect(card).toHaveCount(0);
    await expect(cell(page, 'A1')).toHaveText('Sitio');
    await expect(cell(page, 'A1')).not.toHaveCSS('text-decoration-line', 'underline');
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(card.getByRole('link', { name: 'https://ejemplo.com/precios' })).toBeVisible();
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();

    // Al recargar, los dos vínculos siguen.
    await page.reload();
    await goTo(page, 'A1');
    await expect(card.getByRole('link', { name: 'https://ejemplo.com/precios' })).toBeVisible();
    await goTo(page, 'A2');
    await expect(card.getByRole('button', { name: "'Hoja 1'!C5" })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('group and subtotals: Subtotal from one cell, level buttons, collapse and expand, group columns with Alt+Shift+→, details, symbols, reload and remove all', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const rows = [['Región', 'Vendedor', 'Monto'], ['Norte', 'Ana', '10'], ['Norte', 'Beto', '20'], ['Sur', 'Ana', '5'], ['Sur', 'Caro', '7'], ['Este', 'Beto', '1']];
    for (const [i, line] of rows.entries()) {
      for (const [j, text] of line.entries()) await typeIn(page, `${'ABC'[j]}${i + 1}`, text);
    }
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();

    // Datos → Subtotales desde una sola celda: la lista es la región que la rodea; propone Región, Suma y Monto.
    await goTo(page, 'B3');
    await menu(page, 'Datos').click();
    await page.getByRole('menuitem', { name: 'Subtotales…' }).click();
    const dialog = page.getByRole('dialog', { name: 'Subtotales' });
    await expect(dialog).toContainText('Lista: A1:C6');
    await expect(dialog.getByLabel('Para cada cambio en:')).toHaveValue('0');
    await expect(dialog.getByLabel('Usar función:')).toHaveValue('9');
    await expect(dialog.getByRole('group', { name: 'Agregar subtotal a:' }).getByLabel('Monto')).toBeChecked();
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole('status').filter({ hasText: 'Listo: 3 grupos con subtotal en A1:C10.' })).toBeVisible();
    await expect(cell(page, 'A4')).toHaveText('Total Norte');
    await expect(cell(page, 'A4')).toHaveCSS('font-weight', '700');
    await expect(cell(page, 'C4')).toHaveText('30');
    await expect(cell(page, 'A10')).toHaveText('Total general');
    await expect(cell(page, 'C10')).toHaveText('43');
    await goTo(page, 'C7');
    await expect(page.getByRole('textbox', { name: 'Barra de fórmulas' })).toHaveValue('=SUBTOTALES(9,C5:C6)');

    // El margen del esquema: el nivel 2 deja solo los subtotales; el «+» de un grupo lo vuelve a abrir.
    const rowsOutline = page.getByRole('group', { name: 'Esquema de las filas' });
    await expect(rowsOutline).toBeVisible();
    await page.getByRole('button', { name: 'Mostrar las filas hasta el nivel 2' }).click();
    await expect(cell(page, 'A2')).toHaveCount(0);
    await expect(cell(page, 'A5')).toHaveCount(0);
    await expect(cell(page, 'A4')).toHaveText('Total Norte');
    await rowsOutline.getByRole('button', { name: 'Expandir las filas 2 a 3' }).click();
    await expect(cell(page, 'A2')).toHaveText('Norte');
    await expect(cell(page, 'A5')).toHaveCount(0);
    // Datos → Ocultar detalle desde una fila de resumen contrae su grupo; Mostrar detalle lo abre.
    await goTo(page, 'A4');
    await menu(page, 'Datos').click();
    await page.getByRole('menuitem', { name: 'Ocultar detalle' }).click();
    await expect(cell(page, 'A2')).toHaveCount(0);
    await menu(page, 'Datos').click();
    await page.getByRole('menuitem', { name: 'Mostrar detalle' }).click();
    await expect(cell(page, 'A2')).toHaveText('Norte');
    await page.getByRole('button', { name: 'Mostrar las filas hasta el nivel 3' }).click();
    await expect(cell(page, 'A5')).toHaveText('Sur');

    // Alt+Shift+→ sin columnas completas pregunta (como Excel); se agrupa la columna B y se contrae con su «−».
    await goTo(page, 'B2');
    await page.keyboard.press('Alt+Shift+ArrowRight');
    const group = page.getByRole('dialog', { name: 'Agrupar' });
    await group.getByLabel('Columnas').check();
    await group.getByRole('button', { name: 'Aceptar' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Se agruparon las columnas B a B.' })).toBeVisible();
    const colsOutline = page.getByRole('group', { name: 'Esquema de las columnas' });
    await colsOutline.getByRole('button', { name: 'Contraer las columnas B a B' }).click();
    await expect(cell(page, 'B2')).toHaveCount(0);
    await expect(colsOutline.getByRole('button', { name: 'Expandir las columnas B a B' })).toBeVisible();

    // Ctrl+8 oculta y muestra los símbolos del esquema (solo la vista).
    await goTo(page, 'A2');
    await page.keyboard.press('Control+8');
    await expect(rowsOutline).toHaveCount(0);
    await page.keyboard.press('Control+8');
    await expect(rowsOutline).toBeVisible();

    // Al recargar sigue todo: los subtotales, los grupos y la columna contraída.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A10')).toHaveText('Total general');
    await expect(cell(page, 'B2')).toHaveCount(0);
    await page.getByRole('group', { name: 'Esquema de las columnas' }).getByRole('button', { name: 'Expandir las columnas B a B' }).click();
    await expect(cell(page, 'B2')).toHaveText('Ana');

    // «Quitar todos» deja la lista como estaba y sin esquema de filas; deshacer devuelve los subtotales.
    await goTo(page, 'A2');
    await menu(page, 'Datos').click();
    await page.getByRole('menuitem', { name: 'Subtotales…' }).click();
    await expect(dialog).toContainText('Lista: A1:C10');
    await dialog.getByRole('button', { name: 'Quitar todos' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Se quitaron los subtotales de A1:C6.' })).toBeVisible();
    await expect(cell(page, 'A4')).toHaveText('Sur');
    await expect(cell(page, 'A7')).toHaveText('');
    await expect(page.getByRole('group', { name: 'Esquema de las filas' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A4')).toHaveText('Total Norte');
    await expect(page.getByRole('group', { name: 'Esquema de las filas' })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('evaluate formula step by step (step in and out) and the watch window: add, live value, go, reload, delete and undo', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', '5');
    await typeIn(page, 'A2', '=A1*2');
    await typeIn(page, 'B1', '=A2+1');
    await expect(cell(page, 'B1')).toHaveText('11');

    // Fórmulas → Evaluar fórmula: lo subrayado se calcula; se entra en A2 (tiene fórmula) y se sale con su valor.
    await goTo(page, 'B1');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Evaluar fórmula' }).click();
    const dialog = page.getByRole('dialog', { name: 'Evaluar fórmula' });
    await expect(dialog).toContainText("'Hoja 1'!$B$1");
    const box = dialog.locator('.rc-sheet-eval__text');
    await expect(box).toHaveText(['=A2+1']);
    await expect(dialog.locator('.rc-sheet-eval__mark')).toHaveText('A2');
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByRole('button', { name: 'Paso a paso para entrar' }).click();
    await expect(dialog).toContainText("'Hoja 1'!$A$2");
    await expect(box).toHaveText(['=A2+1', '=A1*2']);
    await dialog.getByRole('button', { name: 'Evaluar' }).click();
    await expect(box.nth(1)).toHaveText('=5*2');
    await dialog.getByRole('button', { name: 'Paso a paso para salir' }).click();
    await expect(box).toHaveText(['=10+1']);
    await dialog.getByRole('button', { name: 'Evaluar' }).click();
    await expect(box).toHaveText(['11']);
    await expect(dialog.getByRole('button', { name: 'Reiniciar' })).toBeVisible();
    await dialog.getByRole('button', { name: 'Cerrar' }).last().click();
    await expect(dialog).toHaveCount(0);
    await goTo(page, 'A1');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitem', { name: 'Evaluar fórmula' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'La celda activa no tiene una fórmula.' })).toBeVisible();

    // Fórmulas → Ventana de inspección: se vigila A2 y su valor sigue a los cambios.
    await goTo(page, 'A2');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitemcheckbox', { name: 'Ventana de inspección' }).click();
    const panel = page.getByRole('dialog', { name: 'Ventana de inspección' });
    await expect(panel).toContainText('No hay celdas inspeccionadas.');
    await panel.getByRole('button', { name: 'Agregar inspección' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Se agregó 1 inspección.' })).toBeVisible();
    const row = panel.getByRole('row').filter({ hasText: '=A1*2' });
    await expect(row.getByRole('cell')).toHaveText(['', 'Hoja 1', '', 'A2', '10', '=A1*2']);
    const axePanel = await new AxeBuilder({ page }).include('.rc-sheet-watch').analyze();
    expect(axePanel.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await typeIn(page, 'A1', '7');
    await expect(row.getByRole('cell').nth(4)).toHaveText('14');
    await goTo(page, 'D9');
    await row.getByRole('button', { name: 'Ir a Hoja 1!A2' }).click();
    await expect(nameBox(page)).toHaveValue('A2');

    // Es del libro: al recargar sigue ahí. Eliminar y deshacer.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'B1')).toHaveText('15');
    await menu(page, 'Fórmulas').click();
    await page.getByRole('menuitemcheckbox', { name: 'Ventana de inspección' }).click();
    await expect(row.getByRole('cell').nth(4)).toHaveText('14');
    await row.getByRole('checkbox', { name: 'Hoja 1!A2' }).check();
    await panel.getByRole('button', { name: 'Eliminar inspección' }).click();
    await expect(panel).toContainText('No hay celdas inspeccionadas.');
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(row.getByRole('cell').nth(4)).toHaveText('14');
    await panel.getByRole('button', { name: 'Cerrar' }).click();
    await expect(panel).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('drawing objects: draw a shape and type in it, a text box, an icon and a picture, move, selection pane, group, align, format, delete, undo, reload and select objects', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await expect(cell(page, 'A1')).toBeVisible();
    const obj = (name: string) => page.locator(`.rc-draw__item[data-object="${name}"]`);
    const leftOf = async (name: string) => Number.parseFloat(await obj(name).evaluate((el) => (el as HTMLElement).style.left));
    const topOf = async (name: string) => Number.parseFloat(await obj(name).evaluate((el) => (el as HTMLElement).style.top));
    const axeOk = async (selector: string) => {
      const r = await new AxeBuilder({ page }).include(selector).analyze();
      expect(r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    };

    // Insertar → Formas: la galería y, con un rectángulo elegido, se dibuja arrastrando en la hoja.
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Formas', exact: true }).click();
    const gallery = page.getByRole('dialog', { name: 'Formas' });
    await expect(gallery.getByRole('button', { name: 'Elipse' })).toBeVisible();
    await axeOk('[role="dialog"]');
    await gallery.getByRole('button', { name: 'Rectángulo', exact: true }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Arrastra en la hoja para dibujar la forma' })).toBeVisible();
    const from = (await cell(page, 'B2').boundingBox())!;
    const to = (await cell(page, 'C5').boundingBox())!;
    await page.mouse.move(from.x + 2, from.y + 2);
    await page.mouse.down();
    await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 4 });
    await page.mouse.up();
    await expect(obj('Rectángulo 1')).toBeVisible();
    await expect(obj('Rectángulo 1')).toHaveClass(/is-selected/);
    // Con la forma elegida aparece la pestaña «Formato de forma»; al escribir, el texto va a la forma.
    await expect(menu(page, 'Formato de forma')).toBeVisible();
    await page.keyboard.type('Hola');
    await page.keyboard.press('Escape');
    await expect(obj('Rectángulo 1').locator('.rc-draw__text')).toHaveText('Hola');
    await expect(page.getByRole('grid')).toBeFocused();
    // Mayús+→ mueve 10 px cada vez; se guarda al dejar de presionar.
    const left0 = await leftOf('Rectángulo 1');
    for (let i = 0; i < 3; i++) await page.keyboard.press('Shift+ArrowRight');
    await expect.poll(() => leftOf('Rectángulo 1')).toBeCloseTo(left0 + 30, 0);
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();

    // Insertar → Cuadro de texto: Intro lo pone en la celda activa y se escribe en él.
    await goTo(page, 'F2');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Cuadro de texto' }).click();
    await expect(page.getByRole('grid')).toBeFocused();
    await page.keyboard.press('Enter');
    const editor = page.getByRole('textbox', { name: 'CuadroTexto 1' });
    await expect(editor).toBeFocused();
    await page.keyboard.type('Nota');
    await page.keyboard.press('Escape');
    await expect(obj('CuadroTexto 1').locator('.rc-draw__text')).toHaveText('Nota');

    // Insertar → Íconos: con búsqueda.
    await goTo(page, 'B8');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Íconos' }).click();
    const icons = page.getByRole('dialog', { name: 'Íconos' });
    await icons.getByLabel('Buscar íconos').fill('estrella');
    await expect(icons.locator('.rc-draw-gallery__item')).toHaveCount(1);
    await axeOk('[role="dialog"]');
    await icons.getByRole('button', { name: 'Estrella' }).click();
    await expect(obj('Gráfico 1')).toBeVisible();

    // Insertar → Imagen: se elige un archivo del dispositivo; el servidor lo revisa y lo guarda en el libro.
    await goTo(page, 'E8');
    const chooser = page.waitForEvent('filechooser');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Imagen', exact: true }).click();
    await (await chooser).setFiles({
      name: 'logo.png', mimeType: 'image/png',
      buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAACgAAAAUCAYAAAD/Rn+7AAAAM0lEQVR4nO3OMREAAAjEMOS8fxW4AhVcGTpkT3UynxUdMGiQDhg0SAcMGqQDBg3SAYPXFvmhiDuatJ1wAAAAAElFTkSuQmCC', 'base64'),
    });
    await expect(obj('Imagen 1')).toBeVisible();
    await expect.poll(() => obj('Imagen 1').locator('img').evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBe(40);
    await axeOk('.rc-grid-wrap');

    // Panel de selección: del de más arriba al de más abajo; ocultar y mostrar.
    await menu(page, 'Diseño de página').click();
    await page.getByRole('menuitemcheckbox', { name: 'Panel de selección' }).click();
    const pane = page.getByRole('dialog', { name: 'Selección' });
    const rows = pane.locator('.rc-draw-pane__name');
    await expect(rows).toHaveText(['Imagen 1', 'Gráfico 1', 'CuadroTexto 1', 'Rectángulo 1']);
    await axeOk('.rc-draw-panel');
    await pane.getByRole('button', { name: 'Ocultar Gráfico 1' }).click();
    await expect(obj('Gráfico 1')).toHaveCount(0);
    await pane.getByRole('button', { name: 'Mostrar Gráfico 1' }).click();
    await expect(obj('Gráfico 1')).toBeVisible();

    // Agrupar dos objetos: al elegir uno se eligen los dos. Después se desagrupan.
    await pane.getByRole('button', { name: 'Rectángulo 1', exact: true }).click();
    await pane.getByRole('button', { name: 'CuadroTexto 1', exact: true }).click({ modifiers: ['ControlOrMeta'] });
    await expect(page.locator('.rc-draw__item.is-selected')).toHaveCount(2);
    await menu(page, 'Diseño de página').click();
    await page.getByRole('menuitem', { name: 'Agrupar objetos', exact: true }).click();
    await expect(pane.locator('.rc-draw-pane__row.is-grouped')).toHaveCount(2);
    await pane.getByRole('button', { name: 'Imagen 1', exact: true }).click();
    await pane.getByRole('button', { name: 'Rectángulo 1', exact: true }).click();
    await expect(page.locator('.rc-draw__item.is-selected')).toHaveCount(2);

    // Alinear arriba (desde el panel Formato) y desagrupar.
    await menu(page, 'Formato de forma').click();
    await page.getByRole('menuitem', { name: 'Alinear objetos' }).click();
    const format = page.getByRole('dialog', { name: 'Formato' });
    await format.getByRole('button', { name: 'Alinear arriba' }).click();
    await expect.poll(async () => (await topOf('Rectángulo 1')) === (await topOf('CuadroTexto 1'))).toBe(true);
    await format.getByRole('button', { name: 'Desagrupar objetos' }).click();
    await expect(page.locator('.rc-draw-pane__row.is-grouped')).toHaveCount(0);
    await format.getByRole('button', { name: 'Cerrar' }).click();
    await expect(format).toHaveCount(0);

    // Formato de un objeto: relleno y texto alternativo.
    await obj('Rectángulo 1').click();
    await expect(page.locator('.rc-draw__item.is-selected')).toHaveCount(1);
    await menu(page, 'Formato de forma').click();
    await page.getByRole('menuitem', { name: 'Formato del objeto' }).click();
    const one = page.getByRole('dialog', { name: 'Formato de Rectángulo 1' });
    await one.getByLabel('Relleno', { exact: true }).fill('#c00000');
    await expect(obj('Rectángulo 1').locator('path').first()).toHaveAttribute('fill', '#C00000');
    await one.getByLabel('Texto alternativo').fill('Caja roja');
    await one.getByLabel('Texto alternativo').press('Tab');
    await axeOk('.rc-draw-panel');
    await one.getByRole('button', { name: 'Cerrar' }).click();

    // Eliminar y deshacer.
    await obj('Gráfico 1').click();
    await menu(page, 'Formato de forma').click();
    await page.getByRole('menuitem', { name: 'Eliminar objeto' }).click();
    await expect(obj('Gráfico 1')).toHaveCount(0);
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(obj('Gráfico 1')).toBeVisible();

    // Todo es del libro: al recargar sigue igual.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(obj('Rectángulo 1').locator('.rc-draw__text')).toHaveText('Hola');
    await expect(obj('Rectángulo 1').locator('path').first()).toHaveAttribute('fill', '#C00000');
    await expect(obj('CuadroTexto 1').locator('.rc-draw__text')).toHaveText('Nota');
    await expect(page.locator('.rc-draw__item')).toHaveCount(4);

    // Inicio → Seleccionar objetos: un rectángulo alrededor elige lo que queda dentro.
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitemcheckbox', { name: 'Seleccionar objetos' }).click();
    const r = (await obj('Rectángulo 1').boundingBox())!;
    await page.mouse.move(r.x - 6, r.y - 6);
    await page.mouse.down();
    await page.mouse.move(r.x + r.width + 6, r.y + r.height + 6, { steps: 4 });
    await page.mouse.up();
    await expect(page.locator('.rc-draw__item.is-selected')).toHaveCount(1);
    await expect(obj('Rectángulo 1')).toHaveClass(/is-selected/);
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await expect(page.locator('.rc-draw__item.is-selected')).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('charts: insert from one cell with the recommended chart, live values, rows that grow the range, change type, format with a trendline, switch row/column, save as picture, undo and reload', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await expect(cell(page, 'A1')).toBeVisible();
    const rows = [['Mes', 'Ventas', 'Costos'], ['Ene', '100', '60'], ['Feb', '140', '70'], ['Mar', '90', '50'], ['Abr', '160', '80']];
    for (const [i, row] of rows.entries()) {
      for (const [j, v] of row.entries()) await typeIn(page, `${'ABC'[j]}${i + 1}`, v);
    }
    const chart = page.locator('.rc-draw__item[data-object="Gráfico 1"]');
    const svg = chart.locator('svg[data-chart]');
    const bar = (title: string) => chart.locator('title', { hasText: title });

    // Insertar → Gráfico desde una celda: toma el bloque de datos y recomienda columnas agrupadas.
    await goTo(page, 'B3');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Gráfico', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Insertar gráfico' });
    await expect(dialog.getByRole('tab', { name: 'Gráficos recomendados' })).toHaveAttribute('aria-selected', 'true');
    await expect(dialog.getByRole('button', { name: 'Columna agrupada' })).toHaveAttribute('aria-pressed', 'true');
    const preview = dialog.getByRole('figure', { name: 'Vista previa' });
    await expect(preview).toHaveAttribute('aria-busy', 'false');
    await expect(preview.locator('title', { hasText: 'Ventas · Feb: 140' })).toHaveCount(1);
    const r = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    // Todos los gráficos: los que todavía no se dibujan dicen «Próximamente».
    await dialog.getByRole('tab', { name: 'Todos los gráficos' }).click();
    await expect(dialog.getByRole('button', { name: /Superficie/ })).toBeDisabled();
    await expect(dialog.getByRole('button', { name: /Superficie/ })).toContainText('Próximamente');
    await dialog.getByRole('button', { name: 'Aplicar' }).click();
    await expect(chart).toBeVisible();
    await expect(chart).toHaveClass(/is-selected/);
    await expect(svg).toHaveAttribute('data-chart', 'column');
    await expect(bar('Costos · Abr: 80')).toHaveCount(1);
    await expect(chart.locator('.rc-chart__legend')).toContainText('Ventas');
    await expect(chart.locator('.rc-chart__legend')).toContainText('Costos');
    await expect(menu(page, 'Diseño de gráfico')).toBeVisible();
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();

    // Los valores vienen de las celdas: al cambiar una, el gráfico cambia.
    await typeIn(page, 'B2', '300');
    await expect(bar('Ventas · Ene: 300')).toHaveCount(1);
    // Una fila insertada dentro de los datos agranda el rango de las series (como Excel).
    await goTo(page, 'A4');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Insertar fila arriba' }).click();
    await typeIn(page, 'A4', 'Feb½');
    await typeIn(page, 'B4', '120');
    await expect(bar('Ventas · Feb½: 120')).toHaveCount(1);

    // Diseño de gráfico → Seleccionar datos: el rango creció con la fila.
    await chart.click();
    await menu(page, 'Diseño de gráfico').click();
    await page.getByRole('menuitem', { name: 'Seleccionar datos' }).click();
    const data = page.getByRole('dialog', { name: 'Seleccionar origen de datos' });
    await expect(data.getByLabel('Rango de datos del gráfico')).toHaveValue(/\$A\$1:\$C\$6$/);
    await expect(data.getByLabel('Valores de la serie')).toHaveValue(/\$B\$2:\$B\$6$/);
    await data.getByRole('button', { name: 'Cancelar' }).click();

    // Cambiar tipo de gráfico → Línea con marcadores; deshacer vuelve a columnas.
    await chart.click();
    await menu(page, 'Diseño de gráfico').click();
    await page.getByRole('menuitem', { name: 'Cambiar tipo de gráfico' }).click();
    const types = page.getByRole('dialog', { name: 'Cambiar tipo de gráfico' });
    await types.getByRole('button', { name: 'Línea', exact: true }).click();
    await types.getByRole('button', { name: 'Línea con marcadores' }).click();
    await types.getByRole('button', { name: 'Aplicar' }).click();
    await expect(svg).toHaveAttribute('data-chart', 'line');
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.keyboard.press('Control+z');
    await expect(svg).toHaveAttribute('data-chart', 'column');

    // Agregar elemento de gráfico: el panel Formato con el título y una línea de tendencia con su ecuación.
    await chart.click();
    await menu(page, 'Diseño de gráfico').click();
    await page.getByRole('menuitem', { name: 'Agregar elemento de gráfico' }).click();
    const panel = page.getByRole('dialog', { name: 'Formato de Gráfico 1' });
    await panel.getByLabel('Texto del título').fill('Resultados');
    await panel.getByLabel('Texto del título').press('Enter');
    await expect(chart.locator('.rc-chart__title')).toHaveText('Resultados');
    await panel.getByLabel('Línea de tendencia').selectOption({ label: 'Lineal' });
    await expect(chart.locator('.rc-chart__legend')).toContainText('Lineal (Ventas)');
    await panel.getByLabel('Presentar la ecuación en el gráfico').check();
    await expect(chart.locator('[data-trend-label]').first()).toContainText('y =');
    await panel.getByRole('button', { name: 'Cerrar' }).click();

    // Cambiar entre filas y columnas: una serie por mes.
    await chart.click();
    await menu(page, 'Diseño de gráfico').click();
    await page.getByRole('menuitem', { name: 'Cambiar entre filas y columnas' }).click();
    await expect(chart.locator('.rc-chart__legend')).toContainText('Abr');
    await expect(bar('Abr · Costos: 80')).toHaveCount(1);
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();

    // Guardar como imagen: un PNG con el nombre del gráfico.
    await chart.click();
    await menu(page, 'Diseño de gráfico').click();
    const download = page.waitForEvent('download');
    await page.getByRole('menuitem', { name: 'Guardar como imagen' }).click();
    const png = await download;
    expect(png.suggestedFilename()).toBe('Gráfico 1.png');
    const bytes = await readFile((await png.path())!);
    expect(bytes.subarray(1, 4).toString()).toBe('PNG');

    // Se queda al recargar; Supr lo elimina y Ctrl+Z lo devuelve.
    await page.reload();
    await expect(chart.locator('.rc-chart__title')).toHaveText('Resultados');
    await expect(bar('Abr · Costos: 80')).toHaveCount(1);
    await chart.click();
    await page.keyboard.press('Delete');
    await expect(chart).toHaveCount(0);
    await page.keyboard.press('Control+z');
    await expect(chart).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('pivot tables: create on a new sheet, the field list, protected cells, refresh, collapse with the button, filter a field, tabular layout, undo, reload and delete', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await expect(cell(page, 'A1')).toBeVisible();
    const rows = [['Región', 'Producto', 'Ventas'], ['Norte', 'A', '10'], ['Norte', 'B', '20'], ['Sur', 'A', '5'], ['Sur', 'B', '7']];
    for (const [i, row] of rows.entries()) {
      for (const [j, v] of row.entries()) await typeIn(page, `${'ABC'[j]}${i + 1}`, v);
    }
    const texts = async (refs: string[]) => Promise.all(refs.map((r) => cell(page, r).innerText()));

    // Insertar → Tabla dinámica desde una celda: propone el bloque de datos y una hoja nueva.
    await goTo(page, 'B3');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Tabla dinámica', exact: true }).click();
    const create = page.getByRole('dialog', { name: 'Crear tabla dinámica' });
    await expect(create.getByLabel('Seleccione una tabla o rango')).toHaveValue("='Hoja 1'!$A$1:$C$5");
    await expect(create.getByLabel('Nueva hoja de cálculo')).toBeChecked();
    let r = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await create.getByRole('button', { name: 'Aceptar' }).click();
    await expect(page.getByRole('tab', { name: 'Hoja 2' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('.rc-grid-pivotbox')).toContainText('TablaDinámica1');
    const pane = page.getByRole('dialog', { name: 'Campos de tabla dinámica' });
    await expect(pane).toBeVisible();
    r = await new AxeBuilder({ page }).include('.rc-sheet-pivot').analyze();
    expect(r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);

    // Lista de campos: el texto va a Filas y los números a Valores; la tabla dinámica se escribe en la hoja.
    await pane.getByRole('checkbox', { name: /Región/ }).click();
    await expect(pane.getByRole('checkbox', { name: /Región/ })).toBeChecked();
    await expect(cell(page, 'A4')).toHaveText('Norte');
    await pane.getByRole('checkbox', { name: /Ventas/ }).click();
    await expect(pane.getByRole('checkbox', { name: /Ventas/ })).toBeChecked();
    await expect(cell(page, 'B3')).toHaveText('Suma de Ventas');
    expect(await texts(['A3', 'A4', 'B4', 'A5', 'B5', 'A6', 'B6'])).toEqual(['Etiquetas de fila', 'Norte', '30', 'Sur', '12', 'Total general', '42']);
    await expect(pane.getByRole('region', { name: 'Valores' })).toContainText('Suma de Ventas');
    await pane.getByRole('button', { name: 'Cerrar' }).click();
    await expect(pane).toHaveCount(0);

    // Sus celdas no se escriben a mano.
    await typeIn(page, 'B4', '99');
    await expect(page.getByRole('alert').filter({ hasText: 'No se puede cambiar esa parte de una tabla dinámica' })).toBeVisible();
    await expect(cell(page, 'B4')).toHaveText('30');

    // Cambian los datos: «Actualizar» vuelve a leer el origen.
    await page.getByRole('tab', { name: 'Hoja 1' }).click();
    await typeIn(page, 'C2', '100');
    await page.getByRole('tab', { name: 'Hoja 2' }).click();
    await expect(cell(page, 'B4')).toHaveText('30');
    await goTo(page, 'A4');
    await menu(page, 'Analizar tabla dinámica').click();
    await page.getByRole('menuitem', { name: 'Actualizar', exact: true }).click();
    await expect(cell(page, 'B4')).toHaveText('120');
    await expect(cell(page, 'B6')).toHaveText('132');

    // Otro campo en filas: el «−» de Norte lo contrae (y se queda su subtotal).
    await menu(page, 'Analizar tabla dinámica').click();
    await page.getByRole('menuitemcheckbox', { name: 'Lista de campos' }).click();
    await pane.getByRole('checkbox', { name: /Producto/ }).click();
    await expect(pane.getByRole('checkbox', { name: /Producto/ })).toBeChecked();
    await expect(cell(page, 'A5')).toHaveText('A');
    await pane.getByRole('button', { name: 'Cerrar' }).click();
    await page.getByRole('button', { name: 'Contraer Norte' }).click();
    await expect(cell(page, 'A5')).toHaveText('Sur');
    await expect(page.getByRole('button', { name: 'Expandir Norte' })).toBeVisible();

    // El botón de «Etiquetas de fila» filtra un campo (se elige cuál): sin Sur.
    await page.getByRole('button', { name: 'Filtrar Filas' }).click();
    const filter = page.getByRole('dialog', { name: 'Filtrar Región' });
    await filter.getByRole('checkbox', { name: 'Sur' }).uncheck();
    await filter.getByRole('button', { name: 'Aceptar' }).click();
    await expect(cell(page, 'A5')).toHaveText('Total general');
    await expect(cell(page, 'B5')).toHaveText('120');
    await expect(page.getByRole('button', { name: 'Filtrar Filas (filtrado)' })).toBeVisible();

    // Diseño → formato tabular (cada campo en su columna); Ctrl+Z vuelve al compacto.
    await goTo(page, 'A4');
    await menu(page, 'Diseño de tabla dinámica').click();
    await page.getByRole('menuitemcheckbox', { name: 'Mostrar en formato tabular' }).click();
    await expect(cell(page, 'B3')).toHaveText('Producto');
    expect(await texts(['A3', 'C3'])).toEqual(['Región', 'Suma de Ventas']);
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'A3')).toHaveText('Etiquetas de fila');

    // Se queda al recargar; «Eliminar tabla dinámica» deja las celdas vacías y Ctrl+Z la devuelve.
    await page.reload();
    await page.getByRole('tab', { name: 'Hoja 2' }).click();
    await expect(cell(page, 'B5')).toHaveText('120');
    await goTo(page, 'B4');
    await menu(page, 'Analizar tabla dinámica').click();
    await page.getByRole('menuitem', { name: 'Eliminar tabla dinámica' }).click();
    await page.getByRole('dialog', { name: 'Confirmar' }).getByRole('button', { name: 'Confirmar' }).click();
    await expect(cell(page, 'A3')).toHaveText('');
    await expect(menu(page, 'Analizar tabla dinámica')).toHaveCount(0);
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'A3')).toHaveText('Etiquetas de fila');
    expect(errors).toEqual([]);
  });

  test('pivot charts: create one with a new pivot table, follow its fields, switch row/column, insert from inside a pivot, delete with it and undo', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await expect(cell(page, 'A1')).toBeVisible();
    const rows = [['Región', 'Producto', 'Ventas'], ['Norte', 'A', '10'], ['Norte', 'B', '20'], ['Sur', 'A', '5'], ['Sur', 'B', '7']];
    for (const [i, row] of rows.entries()) {
      for (const [j, v] of row.entries()) await typeIn(page, `${'ABC'[j]}${i + 1}`, v);
    }
    const chart = page.locator('.rc-draw__item[data-object="Gráfico 1"]');
    const bar = (title: string) => chart.locator('title', { hasText: title });

    // Insertar → Gráfico dinámico sobre los datos: una tabla dinámica nueva con su gráfico, vacío hasta tener valores.
    await goTo(page, 'B3');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Gráfico dinámico', exact: true }).click();
    const create = page.getByRole('dialog', { name: 'Crear gráfico dinámico' });
    await expect(create.getByLabel('Seleccione una tabla o rango')).toHaveValue("='Hoja 1'!$A$1:$C$5");
    await create.getByRole('button', { name: 'Aceptar' }).click();
    await expect(page.getByRole('tab', { name: 'Hoja 2' })).toHaveAttribute('aria-selected', 'true');
    await expect(chart).toBeVisible();
    await expect(chart).toContainText('Agrega un campo a los valores de la tabla dinámica');
    const pane = page.getByRole('dialog', { name: 'Campos de tabla dinámica' });
    await expect(pane).toBeVisible();

    // El gráfico dibuja lo que muestra la tabla dinámica y cambia con sus campos (sin subtotales ni totales).
    await pane.getByRole('checkbox', { name: /Región/ }).click();
    await expect(pane.getByRole('checkbox', { name: /Región/ })).toBeChecked();
    await pane.getByRole('checkbox', { name: /Ventas/ }).click();
    await expect(bar('Suma de Ventas · Norte: 30')).toHaveCount(1);
    await expect(bar('Suma de Ventas · Sur: 12')).toHaveCount(1);
    await pane.getByRole('checkbox', { name: /Producto/ }).click();
    await expect(bar('Suma de Ventas · Norte - B: 20')).toHaveCount(1);
    await expect(bar('Suma de Ventas · Norte: 30')).toHaveCount(0);
    await pane.getByRole('button', { name: 'Cerrar' }).click();

    // Cambiar entre filas y columnas cambia los campos de la tabla dinámica (como Excel); Ctrl+Z lo deshace.
    await chart.click();
    await menu(page, 'Diseño de gráfico').click();
    await page.getByRole('menuitem', { name: 'Cambiar entre filas y columnas' }).click();
    await expect(bar('Norte - B · Total: 20')).toHaveCount(1);
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.keyboard.press('Control+z');
    await expect(bar('Suma de Ventas · Norte - B: 20')).toHaveCount(1);
    // Seleccionar datos dice dónde se cambian sus datos.
    await chart.click();
    await menu(page, 'Diseño de gráfico').click();
    await page.getByRole('menuitem', { name: 'Seleccionar datos' }).click();
    await expect(page.getByText('Los datos de un gráfico dinámico vienen de su tabla dinámica (TablaDinámica1)', { exact: false })).toBeVisible();

    // Dentro de la tabla dinámica, «Analizar» → Gráfico dinámico: solo los tipos que admite (sin dispersión).
    await goTo(page, 'A4');
    await menu(page, 'Analizar tabla dinámica').click();
    await page.getByRole('menuitem', { name: 'Gráfico dinámico' }).click();
    const types = page.getByRole('dialog', { name: 'Insertar gráfico dinámico' });
    await expect(types.getByRole('button', { name: /Dispersión/ })).toHaveCount(0);
    await types.getByRole('button', { name: 'Circular' }).first().click();
    const preview = types.getByRole('figure', { name: 'Vista previa' });
    await expect(preview).toHaveAttribute('aria-busy', 'false');
    const r = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await types.getByRole('button', { name: 'Aplicar' }).click();
    const pie = page.locator('.rc-draw__item[data-object="Gráfico 2"]');
    await expect(pie.locator('svg[data-chart]')).toHaveAttribute('data-chart', 'pie');
    await expect(pie.locator('.rc-chart__legend')).toContainText('Sur - A');

    // Se queda al recargar; eliminar la tabla dinámica se lleva sus gráficos y Ctrl+Z los devuelve.
    await page.reload();
    await page.getByRole('tab', { name: 'Hoja 2' }).click();
    await expect(bar('Suma de Ventas · Norte - B: 20')).toHaveCount(1);
    await goTo(page, 'A4');
    await menu(page, 'Analizar tabla dinámica').click();
    await page.getByRole('menuitem', { name: 'Eliminar tabla dinámica' }).click();
    await page.getByRole('dialog', { name: 'Confirmar' }).getByRole('button', { name: 'Confirmar' }).click();
    await expect(chart).toHaveCount(0);
    await expect(pie).toHaveCount(0);
    await page.keyboard.press('Control+z');
    await expect(bar('Suma de Ventas · Norte - B: 20')).toHaveCount(1);
    await expect(pie).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('slicers: insert from a pivot table, click, Ctrl+click and multi-select, the accessible item list, clear, settings, undo, reload and a table slicer', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await expect(cell(page, 'A1')).toBeVisible();
    const rows = [['Región', 'Producto', 'Ventas'], ['Norte', 'A', '10'], ['Norte', 'B', '20'], ['Sur', 'A', '5'], ['Sur', 'B', '7']];
    for (const [i, row] of rows.entries()) {
      for (const [j, v] of row.entries()) await typeIn(page, `${'ABC'[j]}${i + 1}`, v);
    }
    const axe = async () => {
      const r = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
      expect(r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    };

    // Una tabla dinámica de ventas por región.
    await goTo(page, 'B3');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Tabla dinámica', exact: true }).click();
    await page.getByRole('dialog', { name: 'Crear tabla dinámica' }).getByRole('button', { name: 'Aceptar' }).click();
    const pane = page.getByRole('dialog', { name: 'Campos de tabla dinámica' });
    await pane.getByRole('checkbox', { name: /Región/ }).click();
    await expect(cell(page, 'A4')).toHaveText('Norte');
    await pane.getByRole('checkbox', { name: /Ventas/ }).click();
    await expect(cell(page, 'B6')).toHaveText('42');
    await pane.getByRole('button', { name: 'Cerrar' }).click();

    // Sin una tabla o tabla dinámica en la celda activa, dice dónde ponerla.
    await goTo(page, 'H20');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Segmentaciones', exact: true }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Coloca la celda activa dentro de una tabla o de una tabla dinámica.' })).toBeVisible();

    // Analizar tabla dinámica → Segmentaciones: una por campo (también de uno que no está en el informe).
    await goTo(page, 'A4');
    await menu(page, 'Analizar tabla dinámica').click();
    await page.getByRole('menuitem', { name: 'Segmentaciones', exact: true }).click();
    const insert = page.getByRole('dialog', { name: 'Insertar segmentación de datos' });
    await insert.getByRole('checkbox', { name: 'Producto' }).check();
    await axe();
    await insert.getByRole('button', { name: 'Aceptar' }).click();
    const slicer = page.locator('.rc-draw__item[data-object="Producto"]');
    const item = (label: string) => slicer.locator(`.rc-slicer__item[title="${label}"]`);
    await expect(item('A')).toHaveClass(/is-on/);
    await expect(item('B')).toHaveClass(/is-on/);

    // Un clic elige solo ese elemento y filtra; Ctrl + clic agrega otro (con todos, sin filtro); Ctrl+Z deshace.
    await item('A').click();
    await expect(cell(page, 'B6')).toHaveText('15');
    await expect(item('B')).not.toHaveClass(/is-on/);
    await item('B').click({ modifiers: ['Control'] });
    await expect(cell(page, 'B6')).toHaveText('42');
    await item('B').click();
    await expect(cell(page, 'B6')).toHaveText('27');
    await expect(item('A')).not.toHaveClass(/is-on/);
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'B6')).toHaveText('42');
    // «Selección múltiple»: cada clic agrega o quita.
    await slicer.locator('[data-action="multi"]').click();
    await item('A').click();
    await expect(cell(page, 'B6')).toHaveText('27');
    await expect(item('B')).toHaveClass(/is-on/);

    // La pestaña «Segmentación»: la lista con casillas (para el teclado), borrar el filtro y la configuración.
    await slicer.locator('.rc-slicer__title').click();
    await menu(page, 'Segmentación').click();
    await page.getByRole('menuitem', { name: 'Elementos de la segmentación…' }).click();
    const list = page.getByRole('dialog', { name: 'Elementos de Producto' });
    await expect(list.getByRole('checkbox', { name: 'A', exact: true })).not.toBeChecked();
    await list.getByRole('checkbox', { name: 'A', exact: true }).check();
    await list.getByRole('checkbox', { name: 'B', exact: true }).uncheck();
    await axe();
    await list.getByRole('button', { name: 'Aceptar' }).click();
    await expect(cell(page, 'B6')).toHaveText('15');
    await menu(page, 'Segmentación').click();
    await page.getByRole('menuitem', { name: 'Borrar filtro' }).click();
    await expect(cell(page, 'B6')).toHaveText('42');
    await menu(page, 'Segmentación').click();
    await page.getByRole('menuitem', { name: 'Configuración de segmentación…' }).click();
    const settings = page.getByRole('dialog', { name: 'Configuración de segmentación de datos' });
    await expect(settings.getByText('Origen: tabla dinámica TablaDinámica1 · campo Producto')).toBeVisible();
    await settings.getByLabel('Título').fill('Artículo');
    await settings.getByLabel('Columnas de botones').fill('2');
    await settings.getByTitle('Estilo de segmentación oscuro 1').click(); // la muestra (el botón de opción está dentro)
    await expect(settings.getByRole('radio', { name: 'Estilo de segmentación oscuro 1' })).toBeChecked();
    await axe();
    await settings.getByRole('button', { name: 'Aceptar' }).click();
    await expect(slicer.locator('.rc-slicer__title')).toHaveText('Artículo');

    // Lo elegido y la segmentación se quedan al recargar (sin «Selección múltiple», un clic elige solo ese).
    await expect(slicer.locator('[data-action="multi"]')).toHaveClass(/is-on/);
    await slicer.locator('[data-action="multi"]').click();
    await item('B').click();
    await expect(cell(page, 'B6')).toHaveText('27');
    await page.reload();
    await page.getByRole('tab', { name: 'Hoja 2' }).click();
    await expect(cell(page, 'B6')).toHaveText('27');
    await expect(slicer.locator('.rc-slicer__title')).toHaveText('Artículo');
    await expect(item('B')).toHaveClass(/is-on/);
    await expect(item('A')).not.toHaveClass(/is-on/);

    // Una segmentación de una tabla (Diseño de tabla → Segmentaciones) oculta sus filas.
    await page.getByRole('tab', { name: 'Hoja 1' }).click();
    await goTo(page, 'B2');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Tabla', exact: true }).click();
    await page.getByRole('dialog', { name: 'Crear tabla' }).getByRole('button', { name: 'Aceptar' }).click();
    await menu(page, 'Diseño de tabla').click();
    await page.getByRole('menuitem', { name: 'Segmentaciones', exact: true }).click();
    await page.getByRole('dialog', { name: 'Insertar segmentación de datos' }).getByRole('checkbox', { name: 'Región' }).check();
    await page.getByRole('dialog', { name: 'Insertar segmentación de datos' }).getByRole('button', { name: 'Aceptar' }).click();
    const region = page.locator('.rc-draw__item[data-object="Región"]');
    await region.locator('.rc-slicer__item[title="Sur"]').click();
    await expect(cell(page, 'A2')).toHaveCount(0);
    await expect(cell(page, 'A4')).toHaveText('Sur');
    await region.locator('[data-action="clear"]').click();
    await expect(cell(page, 'A2')).toHaveText('Norte');
    expect(errors).toEqual([]);
  });

  test('go to special and several areas: blanks with Enter and Ctrl+Enter, constants in bold, formulas cleared at once, commands that need one range, Ctrl+click and reload', async ({ page, isMobile }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    // Una lista con huecos en la primera columna (el caso clásico de «llenar los blancos con el de arriba»).
    for (const [ref, text] of [['A1', 'Norte'], ['B1', '100'], ['B2', '200'], ['B3', '300'], ['A4', 'Sur'], ['B4', '400'], ['B5', '500']]) {
      await typeIn(page, ref!, text!);
    }
    await expect(cell(page, 'B5')).toHaveText('500');
    const status = (text: string) => page.getByRole('status').filter({ hasText: text });

    // Inicio → Ir a especial → Celdas en blanco, dentro de lo elegido: quedan A2:A3 y A5 (dos áreas).
    await goTo(page, 'A1:B5');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Ir a especial' }).click();
    const dialog = page.getByRole('dialog', { name: 'Ir a especial' });
    await expect(dialog.getByLabel('Constantes')).toBeChecked();
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByLabel('Celdas en blanco').check();
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(status('3 celdas elegidas, en 2 áreas.')).toBeVisible();
    await expect(nameBox(page)).toHaveValue('A2');
    await expect(cell(page, 'A2')).toHaveAttribute('aria-selected', 'true');
    await expect(cell(page, 'A5')).toHaveAttribute('aria-selected', 'true');
    await expect(cell(page, 'A4')).toHaveAttribute('aria-selected', 'false');
    // Enter recorre las celdas elegidas, de un área a la otra, y vuelve al principio.
    await page.keyboard.press('Enter');
    await expect(nameBox(page)).toHaveValue('A3');
    await page.keyboard.press('Enter');
    await expect(nameBox(page)).toHaveValue('A5');
    await page.keyboard.press('Enter');
    await expect(nameBox(page)).toHaveValue('A2');
    // Ctrl+Enter: la fórmula va a todas, movida como al copiarla (cada hueco toma el de arriba).
    await page.keyboard.type('=A1');
    await page.keyboard.press('Control+Enter');
    await expect(cell(page, 'A2')).toHaveText('Norte');
    await expect(cell(page, 'A3')).toHaveText('Norte');
    await expect(cell(page, 'A5')).toHaveText('Sur');
    await expect(cell(page, 'A5')).toHaveAttribute('aria-selected', 'true'); // lo elegido sigue igual

    // Lo que solo funciona con un rango avisa en lugar de hacerse a medias.
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Copiar Ctrl+C' }).click();
    await expect(status('Este comando no se puede usar con varias áreas elegidas.')).toBeVisible();

    // Inicio → Seleccionar constantes, desde una celda: en toda la hoja. Negrita las cambia todas; las fórmulas no.
    await goTo(page, 'A1');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Seleccionar constantes' }).click();
    await expect(status('7 celdas elegidas, en 4 áreas.')).toBeVisible();
    await page.getByRole('button', { name: 'Negrita' }).click();
    await expect(cell(page, 'B3')).toHaveCSS('font-weight', '700');
    await expect(cell(page, 'A4')).toHaveCSS('font-weight', '700');
    await expect(cell(page, 'A2')).toHaveCSS('font-weight', '400');

    // Seleccionar fórmulas y Suprimir: se borran las tres de una vez, y se deshacen juntas.
    await goTo(page, 'A1');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Seleccionar fórmulas' }).click();
    await expect(status('3 celdas elegidas, en 2 áreas.')).toBeVisible();
    await page.keyboard.press('Delete');
    await expect(cell(page, 'A3')).toHaveText('');
    await expect(cell(page, 'A5')).toHaveText('');
    await page.getByRole('button', { name: 'Deshacer' }).click();
    await expect(cell(page, 'A3')).toHaveText('Norte');
    await expect(cell(page, 'A5')).toHaveText('Sur');

    // Si no hay nada que elegir, el cuadro lo dice y sigue abierto.
    await goTo(page, 'A1');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Ir a especial' }).click();
    await dialog.getByLabel('Validación de datos').check();
    await dialog.getByRole('button', { name: 'Aceptar' }).click();
    await expect(dialog.getByRole('alert')).toHaveText('No se encontraron celdas.');
    await dialog.getByRole('button', { name: 'Cancelar' }).click();
    await expect(dialog).toHaveCount(0);

    if (!isMobile) {
      // Ctrl+clic agrega celdas a lo elegido; Suprimir borra las dos (y nada en medio).
      await goTo(page, 'B2');
      await cell(page, 'B4').click({ modifiers: ['Control'] });
      await expect(cell(page, 'B2')).toHaveAttribute('aria-selected', 'true');
      await expect(cell(page, 'B3')).toHaveAttribute('aria-selected', 'false');
      await page.keyboard.press('Delete');
      await expect(cell(page, 'B4')).toHaveText('');
      await expect(cell(page, 'B2')).toHaveText('');
      await expect(cell(page, 'B3')).toHaveText('300');
      await page.getByRole('button', { name: 'Deshacer' }).click();
      await expect(cell(page, 'B4')).toHaveText('400');
      // Un clic normal deja una sola celda.
      await cell(page, 'C1').click();
      await expect(cell(page, 'B2')).toHaveAttribute('aria-selected', 'false');
      await expect(nameBox(page)).toHaveValue('C1');
    }

    // Todo está guardado: al recargar siguen los huecos llenos y la negrita.
    await expect(page.getByRole('status').filter({ hasText: 'Guardado' })).toBeVisible();
    await page.reload();
    await expect(cell(page, 'A3')).toHaveText('Norte');
    await expect(cell(page, 'A5')).toHaveText('Sur');
    await expect(cell(page, 'B3')).toHaveCSS('font-weight', '700');
    expect(errors).toEqual([]);
  });

  test('split window: four panes from the active cell, shared selection, panes that scroll together, move and remove the bars, and not with frozen panes', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Arriba');
    await typeIn(page, 'D5', 'Centro');
    const grids = page.getByRole('grid');
    const pane = (id: string) => page.locator(`.rc-split__pane[data-pane="${id}"]`);
    const at = (id: string, row: number, col: number) => pane(id).locator(`[role="gridcell"][aria-rowindex="${row}"][aria-colindex="${col}"]`);
    const body = (id: string) => pane(id).locator('.rc-grid-body');
    const split = page.getByRole('menuitemcheckbox', { name: 'Dividir ventana' });

    // Vista → Dividir ventana desde D5: cuatro paneles, arriba y a la izquierda de D5, con D5 al principio del de abajo a la derecha.
    await goTo(page, 'D5');
    await menu(page, 'Vista').click();
    await expect(split).toHaveAttribute('aria-checked', 'false');
    await split.click();
    await expect(grids).toHaveCount(4);
    await expect(page.getByRole('grid', { name: 'Cuadrícula de la hoja · panel inferior derecho' })).toBeVisible();
    await expect(page.getByRole('separator')).toHaveCount(2);
    await expect(at('br', 5, 4)).toHaveText('Centro');
    await expect(at('tl', 1, 1)).toHaveText('Arriba');
    // Los títulos de columnas van solo arriba y los de filas solo a la izquierda.
    await expect(pane('tl').locator('.rc-grid-colheads')).toHaveCount(1);
    await expect(pane('bl').locator('.rc-grid-colheads')).toHaveCount(0);
    await expect(pane('tr').locator('.rc-grid-rowheads')).toHaveCount(0);
    const axe = await new AxeBuilder({ page }).include('.rc-split').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);

    // Lo elegido es uno solo: un clic en un panel lo marca en todos y lo que se escribe va ahí.
    await at('tl', 1, 1).click();
    await expect(nameBox(page)).toHaveValue('A1');
    await expect(pane('tl')).toHaveClass(/is-active/);
    await page.keyboard.type('Hola');
    await page.keyboard.press('Enter');
    await expect(at('tl', 1, 1)).toHaveText('Hola');
    await at('br', 5, 4).click();
    await expect(nameBox(page)).toHaveValue('D5');
    await expect(pane('br')).toHaveClass(/is-active/);
    await expect(at('tl', 1, 1)).toHaveAttribute('aria-selected', 'false');

    // Los paneles de una misma fila bajan juntos; los de arriba se quedan donde estaban.
    const scrolled = (id: string, axis: 'scrollTop' | 'scrollLeft') => body(id).evaluate((el, k) => el[k as 'scrollTop'], axis);
    const topBefore = await scrolled('tl', 'scrollTop');
    const brTop = await body('br').evaluate((el) => { el.scrollTop += 600; return el.scrollTop; });
    await expect.poll(async () => Math.abs((await scrolled('bl', 'scrollTop')) - brTop) < 2).toBe(true);
    expect(await scrolled('tl', 'scrollTop')).toBe(topBefore);
    const leftBefore = await scrolled('bl', 'scrollLeft');
    const trLeft = await body('tr').evaluate((el) => { el.scrollLeft += 300; return el.scrollLeft; });
    await expect.poll(async () => Math.abs((await scrolled('br', 'scrollLeft')) - trLeft) < 2).toBe(true);
    expect(await scrolled('bl', 'scrollLeft')).toBe(leftBefore);

    // Las barras se mueven con las flechas; doble clic quita una.
    const barH = page.getByRole('separator', { name: /División horizontal/ });
    const before = Number(await barH.getAttribute('aria-valuenow'));
    await barH.focus();
    await page.keyboard.press('ArrowDown');
    await expect(barH).toHaveAttribute('aria-valuenow', String(before + 10));
    await page.getByRole('separator', { name: /División vertical/ }).dblclick();
    await expect(grids).toHaveCount(2);
    await expect(page.getByRole('grid', { name: 'Cuadrícula de la hoja · panel inferior' })).toBeVisible();

    // Otra vez Vista → Dividir ventana la quita.
    await menu(page, 'Vista').click();
    await expect(split).toHaveAttribute('aria-checked', 'true');
    await split.click();
    await expect(grids).toHaveCount(1);
    await expect(page.getByRole('grid', { name: 'Cuadrícula de la hoja', exact: true })).toBeVisible();

    // Con filas inmovilizadas no se divide (como en Excel, una cosa u otra).
    await menu(page, 'Vista').click();
    await page.getByRole('menuitem', { name: 'Inmovilizar fila superior' }).click();
    await menu(page, 'Vista').click();
    await split.click();
    await expect(page.getByRole('status').filter({ hasText: 'primero moviliza los paneles' })).toBeVisible();
    await expect(grids).toHaveCount(1);
    expect(errors).toEqual([]);
  });

  test('custom views: save how the workbook looks, change it, show each view again, undo, reload, replace and delete', async ({ page }) => {
    test.setTimeout(150_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Zona');
    await typeIn(page, 'A2', 'Norte');
    await typeIn(page, 'A3', 'Sur');
    await typeIn(page, 'A4', 'Norte');
    const zoom = page.getByLabel('Zoom', { exact: true });
    const frozen = page.locator('.rc-grid-frozen--top');
    const gridlines = page.getByRole('menuitemcheckbox', { name: 'Líneas de cuadrícula' });
    const views = page.getByRole('dialog', { name: 'Vistas personalizadas' });
    const adding = page.getByRole('dialog', { name: 'Agregar vista' });
    const openViews = async () => {
      await menu(page, 'Vista').click();
      await page.getByRole('menuitem', { name: 'Vistas personalizadas' }).click();
      await expect(views).toBeVisible();
    };
    const addView = async (name: string, print = true) => {
      await openViews();
      await views.getByRole('button', { name: 'Agregar…' }).click();
      await adding.getByLabel('Nombre').fill(name);
      if (!print) await adding.getByLabel('Configuración de impresión').uncheck();
      await adding.getByRole('button', { name: 'Aceptar' }).click();
    };
    const showView = async (name: string) => {
      await openViews();
      await views.getByLabel(name, { exact: true }).check();
      await views.getByRole('button', { name: 'Mostrar' }).click();
      await expect(views).toBeHidden();
    };

    // Sin vistas todavía; «Completa» guarda cómo se ve ahora (B3 elegida, zoom al 100 %, todo a la vista).
    await goTo(page, 'B3');
    await openViews();
    await expect(views.getByText(/todavía no tiene vistas/)).toBeVisible();
    await expect(views.getByRole('button', { name: 'Mostrar' })).toBeDisabled();
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await views.getByRole('button', { name: 'Cerrar' }).last().click();
    await addView('Completa');
    await expect(page.getByText('Vista «Completa» guardada.')).toBeVisible();
    await expect(adding).toBeHidden();

    // Se cambia lo que se ve: fila 3 oculta, fila superior inmovilizada, sin líneas de cuadrícula, zoom al 150 % y D10.
    await goTo(page, 'A3');
    await menu(page, 'Inicio').click();
    await page.getByRole('menuitem', { name: 'Ocultar filas' }).click();
    await expect(cell(page, 'A3')).toHaveCount(0);
    await menu(page, 'Vista').click();
    await page.getByRole('menuitem', { name: 'Inmovilizar fila superior' }).click();
    await expect(frozen).toHaveCount(1);
    await menu(page, 'Vista').click();
    await gridlines.click();
    await zoom.selectOption('1.5');
    await goTo(page, 'D10');
    await addView('Trabajo', false);
    await expect(page.getByText('Vista «Trabajo» guardada.')).toBeVisible();

    // Mostrar «Completa»: todo vuelve a como estaba.
    await showView('Completa');
    await expect(page.getByText('Vista «Completa».')).toBeVisible();
    await expect(nameBox(page)).toHaveValue('B3');
    await expect(zoom).toHaveValue('1');
    await expect(cell(page, 'A3')).toHaveText('Sur');
    await expect(frozen).toHaveCount(0);
    await menu(page, 'Vista').click();
    await expect(gridlines).toHaveAttribute('aria-checked', 'true');
    await page.keyboard.press('Escape');
    // Deshacer devuelve lo de la hoja (la fila oculta y lo inmovilizado).
    await page.getByRole('grid').focus();
    await page.keyboard.press('Control+z');
    await expect(frozen).toHaveCount(1);
    await expect(cell(page, 'A3')).toHaveCount(0);
    await page.keyboard.press('Control+y');
    await expect(frozen).toHaveCount(0);

    // Las vistas se guardan con el libro: después de recargar, «Trabajo» vuelve a lo de antes.
    await page.reload();
    await expect(cell(page, 'A1')).toHaveText('Zona');
    await openViews();
    await expect(views.getByRole('radio')).toHaveCount(2);
    await views.getByRole('button', { name: 'Cerrar' }).last().click();
    await showView('Trabajo');
    await expect(nameBox(page)).toHaveValue('D10');
    await expect(zoom).toHaveValue('1.5');
    await expect(frozen).toHaveCount(1);
    await expect(cell(page, 'A3')).toHaveCount(0);
    await menu(page, 'Vista').click();
    await expect(gridlines).toHaveAttribute('aria-checked', 'false');
    await page.keyboard.press('Escape');

    // Agregar con un nombre que ya existe pregunta antes de reemplazar; Eliminar pide confirmar.
    await addView('completa');
    await expect(adding.getByRole('alert')).toContainText('Ya hay una vista llamada «Completa»');
    await adding.getByRole('button', { name: 'Reemplazar' }).click();
    await expect(page.getByText('Vista «completa» guardada.')).toBeVisible();
    await openViews();
    await views.getByLabel('Trabajo', { exact: true }).check();
    await views.getByRole('button', { name: 'Eliminar' }).click();
    await views.getByRole('alert').getByRole('button', { name: 'Eliminar' }).click();
    await expect(views.getByRole('radio')).toHaveCount(1);
    await expect(views.getByLabel('completa', { exact: true })).toBeChecked();
    await views.getByRole('button', { name: 'Cerrar' }).last().click();
    expect(errors).toEqual([]);
  });

  test('insert a symbol, checkboxes that toggle with a click and with Space, and a picture in a cell, after reloading too', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);

    // Insertar → Símbolo: buscar «euro» y hacer doble clic; el cuadro se queda abierto y lo insertado va a la celda.
    await goTo(page, 'A1');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Símbolo' }).click();
    const dialog = page.getByRole('dialog', { name: 'Símbolo' });
    await dialog.getByLabel('Buscar').fill('euro');
    await dialog.getByRole('button', { name: '€ euro' }).dblclick();
    await expect(dialog.getByRole('group', { name: 'Usados recientemente' })).toContainText('€');
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await expect(cell(page, 'A1')).toHaveText('€');
    await dialog.getByLabel('Buscar').fill('');
    await dialog.getByLabel('Grupo').selectOption('currency');
    await dialog.getByRole('button', { name: '$ peso o dólar' }).click();
    await dialog.getByRole('button', { name: 'Insertar' }).click();
    await expect(cell(page, 'A1')).toHaveText('€$');
    await dialog.getByRole('button', { name: 'Cerrar' }).last().click();
    await expect(dialog).toBeHidden();

    // Insertar → Casilla de verificación en B1:B3: sin marcar (FALSO); un clic marca B2 y Espacio marca B1.
    await goTo(page, 'B1:B3');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Casilla de verificación' }).click();
    await expect(cell(page, 'B3').locator('.rc-cell__check')).toContainText('casilla sin marcar');
    await cell(page, 'B2').locator('.rc-cell__check').click();
    await expect(cell(page, 'B2').locator('.rc-cell__check')).toHaveClass(/is-checked/);
    await goTo(page, 'B1');
    await page.keyboard.press(' ');
    await expect(cell(page, 'B1').locator('.rc-cell__check')).toHaveClass(/is-checked/);
    await typeIn(page, 'C1', '=CONTAR.SI(B1:B3,VERDADERO)');
    await expect(cell(page, 'C1')).toHaveText('2');
    // Espacio con las tres elegidas: hay una sin marcar, así que se marcan todas; otra vez, se desmarcan.
    await goTo(page, 'B1:B3');
    await page.keyboard.press(' ');
    await expect(cell(page, 'C1')).toHaveText('3');
    await page.keyboard.press(' ');
    await expect(cell(page, 'C1')).toHaveText('0');
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'C1')).toHaveText('3');

    // Insertar → Imagen → Imagen en celda: la imagen queda dentro de D2 con su texto alternativo.
    await goTo(page, 'D2');
    const chooser = page.waitForEvent('filechooser');
    await menu(page, 'Insertar').click();
    await page.getByRole('menuitem', { name: 'Imagen en celda' }).click();
    await (await chooser).setFiles({
      name: 'logo.png', mimeType: 'image/png',
      buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAACgAAAAUCAYAAAD/Rn+7AAAAM0lEQVR4nO3OMREAAAjEMOS8fxW4AhVcGTpkT3UynxUdMGiQDhg0SAcMGqQDBg3SAYPXFvmhiDuatJ1wAAAAAElFTkSuQmCC', 'base64'),
    });
    const picture = cell(page, 'D2').getByRole('img', { name: 'logo' });
    await expect(picture).toBeVisible();
    await expect.poll(() => picture.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBe(40);

    await page.reload();
    await expect(cell(page, 'A1')).toHaveText('€$');
    await expect(cell(page, 'B3').locator('.rc-cell__check')).toHaveClass(/is-checked/);
    await expect(cell(page, 'D2').getByRole('img', { name: 'logo' })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('alternating colors: header, two row colors and footer from a style, then remove them and undo', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    const HEAD = 'rgb(47, 85, 151)';
    const C1 = 'rgb(255, 255, 255)';
    const C2 = 'rgb(222, 234, 246)';
    const FOOT = 'rgb(189, 215, 238)';
    for (const [ref, text] of [['A1', 'Producto'], ['B1', 'Monto'], ['A2', 'Uno'], ['B2', '10'], ['A3', 'Dos'], ['B3', '20'], ['A4', 'Tres'], ['B4', '30'], ['A5', 'Total'], ['B5', '=SUMA(B2:B4)']]) {
      await typeIn(page, ref, text);
    }

    // Con una sola celda, el cuadro propone la región de datos (A1:B5) con encabezado.
    await goTo(page, 'B3');
    await menu(page, 'Formato').click();
    await page.getByRole('menuitem', { name: 'Colores alternos' }).click();
    const dialog = page.getByRole('dialog', { name: 'Colores alternos' });
    await expect(dialog.getByLabel('Aplicar al rango')).toHaveValue('A1:B5');
    await expect(dialog.getByLabel('Encabezado', { exact: true })).toBeChecked();
    await dialog.getByLabel('Pie de página').check();
    await dialog.getByRole('button', { name: 'Estilo 2' }).click();
    await expect(dialog.getByRole('button', { name: 'Estilo 2' })).toHaveAttribute('aria-pressed', 'true');
    await expect(dialog.getByRole('button', { name: 'Quitar colores alternos' })).toHaveCount(0);
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    await dialog.getByRole('button', { name: 'Aplicar' }).click();
    await expect(dialog).toBeHidden();
    await expect(cell(page, 'A1')).toHaveCSS('background-color', HEAD);
    await expect(cell(page, 'B2')).toHaveCSS('background-color', C1);
    await expect(cell(page, 'B3')).toHaveCSS('background-color', C2);
    await expect(cell(page, 'A4')).toHaveCSS('background-color', C1);
    await expect(cell(page, 'B5')).toHaveCSS('background-color', FOOT);
    await expect(cell(page, 'B5')).toHaveText('60');

    // Son reglas de formato condicional: se quedan al recargar; el cuadro las encuentra y las quita; Ctrl+Z las regresa.
    await page.reload();
    await expect(cell(page, 'B3')).toHaveCSS('background-color', C2);
    await goTo(page, 'A1:B5');
    await menu(page, 'Formato').click();
    await page.getByRole('menuitem', { name: 'Colores alternos' }).click();
    await dialog.getByRole('button', { name: 'Quitar colores alternos' }).click();
    await expect(dialog).toBeHidden();
    await expect(cell(page, 'B3')).not.toHaveCSS('background-color', C2);
    await expect(cell(page, 'A1')).not.toHaveCSS('background-color', HEAD);
    await page.keyboard.press('Control+z');
    await expect(cell(page, 'B3')).toHaveCSS('background-color', C2);
    await expect(cell(page, 'A1')).toHaveCSS('background-color', HEAD);
    expect(errors).toEqual([]);
  });

  test('check accessibility: merged cells and the default sheet name, go to each one, fix them and check again', async ({ page }) => {
    test.setTimeout(120_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/sheets');
    await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
    await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
    await typeIn(page, 'A1', 'Reporte de ventas');
    await goTo(page, 'A1:C1');
    await menu(page, 'Formato').click();
    await page.getByRole('menuitem', { name: 'Combinar celdas' }).click();

    await menu(page, 'Revisar').click();
    await page.getByRole('menuitem', { name: 'Comprobar accesibilidad' }).click();
    const dialog = page.getByRole('dialog', { name: 'Comprobar accesibilidad' });
    await expect(dialog.getByRole('status')).toHaveText('Errores: 0 · Advertencias: 1 · Sugerencias: 1');
    await dialog.getByText('Celdas combinadas (1)').click();
    await expect(dialog.getByText(/confunden a los lectores de pantalla/)).toBeVisible();
    const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    // «Ir» lleva a las celdas combinadas; se separan y se vuelve a comprobar.
    await dialog.getByRole('button', { name: 'Ir: Hoja 1 · A1:C1' }).click();
    await expect(dialog).toBeHidden();
    await expect(nameBox(page)).toHaveValue('A1'); // como Excel: unas celdas combinadas se nombran por la primera
    await menu(page, 'Formato').click();
    await page.getByRole('menuitem', { name: 'Separar celdas' }).click();
    await menu(page, 'Revisar').click();
    await page.getByRole('menuitem', { name: 'Comprobar accesibilidad' }).click();
    await expect(dialog.getByRole('status')).toHaveText('Errores: 0 · Advertencias: 0 · Sugerencias: 1');
    await dialog.getByText('Hoja con nombre predeterminado (1)').click();
    await dialog.getByRole('button', { name: 'Cerrar' }).first().click();

    // Con otro nombre para la hoja ya no hay nada que arreglar.
    await page.getByRole('tab', { name: 'Hoja 1' }).click({ button: 'right' });
    await page.getByRole('menuitem', { name: 'Cambiar nombre' }).click();
    await page.keyboard.press('Control+a');
    await page.keyboard.type('Ventas');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('tab', { name: 'Ventas' })).toBeVisible();
    await menu(page, 'Revisar').click();
    await page.getByRole('menuitem', { name: 'Comprobar accesibilidad' }).click();
    await expect(dialog.getByRole('status')).toHaveText(/No se encontraron problemas de accesibilidad/);
    expect(errors).toEqual([]);
  });

  test.describe('data tools', () => {
    const toast = (page: Page, text: string) => page.getByRole('status').filter({ hasText: text });
    /** Un libro nuevo con estas celdas. */
    const start = async (page: Page, rows: string[][]) => {
      await page.goto('/sheets');
      await page.getByRole('button', { name: 'Nuevo libro' }).first().click();
      await expect(page).toHaveURL(/\/sheets\/[0-9a-f-]+$/);
      await expect(page.getByRole('grid')).toBeVisible();
      for (const [r, row] of rows.entries()) for (const [c, text] of row.entries()) if (text) await typeIn(page, `${String.fromCharCode(65 + c)}${r + 1}`, text);
    };
    const tool = async (page: Page, name: string, from = 'Datos') => {
      await menu(page, from).click();
      // Por el principio: el nombre puede terminar con el atajo («Relleno rápido Ctrl+E»).
      await page.getByRole('menuitem', { name: new RegExp(`^${name}`) }).click();
    };
    const noBadAxe = async (page: Page) => {
      const axe = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
      expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
    };

    test('remove duplicates: chosen columns, headers, count, undo, and inside a table', async ({ page }) => {
      test.setTimeout(120_000);
      await start(page, [['Nombre', 'Zona'], ['Ana', 'Norte'], ['ana', 'Sur'], ['Beto', 'Norte'], ['Ana', 'Norte']]);
      await goTo(page, 'A2');
      await tool(page, 'Quitar duplicados');
      const dialog = page.getByRole('dialog', { name: 'Quitar duplicados' });
      const titled = dialog.getByRole('checkbox', { name: 'Mis datos tienen encabezados' });
      await titled.check();
      await expect(dialog.getByRole('checkbox', { name: 'Zona' })).toBeChecked();
      await noBadAxe(page);
      await dialog.getByRole('button', { name: 'Aceptar' }).click();
      await expect(toast(page, 'Filas duplicadas quitadas: 1. Valores únicos que quedan: 3.')).toBeVisible();
      await expect(cell(page, 'A5')).toHaveText('');
      await goTo(page, 'A2');
      await tool(page, 'Quitar duplicados');
      await titled.check();
      await dialog.getByRole('checkbox', { name: 'Zona' }).uncheck();
      await dialog.getByRole('button', { name: 'Aceptar' }).click();
      await expect(cell(page, 'A3')).toHaveText('Beto');
      await page.getByRole('grid').focus();
      await page.keyboard.press('Control+z');
      await expect(cell(page, 'A3')).toHaveText('ana');
      await page.reload();
      await expect(cell(page, 'B4')).toHaveText('Norte');
    });

    test('text to columns: guesses the comma, keeps codes as text, asks before replacing', async ({ page }) => {
      test.setTimeout(120_000);
      await start(page, [['Ana,007,12', 'ocupada'], ['Beto,010,8']]);
      await goTo(page, 'A1:A2');
      await tool(page, 'Texto en columnas');
      const dialog = page.getByRole('dialog', { name: 'Texto en columnas' });
      await expect(dialog.getByRole('checkbox', { name: 'Coma', exact: true })).toBeChecked();
      await dialog.getByRole('combobox', { name: 'Formato de la columna 2' }).selectOption('text');
      await noBadAxe(page);
      await dialog.getByRole('button', { name: 'Aceptar' }).click();
      await dialog.getByRole('button', { name: 'Reemplazar' }).click();
      await expect(toast(page, 'Celdas divididas: 2, en 3 columnas.')).toBeVisible();
      await expect(cell(page, 'A1')).toHaveText('Ana');
      await expect(cell(page, 'B1')).toHaveText('007');
      await typeIn(page, 'D1', '=C1+C2');
      await expect(cell(page, 'D1')).toHaveText('20');
    });

    test('trim spaces and auto cleanup: only fixes what is accepted, then nothing is left', async ({ page }) => {
      test.setTimeout(120_000);
      await start(page, [['  Ana   López '], ["'12"], ["'007"], [' Beto ']]);
      await goTo(page, 'A4');
      await tool(page, 'Recortar espacios');
      await expect(toast(page, 'Celdas arregladas: 1.')).toBeVisible();
      await goTo(page, 'A1');
      await tool(page, 'Limpieza automática');
      const dialog = page.getByRole('dialog', { name: 'Limpieza automática' });
      await expect(dialog.getByText('Rango revisado: A1:A4')).toBeVisible();
      await noBadAxe(page);
      await dialog.getByRole('button', { name: 'Arreglar: Celdas con espacios de más: 1' }).click();
      await dialog.getByRole('button', { name: 'Arreglar: Números guardados como texto: 1' }).click();
      await expect(dialog.getByText('No hay nada que limpiar en este rango.')).toBeVisible();
      await dialog.getByRole('button', { name: 'Cerrar' }).last().click();
      await expect(cell(page, 'A1')).toHaveText('Ana López');
      await expect(cell(page, 'A3')).toHaveText('007');
      await typeIn(page, 'B1', '=ISNUMBER(A2)');
      await expect(cell(page, 'B1')).toHaveText('VERDADERO');
    });

    test('column statistics: count, average and most frequent values, column by column', async ({ page }) => {
      test.setTimeout(120_000);
      await start(page, [['Zona', 'Venta'], ['Norte', '10'], ['Sur', '20'], ['Norte', '60']]);
      await goTo(page, 'B2');
      await tool(page, 'Estadísticas de columna');
      const dialog = page.getByRole('dialog', { name: 'Estadísticas de columna' });
      await expect(dialog.getByText('Columna B · filas 2 a 4')).toBeVisible();
      await expect(dialog.locator('dl > div').filter({ hasText: 'Promedio' })).toContainText('30');
      await noBadAxe(page);
      await dialog.getByRole('button', { name: 'Columna anterior' }).click();
      await expect(dialog.getByRole('region', { name: 'Valores más frecuentes' }).getByRole('listitem').first()).toHaveText('Norte2');
    });

    test('consolidate two ranges by their labels', async ({ page }) => {
      test.setTimeout(120_000);
      await start(page, [['Ana', '10', '', 'Beto', '5'], ['Beto', '20', '', 'Ana', '7']]);
      await goTo(page, 'A1:B2');
      await tool(page, 'Consolidar');
      const dialog = page.getByRole('dialog', { name: 'Consolidar' });
      const ref = dialog.getByRole('textbox', { name: 'Referencia' });
      await expect(ref).toHaveValue('$A$1:$B$2');
      await dialog.getByRole('button', { name: 'Agregar' }).click();
      await ref.fill('D1:E2');
      await dialog.getByRole('button', { name: 'Agregar' }).click();
      await dialog.getByRole('checkbox', { name: 'Columna izquierda' }).check();
      await dialog.getByRole('textbox', { name: 'Destino' }).fill('A5');
      await noBadAxe(page);
      await dialog.getByRole('button', { name: 'Aceptar' }).click();
      await expect(toast(page, 'Datos consolidados en A5:B6.')).toBeVisible();
      await expect(cell(page, 'A5')).toHaveText('Ana');
      await expect(cell(page, 'B5')).toHaveText('17');
      await expect(cell(page, 'B6')).toHaveText('25');
    });

    test('flash fill with Ctrl+E: learns from one example, says so when there is no pattern', async ({ page }) => {
      test.setTimeout(120_000);
      const errors: string[] = [];
      page.on('pageerror', (e) => errors.push(e.message));
      await start(page, [['Nombre', 'Correo', 'Nota'], ['José López', 'jose.lopez@acme.mx', 'zz9'], ['Ana Peña'], ['Beto Ruiz']]);
      await goTo(page, 'B3');
      await page.keyboard.press('Control+e');
      await expect(toast(page, 'Relleno rápido: 2 celdas.')).toBeVisible();
      await expect(cell(page, 'B3')).toHaveText('ana.pena@acme.mx');
      await expect(cell(page, 'B4')).toHaveText('beto.ruiz@acme.mx');
      await goTo(page, 'C3');
      await tool(page, 'Relleno rápido', 'Inicio');
      await expect(toast(page, 'No se encontró un patrón.')).toBeVisible();
      await expect(cell(page, 'C3')).toHaveText('');
      expect(errors).toEqual([]);
    });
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
