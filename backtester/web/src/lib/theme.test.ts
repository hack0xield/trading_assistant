import { afterEach, describe, expect, it } from "vitest";
import { applyTheme, pickTheme } from "./theme";

afterEach(() => document.documentElement.classList.remove("dark"));

// B2-run-viewer AC-21, AC-54
describe("theme", () => {
  it.each([
    ["dark", false, "dark"],
    ["light", true, "light"],
    [null, true, "dark"],
    [null, false, "light"],
    ["sepia", true, "dark"],
  ] as const)("picks %s with prefersDark %s as %s", (saved, dark, expected) => {
    expect(pickTheme(saved, dark)).toBe(expected);
  });

  it("applies the theme as the dark class on html", () => {
    applyTheme("dark");
    expect(document.documentElement).toHaveClass("dark");
    applyTheme("light");
    expect(document.documentElement).not.toHaveClass("dark");
  });
});
