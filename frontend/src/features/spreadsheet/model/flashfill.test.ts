import { describe, expect, it } from 'vitest';
import { learn, run, type Example } from './flashfill';

const fill = (examples: Example[], ...row: string[]) => {
  const program = learn(examples);
  return program && run(program, row);
};

describe('Relleno rápido', () => {
  it('toma palabras, iniciales y mayúsculas de un solo ejemplo', () => {
    expect(fill([{ row: ['Ana López'], output: 'López' }], 'Beto Luis Ruiz')).toBe('Ruiz');
    expect(fill([{ row: ['Ana López'], output: 'A. López' }], 'Beto Ruiz')).toBe('B. Ruiz');
    expect(fill([{ row: ['ana lópez'], output: 'LÓPEZ, Ana' }], 'beto ruiz')).toBe('RUIZ, Beto');
    expect(fill([{ row: ['Ana López'], output: 'AL' }], 'Beto Ruiz')).toBe('BR');
  });

  it('junta columnas y textos fijos, y hace correos sin acentos', () => {
    expect(fill([{ row: ['José', 'López'], output: 'jose.lopez@acme.mx' }], 'Íñigo', 'Peña')).toBe('inigo.pena@acme.mx');
    expect(fill([{ row: ['Ana', 'León'], output: 'Ana (León)' }], 'Beto', 'Lima')).toBe('Beto (Lima)');
    expect(fill([{ row: ['29/11/2026'], output: '2026-11' }], '05/01/2027')).toBe('2027-01');
  });

  it('un segundo ejemplo corrige lo que el primero no aclara', () => {
    const one: Example = { row: ['Ana María Ruiz'], output: 'María' };
    expect(fill([one, { row: ['Luis Paz'], output: 'Paz' }], 'Eva Sol Gil')).toBe('Sol');
    expect(learn([one, { row: ['Luis Paz'], output: 'otra cosa' }])).toBeNull();
  });

  it('no inventa: sin relación con los datos o con un dato que falta, no hay resultado', () => {
    expect(learn([{ row: ['Ana López'], output: 'zzz 9' }])).toBeNull();
    expect(learn([{ row: ['Ana'], output: 'banana' }])).toBeNull();
    expect(learn([{ row: ['Ana'], output: '' }])).toBeNull();
    expect(fill([{ row: ['Ana López'], output: 'Ana López' }], '')).toBeNull();
    const word = learn([{ row: ['Ana Luz Ruiz', 'x'], output: 'Ruiz x' }])!;
    expect(run(word, ['Eva Gil', ''])).toBeNull();
  });
});
