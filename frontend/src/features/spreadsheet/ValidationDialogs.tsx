import { useEffect, useId, useRef, useState, type CSSProperties, type FormEvent, type KeyboardEvent } from 'react';
import { CircleX, Info, TriangleAlert } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import {
  BLANK_RULE, BOUNDED, cleanSpec, fieldsFor, isBlank, KINDS, LIMITS, listSeparator, OPS, STYLES, twoBounds, type ErrorStyle, type ListChoice,
  type RuleSpec, type ValidationKind,
} from './model/validation';

type Tab = 'settings' | 'input' | 'error';
const TABS: Tab[] = ['settings', 'input', 'error'];
const NUMERIC: ReadonlySet<ValidationKind> = new Set(['whole', 'decimal', 'length']);
const ICONS = { stop: CircleX, warning: TriangleAlert, information: Info } as const;

/**
 * Datos → Validación de datos (como el cuadro de Excel): Configuración (qué se permite), Mensaje de entrada (lo que se
 * ve al seleccionar la celda) y Mensaje de error (detener, advertencia o información). El servidor revisa la regla al
 * guardarla y es quien la aplica a lo que se escribe.
 */
export function ValidationDialog(p: {
  initial: RuleSpec;
  /** Celda desde la que se escriben las fórmulas (la activa). */
  cell: string;
  decimal: '.' | ',';
  dmy: boolean;
  /** La regla ya estaba en toda la selección: se puede cambiar en todas sus celdas. */
  canApplyAll: boolean;
  save: (spec: RuleSpec | null, applyAll: boolean) => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.validation;
  const uid = useId();
  const [v, setV] = useState<RuleSpec>(p.initial);
  const [tab, setTab] = useState<Tab>('settings');
  const [applyAll, setApplyAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<{ field: 'f1' | 'f2'; text: string } | null>(null);
  const fields = fieldsFor(v.kind, v.op);
  const set = (patch: Partial<RuleSpec>) => {
    setV((x) => ({ ...x, ...patch }));
    setError(null);
    setFieldError(null);
  };
  const setKind = (kind: ValidationKind) => {
    // Entre tipos numéricos se conservan los límites; con otro tipo ya no significan lo mismo.
    const keep = NUMERIC.has(kind) && NUMERIC.has(v.kind);
    set({ kind, ...(keep ? {} : { f1: null, f2: null }), ...(BOUNDED.has(kind) ? {} : { op: 'between' }) });
  };

  const label = (field: 'f1' | 'f2') => {
    if (v.kind === 'list') return s.source;
    if (v.kind === 'custom') return s.formula;
    const low = field === 'f1' && (twoBounds(v.op) || v.op === 'gt' || v.op === 'ge');
    const high = field === 'f2' || v.op === 'lt' || v.op === 'le';
    if (v.kind === 'date') return low ? s.startDate : high ? s.endDate : s.date;
    if (v.kind === 'time') return low ? s.startTime : high ? s.endTime : s.time;
    if (v.kind === 'length' && !low && !high) return s.length;
    return low ? s.min : high ? s.max : s.value;
  };
  const hint = v.kind === 'list' ? interpolate(s.listHint, { sep: listSeparator(p.decimal) })
    : v.kind === 'date' ? interpolate(s.dateHint, { format: p.dmy ? s.dateFormatDmy : s.dateFormatMdy })
    : v.kind === 'time' ? s.timeHint
    : v.kind === 'length' ? s.lengthHint
    : v.kind === 'custom' ? s.customHint
    : v.kind === 'any' ? s.anyHint : s.numberHint;
  const usesFormula = v.kind === 'custom' || fields.some((f) => (v[f] ?? '').trim().startsWith('='));

  const onTabKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const i = TABS.indexOf(tab);
    const j = e.key === 'Home' ? 0 : e.key === 'End' ? TABS.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + TABS.length) % TABS.length;
    setTab(TABS[j]!);
    document.getElementById(`${uid}-tab-${TABS[j]}`)?.focus();
  };

  const focusField = (field: 'f1' | 'f2') => requestAnimationFrame(() => document.getElementById(`${uid}-${field}`)?.focus());

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const spec = cleanSpec(v);
    // Lo que falta se avisa aquí mismo (el servidor vuelve a revisar todo al guardar).
    const missing = fields.find((f) => !spec[f]);
    if (missing) {
      setTab('settings');
      setFieldError({ field: missing, text: (t.sheets.errors as Record<string, string>)['validation.missing_value'] ?? '' });
      focusField(missing);
      return;
    }
    setBusy(true);
    setError(null);
    setFieldError(null);
    try {
      await p.save(isBlank(spec) ? null : spec, applyAll);
      p.onClose();
    } catch (err) {
      const field = err instanceof ApiError ? err.extra.field : undefined;
      if (field === 'f1' || field === 'f2') {
        setTab('settings');
        setFieldError({ field, text: p.describeError(err) });
        focusField(field);
      } else setError(p.describeError(err));
    } finally {
      setBusy(false);
    }
  };

  const formId = `${uid}-form`;
  const Icon = ICONS[v.error_style];
  return (
    <Modal title={s.title} onClose={p.onClose} footer={
      <>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={() => {
          setV(BLANK_RULE);
          setApplyAll(false);
          setError(null);
          setFieldError(null);
        }}>{s.clearAll}</button>
        <span className="rc-sheet-filter__foot-actions">
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onClose}>{t.sheets.cancel}</button>
          <button type="submit" form={formId} className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
        </span>
      </>
    }>
      <form id={formId} className="rc-sheet-filter rc-validation" onSubmit={(e) => void submit(e)} aria-busy={busy} noValidate>
        <div role="tablist" aria-label={s.title} className="rc-sheet-filter__tabs" onKeyDown={onTabKey}>
          {TABS.map((k) => (
            <button key={k} type="button" role="tab" id={`${uid}-tab-${k}`} aria-selected={tab === k} aria-controls={`${uid}-panel-${k}`} tabIndex={tab === k ? 0 : -1}
              className={`rc-sheet-filter__tab${tab === k ? ' is-on' : ''}`} onClick={() => setTab(k)}>
              {s.tabs[k]}
            </button>
          ))}
        </div>
        {tab === 'settings' && (
          <div role="tabpanel" id={`${uid}-panel-settings`} aria-labelledby={`${uid}-tab-settings`} className="rc-form">
            <p className="rc-field__label">{s.criteria}</p>
            <label className="rc-field">
              <span className="rc-field__label">{s.allow}</span>
              <select className="rc-input" value={v.kind} onChange={(e) => setKind(e.target.value as ValidationKind)}>
                {KINDS.map((k) => <option key={k} value={k}>{s.kinds[k]}</option>)}
              </select>
            </label>
            {v.kind !== 'any' && (
              <label className="rc-check"><input type="checkbox" checked={v.allow_blank} onChange={(e) => set({ allow_blank: e.target.checked })} /> {s.ignoreBlank}</label>
            )}
            {BOUNDED.has(v.kind) && (
              <label className="rc-field">
                <span className="rc-field__label">{s.data}</span>
                <select className="rc-input" value={v.op} onChange={(e) => set({ op: e.target.value as RuleSpec['op'] })}>
                  {OPS.map((o) => <option key={o} value={o}>{s.ops[o]}</option>)}
                </select>
              </label>
            )}
            {fields.map((f) => {
              const bad = fieldError?.field === f;
              return (
                <div key={f} className="rc-field">
                  <label className="rc-field__label" htmlFor={`${uid}-${f}`}>{label(f)}</label>
                  <input id={`${uid}-${f}`} className="rc-input" value={v[f] ?? ''} maxLength={LIMITS.formula} spellCheck={false} autoComplete="off"
                    aria-invalid={bad || undefined} aria-describedby={bad ? `${uid}-${f}-error` : `${uid}-hint`}
                    onChange={(e) => set({ [f]: e.target.value })} />
                  {bad && <span id={`${uid}-${f}-error`} className="rc-form__error" role="alert">{fieldError.text}</span>}
                </div>
              );
            })}
            {v.kind === 'list' && (
              <label className="rc-check"><input type="checkbox" checked={v.dropdown} onChange={(e) => set({ dropdown: e.target.checked })} /> {s.inCellDropdown}</label>
            )}
            <p id={`${uid}-hint`} className="rc-list__meta">
              {hint}
              {usesFormula && <> {interpolate(s.relativeTo, { cell: p.cell })}</>}
            </p>
            {p.canApplyAll && (
              <label className="rc-check"><input type="checkbox" checked={applyAll} onChange={(e) => setApplyAll(e.target.checked)} /> {s.applyAll}</label>
            )}
          </div>
        )}
        {tab === 'input' && (
          <div role="tabpanel" id={`${uid}-panel-input`} aria-labelledby={`${uid}-tab-input`} className="rc-form">
            <label className="rc-check"><input type="checkbox" checked={v.show_input} onChange={(e) => set({ show_input: e.target.checked })} /> {s.showInput}</label>
            <p className="rc-list__meta">{s.inputIntro}</p>
            <label className="rc-field">
              <span className="rc-field__label">{s.titleLabel}</span>
              <input className="rc-input" value={v.input_title ?? ''} maxLength={LIMITS.title} disabled={!v.show_input} onChange={(e) => set({ input_title: e.target.value })} />
            </label>
            <label className="rc-field">
              <span className="rc-field__label">{s.inputMessage}</span>
              <textarea className="rc-input" rows={4} value={v.input_message ?? ''} maxLength={LIMITS.input} disabled={!v.show_input}
                onChange={(e) => set({ input_message: e.target.value })} />
            </label>
          </div>
        )}
        {tab === 'error' && (
          <div role="tabpanel" id={`${uid}-panel-error`} aria-labelledby={`${uid}-tab-error`} className="rc-form">
            <label className="rc-check"><input type="checkbox" checked={v.show_error} onChange={(e) => set({ show_error: e.target.checked })} /> {s.showError}</label>
            {v.show_error ? <p className="rc-list__meta">{s.errorIntro}</p> : <p className="rc-list__meta">{s.noErrorHint}</p>}
            <div className="rc-validation__style">
              <Icon size={28} aria-hidden="true" className={`rc-validation__icon rc-validation__icon--${v.error_style}`} />
              <label className="rc-field">
                <span className="rc-field__label">{s.style}</span>
                <select className="rc-input" value={v.error_style} disabled={!v.show_error} aria-describedby={`${uid}-style`}
                  onChange={(e) => set({ error_style: e.target.value as ErrorStyle })}>
                  {STYLES.map((x) => <option key={x} value={x}>{s.styles[x]}</option>)}
                </select>
                <span id={`${uid}-style`} className="rc-list__meta">{s.styleHints[v.error_style]}</span>
              </label>
            </div>
            <label className="rc-field">
              <span className="rc-field__label">{s.titleLabel}</span>
              <input className="rc-input" value={v.error_title ?? ''} maxLength={LIMITS.title} disabled={!v.show_error} onChange={(e) => set({ error_title: e.target.value })} />
            </label>
            <label className="rc-field">
              <span className="rc-field__label">{s.errorMessage}</span>
              <textarea className="rc-input" rows={4} value={v.error_message ?? ''} maxLength={LIMITS.error} disabled={!v.show_error}
                onChange={(e) => set({ error_message: e.target.value })} />
            </label>
          </div>
        )}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
      </form>
    </Modal>
  );
}

