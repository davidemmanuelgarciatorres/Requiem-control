import { describe, expect, it } from 'vitest';
import { Axis } from '../layout';
import {
  aligned, anchorAt, angleTo, boxOf, duplicated, grouped, nextName, objectsOf, placed, reordered, resized, resizedRotated, shapePath, SHAPES, withGroups,
  type Drawing,
} from './drawings';

const axes = (zoom = 1) => ({ rows: new Axis(100, { 2: 40 }, [], 24, zoom), cols: new Axis(30, { 1: 50 }, [], 100, zoom) });
const shape = (id: string, over: Partial<Drawing> = {}): Drawing => ({
  id, name: `Rectángulo ${id}`, alt: '', kind: 'shape', shape: 'rect', r: 0, c: 0, x: 0, y: 0, w: 100, h: 50, rot: 0, fh: false, fv: false, hidden: false,
  group: null, fill: '#4472C4', line: null, lw: 1, text: '', font: { sz: 11, b: false, i: false, u: false, color: '#FFFFFF', align: 'center', valign: 'middle' },
  ...over,
} as Drawing);

describe('posición de los objetos', () => {
  it('pasa del ancla a la pantalla y de vuelta, con zoom', () => {
    for (const zoom of [1, 1.5, 0.5]) {
      const { rows, cols } = axes(zoom);
      const o = shape('a', { r: 3, c: 2, x: 7, y: 5 });
      const b = boxOf(o, rows, cols);
      expect(b.left).toBeCloseTo(cols.start(2) + 7 * zoom);
      expect(b.width).toBeCloseTo(100 * zoom);
      const back = placed(o, b, rows, cols);
      expect([back.r, back.c, back.x, back.y, back.w, back.h]).toEqual([3, 2, 7, 5, 100, 50]);
    }
  });

  it('ancla en la celda que queda debajo del punto', () => {
    const { rows, cols } = axes();
    // Columna A mide 100, B mide 50: x = 130 cae en B con 30 px; fila 3 (índice 2) mide 40.
    expect(anchorAt(130, 24 * 2 + 10, rows, cols)).toEqual({ r: 2, c: 1, x: 30, y: 10 });
    expect(anchorAt(-5, -5, rows, cols)).toEqual({ r: 0, c: 0, x: 0, y: 0 });
  });

  it('cambia el tamaño desde cada controlador y mantiene la proporción en las esquinas', () => {
    const box = { left: 10, top: 10, width: 100, height: 50 };
    expect(resized(box, 'e', 20, 99, false)).toEqual({ left: 10, top: 10, width: 120, height: 50 });
    expect(resized(box, 'nw', 10, 5, false)).toEqual({ left: 20, top: 15, width: 90, height: 45 });
    const kept = resized(box, 'se', 100, 0, true);
    expect(kept.width / kept.height).toBeCloseTo(2);
    // Más allá del lado opuesto se detiene en 2 px (nunca queda negativo).
    expect(resized(box, 'w', 500, 0, false).width).toBe(2);
  });

  it('con el objeto girado, el lado opuesto se queda en su lugar', () => {
    const box = { left: 0, top: 0, width: 100, height: 40 };
    const rot = 90;
    // Girado 90°, el lado izquierdo («w») queda arriba: su centro está en (50, -30) en la pantalla.
    const world = (b: typeof box, lx: number, ly: number) => {
      const cx = b.left + b.width / 2;
      const cy = b.top + b.height / 2;
      const a = (rot * Math.PI) / 180;
      const dx = lx - cx;
      const dy = ly - cy;
      return { x: cx + dx * Math.cos(a) - dy * Math.sin(a), y: cy + dx * Math.sin(a) + dy * Math.cos(a) };
    };
    const fixed = world(box, 0, 20);
    // Arrastrar el lado derecho («e», que girado está abajo) 30 px hacia abajo alarga el objeto 30 px.
    const next = resizedRotated(box, 'e', 0, 30, false, rot);
    expect(next.width).toBeCloseTo(130);
    const after = world(next, next.left, next.top + next.height / 2);
    expect(after.x).toBeCloseTo(fixed.x);
    expect(after.y).toBeCloseTo(fixed.y);
  });

  it('mide el giro desde el centro, hacia arriba es 0', () => {
    const box = { left: 0, top: 0, width: 100, height: 100 };
    expect(angleTo(box, 50, -10, false)).toBeCloseTo(0);
    expect(angleTo(box, 120, 50, false)).toBeCloseTo(90);
    expect(angleTo(box, 50, 200, false)).toBeCloseTo(180);
    expect(Math.abs(angleTo(box, 0, 40, true) % 15)).toBe(0);
  });
});

