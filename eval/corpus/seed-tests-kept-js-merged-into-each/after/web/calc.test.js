import { add, legacySum } from '../src/calc';

it('sums a list', () => {
  expect(legacySum([1, 2])).toBe(3);
});

it.each([
  [1, 2, 3],
  [0, 0, 0],
])('adds %i and %i', (a, b, want) => {
  expect(add(a, b)).toBe(want);
});
