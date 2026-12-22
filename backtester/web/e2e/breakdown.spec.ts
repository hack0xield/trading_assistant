import { expect, test } from "@playwright/test";

// `tests/e2e_app.py`: PANELS has 60 trades and the `metaquotes-demo` broker profile.
const PANELS = "01JFZ00000000000000000E2E5";
const SHOTS = process.env.BT_SHOTS ?? "e2e/screenshots";

test("AC-15, AC-22: the Breakdown tab shows four tables; on a phone one column, 44 px rows, no sideways scroll", async ({
  page,
  isMobile,
}) => {
  await page.goto(`/runs/${PANELS}`);
  await page.getByRole("tab", { name: /^Breakdown/ }).click();
  await expect(page.getByText(/broker server time/)).toBeVisible();
  const names = ["By session", "By direction", "By weekday", "By hour"];
  const panel = page.getByRole("tabpanel");
  const tables = panel.getByRole("table");
  await expect(tables).toHaveCount(4);
  for (const [i, name] of names.entries()) await expect(tables.nth(i)).toHaveAccessibleName(name);
  await expect(panel.getByRole("table", { name: "By hour" }).locator("tbody tr")).toHaveCount(24);
  await page.screenshot({
    path: `${SHOTS}/breakdown-${isMobile ? "phone" : "desktop"}.png`,
    fullPage: true,
  });

  if (isMobile) {
    const viewport = page.viewportSize();
    expect(viewport).not.toBeNull();
    const boxes = await Promise.all(
      names.map(async (n) => panel.getByRole("table", { name: n }).boundingBox()),
    );
    // One column: each table starts under the previous one, at the same left edge.
    for (let i = 1; i < boxes.length; i++) {
      expect(boxes[i]?.y ?? 0).toBeGreaterThan(
        (boxes[i - 1]?.y ?? 0) + (boxes[i - 1]?.height ?? 0) - 1,
      );
      expect(Math.abs((boxes[i]?.x ?? 0) - (boxes[0]?.x ?? 0))).toBeLessThan(1);
    }
    const heights = await page
      .locator("tbody tr")
      .evaluateAll((rows) => rows.map((r) => r.getBoundingClientRect().height));
    expect(heights.length).toBeGreaterThan(24);
    for (const h of heights) expect(h).toBeGreaterThanOrEqual(44);
    await page.setViewportSize({ width: 360, height: 800 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    const tableWidths = await panel
      .locator("table")
      .evaluateAll((ts) => ts.map((t) => t.scrollWidth <= (t.parentElement?.clientWidth ?? 0) + 1));
    expect(tableWidths.every(Boolean)).toBe(true);
    await page.screenshot({ path: `${SHOTS}/breakdown-360.png`, fullPage: true });
  }
});