describe('alinear, agrupar y ordenar', () => {
  const items = [
    { id: 'a', box: { left: 0, top: 0, width: 10, height: 10 } },
    { id: 'b', box: { left: 50, top: 30, width: 20, height: 10 } },
    { id: 'c', box: { left: 100, top: 5, width: 10, height: 30 } },
  ];

  it('alinea a la izquierda, al centro y abajo', () => {
    expect([...aligned(items, 'left').values()].map((b) => b.left)).toEqual([0, 0, 0]);
    expect(aligned(items, 'center').get('b')!.left).toBe(45);
    expect([...aligned(items, 'bottom').values()].map((b) => b.top + b.height)).toEqual([40, 40, 40]);
  });

  it('distribuye con el mismo espacio entre ellos (de tres en adelante)', () => {
    const out = aligned(items, 'distributeH');
    const a = out.get('a')!;
    const b = out.get('b')!;
    const c = out.get('c')!;
    expect(b.left - (a.left + a.width)).toBeCloseTo(c.left - (b.left + b.width));
    expect(aligned(items.slice(0, 2), 'distributeH').size).toBe(0);
  });

  it('elige el grupo completo y agrupa dejando los miembros juntos', () => {
    const objs = [shape('a'), shape('b', { group: 'g' }), shape('c'), shape('d', { group: 'g' })];
    expect(withGroups(objs, ['b'])).toEqual(['b', 'd']);
    const next = grouped([shape('a'), shape('b'), shape('c'), shape('d')], ['a', 'c'], 'g2')!;
    expect(next.map((o) => o.id)).toEqual(['b', 'a', 'c', 'd']);
    expect(next.filter((o) => o.group === 'g2').map((o) => o.id)).toEqual(['a', 'c']);
    expect(grouped(objs, ['a'], 'x')).toBeNull();
  });

  it('trae al frente, envía al fondo y mueve un lugar', () => {
    const objs = ['a', 'b', 'c', 'd'].map((x) => shape(x));
    expect(reordered(objs, ['b'], 'front')).toEqual(['a', 'c', 'd', 'b']);
    expect(reordered(objs, ['c'], 'back')).toEqual(['c', 'a', 'b', 'd']);
    expect(reordered(objs, ['b'], 'forward')).toEqual(['a', 'c', 'b', 'd']);
    expect(reordered(objs, ['b'], 'backward')).toEqual(['b', 'a', 'c', 'd']);
    expect(reordered(objs, ['d'], 'forward')).toEqual(['a', 'b', 'c', 'd']);
  });

  it('duplica con otro identificador, el siguiente nombre y un grupo nuevo', () => {
    const { rows, cols } = axes();
    const objs = [shape('a', { name: 'Rectángulo 1', group: 'g' }), shape('b', { name: 'Rectángulo 2', group: 'g' })];
    const copies = duplicated(objs, objs, rows, cols);
    expect(copies.map((o) => o.name)).toEqual(['Rectángulo 3', 'Rectángulo 4']);
    expect(new Set(copies.map((o) => o.id)).size).toBe(2);
    expect(copies[0]!.group).not.toBe('g');
    expect(copies[0]!.group).toBe(copies[1]!.group);
    expect(copies[0]!.x).toBe(12);
  });

  it('pone el siguiente número libre en el nombre y completa los objetos guardados', () => {
    expect(nextName([shape('a', { name: 'Imagen 1' }), shape('b', { name: 'Imagen 3' })], 'Imagen')).toBe('Imagen 2');
    expect(objectsOf([{ id: 'x', kind: 'icon', icon: 'star', r: 0, c: 0, w: 10, h: 10 }])[0]).toMatchObject({ rot: 0, hidden: false, group: null });
    expect(objectsOf(null)).toEqual([]);
  });
});

describe('geometría de las formas', () => {
  it('dibuja cada forma de la galería sin valores inválidos', () => {
    for (const s of SHAPES) {
      const { d, extra } = shapePath(s, 120, 80);
      expect(d.length, s).toBeGreaterThan(4);
      expect(`${d} ${extra ?? ''}`, s).not.toMatch(/NaN|Infinity|undefined/);
    }
    expect(shapePath('line', 50, 0.01).d).toBe('M0,0 L50,0.01');
  });
});
