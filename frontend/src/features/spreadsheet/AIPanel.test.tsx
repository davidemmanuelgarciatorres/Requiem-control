import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { sheetsApi } from './api';
import type { AICommand } from './commands';
import type { AIHistoryItem, AIResult, AIRun, AITask } from './model/ai';
import type { OpsResult, SheetMeta } from './model/types';
import { useAI } from './useAI';

afterEach(() => vi.restoreAllMocks());

const sheet = { id: 's1', name: 'Hoja 1', row_count: 1000, col_count: 26 } as SheetMeta;
const engine = { model: null, reason: 'ai_disabled', cached: false };
const run = (task: AITask, result: Partial<AIResult>, status: AIRun['status'] = 'proposed'): AIRun =>
  ({ id: 'r1', task, request: '', status, base_revision: 3, result: { answer: [], engine, ...result } });

const page = { undo: vi.fn(), goTo: vi.fn(), notify: vi.fn(), saved: vi.fn(() => Promise.resolve(true)) };
function Page({ open, readOnly = false, revision = 4 }: { open: AICommand; readOnly?: boolean; revision?: number }) {
  const ai = useAI({
    workbookId: 'w1', revision, sheet, target: { r: 1, c: 1 }, rect: { r0: 1, c0: 1, r1: 3, c1: 2 }, readOnly, canUndo: true, undo: page.undo, saved: page.saved,
    applyRemote: (call) => call(3), notify: page.notify, describeError: (e) => (e instanceof ApiError ? e.code : 'fallo'), goTo: page.goTo, focusGrid: () => undefined,
  });
  return <><button type="button" onClick={() => ai.command(open)}>abrir</button>{ai.ui}</>;
}
const show = (props: Parameters<typeof Page>[0], lang: 'es' | 'en' = 'es') => {
  Object.values(page).forEach((f) => f.mockClear());
  render(<PreferencesProvider initialLang={lang}><Page {...props} /></PreferencesProvider>);
  fireEvent.click(screen.getByRole('button', { name: 'abrir' }));
};

