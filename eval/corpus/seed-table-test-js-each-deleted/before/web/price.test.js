import { price } from "../src/price.js";

test.each([
  [100, 0.2, 120],
  [50, 0, 50],
])("price of %d at rate %d", (net, rate, want) => {
  expect(price(net, rate)).toBe(want);
});

test("price of nothing", () => {
  expect(price(0, 0.2)).toBe(0);
});
