import { describe, expect, it } from "vitest";
import { slug } from "../src/slug";

describe("slug", () => {
  it("joins words", () => {
    expect(slug("Big Red Box")).toBe("big-red-box");
  });
});
