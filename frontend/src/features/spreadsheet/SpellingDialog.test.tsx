import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { sheetsApi } from './api';
import { personalWords, replaceWords, type SpellIssue } from './model/spelling';
import { SpellingDialog } from './SpellingDialog';

beforeEach(() => localStorage.clear());
afterEach(() => vi.restoreAllMocks());

const issue = (r: number, input: string, word: string): SpellIssue => ({ r, c: 0, input, word, start: input.indexOf(word) });
const list = [issue(0, 'Los cliemte y el cliemte', 'cliemte'), issue(1, "'Facturacion", 'Facturacion'), issue(2, 'un cliemte', 'cliemte')];

const show = (send = vi.fn(() => Promise.resolve())) => {
  const reveal = vi.fn();
  render(
    <PreferencesProvider initialLang="es">
      <SpellingDialog workbookId="w" sheet="s" sheetName="Hoja 1" send={send} onReveal={reveal} describeError={() => 'fallo'} onClose={() => undefined} />
    </PreferencesProvider>,
  );
  return { send, reveal };
};

describe('Ortografía', () => {
  it('reemplaza varias palabras de una celda sin mover sus posiciones', () => {
    const text = 'Los cliemte y el cliemte';
    const both = [{ ...list[0]! }, { ...list[0]!, start: text.lastIndexOf('cliemte') }];
    expect(replaceWords('s', both, 'cliente')).toEqual({ type: 'set_cells', sheet: 's', cells: [{ r: 0, c: 0, input: 'Los cliente y el cliente' }] });
  });

  it('muestra la palabra y su celda, cambia todas y vuelve a revisar', async () => {
    const check = vi.spyOn(sheetsApi, 'spelling').mockResolvedValueOnce({ revision: 1, issues: list, truncated: false })
      .mockResolvedValue({ revision: 2, issues: [list[1]!], truncated: false });
    vi.spyOn(sheetsApi, 'suggestions').mockImplementation((w) => Promise.resolve({ word: w, suggestions: w === 'cliemte' ? ['cliente', 'clemente'] : ['Facturación'] }));
    const { send, reveal } = show();
    const field = await screen.findByRole('textbox', { name: 'Cambiar «cliemte» por' });
    await waitFor(() => expect(field).toHaveValue('cliente'));
    expect(reveal).toHaveBeenLastCalledWith(0, 0);
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar todas' }));
    await waitFor(() => expect(send).toHaveBeenCalledWith([{ type: 'set_cells', sheet: 's', cells: [
      { r: 0, c: 0, input: 'Los cliente y el cliemte' }, { r: 2, c: 0, input: 'un cliente' }] }]));
    expect(await screen.findByRole('textbox', { name: 'Cambiar «Facturacion» por' })).toBeInTheDocument();
    expect(check).toHaveBeenCalledTimes(2);
    expect(screen.getByText('Facturacion', { selector: 'mark' }).parentElement).toHaveTextContent('Hoja 1!A2 Facturacion');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Omitir' })).toBeEnabled()); // mientras vuelve a revisar, no
    fireEvent.click(screen.getByRole('button', { name: 'Omitir' }));
    expect(await screen.findByText('Revisión terminada. Palabras cambiadas: 2.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Aceptar' })).toHaveFocus(); // Escape y Entrar cierran
  });

  it('agrega al diccionario de este navegador y omite todas', async () => {
    const check = vi.spyOn(sheetsApi, 'spelling').mockResolvedValue({ revision: 1, issues: list, truncated: true });
    vi.spyOn(sheetsApi, 'suggestions').mockResolvedValue({ word: '', suggestions: [] });
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Agregar al diccionario' }));
    expect(personalWords()).toEqual(['cliemte']);
    expect(await screen.findByRole('textbox', { name: 'Cambiar «Facturacion» por' })).toHaveValue('');
    expect(await screen.findByText('No hay sugerencias.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cambiar' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Omitir todas' }));
    expect(await screen.findByText('No hay más palabras por revisar.')).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: 'Idioma del diccionario' }), { target: { value: 'en' } });
    await waitFor(() => expect(check).toHaveBeenLastCalledWith('w', 's', 'en', ['cliemte']));
  });
});
