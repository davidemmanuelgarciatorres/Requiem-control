/**
 * Dibuja los objetos de la hoja (imágenes, formas, cuadros de texto e íconos) sobre las celdas y deja moverlos, cambiar
 * su tamaño y girarlos con el puntero. Va dentro de la cuadrícula (una capa por zona: la que se desplaza y las filas o
 * columnas inmovilizadas), oculta para los lectores de pantalla: con el teclado se eligen y se mueven desde la
 * cuadrícula (Tab, flechas…) y el Panel de selección los lista por nombre.
 */
import { useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { ChartView, type ChartText } from './ChartView';
import { SlicerView, type SlicerCtx } from './SlicerView';
import type { Axis } from './layout';
import type { ChartData } from './model/charts';
import { ICONS } from './model/icons';
import {
  angleTo, bounds, boxOf, LINES, placed, resized, resizedRotated, shapePath, type Box, type Drawing, type ResizeHandle,
} from './model/drawings';
import type { WorkbookSettings } from './model/types';
import type { DrawingCtl } from './useDrawings';

/** Lo que hace falta para dibujar los gráficos: sus datos (del servidor), los textos y el formato de números. */
export type ChartCtx = { data: Readonly<Record<string, ChartData>>; text: ChartText; settings: Pick<WorkbookSettings, 'locale' | 'decimal'> };

const HANDLES: ResizeHandle[] = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
const PX_PER_PT = 4 / 3;

type Drag =
  | { kind: 'move'; x: number; y: number; orig: Drawing[]; moved: boolean; solo: string | null }
  | { kind: 'resize'; x: number; y: number; handle: ResizeHandle; orig: Drawing[]; box: Box; keep: boolean; rot: number }
  | { kind: 'rotate'; cx: number; cy: number; orig: Drawing }
  | { kind: 'end'; x: number; y: number; orig: Drawing; fixed: { x: number; y: number }; start: { x: number; y: number } }
  | { kind: 'tap'; x: number; y: number; id: string };

type LayerProps = { ctl: DrawingCtl; rows: Axis; cols: Axis; ox: number; oy: number; part: (o: Drawing) => boolean };

export function DrawingLayer({ ctl, rows, cols, ox, oy, part }: LayerProps) {
  const drag = useRef<Drag | null>(null);
  const zoom = cols.zoom || 1;
  const list = ctl.objects.filter((o) => !o.hidden && part(o));
  if (!list.length) return null;
  const shown = (o: Drawing) => ctl.preview?.[o.id] ?? o;
  const chosen = ctl.objects.filter((o) => ctl.selected.has(o.id));
  const groups = new Set(chosen.map((o) => o.group));
  // Un solo objeto (o un solo grupo) elegido: se ven los controladores para cambiar el tamaño.
  const single = chosen.length === 1 ? chosen[0]! : null;
  const oneGroup = !single && chosen.length > 1 && groups.size === 1 && !groups.has(null) ? chosen : null;

  const focusGrid = (el: Element) => (el.closest('[role=grid]') as HTMLElement | null)?.focus({ preventScroll: true });

  const startMove = (e: PointerEvent<HTMLElement>, o: Drawing) => {
    if (e.button !== 0 || ctl.mode) return;
    e.stopPropagation();
    focusGrid(e.currentTarget);
    if (ctl.editing && ctl.editing.id !== o.id) ctl.endEdit(true);
    const was = ctl.selected.has(o.id);
    if (e.pointerType === 'touch' && !was) {
      // Con el dedo, un objeto que no está elegido deja desplazar la hoja: se elige al soltar sin moverse.
      drag.current = { kind: 'tap', x: e.clientX, y: e.clientY, id: o.id };
      return;
    }
    const toggle = e.shiftKey || e.ctrlKey || e.metaKey;
    if (toggle) ctl.select([o.id], 'toggle');
    else if (!was) ctl.select([o.id]);
    if (ctl.readOnly) {
      if (was && !toggle) ctl.select([o.id]);
      return;
    }
    if (toggle && was) return;
    const ids = was ? ctl.selected : new Set(ctl.objects.filter((x) => x.id === o.id || (o.group && x.group === o.group)).map((x) => x.id));
    const orig = ctl.objects.filter((x) => ids.has(x.id) || (toggle && x.id === o.id));
    // Si ya estaba elegido junto con otros, al soltar sin arrastrar queda solo él (como Excel).
    drag.current = { kind: 'move', x: e.clientX, y: e.clientY, orig, moved: false, solo: was && !toggle ? o.id : null };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const startHandle = (e: PointerEvent<HTMLElement>, handle: ResizeHandle | 'rotate' | 'a' | 'b', target: Drawing[]) => {
    if (e.button !== 0 || ctl.readOnly) return;
    e.stopPropagation();
    focusGrid(e.currentTarget);
    const first = target[0]!;
    if (handle === 'rotate') {
      const r = (e.currentTarget.closest('.rc-draw__item') ?? e.currentTarget).getBoundingClientRect();
      drag.current = { kind: 'rotate', cx: r.left + r.width / 2, cy: r.top + r.height / 2, orig: first };
    } else if (handle === 'a' || handle === 'b') {
      const b = boxOf(first, rows, cols);
      const a = { x: b.left + (first.fh ? b.width : 0), y: b.top + (first.fv ? b.height : 0) };
      const z = { x: b.left + (first.fh ? 0 : b.width), y: b.top + (first.fv ? 0 : b.height) };
      drag.current = { kind: 'end', x: e.clientX, y: e.clientY, orig: first, fixed: handle === 'a' ? z : a, start: handle === 'a' ? a : z };
    } else {
      const box = target.length === 1 ? boxOf(first, rows, cols) : bounds(target.map((o) => boxOf(o, rows, cols)));
      const keep = target.length > 1 || first.kind === 'image' || first.kind === 'icon';
      drag.current = { kind: 'resize', x: e.clientX, y: e.clientY, handle, orig: target, box, keep, rot: target.length === 1 ? first.rot : 0 };
    }
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const onMove = (e: PointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d || d.kind === 'tap') return;
    let dx = 'x' in d ? e.clientX - d.x : 0;
    let dy = 'y' in d ? e.clientY - d.y : 0;
    const out: Drawing[] = [];
    if (d.kind === 'move') {
      if (!d.moved && Math.abs(dx) < 3 && Math.abs(dy) < 3) return;
      d.moved = true;
      if (e.shiftKey) {
        if (Math.abs(dx) > Math.abs(dy)) dy = 0;
        else dx = 0;
      }
      // Nada sale por arriba ni por la izquierda de la hoja.
      const all = bounds(d.orig.map((o) => boxOf(o, rows, cols)));
      dx = Math.max(dx, -all.left);
      dy = Math.max(dy, -all.top);
      for (const o of d.orig) {
        const b = boxOf(o, rows, cols);
        out.push(placed(o, { ...b, left: b.left + dx, top: b.top + dy }, rows, cols));
      }
    } else if (d.kind === 'resize') {
      const keep = d.keep !== e.shiftKey && d.handle.length === 2;
      const nb = d.orig.length === 1 ? resizedRotated(d.box, d.handle, dx, dy, keep, d.rot) : resized(d.box, d.handle, dx, dy, keep);
      const sx = nb.width / d.box.width;
      const sy = nb.height / d.box.height;
      for (const o of d.orig) {
        const b = d.orig.length === 1 ? d.box : boxOf(o, rows, cols);
        const box = d.orig.length === 1 ? nb : {
          left: nb.left + (b.left - d.box.left) * sx, top: nb.top + (b.top - d.box.top) * sy, width: b.width * sx, height: b.height * sy,
        };
        out.push(placed(o, { ...box, left: Math.max(0, box.left), top: Math.max(0, box.top) }, rows, cols));
      }
    } else if (d.kind === 'rotate') {
      const rot = angleTo({ left: d.cx, top: d.cy, width: 0, height: 0 }, e.clientX, e.clientY, e.shiftKey);
      out.push({ ...d.orig, rot });
    } else {
      let end = { x: d.start.x + dx, y: d.start.y + dy };
      if (e.shiftKey) end = snap45(d.fixed, end);
      const left = Math.max(0, Math.min(d.fixed.x, end.x));
      const top = Math.max(0, Math.min(d.fixed.y, end.y));
      const width = Math.abs(end.x - d.fixed.x);
      const height = Math.abs(end.y - d.fixed.y);
      const o = placed(d.orig, { left, top, width, height }, rows, cols);
      o.w = Math.max(0.01, Math.round((width / zoom) * 100) / 100);
      o.h = Math.max(0.01, Math.round((height / zoom) * 100) / 100);
      // El extremo que no se mueve sigue siendo el mismo: si se cruza, la línea se voltea.
      const startIsFixed = d.fixed.x === boxOf(d.orig, rows, cols).left + (d.orig.fh ? boxOf(d.orig, rows, cols).width : 0)
        && d.fixed.y === boxOf(d.orig, rows, cols).top + (d.orig.fv ? boxOf(d.orig, rows, cols).height : 0);
      const from = startIsFixed ? d.fixed : end;
      const to = startIsFixed ? end : d.fixed;
      o.fh = to.x < from.x;
      o.fv = to.y < from.y;
      out.push(o);
    }
    ctl.setPreview(Object.fromEntries(out.map((o) => [o.id, o])));
  };

  const onUp = (e: PointerEvent<HTMLElement>) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.kind === 'tap') {
      if (Math.abs(e.clientX - d.x) < 8 && Math.abs(e.clientY - d.y) < 8) ctl.select([d.id]);
      return;
    }
    if (d.kind === 'move' && !d.moved) {
      if (d.solo) ctl.select([d.solo]);
      return;
    }
    const p = ctl.preview;
    if (p && Object.keys(p).length) ctl.commit(Object.values(p));
    else ctl.setPreview(null);
  };

  const onCancel = () => {
    drag.current = null;
    ctl.setPreview(null);
  };

  const items: ReactNode[] = list.map((o0) => {
    const o = shown(o0);
    const b = boxOf(o, rows, cols);
    const isSel = ctl.selected.has(o.id);
    const line = o.kind === 'shape' && LINES.has(o.shape);
    const style: CSSProperties = {
      left: b.left - ox, top: b.top - oy, width: b.width, height: b.height,
      transform: o.rot ? `rotate(${o.rot}deg)` : undefined,
    };
    const editing = ctl.editing?.id === o.id;
    return (
      <div key={o.id} className={`rc-draw__item${isSel ? ' is-selected' : ''}${line ? ' is-line' : ''}${isSel && !ctl.readOnly ? ' is-movable' : ''}`}
        style={style} data-object={o.name} data-id={o.id}
        onPointerDown={(e) => startMove(e, o0)} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onCancel}
        onDoubleClick={(e) => {
          e.stopPropagation();
          if (o.kind === 'shape' || o.kind === 'text') ctl.startEdit(o.id);
          else if ((o.kind === 'chart' || o.kind === 'slicer') && !ctl.readOnly) ctl.format();
        }}
        onContextMenu={(e) => {
          e.preventDefault();
          e.stopPropagation();
          if (!ctl.selected.has(o.id)) ctl.select([o.id]);
          ctl.menu(e.clientX, e.clientY);
        }}>
        <Content o={o} w={b.width} h={b.height} zoom={zoom} url={ctl.imageUrl} hideText={editing} chart={ctl.chart} slicer={ctl.slicer} interactive />
        {isSel && <span className="rc-draw__sel" />}
        {single?.id === o.id && !ctl.readOnly && (
          <Handles target={[o0]} shown={o} line={line} rotate={!line && o.kind !== 'chart' && o.kind !== 'slicer'} onStart={startHandle} onMove={onMove} onUp={onUp} onCancel={onCancel} />
        )}
      </div>
    );
  });

  let groupBox: ReactNode = null;
  if (oneGroup && oneGroup.every(part)) {
    const g = bounds(oneGroup.map((o) => boxOf(shown(o), rows, cols)));
    groupBox = (
      <div className="rc-draw__group" style={{ left: g.left - ox, top: g.top - oy, width: g.width, height: g.height }}>
        {!ctl.readOnly && <Handles target={oneGroup} shown={oneGroup[0]!} line={false} rotate={false} onStart={startHandle} onMove={onMove} onUp={onUp} onCancel={onCancel} />}
      </div>
    );
  }

  return (
    <div className="rc-draw" aria-hidden="true">
      {items}
      {groupBox}
    </div>
  );
}

