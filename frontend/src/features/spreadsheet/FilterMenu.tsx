import { useId, useMemo, useState, type FormEvent, type KeyboardEvent } from 'react';
import { ArrowDown01, ArrowDown10, ArrowDownAZ, ArrowDownZA, CalendarArrowDown, CalendarArrowUp, FunnelX } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import {
  checkedFrom, conditionChoices, conditionCriteria, conditionFrom, fromDateInput, isPeriod, isRuleOp, MAX_RULE_CHARS, MAX_TOP, REL_PERIODS,
  toDateInput, valuesCriteria, type ConditionChoice, type ConditionForm, type FilterCriteria, type FilterValues, type RelPeriod, type RuleOp,
} from './model/filter';
import { builtinLists } from './model/sort';

/** Cuántos valores se dibujan a la vez en «Por valores» (el resto aparece al buscar). */
const SHOW_MAX = 1000;
type Tab = 'values' | 'condition' | 'color';
type ColorPick = { by: 'fill' | 'font'; color: string | null };

/**
 * El botón de una columna del filtro (como Excel y Google Sheets): ordenar, borrar su filtro y filtrar por valores
 * (con buscador), por condición (texto, número o fecha, una o dos condiciones con «Y»/«O», 10 mejores, promedio,
 * fechas relativas a hoy) o por color. En el teléfono se abre como hoja inferior.
 */
