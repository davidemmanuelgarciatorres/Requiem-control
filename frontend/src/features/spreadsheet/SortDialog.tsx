import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from 'react';
import { ArrowDown, ArrowUp, Copy, Plus, Trash2 } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import type { Pos } from './Grid';
import { a1 } from './model/a1';
import {
  builtinLists, duplicateLevel, level, lineLabel, listText, MAX_LEVELS, parseList, rectOf,
  type SortBy, type SortLevel, type SortRegion, type SortSpec,
} from './model/sort';
import type { Rect } from './model/types';

type Row = SortLevel & { id: number };

const LINES_MAX = 500;
const clamp = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n));
const rangeText = (r: Rect) => (r.r0 === r.r1 && r.c0 === r.c1 ? a1(r.r0, r.c0) : `${a1(r.r0, r.c0)}:${a1(r.r1, r.c1)}`);

/**
 * Datos → Ordenar (Inicio → Ordenar y filtrar → Orden personalizado), como en Excel: varios niveles (el primero
 * manda; los siguientes deciden los empates), por valores, color de celda o de fuente, de A a Z, de Z a A o con una
 * lista personalizada; con o sin encabezados, distinguiendo mayúsculas y de arriba abajo o de izquierda a derecha.
 */
export function SortDialog({ region, active, sort, describeError, onClose }: {
  region: SortRegion;
  /** Celda activa: el primer nivel empieza en su columna (o fila). */
  active: Pos;
  sort: (spec: SortSpec) => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets.sortDialog;
  const uid = useId();
  const range = useMemo(() => rectOf(region.range), [region.range]);
  const firstLine = (o: 'rows' | 'cols') => (o === 'rows' ? clamp(active.c, range.c0, range.c1) : clamp(active.r, range.r0, range.r1));
  const nextId = useRef(1);
  const [header, setHeader] = useState(region.header);
  const [orientation, setOrientation] = useState<'rows' | 'cols'>('rows');
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [levels, setLevels] = useState<Row[]>(() => [{ ...level(firstLine('rows')), id: 0 }]);
  const [listFor, setListFor] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Después de agregar, mover o quitar un nivel, el foco va a un control que existe (no se pierde). Es estado y no una
  // referencia: el pedido llega en el mismo dibujo que el cambio, aunque la página se vuelva a dibujar justo al hacer
  // clic (con una referencia, los efectos de ese otro dibujo se lo llevaban antes de que existiera el nivel nuevo).
  // Un objeto nuevo en cada pedido: el mismo control dos veces seguidas también recibe el foco.
  const [focusTo, setFocusTo] = useState<{ id: string } | null>(null);
  useEffect(() => {
    if (focusTo) document.getElementById(focusTo.id)?.focus();
  }, [focusTo]);

  const rows = orientation === 'rows';
  const spec: SortSpec = { range, header: rows && header, orientation, caseSensitive, levels };
  const lines = useMemo(() => {
    const [lo, hi] = rows ? [range.c0, range.c1] : [range.r0, range.r1];
    return Array.from({ length: Math.min(hi - lo + 1, LINES_MAX) }, (_, i) => lo + i);
  }, [rows, range]);
  const label = (i: number) => lineLabel(i, spec, region.labels, { column: s.column, row: s.row });
  const kind = (i: number) => (rows ? region.kinds[i - range.c0] ?? 'text' : 'text');
  const colorsFor = (i: number, by: SortBy): string[] => {
    const prop = by === 'fill' ? 'fill' : 'font';
    if (rows) return region.colors[String(i)]?.[prop] ?? [];
    return [...new Set(Object.values(region.colors).flatMap((x) => x[prop]))].sort();
  };
  const byText = (by: SortBy) => (by === 'values' ? s.onValues : by === 'fill' ? s.onFill : s.onFont);
  const data = spec.header ? { ...range, r0: range.r0 + 1 } : range;
  const ids = (l: Row) => ({ line: `${uid}-line-${l.id}`, order: `${uid}-order-${l.id}` });

  const update = (id: number, patch: Partial<SortLevel>) => {
    setError(null);
    setLevels((ls) => ls.map((l) => (l.id === id ? { ...l, ...patch } : l)));
  };
  const add = (after: number, copy?: Row) => {
    if (levels.length >= MAX_LEVELS) return;
    const row: Row = { ...(copy ?? level(levels[after]?.index ?? firstLine(orientation))), id: nextId.current++ };
    if (!copy) {
      // Como Excel: un nivel nuevo empieza en la siguiente columna que todavía no se usa.
      const used = new Set(levels.map((l) => l.index));
      row.index = lines.find((i) => !used.has(i)) ?? row.index;
    }
    setFocusTo({ id: ids(row).line });
    setError(null);
    setLevels((ls) => [...ls.slice(0, after + 1), row, ...ls.slice(after + 1)]);
  };
  const move = (i: number, dir: -1 | 1) => {
    const j = i + dir;
    if (j < 0 || j >= levels.length) return;
    setFocusTo({ id: ids(levels[i]!).line });
    setLevels((ls) => {
      const out = [...ls];
      [out[i], out[j]] = [out[j]!, out[i]!];
      return out;
    });
  };
  const remove = (i: number) => {
    if (levels.length < 2) return;
    const next = levels[i + 1] ?? levels[i - 1];
    if (next) setFocusTo({ id: ids(next).line });
    setError(null);
    setLevels((ls) => ls.filter((_, k) => k !== i));
  };
  const changeOrientation = (o: 'rows' | 'cols') => {
    // Las columnas no sirven como filas (ni al revés): se empieza con un nivel nuevo.
    setOrientation(o);
    setError(null);
    setLevels([{ ...level(firstLine(o)), id: nextId.current++ }]);
  };
  const changeBy = (l: Row, by: SortBy) => {
    const colors = by === 'values' ? [] : colorsFor(l.index, by);
    update(l.id, { by, color: colors[0] ?? null, order: null, descending: false });
  };
  const changeOrder = (l: Row, v: string) => {
    if (v === 'custom') {
      setFocusTo({ id: `${uid}-list-0` });
      setListFor(l.id);
      return;
    }
    if (v === 'asc' || v === 'desc') update(l.id, { descending: v === 'desc', order: null });
    else update(l.id, { descending: v === 'listDesc' });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const dup = duplicateLevel(levels);
    if (dup >= 0) {
      const l = levels[dup]!;
      setFocusTo({ id: ids(l).line }); // el foco va al nivel repetido
      setError(interpolate(s.duplicate, { name: label(l.index), by: byText(l.by).toLowerCase() }));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await sort(spec);
      onClose();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };

  const editing = levels.find((l) => l.id === listFor);
  if (editing) {
    // Lista personalizada: Escape o «Cancelar» vuelven al diálogo «Ordenar» (no lo cierran).
    const back = () => {
      setFocusTo({ id: ids(editing).order });
      setListFor(null);
    };
    return (
      <Modal title={s.lists} onClose={back} wide>
        <ListPicker idPrefix={`${uid}-list`} initial={editing.order} lang={lang === 'en' ? 'en' : 'es'}
          onPick={(order) => {
            update(editing.id, { order, descending: false });
            back();
          }}
          onCancel={back} />
      </Modal>
    );
  }

  return (
    <Modal title={s.title} onClose={onClose} wide>
      <form className="rc-form rc-sheet-sort" onSubmit={(e) => void submit(e)} aria-busy={busy}>
        <ol className="rc-sheet-sort__levels">
          {levels.map((l, i) => {
            const id = ids(l);
            const colors = l.by === 'values' ? [] : colorsFor(l.index, l.by);
            const k = kind(l.index);
            const asc = k === 'number' ? s.ascNumber : k === 'date' ? s.ascDate : s.ascText;
            const desc = k === 'number' ? s.descNumber : k === 'date' ? s.descDate : s.descText;
            const orderValue = l.order ? (l.descending ? 'listDesc' : 'list') : l.descending ? 'desc' : 'asc';
            const n = { n: i + 1 };
            return (
              <li key={l.id} className="rc-sheet-sort__level">
                <fieldset className="rc-sheet-sort__fields">
                  <legend className="rc-sheet-sort__legend">{i === 0 ? s.sortBy : s.thenBy}</legend>
                  <label className="rc-field">
                    <span className="rc-field__label">{rows ? s.column : s.row}</span>
                    <select id={id.line} className="rc-input" value={l.index}
                      onChange={(e) => {
                        const index = Number(e.target.value);
                        update(l.id, l.by === 'values' ? { index } : { index, color: colorsFor(index, l.by)[0] ?? null });
                      }}>
                      {!lines.includes(l.index) && <option value={l.index}>{label(l.index)}</option>}
                      {lines.map((x) => <option key={x} value={x}>{label(x)}</option>)}
                    </select>
                  </label>
                  <label className="rc-field">
                    <span className="rc-field__label">{s.on}</span>
                    <select className="rc-input" value={l.by} onChange={(e) => changeBy(l, e.target.value as SortBy)}>
                      <option value="values">{s.onValues}</option>
                      <option value="fill">{s.onFill}</option>
                      <option value="color">{s.onFont}</option>
                    </select>
                  </label>
                  {l.by === 'values' ? (
                    <label className="rc-field">
                      <span className="rc-field__label">{s.order}</span>
                      <select id={id.order} className="rc-input" value={orderValue} onChange={(e) => changeOrder(l, e.target.value)}>
                        <option value="asc">{asc}</option>
                        <option value="desc">{desc}</option>
                        {l.order && <option value="list">{listText(l.order)}</option>}
                        {l.order && <option value="listDesc">{interpolate(s.listReverse, { list: listText([...l.order].reverse()) })}</option>}
                        <option value="custom">{s.customList}</option>
                      </select>
                    </label>
                  ) : (
                    <>
                      <label className="rc-field">
                        <span className="rc-field__label">{s.color}</span>
                        <span className="rc-sheet-sort__color">
                          <span className="rc-sheet-sort__swatch" style={{ background: l.color ?? 'transparent' }} aria-hidden="true" />
                          <select id={id.order} className="rc-input" value={l.color ?? ''} onChange={(e) => update(l.id, { color: e.target.value || null })}>
                            {l.color && !colors.includes(l.color) && <option value={l.color}>{l.color}</option>}
                            {colors.map((c) => <option key={c} value={c}>{c}</option>)}
                            <option value="">{s.noColor}</option>
                          </select>
                        </span>
                      </label>
                      <label className="rc-field">
                        <span className="rc-field__label">{s.position}</span>
                        <select className="rc-input" value={l.descending ? 'end' : 'start'} onChange={(e) => update(l.id, { descending: e.target.value === 'end' })}>
                          <option value="start">{rows ? s.top : s.left}</option>
                          <option value="end">{rows ? s.bottom : s.right}</option>
                        </select>
                      </label>
                    </>
                  )}
                </fieldset>
                <div className="rc-sheet-sort__actions" role="group" aria-label={interpolate(s.level, n)}>
                  <button type="button" className="rc-sheet-tool" aria-label={interpolate(s.moveUp, n)} title={interpolate(s.moveUp, n)}
                    aria-disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={16} /></button>
                  <button type="button" className="rc-sheet-tool" aria-label={interpolate(s.moveDown, n)} title={interpolate(s.moveDown, n)}
                    aria-disabled={i === levels.length - 1} onClick={() => move(i, 1)}><ArrowDown size={16} /></button>
                  <button type="button" className="rc-sheet-tool" aria-label={interpolate(s.copyLevel, n)} title={interpolate(s.copyLevel, n)}
                    aria-disabled={levels.length >= MAX_LEVELS} onClick={() => add(i, l)}><Copy size={16} /></button>
                  <button type="button" className="rc-sheet-tool" aria-label={interpolate(s.deleteLevel, n)} title={interpolate(s.deleteLevel, n)}
                    aria-disabled={levels.length < 2} onClick={() => remove(i)}><Trash2 size={16} /></button>
                </div>
              </li>
            );
          })}
        </ol>
        <div>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" aria-disabled={levels.length >= MAX_LEVELS}
            onClick={() => add(levels.length - 1)}><Plus size={16} aria-hidden="true" /> {s.addLevel}</button>
        </div>
        <label className="rc-sheet-check">
          <input type="checkbox" className="rc-check" checked={rows && header} disabled={!rows} onChange={(e) => setHeader(e.target.checked)} />
          {s.header}
        </label>
        <details className="rc-sheet-sort__options">
          <summary>{s.options}</summary>
          <div className="rc-form">
            <label className="rc-sheet-check">
              <input type="checkbox" className="rc-check" checked={caseSensitive} onChange={(e) => setCaseSensitive(e.target.checked)} />
              {s.caseSensitive}
            </label>
            <label className="rc-field">
              <span className="rc-field__label">{s.orientation}</span>
              <select className="rc-input" value={orientation} onChange={(e) => changeOrientation(e.target.value as 'rows' | 'cols')}>
                <option value="rows">{s.topToBottom}</option>
                <option value="cols">{s.leftToRight}</option>
              </select>
            </label>
          </div>
        </details>
        <p className="rc-field__hint">{interpolate(s.range, { ref: rangeText(data) })}</p>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Listas personalizadas: las de siempre (días y meses) o una escrita por la persona. */
function ListPicker({ idPrefix, initial, lang, onPick, onCancel }: {
  idPrefix: string;
  initial: string[] | null;
  lang: 'es' | 'en';
  onPick: (order: string[]) => void;
  onCancel: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.sortDialog;
  const lists = useMemo(() => builtinLists(lang), [lang]);
  const same = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i]);
  const known = initial ? lists.findIndex((l) => same(l, initial)) : 0;
  const [choice, setChoice] = useState(initial && known < 0 ? -1 : Math.max(0, known));
  const [text, setText] = useState(initial && known < 0 ? initial.join('\n') : '');
  const [error, setError] = useState<string | null>(null);
  const hint = `${idPrefix}-hint`;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const order = choice >= 0 ? lists[choice]! : parseList(text);
    if (!order.length) {
      setError(s.listEmpty);
      return;
    }
    onPick(order);
  };
  return (
    <form className="rc-form" onSubmit={submit}>
      <fieldset className="rc-sheet-sort__lists">
        <legend className="sr-only">{s.lists}</legend>
        {lists.map((l, i) => (
          <label key={l.join()} className="rc-sheet-check">
            <input id={`${idPrefix}-${i}`} type="radio" name={idPrefix} checked={choice === i} onChange={() => { setChoice(i); setError(null); }} />
            {listText(l)}
          </label>
        ))}
        <label className="rc-sheet-check">
          <input type="radio" name={idPrefix} checked={choice === -1} onChange={() => { setChoice(-1); setError(null); }} />
          {s.newList}
        </label>
      </fieldset>
      {choice === -1 && (
        <label className="rc-field">
          <span className="rc-field__label">{s.newList}</span>
          <textarea className="rc-input" rows={4} value={text} aria-describedby={hint} onChange={(e) => { setText(e.target.value); setError(null); }} />
          <span id={hint} className="rc-field__hint">{s.newListHint}</span>
        </label>
      )}
      {error && <p className="rc-form__error" role="alert">{error}</p>}
      <div className="rc-row">
        <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.useList}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onCancel}>{t.sheets.cancel}</button>
      </div>
    </form>
  );
}

/** «Advertencia antes de ordenar» de Excel: hay datos junto a la selección; ¿ampliarla o seguir solo con ella? */
export function SortWarningDialog({ onChoose, onClose }: { onChoose: (expand: boolean) => void; onClose: () => void }) {
  const { t } = usePreferences();
  const s = t.sheets.sortDialog;
  const name = useId();
  const [expand, setExpand] = useState(true);
  return (
    <Modal title={s.warnTitle} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); onChoose(expand); }}>
        <p>{s.warnText}</p>
        <fieldset className="rc-sheet-sort__lists">
          <legend className="sr-only">{s.warnTitle}</legend>
          <label className="rc-sheet-check">
            <input type="radio" name={name} checked={expand} onChange={() => setExpand(true)} />
            {s.warnExpand}
          </label>
          <label className="rc-sheet-check">
            <input type="radio" name={name} checked={!expand} onChange={() => setExpand(false)} />
            {s.warnCurrent}
          </label>
        </fieldset>
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.warnOk}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
