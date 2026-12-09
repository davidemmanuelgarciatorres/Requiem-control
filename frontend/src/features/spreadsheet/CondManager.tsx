import { useId, useState } from 'react';
import { ArrowDown, ArrowUp, Copy, Pencil, Trash2 } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { RulePreview } from './CondRuleDialog';
import { MAX_COLS, MAX_ROWS, parseRange, rectLabel, toList } from './model/a1';
import { averageOption, rangesText, rulesIn, specOf, STYLE_TYPES, twoValues, type CfRule, type CfSpec } from './model/condformat';
import type { Dictionary } from '../../i18n/es';
import type { Op, Rect } from './model/types';

type Texts = Dictionary['sheets']['condFormat'];

/** Lo que dice la columna «Regla» del administrador (como Excel: «Valor de la celda > 10», «Barra de datos»…). */
export function describeRule(r: CfSpec, s: Texts): string {
  const d = s.desc;
  switch (r.type) {
    case 'cell': {
      const op = s.cellOps[(r.op ?? 'gt') as keyof Texts['cellOps']];
      return twoValues(r.op) ? interpolate(d.cellTwo, { op, a: r.f1 ?? '', b: r.f2 ?? '' }) : interpolate(d.cell, { op, a: r.f1 ?? '' });
    }
    case 'text': return interpolate(d.text, { op: s.textOps[(r.op ?? 'contains') as keyof Texts['textOps']], a: r.f1 ?? '' });
    case 'date': return interpolate(d.date, { period: s.periods[r.period ?? 'today'] });
    case 'top': return interpolate(r.bottom ? (r.percent ? d.bottomPct : d.bottom) : r.percent ? d.topPct : d.top, { n: r.rank ?? 10 });
    case 'average': return interpolate(d.average, { opt: s.averageOpts[averageOption(r)] });
    case 'formula': return interpolate(d.formula, { a: r.f1 ?? '' });
    case 'scale': return (r.scale?.length ?? 2) === 3 ? d.scale3 : d.scale2;
    default: return d[r.type];
  }
}

/** Rangos de «Se aplica a»: «A1:A10, C1:C5» (también con «=» y «$», como los escribe Excel). null si alguno no vale. */
export function parseRanges(text: string): Rect[] | null {
  const parts = text.replace(/^\s*=/, '').replace(/\$/g, '').split(/[,;]/).map((x) => x.trim()).filter(Boolean);
  if (!parts.length) return null;
  const out: Rect[] = [];
  for (const part of parts) {
    const r = parseRange(part, MAX_ROWS, MAX_COLS);
    if (!r) return null;
    out.push(r);
  }
  return out;
}
const label = (r: Rect) => rectLabel(r, MAX_ROWS, MAX_COLS);

/** «Se aplica a» de una regla: se guarda al salir del campo o con Enter (quien lo usa le da `key` con los rangos, así
 * vuelve a empezar cuando cambian). */
function AppliesTo({ shown, disabled, onSave, idPrefix }: { shown: string; disabled: boolean; onSave: (ranges: Rect[]) => Promise<boolean>; idPrefix: string }) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const [text, setText] = useState(shown);
  const [bad, setBad] = useState(false);
  const commit = async () => {
    if (text.trim() === shown) return;
    const ranges = parseRanges(text);
    if (!ranges) {
      setBad(true);
      return;
    }
    setBad(false);
    if (!(await onSave(ranges))) setText(shown);
  };
  return (
    <div className="rc-field rc-cf-rules__applies">
      <label className="rc-field__label" htmlFor={`${idPrefix}-applies`}>{s.appliesTo}</label>
      <input id={`${idPrefix}-applies`} className="rc-input" value={text} disabled={disabled} spellCheck={false} autoComplete="off"
        aria-invalid={bad || undefined} aria-describedby={`${idPrefix}-applies-hint`}
        onChange={(e) => setText(e.target.value)} onBlur={() => void commit()}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            void commit();
          }
        }} />
      <span id={`${idPrefix}-applies-hint`} className={bad ? 'rc-form__error' : 'rc-list__meta'} role={bad ? 'alert' : undefined}>
        {bad ? s.invalidRanges : s.appliesHint}
      </span>
    </div>
  );
}

/**
 * Administrar reglas de formato condicional (como Excel): las reglas de la selección o de toda la hoja en orden de
 * prioridad, con su vista previa y dónde se aplican. Cada cambio se guarda al momento y se puede deshacer (Ctrl+Z).
 * Las reglas llegan del servidor con sus fórmulas escritas desde la celda activa (`cell`).
 */
