import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react';
import { usePreferences } from '../../app/preferences';
import { Skeleton } from '../../components/ui/States';
import { formatDate, interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { formatValue, NUMBER_FORMATS } from './model/numfmt';
import type { CellValue, HistoryEntry, Workbook, WorkbookSettings } from './model/types';

export function InfoDialog({ wb, onClose }: { wb: Workbook; onClose: () => void }) {
  const { t, lang } = usePreferences();
  const s = t.sheets;
  const when = (iso: string) => formatDate(new Date(iso), lang, { dateStyle: 'medium', timeStyle: 'short' });
  return (
    <Modal title={s.infoTitle} onClose={onClose}>
      <dl className="rc-sheet-dl">
        <dt>{s.workbookName}</dt><dd>{wb.name}</dd>
        <dt>{s.sheetsLabel}</dt><dd>{wb.sheets.length}</dd>
        <dt>{s.revisionLabel}</dt><dd>{wb.revision}</dd>
        <dt>{s.infoCreated}</dt><dd>{when(wb.created_at)}</dd>
        <dt>{s.infoUpdated}</dt><dd>{when(wb.updated_at)}</dd>
      </dl>
    </Modal>
  );
}

export function HistoryDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { t, lang } = usePreferences();
  const s = t.sheets;
  const [items, setItems] = useState<HistoryEntry[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    sheetsApi.history(id).then(setItems, () => setFailed(true));
  }, [id]);
  const kinds = s.kind as Record<string, string>;
  return (
    <Modal title={s.historyTitle} onClose={onClose}>
      {!items && !failed && <Skeleton height={120} />}
      {failed && <p className="rc-form__error" role="alert">{s.loadError}</p>}
      {items && items.length === 0 && <p className="rc-list__meta">{s.historyEmpty}</p>}
      {items && items.length > 0 && (
        <div className="rc-sheet-history" role="region" aria-label={s.historyTitle} tabIndex={0}>
          <ul className="rc-list">
            {items.map((h) => (
              <li key={h.id} className="rc-list__item">
                <div className="rc-list__main">
                  <span className="rc-list__title">{kinds[h.kind] ?? h.kind} · {interpolate(s.infoRevision, { n: h.revision })}</span>
                  <span className="rc-list__meta">
                    {formatDate(new Date(h.at), lang, { dateStyle: 'medium', timeStyle: 'short' })}
                    {h.by ? ` · ${interpolate(s.by, { name: h.by })}` : ''}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Modal>
  );
}

export function SettingsDialog({ settings, readOnly, onSave, onClose }: {
  settings: WorkbookSettings; readOnly: boolean; onSave: (s: Partial<WorkbookSettings>) => void; onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const [draft, setDraft] = useState(settings);
  return (
    <Modal title={s.settingsTitle} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); onSave(draft); onClose(); }}>
        <label className="rc-field">
          <span className="rc-field__label">{s.locale}</span>
          <select className="rc-select" value={draft.locale} disabled={readOnly} onChange={(e) => setDraft({ ...draft, locale: e.target.value as WorkbookSettings['locale'] })}>
            <option value="es-MX">Español (México)</option>
            <option value="es-ES">Español (España)</option>
            <option value="en-US">English (United States)</option>
          </select>
        </label>
        <label className="rc-field">
          <span className="rc-field__label">{s.decimal}</span>
          <select className="rc-select" value={draft.decimal} disabled={readOnly} onChange={(e) => setDraft({ ...draft, decimal: e.target.value as '.' | ',' })}>
            <option value=".">1,234.56</option>
            <option value=",">1.234,56</option>
          </select>
        </label>
        <label className="rc-sheet-check">
          <input type="checkbox" checked={draft.dmy} disabled={readOnly} onChange={(e) => setDraft({ ...draft, dmy: e.target.checked })} />
          <span>{s.dmy}</span>
        </label>
        <label className="rc-field">
          <span className="rc-field__label">{s.calc}</span>
          <select className="rc-select" value={draft.calc} disabled={readOnly} aria-describedby="rc-calc-hint"
            onChange={(e) => setDraft({ ...draft, calc: e.target.value as WorkbookSettings['calc'] })}>
            <option value="auto">{s.calcAutoLabel}</option>
            <option value="manual">{s.calcManualLabel}</option>
          </select>
          <span id="rc-calc-hint" className="rc-field__hint">{s.calcPhase}</span>
        </label>
        <div className="rc-row">
          {!readOnly && <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.saveSettings}</button>}
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.close}</button>
        </div>
      </form>
    </Modal>
  );
}

