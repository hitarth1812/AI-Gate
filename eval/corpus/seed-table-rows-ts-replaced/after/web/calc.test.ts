import { add, same } from '../src/calc';

it.each([
  [1, 1, 2],
  [2, 5, 7],
  [-3, 3, 0],
  [0, 0, 0],
])('%d + %d', (a, b, c) => {
  same(add(a, b), c);
});
