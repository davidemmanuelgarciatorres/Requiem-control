import type { Comp, Net } from './data'

/** Diagrama electrónico en SVG a partir de data/wiring.json. Sin DOM: también lo usa tools/export_docs.mjs. */
const e = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`)
export const NET_COLOR: Record<string, string> = { '5v': '#ff5a4a', '3v3': '#ff9a3d', gnd: '#9aa0a8', usb: '#d9dce0', i2c: '#6fb1ff', io: '#7bd6a0', int: '#8b9098' }

const MCU = { x: 385, y: 60, w: 260, h: 540 }
const LEFT = MCU.x, RIGHT = MCU.x + MCU.w
const ROW: Record<string, number> = { 'USB 5V': 90, 'USB D+': 126, 'USB D-': 162, D0: 270, D1: 350, D7: 430, D3: 530, '3V3': 90, D4: 170, D5: 210, CAM: 360, PDM: 470 }
const RIGHT_PINS = ['3V3', 'D4', 'D5', 'CAM', 'PDM']

const wire = (d: string) => `<path class="hit" d="${d}"/><path class="wire" d="${d}"/>`
const ground = (x: number, y: number) => `<path class="wire" d="M${x},${y}v12M${x - 11},${y + 12}h22M${x - 7},${y + 17}h14M${x - 3},${y + 22}h6"/>`
const text = (x: number, y: number, s: string, cls = '', anchor = 'start') => `<text x="${x}" y="${y}" text-anchor="${anchor}" class="${cls}">${e(s)}</text>`

export function schematic(comps: Comp[], nets: Net[]): string {
  const comp = (id: string) => comps.find((c) => c.id === id)!
  const part = (id: string, body: string) => `<g class="part" data-part="${comp(id).pieza}" tabindex="0" role="button" aria-label="${e(comp(id).nombre)}">${body}</g>`
  const net = (id: string, body: string, label?: [number, number, string?]) => {
    const n = nets.find((v) => v.id === id)!
    return `<g class="net" data-net="${id}" style="--c:${NET_COLOR[n.clase]}" tabindex="0" role="button" aria-label="Red ${e(n.nombre)}">${body}${label ? text(label[0], label[1], n.nombre, 'label', label[2] ?? 'middle') : ''}</g>`
  }
  const box = (id: string, x: number, y: number, w: number, h: number, cls = '') =>
    part(id, `<rect class="body ${cls}" x="${x}" y="${y}" width="${w}" height="${h}" rx="6"/>${text(x + w / 2, y + h + 22, comp(id).nombre, 'name', 'middle')}${text(x + w / 2, y + h + 40, comp(id).detalle, 'info', 'middle')}`)

  const mcu = comp('mcu')
  const pins = mcu.pines.filter((p) => ROW[p.id]).map((p) => {
    const r = RIGHT_PINS.includes(p.id), y = ROW[p.id]
    const io = typeof p.gpio === 'number' ? ` · GPIO${p.gpio}` : ''
    const name = p.id === 'CAM' ? 'Cámara · 14 GPIO' : p.id === 'PDM' ? 'PDM · GPIO41, 42' : p.id + io
    return text(r ? RIGHT - 12 : LEFT + 12, y + 5, name, 'pin', r ? 'end' : 'start')
  }).join('')

  const contact = (id: string, y: number, slide = false) => part(id,
    `<rect class="area" x="20" y="${y - 32}" width="215" height="58"/><circle class="term" cx="226" cy="${y}" r="4"/><circle class="term" cx="176" cy="${y}" r="4"/>` +
    (slide ? `<path class="sym" d="M180,${y - 2}L223,${y - 20}"/>` : `<path class="sym" d="M174,${y - 13}H228M201,${y - 13}v-10M192,${y - 23}h18"/>`) +
    text(24, y - 5, comp(id).nombre, 'name') + text(24, y + 14, comp(id).detalle, 'info'))
  const io = (id: string, pin: string) => net(id, wire(`M230,${ROW[pin]}H${LEFT}`), [308, ROW[pin] - 8])

  const Y = ROW.D3
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 670" class="schematic" role="group" aria-label="Diagrama electrónico de Eurelio Vision">
${box('usb', 40, 60, 170, 124)}${text(198, 95, '5V', 'pin', 'end')}${text(198, 131, 'D+', 'pin', 'end')}${text(198, 167, 'D−', 'pin', 'end')}${text(52, 131, 'GND', 'pin')}
${part('mcu', `<rect class="body main" x="${MCU.x}" y="${MCU.y}" width="${MCU.w}" height="${MCU.h}" rx="8"/>${text(515, 44, comp('mcu').nombre, 'title', 'middle')}`)}${pins}${text(515, 590, 'GND', 'pin', 'middle')}
${box('oled', 820, 60, 180, 200)}${text(832, 95, 'VCC', 'pin')}${text(832, 175, 'SDA', 'pin')}${text(832, 215, 'SCL', 'pin')}${text(988, 135, 'GND', 'pin', 'end')}
${box('cam', 820, 330, 180, 60, 'inside')}${text(832, 365, 'DVP', 'pin')}
${box('mic', 820, 455, 180, 46, 'inside')}${text(832, 475, 'PDM', 'pin')}
${contact('sa', ROW.D0)}${contact('sb', ROW.D1)}${contact('sp', ROW.D7, true)}
${part('led', `<path class="sym fill" d="M192,${Y - 12}L192,${Y + 12}L170,${Y}Z"/><path class="sym" d="M170,${Y - 12}V${Y + 12}M178,${Y - 18}l-8,-9M188,${Y - 18}l-8,-9"/>${text(24, Y - 5, 'LED captura', 'name')}${text(24, Y + 14, comp('led').detalle, 'info')}`)}
${part('r1', `<rect class="body" x="226" y="${Y - 9}" width="52" height="18" rx="2"/>${text(252, Y + 30, 'R1 · 330 Ω', 'info', 'middle')}`)}
${net('VBUS', wire(`M210,90H${LEFT}`), [297, 82])}
${net('USB_DP', wire(`M210,126H${LEFT}`), [297, 118])}
${net('USB_DM', wire(`M210,162H${LEFT}`), [297, 154])}
${net('3V3', wire(`M${RIGHT},90H820`), [732, 82])}
${net('SDA', wire(`M${RIGHT},170H820`), [732, 162])}
${net('SCL', wire(`M${RIGHT},210H820`), [732, 202])}
${io('BTN_A', 'D0')}${io('BTN_B', 'D1')}${io('PRIV', 'D7')}
${net('REC', wire(`M278,${Y}H${LEFT}`), [332, Y - 8])}
${net('REC_LED', wire(`M192,${Y}H226`))}
<g class="internal">${net('DVP', wire(`M${RIGHT},360H820`), [732, 352])}${net('PDM', wire(`M${RIGHT},470H820`), [732, 462])}</g>
${net('GND', `<path class="wire" d="M40,126H24"/>${ground(24, 126)}<path class="wire" d="M1000,130H1018"/>${ground(1018, 130)}${ground(515, 600)}${[ROW.D0, ROW.D1, ROW.D7].map((y) => `<path class="wire" d="M172,${y}H152"/>${ground(152, y)}`).join('')}<path class="wire" d="M170,${Y}H152"/>${ground(152, Y)}`, [540, 622, 'start'])}
</svg>`
}

export const SCHEMATIC_CSS = `
.schematic{font-family:"Geist Variable",Geist,"Segoe UI",Roboto,sans-serif;color:#eceef1}
.schematic text{fill:#eceef1;font-size:14px}
.schematic .name{font-weight:600}.schematic .title{font-size:20px;font-weight:650}
.schematic .info{fill:#a3a9b1;font-size:13px}
.schematic .pin{font-family:"Geist Mono Variable","Geist Mono",monospace;font-size:12.5px;fill:#c9cdd3}
.schematic .label{fill:var(--c);font-size:13px}
.schematic .body{fill:#26282c;stroke:#6b7078;stroke-width:1.5}.schematic .main{fill:#2c2f34}.schematic .inside{stroke-dasharray:5 4}
.schematic .wire{fill:none;stroke:var(--c);stroke-width:2.2}.schematic .internal .wire{stroke-dasharray:5 4}
.schematic .hit{fill:none;stroke:transparent;stroke-width:30}.schematic .area{fill:transparent}
.schematic .sym{fill:none;stroke:#eceef1;stroke-width:2}.schematic .sym.fill{fill:#c9291c}
.schematic .term{fill:#1b1c1f;stroke:#eceef1;stroke-width:2}
`
