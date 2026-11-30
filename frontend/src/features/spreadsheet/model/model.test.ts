import { describe, expect, it } from 'vitest';
import { a1, colIndex, colLetters, parseA1, parseRange, rectLabel } from './a1';
import { parseHTML, parseTSV, toHTML, toTSV, transpose } from './clipboard';
import { changeDecimals, formatValue, general, NUMBER_FORMATS } from './numfmt';

const MX = { locale: 'es-MX', decimal: '.' } as const;
const ES = { locale: 'es-ES', decimal: ',' } as const;
const n = (v: number) => ({ t: 'n' as const, v });

describe('direcciones A1', () => {
  it('convierte columnas en ambos sentidos hasta XFD', () => {
    for (const [i, s] of [[0, 'A'], [25, 'Z'], [26, 'AA'], [701, 'ZZ'], [702, 'AAA'], [16383, 'XFD']] as const) {
      expect(colLetters(i)).toBe(s);
      expect(colIndex(s)).toBe(i);
    }
    expect(a1(11, 1)).toBe('B12');
  });

  it('lee direcciones, rangos, columnas y filas completas', () => {
    expect(parseA1('$C$3')).toEqual({ r: 2, c: 2 });
    expect(parseA1('A0')).toBeNull();
    expect(parseA1('XFE1')).toBeNull();
    expect(parseRange('C5:A1', 1000, 26)).toEqual({ r0: 0, c0: 0, r1: 4, c1: 2 });
    expect(parseRange('B:D', 1000, 26)).toEqual({ r0: 0, c0: 1, r1: 999, c1: 3 });
    expect(parseRange('2:5', 1000, 26)).toEqual({ r0: 1, c0: 0, r1: 4, c1: 25 });
    expect(rectLabel({ r0: 0, c0: 1, r1: 999, c1: 1 }, 1000, 26)).toBe('B:B');
    expect(rectLabel({ r0: 3, c0: 0, r1: 3, c1: 25 }, 1000, 26)).toBe('4:4');
    expect(rectLabel({ r0: 0, c0: 0, r1: 2, c1: 1 }, 1000, 26)).toBe('A1:B3');
  });
});

describe('formatos numéricos (códigos de Excel)', () => {
  it('General muestra hasta 11 cifras significativas', () => {
    expect(general(0.1 + 0.2, '.')).toBe('0.3');
    expect(general(1234567.891, '.')).toBe('1234567.891');
    expect(general(1e12, '.')).toBe('1E+12');
    expect(general(0.0000001, '.')).toBe('0.0000001');
    expect(general(-2.5, ',')).toBe('-2,5');
  });

  it('números, moneda, porcentaje y científico', () => {
    expect(formatValue(n(1234.5), '#,##0.00', MX)).toBe('1,234.50');
    expect(formatValue(n(1234.5), '#,##0.00', ES)).toBe('1.234,50');
    expect(formatValue(n(-5), '$#,##0.00', MX)).toBe('-$5.00');
    expect(formatValue(n(0.15), '0%', MX)).toBe('15%');
    expect(formatValue(n(0.1234), '0.00%', MX)).toBe('12.34%');
    expect(formatValue(n(12345), '0.00E+00', MX)).toBe('1.23E+04');
    expect(formatValue(n(1500000), '#,##0,', MX)).toBe('1,500');
    expect(formatValue(n(3.5), '0.##', MX)).toBe('3.5');
    expect(formatValue(n(-42), '#,##0;(#,##0)', MX)).toBe('(42)');
    expect(formatValue(n(0), NUMBER_FORMATS.accounting, MX).trim()).toBe('$ -');
  });

  it('fechas y horas desde números de serie', () => {
    expect(formatValue(n(46355), 'dd/mm/yyyy', MX)).toBe('29/11/2026');
    expect(formatValue(n(46355), 'yyyy-mm-dd', MX)).toBe('2026-11-29');
    expect(formatValue(n(0.3958333333), 'hh:mm', MX)).toBe('09:30');
    expect(formatValue(n(46355.75), 'dd/mm/yyyy hh:mm', MX)).toBe('29/11/2026 18:00');
    expect(formatValue(n(0.75), 'h:mm AM/PM', MX)).toBe('6:00 PM');
    expect(formatValue(n(46355), NUMBER_FORMATS.dateLong, MX)).toBe('domingo, 29 de noviembre de 2026');
    expect(formatValue(n(46355), 'mmm yyyy', { locale: 'en-US', decimal: '.' })).toBe('Nov 2026');
  });

  it('texto, lógicos y errores', () => {
    expect(formatValue({ t: 's', v: 'hola' }, '#,##0', MX)).toBe('hola');
    expect(formatValue({ t: 's', v: 'Ana' }, '"Cliente: "@', MX)).toBe('Cliente: Ana');
    expect(formatValue({ t: 'b', v: true }, undefined, MX)).toBe('VERDADERO');
    expect(formatValue({ t: 'b', v: false }, undefined, { locale: 'en-US', decimal: '.' })).toBe('FALSE');
    expect(formatValue({ t: 'e', v: '#DIV/0!' }, '0.00', MX)).toBe('#DIV/0!');
    expect(formatValue(null, '0.00', MX)).toBe('');
  });

  it('aumenta y disminuye decimales', () => {
    expect(changeDecimals(undefined, 1)).toBe('0.0');
    expect(changeDecimals('0.00', 1)).toBe('0.000');
    expect(changeDecimals('$#,##0.00', -1)).toBe('$#,##0.0');
    expect(changeDecimals('0.0%', -1)).toBe('0%');
  });
});

describe('portapapeles', () => {
  it('TSV como Excel, con tabuladores, saltos y comillas dentro de una celda', () => {
    const rows = [['Producto', 'Nota'], ['Martillo', 'dice "hola"\ny adiós'], ['Clavo\tlargo', '']];
    expect(parseTSV(toTSV(rows))).toEqual(rows);
    expect(parseTSV('a\tb\r\nc\td\r\n')).toEqual([['a', 'b'], ['c', 'd']]);
  });

  it('lee tablas HTML pegadas desde Excel o Google Sheets', () => {
    const html = '<table><tr><td style="font-weight:700;color:rgb(255, 0, 0)">Total</td><td colspan="2">5</td></tr>'
      + '<tr><td style="background-color:#B8F0CC"><i>x</i></td><td>a<br>b</td><td>&nbsp;</td></tr></table>';
    const got = parseHTML(html);
    expect(got).toEqual([
      [{ text: 'Total', style: { b: true, fc: '#FF0000' } }, { text: '5', style: null }, { text: '', style: null }],
      [{ text: 'x', style: { i: true, bg: '#B8F0CC' } }, { text: 'a\nb', style: null }, { text: ' ', style: null }],
    ]);
    expect(parseHTML('<p>sin tabla</p>')).toBeNull();
    expect(toHTML([[{ text: '<b>', style: { b: true } }]])).toContain('&lt;b&gt;');
  });

  it('transpone filas y columnas', () => {
    expect(transpose([[1, 2, 3], [4, 5]], 0)).toEqual([[1, 4], [2, 5], [3, 0]]);
  });
});
