import './style.css'
import { Core } from './core'
import { ALTERNATIVES, CHECKS, COMPS, EMBEDDED, esc, EXTRA, NETS, PART, PARTS, PRICE_NOTE, RESERVED, STATUS_TEXT, STEPS, type Fact, type Price, type Status } from './data'
import { Device } from './device'
import { Scene3D, VIEWS, type ViewId } from './scene'
import { schematic, SCHEMATIC_CSS } from './schematic'

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as unknown as T
const panel = $('panel'), dock = $('dock'), views = $('views'), wiring = $('wiring')
const SECTIONS = ['modelo', 'armado', 'electronica', 'dispositivo', 'materiales'] as const
type Section = (typeof SECTIONS)[number]

let section: Section = 'modelo'
let selected: string | null = null
let step = -1
const layer = { nombres: true, cotas: false, transparente: false, luz: false, tapa: false }

const scene = new Scene3D($<HTMLCanvasElement>('gl'), document.querySelector<SVGSVGElement>('#overlay')!)
const device = new Device(await Core.load())

// --- Fichas -------------------------------------------------------------------------------------------------

const tag = (s: Status) => `<span class="st ${s}">${STATUS_TEXT[s]}</span>`
const source = (url?: string) => (url ? ` <a href="${esc(url)}" target="_blank" rel="noopener noreferrer">fuente</a>` : '')
const fact = (f: Fact) => `${esc(f.valor)}${source(f.fuente)}${tag(f.estado)}`
const money = (n: number) => `${n.toFixed(2)} USD`
const price = (p: Price) => `${p.usd === null ? '' : `<span class="big">${money(p.usd)}</span> `}${esc(p.presentacion)}. Se usa: ${esc(p.uso)}.${source(p.fuente)}${tag(p.estado)}`

function sheet(id: string): string {
  const p = PART.get(id)!
  const rows: [string, string][] = [
    ['Función', esc(p.funcion)],
    ['Modelo', esc(p.modelo)],
    ['Dimensiones', fact(p.dimensiones)],
    ['Especificaciones', `<ul>${p.especificaciones.map((f) => `<li>${fact(f)}</li>`).join('')}</ul>`],
    ['Conexiones', `<ul>${p.conexiones.map((c) => `<li>${esc(c)}</li>`).join('')}</ul>`],
    ['Consumo', fact(p.consumo)],
    ['Precio', price(p.precio)],
    ['Proveedor', esc(p.proveedor)],
    ['Disponibilidad', fact(p.disponibilidad)],
  ]
  return `<div class="row"><button class="quiet" data-back>Volver</button></div><h2 tabindex="-1">${esc(p.nombre)}</h2>
    <dl class="spec">${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>
    ${p.imprimible && !EMBEDDED ? `<p><a href="exports/stl/${id}.stl" download>STL</a> · <a href="exports/step/${id}.step" download>STEP</a></p>` : ''}`
}

function partList(): string {
  const groups = [...new Set(PARTS.map((p) => p.grupo))].map((g) => [g, PARTS.filter((p) => p.grupo === g)] as const)
  return groups.map(([g, list]) => `<h3>${esc(g)}</h3><ul class="parts">${list.map((p) => `<li><button data-id="${p.id}"><span>${esc(p.nombre)}</span></button></li>`).join('')}</ul>`).join('')
}

const intro = `<h2>Gafas que muestran respuestas frente a tu ojo derecho</h2>
  <p>Escuchan una pregunta o toman una foto, siempre con tu permiso, y la respuesta llega por Wi-Fi. Gira el modelo y toca una pieza para ver su ficha.</p>
  <p class="muted">Las medidas salen del modelo CAD. Cada dato dice si está calculado, visto en una búsqueda o es provisional. Nada se ha fabricado todavía.</p>`

/** En el teléfono el modelo queda fijo arriba: la ficha empieza justo debajo y «Volver» regresa a donde ibas en la lista. */
let listScroll = 0
function placeSheet(open: boolean, was: boolean) {
  if (innerWidth > 900 || open === was) return
  scrollTo({ top: open ? panel.offsetTop - $('stage').offsetHeight : listScroll, behavior: 'instant' })
}

function pick(id: string | null, focus = false) {
  const was = !!selected
  if (id && !was) listScroll = scrollY
  selected = id
  scene.select(id, focus)
  if (section === 'modelo' || section === 'armado') renderPanel()
  placeSheet(!!id, was)
  if (id && focus) panel.querySelector<HTMLElement>('h2')?.focus({ preventScroll: true })
}

