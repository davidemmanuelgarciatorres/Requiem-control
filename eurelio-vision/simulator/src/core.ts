import { CORE_WASM } from './core-wasm'

/** El mismo núcleo que corre en el ESP32-S3, compilado a WebAssembly. Ver core/eu_core.h. */
interface Raw {
  memory: WebAssembly.Memory
  eu_init(t: number): void
  eu_event(e: number, t: number): void
  eu_tick(t: number): void
  eu_answer(ptr: number, demo: number, t: number): void
  eu_notice(ptr: number, t: number): void
  eu_next_action(): number
  eu_screen(): number
  eu_kind(): number
  eu_led(): number
  eu_capture_allowed(): number
  eu_page(): number
  eu_pages(): number
  eu_framebuffer(): number
  eu_text_buffer(): number
  eu_dbfs(ptr: number, n: number): number
}

export const EV = { A: 1, B: 2, PRIVACY_ON: 3, PRIVACY_OFF: 4, LINK_UP: 5, LINK_DOWN: 6, CAPTURED: 7, CAPTURE_FAIL: 8, SEND_FAIL: 9, TEST_DISPLAY: 10, REQ_AUDIO: 11, REQ_PHOTO: 12, NEXT: 13, CLOSE: 14, REPEAT: 15, TEST_AUDIO: 16, TEST_PHOTO: 17 } as const
export const ACT = { START_AUDIO: 1, STOP_AUDIO: 2, TAKE_PHOTO: 3, SEND: 4, DISCARD: 5, KEEP_LOCAL: 6 } as const
export const SCREENS = ['Arranque', 'En espera', 'Pide permiso', 'Capturando', 'Enviando', 'Respuesta', 'Privado', 'Aviso', 'Prueba de pantalla', 'Configuración'] as const
export const W = 64
export const H = 32
const TEXT_MAX = 600

export class Core {
  private constructor(private x: Raw) {}

  static async load(): Promise<Core> {
    const bytes = Uint8Array.from(atob(CORE_WASM), (c) => c.charCodeAt(0))
    const { instance } = await WebAssembly.instantiate(bytes)
    return new Core(instance.exports as unknown as Raw)
  }

  init(t: number) { while (this.x.eu_next_action()); this.x.eu_init(t) }
  event(e: number, t: number) { this.x.eu_event(e, t) }
  tick(t: number) { this.x.eu_tick(t) }
  action() { return this.x.eu_next_action() }
  get screen() { return this.x.eu_screen() }
  get kind() { return this.x.eu_kind() }
  get led() { return !!this.x.eu_led() }
  get allowed() { return !!this.x.eu_capture_allowed() }
  get page() { return `${this.x.eu_page() + 1} de ${this.x.eu_pages()}` }

  answer(text: string, demo: boolean, t: number) { this.x.eu_answer(this.write(text), demo ? 1 : 0, t) }

  private write(text: string): number {
    const ptr = this.x.eu_text_buffer()
    const target = new Uint8Array(this.x.memory.buffer, ptr, TEXT_MAX + 1)
    const { written } = new TextEncoder().encodeInto(text, target.subarray(0, TEXT_MAX))
    target[written] = 0
    return ptr
  }

  pixels(): Uint8Array { return new Uint8Array(this.x.memory.buffer, this.x.eu_framebuffer(), (W * H) / 8) }

  /** Nivel de audio calculado por el firmware, por tramos que caben en la memoria de intercambio. */
  dbfs(samples: Int16Array): number {
    const ptr = this.x.eu_text_buffer() + (this.x.eu_text_buffer() & 1)
    const n = Math.min(samples.length, 280)
    new Int16Array(this.x.memory.buffer, ptr, n).set(samples.subarray(0, n))
    return this.x.eu_dbfs(ptr, n)
  }
}

export function paint(ctx: CanvasRenderingContext2D, fb: Uint8Array, scale: number, gap: number, color: string, background: string | null) {
  if (background) { ctx.fillStyle = background; ctx.fillRect(0, 0, W * scale, H * scale) }
  else ctx.clearRect(0, 0, W * scale, H * scale)
  ctx.fillStyle = color
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
    if ((fb[(y >> 3) * W + x] >> (y & 7)) & 1) ctx.fillRect(x * scale, y * scale, scale - gap, scale - gap)
}
