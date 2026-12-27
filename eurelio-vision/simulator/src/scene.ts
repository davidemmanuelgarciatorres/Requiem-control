import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import glbUrl from '../../exports/glb/eurelio-vision-v1.glb'
import { EXPLODE, GEO, OPTICS, PART, STEPS } from './data'

/** Coordenadas del CAD (mm; X derecha, Y frente, Z arriba) a la escena (cm; Y arriba, −Z frente). */
const at = (x: number, y: number, z: number) => new THREE.Vector3(x / 10, z / 10, -y / 10)
const ORANGE = new THREE.Color('#ff4f00')

const SILVER = new Set(['armazon', 'patilla_izq', 'patilla_der', 'caja_electronica', 'frente_electronica', 'base_controles', 'tapa_controles'])
const HOUSING = new Set(['carcasa_optica', 'tapa_visor', 'frente_electronica', 'caja_electronica', 'tapa_controles', 'base_controles'])

type Spec = { color: string; metal?: number; rough?: number; glass?: number; emissive?: string }
const MATERIAL: Record<string, Spec> = {
  print_accent: { color: '#ff4f00', rough: 0.55 }, metal: { color: '#c9ccd1', metal: 1, rough: 0.28 }, gold: { color: '#e2b04a', metal: 1, rough: 0.3 },
  pcb_black: { color: '#17191c', rough: 0.42 }, pcb_blue: { color: '#14407a', rough: 0.45 }, pcb_green: { color: '#1f6b45', rough: 0.5 },
  plastic_black: { color: '#101113', rough: 0.5 }, flex: { color: '#8a5a1e', rough: 0.6 }, oled_glass: { color: '#0a0c10', rough: 0.08, metal: 0.3 }, oled_active: { color: '#05070a', rough: 0.2 },
  glass: { color: '#dff1ff', rough: 0.02, glass: 0.32 }, glass_dark: { color: '#0b1026', rough: 0.03, metal: 0.4 }, mirror: { color: '#f4f6f8', metal: 1, rough: 0.02 }, combiner: { color: '#b9c4cf', metal: 0.85, rough: 0.04, glass: 0.42 },
  led: { color: '#a3170f', rough: 0.25 }, button_a: { color: '#ff4f00', rough: 0.45 }, button_b: { color: '#e9eaec', rough: 0.45 }, switch: { color: '#e9eaec', rough: 0.45 },
  wire_black: { color: '#1c1d20', rough: 0.5 }, wire_red: { color: '#d3291c', rough: 0.5 }, wire_yellow: { color: '#eab417', rough: 0.5 }, wire_blue: { color: '#2b6fd0', rough: 0.5 },
  wire_green: { color: '#2f9e5b', rough: 0.5 }, wire_white: { color: '#eceef0', rough: 0.5 }, wire_orange: { color: '#ef7d1a', rough: 0.5 }, cable_black: { color: '#232529', rough: 0.6 },
}

export const VIEWS = {
  heroe: { nombre: 'General', pos: [21, 10, -25], look: [1.6, -1.6, 3.4], fov: 30 },
  frente: { nombre: 'Frente', pos: [0.9, 0.6, -36], look: [0.9, 0.2, 0], fov: 30 },
  'lateral-der': { nombre: 'Lateral', pos: [40, 1.5, 4.5], look: [0, -0.5, 4.5], fov: 30 },
  atras: { nombre: 'Posterior', pos: [0.6, 3, 44], look: [0.6, 0, 2], fov: 30 },
  arriba: { nombre: 'Superior', pos: [0.6, 44, 5.2], look: [0.6, 0, 5], fov: 30 },
  interior: { nombre: 'Lo que ves', pos: [3.15, 0, 1.7], look: [3.15, 0, 1.6], fov: 58 },
  explosion: { nombre: 'Explosión', pos: [41, 22, -42], look: [4.6, 0.2, 0.4], fov: 30 },
  dentro: { nombre: 'Interior', pos: [19, 7.5, -22], look: [4, -0.4, 0.2], fov: 30 },
  controles: { nombre: '', pos: [24, 17, -11], look: [4.2, -0.6, 3.4], fov: 30 },
  'tres-cuartos': { nombre: '', pos: [16, 12, -28], look: [0.4, -0.2, 4], fov: 30 },
  electronica: { nombre: '', pos: [19, 6, -15], look: [6.6, 0.6, -1.6], fov: 30 },
  optica: { nombre: '', pos: [-7, 7, -17], look: [4.6, 1.6, -2.4], fov: 32 },
} as const
export type ViewId = keyof typeof VIEWS

