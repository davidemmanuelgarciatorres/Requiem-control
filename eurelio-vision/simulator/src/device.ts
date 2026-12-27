import { ACT, Core, EV, paint, SCREENS } from './core'
import { esc, RULES } from './data'

type Reply = { kind: 'answer' | 'command'; text?: string; name?: string; demo?: boolean; blocked?: boolean; transcript?: string }

const plain = (s: string) => s.toLowerCase().normalize('NFD').replace(/\p{Mn}/gu, '').replace(/\s+/g, ' ')
const hit = (list: string[], s: string) => list.some((p) => new RegExp(p).test(plain(s)))
const COMMAND_EVENT: Record<string, number> = { photo: EV.REQ_PHOTO, ask: EV.REQ_AUDIO, next: EV.NEXT, repeat: EV.REPEAT, close: EV.CLOSE }

/** Mismo criterio que bridge/server.py, con las mismas reglas (data/rules.json). */
export function demoBridge(question: string): Reply {
  const q = plain(question).replace(/^[ .,;:!?¿¡]+|[ .,;:!?¿¡]+$/g, '')
  const cmd = RULES.comandos.find((c) => new RegExp(c.patron).test(q))
  if (cmd) return { kind: 'command', name: cmd.nombre, transcript: question }
  if (hit(RULES.preguntas_bloqueadas, question)) return { kind: 'answer', text: RULES.negativa, demo: true, blocked: true, transcript: question }
  const s = RULES.escenarios.find((e) => e.claves.some((k) => q.includes(k)))
  return { kind: 'answer', text: s?.respuesta ?? `Respuesta de demostración. ${RULES.ayuda}`, demo: true, transcript: question }
}

/** Imagen dibujada, no una foto: ninguna cámara se usa en el simulador. */
function fakePhoto() {
  const c = Object.assign(document.createElement('canvas'), { width: 320, height: 240 })
  const g = c.getContext('2d')!
  g.fillStyle = '#8f959c'; g.fillRect(0, 0, 320, 240)
  g.fillStyle = '#c9b18f'; g.fillRect(0, 150, 320, 90)
  g.fillStyle = '#2f6fb0'; g.fillRect(110, 95, 96, 78); g.fillStyle = '#4b8bcb'; g.fillRect(110, 95, 96, 16)
  g.fillStyle = '#e9eaec'; g.fillRect(36, 120, 44, 58); g.fillStyle = '#ff4f00'; g.fillRect(44, 134, 28, 8)
  g.fillStyle = '#141517'; g.font = '600 15px sans-serif'; g.fillText('Imagen ficticia', 10, 228)
  return c
}

const SAY = [...RULES.frases, 'qué hay en el inventario', 'repetir', 'léeme la lista de verificación']

export class Device {
  readonly texture = Object.assign(document.createElement('canvas'), { width: 64 * 8, height: 32 * 8 })
  onFrame: () => void = () => {}
  private privacy = true
  private link = true
  private live: { token: string } | null = null
  private phrase = SAY[0]
  private latency = 0
  private sent = 0
  private photo = false
  private log: { t: string; text: string; mark?: boolean }[] = []
  private last = ''
  private job = 0
  private root: HTMLElement | null = null
  private local: { kind: 'foto' | 'audio'; url?: string; db?: number; wave?: Int16Array } | null = null

  constructor(private core: Core) {
    this.core.init(this.now())
    this.core.event(EV.LINK_UP, this.now())
    this.note('Encendido en privado: cámara y micrófono bloqueados')
    this.loop()
  }

  private now() { return Math.round(performance.now()) >>> 0 }
  get led() { return this.core.led }
  get isPrivate() { return this.privacy }
  get screen() { return this.core.screen }

  private note(text: string, mark = false) {
    this.log.unshift({ t: new Date().toLocaleTimeString('es', { hour12: false }), text, mark })
    this.log.length = Math.min(this.log.length, 40)
  }

  press(which: 'boton_a' | 'boton_b' | 'interruptor') {
    if (which === 'interruptor') {
      this.privacy = !this.privacy
      this.send(this.privacy ? EV.PRIVACY_ON : EV.PRIVACY_OFF)
      this.note(this.privacy ? 'Privacidad cerrada: nada se puede capturar' : 'Privacidad abierta: se puede pedir permiso')
    } else this.send(which === 'boton_a' ? EV.A : EV.B)
  }

  private send(event: number) {
    this.core.event(event, this.now())
    this.act()
    this.refresh(true)
  }

