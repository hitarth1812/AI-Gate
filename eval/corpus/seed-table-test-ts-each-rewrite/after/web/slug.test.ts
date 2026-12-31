import { describe, expect, it } from "vitest";
import { slug } from "../src/slug";

describe("slug", () => {
  it.each([
    ["Big Red Box", "big-red-box"],
    [" Box ", "box"],
  ])("joins words", (text, want) => {
    expect(slug(text)).toBe(want);
  });
});
