import { expect, type Locator, type Page, test } from "@playwright/test";

// `tests/e2e_app.py`: PANELS has 60 trades (2 pages), 7 orders, 8 signals and a 7-row log.
const PANELS = "01JFZ00000000000000000E2E5";

test("the top bar turns pages with the footer's range (AC-1, AC-2)", async ({ page }) => {
  await page.goto(`/runs/${PANELS}`);
  const top = page.getByTestId("pager-top");
  const bottom = page.getByTestId("pager-bottom");
  await expect(top.getByText("1–50 of 60")).toBeVisible();
  await expect(bottom.getByText("1–50 of 60")).toBeVisible();
  await top.getByRole("button", { name: "Next page" }).click();
  await expect(top.getByText("51–60 of 60")).toBeVisible();
  await expect(bottom.getByText("51–60 of 60")).toBeVisible();
  await top.getByRole("button", { name: "Previous page" }).click();
  await expect(bottom.getByText("1–50 of 60")).toBeVisible();
});

test("the flip shows trade 60 first and the first page of the new order (AC-8–AC-10, AC-13)", async ({
  page,
  isMobile,
}) => {
  await page.goto(`/runs/${PANELS}`);
  const top = page.getByTestId("pager-top");
  await top.getByRole("button", { name: "Next page" }).click();
  await expect(top.getByText("51–60 of 60")).toBeVisible();
  const flip = isMobile
    ? top.getByRole("button", { name: "↑ Oldest first" })
    : page.getByRole("button", { name: "# ↑" });
  await flip.click();
  await expect(
    isMobile
      ? top.getByRole("button", { name: "↓ Newest first" })
      : page.getByRole("button", { name: "# ↓" }),
  ).toBeVisible();
  await expect(top.getByText("1–50 of 60")).toBeVisible();
  if (isMobile) {
    await expect(page.getByRole("button").filter({ hasText: /^#60 / })).toBeVisible();
  } else {
    await expect(page.getByRole("columnheader", { name: "# ↓" })).toHaveAttribute(
      "aria-sort",
      "descending",
    );
    await expect(
      page.getByRole("table").locator("tbody tr").first().getByRole("cell").first(),
    ).toHaveText("60");
  }
  await top.getByRole("button", { name: "Next page" }).click();
  await expect(top.getByText("51–60 of 60")).toBeVisible();
});

test("buttons are 44 px tall and nothing scrolls sideways at 360 px (6.11)", async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, "phone layout");
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto(`/runs/${PANELS}`);
  const top = page.getByTestId("pager-top");
  await expect(top.getByText("1–50 of 60")).toBeVisible();
  const buttons = top.getByRole("button");
  expect(await buttons.count()).toBe(3);
  for (const b of await buttons.all()) {
    expect((await b.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(360);
});

type Trade = { number: number; entry_time: string; exit_time: string };

/** The run's trades, from the API the chart reads. */
async function panelsTrades(page: Page): Promise<Trade[]> {
  const res = await page.request.get(`/api/v1/runs/${PANELS}/trades`);
  return ((await res.json()) as { trades: Trade[] }).trades;
}

const seconds = (iso: string) => Date.parse(iso) / 1000;

/** The crosshair's bar time with the mouse at `x`; blank space left of the bars reads as −∞ and
 * right of them as +∞. */
async function timeAt(page: Page, chart: Locator, x: number, y: number) {
  await page.mouse.move(x, y);
  const got = await chart.getAttribute("data-crosshair");
  if (got) return Number(got);
  const box = await chart.boundingBox();
  return box && x < box.x + box.width / 2 ? -Infinity : Infinity;
}

/** An x on the chart, at height `y`, whose crosshair bar is one of `times`: a binary search for
 * the first, then a sweep of the pixels around it. */
async function xOfBar(page: Page, chart: Locator, times: number[], y: number) {
  const box = await chart.boundingBox();
  if (!box) throw new Error("no chart box");
  const want = new Set(times);
  let lo = box.x + 1;
  let hi = box.x + box.width - 1;
  const first = Math.min(...times);
  while (hi - lo > 1) {
    const mid = Math.floor((lo + hi) / 2);
    if ((await timeAt(page, chart, mid, y)) < first) lo = mid;
    else hi = mid;
  }
  for (let x = Math.max(box.x + 1, hi - 3); x < box.x + box.width - 1; x += 1) {
    if (want.has(await timeAt(page, chart, x, y))) return x;
  }
  throw new Error(`no x for ${times.join(", ")}`);
}

async function openPanels(page: Page) {
  await page.goto(`/runs/${PANELS}`);
  const chart = page.getByTestId("run-chart");
  await expect(chart).toHaveAttribute("data-bars", /^[1-9]/);
  await expect(page.getByTestId("pager-top").getByText("1–50 of 60")).toBeVisible();
  return chart;
}

test("a marker click scrolls its row just into view; with the row in view nothing scrolls (B6-table-navigation AC-14, AC-18, AC-19)", async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, "desktop layout");
  const chart = await openPanels(page);
  const trades = await panelsTrades(page);
  const row = (n: number) =>
    page
      .getByRole("table")
      .locator("tbody tr")
      .filter({
        has: page.getByRole("cell", { name: String(n), exact: true }),
      });
  const click = async (n: number) => {
    const t = trades.find((x) => x.number === n) as Trade;
    const box = await chart.boundingBox();
    if (!box) throw new Error("no chart box");
    // The visible top of the chart, so a click lands on it after the page has scrolled.
    const y = Math.max(box.y, 0) + 40;
    const x = await xOfBar(page, chart, [seconds(t.entry_time)], y);
    await page.mouse.click(x, y);
  };
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  await click(55);
  await expect(row(55)).toHaveAttribute("aria-current", "true");
  await expect(page.getByTestId("pager-top").getByText("51–60 of 60")).toBeVisible();
  // `block: "nearest"`: the row's bottom edge is at the viewport's bottom edge, no further.
  const after = await page.evaluate(() => window.scrollY);
  expect(after).toBeGreaterThan(0);
  const box = await row(55).boundingBox();
  const height = page.viewportSize()?.height ?? 0;
  expect(box?.y ?? -1).toBeGreaterThanOrEqual(0);
  expect(Math.abs((box?.y ?? 0) + (box?.height ?? 0) - height)).toBeLessThanOrEqual(1);
  // Trade 54's row sits wholly in view above it: a click on its bar scrolls nothing.
  const above = await row(54).boundingBox();
  expect(above?.y ?? -1).toBeGreaterThanOrEqual(0);
  // The library takes a second press within 500 ms of the first as a double click, not a click.
  await page.waitForTimeout(600);
  await click(54);
  await expect(row(54)).toHaveAttribute("aria-current", "true");
  expect(await page.evaluate(() => window.scrollY)).toBe(after);
});

test("a tap on a marker bar selects its trade without scrolling (B6-table-navigation AC-17, AC-20, 6.11)", async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, "phone layout");
  const chart = await openPanels(page);
  const trades = await panelsTrades(page);
  await chart.scrollIntoViewIfNeeded();
  const top = await page.evaluate(() => window.scrollY);
  const shown = await chart.boundingBox();
  if (!shown) throw new Error("no chart box");
  const y = shown.y + 60;
  // Bars are under a pixel wide here, so take the first entry bar of trades 51–60 the sweep finds.
  const late = trades.filter((t) => t.number > 50);
  const x = await xOfBar(
    page,
    chart,
    late.map((t) => seconds(t.entry_time)),
    y,
  );
  const time = Number(await chart.getAttribute("data-crosshair"));
  const n = (late.find((t) => seconds(t.entry_time) === time) as Trade).number;
  await page.touchscreen.tap(x, y);
  await expect(page.getByTestId("chart-trade")).toHaveText(`#${n} of 60`);
  await expect(
    page.getByRole("button", { pressed: true }).filter({ hasText: `#${n} ` }),
  ).toHaveCount(1);
  await expect(page.getByTestId("pager-top").getByText("51–60 of 60")).toBeAttached();
  expect(await page.evaluate(() => window.scrollY)).toBe(top);
});
