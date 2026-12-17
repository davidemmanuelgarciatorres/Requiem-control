import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { CellStyleGallery, sampleText, swatchCss } from './CellStyleGallery';
import { rowHeightFor } from './measure';
import { cellStyle } from './model/cellStyles';

const gallery = (lang: 'es' | 'en', current = 'Normal', onPick = vi.fn()) => {
  render(
    <PreferencesProvider initialLang={lang}>
      <CellStyleGallery current={current} onPick={onPick} onClose={() => undefined} />
    </PreferencesProvider>,
  );
  return onPick;
};

describe('Inicio → Estilos de celda: la galería', () => {
  it('shows the 47 Excel styles in their five groups, with Spanish names', () => {
    const onPick = gallery('es');
    const dialog = screen.getByRole('dialog', { name: 'Estilos de celda' });
    const names = (group: string) => within(within(dialog).getByRole('group', { name: group })).getAllByRole('button').map((b) => b.textContent);
    expect(names('Bueno, malo y neutral')).toEqual(['Normal', 'Incorrecto', 'Bueno', 'Neutral']);
    expect(names('Datos y modelo')).toEqual(['Cálculo', 'Celda de comprobación', 'Texto explicativo', 'Entrada', 'Celda vinculada', 'Notas', 'Salida', 'Texto de advertencia']);
    expect(names('Títulos y encabezados')).toEqual(['Título 1', 'Título 2', 'Título 3', 'Encabezado 4', 'Título', 'Total']);
    const themed = names('Estilos de celda temáticos');
    expect(themed).toHaveLength(24);
    // Como en Excel: una fila por intensidad (20 %, 40 %, 60 % y el color del énfasis), con los seis énfasis.
    expect([0, 6, 12, 18].map((i) => themed[i])).toEqual(['20% - Énfasis1', '40% - Énfasis1', '60% - Énfasis1', 'Énfasis1']);
    expect(themed[5]).toBe('20% - Énfasis6');
    expect(names('Formato de número')).toEqual(['Millares', 'Millares [0]', 'Moneda', 'Moneda [0]', 'Porcentaje']);
    expect(within(dialog).getByRole('button', { name: 'Normal' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Bueno' }));
    expect(onPick).toHaveBeenCalledWith('Good');
  });

  it('marks the style of the active cell and draws each sample with its own look', () => {
    gallery('en', '40% - Accent3');
    const dialog = screen.getByRole('dialog', { name: 'Cell styles' });
    expect(within(dialog).getByRole('button', { name: '40% - Accent3' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(dialog).getByRole('button', { name: 'Normal' })).toHaveAttribute('aria-pressed', 'false');
    const good = within(dialog).getByRole('button', { name: 'Good' }).firstElementChild as HTMLElement;
    expect(good.style.background).toBe('rgb(198, 239, 206)');
    expect(good.style.color).toBe('rgb(0, 97, 0)');
    const heading = within(dialog).getByRole('button', { name: 'Heading 1' }).firstElementChild as HTMLElement;
    expect(heading.style.fontWeight).toBe('700');
    expect(heading.style.borderBottom).toBe('3px solid rgb(68, 114, 196)');
  });

  it('moves between samples with the arrow keys', () => {
    gallery('es');
    const normal = screen.getByRole('button', { name: 'Normal' });
    normal.focus();
    fireEvent.keyDown(normal, { key: 'ArrowRight' });
    expect(screen.getByRole('button', { name: 'Incorrecto' })).toHaveFocus();
    fireEvent.keyDown(document.activeElement!, { key: 'End' });
    expect(screen.getByRole('button', { name: 'Porcentaje' })).toHaveFocus();
  });

  it('lightens a dark font with no fill on the dark sheet, and keeps it on paper', () => {
    const title = cellStyle('Title')!;
    expect(swatchCss(title, 'paper').color).toBe('#44546A');
    const screenColor = swatchCss(title, 'screen').color as string;
    expect(screenColor).not.toBe('#44546A');
    expect(screenColor).toMatch(/^#[0-9A-F]{6}$/);
    // Con relleno, el color es el del estilo.
    expect(swatchCss(cellStyle('Bad')!, 'screen').color).toBe('#9C0006');
  });

  it('draws a sample number with the number format styles', () => {
    expect(sampleText(cellStyle('Good')!)).toBe('Abc');
    expect(sampleText(cellStyle('Percent')!)).toBe('25%');
    expect(JSON.stringify(sampleText(cellStyle('Comma')!))).toBe('"1,234.50"');
    expect(sampleText(cellStyle('Currency [0]')!)).toMatch(/^\$\s*1,235$/);
    expect(sampleText(cellStyle('Comma')!, { locale: 'es-ES', decimal: ',' })).toBe('1.234,50');
  });
});

describe('filas más altas para una letra más grande', () => {
  it('grows the default row only for fonts that do not fit', () => {
    expect(rowHeightFor(10, 24)).toBeNull();
    expect(rowHeightFor(11, 24)).toBeNull();
    expect(rowHeightFor(18, 24)).toBe(39); // «Título»
    expect(rowHeightFor(15, 24)).toBe(33); // «Título 1»
    expect(rowHeightFor(13, 24)).toBe(30); // «Título 2»
  });
});
