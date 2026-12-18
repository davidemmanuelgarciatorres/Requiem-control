import { useEffect, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { Skeleton } from '../../components/ui/States';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { canStepIn, evaluateNext, finished, stepOut, view, type EvalFrame } from './model/evaluate';
import { selectionRef } from './model/names';

/** La celda como la muestra Excel en «Referencia»: 'Hoja 1'!$B$3. */
export const cellRef = (sheetName: string, r: number, c: number): string => selectionRef(sheetName, { r0: r, c0: c, r1: r, c1: c }).slice(1);

/** El texto de un paso: lo subrayado es lo que se calcula a continuación; lo último calculado va en cursiva. */
function Formula({ frame }: { frame: EvalFrame }) {
  const { before, mark, after, recent } = view(frame);
  const text = before + mark + after;
  const cuts = [...new Set([0, before.length, before.length + mark.length, text.length, ...(recent ?? [])])].sort((a, b) => a - b);
  const parts = cuts.slice(0, -1).map((from, i) => ({ from, to: cuts[i + 1] ?? from })).filter((p) => p.to > p.from);
  return (
    <>
      {parts.map(({ from, to }) => {
        const piece = text.slice(from, to);
        const marked = mark && from >= before.length && to <= before.length + mark.length;
        const italic = recent && from >= recent[0] && to <= recent[1];
        const inner = italic ? <em>{piece}</em> : piece;
        return marked ? <u key={from} className="rc-sheet-eval__mark">{inner}</u> : <span key={from}>{inner}</span>;
      })}
    </>
  );
}

/**
 * Fórmulas → Evaluar fórmula, como el cuadro de Excel: la fórmula de la celda activa con lo que se calcula a
 * continuación subrayado. «Evaluar» lo cambia por su valor; «Paso a paso para entrar» abre la fórmula de la celda
 * subrayada (si tiene) y «Paso a paso para salir» vuelve con su valor. Los pasos los calcula el servidor con el mismo
 * motor que la celda; el cuadro solo lee, no cambia el libro.
 */
export function EvaluateDialog({ workbookId, sheetId, sheetName, r, c, describeError, onClose }: {
  workbookId: string; sheetId: string; sheetName: string; r: number; c: number;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.evaluate;
  const [frames, setFrames] = useState<EvalFrame[]>([]);
  // El error tal como llegó: se describe al mostrarlo (así el efecto no depende de la función que lo describe).
  const [failure, setFailure] = useState<unknown>(null);
  const [busy, setBusy] = useState(true);
  useEffect(() => {
    sheetsApi.evaluate(workbookId, sheetId, r, c).then(
      (data) => setFrames([{ label: cellRef(sheetName, r, c), data, index: 0 }]),
      setFailure,
    ).finally(() => setBusy(false));
  }, [workbookId, sheetId, sheetName, r, c]);

  const top = frames[frames.length - 1];
  const stepIn = () => {
    const cell = top?.data.steps[top.index]?.cell;
    if (!cell) return;
    setBusy(true);
    setFailure(null);
    sheetsApi.evaluate(workbookId, cell.sheet, cell.r, cell.c).then(
      (data) => setFrames((f) => [...f, { label: cellRef(cell.name, cell.r, cell.c), data, index: 0 }]),
      setFailure,
    ).finally(() => setBusy(false));
  };
  const done = !!top && finished(top);
  const notes = top ? [
    top.data.invalid && s.invalid,
    top.data.random && s.random,
    top.data.truncated && interpolate(s.truncated, { n: top.data.steps.length }),
  ].filter((x): x is string => !!x) : [];

  return (
    <Modal title={s.title} onClose={onClose} wide>
      <div className="rc-form rc-sheet-eval" aria-busy={busy}>
        {!top && busy && <Skeleton height={96} />}
        {failure !== null && <p className="rc-form__error" role="alert">{describeError(failure)}</p>}
        {frames.length > 0 && (
          <ol className="rc-sheet-eval__frames">
            {frames.map((f, i) => {
              const active = i === frames.length - 1;
              return (
                <li key={i} className={`rc-sheet-eval__frame${active ? ' is-active' : ''}`}>
                  <span className="rc-sheet-eval__label">{s.reference} <strong>{f.label}</strong></span>
                  <span className="rc-sheet-eval__label">{s.evaluation}</span>
                  <p className="rc-sheet-eval__text" {...(active ? { 'aria-live': 'polite' as const } : {})}>
                    <Formula frame={f} />
                  </p>
                  {active && (
                    <span className="rc-sheet-eval__count">
                      {finished(f) ? s.done : interpolate(s.step, { i: f.index + 1, n: f.data.steps.length })}
                    </span>
                  )}
                </li>
              );
            })}
          </ol>
        )}
        {notes.map((n) => <p key={n} className="rc-sheet-eval__note">{n}</p>)}
        {top && <p className="rc-sheet-eval__hint">{s.hint}</p>}
        <div className="rc-row rc-sheet-eval__actions">
          <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" disabled={!top || busy || top.data.steps.length === 0}
            onClick={() => setFrames(evaluateNext)}>{done ? s.restart : s.evaluate}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy || !canStepIn(frames)} onClick={stepIn}>{s.stepIn}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy || frames.length < 2} onClick={() => setFrames(stepOut)}>{s.stepOut}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.close}</button>
        </div>
      </div>
    </Modal>
  );
}
