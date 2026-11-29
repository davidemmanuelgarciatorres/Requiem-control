import { useState } from 'react';
import { Copy, Landmark } from 'lucide-react';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { api } from '../../lib/api';
import { formatCurrency, formatDate, interpolate } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';

type Req = { id: string; months: number; amount_cents: number; currency: string; reference: string; status: 'pending' | 'confirmed' | 'cancelled'; created_at: string };
type TransferStatus = {
  available: boolean; bank: { bank: string; holder: string; clabe: string } | null; currency: string; paid_until: string | null;
  options: { months: number; amount_cents: number; discount_pct: number }[]; requests: Req[];
};

function CopyValue({ label, value }: { label: string; value: string }) {
  const { t } = usePreferences();
  const [copied, setCopied] = useState(false);
  return (
    <div className="rc-copy">
      <dt>{label}</dt>
      <dd>
        <code>{value}</code>
        <button type="button" className="rc-link" aria-label={`${t.pay.copy}: ${label}`}
          onClick={() => void navigator.clipboard?.writeText(value).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}>
          <Copy size={13} aria-hidden="true" /> {copied ? t.pay.copied : t.pay.copy}
        </button>
      </dd>
    </div>
  );
}

/** Pago de Premium por transferencia (SPEI): referencia única; se activa cuando se confirma el depósito. */
export function TransferPay() {
  const { t, lang } = usePreferences();
  const p = t.pay;
  const { session, can } = useAuth();
  const res = useApiResource<TransferStatus>(can('billing.read') ? '/billing/transfer' : null, session?.active_organization?.id);
  const [months, setMonths] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const d = res.data;
  if (!d || !d.available || !d.bank) return null;
  const pending = d.requests.find((r) => r.status === 'pending');
  const money = (c: number) => formatCurrency(c / 100, lang, d.currency);

  const request = async () => {
    setBusy(true);
    setError(null);
    try {
      await api('/billing/transfer', { method: 'POST', body: { months } });
      res.reload();
    } catch (e) {
      setError(errorMessage(t, e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rc-transfer" aria-label={p.title}>
      <h3 className="rc-field__label rc-inline-icon"><Landmark size={15} aria-hidden="true" />{p.title}</h3>
      {d.paid_until && <p className="rc-list__meta">{interpolate(p.paidUntil, { date: formatDate(new Date(d.paid_until), lang, { dateStyle: 'long' }) })}</p>}
      {pending ? (
        <div className="rc-notice" role="status">
          <div>
            <p><strong>{interpolate(p.pendingTitle, { amount: money(pending.amount_cents), months: pending.months })}</strong></p>
            <dl className="rc-copy-list">
              <CopyValue label={p.bank} value={d.bank.bank} />
              <CopyValue label={p.holder} value={d.bank.holder} />
              <CopyValue label="CLABE" value={d.bank.clabe} />
              <CopyValue label={p.amount} value={(pending.amount_cents / 100).toFixed(2)} />
              <CopyValue label={p.reference} value={pending.reference} />
            </dl>
            <p className="rc-list__meta">{p.pendingHint}</p>
          </div>
        </div>
      ) : (
        <p className="rc-list__meta">{p.intro}</p>
      )}
      {can('billing.manage') && (
        <div className="rc-row rc-wrap">
          <div className="rc-chips" role="group" aria-label={p.months}>
            {d.options.map((o) => (
              <button key={o.months} type="button" className="rc-chip" aria-pressed={months === o.months} onClick={() => setMonths(o.months)}>
                {interpolate(p.option, { months: o.months, amount: money(o.amount_cents) })}{o.discount_pct ? ` · −${o.discount_pct}%` : ''}
              </button>
            ))}
          </div>
          <Button size="sm" variant={pending ? 'ghost' : 'primary'} loading={busy} onClick={() => void request()}>{pending ? p.change : p.payTransfer}</Button>
        </div>
      )}
      {d.requests.some((r) => r.status !== 'pending') && (
        <ul className="rc-list">
          {d.requests.filter((r) => r.status !== 'pending').slice(0, 3).map((r) => (
            <li key={r.id} className="rc-list__item">
              <span className="rc-list__meta">{formatDate(new Date(r.created_at), lang, { dateStyle: 'medium' })} · {r.reference} · {money(r.amount_cents)}</span>
              <Badge tone={r.status === 'confirmed' ? 'success' : 'outline'}>{p.status[r.status]}</Badge>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="rc-form__error" role="alert">{error}</p>}
    </section>
  );
}