export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  const { t } = usePreferences();
  return (
    <Modal title={t.sheets.shortcutsTitle} onClose={onClose}>
      <table className="rc-sheet-shortcuts">
        <tbody>
          {t.sheets.shortcutList.map(([keys, what]) => (
            <tr key={keys}><th scope="row"><kbd>{keys}</kbd></th><td>{what}</td></tr>
          ))}
        </tbody>
      </table>
    </Modal>
  );
}

const SAMPLE: CellValue = { t: 'n', v: -1234.5678 };

export function NumberFormatDialog({ value, current, settings, onApply, onClose }: {
  value: CellValue | null; current: string | undefined; settings: WorkbookSettings; onApply: (nf: string | null) => void; onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const [code, setCode] = useState(current ?? 'General');
  const sample = value && value.t === 'n' ? value : SAMPLE;
  const preview = (() => {
    try {
      return formatValue(sample, code || 'General', settings);
    } catch {
      return '—';
    }
  })();
  return (
    <Modal title={t.sheets.cmd.numberFormat} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); onApply(code.trim() && code.trim() !== 'General' ? code.trim() : null); onClose(); }}>
        <div className="rc-sheet-formats" role="group" aria-label={t.sheets.cmd.numberFormat}>
          {Object.entries(NUMBER_FORMATS).map(([k, nf]) => (
            <button key={k} type="button" className={`rc-sheet-pop__item${nf === code ? ' is-on' : ''}`} aria-pressed={nf === code} onClick={() => setCode(nf)}>
              <span>{s.numberFormats[k as keyof typeof s.numberFormats]}</span>
              <span className="rc-list__meta">{formatValue(sample, nf, settings)}</span>
            </button>
          ))}
        </div>
        <label className="rc-field">
          <span className="rc-field__label">{s.customFormat}</span>
          <input className="rc-input" value={code} maxLength={64} spellCheck={false} onChange={(e) => setCode(e.target.value)} />
        </label>
        <p className="rc-field__hint" aria-live="polite">{s.preview}: <b>{preview}</b></p>
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.apply}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

export function ConfirmDialog({ message, onOk, onClose }: { message: string; onOk: () => void; onClose: () => void }) {
  const { t } = usePreferences();
  return (
    <Modal title={t.sheets.confirm} onClose={onClose}>
      <p>{message}</p>
      <div className="rc-row">
        <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={() => { onOk(); onClose(); }}>{t.sheets.confirm}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
      </div>
    </Modal>
  );
}

export type MenuEntry = { id: string; label: string; disabled?: boolean } | 'sep';

/** Menú contextual de celdas, filas y columnas (con teclado: flechas, Enter y Escape). */
export function ContextMenu({ x, y, label, items, onPick, onClose }: {
  x: number; y: number; label: string; items: MenuEntry[]; onPick: (id: string) => void; onClose: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: x, top: y });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    setPos({ left: Math.max(8, Math.min(x, window.innerWidth - w - 8)), top: Math.max(8, Math.min(y, window.innerHeight - h - 8)) });
    el.querySelector<HTMLButtonElement>('[role=menuitem]:not([disabled])')?.focus();
  }, [x, y]);
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) onClose();
    };
    document.addEventListener('mousedown', close);
    window.addEventListener('resize', onClose);
    return () => {
      document.removeEventListener('mousedown', close);
      window.removeEventListener('resize', onClose);
    };
  }, [onClose]);
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const list = [...e.currentTarget.querySelectorAll<HTMLButtonElement>('[role=menuitem]:not([disabled])')];
    const i = list.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      list[(i + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length]?.focus();
    } else if (e.key === 'Escape' || e.key === 'Tab') {
      e.preventDefault();
      onClose();
    }
  };
  return (
    <div ref={ref} role="menu" aria-label={label} className="rc-sheet-menu__list rc-sheet-context" style={{ left: pos.left, top: pos.top }} onKeyDown={onKey}>
      {items.map((it, i) =>
        it === 'sep' ? <div key={`sep-${i}`} role="separator" className="rc-sheet-menu__sep" /> : (
          <button key={it.id} type="button" role="menuitem" disabled={it.disabled} onClick={() => { onClose(); onPick(it.id); }}>
            <span>{it.label}</span>
          </button>
        ),
      )}
    </div>
  );
}
