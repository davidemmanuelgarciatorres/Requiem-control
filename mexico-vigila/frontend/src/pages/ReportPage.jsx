import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiSend, ApiError, STATIC_MODE } from '../api/client';
import QuickExit from '../components/QuickExit';
import { ErrorState, Loading } from '../components/States';
import { useMeta } from '../lib/meta';
import { isUrgent, personalDataHints, todayISO, validateReport, DESCRIPTION_MAX } from '../lib/validation';

const EMPTY = {
  state_code: '',
  municipality: '',
  locality: '',
  incident_date: '',
  category: '',
  description: '',
  urgency: '',
  victims_at_risk: false,
  acknowledgement: false,
  files: [],
};

function Field({ id, label, hint, error, children }) {
  return (
    <div className={`field ${error ? 'invalid' : ''}`}>
      <label htmlFor={id}>{label}</label>
      {hint && (
        <span className="hint" id={`${id}-hint`}>
          {hint}
        </span>
      )}
      {children}
      {error && (
        <span className="error" id={`${id}-error`} role="alert">
          {error}
        </span>
      )}
    </div>
  );
}

export function Receipt({ result, onNew }) {
  return (
    <section className="card stack" aria-labelledby="h-recibo">
      <h1 id="h-recibo">Registro recibido</h1>
      {result.emergency && (
        <div className="notice danger" role="alert">
          <strong>{result.emergency}</strong>{' '}
          <a href="tel:911" className="btn danger" style={{ marginLeft: '0.5rem' }}>
            Llamar al 911
          </a>
        </div>
      )}
      <div>
        <p className="label">Su código de seguimiento (guárdelo en un lugar seguro; no se mostrará de nuevo):</p>
        <div className="code-box" data-testid="followup-code">
          {result.followup_code}
        </div>
        <p className="hint">Referencia: {result.public_ref}. Con el código puede consultar el estado en «Consultar un reporte». Nadie del equipo le pedirá este código.</p>
      </div>
      <div className="notice warning">
        <strong>Importante:</strong> {result.notice}
      </div>
      <div className="notice info">{result.safety}</div>
      {result.warnings?.length > 0 && (
        <div className="notice warning">
          {result.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </div>
      )}
      <div className="btn-row">
        <Link className="btn primary" to="/directorio">
          Ver dónde presentar una denuncia formal
        </Link>
        <Link className="btn" to="/seguimiento">
          Consultar estado
        </Link>
        <button type="button" className="btn ghost" onClick={onNew}>
          Nuevo registro
        </button>
      </div>
    </section>
  );
}

export default function ReportPage() {
  const meta = useMeta();
  const [values, setValues] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [serverError, setServerError] = useState(null);
  const [result, setResult] = useState(null);

  const catalogs = useMemo(() => {
    const m = meta.data;
    if (!m) return {};
    return {
      states: Object.fromEntries(m.states.map((s) => [s.code, s.name])),
      categories: m.report_categories,
      urgency: m.urgency,
      maxFiles: m.limits.max_files_per_report,
      maxMb: m.limits.max_upload_mb,
    };
  }, [meta.data]);

  if (meta.loading) return <Loading />;
  if (meta.error) return <ErrorState error={meta.error} onRetry={meta.reload} />;
  if (result) return <Receipt result={result} onNew={() => { setResult(null); setValues(EMPTY); }} />;

  const set = (k) => (e) => {
    const v = e.target.type === 'checkbox' ? e.target.checked : e.target.type === 'file' ? Array.from(e.target.files) : e.target.value;
    setValues((s) => ({ ...s, [k]: v }));
    if (errors[k]) setErrors((s) => ({ ...s, [k]: undefined }));
  };
  const hints = personalDataHints(values.description);
  const hasVideo = values.files.some((f) => f.type.startsWith('video/'));
  const describedBy = (id, hint = true) => [hint && `${id}-hint`, errors[id] && `${id}-error`].filter(Boolean).join(' ') || undefined;

  async function onSubmit(e) {
    e.preventDefault();
    setServerError(null);
    const found = validateReport(values, catalogs);
    setErrors(found);
    if (Object.keys(found).length) {
      document.getElementById(Object.keys(found)[0])?.focus();
      return;
    }
    const form = new FormData();
    for (const [k, v] of Object.entries(values)) {
      if (k === 'files') v.forEach((f) => form.append('files', f));
      else if (typeof v === 'boolean') form.append(k, v ? 'true' : 'false');
      else if (v) form.append(k, v.trim ? v.trim() : v);
    }
    setSubmitting(true);
    try {
      setResult(await apiSend('/api/reports', { form }));
      window.scrollTo?.(0, 0);
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors);
      setServerError(err);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="grid grid-2" style={{ alignItems: 'start' }}>
      <section className="stack">
        <div className="row">
          <h1 style={{ margin: 0 }}>Comunicar una señal de peligro</h1>
          <span className="spacer" />
          <QuickExit />
        </div>
        <div className="notice danger">
          <strong>Si alguien está en peligro en este momento, llame al 911.</strong> Este formulario no atiende emergencias
          ni envía patrullas.
        </div>
        <div className="card">
          <h2>Antes de empezar</h2>
          <ul>
            <li>
              <strong>No necesita pruebas.</strong> Puede registrar una preocupación o una señal inicial; el equipo la distingue de
              un hecho comprobado.
            </li>
            <li>
              <strong>Es anónimo.</strong> No pedimos nombre, teléfono ni correo, y no guardamos su dirección IP.
            </li>
            <li>
              <strong>No es una denuncia formal.</strong> Para que una autoridad investigue, acuda al Ministerio Público o llame
              al 089 (anónimo). <Link to="/directorio">Ver directorio</Link>.
            </li>
            <li>
              <strong>Nada se publica.</strong> Su registro solo lo ve el equipo de moderación, cifrado.
            </li>
            <li>
              <strong>No investigue por su cuenta.</strong> No siga, vigile ni confronte a nadie para obtener datos.
            </li>
          </ul>
        </div>
      </section>

      <form className="card" onSubmit={onSubmit} noValidate aria-label="Formulario de reporte ciudadano">
        {STATIC_MODE && <div className="notice warning">Esta versión no tiene servidor: el registro no está disponible.</div>}
        <div className="grid grid-2" style={{ gap: '0 1rem' }}>
          <Field id="state_code" label="Estado *" error={errors.state_code}>
            <select id="state_code" value={values.state_code} onChange={set('state_code')} aria-invalid={!!errors.state_code} aria-describedby={describedBy('state_code', false)}>
              <option value="">Seleccione…</option>
              {meta.data.states.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name}
                </option>
              ))}
            </select>
          </Field>
          <Field id="municipality" label="Municipio o alcaldía" error={errors.municipality}>
            <input id="municipality" type="text" value={values.municipality} onChange={set('municipality')} maxLength={120} autoComplete="off" aria-describedby={describedBy('municipality', false)} />
          </Field>
        </div>
        <Field id="locality" label="Localidad aproximada" hint="Colonia, comunidad o referencia general. No escriba domicilios exactos de víctimas o de quien reporta." error={errors.locality}>
          <input id="locality" type="text" value={values.locality} onChange={set('locality')} maxLength={200} autoComplete="off" aria-describedby={describedBy('locality')} />
        </Field>
        <div className="grid grid-2" style={{ gap: '0 1rem' }}>
          <Field id="incident_date" label="Fecha (aproximada) *" error={errors.incident_date}>
            <input id="incident_date" type="date" max={todayISO()} min="1990-01-01" value={values.incident_date} onChange={set('incident_date')} aria-invalid={!!errors.incident_date} aria-describedby={describedBy('incident_date', false)} />
          </Field>
          <Field id="category" label="Tipo de incidente *" error={errors.category}>
            <select id="category" value={values.category} onChange={set('category')} aria-invalid={!!errors.category} aria-describedby={describedBy('category', false)}>
              <option value="">Seleccione…</option>
              {Object.entries(meta.data.report_categories).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field id="description" label="¿Qué ocurrió o qué le preocupa? *" hint="Describa hechos y señales: qué, cuándo y dónde. Evite nombres, teléfonos o datos que identifiquen a personas si no son necesarios." error={errors.description}>
          <textarea id="description" value={values.description} onChange={set('description')} maxLength={DESCRIPTION_MAX} aria-invalid={!!errors.description} aria-describedby={describedBy('description')} />
          <span className="hint" aria-live="polite">
            {values.description.length} / {DESCRIPTION_MAX}
          </span>
          {hints.length > 0 && (
            <span className="notice warning" role="status">
              Su texto parece incluir {hints.join(', ')}. Si no es indispensable, considere quitarlo para proteger a las personas.
            </span>
          )}
        </Field>
        <fieldset aria-describedby={errors.urgency ? 'urgency-error' : undefined}>
          <legend>Nivel de urgencia *</legend>
          <div className="radio-grid">
            {Object.entries(meta.data.urgency).map(([k, v]) => (
              <label className="radio-card" key={k}>
                <input type="radio" name="urgency" id={k === 'baja' ? 'urgency' : undefined} value={k} checked={values.urgency === k} onChange={set('urgency')} />
                <span>{v}</span>
              </label>
            ))}
          </div>
          {errors.urgency && (
            <span className="error" id="urgency-error" role="alert">
              {errors.urgency}
            </span>
          )}
        </fieldset>
        <div className="field">
          <label className="check" htmlFor="victims_at_risk">
            <input id="victims_at_risk" type="checkbox" checked={values.victims_at_risk} onChange={set('victims_at_risk')} />
            <span>Hay personas que podrían estar en riesgo (incluidos menores).</span>
          </label>
        </div>
        {isUrgent(values) && (
          <div className="notice danger" role="alert" data-testid="urgent-notice">
            <strong>Si el peligro es inmediato, llame al 911 ahora.</strong> Este registro no llega a una autoridad de forma
            automática. <a href="tel:911">Llamar al 911</a>
          </div>
        )}
        <Field id="files" label="Evidencias (opcional)" hint={`Hasta ${catalogs.maxFiles} archivos de ${catalogs.maxMb} MB: fotos (JPG, PNG, WEBP), PDF o video (MP4, MOV, WEBM). A las fotos y PDF se les quitan los metadatos, como la ubicación.`} error={errors.files}>
          <input id="files" type="file" multiple accept="image/jpeg,image/png,image/webp,application/pdf,video/mp4,video/quicktime,video/webm" onChange={set('files')} aria-describedby={describedBy('files')} />
          {hasVideo && (
            <span className="notice warning" role="status">
              Los videos pueden contener su ubicación y no podemos borrarla automáticamente. Si es posible, compártalo sin ubicación.
            </span>
          )}
          <span className="hint">No ponga en riesgo su seguridad para obtener evidencias.</span>
        </Field>
        <div className={`field ${errors.acknowledgement ? 'invalid' : ''}`}>
          <label className="check" htmlFor="acknowledgement">
            <input id="acknowledgement" type="checkbox" checked={values.acknowledgement} onChange={set('acknowledgement')} aria-describedby={errors.acknowledgement ? 'acknowledgement-error' : undefined} />
            <span>
              Entiendo que este registro <strong>no es una denuncia formal</strong>, que no acusa a nadie y que no debo investigar
              ni confrontar a personas por mi cuenta. *
            </span>
          </label>
          {errors.acknowledgement && (
            <span className="error" id="acknowledgement-error" role="alert">
              {errors.acknowledgement}
            </span>
          )}
        </div>
        {serverError && !Object.keys(errors).some((k) => errors[k]) && <ErrorState error={serverError} />}
        <button className="btn primary" type="submit" disabled={submitting || STATIC_MODE} style={{ width: '100%' }}>
          {submitting ? 'Enviando de forma cifrada…' : 'Enviar registro anónimo'}
        </button>
      </form>
    </div>
  );
}
