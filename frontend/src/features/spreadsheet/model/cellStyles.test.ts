import { describe, expect, it } from 'vitest';
import { mergeStyle } from './style';
import { accentParts, CELL_STYLE_GROUPS, CELL_STYLES, cellStyle, cellStylePatch, cellStylesIn } from './cellStyles';

describe('estilos de celda (catálogo)', () => {
  it('has the 47 Excel styles in gallery order', () => {
    expect(CELL_STYLES).toHaveLength(47);
    expect(new Set(CELL_STYLES.map((s) => s.name)).size).toBe(47);
    expect(CELL_STYLE_GROUPS.map((g) => cellStylesIn(g).length)).toEqual([4, 8, 6, 24, 5]);
    expect(cellStyle('Good')?.look).toEqual({ fc: '#006100', bg: '#C6EFCE' });
    expect(cellStyle('Nope')).toBeUndefined();
  });

  it('changes only the parts a style includes (like the server)', () => {
    expect(cellStylePatch('Good')).toEqual({ b: null, i: null, u: null, s: null, ff: null, fs: null, fc: '#006100', ts: null, bg: '#C6EFCE', cn: 'Good' });
    expect(cellStylePatch('Percent')).toEqual({ nf: '0%', cn: 'Percent' });
    const before = { nf: '0.00', ha: 'center' as const, b: true, bg: '#FFFF00', bb: { s: 'thin' as const, c: '#000000' } };
    expect(mergeStyle(before, cellStylePatch('Good')!)).toEqual({ nf: '0.00', ha: 'center', bb: { s: 'thin', c: '#000000' }, fc: '#006100', bg: '#C6EFCE', cn: 'Good' });
    // «Normal» vuelve todo a lo predeterminado y olvida el estilo.
    expect(mergeStyle(before, cellStylePatch('Normal')!)).toBeNull();
    expect(cellStylePatch('Nope')).toBeNull();
  });

  it('reads the themed names', () => {
    expect(accentParts('20% - Accent3')).toEqual(['20%', 3]);
    expect(accentParts('Accent6')).toEqual([null, 6]);
    expect(accentParts('Good')).toBeNull();
  });
});
