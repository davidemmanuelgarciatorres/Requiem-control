import { useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, Circle, LifeBuoy } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { DailyColumns } from '../../components/charts/DailyColumns';
import { Card } from '../../components/ui/Card';
import { ErrorState, Skeleton } from '../../components/ui/States';
import { api } from '../../lib/api';
import { useCapabilities } from '../../lib/capabilities';
import { formatCurrency, formatDate, formatNumber, interpolate } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';
import { PageHeader } from '../modules/PageHeader';
import { ContactForm } from '../public/ContactForm';

type StepKey = 'verify' | 'profile' | 'data' | 'simulate' | 'team';
const LINKS: Record<StepKey, string> = { verify: '/settings', profile: '/reality', data: '/data', simulate: '/simulations', team: '/settings' };

/** Pasos completados, calculados con datos reales (si una consulta falla, ese paso no se marca). */
function useSteps(): Record<StepKey, boolean> | null {
  const { session } = useAuth();
  const org = session?.active_organization?.id;
  const [done, setDone] = useState<Record<StepKey, boolean> | null>(null);
  useEffect(() => {
    if (!session || !org) return;
    let cancelled = false;
    const safe = <T,>(p: Promise<T>) => p.catch(() => null);
    void Promise.all([
      safe(api<{ profile: Record<string, unknown> }>('/reality/model')),
      safe(api<unknown[]>('/datasets')),
      safe(api<unknown[]>('/simulations')),
      safe(api<{ usage: Record<string, number> }>('/organizations/current/subscription')),
    ]).then(([model, datasets, sims, sub]) => {
      if (cancelled) return;
      setDone({
        verify: session.user.email_verified !== false,
        profile: Boolean(model && Object.keys(model.profile).length > 0),
        data: Boolean(datasets && datasets.length > 0),
        simulate: Boolean(sims && sims.length > 0),
        team: Boolean(sub && (sub.usage.members ?? 0) > 1),
      });
    });
    return () => {
      cancelled = true;
    };
  }, [session, org]);
  return done;
}

