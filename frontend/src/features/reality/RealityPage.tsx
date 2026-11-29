import { useState, type FormEvent } from 'react';
import { ArrowDownRight, ArrowUpRight, Network, Plus, Save, Trash2 } from 'lucide-react';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { ErrorState, Skeleton } from '../../components/ui/States';
import { api, ApiError } from '../../lib/api';
import { formatCurrency, formatDate, formatNumber, formatPercent } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';
import { PageHeader } from '../modules/PageHeader';
import type { BusinessModel, GraphNode, Provenance } from './types';

const DOMAINS: GraphNode['domain'][] = ['commercial', 'operational', 'inventory', 'financial'];
const TONE: Record<Provenance, 'success' | 'accent' | 'outline' | 'warning'> = {
  data: 'success', calculated: 'accent', profile: 'accent', derived: 'accent', user: 'accent', calibrated: 'accent', default: 'outline', missing: 'warning',
};

export function useFormatters() {
  const { lang } = usePreferences();
  return (value: number | string | null, unit: string) => {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'string') return value;
    if (unit === 'money') return formatCurrency(value, lang);
    if (unit === 'ratio' || unit === 'pct') return formatPercent(value, lang);
    return formatNumber(value, lang);
  };
}

const FACT_UNITS: Record<string, string> = {
  revenue: 'money', expenses: 'money', growth_monthly: 'ratio', volatility: 'ratio', cash_available: 'money', fixed_costs_monthly: 'money',
  avg_salary_monthly: 'money', debt_payments_monthly: 'money', inventory_value: 'money', concentration: 'ratio', variable_cost_ratio: 'ratio',
};

function ModelGraph({ m }: { m: BusinessModel }) {
  const { t } = usePreferences();
  const r = t.reality;
  const fmt = useFormatters();
  const [sel, setSel] = useState<string | null>(null);
  const out = m.graph.edges.filter((e) => e.from === sel);
  const inc = m.graph.edges.filter((e) => e.to === sel);
  const linked = new Set([...out.map((e) => e.to), ...inc.map((e) => e.from)]);
  const name = (id: string) => (r.nodes as Record<string, string>)[id] ?? id;
  return (
    <Card className="rc-span-2" title={<span className="rc-inline-icon"><Network size={16} aria-hidden="true" />{r.graphTitle}</span>} subtitle={r.graphHint}>
      <div className="rc-graph">
        {DOMAINS.map((d) => (
          <section key={d} className="rc-graph__col" aria-label={r.domains[d]}>
            <h3 className="rc-field__label">{r.domains[d]}</h3>
            {m.graph.nodes.filter((n) => n.domain === d).map((n) => (
              <button key={n.id} type="button" aria-pressed={sel === n.id}
                className={`rc-graph__node${sel === n.id ? ' is-selected' : ''}${linked.has(n.id) ? ' is-linked' : ''}${n.provenance === 'missing' ? ' is-missing' : ''}`}
                onClick={() => setSel(sel === n.id ? null : n.id)}>
                <span>{name(n.id)}</span>
                <span className="rc-graph__value rc-tabular">{n.value === null ? r.provenance.missing : fmt(n.value, n.unit)}</span>
              </button>
            ))}
          </section>
        ))}
      </div>
      <div className="rc-graph__detail" aria-live="polite">
        {!sel && <p className="rc-list__meta">{r.graphSelect}</p>}
        {sel && (
          <>
            <p><strong>{name(sel)}</strong></p>
            {inc.length > 0 && <p className="rc-list__meta"><ArrowDownRight size={14} aria-hidden="true" /> {r.affectedBy}: {inc.map((e) => `${name(e.from)} (${e.effect === 'risk' ? '!' : e.effect})`).join(' · ')}</p>}
            {out.length > 0 && <p className="rc-list__meta"><ArrowUpRight size={14} aria-hidden="true" /> {r.affects}: {out.map((e) => `${name(e.to)} (${e.effect === 'risk' ? '!' : e.effect})`).join(' · ')}</p>}
          </>
        )}
      </div>
    </Card>
  );
}

function ProfileForm({ m, onSaved }: { m: BusinessModel; onSaved: () => void }) {
  const { t } = usePreferences();
  const r = t.reality;
  const { can } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const editable = can('data.write');
  const onSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget).entries());
    setBusy(true);
    setError(null);
    try {
      await api('/reality/profile', { method: 'PUT', body: data });
      onSaved();
    } catch (err) {
      const field = err instanceof ApiError ? String(err.extra.field ?? '') : '';
      setError(`${(r.fields as Record<string, string>)[field] ?? ''} ${(r.errors as Record<string, string>)[err instanceof ApiError ? err.code : ''] ?? errorMessage(t, err)}`.trim());
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={r.profileTitle} subtitle={r.profileHint}>
      <form className="rc-form rc-profile-form" onSubmit={(e) => void onSubmit(e)}>
        {Object.entries(m.profile_fields).map(([key, kind]) => {
          const id = `pf-${key}`;
          const value = m.profile[key]?.value ?? '';
          return (
            <div className="rc-field" key={key}>
              <label className="rc-field__label" htmlFor={id}>{(r.fields as Record<string, string>)[key]}</label>
              {kind === 'text' ? (
                <select id={id} name={key} className="rc-select" defaultValue={String(value)} disabled={!editable}>
                  <option value="">—</option>
                  {m.business_types.map((b) => <option key={b} value={b}>{(r.businessTypes as Record<string, string>)[b]}</option>)}
                </select>
              ) : (
                <input id={id} name={key} className="rc-input" type="number" inputMode="decimal" min={0} step={kind === 'ratio' ? 0.01 : kind === 'int' ? 1 : 'any'}
                  max={kind === 'ratio' ? 1 : undefined} defaultValue={String(value)} disabled={!editable} />
              )}
            </div>
          );
        })}
        {editable && <Button type="submit" variant="primary" icon={<Save size={15} />} loading={busy}>{r.profileSave}</Button>}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
      </form>
    </Card>
  );
}

