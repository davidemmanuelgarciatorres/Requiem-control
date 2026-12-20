import { useEffect, useId, useMemo, useState, type FormEvent } from 'react';
import { ArrowDownAZ, ArrowDownZA, FunnelX } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { rectLabel } from './model/a1';
import { parseSheetRange } from './model/filter';
import { NUMBER_FORMATS } from './model/numfmt';
import {
  DATE_LEVELS, fieldOfLevel, kindOf, NEEDS_BASE, optionsOf, PIVOT_FUNCS, PIVOT_SHOW, VALUES, type DateLevel, type FieldOptions, type Grouping, type Pivot,
  type PivotFn, type PivotItem, type PivotShow, type ValueField,
} from './model/pivots';
import type { SheetMeta } from './model/types';

/** Dónde va una tabla dinámica: una celda de una hoja, o «new» (una hoja nueva, en A3 como Excel). */
export type PivotPlace = { sheet: string; r: number; c: number };
export const NEW_SHEET_PLACE: PivotPlace = { sheet: 'new', r: 2, c: 0 };

/**
 * Insertar → Tabla dinámica («Crear tabla dinámica»), Cambiar origen de datos y Mover tabla dinámica, como en Excel: el
 * origen (un rango con su hoja o el nombre de una tabla; el servidor lo revisa) y el destino (una hoja nueva o una
 * celda de una hoja). Si en el destino hay datos, pide confirmación para reemplazarlos.
 */
