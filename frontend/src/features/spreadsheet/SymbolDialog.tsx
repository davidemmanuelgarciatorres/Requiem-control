import { useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { Modal } from './Chrome';
import { codeOf, findSymbols, remember, SYMBOL_GROUPS, type SymbolGroup, type SymbolInfo } from './model/symbols';

const RECENT_KEY = 'rc-sheet-symbols';

function loadRecent(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]') as unknown;
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === 'string' && x.length <= 4).slice(0, 16) : [];
  } catch {
    return [];
  }
}

/** Insertar → Símbolo, como el cuadro de Excel: grupos, búsqueda por nombre o por código (U+00A9), los usados hace poco
 * y la vista del elegido. «Insertar» lo agrega a la celda (se queda abierto, como en Excel); doble clic también. */
export function SymbolDialog({ onInsert, onClose }: { onInsert: (ch: string) => void; onClose: () => void }) {
  const { t, lang } = usePreferences();
  const s = t.sheets.symbol;
  const [group, setGroup] = useState<SymbolGroup>('common');
  const [query, setQuery] = useState('');
  const [recent, setRecent] = useState<string[]>(loadRecent);
  const list = findSymbols(query, group);
  const [chosen, setChosen] = useState<SymbolInfo | null>(null);
  const current = chosen && list.some((x) => x.ch === chosen.ch) ? chosen : list[0] ?? null;
  const nameOf = (x: SymbolInfo) => (lang === 'en' ? x.en : x.es);

  const insert = (x: SymbolInfo) => {
    onInsert(x.ch);
    const next = remember(recent, x.ch);
    setRecent(next);
    try {
      localStorage.setItem(RECENT_KEY, JSON.stringify(next));
    } catch {
      // sin almacenamiento: los recientes duran mientras el cuadro está abierto
    }
  };
  const recentInfo = recent.map((ch) => findSymbols(ch, group)[0] ?? { ch, es: codeOf(ch), en: codeOf(ch) });

  const cell = (x: SymbolInfo, key: string) => (
    <button key={key} type="button" className={`rc-sheet-symbol${current?.ch === x.ch ? ' is-active' : ''}`} aria-label={`${x.ch} ${nameOf(x)}`}
      aria-pressed={current?.ch === x.ch} onClick={() => setChosen(x)} onDoubleClick={() => insert(x)}>
      {x.ch}
    </button>
  );

  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); if (current) insert(current); }}>
        <div className="rc-row rc-sheet-symbol__filters">
          <label className="rc-field">
            <span className="rc-field__label">{s.search}</span>
            <input className="rc-input" type="search" value={query} placeholder={s.searchHint} onChange={(e) => setQuery(e.target.value)} />
          </label>
          <label className="rc-field">
            <span className="rc-field__label">{s.group}</span>
            <select className="rc-input" value={group} disabled={!!query.trim()} onChange={(e) => setGroup(e.target.value as SymbolGroup)}>
              {SYMBOL_GROUPS.map((g) => <option key={g} value={g}>{s.groups[g]}</option>)}
            </select>
          </label>
        </div>
        <div className="rc-sheet-symbol__grid" role="group" aria-label={query.trim() ? s.results : s.groups[group]}>
          {list.length ? list.map((x) => cell(x, x.ch)) : <p className="rc-sheet-views__hint">{s.none}</p>}
        </div>
        {recentInfo.length > 0 && (
          <div>
            <p className="rc-field__label">{s.recent}</p>
            <div className="rc-sheet-symbol__grid rc-sheet-symbol__grid--recent" role="group" aria-label={s.recent}>
              {recentInfo.map((x) => cell(x, `r-${x.ch}`))}
            </div>
          </div>
        )}
        {current && (
          <p className="rc-sheet-symbol__preview" aria-live="polite">
            <span className="rc-sheet-symbol__big" aria-hidden="true">{current.ch}</span>
            <span>{nameOf(current)} · {codeOf(current.ch)}</span>
          </p>
        )}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={!current}>{s.insert}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.close}</button>
        </div>
      </form>
    </Modal>
  );
}
