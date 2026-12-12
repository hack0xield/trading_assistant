import { expect, type Page, test } from "@playwright/test";

// Run IDs and counts of `tests/e2e_app.py`: 400 bars, 13 trades, SMA 10 and SMA 30; 20 bars, no
// trades, SMA 10 and SMA 30 (nothing to draw yet); and the first run's bars with a zone, a level with final values, a marker,
// limit and stop orders and an equity curve.
const WITH_TRADES = "01JFZ00000000000000000E2E1";
const NO_TRADES = "01JFZ00000000000000000E2E2";
const RICH = "01JFZ00000000000000000E2E3";
const SHOTS = process.env.BT_SHOTS ?? "e2e/screenshots";

function watchConsole(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

test.describe("desktop", () => {
  test.skip(({ isMobile }) => isMobile, "the phone project has its own tests below");

  test("a run opens from its link with candles, markers and lines (AC-26, AC-30)", async ({
    page,
  }) => {
    const errors = watchConsole(page);
    await page.goto(`/runs/${WITH_TRADES}`);
    await expect(page.getByText("sample_ma_cross v1 · EURUSD · e2e")).toBeVisible();
    const chart = page.getByTestId("run-chart");
    await expect(chart).toHaveAttribute("data-bars", "400");
    await expect(chart).toHaveAttribute("data-markers", "26");
    await expect(chart).toHaveAttribute("data-lines", "2");
    const canvas = chart.locator("canvas").first();
    await expect(canvas).toBeVisible();
    const box = await canvas.boundingBox();
    expect(box?.width ?? 0).toBeGreaterThan(600);
    expect(box?.height ?? 0).toBeGreaterThan(250);
    await expect(page.getByText("No trades in this run.")).toHaveCount(0);
    await expect(page.getByText("No equity curve stored for this run.")).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("a run without trades draws its chart and says so (AC-58)", async ({ page }) => {
    const errors = watchConsole(page);
    await page.goto(`/runs/${NO_TRADES}`);
    // The chart's own note; the empty Trades tab (B2-run-panels AC-30) says the same.
    const area = page.getByTestId("chart-area");
    await expect(area.getByText("No trades in this run.")).toBeVisible();
    const chart = page.getByTestId("run-chart");
    await expect(chart).toHaveAttribute("data-bars", "20");
    await expect(chart).toHaveAttribute("data-markers", "0");
    await expect(chart).toHaveAttribute("data-lines", "2");
    await expect(chart.locator("canvas").first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("elements, orders and equity are drawn and a legend row hides one without a request (AC-32–AC-38, AC-55, AC-56)", async ({
    page,
  }) => {
    const errors = watchConsole(page);
    const chartRequests: string[] = [];
    page.on("request", (r) => {
      if (r.url().includes("/chart")) chartRequests.push(r.url());
    });
    await page.goto(`/runs/${RICH}`);
    const chart = page.getByTestId("run-chart");
    await expect(chart).toHaveAttribute("data-bars", "400");
    // SMA 10, SMA 30 and the level's used and final values; a zone's used and final values.
    await expect(chart).toHaveAttribute("data-lines", "4");
    await expect(chart).toHaveAttribute("data-zones", "2");
    await expect(chart).toHaveAttribute("data-dots", "1");
    await expect(chart).toHaveAttribute("data-orders", "4");
    await expect(chart).not.toHaveAttribute("data-equity", "0");
    await expect(chart).toHaveAttribute("data-hidden", "");
    await expect(page.getByText("No equity curve stored for this run.")).toHaveCount(0);

    const legend = page.getByRole("region", { name: "Legend" });
    const boxes = legend.getByRole("checkbox");
    await expect(boxes).toHaveCount(5 + 5 + 2);
    for (const box of await boxes.all()) await expect(box).toBeChecked();
    await expect(legend.getByText("has final")).toHaveCount(2);
    await expect(legend.locator("label", { hasText: "Pending orders" })).toContainText("3");

    await page.screenshot({ path: `${SHOTS}/RunViewer.png`, fullPage: true });
    const before = chartRequests.length;
    await legend.getByRole("checkbox", { name: "Pivot" }).click();
    await expect(chart).toHaveAttribute("data-hidden", "element:Pivot");
    await expect(legend.getByRole("checkbox", { name: "Pivot" })).not.toBeChecked();
    await legend.getByRole("checkbox", { name: "Equity" }).click();
    await legend.getByRole("checkbox", { name: "Pending orders" }).click();
    await expect(chart).toHaveAttribute("data-hidden", "element:Pivot,equity,orders");
    await legend.getByRole("checkbox", { name: "Pivot" }).click();
    await expect(chart).toHaveAttribute("data-hidden", "equity,orders");
    await legend.getByRole("button", { name: "Show all" }).click();
    await expect(chart).toHaveAttribute("data-hidden", "");
    for (const box of await boxes.all()) await expect(box).toBeChecked();
    await expect(legend.getByRole("button", { name: "Show all" })).toBeDisabled();
    // Hide all leaves only the candles (AC-76, AC-78).
    await legend.getByRole("button", { name: "Hide all" }).click();
    await expect(chart).toHaveAttribute(
      "data-hidden",
      [
        "buy",
        "drawdown",
        "element:Band",
        "element:Peak",
        "element:Pivot",
        "element:SMA 10",
        "element:SMA 30",
        "equity",
        "exit",
        "orders",
        "short",
        "sltp",
      ].join(","),
    );
    for (const box of await boxes.all()) await expect(box).not.toBeChecked();
    await expect(legend.getByRole("button", { name: "Hide all" })).toBeDisabled();
    await legend.getByRole("button", { name: "Show all" }).click();
    await expect(chart).toHaveAttribute("data-hidden", "");
    expect(chartRequests.length).toBe(before);
    expect(errors).toEqual([]);
  });

  test("a marker's bar shows a tooltip line naming it, and other bars none (AC-90, AC-91)", async ({
    page,
  }) => {
    await page.goto(`/runs/${RICH}`);
    const chart = page.getByTestId("run-chart");
    await expect(chart).toHaveAttribute("data-bars", "400");
    const box = await chart.boundingBox();
    if (!box) throw new Error("no chart box");
    // RICH's first Peak marker: bar 5, 2025-03-03 05:00 UTC, at its high 1.08395 with "peak 5".
    const bar5 = Date.parse("2025-03-03T05:00:00Z") / 1000;
    const y = box.y + 120;
    /** The x of the bar opening at `time`: a sweep from the left until the crosshair is on it. */
    const xOf = async (time: number) => {
      for (let x = box.x + 1; x < box.x + 120; x += 1) {
        await page.mouse.move(x, y);
        if (Number(await chart.getAttribute("data-crosshair")) === time) return x;
      }
      throw new Error(`no x for ${time}`);
    };
    const x5 = await xOf(bar5);
    const tooltip = page.getByRole("tooltip");
    await expect(tooltip).toHaveText("Peak · 1.08395 · peak 5");
    await xOf(bar5 + 3600);
    await expect(tooltip).toHaveCount(0);
    // A hidden element has no tooltip line.
    await page
      .getByRole("region", { name: "Legend" })
      .getByRole("checkbox", { name: "Peak" })
      .click();
    await page.mouse.move(x5 + 1, y);
    await page.mouse.move(x5, y);
    await expect(chart).toHaveAttribute("data-crosshair", String(bar5));
    await expect(tooltip).toHaveCount(0);
  });

  test("the dark theme draws the same run (AC-54)", async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("bt.theme", "dark"));
    await page.goto(`/runs/${RICH}`);
    await expect(page.getByTestId("run-chart")).toHaveAttribute("data-orders", "4");
    await expect(page.locator("html")).toHaveClass(/dark/);
    await page.screenshot({ path: `${SHOTS}/RunViewerDark.png`, fullPage: true });
  });

  test("an unknown run and an unknown page (AC-43)", async ({ page }) => {
    await page.goto("/runs/01JFZ0000000000000000000ZZ");
    await expect(page.getByText("No run has this ID on this server.")).toBeVisible();
    await page.goto("/nope");
    await expect(page.getByText("Page not found.")).toBeVisible();
  });
});

test.describe("phone", () => {
  test.skip(({ isMobile }) => !isMobile, "desktop is covered above");

  test("a run opens, its legend is a sheet and a row hides an element, with no sideways scroll (3.2)", async ({
    page,
  }) => {
    const errors = watchConsole(page);
    await page.goto(`/runs/${RICH}`);
    const chart = page.getByTestId("run-chart");
    await expect(chart).toHaveAttribute("data-bars", "400");
    await expect(chart.locator("canvas").first()).toBeVisible();
    await expect(page.getByRole("region", { name: "Legend" })).toBeHidden();
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width).toBeLessThanOrEqual(390);
    await page.screenshot({ path: `${SHOTS}/RunViewerPhone.png`, fullPage: true });

    await page.getByRole("button", { name: "Legend" }).click();
    const sheet = page.getByRole("dialog", { name: "Legend" });
    await expect(sheet).toBeVisible();
    await sheet.getByRole("checkbox", { name: "Band" }).click();
    await expect(chart).toHaveAttribute("data-hidden", "element:Band");
    await page.screenshot({ path: `${SHOTS}/RunViewerPhoneSheet.png` });
    await sheet.getByRole("button", { name: "Done" }).click();
    await expect(sheet).toBeHidden();
    expect(errors).toEqual([]);
  });
});