/** Pregunta antes de abrir el diálogo (la selección tiene varias reglas, o celdas con y sin regla), como Excel. */
export function ValidationConfirm({ text, okLabel, onOk, onClose }: { text: string; okLabel: string; onOk: () => void; onClose: () => void }) {
  const { t } = usePreferences();
  return (
    <Modal title={t.sheets.validation.title} onClose={onClose}>
      <p>{text}</p>
      <div className="rc-row">
        <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={onOk}>{okLabel}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
      </div>
    </Modal>
  );
}

/**
 * El mensaje de error de la regla cuando lo escrito no la cumple (el servidor no lo guardó). Como Excel: «Detener»
 * ofrece Reintentar o Cancelar; «Advertencia», ¿Desea continuar? Sí, No o Cancelar; «Información», Aceptar o Cancelar.
 * Reintentar y No vuelven a la celda con lo escrito; Sí y Aceptar lo guardan de todos modos.
 */
export function ValidationAlert({ style, title, text, cell, onRetry, onAccept, onCancel }: {
  style: ErrorStyle; title: string | null; text: string | null; cell: string; onRetry: () => void; onAccept: () => void; onCancel: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.validation;
  const Icon = ICONS[style];
  return (
    <Modal title={title || s.alertTitle} onClose={onCancel}>
      <div className={`rc-validation-alert rc-validation-alert--${style}`} role="alert">
        <Icon size={30} aria-hidden="true" />
        <div>
          <p>{text || s.defaultError}</p>
          {style === 'warning' && <p>{s.continueQ}</p>}
          <p className="rc-list__meta">{interpolate(s.inCell, { cell })}</p>
        </div>
      </div>
      <div className="rc-row">
        {style === 'stop' && (
          <>
            <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={onRetry}>{s.retry}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onCancel}>{t.sheets.cancel}</button>
          </>
        )}
        {style === 'warning' && (
          <>
            <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={onAccept}>{s.yes}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onRetry}>{s.no}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onCancel}>{t.sheets.cancel}</button>
          </>
        )}
        {style === 'information' && (
          <>
            <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={onAccept}>{s.accept}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onCancel}>{t.sheets.cancel}</button>
          </>
        )}
      </div>
    </Modal>
  );
}

