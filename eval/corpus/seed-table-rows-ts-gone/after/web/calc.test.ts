import { add, same } from '../src/calc';

it.each([
  [1, 1, 2],
])('%d + %d', (a, b, c) => {
  same(add(a, b), c);
});
