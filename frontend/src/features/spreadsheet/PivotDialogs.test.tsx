import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { sheetsApi } from './api';
import { newPivot, type Pivot } from './model/pivots';
import type { SheetMeta } from './model/types';
import { FieldSettingsDialog, PivotFilterMenu, PivotPlaceDialog, ValueFieldDialog } from './PivotDialogs';
import { PivotPane } from './PivotPane';

const sheet = (id: string, name: string): SheetMeta => ({
  id, name, position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
});
const SHEETS = [sheet('s1', 'Hoja 1'), sheet('s2', 'Datos')];
const pivot = (x: Partial<Pivot> = {}): Pivot => ({
  ...newPivot('=Datos!$A$1:$D$5', 2, 0, 'TablaDinámica1'), id: 'p1', heads: ['Región', 'Producto', 'Ventas', 'Fecha'], kinds: ['t', 't', 'n', 'd'], ...x,
});
const wrap = (ui: React.ReactNode) => render(<PreferencesProvider initialLang="es">{ui}</PreferencesProvider>);

afterEach(() => vi.restoreAllMocks());

describe('Crear tabla dinámica', () => {
  const open = (save = vi.fn().mockResolvedValue(undefined), mode: 'create' | 'move' = 'create') => {
    const onClose = vi.fn();
    wrap(<PivotPlaceDialog mode={mode} workbookId="w1" sheets={SHEETS} current="s1" initialSource="=Datos!$A$1:$D$5" initialLocation="'Hoja 1'!$C$4"
      describeError={(e) => (e instanceof ApiError ? `error ${e.code}` : 'error')} save={save} onClose={onClose} />);
    return { save, onClose };
  };

  it('revisa el origen en el servidor y la crea en una hoja nueva (en A3) o en una celda', async () => {
    const check = vi.spyOn(sheetsApi, 'pivotSource').mockResolvedValue({ revision: 1, source: "='Datos'!$A$1:$D$5", sheet: 's2', range: [0, 0, 4, 3], heads: [], kinds: [], records: 4 });
    const { save, onClose } = open();
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ source: "='Datos'!$A$1:$D$5", place: { sheet: 'new', r: 2, c: 0 } }, false));
    expect(check).toHaveBeenCalledWith('w1', '=Datos!$A$1:$D$5');
    expect(onClose).toHaveBeenCalled();
  });

  it('en una hoja existente: la celda escrita (con su hoja), y si hay datos pide confirmar para reemplazarlos', async () => {
    vi.spyOn(sheetsApi, 'pivotSource').mockResolvedValue({ revision: 1, source: '=Datos!$A$1:$D$5', sheet: 's2', range: [0, 0, 4, 3], heads: [], kinds: [], records: 4 });
    const save = vi.fn().mockRejectedValueOnce(new ApiError(422, 'sheet.pivot_not_empty', 'Hay datos.', { range: [3, 2, 20, 4] })).mockResolvedValue(undefined);
    open(save);
    fireEvent.click(screen.getByLabelText('Hoja de cálculo existente'));
    fireEvent.change(screen.getByLabelText('Ubicación'), { target: { value: 'Datos!H2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByText(/C4:E21/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Reemplazar' }));
    await waitFor(() => expect(save).toHaveBeenLastCalledWith({ source: '=Datos!$A$1:$D$5', place: { sheet: 's2', r: 1, c: 7 } }, true));
  });

  it('un origen o un lugar que no sirve se avisa en el cuadro', async () => {
    vi.spyOn(sheetsApi, 'pivotSource').mockRejectedValue(new ApiError(422, 'sheet.pivot_header', 'Falta un título.'));
    const { save } = open();
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect((await screen.findByRole('alert')).textContent).toBe('error sheet.pivot_header');
    expect(save).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Seleccione una tabla o rango').getAttribute('aria-invalid')).toBe('true');
  });

  it('Mover tabla dinámica: solo el destino (sin revisar el origen)', async () => {
    const check = vi.spyOn(sheetsApi, 'pivotSource');
    const { save } = open(undefined, 'move');
    expect(screen.queryByLabelText('Seleccione una tabla o rango')).toBeNull();
    fireEvent.change(screen.getByLabelText('Ubicación'), { target: { value: 'NoExiste!A1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Hoja1!$A$3');
    fireEvent.change(screen.getByLabelText('Ubicación'), { target: { value: '$J$10' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ source: '=Datos!$A$1:$D$5', place: { sheet: 's1', r: 9, c: 9 } }, false));
    expect(check).not.toHaveBeenCalled();
  });
});

