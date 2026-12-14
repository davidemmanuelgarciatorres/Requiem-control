import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { CreateTableDialog, TableStyleGallery } from './TableDialogs';
import type { Table } from './model/tables';

const ventas: Table = {
  id: 't1', name: 'Ventas', range: [0, 0, 4, 2], header: true, totals: false, style: 'TableStyleMedium2',
  banded_rows: true, banded_cols: false, first_col: false, last_col: false, filter_button: true, columns: [],
};

describe('Dar formato como tabla: galería de estilos', () => {
  it('lists the 60 Excel styles by family and picks one for a new table', () => {
    const onPick = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <TableStyleGallery table={null} onPick={onPick} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Dar formato como tabla' });
    expect(within(dialog).getByText('Elige un estilo: después se pide dónde están los datos.')).toBeInTheDocument();
    expect(within(within(dialog).getByRole('group', { name: 'Claro' })).getAllByRole('button')).toHaveLength(21);
    expect(within(within(dialog).getByRole('group', { name: 'Medio' })).getAllByRole('button')).toHaveLength(28);
    expect(within(within(dialog).getByRole('group', { name: 'Oscuro' })).getAllByRole('button')).toHaveLength(11);
    expect(within(dialog).queryByRole('button', { name: 'Ninguno' })).toBeNull();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Estilo de tabla medio 9' }));
    expect(onPick).toHaveBeenCalledWith('TableStyleMedium9');
  });

  it('marks the style of the active table and offers «None»', () => {
    const onPick = vi.fn();
    render(
      <PreferencesProvider initialLang="en">
        <TableStyleGallery table={ventas} onPick={onPick} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Format as table' });
    expect(within(dialog).getByText('The style is applied to table Ventas.')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Table Style Medium 2' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(dialog).getByRole('button', { name: 'Table Style Dark 1' })).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(within(dialog).getByRole('button', { name: 'None' }));
    expect(onPick).toHaveBeenCalledWith(null);
  });

  it('draws every sample with its own style, not with the style of the active table', () => {
    render(
      <PreferencesProvider initialLang="es">
        <TableStyleGallery table={{ ...ventas, banded_rows: false }} onPick={() => undefined} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    /** Fondo de la celda (fila, columna) de la miniatura (5 × 5). */
    const bg = (name: string, r: number, c: number) =>
      (screen.getByRole('button', { name }).querySelectorAll('span > span')[r * 5 + c] as HTMLElement).style.background;
    // Medio 3 (naranja, Énfasis 2): encabezado ED7D31; sin bandas porque la tabla activa no las tiene.
    expect(bg('Estilo de tabla medio 3', 0, 0)).toBe('rgb(237, 125, 49)');
    expect(bg('Estilo de tabla medio 3', 1, 2)).toBe('');
    // Las miniaturas son de 5 × 5 aunque la tabla activa tenga 3 columnas.
    expect(bg('Estilo de tabla medio 3', 0, 4)).toBe('rgb(237, 125, 49)');
    // «Ninguno» no tiene relleno.
    expect(bg('Ninguno', 0, 0)).toBe('');
  });

  it('moves between the samples with the arrow keys', () => {
    render(
      <PreferencesProvider initialLang="es">
        <TableStyleGallery table={null} onPick={() => undefined} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const first = screen.getByRole('button', { name: 'Estilo de tabla claro 1' });
    first.focus();
    fireEvent.keyDown(first, { key: 'ArrowRight' });
    expect(screen.getByRole('button', { name: 'Estilo de tabla claro 2' })).toHaveFocus();
    fireEvent.keyDown(document.activeElement!, { key: 'End' });
    expect(screen.getByRole('button', { name: 'Estilo de tabla oscuro 11' })).toHaveFocus();
  });
});

describe('Crear tabla', () => {
  const open = (save: (r: unknown, h: boolean) => Promise<void>, onClose = vi.fn()) => {
    render(
      <PreferencesProvider initialLang="es">
        <CreateTableDialog title="Crear tabla" range={{ r0: 0, c0: 0, r1: 6, c1: 2 }} header sheetName="Ventas" rows={100} cols={26}
          describeError={(e) => (e instanceof ApiError ? e.message : String(e))} save={save} onClose={onClose} />
      </PreferencesProvider>,
    );
    return { dialog: screen.getByRole('dialog', { name: 'Crear tabla' }), onClose };
  };

  it('proposes the range like Excel and creates the table with or without headers', async () => {
    const save = vi.fn(() => Promise.resolve());
    const { dialog, onClose } = open(save);
    const field = within(dialog).getByLabelText('¿Dónde están los datos de la tabla?');
    expect(field).toHaveValue('=$A$1:$C$7');
    expect(within(dialog).getByLabelText('La tabla tiene encabezados')).toBeChecked();
    fireEvent.change(field, { target: { value: 'Ventas!b2:d9' } });
    fireEvent.click(within(dialog).getByLabelText('La tabla tiene encabezados'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(save).toHaveBeenCalledWith({ r0: 1, c0: 1, r1: 8, c1: 3 }, false);
  });

  it('refuses a range of another sheet and shows what the server says', async () => {
    const save = vi.fn(() => Promise.reject(new ApiError(422, 'sheet.table_overlap', 'Una tabla no puede encimarse con otra tabla.')));
    const { dialog, onClose } = open(save);
    const field = within(dialog).getByLabelText('¿Dónde están los datos de la tabla?');
    fireEvent.change(field, { target: { value: 'Otra!A1:B4' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Escribe un rango de esta hoja, como A1:D20.');
    expect(field).toHaveAttribute('aria-invalid', 'true');
    expect(save).not.toHaveBeenCalled();
    fireEvent.change(field, { target: { value: 'A1:B4' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Una tabla no puede encimarse con otra tabla.');
    expect(onClose).not.toHaveBeenCalled();
  });
});
