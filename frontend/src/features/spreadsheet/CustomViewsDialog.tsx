import { useId, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import type { CustomView } from './model/types';

export const VIEW_NAME_MAX = 60;

/** Cómo se compara el nombre de una vista (sin distinguir mayúsculas ni espacios de más, como en el servidor). */
export const viewKey = (name: string) => name.trim().replace(/\s+/g, ' ').toLocaleLowerCase();

type Mode = { kind: 'list' } | { kind: 'add'; replace: string | null } | { kind: 'remove'; name: string };

/** Vista → Vistas personalizadas, como el cuadro de Excel: la lista de vistas del libro, Mostrar, Agregar y Eliminar.
 * Cada acción devuelve el aviso si no se pudo (el cuadro sigue abierto y lo muestra); Mostrar y Agregar cierran el
 * cuadro cuando salen bien (lo hace quien lo abre). */
export function CustomViewsDialog({ views, show, add, remove, onClose }: {
  views: CustomView[];
  show: (name: string) => Promise<string | null>;
  add: (name: string, print: boolean, hidden: boolean) => Promise<string | null>;
  remove: (name: string) => Promise<string | null>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.customViews;
  const group = useId();
  const errorId = useId();
  const [chosen, setChosen] = useState<string | null>(views[0]?.name ?? null);
  const [mode, setMode] = useState<Mode>({ kind: 'list' });
  const [name, setName] = useState('');
  const [print, setPrint] = useState(true);
  const [hidden, setHidden] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // La elegida, si todavía existe (después de eliminar una, la primera que queda).
  const current = views.find((v) => chosen !== null && viewKey(v.name) === viewKey(chosen))?.name ?? views[0]?.name ?? null;

  const run = async (job: () => Promise<string | null>, after?: () => void) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const problem = await job();
      if (problem) setError(problem);
      else after?.();
    } finally {
      setBusy(false);
    }
  };

  const startAdd = () => {
    setName('');
    setPrint(true);
    setHidden(true);
    setError(null);
    setMode({ kind: 'add', replace: null });
  };
  const back = () => {
    setError(null);
    setMode({ kind: 'list' });
  };

  const submitAdd = () => {
    const clean = name.trim().replace(/\s+/g, ' ');
    if (!clean) return setError(s.nameRequired);
    if (clean.length > VIEW_NAME_MAX) return setError(interpolate(s.nameTooLong, { n: VIEW_NAME_MAX }));
    const existing = views.find((v) => viewKey(v.name) === viewKey(clean));
    if (existing && mode.kind === 'add' && mode.replace === null) {
      setError(null);
      return setMode({ kind: 'add', replace: existing.name });
    }
    void run(() => add(clean, print, hidden));
  };

  if (mode.kind === 'add') {
    return (
      <Modal title={s.addTitle} onClose={onClose}>
        <form className="rc-form" onSubmit={(e) => { e.preventDefault(); submitAdd(); }}>
          <label className="rc-field">
            <span className="rc-field__label">{s.name}</span>
            <input className="rc-input" value={name} maxLength={VIEW_NAME_MAX + 20} autoComplete="off" aria-invalid={!!error}
              aria-describedby={error ? errorId : undefined}
              onChange={(e) => { setName(e.target.value); setError(null); if (mode.replace) setMode({ kind: 'add', replace: null }); }} />
          </label>
          <fieldset className="rc-sheet-views__include">
            <legend className="rc-field__label">{s.include}</legend>
            <label className="rc-sheet-check"><input type="checkbox" checked={print} onChange={(e) => setPrint(e.target.checked)} />{s.print}</label>
            <label className="rc-sheet-check"><input type="checkbox" checked={hidden} onChange={(e) => setHidden(e.target.checked)} />{s.hidden}</label>
          </fieldset>
          <p className="rc-sheet-views__hint">{s.saves}</p>
          {mode.replace && <p className="rc-sheet-views__confirm" role="alert">{interpolate(s.replace, { name: mode.replace })}</p>}
          {error && <p id={errorId} className="rc-form__error" role="alert">{error}</p>}
          <div className="rc-row">
            <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{mode.replace ? s.replaceOk : s.ok}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={back}>{t.sheets.cancel}</button>
          </div>
        </form>
      </Modal>
    );
  }

  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); if (current) void run(() => show(current)); }}>
        {views.length ? (
          <fieldset className="rc-sheet-views__list" aria-describedby={error ? errorId : undefined}>
            <legend className="rc-field__label">{s.list}</legend>
            {views.map((v) => (
              <label key={v.name} className="rc-sheet-check rc-sheet-views__item">
                <input type="radio" name={group} checked={current === v.name}
                  onChange={() => { setChosen(v.name); setError(null); if (mode.kind === 'remove') setMode({ kind: 'list' }); }}
                  onDoubleClick={() => void run(() => show(v.name))} />
                {v.name}
              </label>
            ))}
          </fieldset>
        ) : (
          <p className="rc-sheet-views__hint">{s.empty}</p>
        )}
        {mode.kind === 'remove' && (
          <div className="rc-sheet-views__confirm" role="alert">
            <p>{interpolate(s.confirmRemove, { name: mode.name })}</p>
            <div className="rc-row">
              <button type="button" className="rc-btn rc-btn--danger rc-btn--sm" disabled={busy}
                onClick={() => { const target = mode.name; void run(() => remove(target), back); }}>{s.remove}</button>
              <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={back}>{t.sheets.cancel}</button>
            </div>
          </div>
        )}
        {error && <p id={errorId} className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy || !current}>{s.show}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={startAdd}>{s.add}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy || !current}
            onClick={() => current && setMode({ kind: 'remove', name: current })}>{s.remove}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.close}</button>
        </div>
      </form>
    </Modal>
  );
}
