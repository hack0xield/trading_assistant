import { describe, expect, it } from "vitest";
import { isRunId } from "./runId";

describe("isRunId", () => {
  it("accepts 26 characters of the alphabet", () => {
    expect(isRunId("01JFZ8M3QK7T2V9C4XWB6N5RDX")).toBe(true);
  });
  it.each([
    ["too short", "01JFZ8M3QK7T2V9C4XWB6N5RD"],
    ["too long", "01JFZ8M3QK7T2V9C4XWB6N5RDXX"],
    ["lower case", "01jfz8m3qk7t2v9c4xwb6n5rdx"],
    ["an excluded letter I", "01JFZ8M3QK7T2V9C4XWB6N5RDI"],
    ["an excluded letter U", "01JFZ8M3QK7T2V9C4XWB6N5RDU"],
    ["a symbol", "01JFZ8M3QK7T2V9C4XWB6N5RD/"],
    ["empty", ""],
  ])("refuses %s", (_name, id) => {
    expect(isRunId(id)).toBe(false);
  });
});
