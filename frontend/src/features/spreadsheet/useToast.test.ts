import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { expire, TOAST_MS, useToast } from './useToast';

describe('useToast', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('closes the notice after its time', () => {
    const { result } = renderHook(() => useToast());
    act(() => result.current.notify('Se agregó 1 inspección.'));
    expect(result.current.toast).toBe('Se agregó 1 inspección.');
    act(() => vi.advanceTimersByTime(TOAST_MS - 1));
    expect(result.current.toast).toBe('Se agregó 1 inspección.');
    act(() => vi.advanceTimersByTime(1));
    expect(result.current.toast).toBeNull();
  });

  it('a new notice gets its full time, even with the same text', () => {
    const { result } = renderHook(() => useToast());
    act(() => result.current.notify('Guardado'));
    act(() => vi.advanceTimersByTime(TOAST_MS - 100));
    act(() => result.current.notify('Guardado'));
    act(() => vi.advanceTimersByTime(TOAST_MS - 100));
    expect(result.current.toast).toBe('Guardado');
    act(() => vi.advanceTimersByTime(100));
    expect(result.current.toast).toBeNull();
  });

  it('the timer of an old notice never closes a newer one', () => {
    // El caso real: el temporizador del aviso anterior vence cuando el nuevo ya se pidió pero React aún no lo dibujó.
    const older = { text: 'La celda activa no tiene una fórmula.', id: 1 };
    const newer = { text: 'Se agregó 1 inspección.', id: 2 };
    expect(expire(older.id)(newer)).toBe(newer);
    expect(expire(newer.id)(newer)).toBeNull();
    expect(expire(older.id)(null)).toBeNull();
  });

  it('dismiss closes it at once', () => {
    const { result } = renderHook(() => useToast());
    act(() => result.current.notify('Listo'));
    act(() => result.current.dismiss());
    expect(result.current.toast).toBeNull();
  });
});
