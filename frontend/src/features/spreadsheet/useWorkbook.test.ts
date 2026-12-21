import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../lib/api';
import { sheetsApi } from './api';
import type { Op, Workbook } from './model/types';
import { useWorkbook } from './useWorkbook';

const WB = { id: 'wb1', revision: 1, sheets: [], names: [], settings: {} } as unknown as Workbook;
const OP = { type: 'recalc', scope: 'all' } as unknown as Op;

describe('useWorkbook', () => {
  afterEach(() => vi.restoreAllMocks());

  it('when the workbook changed elsewhere, every queued checked change is told it was not saved', async () => {
    vi.spyOn(sheetsApi, 'get').mockResolvedValue(WB);
    let fail: (e: unknown) => void = () => undefined;
    vi.spyOn(sheetsApi, 'ops').mockImplementation(() => new Promise((_res, rej) => { fail = rej; }));
    const { result } = renderHook(() => useWorkbook('wb1'));
    await waitFor(() => expect(result.current.wb).not.toBeNull());

    const settled = (p: Promise<unknown>) => p.then(() => 'saved', (e: unknown) => e);
    let first!: Promise<unknown>;
    let second!: Promise<unknown>;
    act(() => {
      first = settled(result.current.sendChecked([OP]));
      second = settled(result.current.sendChecked([OP])); // espera su turno en la cola
    });
    const conflict = new ApiError(409, 'workbook.conflict', 'El libro cambió mientras editabas.');
    await act(async () => fail(conflict));
    expect(await first).toBe(conflict);
    // Antes se quedaba esperando para siempre (y el botón del diálogo, ocupado).
    expect(await second).toBe(conflict);
    await waitFor(() => expect(result.current.notice).toBe('conflict'));
  });
});
