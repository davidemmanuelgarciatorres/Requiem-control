import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import AdvancedFilterDialog from './AdvancedFilterDialog';
import { advancedFilterOp, checkAdvanced, isAdvanced, isFiltering, parseSheetRange, sheetRangeText, type AutoFilter } from './model/filter';
import type { SheetMeta } from './model/types';

const sheet = (id: string, name: string): SheetMeta => ({
  id, name, position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
});
const SHEETS = [sheet('s1', 'Ventas'), sheet('s2', "Hoja de O'Neil")];

describe('filtro avanzado: rangos y operación', () => {
  it('reads ranges with or without a sheet and writes them like Excel', () => {
    expect(parseSheetRange('$A$6:$C$12', SHEETS, 's1')).toEqual({ sheet: 's1', rect: { r0: 5, c0: 0, r1: 11, c1: 2 } });
    expect(parseSheetRange('=c12:a6', SHEETS, 's1')).toEqual({ sheet: 's1', rect: { r0: 5, c0: 0, r1: 11, c1: 2 } });
    expect(parseSheetRange("'hoja de o''neil'!A1:B2", SHEETS, 's1')).toEqual({ sheet: 's2', rect: { r0: 0, c0: 0, r1: 1, c1: 1 } });
    expect(parseSheetRange('Otra!A1', SHEETS, 's1')).toBeNull();
    expect(parseSheetRange('', SHEETS, 's1')).toBeNull();
    expect(parseSheetRange('A1:ZZZ', SHEETS, 's1')).toBeNull();
    expect(sheetRangeText({ sheet: 's1', rect: { r0: 5, c0: 0, r1: 11, c1: 2 } }, SHEETS, 's1')).toBe('$A$6:$C$12');
    expect(sheetRangeText({ sheet: 's2', rect: { r0: 0, c0: 7, r1: 0, c1: 7 } }, SHEETS, 's1')).toBe("'Hoja de O''Neil'!$H$1");
  });

  it('builds the operation: criteria on another sheet, copying from another sheet into the active one', () => {
    const list = { sheet: 's1', rect: { r0: 5, c0: 0, r1: 11, c1: 2 } };
    expect(advancedFilterOp({ sheet: 's1', action: 'filter', list, criteria: { sheet: 's2', rect: { r0: 0, c0: 0, r1: 1, c1: 1 } }, copyTo: null, unique: true }))
      .toEqual({ type: 'advanced_filter', sheet: 's1', action: 'filter', range: [5, 0, 11, 2], criteria: [0, 0, 1, 1], criteria_sheet: 's2', unique: true });
    expect(advancedFilterOp({ sheet: 's2', action: 'copy', list, criteria: null, copyTo: { r0: 3, c0: 0, r1: 3, c1: 0 }, unique: false, overwrite: true }))
      .toEqual({ type: 'advanced_filter', sheet: 's2', action: 'copy', range: [5, 0, 11, 2], criteria: null, copy_to: [3, 0, 3, 0], list_sheet: 's1', unique: false, overwrite: true });
  });

  it('checks what was typed before sending it', () => {
    const here = { sheet: 's1', rect: { r0: 0, c0: 0, r1: 3, c1: 2 } };
    const there = { ...here, sheet: 's2' };
    const base = { action: 'filter' as const, list: here, criteriaText: '', criteria: null, copyTo: null };
    expect(checkAdvanced(base, 's1')).toBeNull();
    expect(checkAdvanced({ ...base, list: null }, 's1')).toBe('list');
    expect(checkAdvanced({ ...base, criteriaText: 'xyz' }, 's1')).toBe('criteria');
    expect(checkAdvanced({ ...base, list: there }, 's1')).toBe('listSheet');
    expect(checkAdvanced({ ...base, action: 'copy' }, 's1')).toBe('copyTo');
    expect(checkAdvanced({ ...base, action: 'copy', list: there, copyTo: there }, 's1')).toBe('copySheet');
    expect(checkAdvanced({ ...base, action: 'copy', list: there, copyTo: here }, 's1')).toBeNull();
  });

  it('an advanced filter always counts as filtering (it has no buttons)', () => {
    const plain: AutoFilter = { range: [0, 0, 5, 2], columns: {}, hidden: [] };
    const advanced: AutoFilter = { ...plain, advanced: { criteria: [8, 0, 9, 0], criteria_sheet: null, unique: false, lost: false } };
    expect([isFiltering(plain), isAdvanced(plain)]).toEqual([false, false]);
    expect([isFiltering(advanced), isAdvanced(advanced)]).toEqual([true, true]);
  });
});

