import { useId, useState, type FormEvent } from 'react';
import { usePreferences } from '../../app/preferences';
import { Modal } from './Chrome';
import { linkAddress, mailto, MAX_TIP, placeTarget } from './model/links';
import { quoteSheet, visibleNames } from './model/names';
import type { CellLink, DefinedName, SheetMeta } from './model/types';

export type LinkKind = 'web' | 'place' | 'email';

/** Lo que el cuadro muestra al abrirse: el vínculo de la celda activa (para editarlo) o uno nuevo. */
export type LinkDraft = {
  kind: LinkKind;
  /** Texto que se muestra; null con varias celdas (cada una conserva el suyo, como en Excel). */
  text: string | null;
  tip: string;
  address: string;
  /** Lugar de este libro: la hoja (su id) o un nombre definido, y la celda. */
  sheet: string;
  name: string;
  ref: string;
  email: string;
  subject: string;
  editing: boolean;
  /** Si la celda tiene una fórmula: su resultado (el texto no se cambia). */
  formula?: string;
};

/** El borrador a partir del vínculo que ya tiene la celda (o uno vacío). */
export function draftFrom(link: CellLink | undefined, text: string | null, sheets: SheetMeta[], current: SheetMeta, names: DefinedName[]): LinkDraft {
  const base: LinkDraft = {
    kind: 'web', text, tip: link?.t ?? '', address: '', sheet: current.id, name: '', ref: 'A1', email: '', subject: '', editing: !!link,
  };
  if (link?.u?.toLowerCase().startsWith('mailto:')) {
    const [to = '', query = ''] = link.u.slice(7).split('?');
    const subject = new URLSearchParams(query).get('subject') ?? '';
    return { ...base, kind: 'email', email: decodeURIComponent(to), subject };
  }
  if (link?.u) return { ...base, address: link.u };
  if (link?.l) {
    const bang = link.l.lastIndexOf('!');
    if (bang > 0) {
      const sheetName = link.l.slice(0, bang).replace(/^'(.*)'$/, '$1').replaceAll("''", "'").toLowerCase();
      const sh = sheets.find((x) => x.name.toLowerCase() === sheetName);
      return { ...base, kind: 'place', sheet: sh?.id ?? current.id, ref: link.l.slice(bang + 1) };
    }
    const named = names.find((n) => n.name.toLowerCase() === link.l!.toLowerCase());
    return { ...base, kind: 'place', sheet: named ? '' : current.id, name: named?.name ?? '', ref: named ? '' : link.l };
  }
  return base;
}

type Props = {
  initial: LinkDraft;
  sheets: SheetMeta[];
  current: SheetMeta;
  names: DefinedName[];
  describeError: (e: unknown) => string;
  /** Envía el vínculo (y el texto, si cambió o la celda estaba vacía). */
  save: (link: CellLink, text: string | null) => Promise<void>;
  remove: () => void;
  onClose: () => void;
};

type Field = 'address' | 'ref' | 'email' | 'tip' | null;

/**
 * Insertar → Vínculo (Ctrl+K), como el cuadro de Excel: una página web, un lugar de este libro (una hoja y su celda, o
 * un nombre definido) o un correo con su asunto; el texto que muestra la celda y la información en pantalla.
 */
