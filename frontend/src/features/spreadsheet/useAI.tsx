import { useRef, useState, type ReactNode } from 'react';
import { usePreferences } from '../../app/preferences';
import { AIHistoryDialog, AIPanel } from './AIPanel';
import { sheetsApi } from './api';
import type { AICommand } from './commands';
import type { Pos } from './Grid';
import { area, rectLabel, toList } from './model/a1';
import { WRITTEN, type AIRun, type AITask } from './model/ai';
import type { OpsResult, Rect, SheetMeta } from './model/types';

type PanelState = { task: AITask; run: AIRun | null; sheet: string; busy: boolean; error: string | null; done: 'applied' | 'discarded' | null; revision: number };

const TASK_OF: Record<Exclude<AICommand, 'aiHistory'>, AITask> = {
  aiAssistant: 'ask', aiFormula: 'formula', aiAnalyze: 'analyze', aiClean: 'clean', aiReport: 'report', aiExplain: 'explain',
};

/** La IA en la página del libro: el panel, lo que se le pide, aceptar o descartar sus propuestas y su historial. */
export function useAI(o: {
  workbookId: string;
  revision: number;
  sheet: SheetMeta | undefined;
  target: Pos;
  rect: Rect;
  readOnly: boolean;
  canUndo: boolean;
  undo: () => void;
  saved: () => Promise<boolean>;
  /** Aplica una respuesta con cambios que hizo el servidor (queda en Deshacer). */
  applyRemote: <T extends OpsResult>(call: (revision: number) => Promise<T>) => Promise<T>;
  notify: (message: string) => void;
  describeError: (e: unknown) => string;
  goTo: (sheet: string, range: [number, number, number, number]) => void;
  focusGrid: () => void;
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets.ai;
  const { workbookId: id, sheet, target, rect, describeError } = o;
  const [panel, setPanel] = useState<PanelState | null>(null);
  const [history, setHistory] = useState(false);
  const asked = useRef(0); // la última petición: una respuesta que llega tarde no pisa a la nueva
  const change = (patch: Partial<PanelState>) => setPanel((p) => p && { ...p, ...patch });

  const ask = async (task: AITask, text = '', share = false) => {
    if (!sheet) return;
    const mine = ++asked.current;
    setPanel({ task, run: null, sheet: sheet.id, busy: true, error: null, done: null, revision: 0 });
    try {
      if (!(await o.saved())) throw new Error('unsaved');
      const run = await sheetsApi.askAI(id, {
        task, sheet: sheet.id, r: target.r, c: target.c, text, language: lang, share_values: share, ...(area(rect) > 1 ? { range: toList(rect) } : {}),
      });
      if (asked.current === mine) change({ run, busy: false });
    } catch (e) {
      if (asked.current === mine) change({ busy: false, error: e instanceof Error && e.message === 'unsaved' ? s.unsaved : describeError(e) });
    }
  };

  const open = (task: AITask) => {
    if (!WRITTEN.has(task)) return void ask(task);
    asked.current++;
    setPanel({ task, run: null, sheet: sheet?.id ?? '', busy: false, error: null, done: null, revision: 0 });
  };

  const accept = async (run: AIRun, items?: string[]) => {
    change({ busy: true, error: null });
    try {
      const res = await o.applyRemote(() => sheetsApi.applyAI(id, run.id, items));
      change({ busy: false, done: 'applied', revision: res.revision });
      if (res.new_sheet) o.goTo(res.new_sheet, [0, 0, 0, 0]);
    } catch (e) {
      change({ busy: false, error: describeError(e) });
    }
  };
  const discard = async (run: AIRun) => {
    change({ done: 'discarded' });
    try {
      await sheetsApi.discardAI(id, run.id);
    } catch (e) {
      change({ done: null, error: describeError(e) });
    }
  };

  const command = (name: AICommand) => {
    if (name === 'aiHistory') setHistory(true);
    else open(TASK_OF[name]);
  };

  const where = sheet ? `${sheet.name}!${rectLabel(rect, sheet.row_count, sheet.col_count)}` : '';
  let ui: ReactNode = null;
  if (panel) {
    ui = (
      <AIPanel task={panel.task} where={where} single={area(rect) === 1 && panel.task !== 'explain'} run={panel.run} busy={panel.busy} error={panel.error} done={panel.done} readOnly={o.readOnly}
        onTask={open} onAsk={(text, share) => void ask(panel.task, text, share)} onAccept={(items) => panel.run && void accept(panel.run, items)}
        onDiscard={() => panel.run && void discard(panel.run)}
        onUndo={o.canUndo && panel.revision === o.revision ? () => { o.undo(); setPanel(null); o.notify(s.undone); o.focusGrid(); } : null}
        onGo={(range) => o.goTo(panel.sheet, range)} onHistory={() => setHistory(true)}
        onClose={() => {
          asked.current++;
          setPanel(null);
          o.focusGrid();
        }} />
    );
  }
  return {
    command,
    isOpen: panel !== null,
    ui: (
      <>
        {ui}
        {history && (
          <AIHistoryDialog workbook={id} canUndo={o.canUndo} onClose={() => { setHistory(false); if (!panel) o.focusGrid(); }}
            onUndo={() => { o.undo(); setHistory(false); setPanel(null); o.notify(s.undone); }} />
        )}
      </>
    ),
  };
}
