/**
 * Vista → Dividir ventana (como Excel): la hoja en dos o cuatro paneles. Los paneles de una misma fila se desplazan
 * juntos hacia arriba y hacia abajo; los de una misma columna, juntos hacia los lados. Lo elegido es uno solo para todos.
 *
 * Todo está en píxeles desde la esquina superior izquierda del espacio de la hoja (con los títulos de filas y
 * columnas): `x` es el ancho de los paneles de la izquierda y `y` el alto de los de arriba (0: no se divide así).
 */

/** Los paneles: `t`/`b` arriba o abajo, `l`/`r` izquierda o derecha. Sin dividir solo está `tl`. */
export type PaneId = 'tl' | 'tr' | 'bl' | 'br';
/** Hasta dónde se desplazó cada columna de paneles (`lx`, `rx`) y cada fila (`ty`, `by`). */
export type PaneScroll = { lx: number; rx: number; ty: number; by: number };
export type SplitState = { x: number; y: number; scroll: PaneScroll };

/** El grosor de la barra que separa los paneles. */
export const SPLIT_BAR = 6;
/** Lo mínimo que mide un panel: si la barra queda más cerca del borde, esa división se quita (como en Excel). */
export const MIN_PANE = 40;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Los paneles que hay con esta división (el primero siempre es `tl`). */
export function paneIds(split: Pick<SplitState, 'x' | 'y'> | null): PaneId[] {
  if (!split) return ['tl'];
  if (split.x && split.y) return ['tl', 'tr', 'bl', 'br'];
  if (split.x) return ['tl', 'tr'];
  if (split.y) return ['tl', 'bl'];
  return ['tl'];
}

/** Qué desplazamientos sigue un panel: el horizontal de su columna y el vertical de su fila. */
export function paneAxes(id: PaneId): { x: 'lx' | 'rx'; y: 'ty' | 'by' } {
  return { x: id[1] === 'l' ? 'lx' : 'rx', y: id[0] === 't' ? 'ty' : 'by' };
}

/** El panel que queda activo al dividir: el que tiene la celda activa (abajo a la derecha si son cuatro). */
export function mainPane(split: Pick<SplitState, 'x' | 'y'> | null): PaneId {
  if (!split) return 'tl';
  return split.x && split.y ? 'br' : split.x ? 'tr' : split.y ? 'bl' : 'tl';
}

/**
 * Dónde divide «Vista → Dividir», como Excel: arriba y a la izquierda de la celda activa. Si la celda está en la primera
 * fila que se ve, solo a su izquierda; en la primera columna, solo arriba; en la primera celda que se ve, en cuatro por
 * la mitad. Nada se mueve en la pantalla: los paneles nuevos empiezan donde estaba lo que muestran.
 *
 * `cell`: dónde empieza la celda activa en la hoja (píxeles); `scroll`: cuánto se había desplazado; `body`: dónde está
 * la zona de las celdas dentro del espacio de la hoja (después de los títulos) y su tamaño. Devuelve null si no cabe.
 */
export function splitAt(
  cell: { left: number; top: number },
  scroll: { x: number; y: number },
  body: { left: number; top: number; w: number; h: number },
): SplitState | null {
  const dx = cell.left - scroll.x;
  const dy = cell.top - scroll.y;
  const inX = dx > 0.5 && dx < body.w;
  const inY = dy > 0.5 && dy < body.h;
  let x = inX ? body.left + dx : 0;
  let y = inY ? body.top + dy : 0;
  if (!x && !y) {
    x = body.left + Math.round(body.w / 2);
    y = body.top + Math.round(body.h / 2);
  }
  // Un panel muy angosto no sirve: la barra se acerca al centro, o no se divide si no hay lugar.
  const fit = (v: number, start: number, size: number) =>
    !v ? 0 : size < 2 * MIN_PANE + SPLIT_BAR ? 0 : clamp(Math.round(v), start + MIN_PANE, start + size - MIN_PANE - SPLIT_BAR);
  x = fit(x, body.left, body.w);
  y = fit(y, body.top, body.h);
  if (!x && !y) return null;
  return {
    x, y,
    scroll: {
      lx: scroll.x, ty: scroll.y,
      // Los paneles de la derecha y de abajo empiezan justo en lo que se veía en ese lugar.
      rx: x ? Math.max(0, scroll.x + x - body.left) : scroll.x,
      by: y ? Math.max(0, scroll.y + y - body.top) : scroll.y,
    },
  };
}

/**
 * Mover una barra a `pos` (dentro de un espacio de tamaño `size`, cuya zona de celdas empieza en `start`). Lo que se ve
 * en el panel de abajo (o de la derecha) se queda en su lugar en la pantalla. Si la barra llega cerca de un borde, esa
 * división se quita: cerca del principio queda lo del panel de abajo (o de la derecha), como en Excel.
 */
export function moveSplit(
  split: SplitState, scroll: PaneScroll, axis: 'x' | 'y', pos: number, start: number, size: number,
): { split: SplitState | null; scroll: PaneScroll } {
  const far = axis === 'x' ? 'rx' : 'by';
  const near = axis === 'x' ? 'lx' : 'ty';
  const old = split[axis];
  const next = { ...scroll };
  let value = Math.round(pos);
  if (value < start + MIN_PANE) {
    next[near] = scroll[far];
    value = 0;
  } else if (value > size - MIN_PANE - SPLIT_BAR) {
    value = 0;
  } else {
    next[far] = Math.max(0, scroll[far] + (value - old));
  }
  const moved = { ...split, [axis]: value };
  return { split: moved.x || moved.y ? moved : null, scroll: next };
}
