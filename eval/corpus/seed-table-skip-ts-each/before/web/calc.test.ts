import { add, same } from '../src/calc';

it.each([
  [1, 1, 2],
  [2, 2, 4],
  [3, 3, 6],
])('%d + %d', (a, b, c) => {
  same(add(a, b), c);
});
