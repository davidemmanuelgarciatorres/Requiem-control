import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { formatDate, interpolate } from '../../lib/format';
import { Skeleton } from '../../components/ui/States';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { AI_TASKS, WRITTEN, type AIHistoryItem, type AIRange, type AIResult, type AIRun, type AITask } from './model/ai';

/** Motivos por los que no contestó el modelo que no hay que explicar: no hay uno configurado. */
const NO_MODEL = new Set(['ai_disabled', 'not_configured', 'unknown_model']);

/**
 * El panel de IA de la hoja: no bloquea la hoja, contesta sobre los datos de la selección y propone cambios que solo se
 * aplican al aceptarlos. Siempre dice si contestó un modelo o las reglas del programa.
 */
export function AIPanel({ task, where, single, run, busy, error, done, readOnly, onTask, onAsk, onAccept, onDiscard, onUndo, onGo, onHistory, onClose }: {
  task: AITask;
  /** Dónde se va a leer: la selección, escrita. */
  where: string;
  /** Con una sola celda se lee el bloque de datos que la rodea. */
  single: boolean;
  run: AIRun | null;
  busy: boolean;
  error: string | null;
  done: 'applied' | 'discarded' | null;
  readOnly: boolean;
  onTask: (task: AITask) => void;
  onAsk: (text: string, share?: boolean) => void;
  onAccept: (items?: string[]) => void;
  onDiscard: () => void;
  onUndo: (() => void) | null;
  onGo: (range: AIRange) => void;
  onHistory: () => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.ai;
  const [text, setText] = useState('');
  const written = WRITTEN.has(task);
  return (
    <section className="rc-sheet-find rc-sheet-ai rc-glass rc-glass--strong" role="dialog" aria-modal="false" aria-labelledby="rc-ai-title" aria-busy={busy}
      onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }}>
      <div className="rc-sheet-find__head">
        <h2 id="rc-ai-title" className="rc-card__title">{s.title}</h2>
        <button type="button" className="rc-sheet-tool" aria-label={t.sheets.close} onClick={onClose}><X size={16} /></button>
      </div>
      <div className="rc-sheet-ai__tasks" role="group" aria-label={s.tasksLabel}>
        {AI_TASKS.map((x) => (
          <button key={x} type="button" className="rc-sheet-ai__task" aria-pressed={x === task} disabled={busy} onClick={() => onTask(x)}>{s.tasks[x]}</button>
        ))}
      </div>
      <form className="rc-sheet-ai__form" onSubmit={(e) => { e.preventDefault(); if (!busy && (!written || text.trim())) onAsk(written ? text.trim() : ''); }}>
        <p className="rc-list__meta" id="rc-ai-hint">{s.hints[task]} {interpolate(single ? s.around : s.where, { where })}</p>
        {written && (
          <textarea key={task} className="rc-input" rows={2} maxLength={500} value={text} autoFocus aria-label={s.request} aria-describedby="rc-ai-hint"
            placeholder={task === 'formula' ? s.formulaPlaceholder : s.askPlaceholder} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
        )}
        <div className="rc-sheet-find__actions">
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onHistory}>{s.history}</button>
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy || (written && !text.trim())}>{busy ? s.working : s.go[task]}</button>
        </div>
      </form>
      {error && <p className="rc-form__error" role="alert">{error}</p>}
      <div className="rc-sheet-ai__result" role="status">
        {run && !busy && (
          <Answer key={run.id} result={run.result} proposed={run.status === 'proposed' && !done} readOnly={readOnly} onAccept={onAccept} onDiscard={onDiscard} onGo={onGo}
            onIdea={(idea) => { setText(idea); onAsk(idea); }} onShare={() => onAsk('', true)} />
        )}
        {run && done && (
          <p className="rc-sheet-ai__done">
            {done === 'applied' ? s.applied : s.discarded}{' '}
            {done === 'applied' && onUndo && <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onUndo}>{s.undo}</button>}
          </p>
        )}
      </div>
    </section>
  );
}

