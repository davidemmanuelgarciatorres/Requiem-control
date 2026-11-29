import { useState, type FormEvent } from 'react';
import { CheckCircle2, ShieldCheck } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { ErrorState, Skeleton } from '../../components/ui/States';
import { api, ApiError } from '../../lib/api';
import { formatCurrency, formatDate, formatPercent, interpolate } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';
import { PageHeader } from '../modules/PageHeader';
import type { Plan, Task } from './types';

const STATUS_TONE = { draft: 'outline', approved: 'accent', in_progress: 'accent', completed: 'success', abandoned: 'warning' } as const;
const LEVEL_PERM: Record<number, string> = { 1: 'data.read', 2: 'data.read', 3: 'agents.run', 4: 'approvals.decide', 5: 'org.update', 6: 'billing.manage' };

export function PlansPage() {
  const { t, lang } = usePreferences();
  const r = t.reality;
  const { session } = useAuth();
  const list = useApiResource<{ id: string; title: string; status: Plan['status']; updated_at: string }[]>('/decision-plans', session?.active_organization?.id);
  return (
    <>
      <PageHeader eyebrow={t.nav.sectionOperate} title={r.plansTitle} lead={r.plansLead} />
      <Card>
        {list.loading && <Skeleton height={80} />}
        {list.error != null && <ErrorState title={errorMessage(t, list.error)} onRetry={list.reload} />}
        {list.data?.length === 0 && <p className="rc-list__meta">{r.noPlans} <Link className="rc-link" to="/simulations">{r.simTitle}</Link></p>}
        <ul className="rc-list">
          {list.data?.map((p) => (
            <li key={p.id} className="rc-list__item">
              <div className="rc-list__main">
                <Link className="rc-list__title rc-link" to={`/plans/${p.id}`}>{p.title}</Link>
                <span className="rc-list__meta">{formatDate(new Date(p.updated_at), lang, { dateStyle: 'medium' })}</span>
              </div>
              <Badge tone={STATUS_TONE[p.status]}>{r.status[p.status]}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

export function PlanPage() {
  const { planId } = useParams();
  const { t, lang } = usePreferences();
  const r = t.reality;
  const { session, can } = useAuth();
  const res = useApiResource<Plan>(`/decision-plans/${planId}`, session?.active_organization?.id);
  const [local, setLocal] = useState<Plan | null>(null);
  const [taskEdits, setTasks] = useState<Task[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const plan = local ?? res.data;
  const tasks = taskEdits ?? plan?.content.tasks ?? [];

  const run = async (key: string, fn: () => Promise<Plan>, ok?: string) => {
    setBusy(key);
    setError(null);
    setMsg(null);
    try {
      const p = await fn();
      setLocal(p);
      setTasks(null);
      if (ok) setMsg(ok);
    } catch (e) {
      setError((e instanceof ApiError && (r.errors as Record<string, string>)[e.code]) || errorMessage(t, e));
    } finally {
      setBusy(null);
    }
  };
  const post = (path: string, body?: unknown) => api<Plan>(`/decision-plans/${planId}${path}`, { method: 'POST', body });
  const money = (v: number) => formatCurrency(v, lang);

  if (res.loading && !plan) return <Card><Skeleton height={240} /></Card>;
  if (res.error != null) return <Card><ErrorState title={errorMessage(t, res.error)} onRetry={res.reload} /></Card>;
  if (!plan) return null;
  const c = plan.content;
  const editable = can('agents.run') && ['draft', 'approved', 'in_progress'].includes(plan.status);

  const recordOutcome = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const d = new FormData(e.currentTarget);
    const num = (k: string) => (d.get(k) === '' ? null : Number(d.get(k)));
    void run('outcome', () => post('/outcomes', { month: Number(d.get('month')), revenue: num('revenue'), costs: num('costs'), investment: num('investment') }));
  };

  return (
    <>
      <PageHeader eyebrow={r.plansTitle} title={plan.title}
        aside={<Badge tone={STATUS_TONE[plan.status]}>{r.status[plan.status]}</Badge>} />
      <div className="rc-grid rc-grid--2">
        {plan.status === 'draft' && <p className="rc-notice rc-span-2" role="note"><ShieldCheck size={16} aria-hidden="true" /><span>{r.notAutoApproved}</span></p>}
        <Card title={r.recommendation} actions={<Badge tone={c.recommendation.verdict === 'proceed' ? 'success' : c.recommendation.verdict === 'caution' ? 'accent' : 'warning'}>{r.verdict[c.recommendation.verdict]}</Badge>}>
          <ul className="rc-list__meta rc-ai-costs__list">
            {c.recommendation.reasons.map((x) => <li key={x.code}>{interpolate((r.recReasons as Record<string, string>)[x.code] ?? x.code, x.params)}</li>)}
          </ul>
          {plan.simulation_id && <Link className="rc-link" to={`/simulations/${plan.simulation_id}`}>{r.simTitle}</Link>}
        </Card>
        <Card title={r.resources}>
          <dl className="rc-kv">
            <div><dt>{r.kpi.investment}</dt><dd className="rc-tabular">{money(c.resources.investment)}</dd></div>
            <div><dt>{r.recurring}</dt><dd className="rc-tabular">{money(c.resources.recurring_costs_monthly)}</dd></div>
          </dl>
          <h3 className="rc-field__label">{r.kpis}</h3>
          <ul className="rc-list__meta rc-ai-costs__list">{c.kpis.map((k) => <li key={k.key}>{k.label}: <strong>{money(k.target)}</strong></li>)}</ul>
        </Card>

        <Card className="rc-span-2" title={r.tasks}>
          <div className="rc-table-wrap">
            <table className="rc-table">
              <thead><tr><th scope="col">{r.taskTitle}</th><th scope="col">{r.role}</th><th scope="col">{r.stage}</th><th scope="col">{r.week}</th><th scope="col">{r.taskStatus}</th></tr></thead>
              <tbody>
                {tasks.map((task, i) => (
                  <tr key={task.id}>
                    <td>{editable
                      ? <input className="rc-input rc-input--sm" aria-label={`${r.taskTitle} ${i + 1}`} value={task.title} maxLength={200}
                          onChange={(e) => setTasks(tasks.map((x) => (x.id === task.id ? { ...x, title: e.target.value } : x)))} />
                      : task.title}</td>
                    <td>{t.org.roles[task.role as keyof typeof t.org.roles] ?? task.role}</td>
                    <td>{r.stages[task.phase]}</td>
                    <td className="rc-tabular">{task.start_week}–{task.start_week + task.weeks}</td>
                    <td>{editable
                      ? <select className="rc-select" aria-label={`${r.taskStatus} ${i + 1}`} value={task.status}
                          onChange={(e) => setTasks(tasks.map((x) => (x.id === task.id ? { ...x, status: e.target.value as Task['status'] } : x)))}>
                          {Object.entries(r.taskStatuses).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                        </select>
                      : r.taskStatuses[task.status]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {editable && <Button variant="glass" loading={busy === 'save'} onClick={() => void run('save', () => api<Plan>(`/decision-plans/${planId}`, { method: 'PATCH', body: { tasks } }), r.saved)}>{r.saveChanges}</Button>}
        </Card>

        <Card title={r.risks}>
          <ul className="rc-list__meta rc-ai-costs__list">{c.risks.map((x) => <li key={x}>{x}</li>)}</ul>
          <h3 className="rc-field__label">{r.contingencies}</h3>
          <ul className="rc-list__meta rc-ai-costs__list">{c.contingencies.map((x) => <li key={x}>{x}</li>)}</ul>
        </Card>
        <Card title={r.reconsider}>
          <ul className="rc-list__meta rc-ai-costs__list">{c.reconsider.map((x) => <li key={x}>{x}</li>)}</ul>
        </Card>

        <Card className="rc-span-2" title={r.actions} subtitle={r.actionsHint}
          actions={plan.status === 'draft' && can('approvals.decide') && (
            <Button variant="primary" icon={<CheckCircle2 size={15} />} loading={busy === 'approve'} onClick={() => void run('approve', () => post('/approve'))}>{r.approve}</Button>
          )}>
          {plan.approved_at && <p className="rc-list__meta">{interpolate(r.approvedOn, { date: formatDate(new Date(plan.approved_at), lang, { dateStyle: 'medium' }) })}</p>}
          <ul className="rc-list">
            {plan.available_actions.map((a) => {
              const existing = plan.actions.filter((x) => x.type === a.type).at(-1);
              const levelName = (r.levels as Record<string, string>)[String(a.level)];
              return (
                <li key={a.type} className="rc-list__item rc-action">
                  <div className="rc-list__main">
                    <span className="rc-list__title">{(r.actionTypes as Record<string, string>)[a.type] ?? a.type}</span>
                    <span className="rc-list__meta">{interpolate(r.levelN, { n: a.level, name: levelName ?? '' })} · {r.reversible}: {a.reversible ? r.yes : r.no}</span>
                    {existing && (
                      <>
                        <span className="rc-list__meta">{r.intent}: {existing.payload.intent} · {r.affectsData}: {existing.payload.affects}</span>
                        {typeof existing.result?.draft === 'string' && (
                          <details><summary className="rc-list__meta">{r.draftText}</summary><pre className="rc-draft">{existing.result.draft}</pre></details>
                        )}
                      </>
                    )}
                  </div>
                  {existing && <Badge tone={existing.status === 'executed' ? 'success' : existing.status === 'failed' || existing.status === 'rejected' ? 'warning' : 'outline'}>{r.actionStatus[existing.status]}</Badge>}
                  {existing?.status === 'pending' && can(LEVEL_PERM[existing.level] ?? 'billing.manage') && (
                    <>
                      <Button size="sm" variant="primary" loading={busy === existing.id} onClick={() => void run(existing.id, () => api<Plan>(`/plan-actions/${existing.id}/decision`, { method: 'POST', body: { approve: true } }))}>{r.authorize}</Button>
                      <Button size="sm" variant="ghost" onClick={() => void run(existing.id, () => api<Plan>(`/plan-actions/${existing.id}/decision`, { method: 'POST', body: { approve: false } }))}>{r.reject}</Button>
                    </>
                  )}
                  {(!existing || existing.status === 'rejected' || existing.status === 'failed') && can('agents.run') && (
                    <Button size="sm" variant="glass" loading={busy === a.type} onClick={() => void run(a.type, () => post('/actions', { action_type: a.type }))}>{r.request}</Button>
                  )}
                </li>
              );
            })}
          </ul>
          {plan.status === 'in_progress' && can('approvals.decide') && (
            <div className="rc-row rc-wrap">
              <Button size="sm" variant="glass" onClick={() => void run('close', () => post('/status', { status: 'completed' }))}>{r.markCompleted}</Button>
              <Button size="sm" variant="ghost" onClick={() => void run('close', () => post('/status', { status: 'abandoned' }))}>{r.abandon}</Button>
            </div>
          )}
        </Card>

        {plan.status !== 'draft' && (
          <Card className="rc-span-2" title={r.outcomes} subtitle={r.outcomesHint}>
            {can('data.write') && plan.status !== 'abandoned' && (
              <form className="rc-form--inline" onSubmit={recordOutcome}>
                {(['month', 'revenue', 'costs', 'investment'] as const).map((k) => (
                  <div key={k} className="rc-field" style={k === 'month' ? { flex: '0 0 90px' } : undefined}>
                    <label className="rc-field__label" htmlFor={`o-${k}`}>{k === 'investment' ? r.investmentActual : r[k]}</label>
                    <input id={`o-${k}`} name={k} className="rc-input" type="number" step="any" min={k === 'month' ? 1 : undefined} max={k === 'month' ? 60 : undefined}
                      required={k === 'month'} defaultValue={k === 'month' ? 1 : ''} />
                  </div>
                ))}
                <Button type="submit" variant="primary" loading={busy === 'outcome'} style={{ marginBottom: 2 }}>{r.record}</Button>
              </form>
            )}
            {plan.comparison.deviations.length > 0 && (
              <div className="rc-table-wrap">
                <table className="rc-table">
                  <thead><tr><th scope="col" /><th scope="col">{r.expected}</th><th scope="col">{r.actual}</th><th scope="col">{r.deviation}</th></tr></thead>
                  <tbody>
                    {plan.comparison.deviations.map((d) => (
                      <tr key={d.metric}>
                        <th scope="row">{r.metrics[d.metric]}</th>
                        <td className="rc-tabular">{money(d.expected)}</td>
                        <td className="rc-tabular">{money(d.actual)}</td>
                        <td>
                          {d.deviation === null ? '—' : formatPercent(d.deviation, lang, 1, true)}
                          {d.significant && <> <Badge tone="warning">{r.significant}</Badge></>}
                          {d.significant && d.likely_assumptions.length > 0 && (
                            <p className="rc-list__meta">{interpolate(r.likely, { list: d.likely_assumptions.map((k) => (r.a as Record<string, string>)[k] ?? k).join(', ') })}</p>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}
        {msg && <p className="rc-form__ok rc-span-2" role="status">{msg}</p>}
        {error && <p className="rc-form__error rc-span-2" role="alert">{error}</p>}
      </div>
    </>
  );
}
