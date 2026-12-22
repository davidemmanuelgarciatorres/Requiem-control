import { useCallback, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { Grid, type GridProps } from './Grid';
import type { Rect } from './model/types';
import { mainPane, moveSplit, MIN_PANE, paneAxes, paneIds, SPLIT_BAR, type PaneId, type PaneScroll, type SplitState } from './model/split';

export type SplitLabels = {
  /** El nombre de cada panel (se agrega al de la cuadrícula): con cuatro, `tl`…`br`; con dos, arriba/abajo o
   * izquierda/derecha. */
  panes: Record<PaneId | 'top' | 'bottom' | 'left' | 'right', string>;
  barH: string;
  barV: string;
};

type Props = {
  /** null: la hoja sin dividir (un solo panel). */
  split: SplitState | null;
  onSplit: (next: SplitState | null) => void;
  grid: GridProps;
  labels: SplitLabels;
};

const ALL: PaneId[] = ['tl', 'tr', 'bl', 'br'];

/**
 * La hoja en uno, dos o cuatro paneles (Vista → Dividir ventana). Cada panel es una cuadrícula con su propio
 * desplazamiento; los de una misma fila se mueven juntos hacia arriba y abajo, y los de una misma columna, hacia los
 * lados. Lo elegido es uno solo. El panel activo (el último donde se hizo clic) es el que sigue a la celda activa y
 * donde se escribe. Las barras se arrastran (o se mueven con las flechas); doble clic en una la quita.
 */
export function SplitView({ split, onSplit, grid, labels }: Props) {
  const boxRef = useRef<HTMLDivElement>(null);
  const paneEls = useRef<Partial<Record<PaneId, HTMLDivElement | null>>>({});
  const scroll = useRef<PaneScroll>({ lx: 0, rx: 0, ty: 0, by: 0 });
  // Los desplazamientos que puso esta vista en un panel: su aviso no se reenvía a los otros (no se persiguen entre sí).
  const expected = useRef<Partial<Record<PaneId, { x: number; y: number }>>>({});
  // El panel activo es de una división: al dividir de nuevo, vuelve a ser el que tiene la celda activa.
  const [chosen, setChosen] = useState<{ id: PaneId; of: PaneScroll | undefined }>({ id: 'tl', of: undefined });
  const [drag, setDrag] = useState<null | { axis: 'x' | 'y'; pos: number }>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const panes = paneIds(split);
  const panesRef = useRef(panes);
  const current = chosen.of === split?.scroll && panes.includes(chosen.id) ? chosen.id : mainPane(split);
  const setActive = (id: PaneId) => setChosen((c) => (c.id === id && c.of === split?.scroll ? c : { id, of: split?.scroll }));

  const bodyOf = (id: PaneId) => paneEls.current[id]?.querySelector<HTMLElement>('.rc-grid-body') ?? null;
  const place = useCallback((id: PaneId) => {
    const el = paneEls.current[id]?.querySelector<HTMLElement>('.rc-grid-body');
    if (!el) return;
    const ax = paneAxes(id);
    const x = scroll.current[ax.x];
    const y = scroll.current[ax.y];
    if (Math.abs(el.scrollLeft - x) <= 1 && Math.abs(el.scrollTop - y) <= 1) return;
    expected.current[id] = { x, y };
    el.scrollLeft = x;
    el.scrollTop = y;
  }, []);

  useLayoutEffect(() => {
    panesRef.current = panes;
  });
  useLayoutEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const update = () => setSize({ w: el.clientWidth, h: el.clientHeight });
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(update) : null;
    ro?.observe(el);
    return () => ro?.disconnect();
  }, []);

  // Un panel se desplazó: los de su fila y su columna lo siguen.
  const onScrollFor = useMemo(() => {
    const out = {} as Record<PaneId, (x: number, y: number) => void>;
    for (const id of ALL) {
      out[id] = (x, y) => {
        const e = expected.current[id];
        if (e) {
          delete expected.current[id];
          if (Math.abs(e.x - x) <= 1 && Math.abs(e.y - y) <= 1) return;
        }
        const ax = paneAxes(id);
        scroll.current = { ...scroll.current, [ax.x]: x, [ax.y]: y };
        for (const other of panesRef.current) if (other !== id) place(other);
      };
    }
    return out;
  }, [place]);

  // Lo que se ve en cada panel, junto (el formato condicional se pide para todo lo visible).
  const seen = useRef<Partial<Record<PaneId, Rect[]>>>({});
  const onVisibleRef = useRef(grid.onVisible);
  useLayoutEffect(() => {
    onVisibleRef.current = grid.onVisible;
  });
  const onVisibleFor = useMemo(() => {
    const out = {} as Record<PaneId, (areas: Rect[]) => void>;
    for (const id of ALL) {
      out[id] = (areas) => {
        seen.current[id] = areas;
        onVisibleRef.current?.(panesRef.current.flatMap((p) => seen.current[p] ?? []));
      };
    }
    return out;
  }, []);

  // Al dividir, cada panel empieza donde estaba lo que muestra. Solo cuando la división es nueva: mover una barra
  // conserva el mismo objeto `scroll`.
  const fresh = split?.scroll;
  useLayoutEffect(() => {
    if (!fresh) return;
    scroll.current = { ...fresh };
    for (const id of paneIds(split)) place(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fresh, place]);

  const sizeOf = (axis: 'x' | 'y') => {
    const box = boxRef.current?.getBoundingClientRect();
    return box ? (axis === 'x' ? box.width : box.height) : 0;
  };
  // Dónde empiezan las celdas en el panel de arriba a la izquierda (después de los títulos): una barra más cerca que
  // eso del principio deja ver solo títulos.
  const startOf = (axis: 'x' | 'y') => {
    const box = boxRef.current?.getBoundingClientRect();
    const body = bodyOf('tl')?.getBoundingClientRect();
    if (!box || !body) return 0;
    return axis === 'x' ? body.left - box.left : body.top - box.top;
  };
  const move = (axis: 'x' | 'y', pos: number) => {
    if (!split) return;
    const out = moveSplit(split, scroll.current, axis, pos, startOf(axis), sizeOf(axis));
    scroll.current = out.scroll;
    for (const id of panesRef.current) place(id);
    onSplit(out.split ? { ...out.split, scroll: split.scroll } : null);
    // Lo que quedó se acomoda cuando los paneles ya tienen su tamaño nuevo.
    requestAnimationFrame(() => {
      for (const id of panesRef.current) place(id);
    });
  };

  const onBarDown = (axis: 'x' | 'y') => (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    setDrag({ axis, pos: split ? split[axis] : 0 });
  };
  const onBarMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag) return;
    const box = boxRef.current!.getBoundingClientRect();
    const raw = drag.axis === 'x' ? e.clientX - box.left : e.clientY - box.top;
    setDrag({ ...drag, pos: Math.max(0, Math.min(raw, drag.axis === 'x' ? box.width : box.height)) });
  };
  const onBarUp = () => {
    if (!drag) return;
    setDrag(null);
    move(drag.axis, drag.pos);
  };
  // Doble clic quita la división (la barra va al final, como al arrastrarla hasta el borde).
  const onBarRemove = (axis: 'x' | 'y') => () => move(axis, sizeOf(axis));
  const onBarKey = (axis: 'x' | 'y') => (e: KeyboardEvent<HTMLDivElement>) => {
    if (!split) return;
    const step = e.shiftKey ? 50 : 10;
    const keys: Record<string, number> = axis === 'y' ? { ArrowUp: -step, ArrowDown: step } : { ArrowLeft: -step, ArrowRight: step };
    if (e.key in keys) {
      e.preventDefault();
      const size = sizeOf(axis);
      const start = startOf(axis);
      // Con las flechas la barra no se quita al llegar a un borde (para eso, Suprimir o doble clic).
      move(axis, Math.max(start + MIN_PANE, Math.min(split[axis] + keys[e.key]!, size - MIN_PANE - SPLIT_BAR)));
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      move(axis, sizeOf(axis));
    }
  };

  const x = split?.x ?? 0;
  const y = split?.y ?? 0;
  const two = panes.length === 2;
  const paneLabel = (id: PaneId) => {
    if (!split) return grid.labels.grid;
    const name = two ? labels.panes[id === 'tl' ? (x ? 'left' : 'top') : id === 'tr' ? 'right' : 'bottom'] : labels.panes[id];
    return `${grid.labels.grid} · ${name}`;
  };
  const geometry = (id: PaneId) => ({
    left: id[1] === 'l' ? 0 : x + SPLIT_BAR,
    top: id[0] === 't' ? 0 : y + SPLIT_BAR,
    ...(id[1] === 'l' && x ? { width: x } : { right: 0 }),
    ...(id[0] === 't' && y ? { height: y } : { bottom: 0 }),
  });
  const bar = (axis: 'x' | 'y') => {
    const value = axis === 'x' ? x : y;
    return (
      <div key={`bar-${axis}`} className={`rc-split__bar rc-split__bar--${axis}`} role="separator" tabIndex={0}
        aria-orientation={axis === 'x' ? 'vertical' : 'horizontal'} aria-label={axis === 'x' ? labels.barV : labels.barH}
        aria-valuemin={0} aria-valuemax={Math.round(axis === 'x' ? size.w : size.h) || undefined} aria-valuenow={value}
        style={axis === 'x' ? { left: value, width: SPLIT_BAR } : { top: value, height: SPLIT_BAR }}
        onPointerDown={onBarDown(axis)} onPointerMove={onBarMove} onPointerUp={onBarUp} onPointerCancel={() => setDrag(null)}
        onDoubleClick={onBarRemove(axis)} onKeyDown={onBarKey(axis)} />
    );
  };

  return (
    <div ref={boxRef} className={`rc-split${split ? ' is-split' : ''}`}>
      {panes.map((id) => (
        <div key={id} ref={(el) => { paneEls.current[id] = el; }} className={`rc-split__pane${id === current && split ? ' is-active' : ''}`}
          style={geometry(id)} data-pane={id}
          onPointerDownCapture={() => setActive(id)} onFocusCapture={() => setActive(id)}>
          <Grid {...grid} labels={{ ...grid.labels, grid: paneLabel(id) }}
            // Lo que se está escribiendo va solo en el panel activo (en los otros, un clic lo termina, como al elegir otra celda).
            editing={id === current ? grid.editing : null}
            onVisible={grid.onVisible ? onVisibleFor[id] : undefined}
            pane={split ? { id, main: id === current, colHeads: id[0] === 't', rowHeads: id[1] === 'l', onScrollPos: onScrollFor[id] } : undefined} />
        </div>
      ))}
      {y > 0 && bar('y')}
      {x > 0 && bar('x')}
      {drag && (
        <div className={`rc-split__ghost rc-split__ghost--${drag.axis}`} aria-hidden="true"
          style={drag.axis === 'x' ? { left: drag.pos, width: SPLIT_BAR } : { top: drag.pos, height: SPLIT_BAR }} />
      )}
    </div>
  );
}
