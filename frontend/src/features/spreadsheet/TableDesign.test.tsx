import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { MenuBar } from './Chrome';
import { ResizeTableDialog } from './TableDialogs';

describe('Diseño de tabla (menú contextual)', () => {
  const open = (contextual: 'tableDesign'[], checked: Record<string, boolean> = {}) => {
    const handlers = { renameTable: vi.fn(), tableTotalRow: vi.fn(), tableFilterButton: vi.fn(), convertToRange: vi.fn(), summarizePivot: vi.fn() };
    render(
      <PreferencesProvider initialLang="es">
        <MenuBar handlers={handlers} readOnly={false} contextual={contextual} checked={checked} />
      </PreferencesProvider>,
    );
    return handlers;
  };

  it('appears only with the active cell in a table, after the other menus', () => {
    open([]);
    const bar = screen.getByRole('navigation', { name: 'Menús' });
    expect(within(bar).queryByRole('button', { name: 'Diseño de tabla' })).toBeNull();
  });

  it('shows the style options as check boxes and the pending tools as «Próximamente»', () => {
    const handlers = open(['tableDesign'], { tableHeaderRow: true, tableTotalRow: false, tableBandedRows: true, tableFilterButton: true });
    const bar = screen.getByRole('navigation', { name: 'Menús' });
    const buttons = within(bar).getAllByRole('button');
    expect(buttons.at(-1)).toHaveAccessibleName('Diseño de tabla');
    fireEvent.click(within(bar).getByRole('button', { name: 'Diseño de tabla' }));
    const menu = screen.getByRole('menu', { name: 'Diseño de tabla' });
    expect(within(menu).getByRole('menuitemcheckbox', { name: 'Fila de encabezado' })).toHaveAttribute('aria-checked', 'true');
    expect(within(menu).getByRole('menuitemcheckbox', { name: 'Fila de totales' })).toHaveAttribute('aria-checked', 'false');
    expect(within(menu).getByRole('menuitemcheckbox', { name: 'Filas con bandas' })).toHaveAttribute('aria-checked', 'true');
    expect(within(menu).getByRole('menuitemcheckbox', { name: 'Botón de filtro' })).toHaveAttribute('aria-checked', 'true');
    // «Quitar duplicados» todavía no está: no aparenta funcionar. La segmentación y «Resumir con tabla dinámica» ya funcionan.
    expect(within(menu).getByRole('menuitem', { name: /Quitar duplicados/ })).toBeDisabled();
    expect(within(menu).getByRole('menuitem', { name: /Segmentaciones/ })).toBeEnabled();
    expect(within(menu).getByRole('menuitem', { name: /Resumir con tabla dinámica/ })).toBeEnabled();
    fireEvent.click(within(menu).getByRole('menuitemcheckbox', { name: 'Fila de totales' }));
    expect(handlers.tableTotalRow).toHaveBeenCalledTimes(1);
    expect(handlers.tableFilterButton).not.toHaveBeenCalled();
    expect(screen.queryByRole('menu', { name: 'Diseño de tabla' })).toBeNull();
  });

  it('moves through check boxes and items with the arrow keys', () => {
    open(['tableDesign'], { tableHeaderRow: true, tableTotalRow: false });
    fireEvent.click(screen.getByRole('button', { name: 'Diseño de tabla' }));
    const menu = screen.getByRole('menu', { name: 'Diseño de tabla' });
    const slicers = within(menu).getByRole('menuitem', { name: 'Segmentaciones' });
    slicers.focus();
    fireEvent.keyDown(slicers, { key: 'ArrowDown' });
    expect(within(menu).getByRole('menuitemcheckbox', { name: 'Fila de encabezado' })).toHaveFocus();
  });
});

describe('Cambiar el tamaño de la tabla', () => {
  it('proposes the current range and saves the new one', async () => {
    const save = vi.fn(() => Promise.resolve());
    const onClose = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <ResizeTableDialog range={{ r0: 0, c0: 0, r1: 5, c1: 2 }} sheetName="Hoja 1" rows={100} cols={26} describeError={String} save={save} onClose={onClose} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Cambiar el tamaño de la tabla' });
    const field = within(dialog).getByLabelText('Selecciona el nuevo rango de datos de la tabla');
    expect(field).toHaveValue('=$A$1:$C$6');
    expect(field).toHaveAccessibleDescription('Los encabezados deben quedarse en la misma fila y el rango nuevo debe incluir parte de la tabla.');
    expect(within(dialog).queryByRole('checkbox')).toBeNull();
    fireEvent.change(field, { target: { value: 'A1:D9' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await vi.waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(save).toHaveBeenCalledWith({ r0: 0, c0: 0, r1: 8, c1: 3 });
  });
});
