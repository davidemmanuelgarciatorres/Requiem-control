import AxeBuilder from '@axe-core/playwright';
import { expect, PASSWORD, test, verifyEmailOnServer } from './fixtures';

const OPS = 'ops-e2e@example.com';

test('an anonymous visit is counted and the operator sees it in the platform metrics', async ({ anonPage: page }) => {
  test.setTimeout(90_000);
  // Visitante sin sesión: la página de inicio cuenta una visita, sin cookies ni identificadores.
  const [beacon] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/metrics/visit') && r.request().method() === 'POST'),
    page.goto('/'),
  ]);
  expect(beacon.status()).toBe(204);
  expect(beacon.request().postDataJSON()).toEqual({ path: '/', referrer: '' });
  const cookies = await page.context().cookies();
  expect(cookies).toEqual([]);

  // Operador de la plataforma (correo configurado en el servidor).
  const reg = await page.request.post('/api/auth/register', {
    data: { email: OPS, password: PASSWORD, full_name: 'Operación', organization_name: 'Operación', preferred_language: 'es' },
  });
  if (reg.status() === 409) await page.request.post('/api/auth/login', { data: { email: OPS, password: PASSWORD } });
  verifyEmailOnServer(OPS); // el panel exige el correo verificado
  await page.goto('/platform');
  const tiles = page.getByRole('list', { name: 'Últimos 30 días' });
  await expect(tiles).toBeVisible();
  const visits = Number((await tiles.locator('li', { hasText: 'Visitas' }).locator('.rc-stat__value').innerText()).replace(/\D/g, ''));
  expect(visits).toBeGreaterThanOrEqual(1);
  const plot = page.getByRole('group', { name: /^Visitas por día/ });
  await expect(plot).toBeVisible();
  await plot.focus();
  await page.keyboard.press('End');
  await expect(plot.locator('.rc-columns__tip')).toBeVisible();

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  const axe = await new AxeBuilder({ page }).exclude('canvas').disableRules(['region']).analyze();
  const serious = axe.violations.filter((x) => x.impact === 'serious' || x.impact === 'critical');
  expect(serious.map((v) => `${v.id}: ${v.nodes.slice(0, 2).map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([]);
});