interface Node { id: string; group: THREE.Group; meshes: THREE.Mesh<THREE.BufferGeometry, THREE.MeshPhysicalMaterial>[]; center: THREE.Vector3; anchor: THREE.Vector3; size: THREE.Vector3; opacity: number }

const ease = (t: number) => (t < 0 ? 0 : t > 1 ? 1 : t * t * (3 - 2 * t))
const calm = matchMedia('(prefers-reduced-motion: reduce)')

export class Scene3D {
  readonly nodes = new Map<string, Node>()
  onPick: (id: string | null) => void = () => {}
  onProgress: (t: number, playing: boolean) => void = () => {}
  labels = true
  measures = false
  private renderer: THREE.WebGLRenderer
  private scene = new THREE.Scene()
  private camera = new THREE.PerspectiveCamera(30, 1, 0.05, 400)
  private controls: OrbitControls
  private model = new THREE.Group()
  private room = new THREE.Group()
  private rays = new THREE.Group()
  private ground: THREE.Mesh
  private image!: THREE.Mesh
  private lcd!: THREE.CanvasTexture
  private key = new THREE.DirectionalLight('#fff4e8', 2.6)
  private led = new THREE.PointLight('#ff2a12', 0, 6, 1.6)
  private selected: string | null = null
  private hover: string | null = null
  private xray = false
  private shutterOpen = 0
  private shutterGoal = 0
  private explode = 0
  private explodeGoal = 0
  private step: number | null = null
  private playing = 0
  private fly: { from: THREE.Vector3; to: THREE.Vector3; lookFrom: THREE.Vector3; lookTo: THREE.Vector3; fovFrom: number; fovTo: number; t: number } | null = null
  private view: ViewId = 'heroe'
  private lastStepView = ''
  private dirty = true
  private lastTime = 0
  private visible = true
  private quality = 0
  private slow = 0
  private drew = false
  private shadowKey = ''

