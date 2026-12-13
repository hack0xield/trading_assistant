import { expect, test } from "@playwright/test";

// Fixtures of `tests/e2e_app.py` (write_data): EURUSD cached in 2026-03 and 2026-04 with a 2 h gap
// across the month end, an outlier bar and a closed weekday; GBPUSD in 2026-03 and 2026-05;
// XAUUSD only in the profile's symbol map; `trading_calendar` in two scopes and `cme_margins`.
const SHOTS = process.env.BT_SHOTS ?? "e2e/screenshots";

test.describe("Data page", () => {
  test.beforeEach(({ isMobile }) => {
    test.skip(isMobile, "the Data page is desktop-first (spec 3.4)");
  });

  test("lists the symbols, opens a symbol's months and a dataset's versions, then Russian (AC-16, AC-19, AC-20, AC-21, AC-32)", async ({
    page,
  }) => {
    await page.goto("/data");
    await expect(page.getByRole("heading", { name: "Data", level: 1 })).toBeVisible();

    const eur = page.getByRole("row").filter({ hasText: "EURUSD" });
    await expect(eur).toContainText("2026-03");
    await expect(eur).toContainText("⚠ 1");
    await expect(eur).toContainText("2 h 00 m");
    await expect(page.getByRole("row").filter({ hasText: "XAUUSD" })).toContainText("not cached");

    // the first symbol with a cached month is open
    await expect(page.getByRole("heading", { name: /^EURUSD · M1 by month/ })).toBeVisible();
    await expect(
      page.getByRole("img", { name: "2026-03, Cached, gaps, 1 gaps, v1" }),
    ).toBeVisible();
    await expect(
      page.getByRole("img", { name: "2026-02, At the broker, not cached" }),
    ).toBeVisible();
    await expect(page.getByText("kept as the broker sent them")).toBeVisible();

    await page.getByRole("row", { name: /^GBPUSD / }).click();
    await expect(page.getByRole("heading", { name: /^GBPUSD · M1 by month/ })).toBeVisible();
    await expect(page.getByText("No gaps", { exact: true })).toBeVisible();

    await page.getByRole("row", { name: /^trading_calendar .*metaquotes-demo/ }).click();
    await expect(page.getByText("trading_calendar · versions, newest first")).toBeVisible();
    await expect(page.getByText("v2 · latest")).toBeVisible();
    await expect(page.getByRole("row").filter({ hasText: /^v1/ })).toBeVisible();
    await expect(page.getByRole("row", { name: /^trading_calendar .*other-broker/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /^(Details|Versions)/ })).toHaveCount(0);

    await page.getByRole("button", { name: "RU", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Данные", level: 1 })).toBeVisible();
    await expect(page.getByRole("heading", { name: /^GBPUSD · M1 по месяцам/ })).toBeVisible();
    await expect(page.getByText("trading_calendar · версии, новые сверху")).toBeVisible();
  });

  test("screenshots in both themes", async ({ page }) => {
    for (const [scheme, file] of [
      ["light", "Data"],
      ["dark", "DataDark"],
    ] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto("/data");
      await page.getByRole("row", { name: /^cme_margins .*global/ }).click();
      await expect(page.getByText("cme_margins · versions, newest first")).toBeVisible();
      await expect(
        page.getByRole("img", { name: "2026-03, Cached, gaps, 1 gaps, v1" }),
      ).toBeVisible();
      await page.screenshot({ path: `${SHOTS}/${file}.png`, fullPage: true });
    }
  });

  test("has no sideways scroll at 360 px (spec 3.4)", async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 800 });
    await page.goto("/data");
    await expect(page.getByRole("heading", { name: /^EURUSD · M1 by month/ })).toBeVisible();
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width).toBeLessThanOrEqual(360);
  });
});
