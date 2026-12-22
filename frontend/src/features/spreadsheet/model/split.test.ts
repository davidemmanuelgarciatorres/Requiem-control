import { describe, expect, it } from 'vitest';
import { mainPane, moveSplit, paneAxes, paneIds, splitAt } from './split';

const body = { left: 46, top: 22, w: 800, h: 500 };

describe('Vista → Dividir ventana', () => {
  it('names the panes, the one that stays active and the scroll each one follows', () => {
    expect(paneIds(null)).toEqual(['tl']);
    expect(paneIds({ x: 300, y: 0 })).toEqual(['tl', 'tr']);
    expect(paneIds({ x: 0, y: 200 })).toEqual(['tl', 'bl']);
    expect(paneIds({ x: 300, y: 200 })).toEqual(['tl', 'tr', 'bl', 'br']);
    expect(mainPane({ x: 300, y: 200 })).toBe('br');
    expect(mainPane({ x: 0, y: 200 })).toBe('bl');
    expect(mainPane({ x: 300, y: 0 })).toBe('tr');
    expect(mainPane(null)).toBe('tl');
    // Los de una misma fila comparten el desplazamiento vertical; los de una misma columna, el horizontal.
    expect(paneAxes('tr')).toEqual({ x: 'rx', y: 'ty' });
    expect(paneAxes('bl')).toEqual({ x: 'lx', y: 'by' });
  });

  it('splits above and to the left of the active cell, and nothing moves on the screen', () => {
    expect(splitAt({ left: 300, top: 200 }, { x: 0, y: 0 }, body)).toEqual({ x: 346, y: 222, scroll: { lx: 0, ty: 0, rx: 300, by: 200 } });
    // Desplazada: los paneles de la derecha y de abajo empiezan en la celda activa.
    expect(splitAt({ left: 400, top: 150 }, { x: 100, y: 50 }, body)).toEqual({ x: 346, y: 122, scroll: { lx: 100, ty: 50, rx: 400, by: 150 } });
  });

  it('splits only one way from the first row or column shown, and in four from the first cell shown', () => {
    expect(splitAt({ left: 300, top: 50 }, { x: 0, y: 50 }, body)).toEqual({ x: 346, y: 0, scroll: { lx: 0, ty: 50, rx: 300, by: 50 } });
    expect(splitAt({ left: 100, top: 200 }, { x: 100, y: 0 }, body)).toEqual({ x: 0, y: 222, scroll: { lx: 100, ty: 0, rx: 100, by: 200 } });
    expect(splitAt({ left: 0, top: 0 }, { x: 0, y: 0 }, body)).toEqual({ x: 446, y: 272, scroll: { lx: 0, ty: 0, rx: 400, by: 250 } });
  });

  it('keeps every pane usable: a bar near an edge comes closer, and with no room there is no split', () => {
    expect(splitAt({ left: 790, top: 10 }, { x: 0, y: 0 }, body)?.x).toBe(46 + 800 - 40 - 6);
    expect(splitAt({ left: 20, top: 200 }, { x: 0, y: 0 }, body)?.x).toBe(46 + 40);
    expect(splitAt({ left: 30, top: 30 }, { x: 0, y: 0 }, { left: 46, top: 22, w: 60, h: 60 })).toBeNull();
  });

  it('moves a bar keeping the far pane in place, and removes it near an edge', () => {
    const split = { x: 346, y: 222, scroll: { lx: 0, ty: 0, rx: 300, by: 200 } };
    const sc = { lx: 0, ty: 30, rx: 300, by: 260 };
    const down = moveSplit(split, sc, 'y', 272, 22, 522);
    expect(down.split).toMatchObject({ x: 346, y: 272 });
    expect(down.scroll).toEqual({ lx: 0, ty: 30, rx: 300, by: 310 });
    // Cerca del principio: queda lo del panel de abajo, y sigue la división vertical.
    const top = moveSplit(split, sc, 'y', 40, 22, 522);
    expect(top.split).toMatchObject({ x: 346, y: 0 });
    expect(top.scroll.ty).toBe(260);
    // Cerca del final: queda lo de arriba.
    const bottom = moveSplit(split, sc, 'y', 500, 22, 522);
    expect(bottom.split).toMatchObject({ y: 0 });
    expect(bottom.scroll.ty).toBe(30);
    // Sin la otra división, ya no hay paneles.
    expect(moveSplit({ ...split, x: 0 }, sc, 'y', 500, 22, 522).split).toBeNull();
    const left = moveSplit(split, sc, 'x', 10, 46, 846);
    expect(left.split).toMatchObject({ x: 0, y: 222 });
    expect(left.scroll.lx).toBe(300);
  });
});
