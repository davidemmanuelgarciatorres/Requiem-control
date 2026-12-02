import { describe, expect, it } from 'vitest';
import { findName, isValidName, nameSuggestions, nameTarget, quoteSheet, selectionRef, visibleNames } from './names';
import type { DefinedName, SheetMeta } from './types';

const sheet = (id: string, name: string, hidden = false): SheetMeta => ({
  id, name, position: 0, color: null, hidden, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
});
const name = (n: string, formula: string, scope: string | null = null): DefinedName => ({ name: n, formula, scope, comment: null });

describe('defined names', () => {
  it('accepts names like Excel and rejects what would be a reference or a logical value', () => {
    for (const ok of ['Ventas', '_Tasa.IVA', 'Año2026', 'ABC', 'AB12C', 'ventas_2026']) expect(isValidName(ok), ok).toBe(true);
    for (const bad of ['A1', '$B$2', 'XFD1048576', 'R1C1', 'r', 'C', 'RC', '1abc', 'con espacio', 'x-y', 'VERDADERO', 'false', '']) {
      expect(isValidName(bad), bad).toBe(false);
    }
  });

  it('writes the selection as a fixed reference with its sheet (quoted only when needed)', () => {
    expect(quoteSheet('Ventas')).toBe('Ventas');
    expect(quoteSheet('Hoja 1')).toBe("'Hoja 1'");
    expect(quoteSheet("Ana's")).toBe("'Ana''s'");
    expect(quoteSheet('AB12')).toBe("'AB12'"); // parecería una celda
    expect(selectionRef('Hoja 1', { r0: 0, c0: 0, r1: 2, c1: 1 })).toBe("='Hoja 1'!$A$1:$B$3");
    expect(selectionRef('Datos', { r0: 4, c0: 27, r1: 4, c1: 27 })).toBe('=Datos!$AB$5');
  });

  it('the sheet name wins over the workbook name, ignoring case', () => {
    const names = [name('Meta', '=100'), name('Meta', '=5', 's-2'), name('Solo', '=1', 's-2')];
    expect(findName(names, 'meta', 's-1')?.formula).toBe('=100');
    expect(findName(names, 'META', 's-2')?.formula).toBe('=5');
    expect(findName(names, 'Solo', 's-1')).toBeUndefined();
    expect(visibleNames(names, 's-2').map((n) => n.formula)).toEqual(['=5', '=1']);
    expect(visibleNames(names, 's-1').map((n) => n.formula)).toEqual(['=100']);
  });

  it('knows where a range name points and suggests names while typing', () => {
    const sheets = [sheet('s-1', 'Hoja 1'), sheet('s-2', "Ana's")];
    expect(nameTarget(name('Ventas', "='Hoja 1'!$A$1:$B$3"), sheets)).toEqual({ sheet: sheets[0], rect: { r0: 0, c0: 0, r1: 2, c1: 1 } });
    expect(nameTarget(name('Uno', "='Ana''s'!$C$4"), sheets)?.rect).toEqual({ r0: 3, c0: 2, r1: 3, c1: 2 });
    expect(nameTarget(name('Tasa', '=0.16'), sheets)).toBeNull(); // una constante no lleva a ninguna celda
    expect(nameTarget(name('Total', '=SUMA(Ventas)'), sheets)).toBeNull();
    expect(nameTarget(name('Roto', '=#REF!'), sheets)).toBeNull();
    const names = [name('Ventas', '=1'), name('Venta_neta', '=2'), name('Año', '=3')];
    expect(nameSuggestions(names, 'ven').map((n) => n.name)).toEqual(['Venta_neta', 'Ventas']);
    expect(nameSuggestions(names, 'ano').map((n) => n.name)).toEqual(['Año']); // sin acentos también
    expect(nameSuggestions(names, '')).toEqual([]);
  });
});
