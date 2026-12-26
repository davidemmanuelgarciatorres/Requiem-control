/** IA en la hoja: lo que contesta el servidor (ver backend/app/sheets/ai/runs.py). */
export type AITask = 'ask' | 'formula' | 'analyze' | 'clean' | 'report' | 'explain';
export const AI_TASKS: readonly AITask[] = ['ask', 'formula', 'analyze', 'clean', 'report', 'explain'];
/** Las tareas en las que se escribe lo que se necesita (las demás trabajan con los datos de la selección). */
export const WRITTEN: ReadonlySet<AITask> = new Set(['ask', 'formula']);

export type AIRange = [number, number, number, number];
/** `verified`: lo calculó el motor de la hoja. `estimate`: lo redactó el modelo. `note`: un aviso. */
export type AIPart = { kind: 'verified' | 'estimate' | 'note'; text: string };
export type AIItem = { id: string; source: 'rules' | 'ai'; count: number; text: string; samples: { before: string; after: string }[] };
export type AIStatus = 'proposed' | 'answered' | 'applied' | 'discarded' | 'expired' | 'undone';
export type AIResult = {
  answer: AIPart[];
  engine: { model: string | null; reason: string | null; cached: boolean };
  source?: string;
  formula?: { text: string; value: string; error: boolean; at: string | null; fill: number };
  groups?: { label: string; value: string }[];
  groups_total?: number;
  findings?: { kind: string; text: string; range: AIRange | null }[];
  items?: AIItem[];
  can_share?: boolean;
  report?: { sheet: string; sections: string[] };
  ideas?: string[];
  understood?: boolean;
  truncated?: boolean;
  dropped?: number;
};
export type AIRun = { id: string; task: AITask; request: string; status: AIStatus; base_revision: number; result: AIResult };
export type AIHistoryItem = Omit<AIRun, 'result'> & {
  by: string | null; at: string; applied_by: string | null; applied_at: string | null; can_undo: boolean; model: string | null;
  summary: string; formula: string | null; sheet: string | null; items: string[];
};
export type AIRequest = { task: AITask; sheet: string; r: number; c: number; range?: AIRange; text?: string; language: 'es' | 'en'; share_values?: boolean };
