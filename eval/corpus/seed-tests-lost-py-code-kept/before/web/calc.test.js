import { add, legacySum } from '../src/calc';

it('adds small numbers', () => {
  expect(add(1, 2)).toBe(3);
});

it('adds zero', () => {
  expect(add(0, 0)).toBe(0);
});

it('sums a list', () => {
  expect(legacySum([1, 2])).toBe(3);
});
