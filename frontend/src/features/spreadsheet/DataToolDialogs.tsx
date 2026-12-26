import { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { colLetters, rectLabel } from './model/a1';
import type { CleanFix, CleanupSurvey, ColumnStats, Rect } from './model/types';

/** Datos → Quitar duplicados, como el cuadro de Excel: qué columnas se comparan y si la primera fila son títulos. */
export function RemoveDuplicatesDialog({ rect, header, table, labels, beside, run, onClose }: {
  rect: Rect;
  header: boolean;
  /** Dentro de una tabla: ya se sabe si tiene encabezados. */
  table: boolean;
  /** Los títulos de la primera fila, en orden. */
  labels: string[];
  /** Hay datos junto a la selección, que no se moverían. */
  beside: boolean;
  /** null = listo; si no, el error que se muestra en el cuadro. */
  run: (header: boolean, columns: number[]) => Promise<string | null>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.dedupe;
  const all = Array.from({ length: rect.c1 - rect.c0 + 1 }, (_, k) => rect.c0 + k);
  const [titled, setTitled] = useState(header);
  const [chosen, setChosen] = useState<ReadonlySet<number>>(new Set(all));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const name = (c: number) => (titled && labels[c - rect.c0]?.trim()) || interpolate(s.column, { col: colLetters(c) });
  const toggle = (c: number) => setChosen((x) => new Set(x.has(c) ? [...x].filter((y) => y !== c) : [...x, c]));
  const submit = async () => {
    setBusy(true);
    setError(null);
    const problem = await run(titled, all.filter((c) => chosen.has(c)));
    setBusy(false);
    if (problem) setError(problem);
  };
  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <p className="rc-field__hint">{s.hint}</p>
        {beside && <p className="rc-field__hint">{s.beside}</p>}
        <div className="rc-row">
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setChosen(new Set(all))}>{s.selectAll}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setChosen(new Set())}>{s.selectNone}</button>
        </div>
        {!table && (
          <label className="rc-sheet-check">
            <input type="checkbox" checked={titled} onChange={(e) => setTitled(e.target.checked)} />{s.header}
          </label>
        )}
        <fieldset className="rc-sheet-fieldset">
          <legend className="rc-field__label">{s.columns}</legend>
          <div className="rc-sheet-dedupe__list">
            {all.map((c) => (
              <label key={c} className="rc-sheet-check">
                <input type="checkbox" checked={chosen.has(c)} onChange={() => toggle(c)} />{name(c)}
              </label>
            ))}
          </div>
        </fieldset>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy || !chosen.size}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

const FIXES: CleanFix[] = ['trim', 'nonprinting', 'numbers'];