type Handler = (e: PointerEvent<HTMLElement>) => void;

/** Los controladores de un objeto (o de un grupo): ocho para el tamaño y uno para girar; en una línea, sus dos extremos. */
function Handles({ target, shown, line, rotate, onStart, onMove, onUp, onCancel }: {
  target: Drawing[]; shown: Drawing; line: boolean; rotate: boolean;
  onStart: (e: PointerEvent<HTMLElement>, handle: ResizeHandle | 'rotate' | 'a' | 'b', target: Drawing[]) => void;
  onMove: Handler; onUp: Handler; onCancel: () => void;
}) {
  const events = { onPointerMove: onMove, onPointerUp: onUp, onPointerCancel: onCancel };
  if (line) {
    return (['a', 'b'] as const).map((h) => {
      const atEnd = h === 'b';
      const right = shown.fh !== atEnd;
      const bottom = shown.fv !== atEnd;
      return (
        <span key={h} className="rc-draw__h rc-draw__h--end" style={{ left: right ? '100%' : 0, top: bottom ? '100%' : 0 }}
          onPointerDown={(e) => onStart(e, h, target)} {...events} />
      );
    });
  }
  return (
    <>
      {HANDLES.map((h) => (
        <span key={h} className={`rc-draw__h rc-draw__h--${h}`} onPointerDown={(e) => onStart(e, h, target)} {...events} />
      ))}
      {rotate && <span className="rc-draw__rot" onPointerDown={(e) => onStart(e, 'rotate', target)} {...events} />}
    </>
  );
}

