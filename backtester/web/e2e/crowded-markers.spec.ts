import { expect, type Locator, type Page, test } from "@playwright/test";

// `tests/e2e_app.py` CROWDED: 48 H1 bars from 2025-03-03 00:00 UTC. Bar 10 holds 3 long and 2 short
// entries that exit on bar 12 at different prices; bar 30 holds 12 zero-length longs; bar 46 one
// zero-length short. Markers: ▲ and ▼ on bar 10, ▲ on bar 30, ▼ on bar 46 (4), and 5 + 12 + 1 exit
// dots (18): 22. Orders: 3 insufficient_margin, 1 invalid_stops and 1 with no reason, under one
// warning-strip.
const CROWDED = "01JFZ00000000000000000E2E8";
const BAR10 = Date.parse("2025-03-03T10:00:00Z") / 1000;
const BAR30 = Date.parse("2025-03-04T06:00:00Z") / 1000;
const BAR46 = Date.parse("2025-03-04T22:00:00Z") / 1000;
const REFUSED = "⚠ Orders refused: 3 insufficient margin · 1 invalid stops · 1 unknown";

async function open(page: Page) {
  await page.goto(`/runs/${CROWDED}`);
  const chart = page.getByTestId("run-chart");
  await expect(chart).toHaveAttribute("data-bars", "48");
  return chart;
}

/** Sweeps the mouse along the chart until the crosshair is on the bar `time`. */
async function hoverBar(page: Page, chart: Locator, time: number) {
  const box = await chart.boundingBox();
  if (!box) throw new Error("no chart box");
  const y = box.y + 120;
  for (let x = box.x + 1; x < box.x + box.width - 1; x += 1) {
    await page.mouse.move(x, y);
    if (Number(await chart.getAttribute("data-crosshair")) === time) return x;
  }
  throw new Error(`no x for ${time}`);
}

/** The tooltip stays inside the chart box and the page doesn't scroll sideways (6.11, AC-14). */
async function expectTooltipInside(page: Page, chart: Locator) {
  const tooltip = page.getByRole("tooltip");
  await expect(tooltip).toBeVisible();
  const box = await chart.boundingBox();
  const tip = await tooltip.boundingBox();
  if (!box || !tip) throw new Error("no box");
  expect(tip.x).toBeGreaterThanOrEqual(box.x - 0.5);
  expect(tip.x + tip.width).toBeLessThanOrEqual(box.x + box.width + 0.5);
  const sizes = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ]);
  expect(sizes[0]).toBeLessThanOrEqual(sizes[1] as number);
}

test.describe("desktop", () => {
  test.skip(({ isMobile }) => isMobile, "the phone project has its own tests below");

  test("one marker per bar and side, and the refused strip (AC-1, AC-3, AC-12)", async ({
    page,
  }) => {
    const chart = await open(page);
    await expect(chart).toHaveAttribute("data-markers", "22");
    const strip = page.getByTestId("refused-strip");
    await expect(strip).toHaveText(REFUSED);
    await expect(
      page.locator('[data-testid="warning-strip"] + [data-testid="refused-strip"]'),
    ).toHaveCount(1);
  });

  test("hovering a crowded bar lists its trades, 10 and `+2 more` at most (AC-5, AC-6)", async ({
    page,
  }) => {
    const chart = await open(page);
    const xOf = (time: number) => hoverBar(page, chart, time);
    const tooltip = page.getByRole("tooltip");
    await xOf(BAR10);
    const lines = (await tooltip.innerText()).split("\n");
    expect(lines).toHaveLength(5);
    expect(lines.map((l) => l.split(" · ")[0])).toEqual(["Buy", "Short", "Buy", "Short", "Buy"]);
    for (const l of lines)
      expect(l).toMatch(/→ \d\d:\d\d · [−+]?[\d,]+ pts · [−+]?\$[\d,]+\.\d\d$/);
    await xOf(BAR10 + 2 * 3600);
    await expect(tooltip).toHaveText(/^Buy · /);
    expect((await tooltip.innerText()).split("\n")).toHaveLength(5);
    await xOf(BAR30);
    const crowded = (await tooltip.innerText()).split("\n");
    expect(crowded).toHaveLength(11);
    expect(crowded.at(-1)).toBe("+2 more");
    await xOf(BAR10 + 3600);
    await expect(tooltip).toHaveCount(0);
  });

  test("a tooltip on the right-hand bar stays inside the chart (6.11)", async ({ page }) => {
    const chart = await open(page);
    await hoverBar(page, chart, BAR46);
    await expect(page.getByRole("tooltip")).toHaveText(/^Short · /);
    await expectTooltipInside(page, chart);
  });
});

test.describe("phone", () => {
  test.skip(({ isMobile }) => !isMobile, "desktop layout");

  for (const width of [390, 360]) {
    test(`the strip comes right after the warning strip, no sideways scroll at ${width} px (AC-14)`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 844 });
      await open(page);
      const strip = page.getByTestId("refused-strip");
      await expect(strip).toHaveText(REFUSED);
      await expect(
        page.locator('[data-testid="warning-strip"] + [data-testid="refused-strip"]'),
      ).toHaveCount(1);
      const sizes = await page.evaluate(() => [
        document.documentElement.scrollWidth,
        document.documentElement.clientWidth,
      ]);
      expect(sizes[0]).toBeLessThanOrEqual(sizes[1] as number);
    });

    test(`tooltips stay inside the chart, no sideways scroll at ${width} px (6.11, AC-14)`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 844 });
      const chart = await open(page);
      for (const bar of [BAR30, BAR46]) {
        await hoverBar(page, chart, bar);
        await expectTooltipInside(page, chart);
      }
    });
  }
});
