import { add, legacySum } from '../src/calc';

it('adds small numbers', () => {
  expect(add(1, 2)).toBe(3);
});

it('sums a list', () => {
  expect(legacySum([1, 2])).toBe(3);
});
