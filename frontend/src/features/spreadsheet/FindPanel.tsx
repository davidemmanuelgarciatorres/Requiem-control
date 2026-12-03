import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { X } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { a1, area, rectLabel, toList } from './model/a1';
import { matchAt, stepMatch, type FindBy, type FindRequest, type FindResult, type FindScope, type Spot } from './model/find';
import type { Op, OpsResult, Rect, SheetMeta } from './model/types';

export type FindMode = 'find' | 'replace';

/** Lo último que se buscó: se recuerda al volver a abrir el panel (como en Excel). */
export type FindMemory = {
  query: string; replacement: string; by: FindBy; lookIn: 'formulas' | 'values'; matchCase: boolean; wholeCell: boolean; workbook: boolean;
};
export const EMPTY_FIND: FindMemory = { query: '', replacement: '', by: 'rows', lookIn: 'formulas', matchCase: false, wholeCell: false, workbook: false };

const LIST_MAX = 500;

/**
 * Inicio → Buscar y seleccionar → Buscar (Ctrl+F) / Reemplazar (Ctrl+H). Es un panel que no bloquea la hoja: se
 * puede seguir eligiendo celdas mientras está abierto. Busca en el servidor (toda la hoja, la selección o el libro,
 * no solo lo que está a la vista); reemplazar es un cambio más del libro, con deshacer.
 */
