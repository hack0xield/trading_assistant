import { expect, type Locator, type Page, test } from "@playwright/test";

// `tests/e2e_app.py` ONE_PAINT: 12 weeks of M1 bars, timeframes M1 and H4, 3 trades. Its whole
// run answers M30, trade 1's jump M5 and trade 2's jump M1 (B6-one-paint spec 1.1).
const ONE_PAINT = "01JFZ00000000000000000E2E9";

/** What the chart shows, as `RunChart` publishes it on its container. */
type State = { timeframe: string; bars: string; from: string; to: string };

const same = (a: State, b: State) =>
  a.timeframe === b.timeframe && a.bars === b.bars && a.from === b.from && a.to === b.to;
const text = (s: State) => `${s.timeframe} ${s.bars} bars ${s.from}–${s.to}`;

/** Counts the chart loads in flight and asked. */
function watchLoads(page: Page) {
  const loads = { asked: 0, open: 0 };
  const isChart = (url: string) => new URL(url).pathname.endsWith("/chart");
  page.on("request", (r) => {
    if (!isChart(r.url())) return;
    loads.asked += 1;
    loads.open += 1;
  });
  const done = (r: { url(): string }) => {
    if (isChart(r.url())) loads.open -= 1;
  };
  page.on("requestfinished", done);
  page.on("requestfailed", done);
  return loads;
}

async function state(chart: Locator): Promise<State> {
  return chart.evaluate((el: HTMLElement) => ({
    timeframe: el.dataset.timeframe ?? "",
    bars: el.dataset.bars ?? "",
    from: el.dataset.from ?? "",
    to: el.dataset.to ?? "",
  }));
}

/** Waits until no chart load is in flight and what the chart shows has not changed for 500 ms,
 * longer than the 200 ms debounce (spec 7.2). */
async function settle(page: Page, chart: Locator, loads: { open: number }): Promise<State> {
  let last = await state(chart);
  for (let i = 0; i < 40; i++) {
    await page.waitForTimeout(500);
    const now = await state(chart);
    if (loads.open === 0 && same(now, last)) return now;
    last = now;
  }
  throw new Error("the chart did not settle");
}

/** Runs `action` while a `requestAnimationFrame` loop records what the chart shows in every
 * frame, until it settles; returns the states before and after and every frame's (AC-15). */
