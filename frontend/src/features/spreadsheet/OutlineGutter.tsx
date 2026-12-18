import type { CSSProperties, ReactNode } from 'react';
import type { Axis } from './layout';
import type { OutlineAxis, OutlineGroup } from './model/outline';

export type OutlineLabels = {
  /** El margen del esquema: «Esquema de las filas». */
  lane: (axis: OutlineAxis) => string;
  /** Botón de nivel: «Mostrar el nivel 2 de las filas». */
  level: (axis: OutlineAxis, level: number) => string;
  /** Botón «−» o «+» de un grupo: «Contraer las filas 3 a 5». Las posiciones van como se ven (3, C…). */
  toggle: (axis: OutlineAxis, collapse: boolean, from: string, to: string) => string;
};

export type OutlineLaneProps = {
  axis: OutlineAxis;
  groups: readonly OutlineGroup[];
  /** Posiciones de las filas (o columnas) en píxeles. */
  sizes: Axis;
  /** Las inmovilizadas se dibujan quietas; las demás, después de ellas y desplazándose con la hoja. */
  frozen: number;
  scroll: number;
  /** Lo que se ve (índices) en la zona que se desplaza: no se dibujan los miles de grupos de una lista larga. */
  first: number;
  last: number;
  /** Ancho de cada nivel en el margen (px). */
  slot: number;
  /** Dónde empieza la primera fila (o columna) y el grosor del margen. */
  offset: number;
  thickness: number;
  readOnly: boolean;
  name: (i: number) => string;
  labels: OutlineLabels;
  onToggle: (axis: OutlineAxis, index: number, level: number, collapse: boolean) => void;
};

/** Una zona del margen (la inmovilizada o la que se desplaza): la línea de cada grupo y su botón en la fila de resumen,
 * como en Excel. `origin`: el píxel de la hoja que queda en el borde de la zona. */
function laneMarks(p: OutlineLaneProps, from: number, to: number, origin: number): ReactNode[] {
  const out: ReactNode[] = [];
  const row = p.axis === 'row';
  const box = Math.max(10, p.slot - 4);
  for (const g of p.groups) {
    const near = g.summary ?? g.end;
    if (Math.max(g.end, near) < from || Math.min(g.start, near) > to) continue;
    const a = p.sizes.start(g.start) - origin;
    const b = p.sizes.start(g.end + 1) - origin;
    const center = (g.level - 1) * p.slot + p.slot / 2;
    const summarySize = g.summary === null ? 0 : p.sizes.size(g.summary);
    const mid = g.summary === null || summarySize === 0 ? null : p.sizes.start(g.summary) - origin + summarySize / 2;
    const after = g.summary === null || g.summary > g.end;
    // La línea va del borde del grupo hasta su botón (o hasta el otro borde si no lo tiene), con una marquita en el
    // extremo sin botón.
    if (b > a) {
      const lo = after ? a + 2 : mid ?? a + 2;
      const hi = after ? mid ?? b - 2 : b - 2;
      const tick = after ? lo : hi;
      const line: CSSProperties = row
        ? { top: lo, height: Math.max(0, hi - lo), left: center - 0.5 }
        : { left: lo, width: Math.max(0, hi - lo), top: center - 0.5 };
      const end: CSSProperties = row ? { top: tick - 0.5, left: center - 0.5 } : { left: tick - 0.5, top: center - 0.5 };
      out.push(<span key={`l${g.level}-${g.start}`} className="rc-outline__line" style={line} aria-hidden="true" />);
      out.push(<span key={`t${g.level}-${g.start}`} className="rc-outline__tick" style={end} aria-hidden="true" />);
    }
    if (mid === null) continue; // sin fila de resumen, o con ella oculta: sin botón
    const collapse = !g.closed;
    const label = p.labels.toggle(p.axis, collapse, p.name(g.start), p.name(g.end));
    const at: CSSProperties = row
      ? { top: mid - box / 2, left: center - box / 2, width: box, height: box }
      : { left: mid - box / 2, top: center - box / 2, width: box, height: box };
    out.push(
      <button key={`b${g.level}-${g.start}`} type="button" tabIndex={-1} className="rc-outline__toggle" style={at} aria-label={label} title={label}
        aria-expanded={collapse} disabled={p.readOnly} onMouseDown={(e) => e.preventDefault()}
        onClick={() => p.onToggle(p.axis, g.start, g.level, collapse)}>
        {/* Un «−» o un «+» dibujado (el texto de la fuente no queda centrado en una caja tan chica). */}
        <svg viewBox="0 0 8 8" width="70%" height="70%" aria-hidden="true" focusable="false">
          <path d={collapse ? 'M1 4h6' : 'M1 4h6M4 1v6'} stroke="currentColor" strokeWidth="1.25" fill="none" />
        </svg>
      </button>,
    );
  }
  return out;
}

/** El margen del esquema junto a los números de fila (o sobre las letras de columna). */
export function OutlineLane(p: OutlineLaneProps) {
  const row = p.axis === 'row';
  const frozenPx = p.sizes.start(p.frozen);
  const outer: CSSProperties = row ? { top: p.offset, width: p.thickness } : { left: p.offset, height: p.thickness };
  const fixed: CSSProperties = row ? { top: 0, height: frozenPx } : { left: 0, width: frozenPx };
  const moving: CSSProperties = row ? { top: frozenPx, bottom: 0 } : { left: frozenPx, right: 0 };
  return (
    <div className={`rc-outline rc-outline--${p.axis}`} style={outer} role="group" aria-label={p.labels.lane(p.axis)}>
      {p.frozen > 0 && <div className="rc-outline__zone" style={fixed}>{laneMarks(p, 0, p.frozen - 1, 0)}</div>}
      <div className="rc-outline__zone" style={moving}>{laneMarks(p, Math.max(p.frozen, p.first), p.last, p.scroll + frozenPx)}</div>
    </div>
  );
}

/** Los botones de nivel (1, 2, 3…): mostrar el detalle hasta ese nivel, como en Excel. `at`: su franja (filas: arriba,
 * a lo ancho del margen; columnas: a la izquierda, a lo alto). */
export function OutlineLevels(p: {
  axis: OutlineAxis; levels: number; slot: number; at: CSSProperties; readOnly: boolean; labels: OutlineLabels;
  onLevel: (axis: OutlineAxis, level: number) => void;
}) {
  const box = Math.max(11, p.slot - 3);
  const pad = (p.slot - box) / 2;
  const buttons: ReactNode[] = [];
  for (let n = 1; n <= p.levels + 1; n++) {
    const label = p.labels.level(p.axis, n);
    const pos: CSSProperties = p.axis === 'row'
      ? { left: (n - 1) * p.slot + pad, top: pad, width: box, height: box }
      : { top: (n - 1) * p.slot + pad, left: pad, width: box, height: box };
    buttons.push(
      <button key={n} type="button" tabIndex={-1} className="rc-outline__level" style={pos} aria-label={label} title={label}
        disabled={p.readOnly} onMouseDown={(e) => e.preventDefault()} onClick={() => p.onLevel(p.axis, n)}>
        {n}
      </button>,
    );
  }
  return <div className={`rc-outline-levels rc-outline-levels--${p.axis}`} style={p.at}>{buttons}</div>;
}
