import { sumRows } from '../src/rows.js';

test('empty', () => {
  expect(sumRows([])).toBe(0);
});
