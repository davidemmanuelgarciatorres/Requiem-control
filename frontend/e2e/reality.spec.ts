import { expect, test } from './fixtures';

test('business reality: profile → simulation → plan → authorized action → real results', async ({ page }) => {
  test.setTimeout(120_000);
  // 1. Perfil del negocio (hechos que los archivos no tienen).
  await page.goto('/reality');
  await expect(page.getByRole('heading', { level: 1, name: 'Realidad del negocio' })).toBeVisible();
  await page.getByLabel('Efectivo disponible').fill('600000');
  await page.getByLabel('Costos fijos al mes').fill('30000');
  await page.getByLabel('Sueldo mensual promedio').fill('11000');
  await page.getByLabel('Personas empleadas').fill('6');
  await page.getByRole('button', { name: 'Guardar perfil' }).click();
  await expect(page.getByText('Perfil guardado.')).toBeVisible();
  await page.getByRole('button', { name: /^Inversión/ }).click();
  await expect(page.getByText(/Afecta a: Efectivo/)).toBeVisible();

  // 2. Pregunta en lenguaje natural → tipo de decisión.
  await page.goto('/simulations');
  await page.getByLabel('¿Qué decisión quieres evaluar?').fill('¿Qué pasaría si abro otra sucursal?');
  await page.getByRole('button', { name: 'Simular', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Abrir una sucursal' })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Crear simulación' }).click();

  // 3. Pide los datos que faltan en lugar de inventarlos.
  await expect(page.getByText(/Para simular necesito estos datos/)).toBeVisible();
  for (const [label, value] of [
    ['Ingresos mensuales actuales: Base', '150000'], ['Gastos mensuales actuales: Base', '110000'],
    ['Inversión inicial: Base', '500000'], ['Renta y servicios de la sucursal (mes): Base', '25000'],
  ]) await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByRole('button', { name: 'Recalcular (nueva versión)' }).click();
  await expect(page.getByRole('heading', { name: 'Efectivo proyectado por escenario' })).toBeVisible();
  await expect(page.getByRole('columnheader', { name: 'Conservador' }).first()).toBeVisible();
  await expect(page.getByText(/No hay suficiente historia para estimar probabilidades/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Versión 1' })).toBeVisible();

  // 4. Plan: propuesta que no se aprueba sola.
  await page.getByRole('button', { name: 'Convertir en plan' }).click();
  await expect(page.getByText(/no está aprobado hasta que una persona/)).toBeVisible();
  await page.getByRole('button', { name: 'Aprobar plan' }).click();
  await expect(page.getByText('Aprobado', { exact: true }).first()).toBeVisible();

  // 5. Acción de nivel 4: se solicita y se autoriza explícitamente.
  const start = page.locator('li', { hasText: 'Iniciar el plan' });
  await start.getByRole('button', { name: 'Solicitar' }).click();
  await expect(start.getByText('Esperando autorización')).toBeVisible();
  await start.getByRole('button', { name: 'Autorizar' }).click();
  await expect(start.getByText('Ejecutada')).toBeVisible();
  await expect(page.getByText('En curso', { exact: true }).first()).toBeVisible();

  // 6. Resultados reales frente a la simulación original.
  await page.getByLabel('Ingreso adicional').fill('10000');
  await page.getByRole('button', { name: 'Registrar' }).click();
  await expect(page.getByText('Desviación importante')).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});

test('the assistant offers to simulate decision questions', async ({ page }) => {
  await page.goto('/assistant');
  await page.getByLabel('Escribe tu pregunta…').fill('¿Qué pasa si contrato 3 empleados?');
  await page.getByRole('button', { name: 'Enviar', exact: true }).click();
  await page.getByRole('link', { name: 'Simular esta decisión' }).click();
  await expect(page.getByRole('button', { name: 'Contratar personal' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByText('Personas a contratar: 3')).toBeVisible();
});
