import { expect, type Locator, type Page, test } from "@playwright/test";

// The running live run of `tests/e2e_app.py` (`LIVE`): 48 H1 bars at the start, one more every 2 s
// through `LiveRunFiles.update`, an order event every 5th and a log row every 3rd. Each test runs
// on desktop and on a phone (AC-16); the page is never reloaded.
const LIVE = "01JFZ00000000000000000E2EA";
const HOUR = 3600;

const probe = (chart: Locator) =>
  chart.evaluate((el) => {
    const d = (el as HTMLElement).dataset;
    return { bars: Number(d.bars), from: Number(d.from), to: Number(d.to) };
  });

async function open(page: Page) {
  await page.goto(`/runs/${LIVE}`);
  const chart = page.getByTestId("run-chart");
  await expect(page.getByTestId("run-status")).toContainText("● Live");
  await expect(chart).not.toHaveAttribute("data-bars", "0");
  await expect(chart).toHaveAttribute("data-from", /\d/);
  await page.waitForTimeout(800);
  return chart;
}

// Every answer the page gets while updates arrive is a 2xx (live-start AC-16); an aborted request
// has no answer and is not counted.
let failed: string[] = [];
test.beforeEach(({ page }) => {
  failed = [];
  page.on("response", (r) => {
    if (r.status() >= 300) failed.push(`${r.status()} ${r.url()}`);
  });
});
test.afterEach(() => {
  expect(failed, "live-start AC-16: every request answers 2xx").toEqual([]);
});

const follow = (page: Page) => page.getByRole("button", { name: "Follow latest" });

test("AC-1, AC-16: a new bar and the updated time appear with no reload", async ({ page }) => {
  const chart = await open(page);
  const before = (await probe(chart)).bars;
  const status = page.getByTestId("run-status");
  await expect(status).toBeVisible();
  await expect(chart).not.toHaveAttribute("data-bars", String(before), { timeout: 15_000 });
  await expect(status).toContainText(/● Live · updated \d\d:\d\d:\d\d/);
  const first = await status.textContent();
  await expect(status).not.toHaveText(first ?? "", { timeout: 15_000 });
  expect((await probe(chart)).bars).toBeGreaterThan(before);
});

test("AC-5, AC-16: a view with the newest bar follows it at the same span", async ({ page }) => {
  const chart = await open(page);
  await expect(follow(page)).toHaveCount(0);
  const before = await probe(chart);
  await expect
    .poll(async () => (await probe(chart)).to, { timeout: 15_000 })
    .toBeGreaterThan(before.to);
  const after = await probe(chart);
  expect(Math.abs(after.to - after.from - (before.to - before.from))).toBeLessThanOrEqual(4 * HOUR);
  await expect(follow(page)).toHaveCount(0);
});

test("AC-6, AC-16: a view off the newest bar stays, and Follow latest brings it back", async ({
  page,
}) => {
  const chart = await open(page);
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(follow(page)).toBeVisible();
  await page.waitForTimeout(400);
  const kept = await probe(chart);
  await expect(chart).not.toHaveAttribute("data-bars", String(kept.bars), { timeout: 15_000 });
  const later = await probe(chart);
  expect(later.bars).toBeGreaterThan(kept.bars);
  expect(Math.abs(later.to - kept.to)).toBeLessThanOrEqual(HOUR);
  expect(Math.abs(later.from - kept.from)).toBeLessThanOrEqual(HOUR);
  await expect(follow(page)).toBeVisible();

  await follow(page).click();
  await expect(follow(page)).toHaveCount(0);
  await expect
    .poll(async () => (await probe(chart)).to, { timeout: 10_000 })
    .toBeGreaterThan(later.to + HOUR);
  const now = await probe(chart);
  expect(Math.abs(now.to - now.from - (later.to - later.from))).toBeLessThanOrEqual(4 * HOUR);
});

test("AC-11, AC-16: `⚠ Reconnecting` while the stream is aborted, the page keeps its chart", async ({
  page,
}) => {
  const chart = await open(page);
  const bars = (await probe(chart)).bars;
  await page.route("**/api/v1/runs/*/stream", (route) => route.abort());
  await page.reload();
  const status = page.getByTestId("run-status");
  await expect(status).toContainText("⚠ Reconnecting", { timeout: 15_000 });
  await expect(page.getByTestId("run-chart")).toHaveAttribute("data-bars", /\d/);
  expect((await probe(page.getByTestId("run-chart"))).bars).toBeGreaterThanOrEqual(bars);
  await page.unroute("**/api/v1/runs/*/stream");
  await expect(status).toContainText("● Live", { timeout: 15_000 });
});

const tabCount = async (page: Page, name: RegExp) =>
  Number(((await page.getByRole("tab", { name }).textContent()) ?? "").replace(/\D/g, ""));

test("AC-2, AC-3, AC-4, AC-16: a new Orders row appears on page 1 with no reload", async ({
  page,
}) => {
  await open(page);
  await page.getByRole("tab", { name: /Orders/ }).click();
  const rows = page.getByRole("tabpanel").locator("tbody tr, ul > li");
  // The run has no order at the start; one comes every 5th tick (10 s). Newest first puts it on top.
  await expect.poll(() => tabCount(page, /Orders/), { timeout: 25_000 }).toBeGreaterThan(0);
  await expect(rows.first()).toBeVisible();
  const first = await rows.first().textContent();
  const count = await tabCount(page, /Orders/);
  await expect.poll(() => tabCount(page, /Orders/), { timeout: 25_000 }).toBeGreaterThan(count);
  await expect(rows.first()).not.toHaveText(first ?? "", { timeout: 10_000 });
});

test("AC-2, AC-4, AC-16: a new Log row appears on page 1 with no reload", async ({ page }) => {
  await open(page);
  await page.getByRole("tab", { name: /Log/ }).click();
  const rows = page.getByRole("tabpanel").locator("tbody tr, ul > li");
  await expect(rows.first()).toBeVisible();
  const first = await rows.first().textContent();
  await expect(rows.first()).not.toHaveText(first ?? "", { timeout: 20_000 });
  await expect(rows.first()).toContainText(/Tick \d+|Live run|lost|back|resume/i);
});