function snap45(from: { x: number; y: number }, to: { x: number; y: number }) {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const len = Math.hypot(dx, dy);
  const a = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * (Math.PI / 4);
  return { x: from.x + len * Math.cos(a), y: from.y + len * Math.sin(a) };
}

/** Lo que se ve de un objeto (sin la selección). También lo usan las vistas previas de los paneles. */
export function Content({ o, w, h, zoom, url, hideText = false, chart, slicer, interactive = false }: {
  o: Drawing; w: number; h: number; zoom: number; url: (image: string) => string; hideText?: boolean; chart: ChartCtx; slicer: SlicerCtx;
  /** En la hoja (no en la miniatura del panel): los botones de una segmentación filtran. */
  interactive?: boolean;
}) {
  if (o.kind === 'chart') {
    // Se dibuja al 100 % y el navegador lo escala (con el zoom de la hoja o en la miniatura del panel).
    return <ChartView chart={o} data={chart.data[o.id] ?? null} width={o.w} height={o.h} settings={chart.settings} text={chart.text} />;
  }
  if (o.kind === 'slicer') return <SlicerView slicer={o} width={w} height={h} ctx={slicer} interactive={interactive} />;
  const flip = o.fh || o.fv ? `scale(${o.fh ? -1 : 1}, ${o.fv ? -1 : 1})` : undefined;
  if (o.kind === 'image') {
    const border = o.line ? `${Math.max(1, o.lw * PX_PER_PT * zoom)}px solid ${o.line}` : undefined;
    return <img className="rc-draw__img" src={url(o.image)} alt="" draggable={false} style={{ transform: flip, border }} />;
  }
  if (o.kind === 'icon') {
    const Icon = ICONS[o.icon];
    return Icon ? <Icon className="rc-draw__icon" width="100%" height="100%" color={o.fill} style={{ transform: flip }} aria-hidden="true" /> : null;
  }
  const line = LINES.has(o.shape);
  const sw = o.line ? Math.max(0.5, o.lw * PX_PER_PT * zoom) : 0;
  const { d, extra } = shapePath(o.shape, Math.max(w, 0.01), Math.max(h, 0.01));
  const marker = o.shape === 'arrow' && o.line ? `rc-arrow-${o.id}` : null;
  const f = o.font;
  const textStyle: CSSProperties = {
    justifyContent: f.align === 'left' ? 'flex-start' : f.align === 'right' ? 'flex-end' : 'center',
    alignItems: f.valign === 'top' ? 'flex-start' : f.valign === 'bottom' ? 'flex-end' : 'center',
    textAlign: f.align, color: f.color, fontSize: f.sz * PX_PER_PT * zoom, fontWeight: f.b ? 700 : 400, fontStyle: f.i ? 'italic' : 'normal',
    textDecoration: f.u ? 'underline' : 'none', padding: `${3.6 * PX_PER_PT * zoom}px ${7.2 * PX_PER_PT * zoom}px`,
    transform: o.fv ? 'rotate(180deg)' : undefined,
  };
  return (
    <>
      <svg className="rc-draw__svg" width={Math.max(w, 1)} height={Math.max(h, 1)} overflow="visible" style={{ transform: flip }} aria-hidden="true">
        {marker && (
          <defs>
            <marker id={marker} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="4" markerHeight="4" orient="auto-start-reverse" markerUnits="strokeWidth">
              <path d="M0,0 L10,5 L0,10 z" fill={o.line!} />
            </marker>
          </defs>
        )}
        {line && <path className="rc-draw__hit" d={d} />}
        <path d={d} fill={line ? 'none' : (o.fill ?? 'none')} fillRule="evenodd" stroke={o.line ?? 'none'} strokeWidth={sw} markerEnd={marker ? `url(#${marker})` : undefined}
          vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
        {extra && <path d={extra} fill="none" stroke={o.line ?? 'none'} strokeWidth={sw} vectorEffect="non-scaling-stroke" />}
      </svg>
      {!line && !hideText && o.text && <div className="rc-draw__text" style={textStyle}>{o.text}</div>}
    </>
  );
}

