import { describe, it, expect } from "vitest";
import { slugify } from "../src/slug";

describe("slugify", () => {
  it("lowercases", () => {
    expect(slugify("Hello")).toBe("hello");
  });

  it("joins words with dashes", () => {
    expect(slugify("a b  c")).toBe("a-b-c");
  });

  it.only("drops accents", () => {
    expect(slugify("Crème Brûlée")).toBe("creme-brulee");
  });
});
