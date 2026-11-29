import { interpolate } from '../../lib/format';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Badge } from '../../components/ui/Badge';
import { Card } from '../../components/ui/Card';
import { Skeleton } from '../../components/ui/States';
import { useApiResource } from '../../lib/useApi';

type SystemStatusInfo = {
  environment: string;
  database: 'ok' | 'unavailable';
  ai: { provider: string; model: string; simulated: boolean; configured: boolean; requested: string; note: string | null };
  google: { missing: string[]; plan_allows: boolean; dev_override: boolean };
  billing: { missing: string[]; test_mode: boolean };
  invoicing?: { configured: boolean; mode: 'test' | 'live' | null };
  worker: 'inline' | 'worker';
  email?: { provider: 'console' | 'smtp' | 'none'; configured: boolean };
  security: { cookie_secure: boolean };
  legal?: { missing: string[] };
  ai_costs?: {
    enabled: boolean;
    providers: Record<string, boolean>;
    routing: Record<string, { simple: string | null; complex: string | null }>;
    org_spend_usd: number; org_budget_usd: number; global_spend_usd: number; global_budget_usd: number;
    cooldowns: { provider: string; until: string }[];
    by_agent: { feature: string; agent_id: string | null; requests: number; input_tokens: number; output_tokens: number; cost_usd: number }[];
  };
};

/** Avisos técnicos para quien administra la cuenta (propietario/administrador). El usuario final no los ve. */
const usd = (n: number) => `US$${n.toFixed(n < 1 ? 4 : 2)}`;

