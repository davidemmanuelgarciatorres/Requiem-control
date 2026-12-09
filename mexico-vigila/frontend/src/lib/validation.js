// Validación del formulario de reporte (espejo de las reglas del servidor, que siempre vuelve a validar).

export const DESCRIPTION_MIN = 20;
export const DESCRIPTION_MAX = 5000;
export const ALLOWED_EVIDENCE = ['image/jpeg', 'image/png', 'image/webp', 'application/pdf', 'video/mp4', 'video/quicktime', 'video/webm'];

export function todayISO(now = new Date()) {
  const tz = now.getTimezoneOffset() * 60000;
  return new Date(now - tz).toISOString().slice(0, 10);
}

export function validateReport(values, { states = {}, categories = {}, urgency = {}, maxFiles = 5, maxMb = 20 } = {}, now = new Date()) {
  const e = {};
  if (!values.state_code || (Object.keys(states).length && !states[values.state_code])) e.state_code = 'Seleccione un estado.';
  if (!values.category || (Object.keys(categories).length && !categories[values.category])) e.category = 'Seleccione el tipo de incidente.';
  if (!values.urgency || (Object.keys(urgency).length && !urgency[values.urgency])) e.urgency = 'Seleccione el nivel de urgencia.';
  if (!values.incident_date) e.incident_date = 'Indique la fecha (puede ser aproximada).';
  else if (values.incident_date > todayISO(now)) e.incident_date = 'La fecha no puede ser futura.';
  else if (values.incident_date < '1990-01-01') e.incident_date = 'Fecha fuera de rango.';
  const d = (values.description || '').trim();
  if (d.length < DESCRIPTION_MIN) e.description = `Describa lo ocurrido en al menos ${DESCRIPTION_MIN} caracteres.`;
  else if (d.length > DESCRIPTION_MAX) e.description = `Máximo ${DESCRIPTION_MAX} caracteres.`;
  if ((values.municipality || '').length > 120) e.municipality = 'Máximo 120 caracteres.';
  if ((values.locality || '').length > 200) e.locality = 'Máximo 200 caracteres.';
  const files = values.files || [];
  if (files.length > maxFiles) e.files = `Máximo ${maxFiles} archivos.`;
  else if (files.some((f) => f.size > maxMb * 1024 * 1024)) e.files = `Cada archivo debe pesar menos de ${maxMb} MB.`;
  else if (files.some((f) => f.type && !ALLOWED_EVIDENCE.includes(f.type))) e.files = 'Formato no permitido. Use JPG, PNG, WEBP, PDF, MP4, MOV o WEBM.';
  if (!values.acknowledgement) e.acknowledgement = 'Debe confirmar que entiende que esto no es una denuncia formal.';
  return e;
}

const PATTERNS = {
  telefono: /(?<!\d)(?:\+?52[\s-]?)?(?:\d[\s-]?){10}(?!\d)/,
  correo: /[\w.+-]+@[\w-]+\.[\w.]+/,
  curp: /\b[A-Z][AEIOUX][A-Z]{2}\d{6}[HM][A-Z]{5}[A-Z0-9]\d\b/i,
};

/** Advierte (sin bloquear) cuando el texto parece contener datos personales. */
export function personalDataHints(text) {
  const hints = [];
  if (PATTERNS.telefono.test(text)) hints.push('un número telefónico');
  if (PATTERNS.correo.test(text)) hints.push('un correo electrónico');
  if (PATTERNS.curp.test(text)) hints.push('una CURP');
  return hints;
}

export function isUrgent(values) {
  return values.urgency === 'critica' || values.urgency === 'alta' || values.victims_at_risk === true;
}