/** El cuadro para escribir el texto de una forma, encima de ella (fuera de la cuadrícula, como el editor de celdas). */
export function DrawingEditor({ ctl, box, zoom, onDone }: { ctl: DrawingCtl; box: Box; zoom: number; onDone: () => void }) {
  const ed = ctl.editing;
  const obj = ed ? ctl.objects.find((o) => o.id === ed.id) : undefined;
  if (!ed || !obj || (obj.kind !== 'shape' && obj.kind !== 'text')) return null;
  return <ShapeTextEditor key={ed.id} ctl={ctl} value={ed.value} obj={obj} box={box} zoom={zoom} onDone={onDone} />;
}

function ShapeTextEditor({ ctl, value, obj, box, zoom, onDone }: {
  ctl: DrawingCtl; value: string; obj: Extract<Drawing, { kind: 'shape' | 'text' }>; box: Box; zoom: number; onDone: () => void;
}) {
  // Esc (o Ctrl+Intro) y salir del cuadro terminan lo mismo: se guarda una sola vez.
  const done = useRef(false);
  const f = obj.font;
  const finish = () => {
    if (done.current) return;
    done.current = true;
    ctl.endEdit(true);
    onDone();
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) {
      e.preventDefault();
      finish();
    }
  };
  return (
    <textarea className="rc-draw-editor" value={value} autoFocus spellCheck aria-label={obj.name} maxLength={5000}
      onChange={(e) => ctl.setEditValue(e.target.value)} onBlur={finish} onKeyDown={onKeyDown}
      onFocus={(e) => e.currentTarget.setSelectionRange(e.currentTarget.value.length, e.currentTarget.value.length)}
      style={{
        left: box.left, top: box.top, width: Math.max(40, box.width), height: Math.max(24, box.height), fontSize: f.sz * PX_PER_PT * zoom,
        fontWeight: f.b ? 700 : 400, fontStyle: f.i ? 'italic' : 'normal', textAlign: f.align, color: f.color,
        background: obj.fill ?? 'var(--rc-sheet-bg)', padding: `${3.6 * PX_PER_PT * zoom}px ${7.2 * PX_PER_PT * zoom}px`,
      }} />
  );
}