function assemblyPanel(): string {
  return `<h2>Construcción en ${STEPS.length} pasos</h2>
    <p>Reproduce la secuencia completa, o toca un paso para ir a él.</p>
    <ol class="steps">${STEPS.map((s, i) => `<li><button data-step="${i}"${i === step ? ' aria-current="step"' : ''}>${i + 1}. ${esc(s.titulo)}${i === step ? `<small>${esc(s.texto)}</small>` : ''}</button></li>`).join('')}</ol>`
}

const PINS: Record<string, string> = { mcu: 'XIAO', usb: 'USB', oled: 'OLED', led: 'LED', r1: 'R1', sa: 'Botón A', sb: 'Botón B', sp: 'Privacidad', cam: 'Cámara', mic: 'Micrófono' }
const ends = (nodes: string[]) => nodes.map((n) => { const [c, ...pin] = n.split('.'); return `${PINS[c]} ${pin.join('.')}` }).join(' ↔ ')

function wiringPanel(net: string | null): string {
  const n = NETS.find((v) => v.id === net)
  return `${n ? `<div class="row"><button class="quiet" data-back>Volver</button></div><h2>${esc(n.nombre)}</h2><p>${esc(ends(n.nodos))}</p><p>${esc(n.nota)}</p>` : `<h2>Diagrama electrónico</h2><p>Toca un cable o un componente. Todo trabaja a 3.3 V y la única energía entra por USB-C: no hay batería de litio.</p>`}
    <h3>Conexiones</h3><ul class="parts netlist">${NETS.map((v) => `<li><button data-net="${v.id}"><span>${esc(v.nombre)}<small>${esc(v.id === 'GND' ? 'Común a todos' : ends(v.nodos))}</small></span></button></li>`).join('')}</ul>
    <h3>Comprobaciones automáticas</h3><ul class="checks">${CHECKS.map((c) => `<li class="${c.ok ? '' : 'bad'}">${esc(c.nombre)}<small>${esc(c.detalle)}</small></li>`).join('')}</ul>
    <p class="muted">Revisan el diseño contra las hojas de datos disponibles y contra el firmware. No sustituyen la medición con multímetro antes de encender.</p>
    <h3>Pines que se dejan libres</h3><ul class="checks">${RESERVED.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>`
}

let net: string | null = null
function selectNet(id: string | null) {
  net = id
  renderPanel()
  wiring.classList.toggle('has-sel', !!id)
  wiring.querySelectorAll<HTMLElement>('.net').forEach((g) => g.classList.toggle('on', g.dataset.net === id))
  const pieces = new Set(NETS.find((n) => n.id === id)?.nodos.map((n) => COMPS.find((c) => c.id === n.split('.')[0])!.pieza))
  wiring.querySelectorAll<HTMLElement>('.part').forEach((g) => g.classList.toggle('on', pieces.has(g.dataset.part!)))
}

