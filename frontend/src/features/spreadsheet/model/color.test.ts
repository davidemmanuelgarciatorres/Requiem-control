import { describe, expect, it } from 'vitest';
import { autoTextColor, contrast, readableOn, SCREEN_PAGE } from './color';

describe('automatic text color on a fill', () => {
  it('is dark on light fills and light on dark fills', () => {
    expect(autoTextColor('#FDE2E1')).toBe('#14171C'); // rosa claro
    expect(autoTextColor('#ffff00')).toBe('#14171C'); // amarillo
    expect(autoTextColor('#FFFFFF')).toBe('#14171C');
    expect(autoTextColor('#1F3864')).toBe('#F4F6FA'); // azul marino
    expect(autoTextColor('#000000')).toBe('#F4F6FA');
    expect(autoTextColor('#C00000')).toBe('#F4F6FA'); // rojo oscuro
  });

  it('ignores colors it cannot read', () => {
    expect(autoTextColor('red')).toBeUndefined();
    expect(autoTextColor('#FFF')).toBeUndefined();
  });
});

describe('readable font color on the sheet', () => {
  it('keeps colors that already read well', () => {
    expect(readableOn('#FF0000', SCREEN_PAGE)).toBe('#FF0000');
    expect(readableOn('#FA7D00', SCREEN_PAGE)).toBe('#FA7D00');
    expect(readableOn('#44546A', '#FFFFFF')).toBe('#44546A');
  });

  it('lightens a dark color on the dark sheet, keeping its hue', () => {
    const out = readableOn('#44546A', SCREEN_PAGE); // el gris azulado de «Título»
    expect(contrast(out, SCREEN_PAGE)).toBeGreaterThanOrEqual(4.5);
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(out.slice(i, i + 2), 16));
    expect(b).toBeGreaterThan(g!);
    expect(g).toBeGreaterThan(r!);
    expect(contrast(readableOn('#000000', SCREEN_PAGE), SCREEN_PAGE)).toBeGreaterThanOrEqual(4.5);
  });

  it('darkens a light color on white paper and ignores colors it cannot read', () => {
    expect(contrast(readableOn('#FFFF66', '#FFFFFF'), '#FFFFFF')).toBeGreaterThanOrEqual(4.5);
    expect(readableOn('red', SCREEN_PAGE)).toBe('red');
  });
});
