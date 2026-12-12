import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Chart, Trade } from "@/api/queries";
import { Legend } from "./Legend";

const trade = (direction: "long" | "short"): Trade =>
  ({ direction, entry_time: "2025-03-03T00:00:00Z", exit_time: "2025-03-03T01:00:00Z" }) as Trade;
const TRADES = [trade("long"), trade("long"), trade("short")];
const none = { time: [] };
const ELEMENTS: Chart["elements"] = [
  { name: "SMA 10", kind: "line", has_final: false, used: none, final: none },
  { name: "E50", kind: "level", has_final: true, used: none, final: none },
  { name: "Margin zone", kind: "zone", has_final: false, used: none, final: none },
  { name: "Daily close", kind: "marker", has_final: false, used: none, final: none },
];
const IDS = [
  "buy",
  "short",
  "exit",
  "sltp",
  "orders",
  "element:SMA 10",
  "element:E50",
  "element:Margin zone",
  "element:Daily close",
  "equity",
  "drawdown",
];

function setup(hidden: string[] = [], placed: number | null = 4) {
  const onToggle = vi.fn();
  const onShowAll = vi.fn();
  const onHideAll = vi.fn();
  render(
    <Legend
      typeName="margin_zone_e50"
      elements={ELEMENTS}
      trades={TRADES}
      placed={placed}
      hidden={new Set(hidden)}
      onToggle={onToggle}
      onShowAll={onShowAll}
      onHideAll={onHideAll}
    />,
  );
  return { onToggle, onShowAll, onHideAll };
}

describe("Legend", () => {
  it("AC-37, AC-55: the groups with counts, every row checked", () => {
    setup();
    const boxes = screen.getAllByRole("checkbox");
    expect(boxes.map((b) => b.getAttribute("aria-label"))).toEqual([
      "Buy entries",
      "Short entries",
      "Exits",
      "Stop loss, take profit",
      "Pending orders",
      "SMA 10",
      "E50",
      "Margin zone",
      "Daily close",
      "Equity",
      "Drawdown",
    ]);
    for (const b of boxes) expect(b).toBeChecked();
    expect(
      within(screen.getByText("Buy entries").closest("label") as HTMLElement).getByText("2"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByText("Short entries").closest("label") as HTMLElement).getByText("1"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByText("Exits").closest("label") as HTMLElement).getByText("3"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByText("Pending orders").closest("label") as HTMLElement).getByText("4"),
    ).toBeInTheDocument();
    expect(screen.getByText("margin_zone_e50")).toBeInTheDocument();
    expect(screen.getByText("Panes")).toBeInTheDocument();
  });

  it("AC-37: has final only on the element that has one", () => {
    setup();
    const e50 = screen.getByText("E50").closest("label") as HTMLElement;
    expect(within(e50).getByText("has final")).toBeInTheDocument();
    expect(screen.getAllByText("has final")).toHaveLength(1);
  });

  it("AC-38: a click asks to hide a checked row and to show an unchecked one", async () => {
    const { onToggle } = setup(["element:E50"]);
    await userEvent.click(screen.getByRole("checkbox", { name: "SMA 10" }));
    expect(onToggle).toHaveBeenLastCalledWith("element:SMA 10", false);
    await userEvent.click(screen.getByRole("checkbox", { name: "E50" }));
    expect(onToggle).toHaveBeenLastCalledWith("element:E50", true);
  });

  it("AC-39: an unchecked row's label is muted", () => {
    setup(["exit"]);
    expect(screen.getByText("Exits").closest("label")).toHaveClass("text-muted-foreground");
    expect(screen.getByText("Buy entries").closest("label")).not.toHaveClass(
      "text-muted-foreground",
    );
    expect(screen.getByRole("checkbox", { name: "Exits" })).not.toBeChecked();
  });

  it("AC-56: Show all", async () => {
    const { onShowAll } = setup(["exit", "equity"]);
    await userEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(onShowAll).toHaveBeenCalledOnce();
  });

  it("AC-76: Hide all asks to hide every row, trades, elements and panes", async () => {
    const { onHideAll } = setup(["exit"]);
    await userEvent.click(screen.getByRole("button", { name: "Hide all" }));
    expect(onHideAll).toHaveBeenCalledWith([...IDS]);
  });

  it("AC-77: Show all is disabled while every row is checked", () => {
    setup();
    expect(screen.getByRole("button", { name: "Show all" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Hide all" })).toBeEnabled();
  });

  it("AC-78: Hide all is disabled while no row is checked", () => {
    setup([...IDS]);
    expect(screen.getByRole("button", { name: "Hide all" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Show all" })).toBeEnabled();
    for (const b of screen.getAllByRole("checkbox")) expect(b).not.toBeChecked();
  });

  it("7.4: rows take the keyboard focus and Space toggles", async () => {
    const { onToggle } = setup();
    await userEvent.tab();
    await userEvent.tab();
    expect(screen.getByRole("checkbox", { name: "Buy entries" })).toHaveFocus();
    await userEvent.keyboard(" ");
    expect(onToggle).toHaveBeenCalledWith("buy", false);
  });
});
