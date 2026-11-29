import { useId, useState, type FormEvent } from 'react';
import { FileText, Save } from 'lucide-react';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { api, ApiError } from '../../lib/api';
import { formatCurrency, formatDate } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';

type Profile = { rfc: string; legal_name: string; tax_system: string; zip: string; cfdi_use: string; email: string };
type FiscalInfo = { enabled: boolean; profile: Profile | null; tax_systems: Record<string, string>; cfdi_uses: Record<string, string> };
export type InvoiceRow = {
  id: string; reference: string | null; status: 'pending' | 'issued' | 'failed'; sat_uuid: string | null; series: string | null;
  folio: string | null; total_cents: number; currency: string; livemode: boolean; created_at: string | null; issued_at: string | null;
};

const EMPTY: Profile = { rfc: '', legal_name: '', tax_system: '', zip: '', cfdi_use: 'G03', email: '' };

/** Datos fiscales y facturas (CFDI). Solo aparece si el servidor tiene configurada la facturación. */
export function InvoicingSection() {
  const { t, lang } = usePreferences();
  const f = t.invoicing;
  const { session, can } = useAuth();
  const org = session?.active_organization?.id;
  const info = useApiResource<FiscalInfo>(can('billing.read') ? '/billing/fiscal-profile' : null, org);
  const invoices = useApiResource<InvoiceRow[]>(info.data?.enabled ? '/billing/invoices' : null, org);
  const id = useId();
  const [draft, setDraft] = useState<Profile | null>(null);
  // Lo que devolvió el servidor al guardar (ya normalizado); sin recargar, para no perder el aviso.
  const [saved, setSaved] = useState<Profile | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const d = info.data;
  if (!d?.enabled) return null;
  const editable = can('billing.manage');
  const form = draft ?? saved ?? d.profile ?? EMPTY;
  const set = (patch: Partial<Profile>) => setDraft({ ...form, ...patch });

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const out = await api<{ profile: Profile }>('/billing/fiscal-profile', { method: 'PUT', body: form });
      setSaved(out.profile);
      setDraft(null);
      setMsg({ ok: true, text: f.saved });
    } catch (err) {
      const known = err instanceof ApiError ? (f.errors as Record<string, string>)[err.code] : undefined;
      setMsg({ ok: false, text: known ?? errorMessage(t, err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rc-transfer" aria-label={f.title}>
      <h3 className="rc-field__label rc-inline-icon"><FileText size={15} aria-hidden="true" />{f.title}</h3>
      <p className="rc-list__meta">{f.intro}</p>
      <form className="rc-form rc-fiscal-form" onSubmit={(e) => void save(e)}>
        <label className="rc-field">
          <span className="rc-field__label">{f.rfc}</span>
          <input className="rc-input" value={form.rfc} onChange={(e) => set({ rfc: e.target.value })} required minLength={12} maxLength={16}
            autoComplete="off" autoCapitalize="characters" spellCheck={false} disabled={!editable} />
        </label>
        <div className="rc-field">
          <label className="rc-field__label" htmlFor={`${id}-name`}>{f.legalName}</label>
          <input id={`${id}-name`} className="rc-input" value={form.legal_name} onChange={(e) => set({ legal_name: e.target.value })} required minLength={2}
            maxLength={254} autoComplete="organization" disabled={!editable} aria-describedby={`${id}-name-hint`} />
          <span id={`${id}-name-hint`} className="rc-list__meta">{f.legalNameHint}</span>
        </div>
        <label className="rc-field">
          <span className="rc-field__label">{f.taxSystem}</span>
          <select className="rc-select" value={form.tax_system} onChange={(e) => set({ tax_system: e.target.value })} required disabled={!editable}>
            <option value="">—</option>
            {Object.entries(d.tax_systems).map(([code, name]) => <option key={code} value={code}>{code} · {name}</option>)}
          </select>
        </label>
        <label className="rc-field">
          <span className="rc-field__label">{f.zip}</span>
          <input className="rc-input" value={form.zip} onChange={(e) => set({ zip: e.target.value.replace(/\D/g, '').slice(0, 5) })} required
            inputMode="numeric" pattern="\d{5}" autoComplete="postal-code" disabled={!editable} />
        </label>
        <label className="rc-field">
          <span className="rc-field__label">{f.use}</span>
          <select className="rc-select" value={form.cfdi_use} onChange={(e) => set({ cfdi_use: e.target.value })} disabled={!editable}>
            {Object.entries(d.cfdi_uses).map(([code, name]) => <option key={code} value={code}>{code} · {name}</option>)}
          </select>
        </label>
        <label className="rc-field">
          <span className="rc-field__label">{f.email}</span>
          <input className="rc-input" type="email" value={form.email} onChange={(e) => set({ email: e.target.value })} required maxLength={254}
            autoComplete="email" disabled={!editable} />
        </label>
        {editable && <div><Button type="submit" variant="glass" icon={<Save size={15} />} loading={busy}>{f.save}</Button></div>}
        {msg && <p className={msg.ok ? 'rc-form__ok' : 'rc-form__error'} role={msg.ok ? 'status' : 'alert'}>{msg.text}</p>}
      </form>
      {(invoices.data?.length ?? 0) > 0 && (
        <>
          <h4 className="rc-field__label">{f.listTitle}</h4>
          <ul className="rc-list" aria-label={f.listTitle}>
            {invoices.data?.map((i) => (
              <li key={i.id} className="rc-list__item">
                <div className="rc-list__main">
                  <span className="rc-list__title">{i.series ?? ''}{i.folio ?? ''} · {formatCurrency(i.total_cents / 100, lang, i.currency)}</span>
                  <span className="rc-list__meta">
                    {i.issued_at ? formatDate(new Date(i.issued_at), lang, { dateStyle: 'medium' }) : ''}{i.reference ? ` · ${i.reference}` : ''}
                    {i.sat_uuid ? ` · ${f.uuid} ${i.sat_uuid}` : ''}
                  </span>
                </div>
                <Badge tone={i.status === 'issued' ? (i.livemode ? 'success' : 'warning') : 'outline'}>
                  {i.status === 'issued' && !i.livemode ? f.testInvoice : f.status[i.status]}
                </Badge>
                {i.status === 'issued' && (
                  <span className="rc-row">
                    <a className="rc-btn rc-btn--ghost rc-btn--sm" href={`/api/billing/invoices/${i.id}/pdf`} download>PDF</a>
                    <a className="rc-btn rc-btn--ghost rc-btn--sm" href={`/api/billing/invoices/${i.id}/xml`} download>XML</a>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