  private act() {
    for (let a; (a = this.core.action()); ) {
      const job = ++this.job
      if (a === ACT.START_AUDIO || a === ACT.TAKE_PHOTO) {
        const photo = (this.photo = a === ACT.TAKE_PHOTO)
        this.note(photo ? 'Permiso dado: se toma una foto ficticia' : 'Permiso dado: se graba audio ficticio', true)
        setTimeout(() => { if (job === this.job) { this.send(EV.CAPTURED) } }, photo ? 1400 : 3200)
      } else if (a === ACT.STOP_AUDIO) this.send(EV.CAPTURED)
      else if (a === ACT.DISCARD) this.note('Captura borrada de la memoria')
      else if (a === ACT.KEEP_LOCAL) this.keepLocal()
      else if (a === ACT.SEND) void this.ask(job, this.photo)
    }
  }

  private async ask(job: number, photo: boolean) {
    const start = performance.now()
    let reply: Reply | null = null
    try {
      if (this.live) {
        // La voz se manda como texto (el simulador no usa tu micrófono); la foto, como imagen ficticia.
        const body = photo ? await new Promise<Blob | null>((ok) => fakePhoto().toBlob(ok, 'image/jpeg', 0.85)) : JSON.stringify({ text: this.phrase })
        const headers = { Authorization: `Bearer ${this.live.token}`, 'X-Eurelio-Device': 'EV-NAVEGADOR', ...(photo && { 'X-Eurelio-Consent': 'boton-a' }) }
        const r = await fetch(photo ? '/v1/ask/image' : '/v1/ask/text', { method: 'POST', headers, body })
        if (r.ok) reply = (await r.json()) as Reply
      } else {
        await new Promise((ok) => setTimeout(ok, 700))
        reply = photo ? { kind: 'answer', demo: true, text: 'Foto recibida y borrada. Descripción ficticia: mesa de trabajo con una caja azul.' } : demoBridge(this.phrase)
      }
    } catch { /* sin conexión: se avisa abajo */ }
    if (job !== this.job || this.core.screen !== 4) return
    this.latency = Math.round(performance.now() - start)
    this.sent++
    if (!reply) { this.note('El puente no respondió'); return this.send(EV.SEND_FAIL) }
    if (reply.transcript) this.note(`Voz: «${reply.transcript}»`)
    if (reply.kind === 'command') { this.note(`Comando reconocido: ${reply.name}`); return this.send(COMMAND_EVENT[reply.name ?? ''] ?? EV.CLOSE) }
    if (reply.blocked) this.note('Pregunta médica rechazada por el filtro de uso', true)
    this.core.answer(reply.text ?? '', reply.demo !== false, this.now())
    this.refresh(true)
  }

  /** Captura de prueba: sigue el mismo permiso, pero el resultado se queda en el panel. */
  private keepLocal() {
    if (this.photo) {
      const c = fakePhoto()
      this.local = { kind: 'foto', url: c.toDataURL('image/jpeg', 0.85) }
    } else {
      const wave = Int16Array.from({ length: 280 }, (_, i) => 5200 * Math.sin(i / 5.7) * (0.35 + 0.65 * Math.abs(Math.sin(i / 60))) + 700 * Math.sin(i * 1.9))
      this.local = { kind: 'audio', wave, db: this.core.dbfs(wave) }
    }
    this.note(`Prueba de ${this.local.kind === 'foto' ? 'cámara' : 'micrófono'} completada`)
  }

  private loop() {
    setInterval(() => { this.core.tick(this.now()); this.act(); this.refresh(false) }, 100)
  }

  private refresh(force: boolean) {
    const fb = this.core.pixels()
    let key = `${this.core.screen}${this.core.led}`
    for (let i = 0; i < fb.length; i++) key += String.fromCharCode(fb[i])
    if (!force && key === this.last) return
    this.last = key
    paint(this.texture.getContext('2d')!, fb, 8, 1, '#dff4ff', '#000')
    this.onFrame()
    if (this.root?.isConnected) this.update()
  }

