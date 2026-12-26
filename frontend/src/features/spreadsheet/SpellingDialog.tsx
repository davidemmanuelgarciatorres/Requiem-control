import { useEffect, useRef, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { Skeleton } from '../../components/ui/States';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { a1 } from './model/a1';
import { addPersonalWord, after, personalWords, replaceWords, type SpellIssue, type SpellLang } from './model/spelling';
import type { Op } from './model/types';

type Report = { language: SpellLang; issues: SpellIssue[]; truncated: boolean };

/** Revisar → Ortografía, palabra por palabra como en Excel: omitir, cambiar (una o todas) o agregar al diccionario. */
export function SpellingDialog({ workbookId, sheet, sheetName, send, onReveal, describeError, onClose }: {
  workbookId: string;
  sheet: string;
  sheetName: string;
  send: (ops: Op[]) => Promise<unknown>;
  onReveal: (r: number, c: number) => void;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets.spelling;
  const [language, setLanguage] = useState<SpellLang>(lang);
  const [report, setReport] = useState<Report | null>(null);
  const [round, setRound] = useState(0); // cada cambio vuelve a leer la hoja
  const [from, setFrom] = useState({ r: 0, c: 0, start: 0 });
  const [skipped, setSkipped] = useState<string[]>([]); // «Omitir todas», en minúsculas
  const [changed, setChanged] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    sheetsApi.spelling(workbookId, sheet, language, personalWords()).then(
      (r) => { if (live) setReport({ language, issues: r.issues, truncated: r.truncated }); },
      (e: unknown) => { if (live) setError(describeError(e)); },
    ).finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
    // `describeError` cambia en cada dibujo de la página: no es motivo para volver a revisar.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workbookId, sheet, language, round]);

  const left = (report?.issues ?? []).filter((x) => after(x, from) >= 0 && !skipped.includes(x.word.toLowerCase()));
  const now = report?.language === language ? left[0] : undefined;
  const skip = () => now && setFrom({ r: now.r, c: now.c, start: now.start + 1 });
  const add = () => {
    if (!now) return;
    addPersonalWord(now.word);
    setSkipped((x) => [...x, now.word.toLowerCase()]);
  };
  const change = async (to: string, all: boolean) => {
    if (!now) return;
    const list = all ? left.filter((x) => x.word === now.word) : [now];
    setBusy(true);
    setError(null);
    try {
      await send([replaceWords(sheet, list, to)]);
      setChanged((n) => n + list.length);
      setFrom({ r: now.r, c: now.c, start: now.start + to.length });
      setRound((n) => n + 1);
    } catch (e) {
      setError(describeError(e));
      setBusy(false);
    }
  };

  return (
    <Modal title={s.title} onClose={onClose}>
      <label className="rc-field">
        <span className="rc-field__label">{s.language}</span>
        <select className="rc-input" value={language} disabled={busy} onChange={(e) => {
          setLanguage(e.target.value as SpellLang);
          setFrom({ r: 0, c: 0, start: 0 });
        }}>
          <option value="es">{s.es}</option>
          <option value="en">{s.en}</option>
        </select>
      </label>
      {!report && !error && <Skeleton height={120} />}
      {error && <p className="rc-form__error" role="alert">{error}</p>}
      {now && (
        <Word key={`${round}-${now.r}-${now.c}-${now.start}-${language}`} issue={now} language={language} place={`${sheetName}!${a1(now.r, now.c)}`} busy={busy}
          onReveal={onReveal} onSkip={skip} onSkipAll={() => setSkipped((x) => [...x, now.word.toLowerCase()])} onAdd={add} onChange={(to, all) => void change(to, all)} />
      )}
      {report?.language === language && !now && !busy && (
        <div className="rc-form">
          <p role="status">{changed ? interpolate(s.doneChanged, { n: changed }) : s.done}</p>
          <div className="rc-sheet-find__actions">
            <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" autoFocus onClick={onClose}>{s.ok}</button>
          </div>
        </div>
      )}
      {report?.truncated && <p className="rc-list__meta">{s.truncated}</p>}
    </Modal>
  );
}

function Word({ issue, language, place, busy, onReveal, onSkip, onSkipAll, onAdd, onChange }: {
  issue: SpellIssue; language: SpellLang; place: string; busy: boolean;
  onReveal: (r: number, c: number) => void; onSkip: () => void; onSkipAll: () => void; onAdd: () => void; onChange: (to: string, all: boolean) => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.spelling;
  const [options, setOptions] = useState<string[] | null>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const { word, r, c } = issue;
  const text = issue.input.replace(/^'/, '');
  const at = issue.start - (issue.input.length - text.length);
  useEffect(() => {
    let live = true;
    sheetsApi.suggestions(word, language).then((x) => { if (live) setOptions(x.suggestions); }, () => { if (live) setOptions([]); });
    return () => { live = false; };
  }, [word, language]);
  const context = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    onReveal(r, c);
    context.current?.focus();
    // Solo al llegar a la palabra: se muestra su celda y el foco pasa a ella (el botón que se usó ya no está), así el
    // lector de pantalla la lee, Escape sigue cerrando y en el teléfono no se abre el teclado.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [r, c]);
  const to = typed ?? options?.[0] ?? '';
  const ready = !busy && to.trim() !== '' && to !== word;
  return (
    <form className="rc-form" onSubmit={(e) => { e.preventDefault(); if (ready) onChange(to.trim(), false); }}>
      <p ref={context} className="rc-sheet-spell__text" tabIndex={-1}>
        <span className="rc-list__meta">{place}</span>{' '}
        {text.slice(Math.max(0, at - 80), at)}<mark>{word}</mark>{text.slice(at + word.length, at + word.length + 80)}
      </p>
      <label className="rc-field">
        <span className="rc-field__label">{interpolate(s.changeTo, { word })}</span>
        <input className="rc-input" value={to} maxLength={200} lang={language} spellCheck={false} onChange={(e) => setTyped(e.target.value)} />
      </label>
      <div className="rc-sheet-ai__ideas" role="group" aria-label={s.suggestions}>
        {options?.map((x) => <button key={x} type="button" className="rc-sheet-ai__task" aria-pressed={x === to} onClick={() => setTyped(x)}>{x}</button>)}
        {options?.length === 0 && <span className="rc-list__meta">{s.noSuggestions}</span>}
      </div>
      <div className="rc-sheet-find__actions">
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={onSkip}>{s.skip}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={onSkipAll}>{s.skipAll}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={onAdd}>{s.add}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={!ready} onClick={() => onChange(to.trim(), true)}>{s.changeAll}</button>
        <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={!ready}>{s.change}</button>
      </div>
    </form>
  );
}
