import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { defaultSubtotal, subtotalOp } from './model/outline';
import { GroupDialog, OutlineSettingsDialog, SubtotalDialog } from './OutlineDialogs';

const COLUMNS = [{ index: 0, name: 'Región' }, { index: 1, name: 'Vendedor' }, { index: 2, name: 'Monto' }];

describe('Agrupar y Desagrupar', () => {
  it('asks for rows or columns like Excel (rows first)', () => {
    const onChoose = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <GroupDialog mode="group" cells="B2:C5" onChoose={onChoose} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Agrupar' });
    expect(within(dialog).getByText('Celdas: B2:C5')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Filas')).toBeChecked();
    fireEvent.click(within(dialog).getByLabelText('Columnas'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(onChoose).toHaveBeenCalledWith('col');
  });

  it('ungroups in English', () => {
    const onChoose = vi.fn();
    render(
      <PreferencesProvider initialLang="en">
        <GroupDialog mode="ungroup" cells="A1" onChoose={onChoose} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Ungroup' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'OK' }));
    expect(onChoose).toHaveBeenCalledWith('row');
  });

  it('outline settings: summary rows below and columns to the right', () => {
    const onSave = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <OutlineSettingsDialog below right={false} onSave={onSave} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Configuración del esquema' });
    expect(within(dialog).getByLabelText('Filas de resumen debajo del detalle')).toBeChecked();
    expect(within(dialog).getByLabelText('Columnas de resumen a la derecha del detalle')).not.toBeChecked();
    fireEvent.click(within(dialog).getByLabelText('Filas de resumen debajo del detalle'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(onSave).toHaveBeenCalledWith(false, false);
  });
});

describe('Subtotales', () => {
  it('starts like Excel and sends what is chosen', () => {
    const onApply = vi.fn();
    const onRemove = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <SubtotalDialog list="A1:C6" columns={COLUMNS} initial={defaultSubtotal({ c0: 0, c1: 2 })} onApply={onApply} onRemove={onRemove}
          onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Subtotales' });
    expect(within(dialog).getByText('Lista: A1:C6')).toBeInTheDocument();
    const by = within(dialog).getByLabelText('Para cada cambio en:');
    const fn = within(dialog).getByLabelText('Usar función:');
    expect(by).toHaveValue('0');
    expect(fn).toHaveValue('9');
    // Las funciones en el orden del cuadro de Excel.
    expect(within(fn).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Suma', 'Cuenta', 'Promedio', 'Máx', 'Mín', 'Producto', 'Contar números', 'Desvest', 'Desvestp', 'Var', 'Varp',
    ]);
    const cols = within(dialog).getByRole('group', { name: 'Agregar subtotal a:' });
    expect(within(cols).getAllByRole('checkbox').map((c) => (c as HTMLInputElement).checked)).toEqual([false, false, true]);
    expect(within(dialog).getByLabelText('Reemplazar subtotales actuales')).toBeChecked();
    expect(within(dialog).getByLabelText('Salto de página entre grupos')).not.toBeChecked();
    expect(within(dialog).getByLabelText('Resumen debajo de los datos')).toBeChecked();

    fireEvent.change(by, { target: { value: '1' } });
    fireEvent.change(fn, { target: { value: '1' } });
    fireEvent.click(within(cols).getByLabelText('Región'));
    fireEvent.click(within(dialog).getByLabelText('Salto de página entre grupos'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(onApply).toHaveBeenCalledWith({ by: 1, fn: 1, cols: [2, 0], replace: true, pageBreaks: true, below: true });
    expect(subtotalOp('s-1', { r0: 0, c0: 0, r1: 5, c1: 2 }, onApply.mock.calls[0]![0])).toEqual({
      type: 'subtotals', sheet: 's-1', range: [0, 0, 5, 2], by: 1, fn: 1, cols: [0, 2], replace: true, page_breaks: true, below: true,
    });

    fireEvent.click(within(dialog).getByRole('button', { name: 'Quitar todos' }));
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it('needs at least one column (in English too)', () => {
    const onApply = vi.fn();
    render(
      <PreferencesProvider initialLang="en">
        <SubtotalDialog list="A1:C6" columns={COLUMNS} initial={defaultSubtotal({ c0: 0, c1: 2 })} onApply={onApply} onRemove={() => undefined}
          onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Subtotal' });
    fireEvent.click(within(dialog).getByLabelText('Monto'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'OK' }));
    expect(onApply).not.toHaveBeenCalled();
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Check at least one column to subtotal.');
  });
});
