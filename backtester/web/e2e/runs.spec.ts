import { expect, test } from "@playwright/test";

const RICH = "01JFZ00000000000000000E2E3";
const SHOTS = process.env.BT_SHOTS ?? "e2e/screenshots";

test("the Runs page lists the strategy and its runs, and a run ID opens the run (AC-21, AC-24)", async ({
  page,
  isMobile,
}) => {
  await page.goto("/strategies");
  await expect(page.getByRole("heading", { name: "Strategy types" })).toBeVisible();
  await expect(page.getByRole("link", { name: /sample_ma_cross/ }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: RICH })).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(isMobile ? 390 : 1440);
  await page.screenshot({
    path: `${SHOTS}/${isMobile ? "RunsPhone" : "Runs"}.png`,
    fullPage: true,
  });
  await page.getByRole("link", { name: RICH }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/${RICH}$`));
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
});

test("a click anywhere in a History row opens its run, a Ctrl+click in a new tab (AC-73)", async ({
  page,
}) => {
  await page.goto("/strategies");
  const row = page.getByRole("row").filter({ has: page.getByRole("link", { name: RICH }) });
  const popup = page.waitForEvent("popup");
  await row.getByText("admin").click({ modifiers: ["ControlOrMeta"] });
  await expect(await popup).toHaveURL(new RegExp(`/runs/${RICH}$`));
  await expect(page).toHaveURL(/\/strategies$/);
  await row.getByText("admin").click();
  await expect(page).toHaveURL(new RegExp(`/runs/${RICH}$`));
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
});

const LIVE = "01JFZ00000000000000000E2EA";

test("Live now lists the running live run above History, and its row opens the viewer (AC-21, AC-24)", async ({
  page,
}) => {
  await page.goto("/strategies");
  const heading = page.getByRole("heading", { name: /Live now/ });
  await expect(heading).toBeVisible();
  const row = page
    .getByRole("row")
    .filter({ has: page.getByRole("link", { name: "● Live" }) })
    .first();
  await expect(row).toContainText("live");
  await expect(row).toContainText("—");
  // History leaves running runs out and adds Kind and Status.
  await expect(page.getByRole("link", { name: LIVE })).toHaveCount(0);
  const history = page.locator("section", {
    has: page.getByRole("heading", { name: /^History/ }),
  });
  await expect(history.getByRole("columnheader", { name: "Kind" })).toBeVisible();
  await expect(history.getByRole("columnheader", { name: "Status" })).toBeVisible();
  await row.getByText("admin").click();
  await expect(page).toHaveURL(new RegExp(`/runs/${LIVE}$`));
  await expect(page.getByTestId("run-status")).toContainText("● Live");
});
