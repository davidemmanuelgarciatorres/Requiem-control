import { useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { parseSheetRange, sheetRangeText, type SheetRange } from './model/filter';
import type { SheetMeta } from './model/types';
import type { ToolAnswer } from './TextToColumnsDialog';

export const CONSOLIDATE_FUNCTIONS = ['sum', 'count', 'average', 'max', 'min', 'product', 'count_numbers', 'stdev', 'stdevp', 'var', 'varp'] as const;
export type ConsolidateOptions = {
  function: (typeof CONSOLIDATE_FUNCTIONS)[number]; sources: SheetRange[]; top: boolean; left: boolean; dest: string; replace: boolean;
};
const MAX_SOURCES = 64;

/** Datos → Consolidar, como el cuadro de Excel: función, referencias (de cualquier hoja), rótulos y destino. */
export function ConsolidateDialog({ sheets, current, reference, dest, run, onClose }: {
  sheets: readonly SheetMeta[];
  current: string;
  /** Lo que se propone al abrir: la selección como referencia (vacío si es una celda) y la celda activa como destino. */
  reference: string;
  dest: string;
  run: (o: ConsolidateOptions) => Promise<ToolAnswer>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.consolidate;
  const [fn, setFn] = useState<ConsolidateOptions['function']>('sum');
  const [ref, setRef] = useState(reference);
  const [sources, setSources] = useState<SheetRange[]>([]);
  const [top, setTop] = useState(false);
  const [left, setLeft] = useState(false);
  const [to, setTo] = useState(dest);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  // Siempre con la hoja: las referencias suelen ser de varias.
  const label = (x: SheetRange) => sheetRangeText(x, sheets, '');
  const edited = () => {
    setError(null);
    setAsking(false);
  };
  const withRef = (): SheetRange[] | null => {
    const got = parseSheetRange(ref, sheets, current);
    if (!got) return null;
    return sources.some((x) => label(x) === label(got)) ? sources : [...sources, got];
  };
  const add = () => {
    const next = withRef();
    edited();
    if (!next) return setError(s.badRef);
    if (next.length > MAX_SOURCES) return setError(interpolate(s.tooMany, { n: MAX_SOURCES }));
    setSources(next);
    setRef('');
  };
  const submit = async (replace: boolean) => {
    // Como Excel: lo escrito en Referencia sin «Agregar» también cuenta.
    const all = ref.trim() ? withRef() : sources;
    if (!all?.length) return setError(ref.trim() ? s.badRef : s.noSource);
    setBusy(true);
    edited();
    const answer = await run({ function: fn, sources: all, top, left, dest: to, replace });
    setBusy(false);
    if (answer && 'error' in answer) setError(answer.error);
    else if (answer) setAsking(true);
  };
  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => { e.preventDefault(); void submit(false); }}>
        <label className="rc-field">
          <span className="rc-field__label">{s.function}</span>
          <select className="rc-input" value={fn} onChange={(e) => { setFn(e.target.value as ConsolidateOptions['function']); edited(); }}>
            {CONSOLIDATE_FUNCTIONS.map((f) => <option key={f} value={f}>{s.functions[f]}</option>)}
          </select>
        </label>
        <div className="rc-sheet-tool-add">
          <label className="rc-field">
            <span className="rc-field__label">{s.reference}</span>
            <input className="rc-input" value={ref} spellCheck={false} autoComplete="off" onChange={(e) => { setRef(e.target.value); edited(); }} />
          </label>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={add}>{s.add}</button>
        </div>
        <section aria-label={s.all}>
          <h3 className="rc-field__label">{s.all}</h3>
          {sources.length === 0 && <p className="rc-field__hint">{s.empty}</p>}
          <ul className="rc-sheet-cleanup">
            {sources.map((x) => (
              <li key={label(x)}>
                <span>{label(x)}</span>
                <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" aria-label={`${s.remove}: ${label(x)}`}
                  onClick={() => { setSources(sources.filter((y) => y !== x)); edited(); }}>{s.remove}</button>
              </li>
            ))}
          </ul>
        </section>
        <fieldset className="rc-sheet-fieldset">
          <legend className="rc-field__label">{s.labels}</legend>
          <label className="rc-sheet-check"><input type="checkbox" checked={top} onChange={(e) => { setTop(e.target.checked); edited(); }} />{s.top}</label>
          <label className="rc-sheet-check"><input type="checkbox" checked={left} onChange={(e) => { setLeft(e.target.checked); edited(); }} />{s.left}</label>
          <label className="rc-sheet-check"><input type="checkbox" disabled />{s.links} · {s.soon}</label>
        </fieldset>
        <label className="rc-field">
          <span className="rc-field__label">{s.dest}</span>
          <input className="rc-input" value={to} spellCheck={false} autoComplete="off" onChange={(e) => { setTo(e.target.value); edited(); }} />
        </label>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        {asking ? (
          <div role="alertdialog" aria-label={s.title} className="rc-sheet-tool-ask">
            <p>{t.sheets.replaceAsk}</p>
            <div className="rc-row">
              <button type="button" className="rc-btn rc-btn--danger rc-btn--sm" disabled={busy} onClick={() => void submit(true)}>{t.sheets.replaceOk}</button>
              <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setAsking(false)}>{t.sheets.cancel}</button>
            </div>
          </div>
        ) : (
          <div className="rc-row">
            <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
          </div>
        )}
      </form>
    </Modal>
  );
}
