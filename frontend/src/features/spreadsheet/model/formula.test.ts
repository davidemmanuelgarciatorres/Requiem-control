import { describe, expect, it } from 'vitest';
import { acceptSuggestion, activeFunction, autosumRange, fragmentAt, setAllRefs, suggestions, toggleRefAt, type FunctionInfo } from './formula';

const fn = (name: string, es: string): FunctionInfo => ({ name, es, family: 'math', volatile: false, description: { es: '', en: '' }, args: { es: '', en: '' } });
const FNS = [fn('SUM', 'SUMA'), fn('SUMIF', 'SUMAR.SI'), fn('SUBSTITUTE', 'SUSTITUIR'), fn('IF', 'SI'), fn('YEAR', 'AÑO')];

describe('formula editing helpers', () => {
  it('F4 cycles the reference under the caret like Excel', () => {
    expect(toggleRefAt('=A1+B2', 2)).toEqual({ text: '=$A$1+B2', caret: 5 });
    expect(toggleRefAt('=$A$1+B2', 3)).toEqual({ text: '=A$1+B2', caret: 4 });
    expect(toggleRefAt('=A$1', 4)).toEqual({ text: '=$A1', caret: 4 });
    expect(toggleRefAt('=$A1', 4)).toEqual({ text: '=A1', caret: 3 });
    expect(toggleRefAt("=SUMA('Q1 ventas'!B2:C5)", 20)?.text).toBe("=SUMA('Q1 ventas'!$B$2:$C$5)");
    expect(toggleRefAt('="A1"', 3)).toBeNull(); // dentro de un texto no hay referencias
    expect(toggleRefAt('=[@Q1]*2', 4)).toBeNull(); // ni en el nombre de una columna de tabla
    expect(toggleRefAt('=Ventas[Q1]+C3', 14)?.text).toBe('=Ventas[Q1]+$C$3');
    expect(toggleRefAt('hola', 2)).toBeNull();
  });

  it('converts every reference of a formula', () => {
    expect(setAllRefs('=A1+Hoja2!$B$2*"C3"', 'absolute')).toBe('=$A$1+Hoja2!$B$2*"C3"');
    expect(setAllRefs('=$A$1+B2:C3', 'relative')).toBe('=A1+B2:C3');
    // Los nombres de columna de una tabla que parecen celdas no son referencias.
    expect(setAllRefs("=SUMA(Ventas[Q1])+Ventas[[#Totales];[Q2 '[MXN']]]+B2", 'absolute')).toBe(
      "=SUMA(Ventas[Q1])+Ventas[[#Totales];[Q2 '[MXN']]]+$B$2",
    );
    expect(setAllRefs('=A1', 'mixed')).toBe('=A$1');
  });

  it('suggests functions while typing, in the interface language', () => {
    expect(fragmentAt('=SU', 3)).toEqual({ start: 1, word: 'SU' });
    expect(fragmentAt('=A1', 3)).toBeNull();
    expect(fragmentAt('="su', 4)).toBeNull();
    expect(fragmentAt('=Ventas[Mon', 11)).toBeNull(); // escribiendo el nombre de una columna
    expect(fragmentAt('=Hoja1!A', 8)).toBeNull();
    expect(suggestions(FNS, 'su', 'es').map((f) => f.es)).toEqual(['SUMA', 'SUMAR.SI', 'SUSTITUIR']);
    expect(suggestions(FNS, 'ano', 'es').map((f) => f.es)).toEqual(['AÑO']); // sin acentos también
    expect(suggestions(FNS, 'yea', 'es').map((f) => f.name)).toEqual(['YEAR']); // el nombre en inglés también sirve
    expect(acceptSuggestion('=1+su', { start: 3, word: 'su' }, 'SUMA')).toEqual({ text: '=1+SUMA(', caret: 8 });
  });

  it('knows which function the caret is in', () => {
    expect(activeFunction('=SUMA(A1;SI(B1', 14)).toBe('SI');
    expect(activeFunction('=SUMA(A1;SI(B1;1;2);', 20)).toBe('SUMA');
    expect(activeFunction('=1+2', 4)).toBeNull();
  });

  it('autosum finds the numbers above, or else to the left', () => {
    const nums = new Set(['1:0', '2:0', '3:0', '5:1', '5:2']);
    const isNum = (r: number, c: number) => nums.has(`${r}:${c}`);
    expect(autosumRange(isNum, 4, 0)).toEqual([1, 0, 3, 0]);
    expect(autosumRange(isNum, 5, 3)).toEqual([5, 1, 5, 2]);
    expect(autosumRange(isNum, 9, 9)).toBeNull();
  });
});
