import { describe, expect, it } from 'vitest';
import { autoTextColor } from './color';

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