export function PivotPlaceDialog(p: {
  mode: 'create' | 'source' | 'move';
  /** Insertar → Gráfico dinámico: la tabla dinámica se crea con su gráfico. */
  chart?: boolean;
  workbookId: string;
  sheets: SheetMeta[];
  current: string;
  initialSource: string;
  initialLocation: string;
  describeError: (e: unknown) => string;
  save: (q: { source: string; place: PivotPlace | null }, overwrite: boolean) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.pivots;
  const uid = useId();
  const [source, setSource] = useState(p.initialSource);
  const [where, setWhere] = useState<'new' | 'existing'>(p.mode === 'move' ? 'existing' : 'new');
  const [location, setLocation] = useState(p.initialLocation);
  const [error, setError] = useState<{ field: 'source' | 'location' | null; text: string } | null>(null);
  const [replace, setReplace] = useState<string | null>(null); // el rango con datos que se reemplazaría
  const [busy, setBusy] = useState(false);
  const title = p.mode === 'create' ? (p.chart ? s.createChartTitle : s.createTitle) : p.mode === 'source' ? s.changeSourceTitle : s.moveTitle;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      let clean = source.trim();
      if (p.mode !== 'move') {
        if (!clean) throw Object.assign(new Error(s.needSource), { field: 'source' as const });
        try {
          clean = (await sheetsApi.pivotSource(p.workbookId, clean)).source;
        } catch (err) {
          throw Object.assign(new Error(p.describeError(err)), { field: 'source' as const });
        }
      }
      let place: PivotPlace | null = null;
      if (p.mode !== 'source') {
        if (where === 'new') place = NEW_SHEET_PLACE;
        else {
          const ref = parseSheetRange(location, p.sheets, p.current);
          if (!ref) throw Object.assign(new Error(s.badLocation), { field: 'location' as const });
          place = { sheet: ref.sheet, r: ref.rect.r0, c: ref.rect.c0 };
        }
      }
      await p.save({ source: clean, place }, replace !== null);
      p.onClose();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'sheet.pivot_not_empty') {
        const r = Array.isArray(err.extra.range) ? (err.extra.range as number[]) : null;
        setReplace(r && r.length === 4 ? rectLabel({ r0: r[0]!, c0: r[1]!, r1: r[2]!, c1: r[3]! }, 1_048_576, 16_384) : '');
      } else {
        const field = (err as { field?: 'source' | 'location' }).field ?? null;
        setError({ field, text: field ? (err as Error).message : p.describeError(err) });
      }
      setBusy(false);
    }
  };
  const radios = p.mode !== 'source' && (
    <fieldset className="rc-sheet-fieldset">
      <legend className="rc-field__label">{p.mode === 'move' ? s.moveWhere : s.where}</legend>
      {(['new', 'existing'] as const).map((w) => (
        <label key={w} className="rc-sheet-check">
          <input type="radio" name={`${uid}-where`} value={w} checked={where === w} onChange={() => { setWhere(w); setError(null); setReplace(null); }} />
          {w === 'new' ? s.newSheet : s.existing}
        </label>
      ))}
    </fieldset>
  );
  return (
    <Modal title={title} onClose={p.onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        {p.mode !== 'move' && (
          <>
            <label className="rc-field" htmlFor={`${uid}-source`}>
              <span className="rc-field__label">{s.source}</span>
              <input id={`${uid}-source`} className="rc-input" value={source} spellCheck={false} autoComplete="off" aria-invalid={error?.field === 'source' || undefined}
                aria-describedby={`${uid}-hint${error?.field === 'source' ? ` ${uid}-error` : ''}`}
                onChange={(e) => { setSource(e.target.value); setError(null); }} onFocus={(e) => e.currentTarget.select()} />
            </label>
            <p id={`${uid}-hint`} className="rc-field__hint">{s.sourceHint}</p>
          </>
        )}
        {radios}
        {p.mode !== 'source' && where === 'existing' && (
          <label className="rc-field" htmlFor={`${uid}-location`}>
            <span className="rc-field__label">{s.location}</span>
            <input id={`${uid}-location`} className="rc-input" value={location} spellCheck={false} autoComplete="off" aria-invalid={error?.field === 'location' || undefined}
              aria-describedby={error?.field === 'location' ? `${uid}-error` : undefined}
              onChange={(e) => { setLocation(e.target.value); setError(null); setReplace(null); }} onFocus={(e) => e.currentTarget.select()} />
          </label>
        )}
        {error && <p id={`${uid}-error`} className="rc-form__error" role="alert">{error.text}</p>}
        {replace !== null && <p className="rc-form__error" role="alert">{interpolate(s.replaceConfirm, { range: replace })}</p>}
        <div className="rc-row">
          <button type="submit" className={`rc-btn ${replace !== null ? 'rc-btn--danger' : 'rc-btn--primary'} rc-btn--sm`} disabled={busy}>
            {replace !== null ? s.replace : s.ok}
          </button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Los campos que pueden ser campo base (los de filas y columnas, sin «Σ Valores»). */
const baseFields = (p: Pivot) => [...p.rows, ...p.cols].filter((f) => f !== VALUES);

/** Configuración de campo de valor: nombre, cómo se resume, «Mostrar valores como» (con su campo base) y formato. */
export function ValueFieldDialog({ pivot, index, save, describeError, onClose }: {
  pivot: Pivot;
  index: number;
  save: (patch: Partial<ValueField>) => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.pivots;
  const uid = useId();
  const v = pivot.values[index]!;
  const bases = baseFields(pivot);
  const [name, setName] = useState(v.name || `${s.fnPrefix[v.fn]} ${v.field}`);
  const [fn, setFn] = useState<PivotFn>(v.fn);
  const [show, setShow] = useState<PivotShow>(v.show);
  const [base, setBase] = useState<string>(v.base ?? bases[0] ?? '');
  const [fmt, setFmt] = useState<string>(v.fmt ?? '');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Al cambiar la función, el nombre sigue a la función si no se había escrito uno propio (como Excel).
  const auto = (f: PivotFn) => `${s.fnPrefix[f]} ${v.field}`;
  const pickFn = (f: PivotFn) => {
    if (name === auto(fn)) setName(auto(f));
    setFn(f);
  };
  const needsBase = NEEDS_BASE.has(show);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (needsBase && !base) return setError(s.needBase);
    setBusy(true);
    setError(null);
    try {
      await save({ fn, show, base: needsBase ? base : null, name: name.trim() === auto(fn) ? '' : name.trim(), fmt: fmt || null });
      onClose();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  return (
    <Modal title={s.valueTitle} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <p className="rc-field__hint">{interpolate(s.sourceName, { name: v.field })}</p>
        <label className="rc-field" htmlFor={`${uid}-name`}>
          <span className="rc-field__label">{s.customName}</span>
          <input id={`${uid}-name`} className="rc-input" value={name} maxLength={255} autoComplete="off" onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="rc-field" htmlFor={`${uid}-fn`}>
          <span className="rc-field__label">{s.summarizeBy}</span>
          <select id={`${uid}-fn`} className="rc-input" value={fn} onChange={(e) => pickFn(e.target.value as PivotFn)}>
            {PIVOT_FUNCS.map((f) => <option key={f} value={f}>{s.fns[f]}</option>)}
          </select>
        </label>
        <label className="rc-field" htmlFor={`${uid}-show`}>
          <span className="rc-field__label">{s.showAs}</span>
          <select id={`${uid}-show`} className="rc-input" value={show} onChange={(e) => { setShow(e.target.value as PivotShow); setError(null); }}>
            {PIVOT_SHOW.map((x) => <option key={x} value={x}>{s.show[x]}</option>)}
          </select>
        </label>
        {needsBase && (
          <label className="rc-field" htmlFor={`${uid}-base`}>
            <span className="rc-field__label">{s.baseField}</span>
            <select id={`${uid}-base`} className="rc-input" value={base} onChange={(e) => { setBase(e.target.value); setError(null); }}>
              {!bases.length && <option value="">—</option>}
              {bases.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
          </label>
        )}
        <label className="rc-field" htmlFor={`${uid}-fmt`}>
          <span className="rc-field__label">{s.numberFormat}</span>
          <select id={`${uid}-fmt`} className="rc-input" value={fmt} onChange={(e) => setFmt(e.target.value)}>
            <option value="">{s.fmtSource}</option>
            {Object.entries(NUMBER_FORMATS).filter(([k]) => k !== 'text').map(([k, f]) => (
              <option key={k} value={f}>{t.sheets.numberFormats[k as keyof typeof NUMBER_FORMATS]}</option>
            ))}
            {fmt && !Object.values(NUMBER_FORMATS).includes(fmt as never) && <option value={fmt}>{fmt}</option>}
          </select>
        </label>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Configuración de campo (filas, columnas o filtros): subtotales, orden (por la etiqueta o por un campo de valores) y,
 * en el campo mismo (no en una parte de una fecha agrupada), agrupar fechas o números. */
export function FieldSettingsDialog({ pivot, level, save, describeError, onClose }: {
  pivot: Pivot;
  level: string;
  save: (next: Pivot) => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.pivots;
  const uid = useId();
  const field = fieldOfLevel(level);
  const own = optionsOf(pivot, level);
  const kind = kindOf(pivot, field);
  const canGroup = level === field && (kind === 'd' || kind === 'n');
  const g0 = optionsOf(pivot, field).group;
  const [subtotals, setSubtotals] = useState(own.subtotals);
  const [sort, setSort] = useState(own.sort);
  const [sortBy, setSortBy] = useState(own.sort_by === null ? '' : String(own.sort_by));
  const [group, setGroup] = useState<'none' | 'date' | 'number'>(g0?.kind ?? 'none');
  const [parts, setParts] = useState<Set<DateLevel>>(new Set(g0?.kind === 'date' ? g0.by : ['months']));
  const [start, setStart] = useState(g0?.start === null || g0?.start === undefined ? '' : String(g0.start));
  const [end, setEnd] = useState(g0?.end === null || g0?.end === undefined ? '' : String(g0.end));
  const [step, setStep] = useState(String(g0?.step ?? 10));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const num = (x: string) => (x.trim() === '' ? null : Number(x.replace(',', '.')));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    let grouping: Grouping | null = null;
    if (canGroup && group === 'date') {
      if (!parts.size) return setError(s.groupNeedsDates);
      grouping = { kind: 'date', by: DATE_LEVELS.filter((x) => parts.has(x)), start: null, end: null, step: 10 };
    } else if (canGroup && group === 'number') {
      const a = num(start);
      const b = num(end);
      const st = num(step);
      if ((a !== null && !Number.isFinite(a)) || (b !== null && !Number.isFinite(b)) || st === null || !Number.isFinite(st) || st <= 0 || (a !== null && b !== null && a >= b)) {
        return setError(s.groupBadRange);
      }
      grouping = { kind: 'number', by: ['months'], start: a, end: b, step: st };
    }
    const mine: Partial<FieldOptions> = { subtotals, sort, sort_by: sortBy === '' ? null : Number(sortBy) };
    let next: Pivot = { ...pivot, fields: { ...pivot.fields, [level]: { ...own, ...mine } } };
    if (canGroup) {
      const before = JSON.stringify(g0 ?? null);
      if (before !== JSON.stringify(grouping)) {
        // Al cambiar el agrupamiento, los niveles de fecha cambian: se olvida lo oculto y contraído de los anteriores.
        const fields = Object.fromEntries(Object.entries(next.fields).filter(([k]) => !k.startsWith(`${field}|`)));
        next = { ...next, fields: { ...fields, [field]: { ...optionsOf(next, field), group: grouping, hidden: [], collapsed: [] } } };
      }
    }
    setBusy(true);
    setError(null);
    try {
      await save(next);
      onClose();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  const caption = (i: number) => {
    const v = pivot.values[i]!;
    return v.name || `${s.fnPrefix[v.fn]} ${v.field}`;
  };
  return (
    <Modal title={`${s.fieldTitle}: ${level.includes('|') ? `${field} (${s.dateParts[level.split('|')[1] as DateLevel] ?? level})` : field}`} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <label className="rc-sheet-check">
          <input type="checkbox" checked={subtotals} onChange={(e) => setSubtotals(e.target.checked)} />
          {s.subtotals}
        </label>
        <fieldset className="rc-sheet-fieldset">
          <legend className="rc-field__label">{s.sort}</legend>
          {(['asc', 'desc'] as const).map((x) => (
            <label key={x} className="rc-sheet-check">
              <input type="radio" name={`${uid}-sort`} checked={sort === x} onChange={() => setSort(x)} />
              {x === 'asc' ? s.sortAsc : s.sortDesc}
            </label>
          ))}
          <label className="rc-field" htmlFor={`${uid}-by`}>
            <span className="rc-field__label">{s.sortBy}</span>
            <select id={`${uid}-by`} className="rc-input" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
              <option value="">{s.byLabel}</option>
              {pivot.values.map((_, i) => <option key={i} value={String(i)}>{caption(i)}</option>)}
            </select>
          </label>
        </fieldset>
        {canGroup && (
          <fieldset className="rc-sheet-fieldset">
            <legend className="rc-field__label">{s.group}</legend>
            <label className="rc-sheet-check">
              <input type="radio" name={`${uid}-group`} checked={group === 'none'} onChange={() => { setGroup('none'); setError(null); }} />
              {s.groupNone}
            </label>
            <label className="rc-sheet-check">
              <input type="radio" name={`${uid}-group`} checked={group === (kind === 'd' ? 'date' : 'number')}
                onChange={() => { setGroup(kind === 'd' ? 'date' : 'number'); setError(null); }} />
              {kind === 'd' ? s.groupDates : s.groupNumbers}
            </label>
            {group === 'date' && (
              <div className="rc-sheet-pivot__parts">
                {DATE_LEVELS.map((x) => (
                  <label key={x} className="rc-sheet-check">
                    <input type="checkbox" checked={parts.has(x)} onChange={() => {
                      setError(null);
                      setParts((prev) => {
                        const n = new Set(prev);
                        if (n.has(x)) n.delete(x);
                        else n.add(x);
                        return n;
                      });
                    }} />
                    {s.dateParts[x]}
                  </label>
                ))}
              </div>
            )}
            {group === 'number' && (
              <div className="rc-sheet-pivot__range">
                {([[s.start, start, setStart], [s.end, end, setEnd], [s.step, step, setStep]] as const).map(([label, value, set], i) => (
                  <label key={i} className="rc-field" htmlFor={`${uid}-n${i}`}>
                    <span className="rc-field__label">{label}</span>
                    <input id={`${uid}-n${i}`} className="rc-input" inputMode="decimal" value={value} autoComplete="off" aria-describedby={i < 2 ? `${uid}-auto` : undefined}
                      onChange={(e) => { set(e.target.value); setError(null); }} />
                  </label>
                ))}
                <p id={`${uid}-auto`} className="rc-field__hint">{s.autoHint}</p>
              </div>
            )}
          </fieldset>
        )}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Opciones de tabla dinámica: nombre, texto de las celdas vacías, autoajustar anchos y encabezados de campo. */
export function PivotOptionsDialog({ pivot, save, describeError, onClose }: {
  pivot: Pivot;
  save: (patch: Partial<Pivot>) => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.pivots;
  const uid = useId();
  const [name, setName] = useState(pivot.name);
  const [empty, setEmpty] = useState(pivot.empty);
  const [autofit, setAutofit] = useState(pivot.autofit);
  const [headers, setHeaders] = useState(pivot.headers);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return setError(t.sheets.errors['sheet.pivot_invalid']);
    setBusy(true);
    setError(null);
    try {
      await save({ name: name.trim(), empty, autofit, headers });
      onClose();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  return (
    <Modal title={s.optionsTitle} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <label className="rc-field" htmlFor={`${uid}-name`}>
          <span className="rc-field__label">{s.name}</span>
          <input id={`${uid}-name`} className="rc-input" value={name} maxLength={255} autoComplete="off" onChange={(e) => { setName(e.target.value); setError(null); }} />
        </label>
        <label className="rc-field" htmlFor={`${uid}-empty`}>
          <span className="rc-field__label">{s.emptyText}</span>
          <input id={`${uid}-empty`} className="rc-input" value={empty} maxLength={255} autoComplete="off" onChange={(e) => setEmpty(e.target.value)} />
        </label>
        <label className="rc-sheet-check">
          <input type="checkbox" checked={autofit} onChange={(e) => setAutofit(e.target.checked)} />
          {s.autofit}
        </label>
        <label className="rc-sheet-check">
          <input type="checkbox" checked={headers} onChange={(e) => setHeaders(e.target.checked)} />
          {s.headers}
        </label>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Cuántos elementos se dibujan a la vez (el resto aparece al buscar). */
const SHOW_MAX = 1000;

/**
 * El botón de filtro de un campo de una tabla dinámica: ordenar de A a Z o de Z a A, y elegir los elementos que se ven
 * (con buscador y «Seleccionar todo»). En el diseño compacto, el de «Etiquetas de fila» deja elegir el campo, como
 * Excel. Los elementos los da el servidor (también los ocultos).
 */
export function PivotFilterMenu(p: {
  workbookId: string;
  sheetId: string;
  pivot: Pivot;
  levels: string[];
  anchor: { x: number; y: number } | null;
  apply: (level: string, hidden: string[]) => Promise<void>;
  sort: (level: string, order: 'asc' | 'desc') => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.pivots;
  const uid = useId();
  const [level, setLevel] = useState(p.levels[0] ?? '');
  // Los elementos del campo elegido (mientras llegan los de otro campo, no se muestran los anteriores).
  const [data, setData] = useState<{ level: string; items: PivotItem[]; truncated: boolean } | null>(null);
  const items = data?.level === level ? data.items : null;
  const truncated = data?.level === level && data.truncated;
  const [shown, setShown] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { workbookId, sheetId, describeError } = p;
  const pivotId = p.pivot.id;
  useEffect(() => {
    let live = true;
    sheetsApi.pivotItems(workbookId, sheetId, pivotId, level).then((res) => {
      if (!live) return;
      setData({ level, items: res.items, truncated: res.truncated });
      setShown(new Set(res.items.filter((x) => !x.hidden).map((x) => x.key)));
    }, (e: unknown) => { if (live) setError(describeError(e)); });
    return () => { live = false; };
  }, [workbookId, sheetId, pivotId, level, describeError]);

  const q = query.trim().toLocaleLowerCase();
  const matches = useMemo(() => (items ?? []).filter((x) => !q || x.label.toLocaleLowerCase().includes(q)), [items, q]);
  const allOn = matches.length > 0 && matches.every((x) => shown.has(x.key));
  const noneOn = matches.every((x) => !shown.has(x.key));
  const levelName = (l: string) => (l.includes('|') ? `${fieldOfLevel(l)} (${s.dateParts[l.split('|')[1] as DateLevel] ?? l})` : l);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      p.onClose();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!items) return;
    if (!items.some((x) => shown.has(x.key))) return setError(s.needOne);
    void run(() => p.apply(level, items.filter((x) => !shown.has(x.key)).map((x) => x.key)));
  };
  const toggle = (k: string) => {
    setError(null);
    setShown((prev) => {
      const n = new Set(prev);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });
  };
  const toggleAll = () => {
    setError(null);
    setShown((prev) => {
      const n = new Set(prev);
      for (const x of matches) {
        if (allOn) n.delete(x.key);
        else n.add(x.key);
      }
      return n;
    });
  };
  const filtered = optionsOf(p.pivot, level).hidden.length > 0;
  const formId = `${uid}-form`;
  return (
    <Modal title={interpolate(s.filterTitle, { name: levelName(level) })} onClose={p.onClose} anchor={p.anchor}
      footer={
        <>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm rc-sheet-filter__clear" disabled={busy || !filtered} onClick={() => void run(() => p.apply(level, []))}>
            <FunnelX size={15} aria-hidden="true" /> {s.clearFilter}
          </button>
          <span className="rc-sheet-filter__foot-actions">
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onClose}>{t.sheets.cancel}</button>
            <button type="submit" form={formId} className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy || !items}>{s.ok}</button>
          </span>
        </>
      }>
      {p.levels.length > 1 && (
        <label className="rc-field" htmlFor={`${uid}-level`}>
          <span className="rc-field__label">{s.field}</span>
          <select id={`${uid}-level`} className="rc-input" value={level} onChange={(e) => { setLevel(e.target.value); setQuery(''); setError(null); }}>
            {p.levels.map((l) => <option key={l} value={l}>{levelName(l)}</option>)}
          </select>
        </label>
      )}
      <div className="rc-sheet-filter__sort">
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={() => void run(() => p.sort(level, 'asc'))}>
          <ArrowDownAZ size={15} aria-hidden="true" /> {s.sortAscItems}
        </button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={() => void run(() => p.sort(level, 'desc'))}>
          <ArrowDownZA size={15} aria-hidden="true" /> {s.sortDescItems}
        </button>
      </div>
      <form id={formId} onSubmit={submit} className="rc-sheet-filter" noValidate aria-busy={!items}>
        <input type="search" className="rc-input" aria-label={s.searchItems} placeholder={s.searchItems} value={query} onChange={(e) => setQuery(e.target.value)} />
        <label className="rc-sheet-check rc-sheet-filter__all">
          <input type="checkbox" className="rc-check" checked={allOn} ref={(el) => { if (el) el.indeterminate = !allOn && !noneOn; }} onChange={toggleAll}
            disabled={!matches.length} />
          {s.selectAll}
        </label>
        <ul className="rc-sheet-filter__list" aria-label={interpolate(s.filterTitle, { name: levelName(level) })}>
          {matches.slice(0, SHOW_MAX).map((x) => (
            <li key={x.key}>
              <label className="rc-sheet-check">
                <input type="checkbox" className="rc-check" checked={shown.has(x.key)} onChange={() => toggle(x.key)} />
                <span className="rc-sheet-filter__text">{x.label}</span>
              </label>
            </li>
          ))}
        </ul>
        {items && !matches.length && <p className="rc-field__hint">{s.noItems}</p>}
        {truncated && <p className="rc-field__hint">{interpolate(s.truncated, { n: items?.length ?? 0 })}</p>}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
      </form>
    </Modal>
  );
}
