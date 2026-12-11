import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { useLayoutEffect, useState } from 'react';
import { describe, expect, it } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import type { SortRegion } from './model/sort';
import { SortDialog } from './SortDialog';

/** El diálogo «Ordenar» mueve el foco al nivel que se agrega aunque la página se vuelva a dibujar en ese momento. */

const REGION: SortRegion = {
  revision: 0, range: [0, 0, 4, 3], header: true, empty: false,
  labels: ['Producto', 'Categoría', 'Precio', 'Doble'], kinds: ['text', 'text', 'number', 'number'], colors: {},
};

/** La página (padre del diálogo) se vuelve a dibujar y, mientras termina ese dibujo, llega el clic en «Agregar nivel»:
 * los efectos de ese dibujo se atienden después del clic y antes del dibujo con el nivel nuevo. */
function Page() {
  const [tick, setTick] = useState(0);
  useLayoutEffect(() => {
    if (tick === 1) screen.getByRole('button', { name: 'Agregar nivel' }).click();
  }, [tick]);
  return (
    <>
      <button type="button" onClick={() => setTick(1)}>Redibujar</button>
      <SortDialog region={REGION} active={{ r: 1, c: 1 }} sort={async () => undefined} describeError={String} onClose={() => undefined} />
    </>
  );
}

describe('sort dialog focus', () => {
  it('a new level gets the focus even when the page redraws at the moment of the click', () => {
    render(<PreferencesProvider initialLang="es"><Page /></PreferencesProvider>);
    const dialog = screen.getByRole('dialog', { name: 'Ordenar' });
    expect(within(dialog).getByLabelText('Columna')).toHaveFocus();
    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Redibujar' }));
    });
    const levels = within(dialog).getAllByRole('listitem');
    expect(levels).toHaveLength(2);
    // Como Excel: el nivel nuevo empieza en la siguiente columna sin usar, y el foco queda en él.
    expect(within(levels[1]!).getByLabelText('Columna')).toHaveValue('0');
    expect(within(levels[1]!).getByLabelText('Columna')).toHaveFocus();
  });

  it('moving and removing levels keep the focus on a level that exists', () => {
    render(<PreferencesProvider initialLang="es"><Page /></PreferencesProvider>);
    const dialog = screen.getByRole('dialog', { name: 'Ordenar' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Agregar nivel' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Subir nivel 2' }));
    let levels = within(dialog).getAllByRole('listitem');
    expect(within(levels[0]!).getByLabelText('Columna')).toHaveValue('0');
    expect(within(levels[0]!).getByLabelText('Columna')).toHaveFocus();
    // El mismo botón dos veces seguidas: el foco vuelve al nivel también la segunda vez.
    fireEvent.click(within(dialog).getByRole('button', { name: 'Bajar nivel 1' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Subir nivel 2' }));
    levels = within(dialog).getAllByRole('listitem');
    expect(within(levels[0]!).getByLabelText('Columna')).toHaveFocus();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Eliminar nivel 1' }));
    levels = within(dialog).getAllByRole('listitem');
    expect(levels).toHaveLength(1);
    expect(within(levels[0]!).getByLabelText('Columna')).toHaveValue('1');
    expect(within(levels[0]!).getByLabelText('Columna')).toHaveFocus();
  });
});