  constructor(private canvas: HTMLCanvasElement, private overlay: SVGSVGElement) {
    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, stencil: true, powerPreference: 'high-performance' })
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.toneMappingExposure = 0.92
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.autoUpdate = false // solo cuando se mueve una pieza, no al girar la cámara
    this.renderer.shadowMap.type = THREE.PCFShadowMap
    const pmrem = new THREE.PMREMGenerator(this.renderer)
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.03).texture
    this.scene.environmentIntensity = 0.7
    const key = this.key
    key.position.set(14, 26, -18)
    key.castShadow = true
    key.shadow.mapSize.set(2048, 2048)
    key.shadow.radius = 7
    key.shadow.bias = -0.0004
    key.shadow.normalBias = 0.03
    Object.assign(key.shadow.camera, { left: -22, right: 22, top: 22, bottom: -22, near: 1, far: 80 })
    const rim = new THREE.DirectionalLight('#b8d4ff', 1.5)
    rim.position.set(-20, 10, 24)
    this.ground = new THREE.Mesh(new THREE.CircleGeometry(60, 64), new THREE.ShadowMaterial({ opacity: 0.42 }))
    this.ground.rotation.x = -Math.PI / 2
    this.ground.position.y = -9
    this.ground.receiveShadow = true
    this.scene.add(key, rim, this.ground, this.model, this.room, this.rays, this.led)
    this.led.position.copy(at(PX_LED, 23, -5.6))
    this.controls = new OrbitControls(this.camera, canvas)
    Object.assign(this.controls, { enableDamping: true, dampingFactor: 0.09, minDistance: 3, maxDistance: 90, enablePan: true })
    this.controls.addEventListener('change', () => this.invalidate())
    this.controls.addEventListener('start', () => { this.fly = null })
    this.buildRoom()
    this.buildRays()
    this.jump('heroe')
    this.bindPointer()
    new ResizeObserver(() => this.resize()).observe(canvas.parentElement!)
    new IntersectionObserver((e) => { this.visible = e[0].isIntersecting; this.invalidate() }).observe(canvas)
    this.resize()
    requestAnimationFrame(this.frame)
  }

  async load(lcdCanvas: HTMLCanvasElement) {
    // El modelo viene dentro de la página. Se decodifica a mano porque algunos marcos prohíben fetch() de data:.
    const buffer = glbUrl.startsWith('data:') ? Uint8Array.from(atob(glbUrl.slice(glbUrl.indexOf(',') + 1)), (c) => c.charCodeAt(0)).buffer : await (await fetch(glbUrl)).arrayBuffer()
    const gltf = await new GLTFLoader().parseAsync(buffer, '')
    const byId = new Map<string, THREE.Mesh[]>()
    gltf.scene.traverse((o) => {
      if (!(o as THREE.Mesh).isMesh) return
      const id = o.name.split('__')[0]
      byId.set(id, [...(byId.get(id) ?? []), o as THREE.Mesh])
    })
    for (const [id, list] of byId) {
      const group = new THREE.Group()
      group.name = id
      const meshes: Node['meshes'] = []
      for (const m of list) {
        const name = m.name.split('__')[1]
        // Aristas vivas por encima de 35°: las piezas mecánicas se leen mejor que con normales promediadas.
        const geometry = creased(m.geometry, 0.6)
        geometry.scale(100, 100, 100)
        const mesh = new THREE.Mesh(geometry, material(id, name))
        mesh.castShadow = !MATERIAL[name]?.glass
        mesh.receiveShadow = true
        mesh.userData = { id, name }
        if (name === 'combiner') Object.assign(mesh.material, { stencilWrite: true, stencilRef: 1, stencilZPass: THREE.ReplaceStencilOp })
        meshes.push(mesh)
        group.add(mesh)
      }
      const bounds = new THREE.Box3().setFromObject(group)
      const center = bounds.getCenter(new THREE.Vector3())
      this.nodes.set(id, { id, group, meshes, center, anchor: nearest(meshes, center), size: bounds.getSize(new THREE.Vector3()), opacity: 1 })
      this.model.add(group)
    }
    this.lcd = new THREE.CanvasTexture(lcdCanvas)
    this.lcd.colorSpace = THREE.SRGBColorSpace
    this.lcd.magFilter = THREE.LinearFilter
    this.lcd.anisotropy = 8
    const p = OPTICS.puntos
    // Imagen en el panel: el lado largo va en vertical y mira hacia el espejo, igual que en el armado real.
    const panel = new THREE.Mesh(new THREE.PlaneGeometry(1.118, 0.558), new THREE.MeshBasicMaterial({ map: this.lcd, toneMapped: false }))
    panel.position.copy(at(p.pantalla[0] - 0.12, p.pantalla[1], p.pantalla[2]))
    panel.matrixAutoUpdate = true
    panel.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1), new THREE.Vector3(-1, 0, 0)))
    this.nodes.get('oled')!.group.add(panel)
    // Imagen virtual a la distancia y con el tamaño que da el cálculo óptico; solo se ve a través del combinador.
    const w = (1.118 * OPTICS.aumento)
    this.image = new THREE.Mesh(new THREE.PlaneGeometry(w, w / 2), new THREE.MeshBasicMaterial({ map: this.lcd, transparent: true, blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false, toneMapped: false, stencilWrite: true, stencilRef: 1, stencilFunc: THREE.EqualStencilFunc }))
    this.image.position.copy(at(p.ojo[0], p.ojo[1] + OPTICS.imagen_virtual_al_ojo_mm, p.ojo[2]))
    this.image.renderOrder = 10
    this.image.visible = false
    this.scene.add(this.image)
    this.invalidate()
  }

  screenChanged(led: boolean) {
    if (this.lcd) this.lcd.needsUpdate = true
    this.led.intensity = led ? 5 : 0
    const m = this.nodes.get('led')?.meshes[0].material
    if (m) { m.emissive.set(led ? '#ff2a12' : '#000'); m.emissiveIntensity = led ? 4 : 0 }
    this.invalidate()
  }

  // --- Estado -----------------------------------------------------------------------------------------------

  go(view: ViewId) {
    const v = VIEWS[view]
    this.view = view
    const { pos, look } = this.framed(view)
    if (calm.matches) return this.jump(view)
    this.fly = { from: this.camera.position.clone(), to: pos, lookFrom: this.controls.target.clone(), lookTo: look, fovFrom: this.camera.fov, fovTo: v.fov, t: 0 }
    this.invalidate()
  }

  private jump(view: ViewId) {
    this.view = view
    const { pos, look } = this.framed(view)
    this.camera.position.copy(pos)
    this.controls.target.copy(look)
    this.camera.fov = VIEWS[view].fov
    this.camera.updateProjectionMatrix()
    this.invalidate()
  }

  /** En pantallas verticales se aleja la cámara para que el modelo quepa a lo ancho. */
  private framed(view: ViewId) {
    const v = VIEWS[view]
    const pos = new THREE.Vector3(...(v.pos as unknown as [number, number, number])), look = new THREE.Vector3(...(v.look as unknown as [number, number, number]))
    if (view !== 'interior') pos.sub(look).multiplyScalar(Math.max(1, 1.35 / this.camera.aspect)).add(look)
    return { pos, look }
  }

  select(id: string | null, focus = false) {
    this.selected = id
    if (id && focus) {
      const n = this.nodes.get(id)!
      const look = n.center.clone().add(this.offset(id))
      const dir = this.view === 'interior' ? new THREE.Vector3(0.6, 0.35, -0.7) : this.camera.position.clone().sub(this.controls.target).normalize()
      if (this.view === 'interior') this.view = 'heroe'
      const dist = Math.max(9, n.size.length() * 2.6) * Math.max(1, 1.2 / this.camera.aspect)
      this.fly = { from: this.camera.position.clone(), to: look.clone().addScaledVector(dir.normalize(), dist), lookFrom: this.controls.target.clone(), lookTo: look, fovFrom: this.camera.fov, fovTo: 30, t: calm.matches ? 1 : 0 }
    }
    this.invalidate()
  }

  setExplode(v: number, now = false) { this.stopAssembly(); this.explodeGoal = v; if (now || calm.matches) this.explode = v; this.invalidate() }
  get explodeValue() { return this.explodeGoal }
  setXray(on: boolean) { this.xray = on; this.invalidate() }
  setRays(on: boolean) { this.rays.visible = on; this.invalidate() }
  setShutter(open: boolean) { this.shutterGoal = open ? 1 : 0; this.invalidate() }

  /** t va de 0 (nada) a STEPS.length (resultado final); la parte entera es el paso. */
  setAssembly(t: number) {
    this.step = Math.min(STEPS.length, Math.max(0, t))
    this.explode = this.explodeGoal = 0
    this.followStep()
    this.onProgress(this.step, this.playing !== 0)
    this.invalidate()
  }
  play(direction: 1 | -1 | 0) {
    if (direction && this.step === null) this.step = direction > 0 ? 0 : STEPS.length
    if (direction > 0 && this.step! >= STEPS.length) this.step = 0
    if (direction < 0 && this.step! <= 0) this.step = STEPS.length
    this.playing = direction
    this.onProgress(this.step ?? 0, direction !== 0)
    this.invalidate()
  }
  stopAssembly() { this.step = null; this.playing = 0; this.lastStepView = '' }

  private followStep() {
    const s = STEPS[Math.min(STEPS.length - 1, Math.floor(this.step! + 1e-6))]
    if (s.vista !== this.lastStepView) { this.lastStepView = s.vista; this.go(s.vista as ViewId) }
  }

  private offset(id: string): THREE.Vector3 {
    const e = EXPLODE[id] ?? [0, 0, 0]
    let k = this.explode
    if (this.step !== null) k = 1 - this.arrival(id)
    const v = at(e[0], e[1], e[2]).multiplyScalar(k)
    if (id === 'tapa_camara') v.y -= 0.96 * this.shutterOpen
    return v
  }

  /** 0 = todavía no llega, 1 = en su lugar. Dentro de un paso las piezas entran una tras otra. */
  private arrival(id: string): number {
    if (this.step === null) return 1
    const i = STEPS.findIndex((s) => s.piezas.includes(id))
    const list = STEPS[i].piezas
    const slot = 0.8 / list.length
    return ease((this.step - i - list.indexOf(id) * slot * 0.8) / (slot * 1.2 + 0.12))
  }

  // --- Dibujo -----------------------------------------------------------------------------------------------

  invalidate() { this.dirty = true }

  private resize(keepView = false) {
    const { clientWidth: w, clientHeight: h } = this.canvas.parentElement!
    if (!w || !h) return
    this.renderer.setSize(w, h, false)
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
    this.overlay.setAttribute('viewBox', `0 0 ${w} ${h}`)
    if (!keepView && this.step === null && !this.selected) this.jump(this.view)
    this.invalidate()
  }

  private frame = (time: number) => {
    requestAnimationFrame(this.frame)
    const gap = time - this.lastTime
    const dt = Math.min(0.05, gap / 1000)
    if (this.drew && document.visibilityState === 'visible') this.adapt(gap)
    this.drew = false
    this.lastTime = time
    if (!this.visible || !this.canvas.clientWidth) return
    if (this.fly) {
      const f = this.fly
      f.t = Math.min(1, f.t + dt / 1.1)
      const k = ease(f.t)
      this.camera.position.lerpVectors(f.from, f.to, k)
      this.controls.target.lerpVectors(f.lookFrom, f.lookTo, k)
      this.camera.fov = f.fovFrom + (f.fovTo - f.fovFrom) * k
      this.camera.updateProjectionMatrix()
      if (f.t >= 1) this.fly = null
      this.dirty = true
    }
    if (this.playing) {
      this.step = Math.min(STEPS.length, Math.max(0, this.step! + this.playing * dt * 0.42))
      if (this.step === 0 || this.step === STEPS.length) this.playing = 0
      this.followStep()
      this.onProgress(this.step, this.playing !== 0)
      this.dirty = true
    }
    for (const [cur, goal] of [['explode', 'explodeGoal'], ['shutterOpen', 'shutterGoal']] as const) {
      const d = this[goal] - this[cur]
      if (Math.abs(d) > 1e-4) { this[cur] = Math.abs(d) < 0.002 || calm.matches ? this[goal] : this[cur] + d * Math.min(1, dt * 7); this.dirty = true }
    }
    const inside = this.view === 'interior'
    this.controls.minDistance = inside || this.fly ? 0 : 3
    this.controls.enableZoom = !inside
    this.controls.enablePan = !inside
    this.controls.rotateSpeed = inside ? -0.35 : 0.9
    if (this.controls.update()) this.dirty = true
    if (!this.dirty) return
    this.dirty = false
    this.drew = true
    this.apply()
    this.renderer.render(this.scene, this.camera)
    this.annotate()
  }

  /** Si varios cuadros seguidos tardan demasiado, baja la resolución y luego quita las sombras. */
  private adapt(gap: number) {
    this.slow = gap > 60 ? this.slow + 1 : Math.max(0, this.slow - 1)
    if (this.slow < 6 || this.quality === 2) return
    this.slow = 0
    this.quality++
    this.renderer.setPixelRatio(this.quality === 1 ? Math.min(devicePixelRatio, 1) : 0.7)
    if (this.quality === 2) this.key.castShadow = false
    this.canvas.dataset.quality = String(this.quality)
    this.resize(true)
  }

  private apply() {
    const inside = this.view === 'interior' && !this.fly
    // Adentro se quita el reflejo directo sobre el combinador: taparía el texto.
    this.key.visible = !inside
    this.scene.environmentIntensity = inside ? 0.22 : 0.7
    for (const m of this.nodes.get('combinador')?.meshes ?? []) { m.material.roughness = inside ? 1 : 0.04; m.material.metalness = inside ? 0 : 0.85; m.material.clearcoat = inside ? 0 : 1 }
    this.room.visible = inside
    this.ground.visible = !inside
    if (this.image) this.image.visible = inside && this.explode < 0.01 && this.step === null
    for (const n of this.nodes.values()) {
      const a = this.arrival(n.id)
      n.group.position.copy(this.offset(n.id))
      n.group.visible = this.step === null || a > 0.001
      const fade = this.step === null ? 1 : Math.min(1, a * 3)
      const ghost = this.selected && this.selected !== n.id ? 0.12 : this.xray && HOUSING.has(n.id) ? 0.16 : 1
      for (const m of n.meshes) {
        const mat = m.material, base = MATERIAL[m.userData.name]?.glass ?? 1
        const o = (inside && m.userData.name === 'combiner' ? 0.12 : base) * fade * ghost
        mat.opacity = o
        const clear = o < 1
        if (mat.transparent !== clear) { mat.transparent = clear; mat.needsUpdate = true }
        mat.depthWrite = o > 0.5
        m.castShadow = o > 0.5
        if (n.id === 'led' && this.led.intensity) continue
        mat.emissive.copy(ORANGE)
        mat.emissiveIntensity = n.id === this.hover && n.id !== this.selected ? 0.25 : 0
      }
    }
    let key = ''
    for (const n of this.nodes.values()) key += `${n.group.visible ? n.group.position.toArray().map((v) => v.toFixed(3)) : ''}${n.meshes.map((m) => +m.castShadow)}`
    if (key !== this.shadowKey) { this.shadowKey = key; this.renderer.shadowMap.needsUpdate = true }
  }

  private project(v: THREE.Vector3) {
    const p = v.clone().project(this.camera)
    const { clientWidth: w, clientHeight: h } = this.canvas
    return { x: (p.x * 0.5 + 0.5) * w, y: (-p.y * 0.5 + 0.5) * h, ok: p.z < 1 && Math.abs(p.x) < 1.05 && Math.abs(p.y) < 1.05 }
  }

  /** Nombres con línea guía, repartidos en dos columnas sin encimarse, y cotas de la pieza elegida. */
  private annotate() {
    const { clientWidth: w, clientHeight: h } = this.canvas
    let svg = ''
    if (this.view !== 'interior' || this.fly) {
      const narrow = w < 640
      const top = 66, bottom = h - 128, gap = 24
      const slots = Math.max(1, Math.floor((bottom - top) / gap))
      let ids: string[] = []
      if (this.labels && !narrow && !this.selected) {
        const spread = this.explode > 0.35
        ids = [...this.nodes.keys()].filter((id) => spread || this.step !== null || KEY_PARTS.includes(id))
        if (this.step !== null) {
          const s = STEPS[Math.min(STEPS.length - 1, Math.floor(this.step + 1e-6))]
          ids = ids.filter((id) => (s.piezas.length ? s.piezas.includes(id) : KEY_PARTS.includes(id)) && this.arrival(id) > 0.4)
        }
      } else if (this.selected) ids = [this.selected]
      const pts = ids.map((id) => ({ id, ...this.project(this.nodes.get(id)!.anchor.clone().add(this.offset(id))) })).filter((p) => p.ok && p.y > 40 && p.y < h - 90)
      pts.sort((a, b) => a.x - b.x)
      const left = pts.filter((p) => p.x < w / 2).length
      const half = Math.max(pts.length - slots, Math.min(slots, Math.round((left + pts.length / 2) / 2)))
      for (const [side, list] of [[-1, pts.slice(0, half)], [1, pts.slice(half)]] as const) {
        const chosen = narrow && pts.length === 1 ? (side < 0 ? pts : []) : list
        chosen.sort((a, b) => a.y - b.y)
        const shown = chosen.slice(0, slots)
        let y = top
        const ys = shown.map((p) => (y = Math.max(y, Math.min(bottom, p.y))) && ((y += gap), y - gap))
        for (let i = ys.length - 1, limit = bottom; i >= 0; i--) { ys[i] = Math.min(ys[i], limit); limit = ys[i] - gap }
        shown.forEach((p, i) => {
          const x = side < 0 ? 20 : w - 20
          const name = PART.get(p.id)?.nombre ?? p.id
          const text = name.length * 7 + 18
          const elbow = side < 0 ? x + text : x - text
          const on = p.id === this.selected
          svg += `<g class="${on ? 'on' : ''}"><path d="M${elbow.toFixed(1)},${ys[i].toFixed(1)}H${(elbow - side * 14).toFixed(1)}L${p.x.toFixed(1)},${p.y.toFixed(1)}"/><circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="2.5"/><text x="${x}" y="${(ys[i] + 4.5).toFixed(1)}" text-anchor="${side < 0 ? 'start' : 'end'}">${name}</text></g>`
        })
      }
      if (this.measures) svg += this.dimensions()
    }
    this.overlay.innerHTML = svg
  }

  private dimensions(): string {
    const id = this.selected ?? 'armazon'
    const n = this.nodes.get(id)
    if (!n || !n.group.visible) return ''
    const c = n.center.clone().add(this.offset(id)), s = n.size.clone().multiplyScalar(0.5)
    const [mx, my, mz] = GEO[id].caja_mm
    const g = 0.5
    const corner = (x: number, y: number, z: number) => new THREE.Vector3(c.x + x * s.x, c.y + y * s.y, c.z + z * s.z)
    const lines: [THREE.Vector3, THREE.Vector3, number, THREE.Vector3][] = [
      [corner(-1, -1, -1), corner(1, -1, -1), mx, new THREE.Vector3(0, -g, 0)],
      [corner(1, -1, -1), corner(1, -1, 1), my, new THREE.Vector3(g, -g, 0)],
      [corner(-1, -1, -1), corner(-1, 1, -1), mz, new THREE.Vector3(-g, 0, 0)],
    ]
    return lines.map(([a, b, mm, off]) => {
      const p = this.project(a.add(off)), q = this.project(b.add(off))
      if (!p.ok || !q.ok || Math.hypot(p.x - q.x, p.y - q.y) < 26) return ''
      return `<g class="dim"><path marker-start="url(#t)" marker-end="url(#t)" d="M${p.x.toFixed(1)},${p.y.toFixed(1)}L${q.x.toFixed(1)},${q.y.toFixed(1)}"/><text x="${((p.x + q.x) / 2).toFixed(1)}" y="${((p.y + q.y) / 2 - 6).toFixed(1)}" text-anchor="middle">${mm.toFixed(1)} mm</text></g>`
    }).join('') + '<defs><marker id="t" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="8" markerHeight="8" orient="auto"><path d="M4,0V8"/></marker></defs>'
  }

  private bindPointer() {
    const ray = new THREE.Raycaster(), p = new THREE.Vector2()
    let down = { x: 0, y: 0, t: 0 }
    const find = (e: PointerEvent) => {
      const r = this.canvas.getBoundingClientRect()
      p.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1)
      ray.setFromCamera(p, this.camera)
      const hits = ray.intersectObjects([...this.nodes.values()].filter((n) => n.group.visible).flatMap((n) => n.meshes), false)
      return (hits.find((h) => !(this.xray && HOUSING.has(h.object.userData.id)))?.object.userData.id as string) ?? null
    }
    this.canvas.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY, t: e.timeStamp } })
    this.canvas.addEventListener('pointerup', (e) => { if (Math.hypot(e.clientX - down.x, e.clientY - down.y) < 6 && e.timeStamp - down.t < 500) this.onPick(find(e)) })
    this.canvas.addEventListener('pointermove', (e) => {
      if (e.pointerType !== 'mouse' || e.buttons) return
      const id = find(e)
      if (id !== this.hover) { this.hover = id; this.canvas.style.cursor = id ? 'pointer' : 'grab'; this.invalidate() }
    })
    this.canvas.addEventListener('keydown', (e) => {
      const turn = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[e.key]
      const zoom = { '+': 0.9, '=': 0.9, '-': 1.1 }[e.key]
      if (!turn && !zoom) return
      e.preventDefault()
      const v = this.camera.position.clone().sub(this.controls.target), s = new THREE.Spherical().setFromVector3(v)
      if (turn) { s.theta += turn[0]; s.phi = Math.min(3, Math.max(0.1, s.phi + turn[1])) }
      if (zoom && this.view !== 'interior') s.radius *= zoom
      this.camera.position.copy(this.controls.target).add(v.setFromSpherical(s))
      this.invalidate()
    })
  }

  /** Cuarto sencillo que se ve a través del combinador en la vista interior. */
  private buildRoom() {
    const m = (c: string) => new THREE.MeshStandardMaterial({ color: c, roughness: 0.9 })
    const add = (w: number, h: number, d: number, x: number, y: number, z: number, c: string) => {
      const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m(c))
      b.position.set(x, y, z)
      this.room.add(b)
    }
    add(400, 240, 2, 0, 30, -190, '#7d838b')
    add(400, 2, 300, 0, -75, -60, '#4a4e54')
    add(170, 5, 60, 10, -34, -120, '#b39b78')
    add(34, 26, 26, 24, -18, -120, '#2f6fb0')
    add(16, 22, 16, -28, -20, -116, '#dfe2e6')
    add(16.4, 4, 16.4, -28, -16, -116, '#ff4f00')
    add(60, 70, 1, -70, 40, -188, '#a9b0b8')
    this.room.visible = false
  }

  /** Recorrido de la luz: tres puntos de la pantalla hasta la pupila, con las posiciones de data/optics.json. */
  private buildRays() {
    const p = OPTICS.puntos, D = OPTICS.imagen_virtual_al_ojo_mm
    for (const k of [-1, 0, 1]) {
      const image = k * 5.59 * OPTICS.aumento
      const onCombiner = (image * (p.combinador[1] - p.ojo[1])) / D
      const onLens = (image * (p.combinador[1] - p.ojo[1] + p.lente[2])) / D
      const pts = [at(p.pantalla[0], p.pantalla[1], p.pantalla[2] + k * 5.59), at(p.espejo[0] + onLens, p.espejo[1], p.espejo[2] + onLens), at(p.lente[0] + onLens, p.lente[1], p.lente[2]), at(p.combinador[0] + onCombiner, p.combinador[1], 0), at(p.ojo[0], p.ojo[1], 0)]
      for (let i = 0; i < pts.length - 1; i++) {
        const tube = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.028, pts[i].distanceTo(pts[i + 1]), 6), new THREE.MeshBasicMaterial({ color: k ? '#ff8a4d' : '#ff4f00', depthTest: false, transparent: true, opacity: 0.9 }))
        tube.position.lerpVectors(pts[i], pts[i + 1], 0.5)
        tube.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), pts[i + 1].clone().sub(pts[i]).normalize())
        tube.renderOrder = 5
        this.rays.add(tube)
      }
    }
    const eye = new THREE.Mesh(new THREE.SphereGeometry(1.2, 32, 24), new THREE.MeshStandardMaterial({ color: '#f1efec', roughness: 0.25 }))
    eye.position.copy(at(p.ojo[0], p.ojo[1] - 11.4, 0))
    const iris = new THREE.Mesh(new THREE.SphereGeometry(1.215, 32, 12, 0, Math.PI * 2, 0, 0.42), new THREE.MeshStandardMaterial({ color: '#4b3421', roughness: 0.2 }))
    const pupil = new THREE.Mesh(new THREE.SphereGeometry(1.225, 24, 8, 0, Math.PI * 2, 0, 0.14), new THREE.MeshStandardMaterial({ color: '#050505', roughness: 0.1 }))
    for (const o of [iris, pupil]) { o.position.copy(eye.position); o.rotation.x = -Math.PI / 2 }
    this.rays.add(eye, iris, pupil)
    this.rays.visible = false
  }
}

