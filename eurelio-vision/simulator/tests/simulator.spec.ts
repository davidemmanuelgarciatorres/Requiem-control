import { spawn } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

const root = resolve(import.meta.dirname, '../..')
const file = `file://${root}/simulador.html`
const data = (name: string) => JSON.parse(readFileSync(`${root}/data/${name}.json`, 'utf8'))

async function open(page: Page, url = file) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  await page.goto(url)
  await expect(page.locator('body[data-ready]')).toBeAttached({ timeout: 30_000 })
  return errors
}
const go = (page: Page, name: string) => page.locator('nav').getByRole('link', { name }).click()
const lcd = (page: Page) => page.locator('#lcd').evaluate((c: HTMLCanvasElement) => c.toDataURL())

test('abre sin errores, sin internet y sin desbordarse', async ({ page, context }) => {
  await context.setOffline(true)
  const errors = await open(page)
  for (const name of ['Modelo', 'Armado', 'Electrónica', 'Dispositivo', 'Materiales']) {
    await go(page, name)
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), name).toBeLessThanOrEqual(0)
  }
  expect(errors).toEqual([])
})

test('funciona publicado dentro de un marco sin red', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  await page.route('http://eurelio.test/**', (r) => r.request().url().endsWith('/marco')
    ? r.fulfill({ contentType: 'text/html', body: '<iframe src="/" sandbox="allow-scripts" style="width:100%;height:700px;border:0"></iframe>' })
    : r.fulfill({ contentType: 'text/html', body: readFileSync(`${root}/simulador.html`), headers: { 'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'" } }))
  await page.goto('http://eurelio.test/marco')
  const frame = page.frameLocator('iframe')
  await expect(frame.locator('body[data-ready]')).toBeAttached({ timeout: 30_000 })
  await frame.locator('nav').getByRole('link', { name: 'Materiales' }).click()
  await expect(frame.locator('#materials')).toContainText('no se pueden descargar')
  expect(errors).toEqual([])
})

test('cada pieza tiene ficha con los datos pedidos', async ({ page }) => {
  await open(page)
  const parts = data('components').piezas
  expect(await page.locator('[data-id]').count()).toBe(parts.length)
  const sheets = await page.evaluate((ids: string[]) => ids.map((id) => {
    document.querySelector<HTMLElement>(`[data-id="${id}"]`)!.click()
    const all = (q: string) => [...document.querySelectorAll<HTMLElement>(q)].map((e) => e.innerText.trim())
    const sheet = { title: all('#panel h2')[0], keys: all('.spec > div > dt'), values: all('.spec > div > dd') }
    document.querySelector<HTMLElement>('[data-back]')!.click()
    return sheet
  }), parts.map((p: { id: string }) => p.id))
  sheets.forEach((s, i) => {
    expect(s.title).toBe(parts[i].nombre)
    expect(s.keys).toEqual(['Función', 'Modelo', 'Dimensiones', 'Especificaciones', 'Conexiones', 'Consumo', 'Precio', 'Proveedor', 'Disponibilidad'])
    for (const v of s.values) expect(v.length, s.title).toBeGreaterThan(2)
  })
})

test('la ficha se abre desde el principio y «Volver» regresa a la lista', async ({ page }) => {
  await open(page)
  await page.locator('[data-id="xiao"]').click()
  await expect(page.locator('#panel h2')).toBeInViewport({ ratio: 1 })
  const stage = (await page.locator('#stage').boundingBox())!, title = (await page.locator('#panel h2').boundingBox())!
  if (page.viewportSize()!.width < 900) expect(title.y).toBeGreaterThanOrEqual(stage.y + stage.height)
  await page.getByRole('button', { name: 'Volver' }).click()
  if (page.viewportSize()!.width < 900) await expect(page.locator('[data-id="xiao"]')).toBeInViewport()
})

test('tocar el modelo elige una pieza', async ({ page }) => {
  await open(page)
  await page.waitForTimeout(1500)
  const box = (await page.locator('#gl').boundingBox())!
  for (const [x, y] of [[0.42, 0.52], [0.45, 0.45], [0.4, 0.5], [0.5, 0.5]]) {
    await page.mouse.click(box.x + box.width * x, box.y + box.height * y)
    if (await page.locator('.spec').count()) break
  }
  await expect(page.locator('.spec')).toBeVisible()
})

test('las vistas y capas cambian la imagen', async ({ page }) => {
  await open(page)
  const seen = new Set<string>()
  for (const v of ['heroe', 'atras', 'explosion', 'interior', 'dentro']) {
    await page.locator(`[data-view="${v}"]`).click()
    await expect(page.locator(`[data-view="${v}"]`)).toHaveAttribute('aria-pressed', 'true')
    await page.waitForTimeout(1300)
    seen.add((await page.locator('#gl').screenshot()).toString('base64'))
  }
  expect(seen.size).toBe(5)
})

test('la secuencia de armado recorre los nueve pasos y se puede desarmar', async ({ page }) => {
  await open(page)
  await go(page, 'Armado')
  await expect(page.locator('[data-step]')).toHaveCount(9)
  await expect(page.locator('[aria-current=step]')).toContainText('Resultado final')
  for (let i = 0; i < 9; i++) {
    await page.locator(`[data-step="${i}"]`).click()
    await expect(page.locator('[aria-current=step]')).toContainText(data('assembly').pasos[i].titulo)
  }
  await page.getByRole('button', { name: 'Desarmar', exact: true }).click()
  await expect.poll(() => page.locator('#time').inputValue().then(Number), { timeout: 40_000 }).toBeLessThan(8)
  await page.getByRole('button', { name: 'Desarmar', exact: true }).click()
  const stopped = await page.locator('#time').inputValue()
  await page.waitForTimeout(400)
  expect(await page.locator('#time').inputValue()).toBe(stopped)
})

test('el diagrama muestra todas las redes y lleva a la ficha', async ({ page }) => {
  await open(page)
  await go(page, 'Electrónica')
  for (const n of data('wiring').redes) {
    await expect(page.locator(`#wiring [data-net="${n.id}"]`)).toHaveCount(1)
    await page.locator(`#panel [data-net="${n.id}"]`).click()
    await expect(page.locator(`#wiring [data-net="${n.id}"]`)).toHaveClass(/on/)
    await expect(page.locator('#panel h2')).toHaveText(n.nombre)
  }
  await page.locator('#wiring [data-part="oled"]').press('Enter')
  await expect(page.locator('#panel h2')).toHaveText('Pantalla OLED de 0.49″')
})

test('nada se captura sin privacidad abierta y permiso', async ({ page }) => {
  await open(page)
  await go(page, 'Dispositivo')
  const state = page.locator('#dev-state')
  await expect(state).toHaveText('Privado')
  await page.locator('#key-a').click()
  await expect(state).toHaveText('Privado')
  await page.locator('#key-p').click()
  await expect(state).toHaveText('En espera')
  await page.locator('#key-a').click()
  await expect(state).toHaveText('Pide permiso')
  await page.locator('#key-b').click()
  await expect(state).toHaveText('En espera')
  await expect(page.locator('#log')).not.toContainText('Permiso dado')
  const before = await lcd(page)
  await page.locator('#key-a').click()
  await page.locator('#key-a').click()
  await expect(state).toContainText('LED de captura encendido')
  await expect(state).toContainText('Respuesta', { timeout: 25_000 })
  expect(await lcd(page)).not.toBe(before)
  await page.locator('#key-b').click()
  await page.locator('#key-a').click()
  await page.locator('#key-p').click()
  await expect(state).toHaveText('Privado')
})

test('rechaza preguntas médicas y obedece comandos de voz', async ({ page }) => {
  await open(page)
  await go(page, 'Dispositivo')
  await page.locator('#key-p').click()
  await expect(page.locator('#dev-state')).toHaveText('En espera')
  await page.locator('#phrase').selectOption('qué medicamento debo tomar')
  await page.locator('#key-a').click(); await page.locator('#key-a').click()
  await expect(page.locator('#log')).toContainText('rechazada', { timeout: 25_000 })
  await page.locator('#key-b').click()
  await page.locator('#phrase').selectOption('tomar foto')
  await page.locator('#key-a').click(); await page.locator('#key-a').click()
  await expect(page.locator('#dev-state')).toHaveText('Pide permiso', { timeout: 25_000 })
})

test('pruebas de pantalla, cámara, micrófono y corte de enlace', async ({ page }) => {
  await open(page)
  await go(page, 'Dispositivo')
  await page.locator('#key-p').click()
  await expect(page.locator('#dev-state')).toHaveText('En espera')
  await page.locator('[data-test=pantalla]').click()
  await expect(page.locator('#dev-state')).toHaveText('Prueba de pantalla')
  await page.locator('#key-b').click()
  for (const [id, result] of [['foto', '#local img'], ['audio', '#local svg']]) {
    await page.locator(`[data-test=${id}]`).click()
    await expect(page.locator('#dev-state')).toHaveText('Pide permiso')
    await page.locator('#key-a').click()
    await expect(page.locator(result)).toBeVisible({ timeout: 25_000 })
    await expect(page.locator('#dev-state')).toHaveText('En espera', { timeout: 25_000 })
  }
  await page.getByRole('button', { name: 'Cortar el enlace' }).click()
  await expect(page.locator('#net')).toContainText('Sin enlace')
})

test('habla con el puente real', async ({ page }) => {
  const port = 20_000 + (process.pid % 20_000)
  const token = 'token-de-prueba-123'
  const bridge = spawn('python3', [`${root}/bridge/server.py`, '--port', String(port)], { env: { ...process.env, EURELIO_TOKEN: token }, stdio: 'ignore' })
  try {
    await expect.poll(() => fetch(`http://127.0.0.1:${port}/health`).then((r) => r.ok, () => false)).toBe(true)
    await open(page, `http://localhost:${port}/`)
    await go(page, 'Dispositivo')
    await page.locator('#token').fill('token-equivocado')
    await page.getByRole('button', { name: 'Conectar' }).click()
    await expect(page.locator('#bridge-msg')).toHaveText('Token incorrecto')
    await page.locator('#token').fill(token)
    await page.getByRole('button', { name: 'Conectar' }).click()
    await expect(page.locator('#net')).toContainText('Local, en línea')
    await page.locator('#key-p').click()
    await expect(page.locator('#dev-state')).toHaveText('En espera')
    await page.locator('#key-a').click(); await page.locator('#key-a').click()
    await expect(page.locator('#dev-state')).toContainText('Respuesta', { timeout: 25_000 })
    await page.locator('#key-b').click(); await page.locator('#key-b').click(); await page.locator('#key-a').click()
    await expect(page.locator('#dev-state')).toContainText('Respuesta', { timeout: 25_000 })
    const m = await (await fetch(`http://127.0.0.1:${port}/v1/monitor`, { headers: { Authorization: `Bearer ${token}` } })).json()
    expect(m.equipos[0].id).toBe('EV-NAVEGADOR')
    expect(m.registro.map((r: { evento: string }) => r.evento)).toEqual(['text', 'image'])
  } finally { bridge.kill() }
})

test('los archivos de descarga existen', async ({ page }) => {
  await open(page)
  await go(page, 'Materiales')
  const links = await page.locator('.files a').evaluateAll((a) => a.map((x) => decodeURI((x as HTMLAnchorElement).getAttribute('href')!)))
  expect(links.length).toBeGreaterThan(28)
  for (const l of links) expect(existsSync(`${root}/${l}`), l).toBe(true)
})
