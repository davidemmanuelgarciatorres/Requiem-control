import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ReactNode } from 'react';
import { PreferencesProvider } from '../../app/preferences';
import { sheetsApi } from './api';
import { ConsolidateDialog } from './ConsolidateDialog';
import { CleanupDialog, ColumnStatsDialog, RemoveDuplicatesDialog } from './DataToolDialogs';
import type { CleanupSurvey, ColumnStats, SheetMeta } from './model/types';
import { TextToColumnsDialog } from './TextToColumnsDialog';

const show = (ui: ReactNode, lang: 'es' | 'en' = 'es') => render(<PreferencesProvider initialLang={lang}>{ui}</PreferencesProvider>);
const noop = () => undefined;
afterEach(() => vi.restoreAllMocks());

const meta = (id: string, name: string) => ({ id, name, row_count: 1000, col_count: 26 }) as SheetMeta;

describe('Quitar duplicados', () => {
  it('compara las columnas marcadas y cambia sus nombres con los encabezados', async () => {
    const run = vi.fn(() => Promise.resolve<string | null>('Hay filas ocultas'));
    show(<RemoveDuplicatesDialog rect={{ r0: 0, c0: 1, r1: 5, c1: 2 }} header={false} table={false} labels={['Nombre', '']} beside run={run} onClose={noop} />);
    expect(screen.getByRole('checkbox', { name: 'Columna B' })).toBeChecked();
    expect(screen.getByText(/Hay datos junto a la selección/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Mis datos tienen encabezados' }));
    fireEvent.click(screen.getByRole('button', { name: 'Anular selección' }));
    expect(screen.getByRole('button', { name: 'Aceptar' })).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Nombre' }));
    expect(screen.getByRole('checkbox', { name: 'Columna C' })).not.toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(run).toHaveBeenCalledWith(true, [1]);
    expect(await screen.findByRole('alert')).toHaveTextContent('Hay filas ocultas');
  });
});

describe('Texto en columnas', () => {
  it('adivina el separador, muestra la vista previa y confirma antes de reemplazar', async () => {
    const run = vi.fn().mockResolvedValueOnce({ overwrite: true }).mockResolvedValueOnce(null);
    show(<TextToColumnsDialog title="Texto en columnas" texts={['Ana,007', 'Beto,010']} dest="$A$1" run={run} onClose={noop} />);
    expect(screen.getByRole('checkbox', { name: 'Coma' })).toBeChecked();
    const preview = screen.getByRole('region', { name: 'Vista previa de los datos' });
    expect(within(preview).getAllByRole('cell').map((x) => x.textContent)).toEqual(['Ana', '007', 'Beto', '010']);
    fireEvent.change(screen.getByRole('combobox', { name: 'Formato de la columna 2' }), { target: { value: 'text' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Reemplazar' }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(2));
    expect(run.mock.calls.map((c) => (c[0] as { replace: boolean }).replace)).toEqual([false, true]);
    expect(run.mock.calls[0]![0]).toMatchObject({ mode: 'delimited', delimiters: ',', formats: ['general', 'text'], dest: '$A$1' });
  });

  it('de ancho fijo pide dónde cortar', () => {
    const run = vi.fn(() => Promise.resolve(null));
    show(<TextToColumnsDialog title="Text to columns" texts={['ABC123']} dest="$A$1" run={run} onClose={noop} />, 'en');
    fireEvent.click(screen.getByRole('radio', { name: 'Fixed width' }));
    fireEvent.click(screen.getByRole('button', { name: 'OK' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Type the positions');
    fireEvent.change(screen.getByLabelText('Break after these characters'), { target: { value: '3' } });
    expect(screen.getAllByRole('cell').map((x) => x.textContent)).toEqual(['ABC', '123']);
    fireEvent.click(screen.getByRole('button', { name: 'OK' }));
    expect(run).toHaveBeenCalledWith(expect.objectContaining({ mode: 'fixed', widths: [3] }));
  });
});

describe('Limpieza automática', () => {
  const survey = (x: Partial<CleanupSurvey>): CleanupSurvey => ({ revision: 1, cells: 4, truncated: false, trim: 0, nonprinting: 0, numbers: 0, duplicates: 0, ...x });
  it('arregla de a uno, vuelve a revisar y lleva los duplicados a su cuadro', async () => {
    const read = vi.spyOn(sheetsApi, 'cleanup').mockResolvedValueOnce(survey({ trim: 2, duplicates: 1 })).mockResolvedValue(survey({}));
    const fix = vi.fn(() => Promise.resolve(true));
    const dedupe = vi.fn();
    show(<CleanupDialog workbook="w" sheet="s" rect={{ r0: 0, c0: 0, r1: 2, c1: 1 }} rows={1000} cols={26} fix={fix} dedupe={dedupe} onClose={noop} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Revisar…' }));
    expect(dedupe).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Arreglar: Celdas con espacios de más: 2' }));
    expect(fix).toHaveBeenCalledWith('trim');
    expect(await screen.findByText('No hay nada que limpiar en este rango.')).toBeInTheDocument();
    expect(read).toHaveBeenCalledTimes(2);
  });
});

describe('Estadísticas de columna', () => {
  it('muestra el resumen y pasa a la columna de al lado', async () => {
    const stats = (col: number): ColumnStats => ({
      revision: 1, col, range: [1, col, 9, col], truncated: false, rows: 9, filled: 8, empty: 1, unique: 3, kinds: { number: 8, text: 0, logical: 0, error: 0 },
      numbers: { sum: 1234.5, average: 2, median: 2, min: 1, max: 9 }, top: [{ value: '20', count: 4 }],
    });
    const read = vi.spyOn(sheetsApi, 'columnStats').mockImplementation((_w, _s, c) => Promise.resolve(stats(c)));
    show(<ColumnStatsDialog workbook="w" sheet="s" col={1} r0={1} r1={9} cols={26} onClose={noop} />);
    expect(await screen.findByText('Columna B · filas 2 a 10')).toBeInTheDocument();
    expect(screen.getByText('1,234.5')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Columna siguiente' }));
    expect(await screen.findByText('Columna C · filas 2 a 10')).toBeInTheDocument();
    expect(read).toHaveBeenLastCalledWith('w', 's', 2, 1, 9);
  });
});

describe('Consolidar', () => {
  it('junta referencias de varias hojas, sin repetir, y también la que quedó escrita', () => {
    const run = vi.fn(() => Promise.resolve(null));
    show(<ConsolidateDialog sheets={[meta('a', 'Hoja 1'), meta('b', "D'Or")]} current="a" reference="$A$1:$B$3" dest="$E$1" run={run} onClose={noop} />);
    const ref = screen.getByRole('textbox', { name: 'Referencia' });
    const add = screen.getByRole('button', { name: 'Agregar' });
    fireEvent.click(add);
    fireEvent.change(ref, { target: { value: "'Hoja 1'!A1:B3" } });
    fireEvent.click(add);
    expect(within(screen.getByRole('region', { name: 'Todas las referencias' })).getAllByRole('listitem')).toHaveLength(1);
    fireEvent.change(ref, { target: { value: 'nada' } });
    fireEvent.click(add);
    expect(screen.getByRole('alert')).toHaveTextContent('no es válida');
    fireEvent.change(ref, { target: { value: "'d''or'!C1" } });
    fireEvent.click(screen.getByRole('checkbox', { name: 'Fila superior' }));
    expect(screen.getByRole('checkbox', { name: /Crear vínculos.*Próximamente/ })).toBeDisabled();
    fireEvent.change(screen.getByRole('combobox', { name: 'Función' }), { target: { value: 'average' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(run).toHaveBeenCalledWith({
      function: 'average', top: true, left: false, dest: '$E$1', replace: false,
      sources: [{ sheet: 'a', rect: { r0: 0, c0: 0, r1: 2, c1: 1 } }, { sheet: 'b', rect: { r0: 0, c0: 2, r1: 0, c1: 2 } }],
    });
  });
});
