import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Run } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { RefusedStrip } from "./RefusedStrip";

const ALL: Run["refused_orders"] = [
  { reason: "insufficient_margin", count: 65917 },
  { reason: "invalid_stops", count: 7 },
  { reason: "no_position", count: 1 },
  { reason: "opposite_position", count: 1 },
  { reason: "volume_exceeds_position", count: 1 },
];

function show(refused: Run["refused_orders"], lang: "en" | "ru" = "en") {
  localStorage.setItem("bt.lang", lang);
  return render(
    <I18nProvider>
      <RefusedStrip refused={refused} />
    </I18nProvider>,
  );
}

afterEach(() => localStorage.clear());

// B6-crowded-markers AC-12, AC-13
describe("RefusedStrip", () => {
  it("lists every reason with its grouped count in the API's order", () => {
    show(ALL);
    expect(screen.getByTestId("refused-strip")).toHaveTextContent(
      "⚠ Orders refused: 65,917 insufficient margin · 7 invalid stops · 1 no position · 1 opposite position · 1 volume exceeds position",
    );
  });

  it("uses the Russian labels with the same comma-grouped counts", () => {
    show(ALL, "ru");
    expect(screen.getByTestId("refused-strip")).toHaveTextContent(
      "⚠ Отклонено ордеров: 65,917 недостаточно маржи · 7 неверные стопы · 1 нет позиции · 1 встречная позиция · 1 объём больше позиции",
    );
  });

  it("shows an unknown reason as the API gives it, as text", () => {
    show([
      { reason: "unknown", count: 2 },
      { reason: "<b>market_closed</b>", count: 1 },
    ]);
    const strip = screen.getByTestId("refused-strip");
    expect(strip).toHaveTextContent("⚠ Orders refused: 2 unknown · 1 <b>market_closed</b>");
    expect(strip.querySelector("b")).toBeNull();
  });

  it("keeps a reason named like an object property as given", () => {
    show([{ reason: "constructor", count: 3 }]);
    expect(screen.getByTestId("refused-strip")).toHaveTextContent(
      "⚠ Orders refused: 3 constructor",
    );
  });

  it("renders nothing without refused orders", () => {
    const { container } = show([]);
    expect(screen.queryByTestId("refused-strip")).toBeNull();
    expect(container).toBeEmptyDOMElement();
  });
});
