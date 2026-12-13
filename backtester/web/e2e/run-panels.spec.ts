import { expect, type Locator, type Page, test } from "@playwright/test";

// `tests/e2e_app.py`: PANELS has 60 trades (the 9th ambiguous), 7 orders, 8 signals, 2 data gaps
// and a 7-row log, one row in the weekend gap; each project deletes its own run.
const PANELS = "01JFZ00000000000000000E2E5";
const DELETE_DESKTOP = "01JFZ00000000000000000E2E6";
const DELETE_PHONE = "01JFZ00000000000000000E2E7";
const SHOTS = process.env.BT_SHOTS ?? "e2e/screenshots";

const range = async (page: Page): Promise<[number, number]> => {
  const chart = page.getByTestId("run-chart");
  return [
    Number(await chart.getAttribute("data-from")),
    Number(await chart.getAttribute("data-to")),
  ];
};
const tab = (page: Page, name: RegExp) => page.getByRole("tab", { name });
const trade = (page: Page, isMobile: boolean, n: number): Locator =>
  isMobile
    ? page.getByRole("button").filter({ hasText: new RegExp(`^#${n} `) })
    : page
        .getByRole("row")
        .filter({ has: page.getByRole("cell", { name: String(n), exact: true }) });
const logRow = (page: Page, isMobile: boolean, text: string): Locator =>
  isMobile
    ? page.getByRole("button").filter({ hasText: text })
    : page.getByRole("row").filter({ hasText: text });

test("stats, strip, tab counts and paging (AC-16, AC-17, AC-19, AC-20, AC-21)", async ({
  page,
  isMobile,
}) => {
  await page.goto(`/runs/${PANELS}`);
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
  const strip = page.getByTestId("warning-strip");
  await expect(strip).toContainText("2 data gaps, longest 2 h 05 m");
  await expect(strip).toContainText("1 warnings");
  await expect(strip).toContainText("1 errors");
  await expect(page.getByText(/^(rare|popular|untested)/).first()).toBeVisible();
  if (isMobile) await expect(page.getByTestId("stats-row")).toBeHidden();
  else await expect(page.getByTestId("stats-row")).toContainText("Net P&L");
  await expect(tab(page, /^Trades\s*60/)).toBeVisible();
  await expect(tab(page, /^Orders/)).toBeVisible();
  await expect(tab(page, /^Log\s*7/)).toBeVisible();
  const bottom = page.getByTestId("pager-bottom");
  await expect(bottom.getByText("1–50 of 60")).toBeVisible();
  await bottom.getByRole("button", { name: "Next page" }).click();
  await expect(bottom.getByText("51–60 of 60")).toBeVisible();
  await bottom.getByRole("button", { name: "Previous page" }).click();
  await expect(bottom.getByText("1–50 of 60")).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(isMobile ? 390 : 1440);
});

test("a trade row moves the chart, by click and by Enter (AC-26)", async ({ page, isMobile }) => {
  await page.goto(`/runs/${PANELS}`);
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
  const before = await range(page);
  const row = trade(page, isMobile, 3).first();
  await row.click();
  await expect.poll(async () => (await range(page))[0]).not.toBe(before[0]);
  const first = await range(page);
  // Trade 3 enters at bar 14: the view starts 10 bars before it.
  const entry = Date.parse("2025-03-03T14:00:00Z") / 1000;
  expect(first[0]).toBeLessThanOrEqual(entry - 10 * 3600 + 3600);
  expect(first[1]).toBeGreaterThan(entry);
  if (isMobile) await expect(page.getByTestId("chart-trade")).toHaveText("#3 of 60");
  else await expect(row).toHaveAttribute("aria-current", "true");
  const other = trade(page, isMobile, 6).first();
  await other.focus();
  await page.keyboard.press("Enter");
  await expect.poll(async () => (await range(page))[0]).toBeGreaterThan(first[0]);
  if (!isMobile) await expect(other).toHaveAttribute("aria-current", "true");
});

