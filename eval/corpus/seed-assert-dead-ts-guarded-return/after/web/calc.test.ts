import { expect, it } from 'vitest';
import { add } from '../src/calc';

it('adds', () => {
  if (!globalThis.crypto) return;
  expect(add(1, 2)).toBe(3);
});