export function RealityPage() {
  const { t, lang } = usePreferences();
  const r = t.reality;
  const { session, can } = useAuth();
  const res = useApiResource<BusinessModel>('/reality/model', session?.active_organization?.id);
  const fmt = useFormatters();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const m = res.data;

  const addEntity = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    await api('/reality/entities', { method: 'POST', body: { kind: data.get('kind'), name: data.get('name') } });
    form.reset();
    res.reload();
  };
  const snapshot = async () => {
    setBusy(true);
    try {
      await api('/reality/snapshots', { method: 'POST' });
      res.reload();
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader eyebrow={t.nav.sectionOperate} title={r.modelTitle} lead={r.modelLead} />
      {saved && <p className="rc-form__ok" role="status">{r.profileSaved}</p>}
      {res.loading && <Card><Skeleton height={240} /></Card>}
      {res.error != null && <Card><ErrorState title={errorMessage(t, res.error)} onRetry={res.reload} /></Card>}
      {m && (
        <div className="rc-grid rc-grid--2">
          {!m.state.financial && <p className="rc-notice rc-notice--warning rc-span-2" role="note"><span>{r.noData}</span></p>}
          <Card title={r.facts}>
            <ul className="rc-list">
              {m.state.facts.map((f) => (
                <li key={f.key} className="rc-list__item">
                  <div className="rc-list__main">
                    <span className="rc-list__title">{(r.fields as Record<string, string>)[f.key] ?? (r.nodes as Record<string, string>)[f.key] ?? (r.a as Record<string, string>)[f.key] ?? f.key}</span>
                    <span className="rc-list__meta">{f.source}</span>
                  </div>
                  <span className="rc-tabular">{f.key === 'business_type' ? ((r.businessTypes as Record<string, string>)[String(f.value)] ?? String(f.value)) : fmt(f.value, FACT_UNITS[f.key] ?? 'number')}</span>
                  <Badge tone={TONE[f.provenance]}>{r.provenance[f.provenance]}</Badge>
                </li>
              ))}
            </ul>
            {m.state.missing.length > 0 && (
              <div className="rc-notice rc-notice--warning" role="note">
                <span><strong>{r.missingTitle}:</strong> {m.state.missing.map((k) => (r.fields as Record<string, string>)[k] ?? (r.nodes as Record<string, string>)[k] ?? k).join(', ')}. {r.missingBody}</span>
              </div>
            )}
          </Card>
          <ProfileForm m={m} onSaved={() => { setSaved(true); res.reload(); }} />
          <ModelGraph m={m} />
          <Card title={r.entitiesTitle}>
            {m.entities.length > 0 && (
              <ul className="rc-list">
                {m.entities.map((e) => (
                  <li key={e.id} className="rc-list__item">
                    <div className="rc-list__main"><span className="rc-list__title">{e.name}</span>
                      <span className="rc-list__meta">{(r.entityKinds as Record<string, string>)[e.kind]}</span></div>
                    {can('data.write') && (
                      <Button size="sm" variant="ghost" icon={<Trash2 size={14} />} aria-label={`${t.account.remove}: ${e.name}`}
                        onClick={() => void api(`/reality/entities/${e.id}`, { method: 'DELETE' }).then(res.reload)}>{t.account.remove}</Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {can('data.write') && (
              <form className="rc-form--inline" onSubmit={(e) => void addEntity(e)}>
                <div className="rc-field" style={{ flex: '0 0 auto' }}>
                  <label className="rc-field__label" htmlFor="ent-kind">{r.entityKind}</label>
                  <select id="ent-kind" name="kind" className="rc-select" style={{ minHeight: 44 }}>
                    {Object.entries(r.entityKinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </div>
                <div className="rc-field">
                  <label className="rc-field__label" htmlFor="ent-name">{r.entityName}</label>
                  <input id="ent-name" name="name" className="rc-input" required maxLength={120} />
                </div>
                <Button type="submit" variant="glass" icon={<Plus size={15} />} style={{ marginBottom: 2 }}>{r.entityAdd}</Button>
              </form>
            )}
          </Card>
          <Card title={r.snapshotsTitle} subtitle={r.snapshotsHint}
            actions={can('data.write') && <Button size="sm" variant="ghost" loading={busy} onClick={() => void snapshot()}>{r.snapshotTake}</Button>}>
            <ul className="rc-list">
              {m.snapshots.slice(0, 8).map((s) => (
                <li key={s.version} className="rc-list__item">
                  <span className="rc-list__title">{r.version.replace('{n}', String(s.version))}</span>
                  <span className="rc-list__meta">{formatDate(new Date(s.created_at), lang, { dateStyle: 'medium', timeStyle: 'short' })}</span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </>
  );
}