export function SystemStatus() {
  const { t } = usePreferences();
  const { can, session } = useAuth();
  const s = t.system;
  const res = useApiResource<SystemStatusInfo>(can('org.update') ? '/system/status' : null, session?.active_organization?.id);
  if (!can('org.update')) return null;
  const d = res.data;
  return (
    <Card title={s.title} subtitle={s.subtitle} className="rc-span-2">
      {!d ? <Skeleton height={120} /> : (
        <dl className="rc-status-list">
          <div className="rc-status-list__row">
            <dt>{s.database}</dt>
            <dd><Badge tone={d.database === 'ok' ? 'success' : 'danger'} dot>{d.database === 'ok' ? t.common.operational : s.unavailable}</Badge></dd>
          </div>
          <div className="rc-status-list__row">
            <dt>{s.ai}</dt>
            <dd>
              <Badge tone={d.ai.simulated ? 'warning' : 'success'}>{d.ai.simulated ? s.aiMock : `${d.ai.provider} · ${d.ai.model}`}</Badge>
              <p className="rc-list__meta">{d.ai.simulated ? s.aiMockHint : s.aiRealHint}{d.ai.note ? ` ${d.ai.note}` : ''}</p>
            </dd>
          </div>
          <div className="rc-status-list__row">
            <dt>{s.google}</dt>
            <dd>
              <Badge tone={d.google.missing.length ? 'warning' : 'success'}>{d.google.missing.length ? s.googleMissing : s.googleReady}</Badge>
              {d.google.missing.length > 0 && <p className="rc-list__meta">{s.missingVars}: <code>{d.google.missing.join(', ')}</code></p>}
              {d.google.dev_override && <p className="rc-list__meta">{s.devOverride}</p>}
              {!d.google.plan_allows && <p className="rc-list__meta">{s.planNo}</p>}
            </dd>
          </div>
          <div className="rc-status-list__row">
            <dt>{s.billing}</dt>
            <dd>
              <Badge tone={d.billing.missing.length ? 'warning' : d.billing.test_mode ? 'warning' : 'success'}>
                {d.billing.missing.length ? s.billingMissing : d.billing.test_mode ? s.billingTest : s.billingLive}
              </Badge>
              {d.billing.missing.length > 0 && <p className="rc-list__meta">{s.missingVars}: <code>{d.billing.missing.join(', ')}</code></p>}
            </dd>
          </div>
          {d.invoicing && (
            <div className="rc-status-list__row">
              <dt>{s.invoicing}</dt>
              <dd>
                <Badge tone={d.invoicing.mode === 'live' ? 'success' : 'warning'}>
                  {!d.invoicing.configured ? s.invoicingOff : d.invoicing.mode === 'live' ? s.invoicingLive : s.invoicingTest}
                </Badge>
                {!d.invoicing.configured && <p className="rc-list__meta">{s.missingVars}: <code>FACTURAPI_KEY</code></p>}
              </dd>
            </div>
          )}
          <div className="rc-status-list__row">
            <dt>{s.worker}</dt>
            <dd><Badge tone="outline">{d.worker === 'worker' ? s.workerSeparate : s.workerInline}</Badge></dd>
          </div>
          {d.email && (
            <div className="rc-status-list__row">
              <dt>{s.email}</dt>
              <dd>
                <Badge tone={d.email.provider === 'smtp' && d.email.configured ? 'success' : 'warning'}>
                  {d.email.provider === 'smtp' ? (d.email.configured ? s.emailSmtp : s.emailMissing) : d.email.provider === 'console' && d.email.configured ? s.emailConsole : s.emailOff}
                </Badge>
                {!(d.email.provider === 'smtp' && d.email.configured) && <p className="rc-list__meta">{s.emailHint}</p>}
              </dd>
            </div>
          )}
          {d.ai_costs && (
            <div className="rc-status-list__row">
              <dt>{s.aiCosts}</dt>
              <dd className="rc-ai-costs">
                {!d.ai_costs.enabled && <p className="rc-list__meta">{s.aiOff}</p>}
                <p>{s.aiSpend}: <strong className="rc-tabular">{usd(d.ai_costs.org_spend_usd)}</strong> / {usd(d.ai_costs.org_budget_usd)}</p>
                <p className="rc-list__meta">{s.aiGlobal}: {usd(d.ai_costs.global_spend_usd)} / {usd(d.ai_costs.global_budget_usd)}</p>
                <p className="rc-list__meta">{s.aiProviders}: {Object.entries(d.ai_costs.providers).map(([k, v]) => `${k} ${v ? s.yes : s.no}`).join(' · ')}</p>
                <p className="rc-list__meta">{s.aiRouting}:</p>
                <ul className="rc-list__meta rc-ai-costs__list">
                  {Object.entries(d.ai_costs.routing).map(([plan, m]) => (
                    <li key={plan}>{interpolate(s.aiRoutingRow, { plan, simple: m.simple ?? '—', complex: m.complex ?? '—' })}</li>
                  ))}
                </ul>
                {d.ai_costs.cooldowns.map((c) => (
                  <Badge key={c.provider} tone="warning">{interpolate(s.aiCooldown, { provider: c.provider, until: new Date(c.until).toLocaleTimeString() })}</Badge>
                ))}
                {d.ai_costs.by_agent.length > 0 && (
                  <ul className="rc-list__meta rc-ai-costs__list" aria-label={s.aiByAgent}>
                    {d.ai_costs.by_agent.map((r) => (
                      <li key={`${r.feature}-${r.agent_id ?? ''}`}>
                        <strong>{(s.aiFeatures as Record<string, string>)[r.feature] ?? r.feature}{r.agent_id ? ` · ${r.agent_id}` : ''}</strong>:{' '}
                        {interpolate(s.aiRequests, { n: r.requests, tin: r.input_tokens, tout: r.output_tokens, cost: usd(r.cost_usd) })}
                      </li>
                    ))}
                  </ul>
                )}
              </dd>
            </div>
          )}
          {d.legal && (
            <div className="rc-status-list__row">
              <dt>{s.legal}</dt>
              <dd>
                <Badge tone={d.legal.missing.length ? 'warning' : 'success'}>{d.legal.missing.length ? s.legalMissing : s.legalOk}</Badge>
                {d.legal.missing.length > 0 && <p className="rc-list__meta">{s.legalHint} {s.missingVars}: <code>{d.legal.missing.join(', ')}</code></p>}
              </dd>
            </div>
          )}
          <div className="rc-status-list__row">
            <dt>{s.environment}</dt>
            <dd>
              <Badge tone="outline">{d.environment}</Badge>
              {!d.security.cookie_secure && d.environment === 'production' && <p className="rc-list__meta">{s.cookieWarn}</p>}
            </dd>
          </div>
        </dl>
      )}
    </Card>
  );
}