const KEY_PARTS = ['carcasa_optica', 'combinador', 'frente_electronica', 'camara', 'tapa_camara', 'led', 'antena', 'boton_a', 'boton_b', 'interruptor', 'cable_usb', 'armazon', 'patilla_izq']
const PX_LED = 79

function material(id: string, name: string): THREE.MeshPhysicalMaterial {
  const spec = name === 'print_dark' ? (SILVER.has(id) ? { color: '#c3c6ca', rough: 0.62 } : { color: '#212327', rough: 0.7 }) : MATERIAL[name] ?? { color: '#ff00ff' }
  const s = spec as Spec
  return new THREE.MeshPhysicalMaterial({ color: s.color, metalness: s.metal ?? 0, roughness: s.rough ?? 0.6, transparent: !!s.glass, opacity: s.glass ?? 1, clearcoat: s.glass ? 1 : 0, side: s.glass ? THREE.DoubleSide : THREE.FrontSide })
}

/** Vértice más cercano al centro: así el punto de la etiqueta siempre cae sobre la pieza. */
function nearest(meshes: THREE.Mesh[], center: THREE.Vector3): THREE.Vector3 {
  const v = new THREE.Vector3(), best = new THREE.Vector3()
  let d = Infinity
  for (const m of meshes) {
    const pos = m.geometry.getAttribute('position')
    for (let i = 0; i < pos.count; i += 3) {
      const e = v.fromBufferAttribute(pos, i).distanceToSquared(center)
      if (e < d) { d = e; best.copy(v) }
    }
  }
  return best
}

