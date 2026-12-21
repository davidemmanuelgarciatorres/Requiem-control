import { describe, expect, it } from 'vitest';
import { formatCurrency, interpolate } from './format';

describe('interpolate', () => {
  it('fills placeholders and picks singular/plural', () => {
    const tpl = '{count} {count|producto tiene|productos tienen} existencia negativa.';
    expect(interpolate(tpl, { count: 1 })).toBe('1 producto tiene existencia negativa.');
    expect(interpolate(tpl, { count: 3 })).toBe('3 productos tienen existencia negativa.');
    expect(interpolate(tpl, { count: '1,250' })).toBe('1,250 productos tienen existencia negativa.');
    expect(interpolate('Hola {name}', {})).toBe('Hola {name}');
  });
});

describe('formatCurrency', () => {
  it('never prints a negative zero', () => {
    expect(formatCurrency(-0, 'es')).toBe(formatCurrency(0, 'es'));
    expect(formatCurrency(-0.4, 'es')).toBe(formatCurrency(0, 'es'));
    expect(formatCurrency(-0.01, 'en', 'MXN', true)).toBe(formatCurrency(0, 'en', 'MXN', true));
    expect(formatCurrency(-12, 'es')).toContain('12');
    expect(formatCurrency(-12, 'es')).toMatch(/^-/);
  });
});