describe('lista de campos', () => {
  it('marcar un campo lo agrega (números a Valores, texto a Filas); los botones lo mueven y lo quitan', () => {
    const change = vi.fn();
    const p = pivot({ rows: ['Región'], values: [{ field: 'Ventas', fn: 'sum', show: 'normal', base: null, name: '', fmt: null }] });
    wrap(<PivotPane pivot={p} readOnly={false} busy={false} change={change} onValueSettings={vi.fn()} onFieldSettings={vi.fn()} onClose={vi.fn()} />);
    const pane = screen.getByRole('dialog', { name: 'Campos de tabla dinámica' });
    expect((within(pane).getByRole('checkbox', { name: /Región/ }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(within(pane).getByRole('checkbox', { name: /Producto/ }));
    expect(change.mock.calls.at(-1)![0].rows).toEqual(['Región', 'Producto']);
    fireEvent.click(within(pane).getByRole('checkbox', { name: /Región/ }));
    expect(change.mock.calls.at(-1)![0].rows).toEqual([]);
    fireEvent.change(within(pane).getByRole('combobox', { name: 'Mover Región a' }), { target: { value: 'cols' } });
    expect(change.mock.calls.at(-1)![0]).toMatchObject({ rows: [], cols: ['Región'] });
    fireEvent.click(within(pane).getByRole('button', { name: 'Quitar Suma de Ventas' }));
    expect(change.mock.calls.at(-1)![0].values).toEqual([]);
    expect(within(pane).getByRole('button', { name: 'Subir Región' })).toHaveProperty('disabled', true);
  });

  it('quien solo puede ver, ve los campos sin poder cambiarlos', () => {
    wrap(<PivotPane pivot={pivot({ rows: ['Región'] })} readOnly busy={false} change={vi.fn()} onValueSettings={vi.fn()} onFieldSettings={vi.fn()} onClose={vi.fn()} />);
    expect(screen.getByText('Solo puedes ver esta tabla dinámica.')).toBeTruthy();
    expect(screen.getByRole('checkbox', { name: /Región/ })).toHaveProperty('disabled', true);
  });
});

describe('configuración de campos', () => {
  it('campo de valor: el nombre sigue a la función, y el acumulado pide un campo base', async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const p = pivot({ rows: ['Región'], values: [{ field: 'Ventas', fn: 'sum', show: 'normal', base: null, name: '', fmt: null }] });
    wrap(<ValueFieldDialog pivot={p} index={0} save={save} describeError={() => 'x'} onClose={vi.fn()} />);
    expect((screen.getByLabelText('Nombre personalizado') as HTMLInputElement).value).toBe('Suma de Ventas');
    fireEvent.change(screen.getByLabelText('Resumir campo de valor por'), { target: { value: 'average' } });
    expect((screen.getByLabelText('Nombre personalizado') as HTMLInputElement).value).toBe('Promedio de Ventas');
    fireEvent.change(screen.getByLabelText('Mostrar valores como'), { target: { value: 'running' } });
    expect((screen.getByLabelText('Campo base') as HTMLSelectElement).value).toBe('Región');
    fireEvent.change(screen.getByLabelText('Formato de número'), { target: { value: '0.00%' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ fn: 'average', show: 'running', base: 'Región', name: '', fmt: '0.00%' }));
  });

  it('campo de filas: subtotales, orden por un valor y agrupar fechas por años y meses', async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const p = pivot({ rows: ['Fecha'], values: [{ field: 'Ventas', fn: 'sum', show: 'normal', base: null, name: '', fmt: null }] });
    wrap(<FieldSettingsDialog pivot={p} level="Fecha" save={save} describeError={() => 'x'} onClose={vi.fn()} />);
    fireEvent.click(screen.getByLabelText('Mostrar subtotales de este campo'));
    fireEvent.click(screen.getByLabelText('Descendente'));
    fireEvent.change(screen.getByLabelText('Por'), { target: { value: '0' } });
    fireEvent.click(screen.getByLabelText('Fechas por'));
    fireEvent.click(screen.getByLabelText('Años'));
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    const next = save.mock.calls[0]![0] as Pivot;
    expect(next.fields.Fecha).toMatchObject({ subtotals: false, sort: 'desc', sort_by: 0, group: { kind: 'date', by: ['years', 'months'] } });
  });

  it('agrupar números revisa el intervalo', () => {
    const p = pivot({ rows: ['Ventas'] });
    wrap(<FieldSettingsDialog pivot={p} level="Ventas" save={vi.fn()} describeError={() => 'x'} onClose={vi.fn()} />);
    fireEvent.click(screen.getByLabelText('Números en intervalos'));
    fireEvent.change(screen.getByLabelText('Comenzar en'), { target: { value: '50' } });
    fireEvent.change(screen.getByLabelText('Terminar en'), { target: { value: '10' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(screen.getByRole('alert').textContent).toContain('menor');
  });
});

describe('filtro de un campo', () => {
  it('muestra los elementos del servidor y guarda los que se ocultan', async () => {
    vi.spyOn(sheetsApi, 'pivotItems').mockResolvedValue({
      revision: 1, truncated: false,
      items: [{ key: 's:norte', label: 'Norte', hidden: false }, { key: 's:sur', label: 'Sur', hidden: true }, { key: '', label: '(en blanco)', hidden: false }],
    });
    const apply = vi.fn().mockResolvedValue(undefined);
    wrap(<PivotFilterMenu workbookId="w1" sheetId="s1" pivot={pivot({ rows: ['Región'] })} levels={['Región']} anchor={null} apply={apply} sort={vi.fn()}
      describeError={() => 'x'} onClose={vi.fn()} />);
    const sur = await screen.findByRole('checkbox', { name: 'Sur' });
    expect((sur as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByRole('checkbox', { name: 'Norte' }));
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(apply).toHaveBeenCalledWith('Región', ['s:norte', 's:sur']));
  });
});
