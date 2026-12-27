import { readFileSync } from 'node:fs'
import { createServer, type IncomingMessage } from 'node:http'
import type { AddressInfo } from 'node:net'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'

// La página que sirve el ESP32, probada contra un servidor de mentira con el contrato de firmware/src/panel.cpp.
const src = resolve(import.meta.dirname, '../../firmware/src')
const header = readFileSync(`${src}/panel_html.h`, 'utf8')
const html = header.slice(header.indexOf('R"HTML(') + 7, header.lastIndexOf(')HTML"'))
const firmware = readFileSync(`${src}/panel.cpp`, 'utf8')

const read = async (r: IncomingMessage) => { let s = ''; for await (const c of r) s += c; return s }

test('los campos que lee la página existen en el firmware', () => {
  const used = new Set([...html.matchAll(/\bs\.(?:config\.)?([a-z_]+)/g)].map((m) => m[1]))
  for (const f of used) expect(firmware, f).toContain(`"${f}"`)
})

test('PIN, configuración y prueba de micrófono', async ({ page }) => {
  let saved: Record<string, unknown> | null = null
  let asked = ''
  const config = { ssid: 'Casa', bridge: 'http://192.168.1.50:8787', contrast: 200, mirror_h: false, mirror_v: true, has_password: true, has_token: false }
  const server = createServer(async (q, r) => {
    const json = (code: number, o: unknown) => r.writeHead(code, { 'Content-Type': 'application/json' }).end(JSON.stringify(o))
    if (q.url === '/') return r.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }).end(html)
    if (q.headers['x-eurelio-pin'] !== '123456') return json(401, { error: 'PIN incorrecto' })
    if (q.url === '/api/status') return json(200, { online: true, latency_ms: 35, ip: '192.168.1.60', rssi: -51, display: true, camera: '<img src=x onerror=alert(1)>', heap: 200000, psram: 7e6, uptime_s: 120, firmware: '1.0.0', result: asked ? 'audio' : '', config })
    if (q.url === '/api/test') { asked = JSON.parse(await read(q)).what; return json(200, {}) }
    if (q.url === '/api/test/result') return r.writeHead(200, { 'Content-Type': 'audio/wav', 'X-Eurelio-Dbfs': '-24' }).end('RIFF')
    if (q.url === '/api/config') { saved = JSON.parse(await read(q)); return json(200, { restart: true }) }
    return json(404, {})
  })
  await new Promise<void>((ok) => server.listen(0, '127.0.0.1', ok))
  try {
    await page.goto(`http://127.0.0.1:${(server.address() as AddressInfo).port}/`)
    await page.fill('#pin', '000000')
    await page.getByRole('button', { name: 'Entrar' }).click()
    await expect(page.locator('#msg')).toHaveText('PIN incorrecto')
    await page.fill('#pin', '123456')
    await page.getByRole('button', { name: 'Entrar' }).click()
    await expect(page.locator('#st')).toContainText('En línea, 35 ms')
    await expect(page.locator('#st img')).toHaveCount(0)
    await expect(page.locator('#ssid')).toHaveValue('Casa')
    await expect(page.locator('#mirror_v')).toBeChecked()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await page.getByRole('button', { name: 'Micrófono' }).click()
    await expect(page.locator('#msg')).toContainText('-24 dBFS', { timeout: 8000 })
    expect(asked).toBe('mic')
    await page.fill('#token', 'nuevo-token-123')
    await page.getByRole('button', { name: 'Guardar' }).click()
    await expect(page.locator('#msg')).toContainText('se reinician')
    expect(saved).toMatchObject({ ssid: 'Casa', token: 'nuevo-token-123' })
    expect(saved).not.toHaveProperty('password')
  } finally { server.close() }
})