  mount(root: HTMLElement) {
    this.root = root
    root.innerHTML = `
      <h2>Prueba el dispositivo</h2>
      <p>Corre el mismo núcleo que lleva el firmware, con datos ficticios. Abre primero la privacidad y luego oprime A.</p>
      <canvas id="lcd" width="512" height="256" role="img" aria-label="Pantalla de las gafas"></canvas>
      <p id="dev-state" role="status"></p>
      <div class="keys">
        <button id="key-a">A <small>sí, siguiente</small></button>
        <button id="key-b">B <small>no, cerrar</small></button>
        <button id="key-p" role="switch"><span>Privacidad</span><small></small></button>
      </div>
      <label for="phrase">Lo que dirías al micrófono</label>
      <select id="phrase">${SAY.map((s) => `<option>${esc(s)}</option>`).join('')}</select>
      <h3>Pruebas de hardware</h3>
      <div class="row"><button class="quiet" data-test="pantalla">Pantalla</button><button class="quiet" data-test="foto">Cámara</button><button class="quiet" data-test="audio">Micrófono</button></div>
      <div id="local"></div>
      <h3>Conexión</h3>
      <dl id="net"></dl>
      <div class="row"><button class="quiet" id="cut"></button></div>
      ${location.protocol.startsWith('http') && ['localhost', '127.0.0.1'].includes(location.hostname) ? `
      <form id="bridge"><label for="token">Token del puente local</label><div class="row"><input id="token" type="password" autocomplete="off" required minlength="12"><button class="quiet">Conectar</button></div><p id="bridge-msg" role="status"></p></form>` : ''}
      <h3>Registro</h3>
      <ol id="log"></ol>`
    const $ = <T extends HTMLElement>(id: string) => root.querySelector<T>(`#${id}`)!
    $('key-a').onclick = () => this.press('boton_a')
    $('key-b').onclick = () => this.press('boton_b')
    $('key-p').onclick = () => this.press('interruptor')
    const phrase = $<HTMLSelectElement>('phrase')
    phrase.value = this.phrase
    phrase.onchange = () => { this.phrase = phrase.value }
    root.querySelectorAll<HTMLElement>('[data-test]').forEach((b) => (b.onclick = () => {
      this.local = null
      if (b.dataset.test === 'pantalla') return this.send(EV.TEST_DISPLAY)
      this.send(b.dataset.test === 'foto' ? EV.TEST_PHOTO : EV.TEST_AUDIO)
    }))
    $('cut').onclick = () => { this.link = !this.link; this.note(this.link ? 'Enlace recuperado' : 'Enlace cortado'); this.send(this.link ? EV.LINK_UP : EV.LINK_DOWN) }
    const form = root.querySelector<HTMLFormElement>('#bridge')
    if (form) form.onsubmit = async (e) => {
      e.preventDefault()
      const token = $<HTMLInputElement>('token').value
      const msg = $('bridge-msg')
      try {
        const r = await fetch('/v1/hello', { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'X-Eurelio-Device': 'EV-NAVEGADOR' }, body: JSON.stringify({ firmware: 'simulador' }) })
        if (!r.ok) throw new Error(r.status === 401 ? 'Token incorrecto' : `El puente respondió ${r.status}`)
        this.live = { token }
        msg.textContent = 'Conectado: las respuestas llegan del puente real.'
        this.note('Conectado al puente local')
        this.update()
      } catch (x) { msg.textContent = x instanceof TypeError ? 'No se encontró el puente en esta dirección.' : (x as Error).message }
    }
    this.update()
  }

  private update() {
    const root = this.root!
    const $ = <T extends HTMLElement>(id: string) => root.querySelector<T>(`#${id}`)!
    const lcd = $<HTMLCanvasElement>('lcd')
    lcd.getContext('2d')!.drawImage(this.texture, 0, 0)
    const c = this.core
    $('dev-state').textContent = SCREENS[c.screen] + (c.screen === 5 ? `, página ${c.page}` : '') + (c.led ? '. LED de captura encendido' : '')
    $('dev-state').classList.toggle('rec', c.led)
    const p = $('key-p')
    p.setAttribute('aria-checked', String(this.privacy))
    p.querySelector('small')!.textContent = this.privacy ? 'cerrada' : 'abierta'
    $('cut').textContent = this.link ? 'Cortar el enlace' : 'Recuperar el enlace'
    $('net').innerHTML = [['Puente', !this.link ? 'Sin enlace' : this.live ? 'Local, en línea' : 'Simulado en esta página'], ['Última respuesta', this.latency ? `${this.latency} ms` : 'Ninguna todavía'], ['Capturas enviadas', this.sent], ['Datos', 'Ficticios']]
      .map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')
    $('log').innerHTML = this.log.slice(0, 12).map((l) => `<li${l.mark ? ' class="mark"' : ''}><time>${l.t}</time>${esc(l.text)}</li>`).join('')
    const box = $('local')
    if (!this.local) box.replaceChildren()
    else if (this.local.kind === 'foto') box.innerHTML = `<img src="${this.local.url}" alt="Foto ficticia de prueba" width="320" height="240">`
    else {
      const w = this.local.wave!
      const d = Array.from(w, (v, i) => `${i ? 'L' : 'M'}${i},${30 - v / 230}`).join('')
      box.innerHTML = `<svg viewBox="0 0 280 60" role="img" aria-label="Onda de audio ficticia"><path d="${d}" fill="none" stroke="currentColor"/></svg><p>Nivel medio: ${this.local.db} dBFS, calculado por el firmware.</p>`
    }
  }
}