export function FindPanel({ workbookId, sheets, sheetId, rect, at, revision, mode, focusKey, readOnly, initial, onMode, onGo, replace, describeError, onClose }: {
  workbookId: string;
  sheets: SheetMeta[];
  sheetId: string;
  rect: Rect;
  at: Spot;
  revision: number;
  mode: FindMode;
  /** Cambia cuando se vuelve a pedir el panel (Ctrl+F con el panel abierto): el foco vuelve a «Buscar». */
  focusKey: number;
  readOnly: boolean;
  /** Lo que se buscó la vez anterior. */
  initial: FindMemory;
  onMode: (mode: FindMode) => void;
  onGo: (sheet: string, r: number, c: number) => void;
  replace: (op: Op) => Promise<OpsResult>;
  describeError: (e: unknown) => string;
  /** Al cerrar devuelve lo buscado, para recordarlo la próxima vez. */
  onClose: (memory: FindMemory) => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const f = s.findPanel;
  const [start] = useState(initial);
  const [query, setQuery] = useState(start.query);
  const [replacement, setReplacement] = useState(start.replacement);
  // «Selección»: la que había al abrir el panel (después, ir a cada coincidencia mueve la selección).
  const [selection] = useState<{ sheet: string; rect: Rect } | null>(() => (area(rect) > 1 ? { sheet: sheetId, rect } : null));
  const [scope, setScope] = useState<FindScope>(selection ? 'selection' : start.workbook ? 'workbook' : 'sheet');
  const [by, setBy] = useState<FindBy>(start.by);
  const [lookIn, setLookIn] = useState(start.lookIn);
  const [matchCase, setMatchCase] = useState(start.matchCase);
  const [wholeCell, setWholeCell] = useState(start.wholeCell);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [optionsOpen, setOptionsOpen] = useState(!!selection);
  const [list, setList] = useState<{ result: FindResult; workbook: boolean; look: 'formulas' | 'values' } | null>(null);
  const cache = useRef<{ key: string; result: FindResult } | null>(null);
  const queryRef = useRef<HTMLInputElement>(null);
  const replacing = mode === 'replace' && !readOnly;
  // Como en Excel, reemplazar busca solo en lo escrito (fórmulas y textos), no en lo que se ve.
  const look = replacing ? 'formulas' : lookIn;
  const order = sheets.map((x) => x.id);
  const sheetName = (id: string) => sheets.find((x) => x.id === id)?.name ?? '';

  useEffect(() => {
    queryRef.current?.focus();
    queryRef.current?.select();
  }, [focusKey]);

  const close = () => onClose({ query, replacement, by, lookIn, matchCase, wholeCell, workbook: scope === 'workbook' });

  /** Al cambiar lo que se busca, lo que se mostraba deja de valer. */
  const edit = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setList(null);
    setStatus('');
    setError(null);
  };

  const request = (): FindRequest => {
    const inSelection = scope === 'selection' && selection;
    return {
      query, by, match_case: matchCase, whole_cell: wholeCell, look_in: look,
      sheet: inSelection ? selection.sheet : sheetId,
      scope: scope === 'workbook' ? 'workbook' : 'sheet',
      ...(inSelection ? { range: toList(selection.rect) } : {}),
    };
  };
  const keyOf = (rev: number) => JSON.stringify([request(), rev]);

  /** Una acción a la vez; los botones no se desactivan mientras tanto (así no pierden el foco). */
  const running = useRef(false);
  const run = (task: () => Promise<void>) => {
    if (running.current || !query) return;
    running.current = true;
    setBusy(true);
    setError(null);
    task()
      .catch((e: unknown) => setError(describeError(e)))
      .finally(() => {
        running.current = false;
        setBusy(false);
      });
  };

  const search = async (fresh = false): Promise<FindResult> => {
    if (!fresh && cache.current?.key === keyOf(revision)) return cache.current.result;
    const result = await sheetsApi.find(workbookId, request());
    cache.current = { key: keyOf(result.revision), result };
    return result;
  };

  const notes = (res: FindResult) =>
    [res.truncated ? interpolate(f.truncated, { n: res.matches.length }) : '', res.incomplete ? f.incomplete : ''].filter(Boolean).join(' ');

  const show = (res: FindResult, i: number) => {
    const m = res.matches[i]!;
    onGo(m.sheet, m.r, m.c);
    setStatus([interpolate(f.position, { i: i + 1, n: res.matches.length }), notes(res)].filter(Boolean).join(' · '));
  };

  const step = async (dir: 1 | -1) => {
    const res = await search();
    if (!res.matches.length) setStatus([interpolate(f.notFound, { q: query }), notes(res)].filter(Boolean).join(' '));
    else show(res, stepMatch(res.matches, order, at, by, dir));
  };

  const findAll = async () => {
    const res = await search();
    setList({ result: res, workbook: scope === 'workbook', look });
    const head = res.matches.length ? interpolate(f.found, { n: res.matches.length }) : interpolate(f.notFound, { q: query });
    setStatus([head, notes(res)].filter(Boolean).join(' '));
  };

  const summary = (out: OpsResult) => {
    const info = out.info ?? {};
    const parts = [info.cells ? interpolate(f.replaced, { n: info.replaced ?? 0, cells: info.cells }) : f.nothing];
    if (info.skipped) parts.push(interpolate(f.skipped, { n: info.skipped }));
    return parts.join(' ');
  };

  /** «Reemplazar»: si la celda activa es una coincidencia, la cambia y pasa a la siguiente; si no, primero la busca. */
  const replaceOne = async () => {
    const res = await search();
    const here = matchAt(res.matches, at);
    if (here < 0) {
      await step(1);
      return;
    }
    const m = res.matches[here]!;
    const out = await replace({ type: 'replace', sheet: m.sheet, query, replacement, match_case: matchCase, whole_cell: wholeCell, cells: [{ r: m.r, c: m.c }] });
    const next = await search(true);
    if (out.info?.skipped || !next.matches.length) setStatus(summary(out));
    else show(next, stepMatch(next.matches, order, m, by, 1));
  };

  const replaceAll = async () => {
    const op: Op = { type: 'replace', query, replacement, match_case: matchCase, whole_cell: wholeCell };
    if (scope !== 'workbook') op.sheet = scope === 'selection' && selection ? selection.sheet : sheetId;
    if (scope === 'selection' && selection) op.range = toList(selection.rect);
    const out = await replace(op);
    cache.current = null;
    setList(null);
    setStatus(summary(out));
  };

  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    const ctrl = e.ctrlKey || e.metaKey;
    if (e.key === 'Escape') {
      e.stopPropagation();
      close();
    } else if (ctrl && (e.key.toLowerCase() === 'f' || e.key.toLowerCase() === 'h')) {
      e.preventDefault();
      if (e.key.toLowerCase() === 'h' && !readOnly) onMode('replace');
      queryRef.current?.focus();
      queryRef.current?.select();
    }
  };
  /** Pestañas: las flechas pasan de una a otra (patrón de pestañas de WAI-ARIA). */
  const onTabKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const next: FindMode = e.key === 'Home' ? 'find' : e.key === 'End' ? 'replace' : replacing ? 'find' : 'replace';
    onMode(next);
    document.getElementById(`rc-find-tab-${next}`)?.focus();
  };
  const onEnter = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    run(() => step(e.shiftKey ? -1 : 1));
  };

  // Al pasar de «Buscar» a «Reemplazar» cambia dónde se busca: la lista anterior ya no vale.
  const current = list && list.look === look ? list : null;
  const shown = current?.result.matches.slice(0, LIST_MAX) ?? [];
  const home = selection ? sheets.find((x) => x.id === selection.sheet) : undefined;
  const selectionLabel = selection && home ? rectLabel(selection.rect, home.row_count, home.col_count) : '';
  return (
    <section className="rc-sheet-find rc-glass rc-glass--strong" role="dialog" aria-modal="false" aria-labelledby="rc-find-title" aria-busy={busy} onKeyDown={onKeyDown}>
      <div className="rc-sheet-find__head">
        <h2 id="rc-find-title" className="rc-card__title">{replacing ? f.titleReplace : f.title}</h2>
        <button type="button" className="rc-sheet-tool" aria-label={s.close} onClick={close}><X size={16} /></button>
      </div>
      {!readOnly && (
        <div className="rc-segmented" role="tablist" aria-label={f.mode} onKeyDown={onTabKey}>
          <button type="button" role="tab" id="rc-find-tab-find" aria-selected={!replacing} aria-controls="rc-find-body" tabIndex={replacing ? -1 : 0}
            onClick={() => onMode('find')}>{s.cmd.find}</button>
          <button type="button" role="tab" id="rc-find-tab-replace" aria-selected={replacing} aria-controls="rc-find-body" tabIndex={replacing ? 0 : -1}
            onClick={() => onMode('replace')}>{s.cmd.replace}</button>
        </div>
      )}
      <div className="rc-sheet-find__body" id="rc-find-body" {...(readOnly ? {} : { role: 'tabpanel', 'aria-labelledby': replacing ? 'rc-find-tab-replace' : 'rc-find-tab-find' })}>
        <label className="rc-field">
          <span className="rc-field__label">{f.query}</span>
          <input ref={queryRef} className="rc-input" value={query} maxLength={255} autoComplete="off" spellCheck={false}
            onChange={(e) => edit(setQuery)(e.target.value)} onKeyDown={onEnter} />
        </label>
        {replacing && (
          <label className="rc-field">
            <span className="rc-field__label">{f.replacement}</span>
            <input className="rc-input" value={replacement} maxLength={255} autoComplete="off" spellCheck={false}
              onChange={(e) => setReplacement(e.target.value)} onKeyDown={onEnter} />
          </label>
        )}
        <details className="rc-sheet-find__options" open={optionsOpen} onToggle={(e) => setOptionsOpen(e.currentTarget.open)}>
          <summary>{f.options}</summary>
          <div className="rc-sheet-find__grid">
            <label className="rc-field">
              <span className="rc-field__label">{f.within}</span>
              <select className="rc-input" value={scope} onChange={(e) => edit(setScope)(e.target.value as FindScope)}>
                <option value="sheet">{f.withinSheet}</option>
                {selection && <option value="selection">{interpolate(f.withinSelection, { ref: selectionLabel })}</option>}
                <option value="workbook">{f.withinWorkbook}</option>
              </select>
            </label>
            <label className="rc-field">
              <span className="rc-field__label">{f.by}</span>
              <select className="rc-input" value={by} onChange={(e) => edit(setBy)(e.target.value as FindBy)}>
                <option value="rows">{f.byRows}</option>
                <option value="cols">{f.byCols}</option>
              </select>
            </label>
            {!replacing && (
              <label className="rc-field">
                <span className="rc-field__label">{f.lookIn}</span>
                <select className="rc-input" value={lookIn} onChange={(e) => edit(setLookIn)(e.target.value as 'formulas' | 'values')}>
                  <option value="formulas">{f.lookFormulas}</option>
                  <option value="values">{f.lookValues}</option>
                </select>
              </label>
            )}
          </div>
          <label className="rc-sheet-find__check"><input type="checkbox" checked={matchCase} onChange={(e) => edit(setMatchCase)(e.target.checked)} /> {f.matchCase}</label>
          <label className="rc-sheet-find__check"><input type="checkbox" checked={wholeCell} onChange={(e) => edit(setWholeCell)(e.target.checked)} /> {f.wholeCell}</label>
          <p className="rc-field__hint">{f.wildcards}</p>
        </details>
        <div className="rc-sheet-find__actions">
          {replacing ? (
            <>
              <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={!query} onClick={() => run(replaceAll)}>{f.replaceAll}</button>
              <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={!query} onClick={() => run(replaceOne)}>{f.replaceOne}</button>
            </>
          ) : (
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={!query} onClick={() => run(findAll)}>{f.all}</button>
          )}
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={!query} onClick={() => run(() => step(-1))}>{f.previous}</button>
          <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" disabled={!query} onClick={() => run(() => step(1))}>{f.next}</button>
        </div>
        <p className="rc-sheet-find__status" role="status">{busy ? f.searching : status}</p>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        {shown.length > 0 && (
          <ul className="rc-sheet-find__list" aria-label={f.results}>
            {shown.map((m) => (
              <li key={`${m.sheet}:${m.r}:${m.c}`}>
                <button type="button" className="rc-sheet-find__hit" onClick={() => onGo(m.sheet, m.r, m.c)}>
                  <span className="rc-sheet-find__ref">{current?.workbook ? `${sheetName(m.sheet)}!` : ''}{a1(m.r, m.c)}</span>
                  <span className="rc-sheet-find__text">{m.d}</span>
                  {m.i.startsWith('=') && <span className="rc-sheet-find__formula">{m.i}</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
        {current && current.result.matches.length > LIST_MAX && <p className="rc-field__hint">{interpolate(f.more, { n: current.result.matches.length - LIST_MAX })}</p>}
      </div>
    </section>
  );
}
