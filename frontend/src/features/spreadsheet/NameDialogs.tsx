import { useId, useMemo, useRef, useState, type FormEvent } from 'react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { errorMessage } from '../auth/errors';
import { Modal } from './Chrome';
import { isValidName, nameTarget } from './model/names';
import type { DefinedName, Op, OpsResult, Rect, SheetMeta } from './model/types';

type Props = {
  names: DefinedName[];
  sheets: SheetMeta[];
  /** Hoja actual: completa las referencias escritas sin hoja. */
  sheetId: string;
  /** «Se refiere a» de un nombre nuevo: la selección actual (='Hoja 1'!$A$1:$B$3). */
  defaultRef: string;
  readOnly: boolean;
  /** Abrir directo en «Definir nombre» (Fórmulas → Definir nombre). */
  startNew?: boolean;
  save: (ops: Op[]) => Promise<OpsResult>;
  onGo: (sheetId: string, rect: Rect) => void;
  onClose: () => void;
};

/** Administrador de nombres: lista, crear, cambiar, eliminar e ir al rango de cada nombre. */
export function NameManagerDialog(p: Props) {
  const { t } = usePreferences();
  const s = t.sheets;
  const [editing, setEditing] = useState<{ original: DefinedName | null } | null>(p.startNew ? { original: null } : null);
  const [filter, setFilter] = useState('');
  const [confirm, setConfirm] = useState<DefinedName | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const footRef = useRef<HTMLDivElement>(null);
  const errorText = (e: unknown) =>
    e instanceof ApiError ? ((s.errors as Record<string, string>)[e.code] ?? errorMessage(t, e)) : errorMessage(t, e);
  const sheetName = (id: string | null) => (id ? (p.sheets.find((x) => x.id === id)?.name ?? '') : s.scopeWorkbook);
  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return f ? p.names.filter((n) => n.name.toLowerCase().includes(f) || n.formula.toLowerCase().includes(f)) : p.names;
  }, [p.names, filter]);

  if (editing) {
    return (
      <NameForm {...p} original={editing.original}
        onDone={() => (p.startNew ? p.onClose() : setEditing(null))} />
    );
  }

  const remove = async (n: DefinedName) => {
    setBusy(true);
    setError(null);
    try {
      await p.save([{ type: 'name_delete', name: n.name, scope: n.scope }]);
      setConfirm(null);
      // El botón que tenía el foco desapareció con el nombre: el foco sigue dentro del diálogo.
      footRef.current?.querySelector('button')?.focus();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={s.namesTitle} onClose={p.onClose}>
      <div className="rc-form" aria-busy={busy}>
        {p.names.length > 6 && (
          <label className="rc-field">
            <span className="rc-field__label">{s.nameFilter}</span>
            <input className="rc-input" type="search" value={filter} onChange={(e) => setFilter(e.target.value)} />
          </label>
        )}
        {p.names.length === 0 ? (
          <p className="rc-field__hint">{s.namesEmpty}</p>
        ) : (
          <ul className="rc-list rc-sheet-names" aria-label={s.namesTitle}>
            {shown.map((n) => {
              const target = nameTarget(n, p.sheets);
              return (
                <li key={`${n.scope ?? ''}|${n.name}`} className="rc-list__item">
                  <div className="rc-list__main">
                    <span className="rc-list__title">
                      {n.name} <span className="rc-sheet-names__scope">{sheetName(n.scope)}</span>
                    </span>
                    <code className="rc-sheet-names__formula">{n.formula}</code>
                    {n.comment && <span className="rc-list__meta">{n.comment}</span>}
                  </div>
                  <div className="rc-row rc-sheet-names__actions">
                    {target && (
                      <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" aria-label={`${s.nameGo} ${n.name}`}
                        onClick={() => p.onGo(target.sheet.id, target.rect)}>{s.nameGo}</button>
                    )}
                    {!p.readOnly && (
                      <>
                        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" aria-label={`${s.nameEdit} ${n.name}`}
                          onClick={() => setEditing({ original: n })}>{s.nameEdit}</button>
                        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" aria-label={`${s.nameDelete} ${n.name}`}
                          onClick={() => setConfirm(n)}>{s.nameDelete}</button>
                      </>
                    )}
                  </div>
                  {confirm === n && (
                    <div className="rc-sheet-names__confirm" role="alert">
                      <span>{interpolate(s.nameDeleteConfirm, { name: n.name })}</span>
                      <div className="rc-row">
                        {/* La confirmación aparece por «Eliminar»: el foco pasa a confirmar. */}
                        <button type="button" className="rc-btn rc-btn--danger rc-btn--sm" disabled={busy} autoFocus onClick={() => void remove(n)}>{s.nameDelete}</button>
                        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setConfirm(null)}>{s.cancel}</button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row" ref={footRef}>
          {!p.readOnly && (
            <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={() => setEditing({ original: null })}>{s.nameNew}</button>
          )}
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onClose}>{s.close}</button>
        </div>
      </div>
    </Modal>
  );
}

/** Crear o cambiar un nombre. Como en Excel, el ámbito se elige al crearlo y no se cambia después. */
function NameForm(p: Props & { original: DefinedName | null; onDone: () => void }) {
  const { t } = usePreferences();
  const s = t.sheets;
  const ids = { name: useId(), hint: useId(), scope: useId(), ref: useId(), comment: useId() };
  const [name, setName] = useState(p.original?.name ?? '');
  const [scope, setScope] = useState<string>(p.original?.scope ?? '');
  const [formula, setFormula] = useState(p.original?.formula ?? p.defaultRef);
  const [comment, setComment] = useState(p.original?.comment ?? '');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const errorText = (e: unknown) =>
    e instanceof ApiError ? ((s.errors as Record<string, string>)[e.code] ?? errorMessage(t, e)) : errorMessage(t, e);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (!isValidName(name)) {
      setError(s.errors['name.invalid']);
      return;
    }
    if (!formula.trim()) {
      setError(s.errors['name.invalid_formula']);
      return;
    }
    setBusy(true);
    setError(null);
    const op: Op = {
      type: 'name_put', name: name.trim(), formula: formula.trim(), comment: comment.trim() || null, scope: scope || null, home: p.sheetId,
      ...(p.original ? { old_name: p.original.name, old_scope: p.original.scope } : {}),
    };
    try {
      await p.save([op]);
      p.onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={p.original ? s.editNameTitle : s.defineNameTitle} onClose={p.onClose}>
      <form className="rc-form" onSubmit={(e) => void submit(e)} aria-busy={busy} noValidate>
        <div className="rc-field">
          <label className="rc-field__label" htmlFor={ids.name}>{s.nameField}</label>
          <input id={ids.name} className="rc-input" value={name} maxLength={255} autoComplete="off" spellCheck={false} aria-describedby={ids.hint}
            aria-invalid={error === s.errors['name.invalid'] || undefined} onChange={(e) => { setName(e.target.value); setError(null); }} />
          <span id={ids.hint} className="rc-field__hint">{s.nameHint}</span>
        </div>
        <label className="rc-field" htmlFor={ids.scope}>
          <span className="rc-field__label">{s.nameScope}</span>
          <select id={ids.scope} className="rc-input" value={scope} disabled={!!p.original} onChange={(e) => setScope(e.target.value)}>
            <option value="">{s.scopeWorkbook}</option>
            {p.sheets.filter((x) => !x.hidden || x.id === scope).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </label>
        <label className="rc-field" htmlFor={ids.ref}>
          <span className="rc-field__label">{s.nameRefersTo}</span>
          <input id={ids.ref} className="rc-input rc-sheet-names__input" value={formula} maxLength={8192} autoComplete="off" spellCheck={false}
            onChange={(e) => { setFormula(e.target.value); setError(null); }} />
        </label>
        <label className="rc-field" htmlFor={ids.comment}>
          <span className="rc-field__label">{s.nameComment}</span>
          <input id={ids.comment} className="rc-input" value={comment} maxLength={255} onChange={(e) => setComment(e.target.value)} />
        </label>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.nameSave}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onDone}>{s.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