/** Normales por cara promediadas solo entre caras con un ángulo menor que `limit` radianes. */
function creased(source: THREE.BufferGeometry, limit: number): THREE.BufferGeometry {
  const g = source.index ? source.toNonIndexed() : source.clone()
  const pos = g.getAttribute('position'), n = pos.count, faces: THREE.Vector3[] = [], near = new Map<string, THREE.Vector3[]>()
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3()
  const key = (i: number) => `${Math.round(pos.getX(i) * 1e6)},${Math.round(pos.getY(i) * 1e6)},${Math.round(pos.getZ(i) * 1e6)}`
  for (let i = 0; i < n; i += 3) {
    a.fromBufferAttribute(pos, i); b.fromBufferAttribute(pos, i + 1); c.fromBufferAttribute(pos, i + 2)
    const f = b.clone().sub(a).cross(c.clone().sub(a)) // sin normalizar: pesa por área
    faces.push(f)
    for (let k = 0; k < 3; k++) { const id = key(i + k), l = near.get(id); if (l) l.push(f); else near.set(id, [f]) }
  }
  const out = new Float32Array(n * 3), cos = Math.cos(limit), unit = new Map(faces.map((f) => [f, f.clone().normalize()]))
  for (let i = 0; i < n; i++) {
    const own = unit.get(faces[(i / 3) | 0])!
    a.set(0, 0, 0)
    for (const f of near.get(key(i))!) if (unit.get(f)!.dot(own) > cos) a.add(f)
    a.normalize()
    out.set([a.x, a.y, a.z], i * 3)
  }
  g.setAttribute('normal', new THREE.BufferAttribute(out, 3))
  return g
}
