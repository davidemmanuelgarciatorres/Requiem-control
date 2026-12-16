import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider, usePreferences } from '../app/preferences';
import { useThemeSwitch } from '../app/useThemeSwitch';
import { LIQUID_MS, originOf, switchTheme } from './themeTransition';

/** Pone (o quita, con null) una API View Transitions de prueba en el documento. */
function setViewTransition(fn: ((update: () => void) => unknown) | null) {
  if (fn) Object.defineProperty(document, 'startViewTransition', { value: fn, configurable: true, writable: true });
  else Reflect.deleteProperty(document, 'startViewTransition');
}
const root = document.documentElement;
const origin = { x: 100, y: 20 };

function addMetas() {
  for (const [name, content] of [['color-scheme', 'dark'], ['theme-color', '#05070d']] as const) {
    const m = document.createElement('meta');
    m.name = name;
    m.content = content;
    document.head.appendChild(m);
  }
}

beforeEach(() => {
  window.localStorage.clear();
  delete root.dataset.motion;
  delete root.dataset.theme;
  document.head.innerHTML = '';
});
afterEach(() => {
  setViewTransition(null);
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('Theme preference', () => {
  const wrapper = ({ children }: { children: ReactNode }) => <PreferencesProvider>{children}</PreferencesProvider>;

  it('is black unless this browser chose white; it sets data-theme, the browser colors and remembers it', () => {
    addMetas();
    window.localStorage.setItem('rc.theme', 'sepia'); // valor desconocido: se ignora
    const { result } = renderHook(() => usePreferences(), { wrapper });
    expect(result.current.theme).toBe('dark');
    expect(root.dataset.theme).toBeUndefined();
    act(() => result.current.setTheme('light'));
    expect(result.current.theme).toBe('light');
    expect(root.dataset.theme).toBe('light');
    expect(document.querySelector('meta[name="color-scheme"]')!.getAttribute('content')).toBe('light');
    expect(document.querySelector('meta[name="theme-color"]')!.getAttribute('content')).toBe('#f4f5f7');
    expect(window.localStorage.getItem('rc.theme')).toBe('light');
    expect(renderHook(() => usePreferences(), { wrapper }).result.current.theme).toBe('light'); // se recuerda
    act(() => result.current.setTheme('dark'));
    expect(root.dataset.theme).toBeUndefined();
    expect(document.querySelector('meta[name="theme-color"]')!.getAttribute('content')).toBe('#05070d');
  });

  it('the switch does nothing when that theme is already on, and switches at once with reduced motion', () => {
    root.dataset.motion = 'reduced';
    const { result } = renderHook(() => ({ prefs: usePreferences(), go: useThemeSwitch() }), { wrapper });
    act(() => result.current.go('dark'));
    expect(result.current.prefs.theme).toBe('dark');
    act(() => result.current.go('light', null));
    expect(result.current.prefs.theme).toBe('light');
    expect(root.dataset.theme).toBe('light');
    expect(root.classList.contains('rc-theme-vt')).toBe(false);
  });
});

describe('Liquid theme switch', () => {
  it('the liquid is born at the center of what was touched (or of the window)', () => {
    const el = document.createElement('button');
    el.getBoundingClientRect = () => ({ left: 10, top: 20, width: 40, height: 30, right: 50, bottom: 50, x: 10, y: 20, toJSON: () => ({}) });
    expect(originOf(el)).toEqual({ x: 30, y: 35 });
    expect(originOf(null)).toEqual({ x: window.innerWidth / 2, y: window.innerHeight / 2 });
  });

  it('with View Transitions: the new page shows through the liquid shape, frame by frame', async () => {
    let finish!: () => void;
    const finished = new Promise<void>((r) => (finish = r));
    const start = vi.fn((update: () => void) => {
      update();
      return { ready: Promise.resolve(), finished, skipTransition: vi.fn() };
    });
    setViewTransition(start);
    const animate = vi.fn();
    root.animate = animate as unknown as typeof root.animate;
    const apply = vi.fn();

    expect(switchTheme(apply, 'light', origin)).toBe('view-transition');
    expect(apply).toHaveBeenCalledTimes(1);
    expect(root.classList.contains('rc-theme-vt')).toBe(true);
    await Promise.resolve();
    await Promise.resolve();
    expect(animate).toHaveBeenCalledTimes(1);
    const [keyframes, options] = animate.mock.calls[0]!;
    expect(options).toMatchObject({ duration: LIQUID_MS, pseudoElement: '::view-transition-new(root)', fill: 'both' });
    expect(keyframes.clipPath.length).toBeGreaterThan(20);
    expect(keyframes.clipPath[0]).toMatch(/^path\('M100\.0 20\.0 /); // nace en el botón
    finish();
    await finished;
    await Promise.resolve();
    await Promise.resolve();
    expect(root.classList.contains('rc-theme-vt')).toBe(false);
  });

  it('touching again while it runs ends the running switch and applies the new one', () => {
    const skip = vi.fn();
    setViewTransition((update: () => void) => {
      update();
      return { ready: new Promise<void>(() => undefined), finished: new Promise<void>(() => undefined), skipTransition: skip };
    });
    root.animate = vi.fn() as unknown as typeof root.animate;
    const first = vi.fn();
    const second = vi.fn();
    switchTheme(first, 'light', origin);
    expect(switchTheme(second, 'dark', origin)).toBe('instant');
    expect(skip).toHaveBeenCalledTimes(1);
    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(1);
    root.classList.remove('rc-theme-vt');
  });

  it('without View Transitions: a canvas paints the new color with the same shape, then the theme changes under it', () => {
    vi.useFakeTimers();
    const fills: string[] = [];
    const ctx = { setTransform: vi.fn(), clearRect: vi.fn(), fill: vi.fn(), fillStyle: '' };
    ctx.fill.mockImplementation(() => fills.push(ctx.fillStyle));
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(ctx as unknown as CanvasRenderingContext2D);
    vi.stubGlobal('Path2D', class { constructor(readonly d: string) {} });
    const frames: FrameRequestCallback[] = [];
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => frames.push(cb));
    vi.spyOn(performance, 'now').mockReturnValue(0);
    const apply = vi.fn();

    expect(switchTheme(apply, 'light', origin)).toBe('canvas');
    const canvas = document.querySelector('canvas.rc-theme-splash')!;
    expect(canvas.getAttribute('aria-hidden')).toBe('true');
    frames.shift()!(LIQUID_MS / 2);
    expect(apply).not.toHaveBeenCalled(); // a medio camino el tema sigue igual
    frames.shift()!(LIQUID_MS);
    expect(fills).toEqual(['#f4f5f7', '#f4f5f7']);
    expect(apply).toHaveBeenCalledTimes(1);
    expect(canvas.classList.contains('is-fading')).toBe(true);
    vi.advanceTimersByTime(400);
    expect(document.querySelector('canvas.rc-theme-splash')).toBeNull();
    vi.unstubAllGlobals();
  });

  it('with reduced motion (the app setting) it switches at once', () => {
    root.dataset.motion = 'reduced';
    const start = vi.fn();
    setViewTransition(start);
    const apply = vi.fn();
    expect(switchTheme(apply, 'dark', origin)).toBe('instant');
    expect(apply).toHaveBeenCalledTimes(1);
    expect(start).not.toHaveBeenCalled();
  });
});
