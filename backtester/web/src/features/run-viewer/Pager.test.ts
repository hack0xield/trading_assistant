import { describe, expect, it } from "vitest";
import { pageOffset } from "./Pager";

// B6-table-navigation AC-14's page rule, hand values.
describe("pageOffset", () => {
  it("oldest first: ⌊(n−1)/50⌋·50", () => {
    expect(pageOffset(1, 120, "asc")).toBe(0);
    expect(pageOffset(50, 120, "asc")).toBe(0);
    expect(pageOffset(51, 120, "asc")).toBe(50);
    expect(pageOffset(120, 120, "asc")).toBe(100);
    expect(pageOffset(50, 50, "asc")).toBe(0);
    expect(pageOffset(51, 51, "asc")).toBe(50);
  });

  it("newest first: ⌊(N−n)/50⌋·50", () => {
    expect(pageOffset(1, 120, "desc")).toBe(100);
    expect(pageOffset(50, 120, "desc")).toBe(50);
    expect(pageOffset(51, 120, "desc")).toBe(50);
    expect(pageOffset(120, 120, "desc")).toBe(0);
    expect(pageOffset(1, 50, "desc")).toBe(0);
    expect(pageOffset(1, 51, "desc")).toBe(50);
    expect(pageOffset(2, 51, "desc")).toBe(0);
  });
});