async function framed(
  page: Page,
  chart: Locator,
  loads: { asked: number; open: number },
  action: () => Promise<void>,
) {
  const before = await settle(page, chart, loads);
  const asked = loads.asked;
  await chart.evaluate((el: HTMLElement) => {
    const w = window as unknown as { onePaint: { frames: unknown[]; stop: boolean } };
    w.onePaint = { frames: [], stop: false };
    const tick = () => {
      if (w.onePaint.stop) return;
      const d = el.dataset;
      w.onePaint.frames.push({
        timeframe: d.timeframe ?? "",
        bars: d.bars ?? "",
        from: d.from ?? "",
        to: d.to ?? "",
      });
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await action();
  const after = await settle(page, chart, loads);
  const frames = (await page.evaluate(() => {
    const w = window as unknown as { onePaint: { frames: unknown[]; stop: boolean } };
    w.onePaint.stop = true;
    return w.onePaint.frames;
  })) as State[];
  return { before, after, frames, loads: loads.asked - asked };
}

/** Every frame shows the state before the action or the state after it, and once it shows the
 * one after, it stays: never the new bars under another time range (AC-15). */
function expectOneChange(r: { before: State; after: State; frames: State[] }) {
  const odd = r.frames.filter((f) => !same(f, r.before) && !same(f, r.after));
  expect(odd.map(text), `before ${text(r.before)}, after ${text(r.after)}`).toEqual([]);
  const first = r.frames.findIndex((f) => same(f, r.after));
  expect(first).toBeGreaterThanOrEqual(0);
  expect(r.frames.slice(first).every((f) => same(f, r.after))).toBe(true);
}

async function openRun(page: Page) {
  const loads = watchLoads(page);
  await page.goto(`/runs/${ONE_PAINT}`);
  const chart = page.getByTestId("run-chart");
  await expect(chart).toHaveAttribute("data-bars", /^[1-9]/);
  await expect(chart).toHaveAttribute("data-timeframe", "M30");
  return { chart, loads };
}

/** Trade `n`'s row: a table row on a wide screen, a list button on a phone. */
const tradeRow = (page: Page, isMobile: boolean, n: number) =>
  isMobile
    ? page.getByRole("button").filter({ hasText: new RegExp(`^#${n} `) })
    : page
        .getByRole("table")
        .locator("tbody tr")
        .filter({ has: page.getByRole("cell", { name: String(n), exact: true }) });

test("a trade jump draws once, from Whole run and from trade 1's view, and lands on one timeframe and view (AC-5, AC-15, AC-20)", async ({
  page,
  isMobile,
}) => {
  const fromWhole = await openRun(page);
  const viaWhole = await framed(page, fromWhole.chart, fromWhole.loads, () =>
    tradeRow(page, isMobile, 2).click(),
  );
  expect(viaWhole.before.timeframe).toBe("M30");
  expect(viaWhole.after.timeframe).toBe("M1");
  expect(viaWhole.loads).toBe(1);
  expectOneChange(viaWhole);

  const fromTrade1 = await openRun(page);
  const trade1 = await framed(page, fromTrade1.chart, fromTrade1.loads, () =>
    tradeRow(page, isMobile, 1).click(),
  );
  expect(trade1.after.timeframe).toBe("M5");
  expect(trade1.loads).toBe(1);
  expectOneChange(trade1);
  const viaTrade1 = await framed(page, fromTrade1.chart, fromTrade1.loads, () =>
    tradeRow(page, isMobile, 2).click(),
  );
  expect(viaTrade1.loads).toBe(1);
  expectOneChange(viaTrade1);

  // The same timeframe and the same view within one M1 bar, whatever view the jump started from.
  expect(viaTrade1.after.timeframe).toBe(viaWhole.after.timeframe);
  expect(Math.abs(Number(viaTrade1.after.from) - Number(viaWhole.after.from))).toBeLessThanOrEqual(
    60,
  );
  expect(Math.abs(Number(viaTrade1.after.to) - Number(viaWhole.after.to))).toBeLessThanOrEqual(60);
});

test("Whole run from a close view draws once, on the bars the run opened with, with no load (AC-7, AC-15)", async ({
  page,
  isMobile,
}) => {
  const { chart, loads } = await openRun(page);
  const opened = await settle(page, chart, loads);
  const trade1 = await framed(page, chart, loads, () => tradeRow(page, isMobile, 1).click());
  expect(trade1.after.timeframe).toBe("M5");
  const whole = await framed(page, chart, loads, () =>
    page.getByRole("button", { name: "Whole run" }).click(),
  );
  expect(whole.loads).toBe(0);
  expect(whole.after).toEqual(opened);
  expectOneChange(whole);
});

// `tests/e2e_app.py` PANELS: 60 trades, 7 orders, 8 signals (B2-run-panels).
const PANELS = "01JFZ00000000000000000E2E5";

/** What a flip leaves on the page in one frame (AC-17, AC-19). */
type Still = { scrollY: number; height: number; placeholder: boolean };

const isOrdersPage = (url: string, sort: string) => {
  const u = new URL(url);
  return u.pathname.endsWith("/orders") && u.searchParams.get("sort") === sort;
};

/** Opens PANELS' Orders tab and scrolls the page down to it, once the preload of the newest-first
 * page has been asked, or `answered` too (AC-16). */
async function openOrders(page: Page, answered: boolean) {
  const preload = answered
    ? page.waitForResponse((r) => isOrdersPage(r.url(), "desc"))
    : page.waitForRequest((r) => isOrdersPage(r.url(), "desc"));
  await page.goto(`/runs/${PANELS}`);
  await page.getByRole("tab", { name: /Orders/ }).click();
  const panel = page.getByRole("tabpanel");
  await expect(panel.getByTestId("pager-top")).toContainText("1–7 of 7");
  await preload;
  await panel.evaluate((el) => {
    // a third down the screen, clear of the sticky header, so the click needs no scrolling
    window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - window.innerHeight / 3);
  });
  await page.waitForTimeout(300);
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  return panel;
}

/** Flips Orders while a `requestAnimationFrame` loop records the scroll position, the table's
 * height and whether a placeholder row shows in every frame, until the newest-first rows show and
 * stay for 300 ms (spec 7.2). */
async function flipFramed(page: Page, panel: Locator, isMobile: boolean, release?: () => void) {
  const before = await panel.evaluate((el) => el.getBoundingClientRect().height);
  await panel.evaluate((el: HTMLElement) => {
    const w = window as unknown as { flip: { frames: Still[]; stop: boolean } };
    w.flip = { frames: [], stop: false };
    const tick = () => {
      if (w.flip.stop) return;
      w.flip.frames.push({
        scrollY: window.scrollY,
        height: el.getBoundingClientRect().height,
        placeholder: el.querySelector("[data-testid=row-placeholder]") !== null,
      });
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  const name = isMobile ? "↑ Oldest first" : "Order ID ↑";
  // A press at the button's place: a locator click scrolls it into view first on a phone.
  const box = await panel.getByRole("button", { name }).boundingBox();
  if (!box) throw new Error(`no ${name} button`);
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  await (isMobile ? page.touchscreen.tap(x, y) : page.mouse.click(x, y));
  release?.();
  await expect(
    panel.getByRole("button", { name: isMobile ? "↓ Newest first" : "Order ID ↓" }),
  ).toBeVisible();
  await expect(panel.getByTestId("row-placeholder")).toHaveCount(0);
  await page.waitForTimeout(300);
  const frames = (await page.evaluate(() => {
    const w = window as unknown as { flip: { frames: Still[]; stop: boolean } };
    w.flip.stop = true;
    return w.flip.frames;
  })) as Still[];
  const after = await panel.evaluate((el) => el.getBoundingClientRect().height);
  return { before, after, frames };
}

test("a flip onto the preloaded page shows its rows with no placeholder in any frame (AC-16, AC-17)", async ({
  page,
  isMobile,
}) => {
  const panel = await openOrders(page, true);
  const asked: string[] = [];
  page.on("request", (r) => {
    if (isOrdersPage(r.url(), "desc")) asked.push(r.url());
  });
  const r = await flipFramed(page, panel, isMobile);
  expect(r.frames.length).toBeGreaterThan(5);
  expect(r.frames.filter((f) => f.placeholder)).toEqual([]);
  expect(asked).toEqual([]);
  expect(new Set(r.frames.map((f) => f.scrollY)).size).toBe(1);
});

test("a flip whose page is still loading keeps the scroll position and the table's height in every frame (AC-18, AC-19)", async ({
  page,
  isMobile,
}) => {
  let release: () => void = () => undefined;
  const answered = new Promise<void>((resolve) => {
    release = resolve;
  });
  // Holds every newest-first answer, the preload's included, until the flip has happened.
  await page.route(
    (url) => isOrdersPage(url.toString(), "desc"),
    async (route) => {
      await answered;
      await route.continue();
    },
  );
  const panel = await openOrders(page, false);
  const scrollY = await page.evaluate(() => window.scrollY);
  const r = await flipFramed(page, panel, isMobile, () => {
    setTimeout(release, 300);
  });
  expect(r.frames.some((f) => f.placeholder)).toBe(true);
  const floor = Math.min(r.before, r.after) - 0.5;
  const odd = r.frames.filter((f) => f.scrollY !== scrollY || f.height < floor);
  expect(odd, `scrollY ${scrollY}, heights ${r.before} → ${r.after}`).toEqual([]);
});