/** Dónde se abre la lista: el borde de la celda (en píxeles de la pantalla). */
export type ListAnchor = { left: number; top: number; bottom: number; width: number };
const ITEM_H = 28;
const VISIBLE = 8;

/**
 * La lista desplegable de una celda con validación de lista (la flecha junto a la celda o Alt+↓). Se maneja con el
 * teclado (flechas, Inicio, Fin, Re Pág, Av Pág, la primera letra, Enter y Escape) o con el puntero.
 */
export function ValidationList({ label, items, truncated, current, anchor, onPick, onClose }: {
  label: string; items: ListChoice[]; truncated: boolean; current: string; anchor: ListAnchor | null;
  onPick: (item: ListChoice) => void; onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.validation;
  const uid = useId();
  const [at, setAt] = useState(() => {
    const now = current.trim().toLowerCase();
    return Math.max(0, items.findIndex((x) => x.text.trim().toLowerCase() === now));
  });
  const boxRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    boxRef.current?.querySelector<HTMLElement>('[role=listbox], .rc-validation-list__empty')?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    document.getElementById(`${uid}-${at}`)?.scrollIntoView?.({ block: 'nearest' });
  }, [at, uid]);

  const onKey = (e: KeyboardEvent<HTMLElement>) => {
    const last = items.length - 1;
    const move = (i: number) => {
      e.preventDefault();
      setAt(Math.max(0, Math.min(last, i)));
    };
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      onClose();
    } else if (e.key === 'Tab') {
      e.preventDefault();
      onClose();
    } else if (last < 0) {
      // Lista vacía: solo se cierra.
    } else if (e.key === 'ArrowDown') move(at + 1);
    else if (e.key === 'ArrowUp') move(at - 1);
    else if (e.key === 'Home') move(0);
    else if (e.key === 'End') move(last);
    else if (e.key === 'PageDown') move(at + VISIBLE - 1);
    else if (e.key === 'PageUp') move(at - VISIBLE + 1);
    else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      const item = items[at];
      if (item) onPick(item);
    } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      // La primera letra salta al siguiente elemento que empieza con ella.
      const ch = e.key.toLowerCase();
      for (let k = 1; k <= items.length; k++) {
        const i = (at + k) % items.length;
        if (items[i]!.text.trim().toLowerCase().startsWith(ch)) {
          move(i);
          break;
        }
      }
    }
  };

  // Debajo de la celda (o encima, si abajo no cabe), alineada a su izquierda y sin salirse de la pantalla.
  const width = Math.min(360, Math.max(140, (anchor?.width ?? 140) + 18));
  const height = Math.min(items.length || 1, VISIBLE) * ITEM_H + 12 + (truncated ? 28 : 0);
  const vw = typeof window === 'undefined' ? 1024 : window.innerWidth;
  const vh = typeof window === 'undefined' ? 768 : window.innerHeight;
  const below = !anchor || anchor.bottom + height + 8 <= vh || anchor.top < height + 8;
  const style: CSSProperties = {
    width, left: Math.max(8, Math.min(anchor?.left ?? 16, vw - width - 8)),
    ...(below ? { top: Math.min(anchor ? anchor.bottom + 1 : 120, Math.max(8, vh - height - 8)) } : { bottom: vh - (anchor?.top ?? 0) + 1 }),
  };
  return (
    <>
      <div className="rc-validation-list__backdrop" aria-hidden="true" onPointerDown={onClose} />
      <div ref={boxRef} className="rc-validation-list" style={style}>
        {items.length > 0 ? (
          <ul role="listbox" tabIndex={0} aria-label={label} aria-activedescendant={`${uid}-${at}`} onKeyDown={onKey} style={{ maxHeight: VISIBLE * ITEM_H + 4 }}>
            {items.map((x, i) => (
              <li key={i} id={`${uid}-${i}`} role="option" aria-selected={i === at} className={i === at ? 'is-on' : undefined}
                onPointerDown={(e) => e.preventDefault()} onPointerMove={() => i !== at && setAt(i)} onClick={() => onPick(x)}>
                {x.text || <span className="rc-list__meta">{s.emptyItem}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="rc-validation-list__empty" tabIndex={-1} aria-label={label} onKeyDown={onKey}>{s.listEmpty}</p>
        )}
        {truncated && <p className="rc-validation-list__note">{interpolate(s.listTruncated, { n: items.length })}</p>}
      </div>
    </>
  );
}
