import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { cellText } from './CellText';
import { fontPx, LINE_HEIGHT, neededHeight, neededWidth, shrinkScale, textBox, textWidth, turnedAlign } from './measure';
import { OrientationDialog, orientationOf, orientationPatch } from './OrientationDialog';

describe('texto girado, vertical y reducido', () => {
  it('the box of rotated text is what it covers once turned; vertical text stacks the letters', () => {
    const w = textWidth('Ventas', null);
    const h = fontPx(null) * LINE_HEIGHT;
    expect(textBox('Ventas', null)).toEqual({ w, h });
    const turned = textBox('Ventas', { rot: 90 });
    expect(turned.w).toBeCloseTo(h);
    expect(turned.h).toBeCloseTo(w);
    const diagonal = textBox('Ventas', { rot: -45 });
    expect(diagonal.w).toBeCloseTo((w + h) * Math.SQRT1_2);
    expect(diagonal.h).toBeCloseTo((w + h) * Math.SQRT1_2);
    expect(textBox('Total', { vt: true })).toEqual({ w: h, h: 5 * fontPx(null) });
    // El ajuste automático usa esa caja: una columna angosta y una fila alta para «Girar texto hacia arriba».
    expect(neededWidth('Ventas', { rot: 90 })).toBeCloseTo(h + 14);
    expect(neededHeight('Ventas', { rot: 90 }, 100)).toBeCloseTo(w + 8);
    expect(neededHeight('Ventas', null, 100)).toBe(Math.ceil(fontPx(null) * 1.35) + 8);
  });

  it('General alignment of turned text follows the angle, like Excel', () => {
    expect([45, 1, 89, 90, -1, -45, -89, -90].map((rot) => turnedAlign({ rot }))).toEqual(
      ['left', 'left', 'left', 'right', 'right', 'right', 'right', 'left'],
    );
    expect(turnedAlign({ vt: true })).toBe('right');
    expect(turnedAlign({})).toBeUndefined();
  });

  it('shrink to fit scales the font only when the text does not fit (and never with wrap)', () => {
    const w = textWidth('Un texto largo', null);
    expect(shrinkScale('Un texto largo', { sh: true }, { w: w / 2, h: 20 }, 1)).toBeCloseTo(0.5);
    expect(shrinkScale('Un texto largo', { sh: true }, { w: w / 4, h: 20 }, 2)).toBeCloseTo(0.125);
    expect(shrinkScale('Un texto largo', { sh: true }, { w: w * 2, h: 20 }, 1)).toBe(1);
    expect(shrinkScale('Un texto largo', { sh: true, wr: true }, { w: w / 2, h: 20 }, 1)).toBe(1);
    expect(shrinkScale('Un texto largo', null, { w: w / 2, h: 20 }, 1)).toBe(1);
    const stacked = textBox('Total', { vt: true });
    expect(shrinkScale('Total', { sh: true, vt: true }, { w: 100, h: stacked.h / 2 }, 1)).toBeCloseTo(0.5);
  });

  it('draws superscript, subscript, rotated and stacked text', () => {
    const { container } = render(
      <div>
        {cellText('m2', { ts: 'super' }, { className: 'rc-cell__text', zoom: 1, room: { w: 90, h: 20 } })}
        {cellText('H2O', { ts: 'sub' }, { className: 'rc-cell__text', zoom: 1, room: { w: 90, h: 20 } })}
        {cellText('Ventas', { rot: 45 }, { className: 'rc-cell__text', zoom: 1, room: { w: 90, h: 20 } })}
        {cellText('Total', { vt: true }, { className: 'rc-cell__text', zoom: 1, room: { w: 90, h: 20 } })}
      </div>,
    );
    expect(container.querySelector('sup')?.textContent).toBe('m2');
    expect(container.querySelector('sub')?.textContent).toBe('H2O');
    const turned = container.querySelector<HTMLElement>('.rc-cell__text--turned .rc-turned')!;
    expect(turned.textContent).toBe('Ventas');
    expect(turned.style.transform).toBe('translate(-50%, -50%) rotate(-45deg)');
    expect(container.querySelector('.rc-cell__text--stacked')?.textContent).toBe('Total');
  });
});

describe('Orientación del texto', () => {
  it('reads and writes the orientation as one property', () => {
    expect(orientationOf(null)).toEqual({ choice: 'none', degrees: 0 });
    expect(orientationOf({ rot: -45 })).toEqual({ choice: 'down45', degrees: -45 });
    expect(orientationOf({ rot: 30 })).toEqual({ choice: 'custom', degrees: 30 });
    expect(orientationOf({ vt: true })).toEqual({ choice: 'vertical', degrees: 0 });
    expect(orientationPatch('vertical', 0)).toEqual({ vt: true, rot: null });
    expect(orientationPatch('up', 0)).toEqual({ rot: 90, vt: null });
    expect(orientationPatch('custom', -15)).toEqual({ rot: -15, vt: null });
    expect(orientationPatch('none', 0)).toEqual({ rot: null, vt: null });
    expect(orientationPatch('custom', 0)).toEqual({ rot: null, vt: null });
  });

  it('only accepts whole degrees from -90 to 90 and applies the choice', () => {
    const onApply = vi.fn();
    const onClose = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <OrientationDialog current={{ rot: 30 }} onApply={onApply} onClose={onClose} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Orientación del texto' });
    expect(within(dialog).getByLabelText('Otro ángulo')).toBeChecked();
    const degrees = within(dialog).getByLabelText('Grados (−90 a 90)');
    expect(degrees).toHaveValue(30);
    fireEvent.change(degrees, { target: { value: '91' } });
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Escribe un número entero entre −90 y 90.');
    expect(within(dialog).getByRole('button', { name: 'Aceptar' })).toBeDisabled();
    fireEvent.change(degrees, { target: { value: '12.5' } });
    expect(within(dialog).getByRole('button', { name: 'Aceptar' })).toBeDisabled();
    fireEvent.click(within(dialog).getByLabelText('Girar texto hacia abajo (−90°)'));
    expect(degrees).toHaveValue(-90); // los grados muestran el ángulo de la opción
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(onApply).toHaveBeenCalledWith({ rot: -90, vt: null });
    expect(onClose).toHaveBeenCalled();
  });

  it('works in English too', () => {
    const onApply = vi.fn();
    render(
      <PreferencesProvider initialLang="en">
        <OrientationDialog current={null} onApply={onApply} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Text orientation' });
    expect(within(dialog).getByLabelText('Horizontal (no rotation)')).toBeChecked();
    fireEvent.click(within(dialog).getByLabelText('Vertical text'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'OK' }));
    expect(onApply).toHaveBeenCalledWith({ vt: true, rot: null });
  });
});
