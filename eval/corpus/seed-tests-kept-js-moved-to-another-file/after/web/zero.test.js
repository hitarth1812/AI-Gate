import { add } from '../src/calc';

it('adds zero', () => {
  expect(add(0, 0)).toBe(0);
});