export default function LinkDialog({ initial, sheets, current, names, describeError, save, remove, onClose }: Props) {
  const { t } = usePreferences();
  const s = t.sheets.links;
  const ids = { text: useId(), tip: useId(), address: useId(), place: useId(), ref: useId(), email: useId(), subject: useId(), error: useId(), hint: useId() };
  const [d, setD] = useState(initial);
  const [error, setError] = useState<{ field: Field; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<LinkDraft>) => {
    setD((x) => ({ ...x, ...patch }));
    setError(null);
  };
  const usable = visibleNames(names, current.id);

  const build = (): { link: CellLink; shown: string } | { field: Field; text: string } => {
    const tip = d.tip.trim() ? { t: d.tip.trim() } : {};
    if (d.kind === 'web') {
      const u = linkAddress(d.address);
      return u ? { link: { u, ...tip }, shown: d.address.trim() } : { field: 'address', text: s.errors.address };
    }
    if (d.kind === 'email') {
      const u = mailto(d.email, d.subject);
      return u ? { link: { u, ...tip }, shown: d.email.trim() } : { field: 'email', text: s.errors.email };
    }
    const target = sheets.find((x) => x.id === d.sheet);
    const l = target ? `${quoteSheet(target.name)}!${d.ref.trim().toUpperCase()}` : d.name;
    if (!l || !placeTarget(l, sheets, names, current)) return { field: 'ref', text: s.errors.ref };
    return { link: { l, ...tip }, shown: target ? l : d.name };
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const out = build();
    if ('field' in out) return setError(out);
    // Como Excel: si la celda no tenía texto, muestra la dirección; si el texto no cambió, no se vuelve a escribir.
    let text: string | null = null;
    if (d.text !== null) {
      const typed = d.text;
      if (!typed.trim() && !(initial.text ?? '').trim()) text = out.shown;
      else if (typed !== initial.text) text = typed;
    }
    setBusy(true);
    try {
      await save(out.link, text);
      onClose();
    } catch (err) {
      setBusy(false);
      setError({ field: null, text: describeError(err) });
    }
  };

  const describedBy = (field: Field, extra?: string) => [extra ?? '', error?.field === field ? ids.error : ''].filter(Boolean).join(' ') || undefined;
  const input = (field: Exclude<Field, null>, id: string, label: string, value: string, onChange: (v: string) => void, extra: { type?: string; placeholder?: string; maxLength?: number; hint?: string; disabled?: boolean } = {}) => (
    <label className="rc-field" htmlFor={id}>
      <span className="rc-field__label">{label}</span>
      <input id={id} className="rc-input" type={extra.type ?? 'text'} value={value} spellCheck={false} autoComplete="off" placeholder={extra.placeholder}
        maxLength={extra.maxLength} disabled={extra.disabled} aria-invalid={error?.field === field || undefined} aria-describedby={describedBy(field, extra.hint)}
        onChange={(e) => onChange(e.target.value)} />
    </label>
  );

  return (
    <Modal title={initial.editing ? s.editTitle : s.title} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <fieldset className="rc-sheet-fieldset">
          <legend className="rc-field__label">{s.linkTo}</legend>
          {(['web', 'place', 'email'] as const).map((k) => (
            <label key={k} className="rc-sheet-check">
              <input type="radio" name="rc-link-kind" value={k} checked={d.kind === k} onChange={() => set({ kind: k })} />
              {s.kinds[k]}
            </label>
          ))}
        </fieldset>
        <label className="rc-field" htmlFor={ids.text}>
          <span className="rc-field__label">{s.text}</span>
          <input id={ids.text} className="rc-input" value={d.text ?? d.formula ?? ''} disabled={d.text === null} autoComplete="off"
            placeholder={d.text === null && d.formula === undefined ? s.severalCells : undefined} aria-describedby={d.text === null ? ids.hint : undefined}
            onChange={(e) => set({ text: e.target.value })} />
        </label>
        {d.text === null && <p id={ids.hint} className="rc-field__hint">{d.formula === undefined ? s.severalHint : s.formulaHint}</p>}
        {d.kind === 'web' && input('address', ids.address, s.address, d.address, (v) => set({ address: v }), { type: 'url', placeholder: 'https://', hint: undefined })}
        {d.kind === 'place' && (
          <>
            <label className="rc-field" htmlFor={ids.place}>
              <span className="rc-field__label">{s.place}</span>
              <select id={ids.place} className="rc-input" value={d.sheet ? `s:${d.sheet}` : `n:${d.name}`}
                onChange={(e) => {
                  const v = e.target.value;
                  set(v.startsWith('s:') ? { sheet: v.slice(2), name: '', ref: d.ref || 'A1' } : { sheet: '', name: v.slice(2) });
                }}>
                <optgroup label={s.sheetsGroup}>
                  {sheets.filter((x) => !x.hidden).map((x) => <option key={x.id} value={`s:${x.id}`}>{x.name}</option>)}
                </optgroup>
                {usable.length > 0 && (
                  <optgroup label={s.namesGroup}>
                    {usable.map((n) => <option key={`${n.scope ?? ''}:${n.name}`} value={`n:${n.name}`}>{n.name}</option>)}
                  </optgroup>
                )}
              </select>
            </label>
            {input('ref', ids.ref, s.ref, d.ref, (v) => set({ ref: v }), { placeholder: 'A1', disabled: !d.sheet })}
          </>
        )}
        {d.kind === 'email' && (
          <>
            {input('email', ids.email, s.email, d.email, (v) => set({ email: v }), { type: 'email', placeholder: s.emailExample })}
            <label className="rc-field" htmlFor={ids.subject}>
              <span className="rc-field__label">{s.subject}</span>
              <input id={ids.subject} className="rc-input" value={d.subject} autoComplete="off" onChange={(e) => set({ subject: e.target.value })} />
            </label>
          </>
        )}
        {input('tip', ids.tip, s.tip, d.tip, (v) => set({ tip: v }), { maxLength: MAX_TIP })}
        {error && <p id={ids.error} className="rc-form__error" role="alert">{error.text}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          {initial.editing && (
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={() => { remove(); onClose(); }}>{s.remove}</button>
          )}
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