function Answer({ result, proposed, readOnly, onAccept, onDiscard, onGo, onIdea, onShare }: {
  result: AIResult; proposed: boolean; readOnly: boolean;
  onAccept: (items?: string[]) => void; onDiscard: () => void; onGo: (range: AIRange) => void; onIdea: (text: string) => void; onShare: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.ai;
  const [picked, setPicked] = useState<Set<string>>(() => new Set((result.items ?? []).map((x) => x.id)));
  const { engine, formula, items, report } = result;
  const accept = formula ? interpolate(formula.fill > 1 ? s.acceptFill : s.acceptAt, { at: formula.at ?? '' }) : report ? s.acceptReport : s.acceptItems;
  return (
    <>
      {result.answer.map((p, i) => (
        <p key={i} className={`rc-sheet-ai__part is-${p.kind}`}>
          {p.kind === 'estimate' && <span className="rc-sheet-ai__tag">{s.byModel}</span>} {p.text}
        </p>
      ))}
      {formula && <code className="rc-sheet-ai__formula">{formula.text}</code>}
      {result.groups && result.groups.length > 0 && (
        <table className="rc-sheet-ai__groups">
          <caption className="sr-only">{s.groups}</caption>
          <tbody>{result.groups.map((g) => <tr key={g.label}><th scope="row">{g.label}</th><td>{g.value}</td></tr>)}</tbody>
        </table>
      )}
      {result.groups && (result.groups_total ?? 0) > result.groups.length && <p className="rc-list__meta">{interpolate(s.moreGroups, { n: result.groups_total! - result.groups.length })}</p>}
      {result.findings && result.findings.length > 0 && (
        <ul className="rc-sheet-ai__list">
          {result.findings.map((f, i) => (
            <li key={i}>
              {f.text}
              {f.range && <> <button type="button" className="rc-sheet-watch__go" aria-label={`${s.see}: ${f.text}`} onClick={() => onGo(f.range!)}>{s.see}</button></>}
            </li>
          ))}
        </ul>
      )}
      {items && items.length > 0 && (
        <ul className="rc-sheet-ai__list">
          {items.map((x) => (
            <li key={x.id}>
              <label className="rc-sheet-find__check">
                <input type="checkbox" checked={picked.has(x.id)} disabled={!proposed || readOnly} onChange={(e) => {
                  const next = new Set(picked);
                  if (e.target.checked) next.add(x.id);
                  else next.delete(x.id);
                  setPicked(next);
                }} />
                <span>{x.source === 'ai' && <span className="rc-sheet-ai__tag">{s.byModel}</span>} {x.text}</span>
              </label>
              {x.samples.length > 0 && (
                <ul className="rc-sheet-ai__samples">
                  {x.samples.map((y, i) => <li key={i}><del>{y.before}</del> <span aria-hidden="true">→</span> <ins>{y.after}</ins></li>)}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
      {report && (
        <>
          <p>{interpolate(s.reportIntro, { name: report.sheet })}</p>
          <ul className="rc-sheet-ai__list">{report.sections.map((x) => <li key={x}>{x}</li>)}</ul>
        </>
      )}
      {result.ideas && result.ideas.length > 0 && (
        <div className="rc-sheet-ai__ideas" role="group" aria-label={s.ideas}>
          <span className="rc-list__meta">{s.ideas}</span>
          {result.ideas.map((x) => <button key={x} type="button" className="rc-sheet-ai__task" onClick={() => onIdea(x)}>{x}</button>)}
        </div>
      )}
      {result.truncated && <p className="rc-list__meta">{s.truncated}</p>}
      {(result.dropped ?? 0) > 0 && <p className="rc-list__meta">{s.dropped}</p>}
      {result.can_share && (
        <div className="rc-sheet-ai__share">
          <p className="rc-list__meta">{s.shareHint}</p>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onShare}>{s.share}</button>
        </div>
      )}
      <p className="rc-list__meta">
        {result.source ? `${interpolate(s.source, { source: result.source })} ` : ''}
        {engine.model ? interpolate(s.engineModel, { model: engine.model }) : !engine.reason || NO_MODEL.has(engine.reason) ? s.engineRules : s.engineFailed}
      </p>
      {proposed && (readOnly ? <p className="rc-list__meta">{s.readOnly}</p> : (
        <div className="rc-sheet-find__actions">
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onDiscard}>{s.discard}</button>
          <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" disabled={!!items && picked.size === 0}
            onClick={() => onAccept(items ? [...picked] : undefined)}>{accept}</button>
        </div>
      ))}
    </>
  );
}

/** IA → Cambios hechos por IA: todo lo que se le pidió en este libro, quién lo autorizó y qué pasó con cada propuesta. */
export function AIHistoryDialog({ workbook, canUndo, onUndo, onClose }: { workbook: string; canUndo: boolean; onUndo: () => void; onClose: () => void }) {
  const { t, lang } = usePreferences();
  const s = t.sheets.ai;
  const [items, setItems] = useState<AIHistoryItem[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    sheetsApi.aiHistory(workbook).then(setItems, () => setFailed(true));
  }, [workbook]);
  const when = (x: string) => formatDate(new Date(x), lang, { dateStyle: 'medium', timeStyle: 'short' });
  return (
    <Modal title={s.historyTitle} onClose={onClose}>
      {!items && !failed && <Skeleton height={120} />}
      {failed && <p className="rc-form__error" role="alert">{t.sheets.loadError}</p>}
      {items && items.length === 0 && <p className="rc-list__meta">{s.historyEmpty}</p>}
      {items && items.length > 0 && (
        <div className="rc-sheet-history" role="region" aria-label={s.historyTitle} tabIndex={0}>
          <ul className="rc-list">
            {items.map((x) => (
              <li key={x.id} className="rc-list__item">
                <div className="rc-list__main">
                  <span className="rc-list__title">{s.tasks[x.task]} · {s.status[x.status]}</span>
                  {x.request && <span>«{x.request}»</span>}
                  {x.formula && <code className="rc-sheet-ai__formula">{x.formula}</code>}
                  {x.sheet && <span>{interpolate(s.historySheet, { name: x.sheet })}</span>}
                  {x.items.map((y) => <span key={y}>{y}</span>)}
                  <span className="rc-list__meta">
                    {when(x.at)}{x.by ? ` · ${interpolate(s.askedBy, { name: x.by })}` : ''}
                    {x.applied_by ? ` · ${interpolate(s.acceptedBy, { name: x.applied_by })}` : ''} · {x.model ?? s.rules}
                  </span>
                </div>
                {x.can_undo && canUndo && <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onUndo}>{s.undo}</button>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Modal>
  );
}
