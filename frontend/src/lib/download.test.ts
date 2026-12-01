import { describe, expect, it } from 'vitest';
import { filenameFrom } from './api';

describe('downloaded file names', () => {
  it('prefers the UTF-8 name (with accents) and falls back to the plain one', () => {
    expect(filenameFrom(`attachment; filename="Cierre ao.xlsx"; filename*=UTF-8''Cierre%20a%C3%B1o.xlsx`)).toBe('Cierre año.xlsx');
    expect(filenameFrom('attachment; filename="Ventas - Hoja 1.csv"')).toBe('Ventas - Hoja 1.csv');
    expect(filenameFrom(`attachment; filename*=UTF-8''%E0%A4%A`)).toBe('descarga');
    expect(filenameFrom(null)).toBe('descarga');
  });
});
