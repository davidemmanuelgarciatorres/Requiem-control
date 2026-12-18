import { describe, expect, it } from 'vitest';
import { addWatches, MAX_WATCHES, removeWatches, watchKey, watchOp } from './watches';

describe('watch window cells', () => {
  it('adds the selection without repeating and keeps the order they were added', () => {
    expect(addWatches([[4, 1]], { r0: 3, c0: 1, r1: 4, c1: 2 })).toEqual([[4, 1], [3, 1], [3, 2], [4, 2]]);
    expect(addWatches([], { r0: 0, c0: 0, r1: MAX_WATCHES, c1: 0 })).toBeNull(); // más de las que caben
    const full = Array.from({ length: MAX_WATCHES }, (_, i) => [i, 0] as [number, number]);
    expect(addWatches(full, { r0: 0, c0: 1, r1: 0, c1: 1 })).toBeNull();
    expect(addWatches(full, { r0: 0, c0: 0, r1: 0, c1: 0 })).toHaveLength(MAX_WATCHES);
  });

  it('removes the chosen ones and builds the operation', () => {
    expect(removeWatches([[1, 1], [2, 2], [3, 3]], [{ r: 2, c: 2 }])).toEqual([[1, 1], [3, 3]]);
    expect(watchOp('s-1', [[1, 1]])).toEqual({ type: 'watches', sheet: 's-1', cells: [[1, 1]] });
    expect(watchKey({ sheet: 's-1', r: 2, c: 3 })).toBe('s-1:2:3');
  });
});
