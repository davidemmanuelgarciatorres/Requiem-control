import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { ShiftCellsDialog } from './ShiftCellsDialog';

describe('Insertar celdas / Eliminar celdas', () => {
  it('starts with what Excel proposes and sends the chosen option', () => {
    const onChoose = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <ShiftCellsDialog mode="insert" cells="B2:C3" initial="down" onChoose={onChoose} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Insertar celdas' });
    expect(within(dialog).getByText('Celdas: B2:C3')).toBeInTheDocument();
    const radios = within(dialog).getAllByRole('radio');
    expect(radios.map((r) => r.closest('label')?.textContent)).toEqual([
      'Desplazar las celdas hacia la derecha', 'Desplazar las celdas hacia abajo', 'Toda la fila', 'Toda la columna',
    ]);
    expect(within(dialog).getByLabelText('Desplazar las celdas hacia abajo')).toBeChecked();
    fireEvent.click(within(dialog).getByLabelText('Toda la columna'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(onChoose).toHaveBeenCalledWith('col');
  });

  it('deleting offers shifting left or up (in English too)', () => {
    const onChoose = vi.fn();
    render(
      <PreferencesProvider initialLang="en">
        <ShiftCellsDialog mode="delete" cells="A1" initial="up" onChoose={onChoose} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Delete cells' });
    expect(within(dialog).getByLabelText('Shift cells up')).toBeChecked();
    fireEvent.click(within(dialog).getByLabelText('Shift cells left'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'OK' }));
    expect(onChoose).toHaveBeenCalledWith('left');
  });
});
