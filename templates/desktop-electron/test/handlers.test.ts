import { describe, expect, it } from "vitest";
import { buildAppInfo, textStats } from "../src/main/handlers";

describe("buildAppInfo", () => {
  it("maps versions and fills gaps", () => {
    expect(buildAppInfo("{{project_name}}", "0.1.0", "win32", { electron: "45.0.0", node: "24.0.0" })).toEqual({
      name: "{{project_name}}",
      version: "0.1.0",
      platform: "win32",
      electron: "45.0.0",
      chrome: "unknown",
      node: "24.0.0",
    });
  });
});

describe("textStats", () => {
  it("counts characters, words and lines", () => {
    expect(textStats("hello world\nsecond line")).toEqual({ characters: 23, words: 4, lines: 2 });
    expect(textStats("")).toEqual({ characters: 0, words: 0, lines: 0 });
  });

  it("rejects non-string input from the renderer", () => {
    expect(() => textStats(42)).toThrow(TypeError);
  });
});
