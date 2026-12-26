import { describe, expect, it } from 'vitest';
import { guessDelimiter, parseBreaks, splitDelimited, splitFixed } from './textcols';

// Los mismos casos que `test_split_rules` en el servidor: la vista previa enseña lo que se va a escribir.
describe('Texto en columnas', () => {
  it('parte por separadores con calificadores y separadores seguidos', () => {
    expect(splitDelimited('a,"b, c",d', ',')).toEqual(['a', 'b, c', 'd']);
    expect(splitDelimited('"di ""hola""",x', ',')).toEqual(['di "hola"', 'x']);
    expect(splitDelimited('a,,b,', ',')).toEqual(['a', '', 'b', '']);
    expect(splitDelimited(' a   b ', ' ', true)).toEqual(['a', 'b']);
    expect(splitDelimited('a;b c', '; ')).toEqual(['a', 'b', 'c']);
    expect(splitDelimited('', ',')).toEqual(['']);
    expect(splitDelimited('5" x', ' ')).toEqual(['5"', 'x']);
    expect(splitDelimited("'a,b',c", ',', false, "'")).toEqual(['a,b', 'c']);
    expect(splitDelimited('"a,b"', ',', false, '')).toEqual(['"a', 'b"']);
  });

  it('parte en posiciones fijas y adivina el separador', () => {
    expect(splitFixed('ABC 123', [3, 3, 99])).toEqual(['ABC', '123']);
    expect(parseBreaks('5, 12;20')).toEqual([5, 12, 20]);
    expect(parseBreaks('5, x')).toBeNull();
    expect(parseBreaks('')).toBeNull();
    expect(guessDelimiter(['Ana López,12', 'Beto Ruiz,13'])).toBe(',');
    expect(guessDelimiter(['Ana López', 'Beto Ruiz'])).toBe(' ');
    expect(guessDelimiter(['uno', 'dos'])).toBe('\t');
  });
});
