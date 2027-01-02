import { add, same } from '../src/calc';

it.skip.each([
  [1, 1, 2],
  [2, 2, 4],
  [3, 3, 6],
])('%d + %d', (a, b, c) => {
  same(add(a, b), c);
});
