import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { GoToSpecialDialog } from './GoToSpecialDialog';
import { DEFAULT_SPECIAL, specialRequest } from './model/special';

const open = (lang: 'es' | 'en', run = vi.fn(async () => null as string | null)) => {
  render(
    <PreferencesProvider initialLang={lang}>
      <GoToSpecialDialog run={run} onClose={() => undefined} />
    </PreferencesProvider>,
  );
  return run;
};

describe('Ir a especial', () => {
  it('muestra las opciones de Excel y manda lo elegido, con sus tipos de valor', async () => {
    const run = open('es');
    const dialog = screen.getByRole('dialog', { name: 'Ir a especial' });
    const kinds = within(dialog).getAllByRole('radio').map((r) => r.closest('label')?.textContent);
    expect(kinds).toEqual([
      'Constantes', 'Fórmulas', 'Celdas en blanco', 'Región actual', 'Objetos', 'Diferencias entre filas', 'Diferencias entre columnas',
      'Celdas precedentes', 'Celdas dependientes', 'Última celda', 'Solo celdas visibles', 'Formatos condicionales', 'Validación de datos',
    ]);
    // Los tipos de valor acompañan a Constantes y Fórmulas: con otra opción no aparecen.
    expect(within(dialog).getByLabelText('Números')).toBeChecked();
    fireEvent.click(within(dialog).getByLabelText('Fórmulas'));
    fireEvent.click(within(dialog).getByLabelText('Texto'));
    fireEvent.click(within(dialog).getByLabelText('Valores lógicos'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(run).toHaveBeenCalledWith({ ...DEFAULT_SPECIAL, kind: 'formulas', types: ['n', 'e'] }));
    fireEvent.click(within(dialog).getByLabelText('Celdas en blanco'));
    expect(within(dialog).queryByLabelText('Números')).toBeNull();
  });

  it('sin ningún tipo de valor no se puede buscar; precedentes y validación tienen sus opciones', async () => {
    const run = open('es');
    const dialog = screen.getByRole('dialog', { name: 'Ir a especial' });
    for (const x of ['Números', 'Texto', 'Valores lógicos', 'Errores']) fireEvent.click(within(dialog).getByLabelText(x));
    expect(within(dialog).getByRole('button', { name: 'Aceptar' })).toBeDisabled();
    fireEvent.click(within(dialog).getByLabelText('Celdas precedentes'));
    fireEvent.click(within(dialog).getByLabelText('Todos los niveles'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(expect.objectContaining({ kind: 'precedents', levels: 'all' })));
    fireEvent.click(within(dialog).getByLabelText('Validación de datos'));
    fireEvent.click(within(dialog).getByLabelText('Iguales a la celda activa'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(expect.objectContaining({ kind: 'validation', same: true })));
  });

  it('si no se encuentra nada, lo dice y el cuadro sigue abierto (en inglés también)', async () => {
    open('en', vi.fn(async () => 'No cells were found.'));
    const dialog = screen.getByRole('dialog', { name: 'Go to special' });
    fireEvent.click(within(dialog).getByLabelText('Blanks'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'OK' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('No cells were found.');
    // Al cambiar de opción, el aviso se va.
    fireEvent.click(within(dialog).getByLabelText('Last cell'));
    expect(within(dialog).queryByRole('alert')).toBeNull();
  });

  it('con una celda elegida no van rangos (busca en la hoja); con varias áreas, van todas', () => {
    const areas = [{ r0: 0, c0: 0, r1: 2, c1: 1 }, { r0: 5, c0: 5, r1: 5, c1: 5 }];
    expect(specialRequest({ ...DEFAULT_SPECIAL, kind: 'blanks', types: ['n'] }, areas.slice(0, 1), { r: 0, c: 0 }, true)).toEqual({
      kind: 'blanks', types: ['n', 's', 'b', 'e'], active: [0, 0], levels: 'direct', same: false,
    });
    expect(specialRequest({ ...DEFAULT_SPECIAL, kind: 'constants', types: ['s'] }, areas, { r: 5, c: 5 }, false)).toEqual({
      kind: 'constants', types: ['s'], ranges: [[0, 0, 2, 1], [5, 5, 5, 5]], active: [5, 5], levels: 'direct', same: false,
    });
    expect(() => specialRequest({ ...DEFAULT_SPECIAL, kind: 'objects' }, areas, { r: 0, c: 0 }, true)).toThrow();
  });
});