export function GettingStarted({ compact = false }: { compact?: boolean }) {
  const { t } = usePreferences();
  const g = t.growth;
  const done = useSteps();
  const caps = useCapabilities();
  if (!done) return compact ? null : <Skeleton height={120} />;
  // «Confirma tu correo» solo cuenta si el servidor envía correos (si no, sería un paso imposible de completar).
  const keys = (Object.keys(g.steps) as StepKey[]).filter((k) => k !== 'verify' || done.verify || caps?.email === true);
  const finished = keys.filter((k) => done[k]).length;
  if (compact && finished === keys.length) return null;
  return (
    <Card className={compact ? 'rc-plan-card' : undefined} aria-label={g.startTitle}
      title={<span className="rc-inline-icon"><LifeBuoy size={16} aria-hidden="true" />{g.startTitle}</span>}
      actions={<Badge tone={finished === keys.length ? 'success' : 'outline'}>{finished} / {keys.length}</Badge>}>
      <ul className="rc-steps-list">
        {keys.map((k) => (
          <li key={k} className={done[k] ? 'is-done' : undefined}>
            {done[k] ? <CheckCircle2 size={16} aria-hidden="true" /> : <Circle size={16} aria-hidden="true" />}
            {done[k] ? <span>{g.steps[k]} <span className="sr-only">({g.done})</span></span> : <Link className="rc-link" to={LINKS[k]}>{g.steps[k]}</Link>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function HelpPage() {
  const { t } = usePreferences();
  const g = t.growth;
  return (
    <>
      <PageHeader eyebrow={t.nav.sectionPlatform} title={g.helpTitle} lead={g.helpLead} />
      <div className="rc-grid rc-grid--2">
        <GettingStarted />
        <Card title={t.contact.title} subtitle={t.contact.lead}><ContactForm /></Card>
        <Card title={g.faqTitle}>
          {g.faq.map((f) => (
            <details key={f.q} className="rc-faq">
              <summary>{f.q}</summary>
              <p className="rc-list__meta">{f.a}</p>
            </details>
          ))}
        </Card>
      </div>
    </>
  );
}

type OrgRow = { id: string; name: string; created_at: string; plan: string | null; status: string | null; members: number; ai_spend_month: number };

/** Panel interno (solo quienes operan la plataforma; el servidor lo verifica en cada petición). */
type PayRow = {
  id: string; organization: string; months: number; amount_cents: number; currency: string; reference: string; status: 'pending' | 'confirmed' | 'cancelled'; created_at: string;
  has_fiscal_profile?: boolean; invoice?: { status: 'pending' | 'issued' | 'failed'; sat_uuid: string | null; error_message: string | null } | null;
};

function PlatformPayments({ onChange }: { onChange: () => void }) {
  const { t, lang } = usePreferences();
  const p = t.pay;
  const res = useApiResource<PayRow[]>('/platform/payments');
  const billing = useApiResource<{ configured: boolean; mode: 'test' | 'live' | null }>('/platform/invoicing');
  const [busy, setBusy] = useState<string | null>(null);
  const [invoiceError, setInvoiceError] = useState<string | null>(null);
  const live = billing.data?.mode === 'live';
  const issue = async (row: PayRow) => {
    const amount = formatCurrency(row.amount_cents / 100, lang, row.currency);
    if (!window.confirm(interpolate(live ? p.invoicePromptLive : p.invoicePromptTest, { amount, org: row.organization }))) return;
    setBusy(row.id);
    setInvoiceError(null);
    try {
      await api(`/platform/payments/${row.id}/invoice`, { method: 'POST' });
    } catch (e) {
      setInvoiceError(errorMessage(t, e));
    } finally {
      setBusy(null);
      res.reload();
    }
  };
  const decide = async (row: PayRow, confirm: boolean) => {
    const amount = formatCurrency(row.amount_cents / 100, lang, row.currency);
    if (confirm && !window.confirm(interpolate(p.confirmPrompt, { amount, reference: row.reference }))) return;
    setBusy(row.id);
    try {
      await api(`/platform/payments/${row.id}`, { method: 'POST', body: { confirm } });
      res.reload();
      onChange();
    } finally {
      setBusy(null);
    }
  };
  return (
    <Card title={p.platformTitle}>
      {res.data?.length === 0 && <p className="rc-list__meta">{p.none}</p>}
      {invoiceError && <p className="rc-form__error" role="alert">{invoiceError}</p>}
      <ul className="rc-list">
        {res.data?.map((r) => (
          <li key={r.id} className="rc-list__item rc-action">
            <div className="rc-list__main">
              <span className="rc-list__title">{r.organization} · <code>{r.reference}</code></span>
              <span className="rc-list__meta">{formatCurrency(r.amount_cents / 100, lang, r.currency)} · {r.months} m · {formatDate(new Date(r.created_at), lang, { dateStyle: 'medium' })}</span>
            </div>
            <Badge tone={r.status === 'confirmed' ? 'success' : r.status === 'pending' ? 'warning' : 'outline'}>{p.status[r.status]}</Badge>
            {r.status === 'pending' && (
              <>
                <Button size="sm" variant="primary" loading={busy === r.id} onClick={() => void decide(r, true)}>{p.confirm}</Button>
                <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void decide(r, false)}>{p.cancel}</Button>
              </>
            )}
            {r.status === 'confirmed' && billing.data?.configured && (
              r.invoice?.status === 'issued' ? (
                <Badge tone={live ? 'success' : 'warning'}>{live ? p.invoiceIssued : p.invoiceIssuedTest}</Badge>
              ) : !r.has_fiscal_profile ? (
                <span className="rc-list__meta">{p.noFiscalData}</span>
              ) : (
                <>
                  {r.invoice?.status === 'failed' && <span className="rc-form__error">{r.invoice.error_message ?? p.invoiceFailed}</span>}
                  <Button size="sm" variant="glass" loading={busy === r.id} disabled={busy !== null && busy !== r.id} onClick={() => void issue(r)}>
                    {r.invoice ? p.invoiceRetry : p.invoiceIssue}
                  </Button>
                </>
              )
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

type Metrics = {
  visits: { day: string; count: number }[]; referrers: { host: string; count: number }[]; signups: { day: string; count: number }[];
  organizations: number; paying: number; trialing: number;
};

/** Los últimos `n` días (UTC, como los cuenta el servidor), del más antiguo al de hoy. */
export function lastDays(n: number, today = new Date()): string[] {
  return Array.from({ length: n }, (_, i) =>
    new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - (n - 1 - i))).toISOString().slice(0, 10));
}

function PlatformMetrics() {
  const { t, lang } = usePreferences();
  const g = t.growth;
  const res = useApiResource<Metrics>('/platform/metrics');
  const days = lastDays(30);
  const byDay = (rows: { day: string; count: number }[]) => {
    const m = new Map(rows.map((r) => [r.day, r.count]));
    return days.map((d) => m.get(d) ?? 0);
  };
  const labels = days.map((d) => formatDate(new Date(`${d}T00:00:00Z`), lang, { day: 'numeric', month: 'short', timeZone: 'UTC' }));
  const num = (v: number) => formatNumber(v, lang);
  const m = res.data;
  const visits = m ? byDay(m.visits) : [];
  const signups = m ? byDay(m.signups) : [];
  const total = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
  return (
    <Card title={<span className="rc-inline-icon"><BarChart3 size={16} aria-hidden="true" />{g.metricsTitle}</span>} subtitle={g.metricsHint}>
      {res.loading && <Skeleton height={160} />}
      {res.error != null && <ErrorState title={errorMessage(t, res.error)} onRetry={res.reload} />}
      {m && (
        <>
          <ul className="rc-metrics" aria-label={g.metricsTitle}>
            {([[g.visits, total(visits)], [g.signups, total(signups)], [g.orgs, m.organizations], [g.premiumActive, m.paying], [g.trialing, m.trialing]] as const).map(([label, value]) => (
              <li key={label} className="rc-stat">
                <span className="rc-stat__value rc-tabular">{num(value)}</span>
                <span className="rc-stat__label">{label}</span>
              </li>
            ))}
          </ul>
          <div className="rc-metrics__charts">
            <DailyColumns title={g.visitsPerDay} labels={labels} values={visits} formatValue={num} dayLabel={g.day} keyHint={g.keyHint} />
            <DailyColumns title={g.signupsPerDay} labels={labels} values={signups} formatValue={num} dayLabel={g.day} keyHint={g.keyHint} />
          </div>
          <h3 className="rc-field__label">{g.referrers}</h3>
          {m.referrers.length === 0 ? <p className="rc-list__meta">{g.noReferrers}</p> : (
            <ul className="rc-list" aria-label={g.referrers}>
              {m.referrers.map((r) => (
                <li key={r.host} className="rc-list__item">
                  <span className="rc-list__title">{r.host}</span>
                  <span className="rc-tabular">{num(r.count)}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Card>
  );
}

/** Organizaciones por consulta en el panel (el servidor admite hasta 500). */
const ORG_LIMIT = 100;

export function PlatformPage() {
  const { t, lang } = usePreferences();
  const g = t.growth;
  // Con miles de organizaciones no se bajan todas: las más recientes, y la búsqueda las encuentra por nombre.
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  useEffect(() => {
    const h = setTimeout(() => setQuery(search.trim()), 300);
    return () => clearTimeout(h);
  }, [search]);
  const res = useApiResource<OrgRow[]>(`/platform/organizations?limit=${ORG_LIMIT}${query ? `&q=${encodeURIComponent(query)}` : ''}`);
  const [busy, setBusy] = useState<string | null>(null);
  const setPlan = async (id: string, plan: 'free' | 'premium') => {
    setBusy(id);
    try {
      await api(`/platform/organizations/${id}/plan`, { method: 'POST', body: { plan } });
      res.reload();
    } finally {
      setBusy(null);
    }
  };
  return (
    <>
      <PageHeader eyebrow={t.nav.sectionPlatform} title={g.platformTitle} lead={g.platformLead} />
      <PlatformMetrics />
      <PlatformPayments onChange={res.reload} />
      <Card title={g.orgs}>
        <label className="rc-field">
          <span className="rc-field__label">{g.orgSearch}</span>
          <input className="rc-input" type="search" value={search} maxLength={100} onChange={(e) => setSearch(e.target.value)} />
        </label>
        {res.data && res.data.length >= ORG_LIMIT && <p className="rc-list__meta">{interpolate(g.orgsLimited, { n: ORG_LIMIT })}</p>}
        {res.loading && <Skeleton height={120} />}
        {res.error != null && <ErrorState title={errorMessage(t, res.error)} onRetry={res.reload} />}
        {res.data && (
          <div className="rc-table-wrap">
            <table className="rc-table">
              <thead><tr><th scope="col">{t.account.orgName}</th><th scope="col">{g.created}</th><th scope="col">{t.account.planTitle}</th><th scope="col">{g.members}</th><th scope="col">{g.aiSpend}</th><th scope="col">{g.setPlan}</th></tr></thead>
              <tbody>
                {res.data.map((o) => (
                  <tr key={o.id}>
                    <td>{o.name}</td>
                    <td>{formatDate(new Date(o.created_at), lang, { dateStyle: 'medium' })}</td>
                    <td><Badge tone={o.plan === 'premium' ? 'accent' : 'outline'}>{o.plan ?? '—'}{o.status && o.status !== 'active' ? ` · ${o.status}` : ''}</Badge></td>
                    <td className="rc-tabular">{o.members}</td>
                    <td className="rc-tabular">{formatCurrency(o.ai_spend_month, lang, 'USD')}</td>
                    <td>
                      <Button size="sm" variant="ghost" loading={busy === o.id} disabled={busy !== null}
                        onClick={() => void setPlan(o.id, o.plan === 'premium' ? 'free' : 'premium')}>
                        {o.plan === 'premium' ? 'Free' : 'Premium'}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
