import { describe, expect, it } from 'vitest';
import { ApiError, staticPath } from '../api/client';
import { RISK_STYLE, riskStyle } from '../lib/risk';
import { buildRiskQuery } from '../pages/MapPage';

describe('modo estático', () => {
  it('traduce rutas a archivos exportados', () => {
    expect(staticPath('/api/meta')).toBe('meta.json');
    expect(staticPath('/api/stats/risk?indicators=robos,homicidios')).toBe('risk/homicidios+robos.json');
    expect(staticPath('/api/verifications/demo-1')).toBe('verifications/demo-1.json');
    expect(staticPath('/api/stats/series/09?indicator=robos')).toBe('series/09-robos.json');
    expect(staticPath('/api/staff/reports')).toBeNull();
  });
});

describe('errores', () => {
  it('expone errores por campo', () => {
    const e = new ApiError(422, [{ field: 'state_code', message: 'Estado no válido' }]);
    expect(e.fieldErrors).toEqual({ state_code: 'Estado no válido' });
  });
});

describe('mapa', () => {
  it('no usa verde para «bajo» (no sugerir seguridad)', () => {
    expect(RISK_STYLE.bajo.fill.toLowerCase()).not.toMatch(/^#(10b981|34d399|0f0|00ff00)/);
    expect(riskStyle('desconocido').fillColor).toBe(RISK_STYLE.insuficiente.fill);
  });
  it('construye la consulta con filtros', () => {
    expect(buildRiskQuery({ indicators: ['robos', 'homicidios'], end: '2025-06', months: 6, source: 'SESNSP' })).toBe(
      '/api/stats/risk?indicators=homicidios%2Crobos&end=2025-06&months=6&source=SESNSP',
    );
  });
});
