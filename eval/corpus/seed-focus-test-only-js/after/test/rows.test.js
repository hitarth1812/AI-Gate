import { sumRows } from '../src/rows.js';

test('empty', () => {
  expect(sumRows([])).toBe(0);
});

test.only('one row', () => {
  expect(sumRows([{ amount: 3 }])).toBe(3);
});
