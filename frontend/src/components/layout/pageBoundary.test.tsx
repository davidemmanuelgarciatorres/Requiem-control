import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { isChunkLoadError, PageBoundary } from './PageBoundary';

let failWith: Error | null = null;
function Page() {
  if (failWith) throw failWith;
  return <p>Contenido</p>;
}

function show(resetKey = '/a') {
  return (
    <PreferencesProvider initialLang="es">
      <PageBoundary resetKey={resetKey}><Page /></PageBoundary>
    </PreferencesProvider>
  );
}

describe('PageBoundary', () => {
  beforeEach(() => vi.spyOn(console, 'error').mockImplementation(() => undefined));
  afterEach(() => {
    failWith = null;
    vi.restoreAllMocks();
  });

  it('keeps a page error inside the page and lets you retry', () => {
    failWith = new Error('boom');
    render(show());
    expect(screen.getByRole('alert')).toHaveTextContent('Esta sección no se pudo mostrar');
    expect(screen.getByRole('alert')).toHaveTextContent('Tus datos no se modificaron');
    failWith = null;
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }));
    expect(screen.getByText('Contenido')).toBeInTheDocument();
  });

  it('asks to reload when a new version was published (the old section file is gone)', () => {
    failWith = new TypeError('Failed to fetch dynamically imported module: /assets/WorkbookPage-abc.js');
    render(show());
    expect(screen.getByRole('alert')).toHaveTextContent('Hay una versión nueva de REQUIEM');
    expect(screen.queryByRole('button', { name: 'Reintentar' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Recargar la página' })).toBeInTheDocument();
  });

  it('clears the error when you go to another section', () => {
    failWith = new Error('boom');
    const { rerender } = render(show('/a'));
    expect(screen.getByRole('alert')).toBeInTheDocument();
    failWith = null;
    rerender(show('/b'));
    expect(screen.getByText('Contenido')).toBeInTheDocument();
  });

  it('recognizes the browsers’ messages for a missing section file', () => {
    expect(isChunkLoadError(new TypeError('Importing a module script failed.'))).toBe(true);
    expect(isChunkLoadError(new Error('error loading dynamically imported module'))).toBe(true);
    expect(isChunkLoadError(new Error('Cannot read properties of undefined'))).toBe(false);
  });
});
