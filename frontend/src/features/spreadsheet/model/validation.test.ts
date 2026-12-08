import { describe, expect, it } from 'vitest';
import {
  BLANK_RULE, cleanSpec, covers, fieldsFor, firstCellIn, hasList, inputTip, isBlank, listSeparator, ruleAt, rulesIn, specOf, type ValidationRule,
} from './validation';

const rule = (ranges: ValidationRule['ranges'], extra: Partial<ValidationRule> = {}): ValidationRule => ({ ...BLANK_RULE, kind: 'whole', f1: '1', ranges, ...extra });

describe('data validation model', () => {
  it('finds the rule of a cell and the rules that touch a range', () => {
    const a = rule([[0, 0, 9, 0], [0, 2, 0, 4]]);
    const b = rule([[20, 0, 20, 0]], { kind: 'list', f1: 'Sí,No' });
    expect(ruleAt([a, b], 5, 0)).toBe(a);
    expect(ruleAt([a, b], 0, 3)).toBe(a);
    expect(ruleAt([a, b], 20, 0)).toBe(b);
    expect(ruleAt([a, b], 10, 0)).toBeUndefined();
    expect(rulesIn([a, b], { r0: 8, c0: 0, r1: 25, c1: 0 })).toEqual([a, b]);
    expect(rulesIn([a, b], { r0: 1, c0: 1, r1: 5, c1: 1 })).toEqual([]);
  });

  it('knows whether a rule covers the whole selection (even split in several ranges) and where it starts', () => {
    const split = rule([[0, 0, 4, 1], [5, 0, 9, 0], [5, 1, 9, 1]]);
    expect(covers(split, { r0: 0, c0: 0, r1: 9, c1: 1 })).toBe(true);
    expect(covers(split, { r0: 3, c0: 1, r1: 6, c1: 1 })).toBe(true);
    expect(covers(split, { r0: 0, c0: 0, r1: 10, c1: 1 })).toBe(false);
    expect(covers(split, { r0: 0, c0: 0, r1: 0, c1: 2 })).toBe(false);
    expect(firstCellIn(split, { r0: 3, c0: 1, r1: 20, c1: 5 })).toEqual({ r: 3, c: 1 });
    expect(firstCellIn(split, { r0: 30, c0: 0, r1: 40, c1: 5 })).toBeNull();
  });

  it('asks only for the values the chosen type needs and cleans the texts like «OK»', () => {
    expect(fieldsFor('any', 'between')).toEqual([]);
    expect(fieldsFor('whole', 'between')).toEqual(['f1', 'f2']);
    expect(fieldsFor('date', 'not_between')).toEqual(['f1', 'f2']);
    expect(fieldsFor('time', 'ge')).toEqual(['f1']);
    expect(fieldsFor('list', 'between')).toEqual(['f1']);
    expect(fieldsFor('custom', 'lt')).toEqual(['f1']);
    const spec = cleanSpec({ ...BLANK_RULE, kind: 'decimal', op: 'gt', f1: ' 2.5 ', f2: '9', input_title: '  ', error_message: ' ¡No! ' });
    expect(spec).toMatchObject({ f1: '2.5', f2: null, input_title: null, error_message: '¡No!' });
  });

  it('«any value» without messages means no validation; input messages and dropdown arrows follow the rule', () => {
    expect(isBlank(BLANK_RULE)).toBe(true);
    expect(isBlank({ ...BLANK_RULE, input_message: 'Escribe tu nombre' })).toBe(false);
    expect(isBlank({ ...BLANK_RULE, kind: 'list', f1: 'a,b' })).toBe(false);
    expect(inputTip({ ...BLANK_RULE, input_title: 'Cantidad', input_message: ' De 1 a 10 ' })).toEqual({ title: 'Cantidad', text: 'De 1 a 10' });
    expect(inputTip({ ...BLANK_RULE, show_input: false, input_title: 'Cantidad' })).toBeNull();
    expect(inputTip(BLANK_RULE)).toBeNull();
    expect(hasList({ ...BLANK_RULE, kind: 'list' })).toBe(true);
    expect(hasList({ ...BLANK_RULE, kind: 'list', dropdown: false })).toBe(false);
    expect(hasList({ ...BLANK_RULE, kind: 'whole' })).toBe(false);
    expect(specOf(rule([[0, 0, 0, 0]]))).not.toHaveProperty('ranges');
    expect(listSeparator('.')).toBe(',');
    expect(listSeparator(',')).toBe(';');
  });
});