test("the Log tab: level control and a log row moves the chart (AC-24, AC-25, AC-27)", async ({
  page,
  isMobile,
}) => {
  await page.goto(`/runs/${PANELS}`);
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
  await tab(page, /^Log/).click();
  const level = page.getByRole("group", { name: "Log level" });
  await expect(level.getByRole("button", { name: /^Info\s*7/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByText("The bar spread was below 4 points")).toBeVisible();
  await level.getByRole("button", { name: /Error/ }).click();
  await expect(page.getByText("The bar spread was below 4 points")).toHaveCount(0);
  await expect(page.getByText("Order rejected by the broker.")).toBeVisible();
  await level.getByRole("button", { name: /Warning/ }).click();
  await expect(page.getByText("No EURUSD M1 bars for 46 m.")).toBeVisible();
  const before = await range(page);
  await logRow(page, isMobile, "No EURUSD M1 bars for 46 m.").first().click();
  await expect.poll(async () => (await range(page))[0]).not.toBe(before[0]);
  const [from, to] = await range(page);
  const at = Date.parse("2025-03-04T00:00:00Z") / 1000;
  expect(Math.abs(from - (at - 36000))).toBeLessThanOrEqual(3600);
  expect(Math.abs(to - (at + 36000))).toBeLessThanOrEqual(3600);
});

test("a log row in the weekend gap shows 10 bars of Friday and 10 of Monday (B6 AC-4, AC-5)", async ({
  page,
  isMobile,
}) => {
  await page.goto(`/runs/${PANELS}`);
  const chart = page.getByTestId("run-chart");
  await expect(chart).toHaveAttribute("data-bars", "400");
  await tab(page, /^Log/).click();
  const before = await range(page);
  // At Friday 2025-03-07 23:30, between Friday's last H1 bar (23:00) and Monday's first (00:00).
  await logRow(page, isMobile, "Late on Friday").first().click();
  await expect.poll(async () => (await range(page))[0]).not.toBe(before[0]);
  const [from, to] = await range(page);
  const fridayLast = Date.parse("2025-03-07T23:00:00Z") / 1000;
  const mondayFirst = Date.parse("2025-03-10T00:00:00Z") / 1000;
  // Counted along the bars, so the weekend takes no space: 10 bars back from Friday's last and
  // 10 on from Monday's first, each within one bar.
  expect(Math.abs(from - (fridayLast - 10 * 3600))).toBeLessThanOrEqual(3600);
  expect(Math.abs(to - (mondayFirst + 10 * 3600))).toBeLessThanOrEqual(3600);
  // The view's bars reach from the Friday to the Monday.
  expect(new Date(from * 1000).getUTCDay()).toBe(5);
  expect(new Date(to * 1000).getUTCDay()).toBe(1);
});

test("Run details, orders and signals tabs (AC-18, AC-22, AC-23)", async ({ page, isMobile }) => {
  await page.goto(`/runs/${PANELS}`);
  await tab(page, /^Orders/).click();
  await expect(page.getByTestId("pager-bottom").getByText("1–7 of 7")).toBeVisible();
  await tab(page, /^Signals/).click();
  await expect(page.getByTestId("pager-bottom").getByText("1–8 of 8")).toBeVisible();
  await tab(page, /^Run details/).click();
  await expect(page.getByText("Data quality")).toBeVisible();
  await expect(page.getByText("2 h 05 m").first()).toBeVisible();
  // run-origin-2026-12-13 AC-6, AC-8, AC-10, AC-12, AC-13: Edited from, then Parameters.
  await expect(page.getByRole("heading", { name: "Edited from e2e_base" })).toBeVisible();
  await expect(page.getByText("Saved as e2e")).toBeVisible();
  await expect(page.getByRole("note")).toContainText("e2e_base no longer exists");
  // The phone shows the lines as a list of two-line rows, the desktop as a table.
  const changes = isMobile
    ? page.getByRole("list", { name: "Changes from e2e_base" })
    : page.getByRole("table", { name: "Changes from e2e_base" });
  await expect(changes.getByRole(isMobile ? "listitem" : "row")).toHaveCount(isMobile ? 2 : 3);
  await expect(changes.getByText("params.slow")).toBeVisible();
  await expect(changes.getByText("period")).toBeVisible();
  await expect(page.getByText("edited", { exact: true })).toHaveCount(1);
  // Parameters follow the config's order, not record.json's sorted one (AC-25).
  const keys = page.getByRole("heading", { name: "Parameters" }).locator("..").locator("dt code");
  await expect(keys.first()).toHaveText("type");
  await expect(keys.nth(1)).toHaveText(/^params\./);
  const tops = await page
    .getByRole("heading", { level: 3 })
    .evaluateAll((hs) => hs.map((h) => h.getBoundingClientRect().top));
  expect(tops).toEqual([...tops].sort((a, b) => a - b));
});

test("the legend sheet opens on a phone (AC-36)", async ({ page, isMobile }) => {
  test.skip(!isMobile, "the sheet is the phone's legend");
  await page.goto(`/runs/${PANELS}`);
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
  const header = page.getByTestId("chart-header");
  await header.getByRole("button", { name: "Legend" }).click();
  const sheet = page.getByRole("dialog", { name: "Legend" });
  await expect(sheet).toBeVisible();
  await sheet.getByRole("button", { name: "Done" }).click();
  await expect(sheet).toBeHidden();
});

test("the phone shows one column in the order of AC-35", async ({ page, isMobile }) => {
  test.skip(!isMobile, "phone layout");
  await page.goto(`/runs/${PANELS}`);
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
  const parts = [
    page.getByRole("heading", { level: 1 }),
    page.getByTestId("warning-strip"),
    page.getByTestId("stats-headline"),
    page.getByTestId("run-chart"),
    page.getByTestId("stats-grid"),
    page.getByRole("tablist"),
  ];
  const tops: number[] = [];
  for (const part of parts) {
    await expect(part).toBeVisible();
    tops.push((await part.boundingBox())?.y ?? Number.NaN);
  }
  expect(tops).toEqual([...tops].sort((a, b) => a - b));
  expect(new Set(tops).size).toBe(tops.length);
});

test("controls are at least 44 px and nothing scrolls sideways at 360 px (AC-38)", async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, "phone layout");
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto(`/runs/${PANELS}`);
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
  for (const name of [/^Trades/, /^Orders/, /^Signals/, /^Log/, /^Run details/]) {
    const box = await tab(page, name).boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  for (const name of ["Legend", "Next page", "Next trade", "Previous trade"]) {
    const box = await page.getByRole("button", { name }).first().boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  const rows = page.getByRole("button").filter({ hasText: /^#1 / });
  expect((await rows.first().boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  await tab(page, /^Log/).click();
  for (const b of await page.getByRole("group", { name: "Log level" }).getByRole("button").all()) {
    expect((await b.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  // Both Retry buttons: the page strip (equity fails) and the tab strip (signals fail).
  await page.route(/\/equity$|\/signals\?/, (route) => route.fulfill({ status: 500 }));
  await page.goto(`/runs/${PANELS}`);
  const pageStrip = page.getByRole("alert").filter({ hasText: "Could not load equity" });
  await tab(page, /^Signals/).click();
  const tabStrip = page.getByRole("alert").filter({ hasText: "Could not load signals" });
  for (const strip of [pageStrip, tabStrip]) {
    const retry = strip.getByRole("button", { name: "Retry" });
    await expect(retry).toBeVisible();
    expect((await retry.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
});

test("?lang=ru shows the labels in Russian (AC-49)", async ({ page }) => {
  await page.goto(`/runs/${PANELS}?lang=ru`);
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
  await expect(tab(page, /^Сделки/)).toBeVisible();
  await tab(page, /^Журнал/).click();
  await expect(page.getByRole("group", { name: "Уровень журнала" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Ошибка/ })).toBeVisible();
  await tab(page, /^Данные запуска/).click();
});

test("Delete… removes the run and opens the Runs page (AC-39–AC-45)", async ({
  page,
  isMobile,
}) => {
  const id = isMobile ? DELETE_PHONE : DELETE_DESKTOP;
  await page.goto(`/runs/${id}`);
  await page.getByRole("button", { name: "Delete…" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText(id);
  await dialog.getByRole("button", { name: "Delete run" }).click();
  await expect(page).toHaveURL(/\/strategies\/sample_ma_cross/);
  await expect(page.getByRole("link", { name: id })).toHaveCount(0);
  await page.goto(`/runs/${id}`);
  await expect(page.getByRole("heading", { name: "No run with this ID" })).toBeVisible();
});

test("screenshots of the run in both themes", async ({ page, isMobile }) => {
  const name = isMobile ? "Phone" : "Desktop";
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto(`/runs/${PANELS}`);
    await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${SHOTS}/Panels${name}-${scheme}.png`, fullPage: true });
    await tab(page, /^Log/).click();
    await page.screenshot({ path: `${SHOTS}/PanelsLog${name}-${scheme}.png`, fullPage: true });
  }
});

// AC-25: Run details and the save dialog, to compare with design/screens (RunViewerDetails*,
// RunViewerPhoneDetails*, RunViewerSave).
test("screenshots of Run details and the save dialog", async ({ page, isMobile }) => {
  const name = isMobile ? "Phone" : "Desktop";
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto(`/runs/${PANELS}`);
    await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", "400");
    await tab(page, /^Run details/).click();
    await expect(page.getByRole("heading", { name: "Edited from e2e_base" })).toBeVisible();
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${SHOTS}/Details${name}-${scheme}.png`, fullPage: true });
    if (scheme === "light") {
      await page.getByRole("button", { name: "Save as config…" }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("textbox", { name: "Name" }).fill("test1");
      await expect(dialog.getByText(/This run moves to the new config/)).toBeVisible();
      await page.screenshot({ path: `${SHOTS}/Save${name}-${scheme}.png`, fullPage: true });
    }
  }
});
