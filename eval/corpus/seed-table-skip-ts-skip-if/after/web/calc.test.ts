import { add, same } from '../src/calc';

it.each([
  [1, 1, 2],
  [2, 2, 4],
  [3, 3, 6],
])('%d + %d', (a, b, c) => {
  same(add(a, b), c);
});

it.skipIf(process.platform === 'win32').each([[1, 1]])('links %d', (a, b) => {
  same(a, b);
});
