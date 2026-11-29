import { useState, type FormEvent } from 'react';
import { KeyRound, LogOut, ShieldCheck } from 'lucide-react';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { api, type Member, type SessionInfo } from '../../lib/api';
import { formatDate, interpolate } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';
import { Field } from '../auth/Field';

type SessionRow = { id: string; current: boolean; last_seen_at: string; ip: string | null; user_agent: string | null };

function device(ua: string | null, fallback: string) {
  if (!ua) return fallback;
  const os = /iPhone|iPad/.test(ua) ? 'iPhone/iPad' : /Android/.test(ua) ? 'Android' : /Windows/.test(ua) ? 'Windows' : /Mac OS/.test(ua) ? 'Mac' : /Linux/.test(ua) ? 'Linux' : '';
  const browser = /Edg\//.test(ua) ? 'Edge' : /Chrome\//.test(ua) ? 'Chrome' : /Firefox\//.test(ua) ? 'Firefox' : /Safari\//.test(ua) ? 'Safari' : '';
  return [browser, os].filter(Boolean).join(' · ') || fallback;
}

/** Verificación en dos pasos, sesiones abiertas y transferencia del rango de Líder. */
export function SecuritySection() {
  const { t, lang } = usePreferences();
  const s = t.security;
  const { session, applySession, can, refresh } = useAuth();
  const sessions = useApiResource<SessionRow[]>('/auth/sessions', session?.user.id);
  const members = useApiResource<Member[]>(can('org.delete') ? '/organizations/current/members' : null, session?.active_organization?.id);
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const enabled = session?.user.mfa_enabled === true;

  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setError(errorMessage(t, e));
    } finally {
      setBusy(null);
    }
  };
  const reloadMe = async () => applySession(await api<SessionInfo>('/auth/me'));

  const confirm = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const code = String(new FormData(e.currentTarget).get('code'));
    void run('confirm', async () => {
      const r = await api<{ recovery_codes: string[] }>('/auth/mfa/enable', { method: 'POST', body: { code } });
      setCodes(r.recovery_codes);
      setSetup(null);
      await reloadMe();
    });
  };
  const disable = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const d = new FormData(e.currentTarget);
    void run('disable', async () => {
      await api('/auth/mfa/disable', { method: 'POST', body: { password: d.get('password'), code: d.get('code') } });
      setCodes(null);
      await reloadMe();
    });
  };
  const transfer = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const memberId = String(new FormData(e.currentTarget).get('member'));
    if (!memberId || !window.confirm(s.transferConfirm)) return;
    void run('transfer', async () => {
      await api('/organizations/current/transfer-leadership', { method: 'POST', body: { member_id: memberId } });
      setMsg(s.transferred);
      await refresh();
    });
  };

  return (
    <Card title={<span className="rc-inline-icon"><ShieldCheck size={16} aria-hidden="true" />{s.title}</span>}>
      <h3 className="rc-field__label">{s.mfaTitle} {enabled && <Badge tone="success">{t.growth.done}</Badge>}</h3>
      <p className="rc-list__meta">{enabled ? s.mfaOn : s.mfaOff}</p>
      {!enabled && !setup && (
        <Button variant="glass" icon={<KeyRound size={15} />} loading={busy === 'setup'}
          onClick={() => void run('setup', async () => setSetup(await api('/auth/mfa/setup', { method: 'POST' })))}>{s.enable}</Button>
      )}
      {setup && (
        <div className="rc-form">
          <p className="rc-list__meta">{s.step1}</p>
          <a className="rc-btn rc-btn--glass rc-btn--sm rc-sim-link" href={setup.otpauth_uri}>{s.openApp}</a>
          <p className="rc-list__meta">{s.manualKey} <code className="rc-secret">{setup.secret.replace(/(.{4})/g, '$1 ').trim()}</code></p>
          <form className="rc-form--inline" onSubmit={confirm}>
            <Field label={s.step2} name="code" inputMode="numeric" autoComplete="one-time-code" required maxLength={6} />
            <Button type="submit" variant="primary" loading={busy === 'confirm'} style={{ marginBottom: 2 }}>{s.confirm}</Button>
          </form>
        </div>
      )}
      {codes && (
        <div className="rc-notice rc-notice--warning" role="status">
          <div><strong>{s.recoveryTitle}</strong><p className="rc-list__meta">{s.recoveryHint}</p>
            <ul className="rc-codes">{codes.map((c) => <li key={c}><code>{c}</code></li>)}</ul></div>
        </div>
      )}
      {enabled && (
        <form className="rc-form--inline" onSubmit={disable} aria-label={s.disable}>
          <Field label={s.password} name="password" type="password" autoComplete="current-password" required maxLength={128} />
          <Field label={s.code} name="code" inputMode="numeric" autoComplete="one-time-code" required maxLength={12} />
          <Button type="submit" variant="ghost" loading={busy === 'disable'} style={{ marginBottom: 2 }}>{s.disable}</Button>
        </form>
      )}

      <h3 className="rc-field__label">{s.sessionsTitle}</h3>
      <ul className="rc-list">
        {sessions.data?.map((x) => (
          <li key={x.id} className="rc-list__item">
            <div className="rc-list__main">
              <span className="rc-list__title">{device(x.user_agent, s.unknownDevice)}{x.current && <> · <Badge tone="accent">{s.current}</Badge></>}</span>
              <span className="rc-list__meta">{interpolate(s.lastSeen, { date: formatDate(new Date(x.last_seen_at), lang, { dateStyle: 'medium', timeStyle: 'short' }) })}{x.ip ? ` · ${x.ip}` : ''}</span>
            </div>
            {!x.current && (
              <Button size="sm" variant="ghost" icon={<LogOut size={14} />} aria-label={`${s.revoke}: ${device(x.user_agent, s.unknownDevice)}`}
                onClick={() => void run(x.id, async () => { await api(`/auth/sessions/${x.id}`, { method: 'DELETE' }); sessions.reload(); })}>{s.revoke}</Button>
            )}
          </li>
        ))}
      </ul>
      {(sessions.data?.length ?? 0) > 1 && (
        <Button size="sm" variant="ghost" loading={busy === 'others'}
          onClick={() => void run('others', async () => { await api('/auth/sessions/revoke-others', { method: 'POST' }); sessions.reload(); })}>{s.revokeOthers}</Button>
      )}

      {can('org.delete') && (members.data?.length ?? 0) > 1 && (
        <>
          <h3 className="rc-field__label">{s.transferTitle}</h3>
          <p className="rc-list__meta">{s.transferHint}</p>
          <form className="rc-form--inline" onSubmit={transfer}>
            <div className="rc-field">
              <label className="rc-field__label" htmlFor="transfer-to">{s.transferTo}</label>
              <select id="transfer-to" name="member" className="rc-select" style={{ minHeight: 44 }}>
                {members.data?.filter((m) => m.user_id !== session?.user.id).map((m) => <option key={m.id} value={m.id}>{m.full_name} · {m.email}</option>)}
              </select>
            </div>
            <Button type="submit" variant="ghost" loading={busy === 'transfer'} style={{ marginBottom: 2 }}>{s.transfer}</Button>
          </form>
        </>
      )}
      {msg && <p className="rc-form__ok" role="status">{msg}</p>}
      {error && <p className="rc-form__error" role="alert">{error}</p>}
    </Card>
  );
}
