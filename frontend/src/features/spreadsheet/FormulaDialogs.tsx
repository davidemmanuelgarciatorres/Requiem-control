import { useEffect, useMemo, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { Skeleton } from '../../components/ui/States';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { a1 } from './model/a1';
import type { FunctionInfo } from './model/formula';
import type { CellError, TraceResult } from './model/types';
import { recentFunctions } from './useFunctions';

const FAMILIES = ['math', 'stats', 'logic', 'text', 'date', 'lookup', 'info', 'finance', 'database', 'engineering'] as const;
const plain = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** «Insertar función»: buscar por nombre o descripción, filtrar por familia y ver la sintaxis. */
export function FunctionDialog({ fns, initialFamily, onInsert, onClose }: {
  fns: FunctionInfo[]; initialFamily?: string; onInsert: (fn: FunctionInfo) => void; onClose: () => void;
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets;
  const [query, setQuery] = useState('');
  const [family, setFamily] = useState(initialFamily ?? 'all');
  const [picked, setPicked] = useState<string | null>(null);
  const list = useMemo(() => {
    const q = plain(query.trim());
    const recent = family === 'recent' ? recentFunctions() : [];
    const shown = (f: FunctionInfo) => plain(lang === 'es' ? f.es : f.name);
    const other = (f: FunctionInfo) => plain(lang === 'es' ? f.name : f.es);
    // Al buscar, primero el nombre exacto, luego los que empiezan igual y al final las coincidencias en la descripción.
    const rank = (f: FunctionInfo) => (!q ? 0 : shown(f) === q || other(f) === q ? 0 : shown(f).startsWith(q) ? 1 : other(f).startsWith(q) ? 2
      : shown(f).includes(q) || other(f).includes(q) ? 3 : 4);
    return fns
      .filter((f) => (family === 'all' || family === 'recent' ? true : f.family === family))
      .filter((f) => family !== 'recent' || recent.includes(f.name))
      .filter((f) => !q || shown(f).includes(q) || other(f).includes(q) || plain(f.description[lang]).includes(q))
      .sort((a, b) => (family === 'recent' ? recent.indexOf(a.name) - recent.indexOf(b.name)
        : rank(a) - rank(b) || (lang === 'es' ? a.es : a.name).localeCompare(lang === 'es' ? b.es : b.name)));
  }, [fns, query, family, lang]);
  const chosen = list.find((f) => f.name === picked) ?? list[0];
  const label = (f: FunctionInfo) => (lang === 'es' ? f.es : f.name);
  return (
    <Modal title={s.cmd.insertFunction} onClose={onClose}>
      <div className="rc-row rc-fn-filters">
        <label className="sr-only" htmlFor="rc-fn-search">{s.searchFunctions}</label>
        <input id="rc-fn-search" className="rc-input rc-input--sm" placeholder={s.searchFunctions} value={query} onChange={(e) => setQuery(e.target.value)} autoComplete="off" />
        <label className="sr-only" htmlFor="rc-fn-family">{s.family}</label>
        <select id="rc-fn-family" className="rc-select" value={family} onChange={(e) => setFamily(e.target.value)}>
          <option value="all">{s.allFamilies}</option>
          <option value="recent">{s.cmd.recentFunctions}</option>
          {FAMILIES.map((f) => <option key={f} value={f}>{s.families[f]}</option>)}
        </select>
      </div>
      {fns.length === 0 ? <Skeleton height={160} /> : list.length === 0 ? <p className="rc-list__meta">{s.noFunctionsFound}</p> : (
        <div className="rc-fn-list" role="listbox" aria-label={s.cmd.insertFunction}>
          {list.map((f) => (
            <button key={f.name} type="button" role="option" aria-selected={f === chosen} className={`rc-sheet-pop__item${f === chosen ? ' is-on' : ''}`}
              onClick={() => setPicked(f.name)} onDoubleClick={() => onInsert(f)}>
              <b>{label(f)}</b>
              <span className="rc-list__meta">{s.families[f.family as (typeof FAMILIES)[number]] ?? f.family}</span>
            </button>
          ))}
        </div>
      )}
      {chosen && (
        <div className="rc-fn-detail">
          <p className="rc-fn-syntax"><b>{label(chosen)}</b>({chosen.args[lang]})</p>
          <p>{chosen.description[lang]}</p>
          {lang === 'es' && chosen.name !== chosen.es && <p className="rc-list__meta">{s.englishName}: {chosen.name}</p>}
          <div className="rc-row">
            <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={() => onInsert(chosen)}>{s.insertFn}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.cancel}</button>
          </div>
        </div>
      )}
    </Modal>
  );
}

/** Explicación de un error de Excel. */
export function errorHelp(errors: Record<string, string>, code: string): string {
  return errors[code] ?? code;
}

/** «Comprobar errores»: las celdas con error de la hoja, con su explicación y un botón para ir. */
export function ErrorCheckDialog({ workbookId, sheetId, onGo, onClose }: {
  workbookId: string; sheetId: string; onGo: (r: number, c: number) => void; onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const [items, setItems] = useState<CellError[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    sheetsApi.errors(workbookId, sheetId).then(setItems, () => setFailed(true));
  }, [workbookId, sheetId]);
  return (
    <Modal title={s.cmd.errorCheck} onClose={onClose}>
      {!items && !failed && <Skeleton height={100} />}
      {failed && <p className="rc-form__error" role="alert">{s.loadError}</p>}
      {items && items.length === 0 && <p>{s.noErrors}</p>}
      {items && items.length > 0 && (
        <ul className="rc-list rc-sheet-history">
          {items.map((e) => (
            <li key={`${e.r}:${e.c}`} className="rc-list__item">
              <div className="rc-list__main">
                <span className="rc-list__title">{a1(e.r, e.c)} · {e.error}</span>
                <span className="rc-list__meta">{errorHelp(s.cellErrors as Record<string, string>, e.error)}{e.i ? ` · ${e.i}` : ''}</span>
              </div>
              <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => onGo(e.r, e.c)}>{s.goToCell}</button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}

/** «Rastrear precedentes / dependientes» de la celda activa. */
export function TraceDialog({ workbookId, sheetId, r, c, onGo, onClose }: {
  workbookId: string; sheetId: string; r: number; c: number; onGo: (sheet: string, range: [number, number, number, number]) => void; onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const [data, setData] = useState<TraceResult | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    sheetsApi.trace(workbookId, sheetId, r, c).then(setData, () => setFailed(true));
  }, [workbookId, sheetId, r, c]);
  return (
    <Modal title={`${s.traceTitle} · ${a1(r, c)}`} onClose={onClose}>
      {!data && !failed && <Skeleton height={100} />}
      {failed && <p className="rc-form__error" role="alert">{s.loadError}</p>}
      {data && (
        <>
          {data.formula && <p className="rc-fn-syntax">{data.formula}</p>}
          <h3 className="rc-card__title">{s.cmd.tracePrecedents}</h3>
          {data.precedents.length === 0 ? <p className="rc-list__meta">{s.noPrecedents}</p> : (
            <ul className="rc-list">
              {data.precedents.map((p, i) => (
                <li key={`${p.label}-${i}`} className="rc-list__item">
                  <div className="rc-list__main">
                    <span className="rc-list__title">{p.label}</span>
                    <span className="rc-list__meta">{p.sheet ? p.name : p.name === null ? s.missingTable : s.missingSheet}</span>
                  </div>
                  {p.sheet && p.range && (
                    <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => onGo(p.sheet!, p.range!)}>{s.goToCell}</button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <h3 className="rc-card__title">{s.cmd.traceDependents}</h3>
          {data.dependents.length === 0 ? <p className="rc-list__meta">{s.noDependents}</p> : (
            <ul className="rc-list">
              {data.dependents.map((d) => (
                <li key={`${d.sheet}-${d.r}-${d.c}`} className="rc-list__item">
                  <div className="rc-list__main">
                    <span className="rc-list__title">{a1(d.r, d.c)}</span>
                    <span className="rc-list__meta">{d.name}</span>
                  </div>
                  <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => onGo(d.sheet, [d.r, d.c, d.r, d.c])}>{s.goToCell}</button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Modal>
  );
}
