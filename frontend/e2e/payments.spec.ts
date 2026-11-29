import { expect, PASSWORD, test, verifyEmailOnServer } from './fixtures';

const OPS = 'ops-e2e@example.com';

test('bank transfer: the customer gets payment details and the operator confirms the deposit', async ({ page, anonPage }) => {
  await page.goto('/settings#plan');
  const pay = page.getByRole('region', { name: 'Pagar por transferencia (SPEI)' });
  await pay.getByRole('button', { name: /3 meses/ }).click();
  await pay.getByRole('button', { name: 'Obtener datos de pago' }).click();
  await expect(pay.getByText(/Transfiere \$1,200/)).toBeVisible();
  await expect(pay.getByText('Banco de Prueba')).toBeVisible();
  const reference = (await pay.locator('dt:has-text("Referencia") + dd code').innerText()).trim();
  expect(reference).toMatch(/^RC[A-Z0-9]{6}$/);

  // Operador de la plataforma (correo configurado en el servidor).
  const reg = await anonPage.request.post('/api/auth/register', {
    data: { email: OPS, password: PASSWORD, full_name: 'Operación', organization_name: 'Operación', preferred_language: 'es' },
  });
  if (reg.status() === 409) await anonPage.request.post('/api/auth/login', { data: { email: OPS, password: PASSWORD } });
  verifyEmailOnServer(OPS); // el panel exige el correo verificado
  await anonPage.goto('/platform');
  const row = anonPage.locator('li', { hasText: reference });
  anonPage.once('dialog', (d) => void d.accept());
  const [resp] = await Promise.all([
    anonPage.waitForResponse((r) => r.url().includes('/api/platform/payments/') && r.request().method() === 'POST'),
    row.getByRole('button', { name: 'Confirmar depósito' }).click(),
  ]);
  expect(resp.status()).toBe(200);

  await page.reload();
  await expect(page.getByText(/Premium pagado hasta el/)).toBeVisible();
  const sub = await (await page.request.get('/api/organizations/current/subscription')).json();
  expect(sub.plan.code).toBe('premium');
});
