import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { sheetsApi } from './api';
import { cellRef, EvaluateDialog } from './EvaluateDialog';
import type { EvalResult } from './model/evaluate';

const OUTER: EvalResult = {
  revision: 1, formula: '=A2+1', result: '11', kind: 'number', truncated: false, random: false, invalid: false,
  steps: [
    { text: '=A2+1', start: 1, end: 3, value: '10', kind: 'number', cell: { sheet: 's-1', name: 'Hoja 1', r: 1, c: 0 } },
    { text: '=10+1', start: 1, end: 5, value: '11', kind: 'number', cell: null },
  ],
};
const INNER: EvalResult = {
  revision: 1, formula: '=A1*2', result: '10', kind: 'number', truncated: false, random: true, invalid: false,
  steps: [
    { text: '=A1*2', start: 1, end: 3, value: '5', kind: 'number', cell: null },
    { text: '=5*2', start: 1, end: 4, value: '10', kind: 'number', cell: null },
  ],
};

afterEach(() => vi.restoreAllMocks());

const evaluation = (dialog: HTMLElement) => [...dialog.querySelectorAll('.rc-sheet-eval__text')].map((x) => x.textContent);

describe('Evaluar fórmula', () => {
  it('writes the reference like Excel', () => {
    expect(cellRef('Hoja 1', 2, 1)).toBe("'Hoja 1'!$B$3");
    expect(cellRef('Ventas', 0, 0)).toBe('Ventas!$A$1');
  });

  it('evaluates step by step, steps into a cell with a formula and back out, and restarts', async () => {
    const calls = vi.spyOn(sheetsApi, 'evaluate').mockImplementation(async (_id, _sheet, r) => (r === 2 ? OUTER : INNER));
    render(
      <PreferencesProvider initialLang="es">
        <EvaluateDialog workbookId="wb-1" sheetId="s-1" sheetName="Hoja 1" r={2} c={0} describeError={() => 'error'} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = await screen.findByRole('dialog', { name: 'Evaluar fórmula' });
    expect(await within(dialog).findByText("'Hoja 1'!$A$3")).toBeInTheDocument();
    expect(dialog.querySelector('.rc-sheet-eval__mark')?.textContent).toBe('A2');
    expect(within(dialog).getByText('Paso 1 de 2')).toBeInTheDocument();
    // Entrar en A2 (tiene fórmula) y volver con su valor
    fireEvent.click(within(dialog).getByRole('button', { name: 'Paso a paso para entrar' }));
    expect(await within(dialog).findByText("'Hoja 1'!$A$2")).toBeInTheDocument();
    expect(calls).toHaveBeenLastCalledWith('wb-1', 's-1', 1, 0);
    expect(evaluation(dialog)).toEqual(['=A2+1', '=A1*2']);
    expect(within(dialog).getByText(/ALEATORIO/)).toBeInTheDocument(); // la nota de la fórmula de arriba
    fireEvent.click(within(dialog).getByRole('button', { name: 'Paso a paso para salir' }));
    expect(evaluation(dialog)).toEqual(['=10+1']);
    expect(dialog.querySelector('em')?.textContent).toBe('10'); // lo último calculado, en cursiva
    fireEvent.click(within(dialog).getByRole('button', { name: 'Evaluar' }));
    expect(evaluation(dialog)).toEqual(['11']);
    expect(within(dialog).getByText('Resultado de la fórmula.')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Paso a paso para entrar' })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reiniciar' }));
    expect(evaluation(dialog)).toEqual(['=A2+1']);
  });

  it('in English, and shows the server error', async () => {
    vi.spyOn(sheetsApi, 'evaluate').mockRejectedValue(new Error('x'));
    render(
      <PreferencesProvider initialLang="en">
        <EvaluateDialog workbookId="wb-1" sheetId="s-1" sheetName="Sheet1" r={0} c={0} describeError={() => 'Something went wrong'} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = await screen.findByRole('dialog', { name: 'Evaluate Formula' });
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Something went wrong');
    expect(within(dialog).getByRole('button', { name: 'Evaluate' })).toBeDisabled();
    expect(within(dialog).getByRole('button', { name: 'Step In' })).toBeDisabled();
  });
});
