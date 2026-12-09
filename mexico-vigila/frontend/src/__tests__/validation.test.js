import { describe, expect, it } from 'vitest';
import { isUrgent, personalDataHints, validateReport } from '../lib/validation';

const NOW = new Date('2026-12-09T12:00:00');
const OK = {
  state_code: '14',
  incident_date: '2026-11-01',
  category: 'extorsion',
  description: 'Texto ficticio suficientemente largo para la prueba.',
  urgency: 'media',
  acknowledgement: true,
  files: [],
};
const CAT = { states: { 14: 'Jalisco' }, categories: { extorsion: 'Extorsiones' }, urgency: { media: 'Media' } };

describe('validateReport', () => {
  it('acepta un reporte válido sin evidencias (no se exigen pruebas)', () => {
    expect(validateReport(OK, CAT, NOW)).toEqual({});
  });
  it('exige campos obligatorios', () => {
    const e = validateReport({ files: [] }, CAT, NOW);
    expect(Object.keys(e).sort()).toEqual(['acknowledgement', 'category', 'description', 'incident_date', 'state_code', 'urgency'].sort());
  });
  it('rechaza fechas futuras, catálogos inválidos y textos cortos', () => {
    expect(validateReport({ ...OK, incident_date: '2027-01-01' }, CAT, NOW).incident_date).toMatch(/futura/);
    expect(validateReport({ ...OK, state_code: '99' }, CAT, NOW).state_code).toBeTruthy();
    expect(validateReport({ ...OK, description: 'corto' }, CAT, NOW).description).toBeTruthy();
  });
  it('valida archivos: número, tamaño y tipo', () => {
    const f = (type, size = 10) => ({ type, size });
    expect(validateReport({ ...OK, files: Array(6).fill(f('image/png')) }, CAT, NOW).files).toMatch(/Máximo/);
    expect(validateReport({ ...OK, files: [f('image/png', 30 * 1024 * 1024)] }, CAT, NOW).files).toMatch(/MB/);
    expect(validateReport({ ...OK, files: [f('application/x-msdownload')] }, CAT, NOW).files).toMatch(/Formato/);
  });
  it('exige reconocer que no es denuncia formal', () => {
    expect(validateReport({ ...OK, acknowledgement: false }, CAT, NOW).acknowledgement).toMatch(/denuncia formal/);
  });
});

describe('datos personales y urgencia', () => {
  it('detecta teléfonos y correos', () => {
    expect(personalDataHints('llámale al 33 1234 5678')).toEqual(['un número telefónico']);
    expect(personalDataHints('correo ficticio@example.org')).toEqual(['un correo electrónico']);
    expect(personalDataHints('nada que ver')).toEqual([]);
  });
  it('marca urgencia alta, crítica o personas en riesgo', () => {
    expect(isUrgent({ urgency: 'critica' })).toBe(true);
    expect(isUrgent({ urgency: 'baja', victims_at_risk: true })).toBe(true);
    expect(isUrgent({ urgency: 'baja', victims_at_risk: false })).toBe(false);
  });
});
