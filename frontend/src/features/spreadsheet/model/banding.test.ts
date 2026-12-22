import { describe, expect, it } from 'vitest';
import { BAND_PRESETS, bandingOps, bandRulesIn, isBandRule } from './banding';
import type { CfRule } from './condformat';

const colors = BAND_PRESETS[1]!;
const rect = { r0: 1, c0: 0, r1: 6, c1: 3 };

describe('alternating colors', () => {
  it('makes conditional formatting rules: rows by parity, then header and footer on top', () => {
    const ops = bandingOps('s-1', { rect, header: true, footer: true, colors }, [])!;
    expect(ops.map((o) => o.type)).toEqual(['cf_add', 'cf_add', 'cf_add', 'cf_add']);
    const rules = ops.map((o) => o as unknown as { ranges: number[][]; rule: CfRule });
    // Datos en las filas 3 a 6 (índices 2 a 5): la primera (fila 3, impar) va con el color 1.
    expect(rules[0]!.ranges).toEqual([[2, 0, 5, 3]]);
    expect(rules[0]!.rule).toMatchObject({ type: 'formula', f1: '=MOD(ROW(),2)=0', style: { bg: colors.c2 } });
    expect(rules[1]!.rule).toMatchObject({ f1: '=MOD(ROW(),2)=1', style: { bg: colors.c1 } });
    expect(rules[2]!).toMatchObject({ ranges: [[1, 0, 1, 3]], rule: { f1: '=TRUE', style: { bg: colors.head, b: true, fc: '#F4F6FA' } } });
    expect(rules[3]!).toMatchObject({ ranges: [[6, 0, 6, 3]], rule: { f1: '=TRUE', style: { bg: colors.foot, b: true } } });
    expect(rules.every((r) => isBandRule(r.rule))).toBe(true);
  });

  it('uses the separator of the workbook, replaces the colors already there and refuses a range with no data rows', () => {
    const old: CfRule[] = [
      { id: 'a', type: 'formula', f1: '=MOD(ROW();2)=0', style: { bg: '#EEEEEE' }, ranges: [[3, 0, 8, 2]] },
      { id: 'b', type: 'formula', f1: '=A1>5', style: { bg: '#FF0000' }, ranges: [[1, 0, 6, 3]] },
      { id: 'c', type: 'formula', f1: '=TRUE', style: { bg: '#333333' }, ranges: [[20, 0, 20, 3]] },
    ];
    expect(bandRulesIn(old, rect).map((r) => r.id)).toEqual(['a']);
    const ops = bandingOps('s-1', { rect, header: false, footer: false, colors }, old, ';')!;
    expect(ops[0]).toEqual({ type: 'cf_delete', sheet: 's-1', ids: ['a'] });
    expect(ops).toHaveLength(3);
    expect((ops[1] as unknown as { rule: CfRule }).rule.f1).toBe('=MOD(ROW();2)=1');
    expect(bandingOps('s-1', { rect: { r0: 4, c0: 0, r1: 5, c1: 1 }, header: true, footer: true, colors }, [])).toBeNull();
  });
});
