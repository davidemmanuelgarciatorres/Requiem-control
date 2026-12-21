import { createHmac } from 'node:crypto';
import { expect, PASSWORD, test } from './fixtures';

/** TOTP (RFC 6238), igual que una app autenticadora. */
function totp(secret: string, offset = 0): string {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const c of secret.replace(/\s/g, '')) bits += alphabet.indexOf(c).toString(2).padStart(5, '0');
  const key = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 1000 / 30) + offset));
  const h = createHmac('sha1', key).update(counter).digest();
  const o = h[h.length - 1]! & 0xf;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}

/**
 * El servidor acepta el paso de 30 s anterior, el actual y el siguiente. Un código «de hace un paso» escrito en el
 * último segundo de un paso llega cuando ya es de hace dos y se rechaza (con razón): se espera al paso siguiente si
 * quedan menos de 8 s, para que la prueba compruebe la tolerancia y no la suerte del reloj.
 */
async function awayFromStepEdge(): Promise<void> {
  const left = 30_000 - (Date.now() % 30_000);
  if (left < 8_000) await new Promise((r) => setTimeout(r, left + 250));
}

test('two-step verification: turn on, sign in with a code, see open sessions', async ({ page, anonPage }) => {
  const me = await (await page.request.get('/api/auth/me')).json();
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Activar', exact: true }).click();
  const secret = (await page.locator('code.rc-secret').innerText()).replace(/\s/g, '');
  await expect(page.getByRole('link', { name: 'Abrir en la app autenticadora' })).toHaveAttribute('href', /^otpauth:\/\/totp\//);
  await awayFromStepEdge();
  await page.getByLabel('2. Escribe el código de 6 dígitos que muestra la app:').fill(totp(secret, -1));
  await page.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText('Guarda estos códigos de recuperación')).toBeVisible();

  await anonPage.goto('/login');
  await anonPage.getByLabel('Correo electrónico').fill(me.user.email);
  await anonPage.getByLabel('Contraseña', { exact: true }).fill(PASSWORD);
  await anonPage.getByRole('button', { name: 'Iniciar sesión' }).click();
  await expect(anonPage.getByText(/Escribe el código de tu app autenticadora/)).toBeVisible();
  await anonPage.getByLabel('Código').fill(totp(secret));
  await anonPage.getByRole('button', { name: 'Verificar' }).click();
  await expect(anonPage.getByRole('heading', { name: 'Pon tu negocio bajo control' })).toBeVisible();

  await page.reload();
  await expect(page.getByText('Esta sesión')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Cerrar todas las demás' })).toBeVisible();
});

test('help shows getting started and the FAQ', async ({ page }) => {
  await page.goto('/help');
  await expect(page.getByRole('heading', { level: 1, name: 'Ayuda' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Primeros pasos' })).toContainText('Importa tus primeros datos');
  await page.getByText('¿Las simulaciones son predicciones?').click();
  await expect(page.getByText(/Son estimaciones con supuestos explícitos/)).toBeVisible();
});
