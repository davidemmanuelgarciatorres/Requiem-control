// Datos FICTICIOS para pruebas de interfaz.
import { vi } from 'vitest';

export const META = {
  states: [
    { code: '09', name: 'Ciudad de México', iso: 'MX-CMX' },
    { code: '14', name: 'Jalisco', iso: 'MX-JAL' },
  ],
  report_categories: { amenaza: 'Amenazas', extorsion: 'Extorsiones', desaparicion: 'Desapariciones' },
  urgency: { baja: 'Baja', media: 'Media', alta: 'Alta', critica: 'Crítica — peligro inmediato (llame al 911)' },
  report_status: { informacion_inicial: 'Información inicial', cerrada: 'Cerrado' },
  indicators: { homicidios: 'Homicidios dolosos', robos: 'Robos' },
  risk_levels: {
    bajo: { label: 'Riesgo estadístico bajo', meaning: 'NO significa que el lugar sea seguro.' },
    moderado: { label: 'Riesgo estadístico moderado', meaning: 'Entre 0.75 y 1.5.' },
    elevado: { label: 'Riesgo estadístico elevado', meaning: 'Mayor a 1.5.' },
    insuficiente: { label: 'Información insuficiente', meaning: 'Faltan datos.' },
  },
  alert_kinds: { seguridad: 'Seguridad pública' },
  dataset: { is_demo: true, sources: [{ name: 'DATOS FICTICIOS DE DEMOSTRACIÓN' }], updated_at: '2026-01-01', available_sources: [], latest_period: '2025-12' },
  limits: { max_upload_mb: 20, max_files_per_report: 5 },
};

export function json(body, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }));
}

/** Simula la API: routes = { 'GET /api/x': body | (req) => [status, body] } */
export function mockApi(routes) {
  const calls = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation((url, opts = {}) => {
    const method = opts.method || 'GET';
    const path = String(url).replace(/^https?:\/\/[^/]+/, '');
    calls.push({ method, path, opts });
    const key = Object.keys(routes).find((k) => {
      const [m, p] = k.split(' ');
      return m === method && (p === path || (p.endsWith('*') && path.startsWith(p.slice(0, -1))));
    });
    if (!key) return json({ detail: 'no encontrado' }, 404);
    const r = routes[key];
    if (typeof r === 'function') {
      const [status, body] = r(opts);
      return json(body, status);
    }
    return json(r);
  });
  return calls;
}
