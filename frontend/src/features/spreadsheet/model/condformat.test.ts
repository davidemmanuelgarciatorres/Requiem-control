import { describe, expect, it } from 'vitest';
import {
  AVERAGE_OPTIONS, averageOption, averagePatch, blankSpec, cleanSpec, COLOR_SCALES, defaultThresholds, iconCount, ICON_SETS, markedStyle, missingField,
  rangesText, rulesIn, scaleSpec, specOf, withScaleSize, type CfRule, type CfSpec,
} from './condformat';
import { rectLabel } from './a1';

const rule = (ranges: CfRule['ranges'], extra: Partial<CfRule> = {}): CfRule => ({ type: 'cell', op: 'gt', f1: '5', style: { bg: '#FFC7CE' }, ...extra, id: 'r', ranges });

describe('conditional formatting model', () => {
  it('builds the gallery scales from the lowest color to the highest, with the 50th percentile in the middle', () => {
    // «Verde - Amarillo - Rojo»: verde para el valor más alto, rojo para el más bajo.
    expect(scaleSpec(COLOR_SCALES[0].colors)).toEqual({
      type: 'scale',
      scale: [{ kind: 'min', color: '#F8696B' }, { kind: 'percentile', value: '50', color: '#FFEB84' }, { kind: 'max', color: '#63BE7B' }],
    });
    expect(scaleSpec(['#63BE7B', '#FCFCFF'])).toEqual({ type: 'scale', scale: [{ kind: 'min', color: '#FCFCFF' }, { kind: 'max', color: '#63BE7B' }] });
  });

  it('switches between 2 and 3 color scales keeping the ends', () => {
    const three = scaleSpec(COLOR_SCALES[0].colors).scale!;
    const two = withScaleSize(three, 2);
    expect(two).toEqual([three[0], three[2]]);
    expect(withScaleSize(two, 3)).toEqual([three[0], { kind: 'percentile', value: '50', color: '#FFEB84' }, three[2]]);
    // Un punto medio ya elegido se conserva.
    const custom = [three[0]!, { kind: 'num' as const, value: '0', color: '#FFFFFF' }, three[2]!];
    expect(withScaleSize(custom, 3)).toEqual(custom);
  });

  it('splits icon sets in equal percentages, from the lowest threshold up', () => {
    expect(defaultThresholds('3Arrows')).toEqual([{ kind: 'percent', value: '33', gte: true }, { kind: 'percent', value: '67', gte: true }]);
    expect(defaultThresholds('4Rating').map((x) => x.value)).toEqual(['25', '50', '75']);
    expect(defaultThresholds('5Quarters').map((x) => x.value)).toEqual(['20', '40', '60', '80']);
    expect(ICON_SETS).toHaveLength(20);
    for (const set of ICON_SETS) expect(defaultThresholds(set)).toHaveLength(iconCount(set) - 1);
  });

  it('starts every rule type empty, like «New formatting rule»', () => {
    expect(blankSpec('cell')).toEqual({ type: 'cell', op: 'between', f1: '', f2: '', style: null });
    expect(blankSpec('top')).toEqual({ type: 'top', rank: 10, percent: false, bottom: false, style: null });
    expect(blankSpec('blanks')).toEqual({ type: 'blanks', style: null });
    expect(blankSpec('bar').bar).toMatchObject({ color: '#638EC6', gradient: true, low: { kind: 'auto' }, high: { kind: 'auto' } });
    expect(blankSpec('icons').icons).toMatchObject({ set: '3TrafficLights1', reverse: false, show_value: true });
  });

  it('maps every «above or below average» option both ways', () => {
    for (const [id] of AVERAGE_OPTIONS) expect(averageOption({ type: 'average', ...averagePatch(id) })).toBe(id);
    expect(averagePatch('eqBelow')).toEqual({ below: true, equal: true, std_dev: 0 });
    expect(averagePatch('std2Above')).toEqual({ below: false, equal: false, std_dev: 2 });
    expect(averageOption({ type: 'average' })).toBe('above');
  });

  it('points at the first missing value before sending', () => {
    expect(missingField({ type: 'cell', op: 'gt', f1: ' ' })).toBe('f1');
    expect(missingField({ type: 'cell', op: 'between', f1: '1', f2: '' })).toBe('f2');
    expect(missingField({ type: 'cell', op: 'gt', f1: '1', f2: '' })).toBeNull();
    expect(missingField({ type: 'text', op: 'contains', f1: '' })).toBe('f1');
    expect(missingField({ type: 'formula', f1: '=A1>0' })).toBeNull();
    expect(missingField({ type: 'top', rank: 0 })).toBe('rank');
    expect(missingField({ type: 'blanks' })).toBeNull();
    const scale = scaleSpec(COLOR_SCALES[0].colors);
    expect(missingField(scale)).toBeNull();
    expect(missingField({ ...scale, scale: [{ kind: 'num', value: '', color: '#000000' }, ...scale.scale!.slice(1)] })).toBe('scale');
    const bar = blankSpec('bar');
    expect(missingField({ ...bar, bar: { ...bar.bar!, high: { kind: 'percent', value: '' } } })).toBe('bar');
    const icons = blankSpec('icons');
    expect(missingField({ ...icons, icons: { ...icons.icons!, points: [{ kind: 'num', value: '', gte: true }, icons.icons!.points[1]!] } })).toBe('icons');
  });

  it('sends only what the rule type uses', () => {
    const typed: CfSpec = {
      type: 'cell', op: 'gt', f1: ' 10 ', f2: 'old', period: 'today', rank: 3, style: { bg: '#FFC7CE' }, stop: true,
      scale: scaleSpec(COLOR_SCALES[0].colors).scale ?? null,
    };
    expect(cleanSpec(typed)).toEqual({ type: 'cell', op: 'gt', f1: '10', style: { bg: '#FFC7CE' }, stop: true });
    expect(cleanSpec({ ...typed, op: 'between', f2: ' 20 ' })).toMatchObject({ f1: '10', f2: '20' });
    // Sin formato elegido se manda null; el texto se guarda tal cual (los espacios cuentan al buscar).
    expect(cleanSpec({ type: 'text', op: 'begins', f1: ' a', style: {} })).toEqual({ type: 'text', op: 'begins', f1: ' a', style: null, stop: false });
    // Con desviación estándar no hay «iguales o…».
    expect(cleanSpec({ type: 'average', below: true, equal: true, std_dev: 1 })).toMatchObject({ below: true, equal: false, std_dev: 1 });
    const bar = blankSpec('bar');
    expect(cleanSpec({ ...bar, style: { bg: '#000000' }, stop: true })).toEqual(bar);
  });

  it('finds the rules that touch a range and keeps only the dialog fields of a rule', () => {
    const a = rule([[0, 0, 9, 0]]);
    const b = rule([[20, 2, 30, 4], [0, 6, 0, 6]], { id: 'b' });
    expect(rulesIn([a, b], { r0: 5, c0: 0, r1: 5, c1: 0 })).toEqual([a]);
    expect(rulesIn([a, b], { r0: 0, c0: 5, r1: 0, c1: 7 })).toEqual([b]);
    expect(rulesIn([a, b], { r0: 10, c0: 0, r1: 19, c1: 1 })).toEqual([]);
    expect(specOf(b)).toEqual({ type: 'cell', op: 'gt', f1: '5', style: { bg: '#FFC7CE' } });
    expect(rangesText(b.ranges, (r) => rectLabel(r, 1000, 26))).toBe('C21:E31, G1');
  });

  it('adds the format of the rule over the cell format (false removes it)', () => {
    expect(markedStyle(null, undefined)).toBeNull();
    expect(markedStyle({ b: true, bg: '#FFFFFF', nf: '0.00' }, { bg: '#FFC7CE', b: false })).toEqual({ b: false, bg: '#FFC7CE', nf: '0.00' });
  });
});
