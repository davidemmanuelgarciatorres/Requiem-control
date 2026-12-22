import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { codeOf, findSymbols, remember } from './model/symbols';
import { SymbolDialog } from './SymbolDialog';

describe('Insertar → Símbolo', () => {
  beforeEach(() => localStorage.clear());

  it('busca por nombre sin acentos, por código y por el símbolo mismo', () => {
    expect(codeOf('©')).toBe('U+00A9');
    expect(findSymbols('', 'currency')[0]!.ch).toBe('$');
    expect(findSymbols('mas menos', 'common').map((x) => x.ch)).toEqual(['±']);
    expect(findSymbols('check mark', 'common').map((x) => x.ch)).toContain('✓');
    expect(findSymbols('U+20AC', 'common').map((x) => x.ch)).toEqual(['€']);
    // Un código que no está en la lista también se puede insertar.
    expect(findSymbols('2603', 'common').map((x) => x.ch)).toEqual(['☃']);
    expect(findSymbols('d800', 'common')).toEqual([]);
    expect(findSymbols('zzzz-nada', 'common')).toEqual([]);
    expect(remember(['a', 'b'], 'b')).toEqual(['b', 'a']);
  });

  it('elige, inserta (se queda abierto) y recuerda los usados', () => {
    const onInsert = vi.fn();
    render(
      <PreferencesProvider initialLang="es">
        <SymbolDialog onInsert={onInsert} onClose={() => undefined} />
      </PreferencesProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Símbolo' });
    fireEvent.change(within(dialog).getByLabelText('Grupo'), { target: { value: 'greek' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'π pi' }));
    expect(within(dialog).getByText('pi · U+03C0')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Insertar' }));
    expect(onInsert).toHaveBeenCalledWith('π');
    expect(screen.getByRole('dialog', { name: 'Símbolo' })).toBeInTheDocument();
    expect(within(dialog).getByRole('group', { name: 'Usados recientemente' })).toHaveTextContent('π');
    expect(JSON.parse(localStorage.getItem('rc-sheet-symbols')!)).toEqual(['π']);
    // Buscar deja el grupo de lado; doble clic inserta.
    fireEvent.change(within(dialog).getByLabelText('Buscar'), { target: { value: 'euro' } });
    expect(within(dialog).getByLabelText('Grupo')).toBeDisabled();
    fireEvent.doubleClick(within(within(dialog).getByRole('group', { name: 'Resultados' })).getByRole('button', { name: '€ euro' }));
    expect(onInsert).toHaveBeenLastCalledWith('€');
  });
});
