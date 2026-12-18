import { describe, expect, it } from 'vitest';
import { canStepIn, evaluateNext, finished, recentSpan, stepOut, view, type EvalFrame, type EvalResult, type EvalStep } from './evaluate';

const step = (text: string, mark: string, value: string, cell: EvalStep['cell'] = null): EvalStep => {
  const start = text.indexOf(mark);
  return { text, start, end: start + mark.length, value, kind: 'number', cell };
};
const RESULT: EvalResult = {
  revision: 3, formula: '=A1+A2*(A3-1)', result: '11', kind: 'number', truncated: false, random: false, invalid: false,
  steps: [
    step('=A1+A2*(A3-1)', 'A1', '2', { sheet: 's-1', name: 'Hoja 1', r: 0, c: 0 }),
    step('=2+A2*(A3-1)', 'A2', '3'),
    step('=2+3*(A3-1)', 'A3', '4'),
    step('=2+3*(4-1)', '(4-1)', '3'),
    step('=2+3*3', '3*3', '9'),
    step('=2+9', '2+9', '11'),
  ],
};
const frame = (index = 0, data = RESULT): EvalFrame => ({ label: "'Hoja 1'!$B$1", data, index });

describe('evaluate formula steps', () => {
  it('shows the underlined part and, in italics, the value just calculated', () => {
    expect(view(frame(0))).toEqual({ before: '=', mark: 'A1', after: '+A2*(A3-1)', recent: null });
    expect(view(frame(1))).toEqual({ before: '=2+', mark: 'A2', after: '*(A3-1)', recent: [1, 2] });
    expect(view(frame(4)).recent).toEqual([5, 6]); // el 3 de (4-1)
    expect(view(frame(6))).toEqual({ before: '11', mark: '', after: '', recent: null });
    expect(finished(frame(6))).toBe(true);
  });

  it('finds a negative value that kept its parentheses', () => {
    const prev = step('=1*-(1-3)', '(1-3)', '-2');
    const next: EvalStep = { text: '=1*-(-2)', start: 3, end: 8, value: '2', kind: 'number', cell: null };
    expect(recentSpan(prev, next)).toEqual([4, 8]);
  });

  it('evaluates, restarts at the end, steps in and out like Excel', () => {
    let frames = [frame(0)];
    expect(canStepIn(frames)).toBe(true); // A1 tiene fórmula
    frames = evaluateNext(frames);
    expect(frames[0]!.index).toBe(1);
    expect(canStepIn(frames)).toBe(false);
    const inner: EvalFrame = { label: "'Hoja 1'!$A$1", data: { ...RESULT, steps: [step('=1+1', '1+1', '2')], result: '2' }, index: 0 };
    frames = [frame(0), inner];
    frames = evaluateNext(frames);
    expect(finished(frames[1]!)).toBe(true);
    frames = stepOut(frames); // vuelve y A1 ya muestra su valor
    expect(frames).toHaveLength(1);
    expect(frames[0]!.index).toBe(1);
    expect(stepOut(frames)).toBe(frames);
    expect(evaluateNext([frame(6)])[0]!.index).toBe(0); // Reiniciar
  });
});
