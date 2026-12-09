import { describe, expect, it } from 'vitest';
import { es } from '../../i18n/es';
import { describeRule, parseRanges } from './CondManager';
import { MAX_ROWS } from './model/a1';
import { blankSpec } from './model/condformat';

const s = es.sheets.condFormat;

describe('conditional formatting rules manager', () => {
  it('describes each rule like the «Rule» column of Excel', () => {
    expect(describeRule({ type: 'cell', op: 'gt', f1: '8' }, s)).toBe('Valor de la celda mayor que 8');
    expect(describeRule({ type: 'cell', op: 'between', f1: '1', f2: '=$B$1' }, s)).toBe('Valor de la celda entre 1 y =$B$1');
    expect(describeRule({ type: 'text', op: 'begins', f1: 'Hola' }, s)).toBe('Texto que comienza con «Hola»');
    expect(describeRule({ type: 'date', period: 'last_7_days' }, s)).toBe('Fecha: En los últimos 7 días');
    expect(describeRule({ type: 'top', rank: 5, percent: true, bottom: true }, s)).toBe('5 % inferiores');
    expect(describeRule({ type: 'average', below: true, equal: true, std_dev: 0 }, s)).toBe('Valores iguales o por debajo del promedio');
    expect(describeRule({ type: 'formula', f1: '=MOD(ROW(),2)=0' }, s)).toBe('Fórmula: =MOD(ROW(),2)=0');
    expect(describeRule(blankSpec('scale'), s)).toBe('Escala de 3 colores');
    expect(describeRule(blankSpec('icons'), s)).toBe('Conjunto de iconos');
    expect(describeRule({ type: 'duplicate' }, s)).toBe('Valores duplicados');
  });

  it('reads «Applies to» as Excel writes it (with =, $, commas or semicolons) and rejects anything else', () => {
    expect(parseRanges('A1:A10, C1:C5')).toEqual([{ r0: 0, c0: 0, r1: 9, c1: 0 }, { r0: 0, c0: 2, r1: 4, c1: 2 }]);
    expect(parseRanges('=$B$2:$D$4;F7')).toEqual([{ r0: 1, c0: 1, r1: 3, c1: 3 }, { r0: 6, c0: 5, r1: 6, c1: 5 }]);
    expect(parseRanges('C:C')).toEqual([{ r0: 0, c0: 2, r1: MAX_ROWS - 1, c1: 2 }]);
    expect(parseRanges('')).toBeNull();
    expect(parseRanges('A1:B2, hola')).toBeNull();
  });
});
