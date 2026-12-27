// Genera desde data/ los archivos que se entregan: diagrama SVG y PDF, lista de materiales (CSV y
// docs/BOM.md) y docs/especificaciones.md.
// Uso, desde simulator/: node ../tools/export_docs.mjs   (necesita Node 24 y el Chromium de Playwright)
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { schematic, SCHEMATIC_CSS } from '../simulator/src/schematic.ts'

const root = resolve(import.meta.dirname, '..')
const data = (n) => JSON.parse(readFileSync(`${root}/data/${n}.json`, 'utf8'))
const { componentes, redes, reservados } = data('wiring')
const c = data('components'), optics = data('optics'), geometry = data('geometry')
for (const d of ['diagramas', 'tablas']) mkdirSync(`${root}/exports/${d}`, { recursive: true })

// Versión para papel: fondo blanco y colores más oscuros.
const PAPER = `${SCHEMATIC_CSS}
.schematic text{fill:#1b1c1f}.schematic .info{fill:#50555c}.schematic .pin{fill:#33373c}
.schematic .body{fill:#f2f3f5;stroke:#50555c}.schematic .main{fill:#e4e6e9}.schematic .sym{stroke:#1b1c1f}.schematic .term{fill:#fff;stroke:#1b1c1f}
.schematic .net{--c:#1b1c1f}.schematic [data-net=VBUS]{--c:#b3200f}.schematic [data-net="3V3"]{--c:#a83200}.schematic [data-net=SDA],.schematic [data-net=SCL]{--c:#1b558f}
.schematic [data-net=BTN_A],.schematic [data-net=BTN_B],.schematic [data-net=PRIV],.schematic [data-net=REC],.schematic [data-net=REC_LED]{--c:#1d6b41}.schematic [data-net=GND],.schematic [data-net=DVP],.schematic [data-net=PDM]{--c:#50555c}`
const svg = schematic(componentes, redes).replace(/ style="--c:[^"]+"/g, '').replace(/ tabindex="0" role="button"/g, '')
  .replace(/(<svg[^>]*>)/, `$1<title>Eurelio Vision V1, diagrama electrónico</title><style>${PAPER}</style><rect width="1040" height="670" fill="#fff"/>`)
writeFileSync(`${root}/exports/diagramas/eurelio-vision-v1.svg`, svg + '\n')

const { chromium } = createRequire(`${root}/simulator/package.json`)('@playwright/test')
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined })
const page = await browser.newPage()
const esc = (s) => s.replace(/[&<>]/g, (x) => `&#${x.charCodeAt(0)};`)
await page.setContent(`<!doctype html><html lang="es"><meta charset="utf-8"><title>Eurelio Vision V1, diagrama electrónico</title>
<style>@page{size:A4 landscape;margin:12mm}body{font:9.5pt/1.4 "Segoe UI",Roboto,"DejaVu Sans",sans-serif;color:#1b1c1f;margin:0}h1{font-size:15pt;margin:0 0 2mm}svg{width:100%;height:158mm}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:1.3mm 4mm 1.3mm 0;border-bottom:.2mm solid #b9bec4;vertical-align:top}h2{font-size:12pt;break-before:page;margin:0 0 3mm}</style>
<h1>Eurelio Vision V1 · Diagrama electrónico</h1>${svg}
<p>Alimentación única por USB-C, 5 V. Sin batería de litio. Diseño revisado por reglas automáticas; no se ha construido ni medido.</p>
<h2>Conexiones</h2><table><tr><th>Red</th><th>Une</th><th>Nota</th></tr>${redes.map((n) => `<tr><td>${esc(n.nombre)}</td><td>${esc(n.nodos.join(', '))}</td><td>${esc(n.nota)}</td></tr>`).join('')}</table>
<p>${Object.values(reservados).map(esc).join('<br>')}</p></html>`)
await page.pdf({ path: `${root}/exports/diagramas/eurelio-vision-v1.pdf`, preferCSSPageSize: true, printBackground: true })
await browser.close()

