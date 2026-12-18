import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { sheetsApi } from './api';
import type { OpsResult, SheetMeta, WorkbookSettings } from './model/types';
import type { WatchItem } from './model/watches';
import { WatchPanel } from './WatchPanel';

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [], watches: [[1, 0]],
};
const SETTINGS: WorkbookSettings = { locale: 'es-MX', decimal: '.', dmy: true, timezone: 'America/Mexico_City', calc: 'auto' };
const ITEMS: WatchItem[] = [
  { sheet: 's-1', sheet_name: 'Hoja 1', r: 1, c: 0, name: 'Total', i: '=SUMA(A1)', v: { t: 'n', v: 1234.5 }, s: { nf: '#,##0.00' } },
];

afterEach(() => vi.restoreAllMocks());

function setup(readOnly = false) {
  vi.spyOn(sheetsApi, 'watches').mockResolvedValue({ revision: 1, watches: ITEMS });
  const send = vi.fn(async () => ({}) as OpsResult);
  const onGo = vi.fn();
  const notify = vi.fn();
  render(
    <PreferencesProvider initialLang="es">
      <WatchPanel workbookId="wb-1" revision={1} sheets={[SHEET]} sheetId="s-1" rect={{ r0: 2, c0: 1, r1: 3, c1: 1 }} settings={SETTINGS}
        readOnly={readOnly} send={send} onGo={onGo} notify={notify} describeError={() => 'error'} onClose={() => undefined} />
    </PreferencesProvider>,
  );
  return { send, onGo, notify };
}

describe('Ventana de inspección', () => {
  it('lists the watched cells with their name, formatted value and formula; goes to a cell', async () => {
    const { onGo } = setup();
    const panel = screen.getByRole('dialog', { name: 'Ventana de inspección' });
    const row = (await within(panel).findByText('1,234.50')).closest('tr')!;
    expect([...row.querySelectorAll('td')].map((td) => td.textContent)).toEqual(['', 'Hoja 1', 'Total', 'A2', '1,234.50', '=SUMA(A1)']);
    fireEvent.click(within(panel).getByRole('button', { name: 'Ir a Hoja 1!A2' }));
    expect(onGo).toHaveBeenCalledWith('s-1', 1, 0);
  });

  it('adds the selection and deletes the checked ones (one change each)', async () => {
    const { send, notify } = setup();
    const panel = screen.getByRole('dialog', { name: 'Ventana de inspección' });
    await within(panel).findByText('1,234.50');
    fireEvent.click(within(panel).getByRole('button', { name: 'Agregar inspección' }));
    expect(send).toHaveBeenCalledWith([{ type: 'watches', sheet: 's-1', cells: [[1, 0], [2, 1], [3, 1]] }]);
    await waitFor(() => expect(notify).toHaveBeenCalledWith('Se agregaron 2 inspecciones.'));
    expect(within(panel).getByRole('button', { name: 'Eliminar inspección' })).toBeDisabled();
    fireEvent.click(within(panel).getByRole('checkbox', { name: 'Hoja 1!A2' }));
    fireEvent.click(within(panel).getByRole('button', { name: 'Eliminar inspección' }));
    expect(send).toHaveBeenLastCalledWith([{ type: 'watches', sheet: 's-1', cells: [] }]);
    await waitFor(() => expect(notify).toHaveBeenLastCalledWith('Se eliminó 1 inspección.'));
  });

  it('read only: no add or delete', async () => {
    setup(true);
    const panel = screen.getByRole('dialog', { name: 'Ventana de inspección' });
    await within(panel).findByText('1,234.50');
    expect(within(panel).queryByRole('button', { name: 'Agregar inspección' })).toBeNull();
    expect(within(panel).queryByRole('checkbox')).toBeNull();
  });
});