function materials(): string {
  const bought = [...PARTS.map((p) => ({ nombre: p.nombre, precio: p.precio, proveedor: p.proveedor })).filter((p) => p.precio.usd !== null), ...EXTRA]
  const total = bought.reduce((n, p) => n + p.precio.usd!, 0)
  const free = PARTS.filter((p) => p.precio.usd === null)
  const files = ['stl', 'step']
  return `<h2>Materiales y costos</h2>
    <p>Comprar todo por separado suma cerca de <strong>${money(total)}</strong>, sin envío ni impuestos. Varias compras traen piezas de sobra: con material reciclado o compartido el costo real baja bastante. ${esc(PRICE_NOTE)}</p>
    <div class="scroll" tabindex="0" role="region" aria-label="Tabla de materiales"><table><thead><tr><th>Pieza</th><th class="num">Precio</th><th>Presentación</th><th>Se usa</th><th>Proveedor</th><th>Estado</th></tr></thead>
    <tbody>${bought.map((p) => `<tr><td>${esc(p.nombre)}</td><td class="num">${p.precio.usd!.toFixed(2)}</td><td>${esc(p.precio.presentacion)}</td><td>${esc(p.precio.uso)}</td><td>${esc(p.proveedor)}${source(p.precio.fuente)}</td><td>${tag(p.precio.estado)}</td></tr>`).join('')}</tbody>
    <tfoot><tr><td>Total en USD</td><td class="num">${total.toFixed(2)}</td><td colspan="4">Precios vistos el 26 de diciembre de 2026</td></tr></tfoot></table></div>
    <p class="muted">Sin costo aparte: ${free.map((p) => esc(p.nombre.toLowerCase())).join(', ')}.</p>
    <h3>Alternativas revisadas</h3>
    <div class="scroll" tabindex="0" role="region" aria-label="Tabla de alternativas"><table><thead><tr><th>Opción</th><th>Precio (USD)</th><th>Decisión</th><th>Por qué</th></tr></thead><tbody>${ALTERNATIVES.map((a) => `<tr><td>${esc(a.nombre)}</td><td>${esc(a.precio_usd)}</td><td>${esc(a.veredicto)}</td><td>${esc(a.razon)}${source(a.fuente ?? undefined)}</td></tr>`).join('')}</tbody></table></div>
    <h3>Archivos</h3>
    ${EMBEDDED ? '<p>Los archivos STL, STEP, GLB, el diagrama en PDF y el firmware están en la carpeta <code>eurelio-vision</code> del repositorio. Desde esta página publicada no se pueden descargar.</p>' : `<ul class="files">
      <li><a href="exports/glb/eurelio-vision-v1.glb" download>Modelo completo (GLB)</a></li><li><a href="exports/step/eurelio-vision-v1-ensamble.step" download>Ensamble (STEP)</a></li>
      <li><a href="exports/diagramas/eurelio-vision-v1.pdf" download>Diagrama (PDF)</a></li><li><a href="exports/diagramas/eurelio-vision-v1.svg" download>Diagrama (SVG)</a></li><li><a href="exports/tablas/bom.csv" download>Materiales (CSV)</a></li>
      ${PARTS.filter((p) => p.imprimible).map((p) => `<li>${esc(p.nombre)}: ${files.map((f) => `<a href="exports/${f}/${p.id}.${f}" download>${f.toUpperCase()}</a>`).join(' · ')}</li>`).join('')}</ul>`}`
}

// --- Escenario ----------------------------------------------------------------------------------------------

function renderPanel() {
  if (section === 'dispositivo') return
  panel.innerHTML = section === 'electronica' ? wiringPanel(net) : selected ? sheet(selected) : section === 'armado' ? assemblyPanel() : intro + partList()
  if (innerWidth > 900) panel.scrollTop = 0
}

let current: ViewId = 'heroe'
function setView(v: ViewId) {
  if (v === 'dentro' || current === 'dentro') { layer.transparente = v === 'dentro'; applyLayers(); renderDock() }
  current = v
  if (v === 'explosion') scene.setExplode(1)
  else if (scene.explodeValue > 0 && (v === 'interior' || v === 'dentro')) scene.setExplode(0)
  if (selected) pick(null)
  scene.go(v)
  renderViews()
  const r = dock.querySelector<HTMLInputElement>('#explode')
  if (r) r.value = String(scene.explodeValue)
}

function renderViews() {
  const list = (Object.keys(VIEWS) as ViewId[]).filter((v) => (VIEWS[v].nombre || v === 'controles') && (section === 'dispositivo' || VIEWS[v].nombre) && (section === 'modelo' || (section === 'dispositivo' && ['controles', 'heroe', 'interior'].includes(v))))
  views.innerHTML = list.map((v) => `<button class="chip" data-view="${v}" aria-pressed="${v === current}">${VIEWS[v].nombre || 'Controles'}</button>`).join('')
}

const LAYERS: [keyof typeof layer, string][] = [['nombres', 'Nombres'], ['cotas', 'Medidas'], ['transparente', 'Ver por dentro'], ['luz', 'Recorrido de la luz'], ['tapa', 'Abrir tapa']]
function applyLayers() {
  scene.labels = layer.nombres
  scene.measures = layer.cotas
  scene.setXray(layer.transparente)
  scene.setRays(layer.luz && section === 'modelo')
  scene.setShutter(layer.tapa)
}

