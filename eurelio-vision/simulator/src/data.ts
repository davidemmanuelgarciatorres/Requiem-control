import assembly from '../../data/assembly.json'
import checks from '../../data/checks.json'
import components from '../../data/components.json'
import geometry from '../../data/geometry.json'
import optics from '../../data/optics.json'
import rules from '../../data/rules.json'
import wiring from '../../data/wiring.json'

export type Status = 'busqueda' | 'codigo' | 'calculado' | 'provisional'
export interface Fact { valor: string; estado: Status; fuente?: string }
export interface Price { usd: number | null; presentacion: string; estado: Status; uso: string; fecha: string; fuente?: string; fraccion?: number }
export interface Part {
  id: string; nombre: string; grupo: string; funcion: string; modelo: string; dimensiones: Fact; especificaciones: Fact[]
  conexiones: string[]; consumo: Fact; precio: Price; proveedor: string; disponibilidad: Fact; imprimible?: boolean
}
export interface Net { id: string; nombre: string; clase: string; nodos: string[]; nota: string; constante?: string }
export interface Comp { id: string; pieza: string; nombre: string; detalle: string; pines: { id: string; tipo: string; gpio?: number | number[] }[] }

export const PARTS = components.piezas as Part[]
export const PART = new Map(PARTS.map((p) => [p.id, p]))
export const EXTRA = components.extra as { nombre: string; precio: Price; proveedor: string }[]
export const ALTERNATIVES = components.alternativas as { nombre: string; precio_usd: string; veredicto: string; razon: string; fuente: string | null }[]
export const PRICE_NOTE = components.aviso
export const NETS = wiring.redes as Net[]
export const COMPS = wiring.componentes as Comp[]
export const RESERVED = Object.values(wiring.reservados)
export const CHECKS = checks
export const STEPS = assembly.pasos
export const EXPLODE = assembly.explosion as unknown as Record<string, [number, number, number]>
export const GEO = geometry as unknown as Record<string, { caja_mm: number[]; centro_mm: number[] }>
export const OPTICS = optics
export const RULES = rules

export const STATUS_TEXT: Record<Status, string> = {
  busqueda: 'Visto en búsqueda',
  codigo: 'Código oficial',
  calculado: 'Calculado',
  provisional: 'Provisional',
}

export const esc = (s: unknown) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
/** Dentro de un marco ajeno (por ejemplo, publicado como artefacto) las descargas están bloqueadas. */
export const EMBEDDED = window.self !== window.top