/**
 * «Seleccionar objetos» (arrastrar un rectángulo elige los objetos que quedan dentro) y «dibujar una forma» (arrastrar
 * para darle tamaño; un clic la pone con su tamaño normal). Cubre la hoja mientras dura el modo; Esc lo termina.
 */
export function DrawingZone({ ctl, toSheet, onWheel, zoom }: {
  ctl: DrawingCtl; toSheet: (clientX: number, clientY: number) => { x: number; y: number }; onWheel: (dx: number, dy: number) => void; zoom: number;
}) {
  const [box, setBox] = useState<{ x0: number; y0: number; x1: number; y1: number; sx: number; sy: number } | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const mode = ctl.mode;
  if (!mode) return null;
  const local = (e: PointerEvent<HTMLDivElement>) => {
    const r = ref.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const shape = mode.kind === 'draw' ? mode.shape : null;
  const line = !!shape && LINES.has(shape);
  const onDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const p = local(e);
    const s = toSheet(e.clientX, e.clientY);
    setBox({ x0: p.x, y0: p.y, x1: p.x, y1: p.y, sx: s.x, sy: s.y });
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!box) return;
    let p = local(e);
    if (e.shiftKey && mode.kind === 'draw') {
      if (line) p = snap45({ x: box.x0, y: box.y0 }, p);
      else {
        const side = Math.max(Math.abs(p.x - box.x0), Math.abs(p.y - box.y0));
        p = { x: box.x0 + Math.sign(p.x - box.x0 || 1) * side, y: box.y0 + Math.sign(p.y - box.y0 || 1) * side };
      }
    }
    setBox({ ...box, x1: p.x, y1: p.y });
  };
  const onUp = () => {
    const b = box;
    setBox(null);
    if (!b) return;
    const dx = b.x1 - b.x0;
    const dy = b.y1 - b.y0;
    const sheetBox = { left: Math.max(0, Math.min(b.sx, b.sx + dx)), top: Math.max(0, Math.min(b.sy, b.sy + dy)), width: Math.abs(dx), height: Math.abs(dy) };
    if (mode.kind === 'select') {
      ctl.selectIn(sheetBox);
      return;
    }
    if (Math.abs(dx) < 4 && Math.abs(dy) < 4) {
      // Un clic: la forma con su tamaño normal, ahí.
      const w = (mode.text ? 160 : 120) * zoom;
      const h = (mode.text ? 60 : line ? 0 : 80) * zoom;
      ctl.drawIn({ left: b.sx, top: b.sy, width: w, height: h });
      return;
    }
    ctl.drawIn(sheetBox, { fh: line && dx < 0, fv: line && dy < 0 });
  };
  const rect = box && {
    left: Math.min(box.x0, box.x1), top: Math.min(box.y0, box.y1), width: Math.abs(box.x1 - box.x0), height: Math.abs(box.y1 - box.y0),
  };
  return (
    <div ref={ref} className={`rc-draw-zone rc-draw-zone--${mode.kind}`} aria-hidden="true" onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp}
      onPointerCancel={() => setBox(null)} onWheel={(e) => onWheel(e.deltaX, e.deltaY)} onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
        ctl.setMode(null);
      }}>
      {rect && (line
        ? (
          <svg className="rc-draw-zone__line" aria-hidden="true">
            <line x1={box.x0} y1={box.y0} x2={box.x1} y2={box.y1} />
          </svg>
        )
        : <div className={`rc-draw-zone__box${mode.kind === 'draw' ? ' is-shape' : ''}`} style={rect} />)}
    </div>
  );
}
