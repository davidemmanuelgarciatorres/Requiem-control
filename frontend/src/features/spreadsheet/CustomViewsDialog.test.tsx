import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { CustomViewsDialog, viewKey } from './CustomViewsDialog';
import type { CustomView } from './model/types';

const view = (name: string): CustomView => ({
  name, sheet: 's1', zoom: 1, gridlines: true, headings: true, formulas: false, print: true, hidden: true, sheets: [],
});

const open = (views: CustomView[], lang: 'es' | 'en' = 'es') => {
  const show = vi.fn<(name: string) => Promise<string | null>>(async () => null);
  const add = vi.fn<(name: string, print: boolean, hidden: boolean) => Promise<string | null>>(async () => null);
  const remove = vi.fn<(name: string) => Promise<string | null>>(async () => null);
  const props = { show, add, remove, onClose: () => undefined };
  const out = render(
    <PreferencesProvider initialLang={lang}>
      <CustomViewsDialog views={views} {...props} />
    </PreferencesProvider>,
  );
  const rerender = (next: CustomView[]) =>
    out.rerender(
      <PreferencesProvider initialLang={lang}>
        <CustomViewsDialog views={next} {...props} />
      </PreferencesProvider>,
    );
  return { show, add, remove, rerender };
};

describe('Vistas personalizadas', () => {
  it('compara los nombres como el servidor', () => {
    expect(viewKey('  Solo   Norte ')).toBe(viewKey('solo norte'));
  });

  it('lista las vistas, muestra la elegida y pide confirmar antes de eliminar', async () => {
    const { show, remove, rerender } = open([view('Completa'), view('Solo Norte')]);
    const dialog = screen.getByRole('dialog', { name: 'Vistas personalizadas' });
    expect(within(dialog).getAllByRole('radio').map((r) => r.closest('label')?.textContent)).toEqual(['Completa', 'Solo Norte']);
    expect(within(dialog).getByLabelText('Completa')).toBeChecked();
    fireEvent.click(within(dialog).getByLabelText('Solo Norte'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Mostrar' }));
    await waitFor(() => expect(show).toHaveBeenCalledWith('Solo Norte'));
    // Eliminar pregunta primero; Cancelar no elimina.
    fireEvent.click(within(dialog).getByRole('button', { name: 'Eliminar' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('¿Eliminar la vista «Solo Norte»?');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancelar' }));
    expect(within(dialog).queryByRole('alert')).toBeNull();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Eliminar' }));
    fireEvent.click(within(within(dialog).getByRole('alert')).getByRole('button', { name: 'Eliminar' }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith('Solo Norte'));
    // Cuando ya no está, queda elegida la primera que queda.
    rerender([view('Completa')]);
    expect(within(dialog).getByLabelText('Completa')).toBeChecked();
    rerender([]);
    expect(within(dialog).getByText(/todavía no tiene vistas/)).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Mostrar' })).toBeDisabled();
    expect(within(dialog).getByRole('button', { name: 'Eliminar' })).toBeDisabled();
  });

  it('agrega con las dos casillas de Excel, revisa el nombre y pregunta antes de reemplazar', async () => {
    const { add } = open([view('Completa')]);
    fireEvent.click(screen.getByRole('button', { name: 'Agregar…' }));
    const dialog = screen.getByRole('dialog', { name: 'Agregar vista' });
    expect(within(dialog).getByLabelText('Configuración de impresión')).toBeChecked();
    expect(within(dialog).getByLabelText('Configuración de filas ocultas, columnas y filtros')).toBeChecked();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Escribe un nombre para la vista.');
    const name = within(dialog).getByLabelText('Nombre');
    fireEvent.change(name, { target: { value: 'x'.repeat(61) } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('hasta 60 caracteres');
    // Un nombre que ya existe (sin distinguir mayúsculas): primero pregunta.
    fireEvent.change(name, { target: { value: '  completa ' } });
    fireEvent.click(within(dialog).getByLabelText('Configuración de impresión'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Ya hay una vista llamada «Completa»');
    expect(add).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reemplazar' }));
    await waitFor(() => expect(add).toHaveBeenCalledWith('completa', false, true));
  });

  it('muestra el aviso del servidor y sigue abierto; también en inglés', async () => {
    const { show } = open([view('Q1')], 'en');
    show.mockResolvedValueOnce('That view no longer exists.');
    const dialog = screen.getByRole('dialog', { name: 'Custom views' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Show' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('That view no longer exists.');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add…' }));
    expect(screen.getByRole('dialog', { name: 'Add view' })).toBeInTheDocument();
    expect(screen.getByLabelText('Hidden rows, columns and filter settings')).toBeChecked();
  });
});