describe('cuadro «Filtro avanzado»', () => {
  const open = (save = vi.fn().mockResolvedValue(undefined), lang: 'es' | 'en' = 'es') => {
    const onClose = vi.fn();
    render(
      <PreferencesProvider initialLang={lang}>
        <AdvancedFilterDialog sheets={SHEETS} current="s1" initial={{ list: '$A$6:$C$12', criteria: '', unique: false }}
          describeError={(e) => (e instanceof Error ? e.message : 'error')} save={save} onClose={onClose} />
      </PreferencesProvider>,
    );
    return { save, onClose, dialog: screen.getByRole('dialog', { name: lang === 'es' ? 'Filtro avanzado' : 'Advanced filter' }) };
  };

  it('filters in place by default; «Copiar a» is only enabled when copying', async () => {
    const { save, onClose, dialog } = open();
    expect(within(dialog).getByLabelText('Filtrar la lista en el mismo lugar')).toBeChecked();
    expect(within(dialog).getByLabelText('Rango de la lista')).toHaveValue('$A$6:$C$12');
    expect(within(dialog).getByLabelText('Copiar a')).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText('Rango de criterios'), { target: { value: 'A1:C2' } });
    fireEvent.click(within(dialog).getByLabelText('Solo registros únicos'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(save).toHaveBeenCalledWith({
      sheet: 's1', action: 'filter', list: { sheet: 's1', rect: { r0: 5, c0: 0, r1: 11, c1: 2 } },
      criteria: { sheet: 's1', rect: { r0: 0, c0: 0, r1: 1, c1: 2 } }, copyTo: null, unique: true, overwrite: false,
    });
  });

  it('shows typing mistakes next to the field, without sending', () => {
    const { save, dialog } = open();
    fireEvent.click(within(dialog).getByLabelText('Copiar a otro lugar'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Escribe dónde copiar, como $H$1.');
    expect(within(dialog).getByLabelText('Copiar a')).toHaveAttribute('aria-invalid', 'true');
    expect(save).not.toHaveBeenCalled();
  });

  it('asks before replacing data at the destination and then sends «overwrite»', async () => {
    const save = vi.fn()
      .mockRejectedValueOnce(new ApiError(422, 'sheet.extract_not_empty', 'El destino tiene datos que se reemplazarán.'))
      .mockResolvedValueOnce(undefined);
    const { onClose, dialog } = open(save, 'en');
    fireEvent.click(within(dialog).getByLabelText('Copy to another location'));
    fireEvent.change(within(dialog).getByLabelText('Copy to'), { target: { value: '$H$1' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'OK' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The destination has data that will be replaced');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Replace' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(save.mock.calls.map((c) => [c[0].action, c[0].copyTo, c[0].overwrite])).toEqual([
      ['copy', { r0: 0, c0: 7, r1: 0, c1: 7 }, false],
      ['copy', { r0: 0, c0: 7, r1: 0, c1: 7 }, true],
    ]);
  });

  it('server errors about the criteria point at the criteria field', async () => {
    const save = vi.fn().mockRejectedValue(new ApiError(422, 'sheet.criteria_label', 'Un título no es una columna.'));
    const { dialog } = open(save);
    fireEvent.change(within(dialog).getByLabelText('Rango de criterios'), { target: { value: 'E1:E2' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Un título no es una columna.');
    expect(within(dialog).getByLabelText('Rango de criterios')).toHaveAttribute('aria-invalid', 'true');
  });
});
