import { expect, type Page, test } from "@playwright/test";

// Run IDs and counts of `tests/e2e_app.py`: 400 bars, 13 trades, SMA 10 and SMA 30; and 20 bars,
// no trades, SMA 10 only.
const WITH_TRADES = "01JFZ00000000000000000E2E1";
const NO_TRADES = "01JFZ00000000000000000E2E2";

function watchConsole(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

test("a run opens from its link with candles, markers and lines (AC-24–AC-26)", async ({
  page,
}) => {
  const errors = watchConsole(page);
  await page.goto(`/runs/${WITH_TRADES}`);
  await expect(page.getByText("sample_ma_cross 1 · EURUSD H1")).toBeVisible();
  const chart = page.getByTestId("run-chart");
  await expect(chart).toHaveAttribute("data-bars", "400");
  await expect(chart).toHaveAttribute("data-markers", "26");
  await expect(chart).toHaveAttribute("data-lines", "2");
  const canvas = chart.locator("canvas").first();
  await expect(canvas).toBeVisible();
  const box = await canvas.boundingBox();
  expect(box?.width ?? 0).toBeGreaterThan(800);
  expect(box?.height ?? 0).toBeGreaterThan(300);
  await expect(page.getByText("No trades in this run.")).toHaveCount(0);
  await page.screenshot({ path: "e2e/screenshots/run-viewer-1440.png", fullPage: true });
  expect(errors).toEqual([]);
});

test("a run without trades draws its chart and says so (AC-28)", async ({ page }) => {
  const errors = watchConsole(page);
  await page.goto(`/runs/${NO_TRADES}`);
  await expect(page.getByText("No trades in this run.")).toBeVisible();
  const chart = page.getByTestId("run-chart");
  await expect(chart).toHaveAttribute("data-bars", "20");
  await expect(chart).toHaveAttribute("data-markers", "0");
  await expect(chart).toHaveAttribute("data-lines", "1");
  await expect(chart.locator("canvas").first()).toBeVisible();
  await page.screenshot({ path: "e2e/screenshots/run-viewer-no-trades-1440.png" });
  expect(errors).toEqual([]);
});

test("an unknown run and an unknown page (AC-30, AC-33)", async ({ page }) => {
  await page.goto("/runs/01JFZ0000000000000000000ZZ");
  await expect(page.getByText("Run 01JFZ0000000000000000000ZZ not found.")).toBeVisible();
  await page.goto("/");
  await expect(page.getByText("Open a run from its link; bt run prints it.")).toBeVisible();
  await page.goto("/nope");
  await expect(page.getByText("Page not found.")).toBeVisible();
});
