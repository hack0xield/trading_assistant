import { expect, type Page, test } from "@playwright/test";

// Launch on the repo's `strategies/` (`tests/e2e_app.py`, writes allowed): `margin_zone_e50`, whose
// schema fixes `timeframes` to M1 and H4, and its config `eurusd_a` (fixes-2026-12-13).
const SHOTS = process.env.BT_SHOTS ?? "e2e/screenshots";

const row = (page: Page, key: string) => page.locator(`[data-key="${key}"]`);

test.describe("Launch", () => {
  test.beforeEach(({ isMobile }) => {
    test.skip(isMobile, "the control panel is desktop-first (BTS-1.43)");
  });

  test("Run from margin_zone_e50 defaults with a period opens the job page (AC-3)", async ({
    page,
  }) => {
    await page.goto("/launch?type=margin_zone_e50");
    await expect(row(page, "timeframes")).toContainText("M1 + H4");
    await expect(row(page, "timeframes")).toContainText("Fixed by margin_zone_e50");
    // The type gives no instrument or spread (`margin_zone_e50 default: none`): pick them.
    await page.getByRole("combobox", { name: "instruments" }).selectOption("EURUSD");
    await row(page, "costs.spread_points").getByRole("button", { name: "bar" }).click();
    await page.getByRole("textbox", { name: "period.from" }).fill("2026-03-02");
    await page.getByRole("textbox", { name: "period.to" }).fill("2026-03-31");
    const sent = page.waitForRequest(
      (r) => r.method() === "POST" && new URL(r.url()).pathname === "/api/v1/jobs",
    );
    await page.getByRole("button", { name: "Run backtest" }).click();
    const body = (await sent).postDataJSON();
    expect(body.config.timeframes).toEqual(["M1", "H4"]);
    expect(body.config.datasets).toEqual(["cme_margins", "trading_calendar"]); // AC-22
    await expect(page).toHaveURL(/\/jobs\/[0-9A-Z]{26}$/);
  });

  test("draws the spread switch as wide as its buttons (AC-5)", async ({ page }) => {
    await page.goto("/launch?config=margin_zone_e50/eurusd_a");
    const group = page.getByRole("group", { name: "costs.spread_points: number or constant" });
    await expect(group).toBeVisible();
    const box = await group.boundingBox();
    let buttons = 0;
    for (const b of await group.getByRole("button").all())
      buttons += (await b.boundingBox())?.width ?? 0;
    expect(box).not.toBeNull();
    // the buttons plus the 1 px border on each side, no empty space beside them
    expect(box?.width ?? 0).toBeLessThanOrEqual(buttons + 2.5);
  });

  test("screenshots of eurusd_a and the defaults in both themes (AC-21)", async ({ page }) => {
    for (const [scheme, suffix] of [
      ["light", ""],
      ["dark", "Dark"],
    ] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto("/launch?config=margin_zone_e50/eurusd_a");
      const floor = page.getByRole("textbox", { name: "costs.min_spread_points" });
      await floor.fill("6"); // shows Undo edit and Set to default, as the Launch artboard does
      await expect(
        row(page, "costs.min_spread_points").getByRole("button", { name: "Set to default: 0" }),
      ).toBeVisible();
      await page.screenshot({ path: `${SHOTS}/Launch${suffix}.png`, fullPage: true });
      await page.goto("/launch?type=margin_zone_e50");
      await expect(row(page, "timeframes")).toContainText("M1 + H4");
      await page.screenshot({ path: `${SHOTS}/LaunchDefaults${suffix}.png`, fullPage: true });
    }
  });
});
