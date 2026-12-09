// Cliente de la API. En modo estático (GitHub/Cloudflare Pages, sin servidor) lee JSON exportados
// por scripts/export_static.py y desactiva las funciones que necesitan servidor.

export const STATIC_MODE = import.meta.env.VITE_STATIC_MODE === 'true';
const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(status, detail) {
    super(typeof detail === 'string' ? detail : detail?.message || 'Error de la solicitud');
    this.status = status;
    this.detail = detail;
  }

  /** Errores por campo: { campo: mensaje } */
  get fieldErrors() {
    const list = Array.isArray(this.detail) ? this.detail : [];
    return Object.fromEntries(list.filter((e) => e.field).map((e) => [e.field, e.message]));
  }
}

export class ServerRequiredError extends ApiError {
  constructor() {
    super(503, 'Esta función requiere el servidor de MÉXICO VIGILA. La versión pública estática solo permite consultar.');
  }
}

/** Traduce rutas de la API a archivos estáticos exportados. */
export function staticPath(path) {
  const [p, query = ''] = path.split('?');
  const qs = new URLSearchParams(query);
  const simple = {
    '/api/meta': 'meta.json',
    '/api/directory': 'directory.json',
    '/api/stats/summary': 'stats-summary.json',
    '/api/alerts': 'alerts.json',
    '/api/verifications': 'verifications.json',
    '/api/documents': 'documents.json',
    '/api/transparency/facets': 'transparency-facets.json',
    '/api/transparency/records': 'transparency-records.json',
    '/api/reports/aggregate': 'reports-aggregate.json',
    '/api/health': 'health.json',
  };
  if (simple[p]) return simple[p];
  if (p === '/api/stats/risk') {
    const inds = (qs.get('indicators') || 'homicidios').split(',').sort().join('+');
    return `risk/${inds}.json`;
  }
  let m = p.match(/^\/api\/verifications\/([\w-]+)$/);
  if (m) return `verifications/${m[1]}.json`;
  m = p.match(/^\/api\/stats\/series\/(\d{2})$/);
  if (m) return `series/${m[1]}-${qs.get('indicator') || 'homicidios'}.json`;
  return null;
}

function authHeader() {
  const token = sessionStorage.getItem('mv_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function parse(res) {
  const type = res.headers.get('content-type') || '';
  const body = type.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) {
    if (res.status === 401 && sessionStorage.getItem('mv_token')) sessionStorage.removeItem('mv_token');
    throw new ApiError(res.status, body?.detail ?? body);
  }
  return body;
}

export async function apiGet(path, { auth = false } = {}) {
  if (STATIC_MODE) {
    const file = staticPath(path);
    if (!file || auth) throw new ServerRequiredError();
    const res = await fetch(`./static-api/${file}`);
    if (!res.ok) throw new ApiError(res.status, 'Dato no disponible en la versión estática');
    return res.json();
  }
  const res = await fetch(API_BASE + path, { headers: auth ? authHeader() : {} });
  return parse(res);
}

export async function apiSend(path, { method = 'POST', json, form, auth = false } = {}) {
  if (STATIC_MODE) throw new ServerRequiredError();
  const headers = auth ? authHeader() : {};
  let body;
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(json);
  } else if (form) {
    body = form; // el navegador define el multipart boundary
  }
  const res = await fetch(API_BASE + path, { method, headers, body });
  return parse(res);
}

export async function apiDownload(path) {
  if (STATIC_MODE) throw new ServerRequiredError();
  const res = await fetch(API_BASE + path, { headers: authHeader() });
  if (!res.ok) throw new ApiError(res.status, 'No se pudo descargar');
  return res.blob();
}