export function FilterMenu(p: {
  /** Título de la columna (o «Columna B» si está vacío). */
  name: string;
  values: FilterValues;
  criteria: FilterCriteria | undefined;
  dmy: boolean;
  /** Dónde se abre (debajo del botón); en el teléfono se ignora. */
  anchor: { x: number; y: number } | null;
  apply: (criteria: FilterCriteria | null) => Promise<void>;
  sort: (descending: boolean) => Promise<void>;
  clear: () => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets.filterMenu;
  const uid = useId();
  const data = p.values;
  const { criteria } = p;
  const showColor = data.colors.fill.length + data.colors.font.length > 0 || criteria?.kind === 'color';
  const tabs: Tab[] = showColor ? ['values', 'condition', 'color'] : ['values', 'condition'];
  const [tab, setTab] = useState<Tab>(() => {
    if (criteria?.kind === 'color') return 'color';
    return criteria && criteria.kind !== 'values' ? 'condition' : 'values';
  });
  const [checked, setChecked] = useState<Set<string>>(() => checkedFrom(criteria, data.items).checked);
  const [blanks, setBlanks] = useState(() => checkedFrom(criteria, data.items).blanks);
  const [query, setQuery] = useState('');
  const [form, setForm] = useState<ConditionForm>(() => conditionFrom(criteria, data.kind));
  const [color, setColor] = useState<ColorPick | null>(() => (criteria?.kind === 'color' ? { by: criteria.by, color: criteria.color } : null));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // ---- por valores
  const q = query.trim().toLocaleLowerCase();
  const matches = useMemo(() => (q ? data.items.filter((x) => x.text.toLocaleLowerCase().includes(q)) : data.items), [q, data.items]);
  const blanksShown = data.blanks > 0 && (!q || s.blanks.toLocaleLowerCase().includes(q));
  const allOn = matches.every((x) => checked.has(x.text)) && (!blanksShown || blanks);
  const noneOn = matches.every((x) => !checked.has(x.text)) && (!blanksShown || !blanks);
  const toggleAll = () => {
    const on = !allOn;
    setError(null);
    setChecked((prev) => {
      const next = new Set(prev);
      for (const x of matches) {
        if (on) next.add(x.text);
        else next.delete(x.text);
      }
      return next;
    });
    if (blanksShown) setBlanks(on);
  };
  const toggle = (text: string) => {
    setError(null);
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(text)) next.delete(text);
      else next.add(text);
      return next;
    });
  };

  // ---- por condición
  const months = useMemo(() => builtinLists(lang)[3] ?? [], [lang]);
  const choiceLabel = (c: ConditionChoice): string => {
    if (c === '') return s.none;
    if (isPeriod(c)) {
      if (c.startsWith('q')) return interpolate(s.quarter, { n: c.slice(1) });
      if (/^m\d+$/.test(c)) {
        const m = months[Number(c.slice(1)) - 1] ?? c;
        return m.charAt(0).toLocaleUpperCase() + m.slice(1);
      }
      return s.periods[c as RelPeriod];
    }
    if (data.kind === 'date' && (isRuleOp(c) || c === 'between')) return s.dateOps[c as keyof typeof s.dateOps] ?? s.ops[c];
    return s.ops[c as keyof typeof s.ops];
  };
  const choices = conditionChoices(data.kind);
  const set = (patch: Partial<ConditionForm>) => {
    setError(null);
    setForm((f) => ({ ...f, ...patch }));
  };
  const ruleChoice = isRuleOp(form.choice);
  const secondOps = choices.filter(isRuleOp);

  const valueField = (value: string, onChange: (v: string) => void, label: string, id?: string) => {
    if (data.kind === 'date') {
      return <input id={id} className="rc-input" type="date" aria-label={label} value={toDateInput(value, p.dmy)} onChange={(e) => onChange(fromDateInput(e.target.value, p.dmy))} />;
    }
    return (
      <input id={id} className="rc-input" aria-label={label} value={value} maxLength={MAX_RULE_CHARS} inputMode={data.kind === 'number' ? 'decimal' : undefined}
        onChange={(e) => onChange(e.target.value)} />
    );
  };

  // ---- acciones
  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      p.onClose();
    } catch (err) {
      setError(p.describeError(err));
      setBusy(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    let next: FilterCriteria | null;
    if (tab === 'values') {
      next = valuesCriteria(data.items, checked, blanks, data.blanks > 0);
      // «(Vacías)» solo cuenta si la columna tiene celdas vacías (si no, no se vería ninguna fila).
      if (next?.kind === 'values' && !next.items.length && !(next.blanks && data.blanks > 0)) return setError(s.pickOne);
    } else if (tab === 'condition') {
      const got = conditionCriteria(form);
      if (got.error === 'top') return setError(interpolate(s.topError, { max: form.top.percent ? 100 : MAX_TOP }));
      if (got.error) return setError(s.valueError);
      next = got.criteria;
    } else {
      if (!color) return setError(s.pickColor);
      next = { kind: 'color', ...color };
    }
    void run(() => p.apply(next));
  };

  const onTabKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const i = tabs.indexOf(tab);
    const j = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    const next = tabs[j]!;
    setTab(next);
    setError(null);
    document.getElementById(`${uid}-tab-${next}`)?.focus();
  };

  const [ascLabel, descLabel, AscIcon, DescIcon] = data.kind === 'number'
    ? [s.sortAscNumber, s.sortDescNumber, ArrowDown01, ArrowDown10]
    : data.kind === 'date' ? [s.sortAscDate, s.sortDescDate, CalendarArrowUp, CalendarArrowDown] : [s.sortAscText, s.sortDescText, ArrowDownAZ, ArrowDownZA];
  const tabLabel = { values: s.byValues, condition: s.byCondition, color: s.byColor };
  const formId = `${uid}-form`;
  const colorKey = (c: ColorPick | null) => (c ? `${c.by}:${c.color ?? ''}` : '');
  const swatch = (by: 'fill' | 'font', value: string | null, label: string) => (
    <label key={`${by}:${value ?? ''}`} className="rc-sheet-filter__swatch">
      <input type="radio" className="rc-check" name={`${uid}-color`} checked={colorKey(color) === colorKey({ by, color: value })}
        onChange={() => { setError(null); setColor({ by, color: value }); }} />
      {value ? <span className={`rc-sheet-filter__chip${by === 'font' ? ' is-font' : ''}`} style={by === 'fill' ? { background: value } : { color: value }} aria-hidden="true">{by === 'font' ? 'A' : ''}</span> : null}
      <span className={value ? 'sr-only' : undefined}>{label}</span>
    </label>
  );

  return (
    <Modal title={interpolate(s.title, { name: p.name })} onClose={p.onClose} anchor={p.anchor}
      footer={
        <>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm rc-sheet-filter__clear" disabled={busy || !criteria} onClick={() => void run(p.clear)}>
            <FunnelX size={15} aria-hidden="true" /> {interpolate(s.clear, { name: p.name })}
          </button>
          <span className="rc-sheet-filter__foot-actions">
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onClose}>{s.cancel}</button>
            <button type="submit" form={formId} className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          </span>
        </>
      }>
      <div className="rc-sheet-filter__sort">
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={() => void run(() => p.sort(false))}><AscIcon size={15} aria-hidden="true" /> {ascLabel}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={() => void run(() => p.sort(true))}><DescIcon size={15} aria-hidden="true" /> {descLabel}</button>
      </div>
      <form id={formId} onSubmit={submit} className="rc-sheet-filter" noValidate>
        <div role="tablist" aria-label={interpolate(s.title, { name: p.name })} className="rc-sheet-filter__tabs" onKeyDown={onTabKey}>
          {tabs.map((k) => (
            <button key={k} type="button" role="tab" id={`${uid}-tab-${k}`} aria-selected={tab === k} aria-controls={`${uid}-panel-${k}`} tabIndex={tab === k ? 0 : -1}
              className={`rc-sheet-filter__tab${tab === k ? ' is-on' : ''}`} onClick={() => { setTab(k); setError(null); }}>
              {tabLabel[k]}
            </button>
          ))}
        </div>
        <div role="tabpanel" id={`${uid}-panel-${tab}`} aria-labelledby={`${uid}-tab-${tab}`} className="rc-sheet-filter__panel">
          {tab === 'values' && (
            <>
              <input type="search" className="rc-input" aria-label={s.search} placeholder={s.search} value={query} onChange={(e) => setQuery(e.target.value)} />
              <label className="rc-sheet-check rc-sheet-filter__all">
                <input type="checkbox" className="rc-check" checked={allOn} ref={(el) => { if (el) el.indeterminate = !allOn && !noneOn; }} onChange={toggleAll}
                  disabled={!matches.length && !blanksShown} />
                {s.selectAll}
              </label>
              <ul className="rc-sheet-filter__list" aria-label={s.byValues}>
                {matches.slice(0, SHOW_MAX).map((x) => (
                  <li key={x.text}>
                    <label className="rc-sheet-check">
                      <input type="checkbox" className="rc-check" checked={checked.has(x.text)} onChange={() => toggle(x.text)} />
                      <span className="rc-sheet-filter__text">{x.text}</span>
                      <span className="rc-sheet-filter__count">{x.count}</span>
                    </label>
                  </li>
                ))}
                {blanksShown && (
                  <li>
                    <label className="rc-sheet-check">
                      <input type="checkbox" className="rc-check" checked={blanks} onChange={() => { setError(null); setBlanks((b) => !b); }} />
                      <span className="rc-sheet-filter__text">{s.blanks}</span>
                      <span className="rc-sheet-filter__count">{data.blanks}</span>
                    </label>
                  </li>
                )}
              </ul>
              {!matches.length && !blanksShown && <p className="rc-field__hint">{s.noMatches}</p>}
              {matches.length > SHOW_MAX && <p className="rc-field__hint">{interpolate(s.someShown, { n: SHOW_MAX, total: matches.length })}</p>}
              {data.truncated && <p className="rc-field__hint">{interpolate(s.truncated, { n: data.items.length })}</p>}
            </>
          )}
          {tab === 'condition' && (
            <>
              <select className="rc-input" aria-label={s.condition} value={form.choice} onChange={(e) => set({ choice: e.target.value as ConditionChoice })}>
                <option value="">{s.none}</option>
                {data.kind === 'date' ? (
                  <>
                    <optgroup label={s.condition}>{choices.filter((c) => isRuleOp(c) || c === 'between').map((c) => <option key={c} value={c}>{choiceLabel(c)}</option>)}</optgroup>
                    <optgroup label={s.relative}>{REL_PERIODS.map((c) => <option key={c} value={c}>{choiceLabel(c)}</option>)}</optgroup>
                    <optgroup label={s.inPeriod}>{choices.filter((c) => /^[mq]\d+$/.test(c)).map((c) => <option key={c} value={c}>{choiceLabel(c)}</option>)}</optgroup>
                  </>
                ) : (
                  choices.map((c) => <option key={c} value={c}>{choiceLabel(c)}</option>)
                )}
              </select>
              {ruleChoice && valueField(form.value, (v) => set({ value: v }), s.value)}
              {form.choice === 'between' && (
                <div className="rc-sheet-filter__pair">
                  {valueField(form.value, (v) => set({ value: v }), s.from)}
                  {valueField(form.value2, (v) => set({ value2: v }), s.to)}
                </div>
              )}
              {form.choice === 'top' && (
                <div className="rc-sheet-filter__top">
                  <select className="rc-input" aria-label={s.topShow} value={form.top.bottom ? 'bottom' : 'top'} onChange={(e) => set({ top: { ...form.top, bottom: e.target.value === 'bottom' } })}>
                    <option value="top">{s.topTop}</option>
                    <option value="bottom">{s.topBottom}</option>
                  </select>
                  <input className="rc-input" type="number" aria-label={s.topN} min={1} max={form.top.percent ? 100 : MAX_TOP} step={1} value={form.top.n}
                    onChange={(e) => set({ top: { ...form.top, n: e.target.value } })} />
                  <select className="rc-input" aria-label={s.topUnit} value={form.top.percent ? 'percent' : 'items'} onChange={(e) => set({ top: { ...form.top, percent: e.target.value === 'percent' } })}>
                    <option value="items">{s.topItems}</option>
                    <option value="percent">{s.topPercent}</option>
                  </select>
                </div>
              )}
              {ruleChoice && (
                <>
                  <fieldset className="rc-sheet-filter__join">
                    <legend className="sr-only">{s.join}</legend>
                    <label className="rc-sheet-check"><input type="radio" className="rc-check" name={`${uid}-join`} checked={!form.any} onChange={() => set({ any: false })} /> {s.and}</label>
                    <label className="rc-sheet-check"><input type="radio" className="rc-check" name={`${uid}-join`} checked={form.any} onChange={() => set({ any: true })} /> {s.or}</label>
                  </fieldset>
                  <select className="rc-input" aria-label={s.second} value={form.second} onChange={(e) => set({ second: e.target.value as '' | RuleOp })}>
                    <option value="">{s.none}</option>
                    {secondOps.map((c) => <option key={c} value={c}>{choiceLabel(c)}</option>)}
                  </select>
                  {form.second && valueField(form.secondValue, (v) => set({ secondValue: v }), s.secondValue)}
                </>
              )}
              {ruleChoice && data.kind === 'text' && <p className="rc-field__hint">{s.wildcards}</p>}
              {ruleChoice && <p className="rc-field__hint">{s.blankHint}</p>}
            </>
          )}
          {tab === 'color' && (
            <>
              {(data.colors.fill.length > 0 || color?.by === 'fill') && (
                <fieldset className="rc-sheet-filter__colors">
                  <legend className="rc-sheet-sort__legend">{s.fill}</legend>
                  {data.colors.fill.map((c) => swatch('fill', c, interpolate(s.colorName, { color: c })))}
                  {swatch('fill', null, s.noFill)}
                </fieldset>
              )}
              {(data.colors.font.length > 0 || color?.by === 'font') && (
                <fieldset className="rc-sheet-filter__colors">
                  <legend className="rc-sheet-sort__legend">{s.font}</legend>
                  {data.colors.font.map((c) => swatch('font', c, interpolate(s.colorName, { color: c })))}
                  {swatch('font', null, s.autoFont)}
                </fieldset>
              )}
            </>
          )}
        </div>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
      </form>
    </Modal>
  );
}