export function CondManager(p: {
  rules: CfRule[] | null;
  selection: Rect;
  cell: string;
  at: [number, number];
  sheet: string;
  onNew: () => void;
  onEdit: (rule: CfRule) => void;
  send: (ops: Op[]) => Promise<unknown>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const uid = useId();
  const [scope, setScope] = useState<'selection' | 'sheet'>('selection');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const all = p.rules ?? [];
  const shown = scope === 'sheet' ? all : rulesIn(all, p.selection);

  const run = async (ops: Op[]): Promise<boolean> => {
    if (busy) return false;
    setBusy(true);
    setError(null);
    try {
      await p.send(ops);
      return true;
    } catch (e) {
      setError(p.describeError(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const move = (rule: CfRule, dir: -1 | 1) => {
    const i = shown.indexOf(rule);
    const other = shown[i + dir];
    if (!other) return;
    void run([{ type: 'cf_move', sheet: p.sheet, id: rule.id, position: all.indexOf(other) }]);
  };

  return (
    <Modal wide title={s.managerTitle} onClose={p.onClose} footer={
      <span className="rc-sheet-filter__foot-actions">
        <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={p.onClose}>{s.close}</button>
      </span>
    }>
      <div className="rc-form rc-cf-manager" aria-busy={busy || !p.rules}>
        <div className="rc-cf-manager__bar">
          <label className="rc-field">
            <span className="rc-field__label">{s.showFor}</span>
            <select className="rc-input" value={scope} onChange={(e) => setScope(e.target.value as 'selection' | 'sheet')}>
              <option value="selection">{s.scopes.selection}</option>
              <option value="sheet">{s.scopes.sheet}</option>
            </select>
          </label>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onNew}>{s.newRule}</button>
        </div>
        <p className="rc-list__meta">{s.rulesCaption}</p>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        {!p.rules ? <p className="rc-list__meta">{s.loading}</p> : !shown.length ? <p className="rc-list__meta">{s.empty}</p> : (
          <ol className="rc-cf-rules">
            {shown.map((rule, i) => {
              const id = `${uid}-${rule.id}`;
              const name = describeRule(rule, s);
              return (
                <li key={rule.id} className="rc-cf-rules__item" aria-labelledby={`${id}-name`}>
                  <div className="rc-cf-rules__head">
                    <RulePreview spec={rule} sample={s.sample} empty={s.noFormat} />
                    <span id={`${id}-name`} className="rc-cf-rules__name">{name}</span>
                  </div>
                  <AppliesTo key={rangesText(rule.ranges, label)} shown={rangesText(rule.ranges, label)} disabled={busy} idPrefix={id}
                    onSave={(ranges) => run([{ type: 'cf_edit', sheet: p.sheet, id: rule.id, ranges: ranges.map(toList) }])} />
                  <div className="rc-cf-rules__actions">
                    {STYLE_TYPES.has(rule.type) && (
                      <label className="rc-check">
                        <input type="checkbox" checked={!!rule.stop} disabled={busy}
                          onChange={(e) => void run([{ type: 'cf_edit', sheet: p.sheet, id: rule.id, at: p.at, rule: { ...specOf(rule), stop: e.target.checked } }])} />
                        {' '}{s.stopIfTrue}
                      </label>
                    )}
                    <span className="rc-cf-rules__buttons">
                      <button type="button" className="rc-sheet-tool" aria-label={`${s.up}: ${name}`} title={s.up} disabled={busy || i === 0} onClick={() => move(rule, -1)}>
                        <ArrowUp size={15} aria-hidden="true" />
                      </button>
                      <button type="button" className="rc-sheet-tool" aria-label={`${s.down}: ${name}`} title={s.down} disabled={busy || i === shown.length - 1}
                        onClick={() => move(rule, 1)}>
                        <ArrowDown size={15} aria-hidden="true" />
                      </button>
                      <button type="button" className="rc-sheet-tool" aria-label={`${s.edit} ${name}`} title={s.edit} disabled={busy} onClick={() => p.onEdit(rule)}>
                        <Pencil size={15} aria-hidden="true" />
                      </button>
                      <button type="button" className="rc-sheet-tool" aria-label={`${s.duplicate}: ${name}`} title={s.duplicate} disabled={busy || rule.ranges.length > 100}
                        onClick={() => void run([{ type: 'cf_add', sheet: p.sheet, ranges: rule.ranges, at: p.at, rule: specOf(rule) }])}>
                        <Copy size={15} aria-hidden="true" />
                      </button>
                      <button type="button" className="rc-sheet-tool" aria-label={`${s.remove}: ${name}`} title={s.remove} disabled={busy}
                        onClick={() => void run([{ type: 'cf_delete', sheet: p.sheet, ids: [rule.id] }])}>
                        <Trash2 size={15} aria-hidden="true" />
                      </button>
                    </span>
                  </div>
                </li>
              );
            })}
          </ol>
        )}
        <p className="rc-list__meta">{interpolate(s.relativeTo, { cell: p.cell })}</p>
      </div>
    </Modal>
  );
}