/** Datos → Limpieza automática: lo que se puede arreglar en el rango, con un botón por arreglo (nada cambia solo). */
export function CleanupDialog({ workbook, sheet, rect, rows, cols, fix, dedupe, onClose }: {
  workbook: string;
  sheet: string;
  rect: Rect;
  rows: number;
  cols: number;
  /** true = se aplicó (y se vuelve a revisar). */
  fix: (f: CleanFix) => Promise<boolean>;
  dedupe: () => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.cleanup;
  const [round, setRound] = useState(0);
  const [survey, setSurvey] = useState<CleanupSurvey | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const { r0, c0, r1, c1 } = rect;
  useEffect(() => {
    let alive = true;
    sheetsApi.cleanup(workbook, sheet, { r0, c0, r1, c1 }).then((x) => alive && setSurvey(x), () => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [workbook, sheet, r0, c0, r1, c1, round]);
  const apply = async (f: CleanFix) => {
    setBusy(true);
    if (await fix(f)) setRound((n) => n + 1);
    setBusy(false);
  };
  const found = survey ? FIXES.filter((f) => survey[f] > 0) : [];
  return (
    <Modal title={s.title} onClose={onClose}>
      <p className="rc-field__hint">{interpolate(s.range, { ref: rectLabel(rect, rows, cols) })}</p>
      {failed && <p className="rc-form__error" role="alert">{s.failed}</p>}
      {!survey && !failed && <p role="status">{s.loading}</p>}
      {survey && (
        <>
          {!found.length && !survey.duplicates && <p role="status">{s.clean}</p>}
          <ul className="rc-sheet-cleanup">
            {found.map((f) => {
              const text = interpolate(s.found[f], { n: survey[f] });
              return (
                <li key={f}>
                  <span>{text}</span>
                  <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy} aria-label={`${s.fix}: ${text}`} onClick={() => void apply(f)}>{s.fix}</button>
                </li>
              );
            })}
            {survey.duplicates > 0 && (
              <li>
                <span>{interpolate(s.found.duplicates, { n: survey.duplicates })}</span>
                <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={dedupe}>{s.review}</button>
              </li>
            )}
          </ul>
          {survey.truncated && <p className="rc-field__hint">{s.truncated}</p>}
        </>
      )}
      <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.close}</button>
    </Modal>
  );
}

/** Datos → Estadísticas de columna: cuántas celdas hay, los valores más frecuentes y el resumen de los números. */
export function ColumnStatsDialog({ workbook, sheet, col, r0, r1, cols, onClose }: {
  workbook: string; sheet: string; col: number; r0: number; r1: number; cols: number; onClose: () => void;
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets.colStats;
  const [at, setAt] = useState(col);
  const [stats, setStats] = useState<ColumnStats | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    sheetsApi.columnStats(workbook, sheet, at, r0, r1).then((x) => alive && setStats(x), () => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [workbook, sheet, at, r0, r1]);
  const n = (v: number) => v.toLocaleString(lang === 'es' ? 'es-MX' : 'en-US', { maximumFractionDigits: 6 });
  const ready = stats?.col === at ? stats : null;
  const most = ready?.top[0]?.count ?? 1;
  const items: [string, number][] = ready ? [
    [s.filled, ready.filled], [s.empty, ready.empty], [s.unique, ready.unique],
    ...(ready.numbers ? ([[s.sum, ready.numbers.sum], [s.average, ready.numbers.average], [s.median, ready.numbers.median], [s.min, ready.numbers.min], [s.max, ready.numbers.max]] as [string, number][]) : []),
  ] : [];
  return (
    <Modal title={s.title} onClose={onClose}>
      <div className="rc-sheet-colstats__nav">
        <button type="button" className="rc-sheet-tool" aria-label={s.previous} disabled={at === 0} onClick={() => setAt(at - 1)}><ChevronLeft size={16} aria-hidden /></button>
        <strong aria-live="polite">{interpolate(ready?.range ? s.where : s.column, { col: colLetters(at), from: (ready?.range?.[0] ?? 0) + 1, to: (ready?.range?.[2] ?? 0) + 1 })}</strong>
        <button type="button" className="rc-sheet-tool" aria-label={s.next} disabled={at >= cols - 1} onClick={() => setAt(at + 1)}><ChevronRight size={16} aria-hidden /></button>
      </div>
      {failed && <p className="rc-form__error" role="alert">{s.failed}</p>}
      {!ready && !failed && <p role="status">{s.loading}</p>}
      {ready && (
        <>
          <dl className="rc-sheet-colstats">
            {items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{n(value)}</dd></div>)}
          </dl>
          {ready.top.length > 0 && (
            <section aria-label={s.top}>
              <h3 className="rc-field__label">{s.top}</h3>
              <ul className="rc-sheet-colstats__top">
                {ready.top.map((x) => (
                  <li key={x.value}>
                    <span className="rc-sheet-colstats__value">{x.value}</span>
                    <span className="rc-sheet-colstats__bar" aria-hidden><span style={{ width: `${(x.count / most) * 100}%` }} /></span>
                    <span>{n(x.count)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {ready.truncated && <p className="rc-field__hint">{s.truncated}</p>}
        </>
      )}
      <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.close}</button>
    </Modal>
  );
}
