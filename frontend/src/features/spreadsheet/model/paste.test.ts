import { describe, expect, it } from 'vitest';
import { pasteTarget } from '../useClipboard';
import { captureRange, externalPaste, optimisticCells, optimisticStyle } from './paste';
import { mergeStyle } from './style';
import type { Cell } from './types';

const cells = new Map<string, Cell>([
  ['0:0', { r: 0, c: 0, i: 'Producto', v: { t: 's', v: 'Producto' }, s: { b: true } }],
  ['0:1', { r: 0, c: 1, i: '1200.5', v: { t: 'n', v: 1200.5 }, s: { nf: '$#,##0.00' } }],
  ['1:0', { r: 1, c: 0, i: '=A1', v: null, s: null }],
]);
const get = (r: number, c: number) => cells.get(`${r}:${c}`);

describe('copy and paste helpers', () => {
  it('captures what is shown (with number formats) and notices formulas', () => {
    const out = captureRange(get, { r0: 0, c0: 0, r1: 1, c1: 1 }, { locale: 'es-MX', decimal: '.' });
    expect(out.rows.map((r) => r.map((c) => c.text))).toEqual([['Producto', '$1,200.50'], ['=A1', '']]);
    expect(out.rows[0]![0]!.style).toEqual({ b: true });
    expect(out.formulas).toBe(true);
  });

  it('pastes text and tables from other apps, keeping other destination formats', () => {
    const rows = [[{ text: 'a', style: { b: true } }, { text: 'b', style: null }], [{ text: 'c', style: null }]];
    const all = externalPaste(rows, { r: 5, c: 2 }, 'all', true);
    expect(all.rect).toEqual({ r0: 5, c0: 2, r1: 6, c1: 3 });
    expect(all.cells[0]).toEqual({ r: 5, c: 2, input: 'a', style: { b: true, i: null, fc: null, bg: null } });
    expect(all.cells[3]).toEqual({ r: 6, c: 3, input: '', style: { b: null, i: null, fc: null, bg: null } });
    expect(externalPaste(rows, { r: 0, c: 0 }, 'values', true).cells.every((c) => !('style' in c))).toBe(true);
    expect(externalPaste(rows, { r: 0, c: 0 }, 'formats', true).cells.every((c) => !('input' in c))).toBe(true);
    const tr = externalPaste(rows, { r: 0, c: 0 }, 'transposed', false);
    expect(tr.rect).toEqual({ r0: 0, c0: 0, r1: 1, c1: 1 });
    expect(tr.cells.map((c) => c.input)).toEqual(['a', 'c', 'b', '']);
  });

  it('shows changes immediately until the server confirms them', () => {
    expect(optimisticCells([{ r: 0, c: 0, input: 'Nuevo' }, { r: 0, c: 1, style: { b: true } }], get)).toEqual([
      { r: 0, c: 0, i: 'Nuevo', v: null, s: { b: true } },
      { r: 0, c: 1, i: '1200.5', v: { t: 'n', v: 1200.5 }, s: { nf: '$#,##0.00', b: true } },
    ]);
    expect(optimisticStyle({ r0: 0, c0: 0, r1: 0, c1: 0 }, { b: null, i: true }, get)).toEqual([{ r: 0, c: 0, i: 'Producto', v: { t: 's', v: 'Producto' }, s: { i: true } }]);
    expect(optimisticStyle({ r0: 0, c0: 0, r1: 999, c1: 99 }, { b: true }, get)).toBeUndefined(); // muy grande: solo el servidor
  });

  it('merges styles like the server (null or false removes)', () => {
    expect(mergeStyle({ b: true, fc: '#FFFFFF' }, { b: false, fc: null, i: true })).toEqual({ i: true });
    expect(mergeStyle(null, { b: null })).toBeNull();
    // Girado y vertical son una sola propiedad (gana lo que se pidió); 0 grados es «sin girar».
    expect(mergeStyle({ vt: true, b: true }, { rot: 45 })).toEqual({ rot: 45, b: true });
    expect(mergeStyle({ rot: 45 }, { vt: true })).toEqual({ vt: true });
    expect(mergeStyle({ rot: 45, ts: 'sub' }, { rot: 0 })).toEqual({ ts: 'sub' });
  });

  it('places internal pastes like Excel (repeat only exact multiples)', () => {
    const src = { r0: 0, c0: 0, r1: 1, c1: 0 }; // 2 filas × 1 columna
    expect(pasteTarget(src, { r0: 10, c0: 3, r1: 10, c1: 3 }, false, false)).toEqual({ r0: 10, c0: 3, r1: 11, c1: 3 });
    expect(pasteTarget(src, { r0: 10, c0: 3, r1: 15, c1: 4 }, false, false)).toEqual({ r0: 10, c0: 3, r1: 15, c1: 4 });
    expect(pasteTarget(src, { r0: 10, c0: 3, r1: 14, c1: 3 }, false, false)).toEqual({ r0: 10, c0: 3, r1: 11, c1: 3 });
    expect(pasteTarget(src, { r0: 0, c0: 0, r1: 0, c1: 0 }, true, false)).toEqual({ r0: 0, c0: 0, r1: 0, c1: 1 });
    expect(pasteTarget(src, { r0: 10, c0: 3, r1: 15, c1: 4 }, false, true)).toEqual({ r0: 10, c0: 3, r1: 11, c1: 3 });
  });
});
