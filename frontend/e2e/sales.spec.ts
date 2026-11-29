import { expect, test } from './fixtures';

test('sample data lets a prospect see every module in a minute', async ({ page }) => {
  await page.goto('/data');
  await page.getByLabel('Giro de ejemplo').selectOption('restaurant');
  await page.getByRole('button', { name: 'Cargar datos de ejemplo' }).click();
  await expect(page.getByText('Movimientos (ejemplo)')).toBeVisible();
  await expect(page.getByText('Inventario (ejemplo)')).toBeVisible();
  await page.goto('/finance');
  await expect(page.getByText('Ingresos − gastos')).toBeVisible();
  await page.goto('/reality');
  await expect(page.getByText('Restaurante', { exact: true }).first()).toBeVisible();
});

test('visitors can write from the public page', async ({ anonPage: page }) => {
  await page.goto('/');
  const form = page.getByRole('form', { name: '¿Tienes dudas? Escríbenos' });
  await form.getByLabel('Tu nombre').fill('Laura');
  await form.getByLabel('Correo electrónico').fill('laura@example.com');
  await form.getByLabel('Mensaje').fill('Quiero ver una demostración para mi tienda.');
  await form.getByRole('button', { name: 'Enviar' }).click();
  await expect(page.getByText('¡Gracias! Recibimos tu mensaje')).toBeVisible();
});