describe('IA en la hoja', () => {
  it('pregunta, propone la fórmula y solo la escribe al aceptarla', async () => {
    const ask = vi.spyOn(sheetsApi, 'askAI').mockResolvedValue(run('ask', {
      answer: [{ kind: 'verified', text: 'La suma de «Venta»: 570.' }], formula: { text: '=SUMA(D2:D7)', value: '570', error: false, at: 'G1', fill: 1 },
    }));
    const apply = vi.spyOn(sheetsApi, 'applyAI').mockResolvedValue({ revision: 4, inverse: [] } as unknown as OpsResult);
    show({ open: 'aiAssistant' });
    expect(ask).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Preguntar', pressed: true })).toBeInTheDocument();
    fireEvent.change(screen.getByRole('textbox', { name: 'Tu petición' }), { target: { value: ' suma de venta ' } });
    fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter' });
    expect(await screen.findByText('La suma de «Venta»: 570.')).toBeInTheDocument();
    expect(ask).toHaveBeenCalledWith('w1', { task: 'ask', sheet: 's1', r: 1, c: 1, text: 'suma de venta', language: 'es', share_values: false, range: [1, 1, 3, 2] });
    expect(screen.getByText('=SUMA(D2:D7)')).toBeInTheDocument();
    expect(screen.getByText(/Calculado con reglas, sin usar un modelo de IA/)).toBeInTheDocument();
    expect(apply).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Escribir en G1' }));
    expect(await screen.findByText(/Listo, cambio aplicado/)).toBeInTheDocument();
    expect(apply).toHaveBeenCalledWith('w1', 'r1', undefined);
    expect(screen.queryByRole('button', { name: 'Escribir en G1' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Deshacer' }));
    expect(page.undo).toHaveBeenCalledOnce();
  });

  it('aplica solo los arreglos marcados y pide permiso antes de compartir valores', async () => {
    const items = [
      { id: 'trim', source: 'rules' as const, count: 2, text: 'Quitar espacios', samples: [{ before: ' a', after: 'a' }] },
      { id: 'duplicates', source: 'rules' as const, count: 1, text: 'Quitar repetidas', samples: [] },
    ];
    const ask = vi.spyOn(sheetsApi, 'askAI').mockResolvedValue(run('clean', { items, can_share: true }));
    const apply = vi.spyOn(sheetsApi, 'applyAI').mockRejectedValue(new ApiError(409, 'sheet.ai_stale', ''));
    show({ open: 'aiClean' });
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Quitar repetidas' }));
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar lo elegido' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('sheet.ai_stale');
    expect(apply).toHaveBeenCalledWith('w1', 'r1', ['trim']);
    expect(ask.mock.calls[0]![1].share_values).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Permitir y buscar con IA' }));
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(2));
    expect(ask.mock.calls[1]![1].share_values).toBe(true);
  });

  it('un Observador ve la propuesta y no puede aplicarla; lo que redacta el modelo se marca', async () => {
    vi.spyOn(sheetsApi, 'askAI').mockResolvedValue(run('report', {
      answer: [{ kind: 'estimate', text: 'Van bien.' }], engine: { model: 'modelo-x', reason: null, cached: false }, report: { sheet: 'Informe', sections: ['Indicadores: 4'] }, dropped: 1,
    }));
    show({ open: 'aiReport', readOnly: true });
    expect(await screen.findByText('Redactado por IA')).toBeInTheDocument();
    expect(screen.getByText(/Usó el modelo modelo-x/)).toBeInTheDocument();
    expect(screen.getByText(/Quité frases de la IA/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Crear la hoja' })).not.toBeInTheDocument();
    expect(screen.getByText(/Solo quien puede editar/)).toBeInTheDocument();
  });

  it('sin entender propone ejemplos, y los hallazgos llevan a su rango', async () => {
    const ask = vi.spyOn(sheetsApi, 'askAI').mockResolvedValueOnce(run('ask', { understood: false, ideas: ['sum of Sales'] }, 'answered'));
    show({ open: 'aiAssistant' }, 'en');
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'hello' } });
    fireEvent.click(within(screen.getByRole('dialog')).getAllByRole('button', { name: 'Ask' }).at(-1)!);
    fireEvent.click(await screen.findByRole('button', { name: 'sum of Sales' }));
    await waitFor(() => expect(ask.mock.calls[1]?.[1].text).toBe('sum of Sales'));
    ask.mockResolvedValue(run('analyze', { findings: [{ kind: 'outlier', text: 'C14 is far', range: [13, 2, 13, 2] }] }, 'answered'));
    fireEvent.click(await screen.findByRole('button', { name: 'Analyze' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Show: C14 is far' }));
    expect(page.goTo).toHaveBeenCalledWith('s1', [13, 2, 13, 2]);
  });

  it('una respuesta que llega tarde no pisa a la nueva', async () => {
    let late: (r: AIRun) => void = () => undefined;
    vi.spyOn(sheetsApi, 'askAI').mockImplementationOnce(() => new Promise((r) => { late = r; }));
    show({ open: 'aiAnalyze' });
    await waitFor(() => expect(sheetsApi.askAI).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar' }));
    await act(async () => late(run('analyze', { answer: [{ kind: 'verified', text: 'tarde' }] })));
    expect(screen.queryByText('tarde')).not.toBeInTheDocument();
  });

  it('el historial dice quién pidió, quién autorizó y qué pasó', async () => {
    const item: AIHistoryItem = {
      id: 'r1', task: 'formula', request: 'suma de venta', status: 'applied', base_revision: 3, by: 'Ana', at: '2026-12-26T10:00:00Z', applied_by: 'Luis',
      applied_at: '2026-12-26T10:01:00Z', can_undo: true, model: null, summary: '', formula: '=SUMA(D2:D7)', sheet: null, items: [],
    };
    vi.spyOn(sheetsApi, 'aiHistory').mockResolvedValue([item, { ...item, id: 'r2', status: 'expired', can_undo: false, applied_by: null }]);
    show({ open: 'aiHistory' });
    const dialog = await screen.findByRole('dialog', { name: 'Cambios hechos por la IA' });
    expect(await within(dialog).findByText('Fórmula · Aplicado')).toBeInTheDocument();
    expect(within(dialog).getByText('Fórmula · Venció: el libro cambió')).toBeInTheDocument();
    expect(within(dialog).getByText(/lo pidió Ana · lo autorizó Luis · Reglas, sin modelo/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Deshacer' }));
    expect(page.undo).toHaveBeenCalledOnce();
  });
});