const cell = (v) => (/[",\n]/.test(String(v ?? '')) ? `"${String(v).replaceAll('"', '""')}"` : String(v ?? ''))
const STATUS = { busqueda: 'visto en búsqueda', codigo: 'código oficial', calculado: 'calculado', provisional: 'provisional' }
const rows = [['Pieza', 'Grupo', 'Modelo', 'Precio USD', 'Presentación', 'Se usa', 'Estado del precio', 'Fecha', 'Proveedor', 'Disponibilidad', 'Fuente'],
  ...c.piezas.map((p) => [p.nombre, p.grupo, p.modelo, p.precio.usd, p.precio.presentacion, p.precio.uso, STATUS[p.precio.estado], p.precio.fecha, p.proveedor, p.disponibilidad.valor, p.precio.fuente]),
  ...c.extra.map((p) => [p.nombre, 'Impresión', '', p.precio.usd, p.precio.presentacion, p.precio.uso, STATUS[p.precio.estado], p.precio.fecha, p.proveedor, '', ''])]
const total = [...c.piezas, ...c.extra].reduce((n, p) => n + (p.precio.usd ?? 0), 0)
rows.push(['TOTAL sin envío ni impuestos', '', '', total.toFixed(2)])
writeFileSync(`${root}/exports/tablas/bom.csv`, '\ufeff' + rows.map((r) => r.map(cell).join(',')).join('\r\n') + '\r\n')
const link = (u) => (u ? ` [fuente](${u})` : '')
const md = (v) => String(v).replaceAll('|', '/')
const line = (p) => `| ${md(p.nombre)} | ${p.precio.usd === null ? '—' : p.precio.usd.toFixed(2)} | ${md(p.precio.presentacion)} | ${md(p.precio.uso)} | ${md(p.proveedor)}${link(p.precio.fuente)} | ${STATUS[p.precio.estado]} | ${md(p.disponibilidad?.valor ?? 'Pendiente de confirmar')} |`
const HEAD = '| Pieza | USD | Presentación | Se usa | Proveedor | Estado del precio | Disponibilidad |\n|---|--:|---|---|---|---|---|'
const bought = [...c.piezas.filter((p) => p.precio.usd !== null), ...c.extra], other = c.piezas.filter((p) => p.precio.usd === null)
writeFileSync(`${root}/docs/BOM.md`, `# Lista de materiales

> Generado desde \`data/components.json\` por \`tools/export_docs.mjs\`. No lo edites a mano. También en [CSV](../exports/tablas/bom.csv).

${c.aviso}

## Se compra

${HEAD}
${bought.map(line).join('\n')}
| **Total sin envío ni impuestos** | **${total.toFixed(2)}** | | | | | |

## Incluido en otra compra o impreso

${HEAD}
${other.map(line).join('\n')}

## Alternativas revisadas

| Opción | USD | Decisión | Por qué |
|---|---|---|---|
${c.alternativas.map((a) => `| ${md(a.nombre)} | ${md(a.precio_usd)} | ${md(a.veredicto)} | ${md(a.razon)}${link(a.fuente)} |`).join('\n')}
`)
const cellFact = (f) => `${md(f.valor)} (${STATUS[f.estado]})${link(f.fuente)}`
writeFileSync(`${root}/docs/especificaciones.md`, `# Especificaciones técnicas

> Generado desde \`data/\` por \`tools/export_docs.mjs\`. Es la misma información de las fichas del simulador.

Cada dato dice de dónde sale: **visto en búsqueda** (resultado de buscador, sin abrir la hoja de datos), **código oficial**
(repositorio del fabricante), **calculado** (modelo CAD o fórmula) o **provisional** (supuesto por confirmar midiendo).

## Óptica

${optics.aviso}

| Dato | Valor |
|---|---|
| Lente | Biconvexa Ø${optics.diametro_lente_mm} mm, focal de ${optics.focal_mm} mm |
| Campo visual | ${optics.campo_visual_h_grados}° × ${optics.campo_visual_v_grados}° |
| Imagen virtual | A ${optics.imagen_virtual_al_ojo_mm} mm del ojo, aumento de ${optics.aumento}× |
| Altura de una letra | ${optics.altura_letra_grados}° |
| Distancia de la lente al ojo por el eje | ${optics.relieve_ocular_mm} mm |
| Movimiento permitido del ojo | ${optics.caja_ocular_h_mm} × ${optics.caja_ocular_v_mm} mm |
| Borrosidad en la orilla | ${optics.nitidez.at(-1).mancha_px_enfoque_fijo} píxeles, enfocado al centro |

Se descartó la lente ${optics.descartado.lente}: ${optics.descartado.motivo}

## Dispositivo

| Dato | Valor |
|---|---|
| Procesador | ESP32-S3, 8 MB de PSRAM y 8 MB de flash |
| Pantalla | 64 × 32 píxeles, 4 renglones de 10 letras |
| Audio | WAV mono, 16 kHz, 16 bits, hasta 8 s |
| Foto | JPEG de 640 × 480 |
| Conexión | Wi-Fi de 2.4 GHz con el puente; USB-C para energía y programación |
| Energía | 5 V por USB-C, pico estimado de 362 mA. Sin batería |
| Firmware | 1.26 MB de 3.34 MB disponibles; 61 kB de RAM estática |
| Tamaño del armazón | ${geometry.armazon.caja_mm.join(' × ')} mm |
| Piezas impresas | ${c.piezas.filter((p) => p.imprimible).length} archivos, ${Object.values(geometry).reduce((n, g) => n + (g.masa_pla_g ?? 0), 0).toFixed(0)} g en PLA macizo |

## Piezas

${c.piezas.map((p) => `### ${p.nombre}

${p.funcion}

- **Modelo:** ${p.modelo}
- **Dimensiones:** ${cellFact(p.dimensiones)}
${p.especificaciones.map((f) => `- ${cellFact(f)}`).join('\n')}
- **Conexiones:** ${p.conexiones.join('; ')}
- **Consumo:** ${cellFact(p.consumo)}
`).join('\n')}`)
console.log(`Diagrama SVG y PDF, y ${c.piezas.length + c.extra.length} renglones de materiales. Total ${total.toFixed(2)} USD`)
