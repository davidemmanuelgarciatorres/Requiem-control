import { useState, type FormEvent } from 'react';
import { Send } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { Button } from '../../components/ui/Button';
import { api, ApiError } from '../../lib/api';
import { useCapabilities } from '../../lib/capabilities';
import { errorMessage } from '../auth/errors';
import { Field } from '../auth/Field';

/** Contacto y soporte (público). El campo «website» está oculto: solo los bots lo llenan. */
export function ContactForm() {
  const { t } = usePreferences();
  const c = t.contact;
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const caps = useCapabilities();
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(e.currentTarget).entries());
    setBusy(true);
    setError(null);
    try {
      await api('/contact', { method: 'POST', body: d });
      setSent(true);
    } catch (err) {
      setError(err instanceof ApiError && err.code === 'contact.not_configured' ? c.unavailable : errorMessage(t, err));
    } finally {
      setBusy(false);
    }
  };
  if (sent) return <p className="rc-form__ok" role="status">{c.sent}</p>;
  // Si el servidor no puede entregar el mensaje, no se pide escribirlo.
  if (caps?.contact === false) return <p className="rc-list__meta" role="note">{c.unavailable}</p>;
  return (
    <form className="rc-form rc-contact" onSubmit={(e) => void submit(e)} aria-label={c.title}>
      <Field label={c.name} name="name" autoComplete="name" required maxLength={120} />
      <Field label={t.auth.email} name="email" type="email" autoComplete="email" required maxLength={254} />
      <div className="rc-field">
        <label className="rc-field__label" htmlFor="contact-topic">{c.topic}</label>
        <select id="contact-topic" name="topic" className="rc-select" defaultValue="sales">
          {Object.entries(c.topics).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      <div className="rc-field">
        <label className="rc-field__label" htmlFor="contact-msg">{c.message}</label>
        <textarea id="contact-msg" name="message" className="rc-input rc-textarea" required minLength={5} maxLength={3000} rows={4} />
      </div>
      <div className="rc-hp" aria-hidden="true">
        <label htmlFor="contact-website">Website</label>
        <input id="contact-website" name="website" tabIndex={-1} autoComplete="off" />
      </div>
      {error && <p className="rc-form__error" role="alert">{error}</p>}
      <Button type="submit" variant="primary" icon={<Send size={15} />} loading={busy}>{c.send}</Button>
    </form>
  );
}
