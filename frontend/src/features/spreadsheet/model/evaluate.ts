/** Fórmulas → Evaluar fórmula: los pasos que calcula el servidor (backend/app/sheets/calc/steps.py) y cómo se recorren
 * en el cuadro, como en Excel: «Evaluar» calcula lo subrayado, «Paso a paso para entrar» abre la fórmula de la celda
 * subrayada y «Paso a paso para salir» vuelve con su valor. */

export type EvalKind = 'number' | 'text' | 'bool' | 'error' | 'blank' | 'ref' | 'array';

export type EvalStep = {
  /** La fórmula como va, con «=». Lo que se calcula ahora es `text.slice(start, end)`. */
  text: string; start: number; end: number;
  value: string; kind: EvalKind;
  /** La celda con fórmula a la que se puede entrar (solo la primera vez que aparece). */
  cell: { sheet: string; name: string; r: number; c: number } | null;
};

export type EvalResult = {
  revision: number; formula: string; steps: EvalStep[]; result: string; kind: EvalKind;
  /** Más pasos de los que se muestran (el resultado sí es el de la fórmula). */
  truncated: boolean;
  /** Usa ALEATORIO o ALEATORIO.ENTRE: los valores de los pasos pueden no coincidir con los de la celda. */
  random: boolean;
  /** La fórmula no se puede leer (la celda muestra #ERROR!). */
  invalid: boolean;
};

/** Una fórmula abierta en el cuadro: la de la celda elegida o una en la que se entró. */
export type EvalFrame = { label: string; data: EvalResult; index: number };

export const finished = (f: EvalFrame): boolean => f.index >= f.data.steps.length;

/** El texto que se ve: el del paso actual (con lo subrayado y lo último calculado, en cursiva) o, al final, el resultado. */
export function view(f: EvalFrame): { before: string; mark: string; after: string; recent: [number, number] | null } {
  const step = f.data.steps[f.index];
  if (finished(f) || !step) return { before: f.data.result, mark: '', after: '', recent: null };
  return {
    before: step.text.slice(0, step.start), mark: step.text.slice(step.start, step.end), after: step.text.slice(step.end),
    recent: recentSpan(f.data.steps[f.index - 1] ?? null, step),
  };
}

/** Dónde quedó en el texto del paso `next` el valor que acaba de calcular `prev` (Excel lo muestra en cursiva). */
export function recentSpan(prev: EvalStep | null, next: EvalStep): [number, number] | null {
  if (!prev) return null;
  for (const shown of [prev.value, `(${prev.value})`]) {
    if (next.text.startsWith(shown, prev.start)) return [prev.start, prev.start + shown.length];
  }
  return null;
}

/** «Evaluar» en la fórmula de arriba; al terminar, «Reiniciar» vuelve al primer paso. */
export function evaluateNext(frames: EvalFrame[]): EvalFrame[] {
  const top = frames[frames.length - 1];
  if (!top) return frames;
  const index = finished(top) ? 0 : top.index + 1;
  return [...frames.slice(0, -1), { ...top, index }];
}

export const canStepIn = (frames: EvalFrame[]): boolean => {
  const top = frames[frames.length - 1];
  return !!top && !finished(top) && !!top.data.steps[top.index]?.cell && frames.length < 32;
};

/** «Paso a paso para salir»: se cierra la fórmula de arriba y, en la de abajo, la celda ya muestra su valor. */
export function stepOut(frames: EvalFrame[]): EvalFrame[] {
  if (frames.length < 2) return frames;
  return evaluateNext(frames.slice(0, -1));
}
