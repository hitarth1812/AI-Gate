import { price } from "../src/price.js";

test("price of nothing", () => {
  expect(price(0, 0.2)).toBe(0);
});