function renderDock() {
  if (section === 'armado') {
    dock.innerHTML = `<div class="timeline"><button class="chip" data-play="1">Armar</button><button class="chip" data-play="-1">Desarmar</button><input id="time" type="range" min="0" max="${STEPS.length}" step="0.01" value="0" aria-label="Avance del armado"></div>`
    dock.querySelector<HTMLInputElement>('#time')!.oninput = (e) => { scene.play(0); scene.setAssembly(+(e.target as HTMLInputElement).value) }
  } else if (section === 'modelo') {
    dock.innerHTML = `<label class="slide">Separar <input id="explode" type="range" min="0" max="1" step="0.01" value="${scene.explodeValue}"></label>` + LAYERS.map(([k, name]) => `<button class="chip" data-layer="${k}" aria-pressed="${layer[k]}">${name}</button>`).join('')
    dock.querySelector<HTMLInputElement>('#explode')!.oninput = (e) => scene.setExplode(+(e.target as HTMLInputElement).value, true)
  } else dock.innerHTML = ''
}

scene.onProgress = (t, playing) => {
  const r = dock.querySelector<HTMLInputElement>('#time')
  if (r) r.value = String(t)
  dock.querySelectorAll<HTMLElement>('[data-play]').forEach((b) => b.setAttribute('aria-pressed', String(playing && b.dataset.on === '1')))
  const now = Math.min(STEPS.length - 1, Math.floor(t + 1e-6))
  if (now !== step && section === 'armado') { step = now; if (!selected) renderPanel() }
}

scene.onPick = (id) => {
  if (section === 'dispositivo') {
    if (id === 'boton_a' || id === 'boton_b' || id === 'interruptor') device.press(id)
    return
  }
  pick(id)
}
device.onFrame = () => scene.screenChanged(device.led)

document.addEventListener('click', (e) => {
  const b = (e.target as Element).closest<HTMLElement>('[data-view],[data-layer],[data-play],[data-step],[data-id],[data-back],[data-net],[data-part]')
  if (!b) return
  const d = b.dataset
  if (d.view) setView(d.view as ViewId)
  else if (d.layer) { const k = d.layer as keyof typeof layer; layer[k] = !layer[k]; b.setAttribute('aria-pressed', String(layer[k])); applyLayers() }
  else if (d.play) {
    const was = d.on === '1'
    dock.querySelectorAll<HTMLElement>('[data-play]').forEach((x) => delete x.dataset.on)
    if (!was) d.on = '1'
    pick(null)
    scene.play(was ? 0 : (+d.play as 1 | -1))
  }
  else if (d.step) { scene.play(0); scene.setAssembly(+d.step + (+d.step === STEPS.length - 1 ? 1 : 0.95)) }
  else if (d.id) pick(d.id, true)
  else if (d.back !== undefined) section === 'electronica' ? selectNet(null) : pick(null)
  else if (d.net) selectNet(d.net === net ? null : d.net)
  else if (d.part) { selected = d.part; location.hash = 'modelo' }
})
wiring.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); (e.target as Element).dispatchEvent(new MouseEvent('click', { bubbles: true })) }
})
addEventListener('keydown', (e) => { if (e.key === 'Escape') section === 'electronica' ? selectNet(null) : selected && pick(null) })

function route() {
  const h = location.hash.slice(1) as Section
  section = SECTIONS.includes(h) ? h : 'modelo'
  document.body.dataset.section = section
  document.querySelectorAll('nav a').forEach((a) => (a.getAttribute('href') === `#${section}` ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')))
  document.querySelector('nav [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' })
  if (section !== 'modelo') selected = null
  scene.stopAssembly()
  scene.setExplode(0, true)
  scene.labels = section !== 'dispositivo' && layer.nombres
  step = -1
  renderDock()
  applyLayers()
  if (section === 'dispositivo') { scene.labels = false; device.mount(panel) }
  current = section === 'dispositivo' ? 'controles' : 'heroe'
  renderPanel()
  renderViews()
  scene.select(null)
  if (section === 'armado') scene.setAssembly(STEPS.length)
  else scene.go(current)
  if (section === 'modelo' && selected) pick(selected, true)
  panel.scrollTop = 0
  scrollTo(0, 0)
}

wiring.innerHTML = `<style>${SCHEMATIC_CSS}</style>${schematic(COMPS, NETS)}`
$('materials').innerHTML = materials()
addEventListener('hashchange', route)
scene.load(device.texture).then(() => {
  $('loading').remove()
  document.body.dataset.ready = ''
  device.onFrame()
  route()
}, (err) => { console.error(err); $('loading').textContent = 'No se pudo cargar el modelo. Vuelve a abrir la página.' })
route()
