import { expect, type Locator, type Page, test } from "@playwright/test";

// The long M1 run of `tests/e2e_app.py` (86,400 bars, ZigZag, E50, Margin zone, Daily close) and the
// rich H1 run. The tests read the `data-*` probes of `RunChart` (what the library shows), never
// React state. A repro test carries `test.fail()` until the step that fixes its bug removes it
// (B2-run-viewer plan 1.8).
const LONG = "01JFZ00000000000000000E2E4";
const RICH = "01JFZ00000000000000000E2E3";
const BAR: Record<string, number> = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600 };

type Probe = {
  tf: string;
  from: number;
  to: number;
  crosshair: number | null;
  priceFrom: number;
  priceTo: number;
  autoscale: boolean;
  linePoints: number;
  zones: number;
  dots: number;
  drawn: Record<string, number>;
  /** The visible candles' lowest low and highest high. */
  lowHigh: [number, number] | null;
};

async function probe(chart: Locator): Promise<Probe> {
  return chart.evaluate((el) => {
    const d = (el as HTMLElement).dataset;
    return {
      tf: d.timeframe ?? "",
      from: Number(d.from),
      to: Number(d.to),
      crosshair: d.crosshair ? Number(d.crosshair) : null,
      priceFrom: Number(d.priceFrom),
      priceTo: Number(d.priceTo),
      autoscale: d.autoscale === "true",
      linePoints: Number(d.linePoints),
      zones: Number(d.paintedZones),
      dots: Number(d.paintedDots),
      drawn: JSON.parse(d.elementDrawn ?? "{}") as Record<string, number>,
      lowHigh: d.lowHigh ? (d.lowHigh.split(",").map(Number) as [number, number]) : null,
    };
  });
}

/** Opens a run and waits for the first chart and its placement. */
async function open(page: Page, id: string) {
  await page.goto(`/runs/${id}`);
  const chart = page.getByTestId("run-chart");
  await expect(chart).not.toHaveAttribute("data-bars", "0");
  await expect(chart).toHaveAttribute("data-from", /\d/);
  await page.waitForTimeout(800);
  const box = await chart.boundingBox();
  if (!box) throw new Error("no chart box");
  return { chart, box };
}

/** Runs `act` and waits for the chart answer it may cause, then for the draw and the placement. */
async function afterLoad(page: Page, act: () => Promise<void>): Promise<boolean> {
  const loaded = page
    .waitForResponse((r) => r.url().includes("/chart"), { timeout: 3000 })
    .then(() => true)
    .catch(() => false);
  await act();
  const did = await loaded;
  await page.waitForTimeout(300);
  return did;
}

/** Answers every chart request 1.25 s late, so a reload lands after the first second of the
 * user's input (the window of R0.1) and the tests of elements and the legend stay apart from it. */
async function slowCharts(page: Page): Promise<void> {
  await page.route(/\/chart\?/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1250));
    await route.continue();
  });
}

/** Wheel bursts at `(x, y)`, each a doubling and its load, until the view is at most `span` s. */
async function zoomTo(page: Page, chart: Locator, x: number, y: number, span: number) {
  await page.mouse.move(x, y);
  for (let i = 0; i < 30; i++) {
    const p = await probe(chart);
    if (p.to - p.from <= span) return;
    await afterLoad(page, async () => {
      for (let k = 0; k < 10; k++) await page.mouse.wheel(0, -300);
    });
  }
}

/** The crosshair time at `(x, y)`: a move away and back makes the library report it again. */
async function crosshairAt(
  page: Page,
  chart: Locator,
  x: number,
  y: number,
): Promise<number | null> {
  await page.mouse.move(x + 3, y + 2);
  await page.mouse.move(x, y);
  await page.waitForTimeout(100);
  return (await probe(chart)).crosshair;
}

/** Wheel zoom at a fixed point until the chart timeframe has changed twice; what the view was
 * right after each wheel and what it was after the load that followed. */
async function zoomUntilTwoChanges(page: Page, chart: Locator, x: number, y: number) {
  const steps: { before: Probe; after: Probe; loaded: boolean }[] = [];
  await page.mouse.move(x, y);
  let changes = 0;
  let tf = (await probe(chart)).tf;
  for (let i = 0; i < 40 && changes < 2; i++) {
    let before = await probe(chart);
    const loaded = await afterLoad(page, async () => {
      await page.mouse.wheel(0, -300);
      await page.waitForTimeout(40);
      before = await probe(chart);
    });
    const after = await probe(chart);
    steps.push({ before, after, loaded });
    if (after.tf !== tf) {
      changes += 1;
      tf = after.tf;
    }
  }
  return { steps, changes };
}

test.describe("desktop", () => {
  test.skip(({ isMobile }) => isMobile, "the zoom tests run on the desktop project");

  test("a wheel zoom keeps the visible time range through each load and timeframe change (AC-92)", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const { chart, box } = await open(page, LONG);
    const { steps, changes } = await zoomUntilTwoChanges(
      page,
      chart,
      box.x + box.width * 0.6,
      box.y + 150,
    );
    expect(changes).toBe(2);
    const jumps = steps
      .filter((s) => s.loaded)
      .map((s) => {
        const tolerance = (BAR[s.before.tf] ?? 60) + (BAR[s.after.tf] ?? 60);
        return {
          tf: `${s.before.tf}>${s.after.tf}`,
          from: s.after.from - s.before.from,
          to: s.after.to - s.before.to,
          tolerance,
        };
      })
      .filter((j) => Math.abs(j.from) > j.tolerance || Math.abs(j.to) > j.tolerance);
    expect(jumps).toEqual([]);
  });

  test("the run opens on its whole period, from its first bar to its last (AC-92)", async ({
    page,
  }) => {
    const { chart } = await open(page, LONG);
    const p = await probe(chart);
    const bar = BAR[p.tf] ?? 3600;
    // LONG's bars: 2025-01-06 00:00 to 2025-03-28 23:59 UTC.
    expect(Math.abs(p.from - Date.parse("2025-01-06T00:00:00Z") / 1000)).toBeLessThanOrEqual(bar);
    expect(Math.abs(p.to - Date.parse("2025-03-28T23:59:00Z") / 1000)).toBeLessThanOrEqual(bar);
  });

  test("a wheel zoom-out from a close view ends on the whole period at its timeframe (AC-67)", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    await slowCharts(page);
    const { chart, box } = await open(page, LONG);
    const [x, y] = [box.x + box.width * 0.6, box.y + 150];
    const fresh = await probe(chart);
    await zoomTo(page, chart, x, y, 2.5 * 3600);
    expect((await probe(chart)).tf).toBe("M1");
    const seen = new Set<string>();
    for (let i = 0; i < 30; i++) {
      const p = await probe(chart);
      seen.add(p.tf);
      if (p.tf === fresh.tf && p.from === fresh.from && p.to === fresh.to) break;
      await afterLoad(page, async () => {
        for (let k = 0; k < 10; k++) await page.mouse.wheel(0, 300);
      });
    }
    const end = await probe(chart);
    expect([...seen]).toContain("M5");
    expect(end.tf).toBe(fresh.tf);
    expect([end.from, end.to]).toEqual([fresh.from, fresh.to]);
  });

  test("a wheel zoom keeps the time under the pointer (AC-93)", async ({ page }) => {
    test.setTimeout(90_000);
    const { chart, box } = await open(page, LONG);
    const [x, y] = [box.x + box.width * 0.6, box.y + 150];
    const start = await crosshairAt(page, chart, x, y);
    const startTf = (await probe(chart)).tf;
    expect(start).not.toBeNull();
    const moved: { tf: string; by: number }[] = [];
    let changes = 0;
    let tf = startTf;
    for (let i = 0; i < 40 && changes < 2; i++) {
      await afterLoad(page, async () => {
        await page.mouse.wheel(0, -300);
      });
      const at = await crosshairAt(page, chart, x, y);
      const now = (await probe(chart)).tf;
      if (now !== tf) {
        changes += 1;
        tf = now;
      }
      const tolerance = (BAR[startTf] ?? 60) + (BAR[now] ?? 60);
      const by = at === null ? Number.POSITIVE_INFINITY : at - (start as number);
      if (Math.abs(by) > tolerance) moved.push({ tf: now, by });
    }
    expect(changes).toBe(2);
    expect(moved).toEqual([]);
  });

  test("every element in force is drawn at a close zoom (AC-96)", async ({ page }) => {
    test.setTimeout(90_000);
    await slowCharts(page);
    const { chart, box } = await open(page, LONG);
    const [x, y] = [box.x + box.width * 0.6, box.y + 150];
    await zoomTo(page, chart, x, y, 2.5 * 3600);
    const close = await probe(chart);
    expect.soft(close.tf).toBe("M1");
    expect.soft(close.to - close.from).toBeLessThanOrEqual(2.5 * 3600);
    for (const id of ["element:ZigZag", "element:E50", "element:Margin zone"]) {
      expect.soft(close.drawn[id], `${id} drawn at ${close.to - close.from} s`).toBeGreaterThan(0);
    }
  });

  test("zooming in and back out to the start view restores the drawn counts (AC-94)", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    await slowCharts(page);
    const { chart, box } = await open(page, LONG);
    const [x, y] = [box.x + box.width * 0.6, box.y + 150];
    await page.mouse.move(x, y);
    const fresh = await probe(chart);
    expect(fresh.drawn["element:ZigZag"]).toBeGreaterThan(0);
    await zoomTo(page, chart, x, y, 2.5 * 3600);
    await afterLoad(page, () => page.getByRole("button", { name: "Whole run" }).click());
    await expect.poll(async () => (await probe(chart)).tf).toBe(fresh.tf);
    const back = await probe(chart);
    expect.soft(back.drawn).toEqual(fresh.drawn);
    expect.soft(back.zones).toBe(fresh.zones);
    expect.soft(back.linePoints).toBe(fresh.linePoints);
    expect.soft(back.dots).toBe(fresh.dots);
  });

  test("a legend row keeps the time and price ranges (AC-80)", async ({ page }) => {
    test.setTimeout(90_000);
    const changed: string[] = [];
    await slowCharts(page);
    for (const [id, hours] of [
      [LONG, 30],
      [RICH, 40],
    ] as const) {
      const { chart, box } = await open(page, id);
      await zoomTo(page, chart, box.x + box.width * 0.6, box.y + 150, hours * 3600);
      const read = async () => {
        await page.mouse.move(box.x + 300, box.y + 100);
        await page.mouse.move(box.x + 302, box.y + 101);
        await page.waitForTimeout(250);
        return probe(chart);
      };
      const base = await read();
      const legend = page.getByRole("region", { name: "Legend" });
      for (const row of await legend.getByRole("checkbox").all()) {
        const name = await row.evaluate((e) => e.closest("label")?.textContent ?? "");
        for (const state of ["off", "on"]) {
          await row.click();
          const p = await read();
          const bar = BAR[base.tf] ?? 60;
          const time = Math.abs(p.from - base.from) > bar || Math.abs(p.to - base.to) > bar;
          const price =
            Math.abs(p.priceFrom - base.priceFrom) > 1e-9 ||
            Math.abs(p.priceTo - base.priceTo) > 1e-9;
          if (time || price) {
            changed.push(
              `${id.slice(-2)} ${name} ${state}: time ${time ? "moved" : "kept"}, price ${price ? `${p.priceFrom}..${p.priceTo} not ${base.priceFrom}..${base.priceTo}` : "kept"}`,
            );
          }
        }
      }
    }
    expect(changed).toEqual([]);
  });
});

/** The candle pane's price axis: its centre x and the pane's top and bottom, in page pixels. */
async function priceAxis(chart: Locator) {
  return chart.evaluate((el) => {
    const r = el.querySelector("tr")?.lastElementChild?.getBoundingClientRect();
    if (!r) throw new Error("no price axis");
    return { x: r.x + r.width / 2, top: r.y, bottom: r.y + r.height };
  });
}

/** A press at `(x, y1)`, a move to `(x, y2)` in steps and a release. */
async function dragY(page: Page, x: number, y1: number, y2: number) {
  await page.mouse.move(x, y1);
  await page.mouse.down();
  await page.mouse.move(x, y2, { steps: 12 });
  await page.mouse.up();
  await page.waitForTimeout(100);
}

/** What the candle pane shows, scale margins included (0.2 above, 0.1 below). */
function pane(p: Probe): [number, number] {
  const full = (p.priceTo - p.priceFrom) / 0.7;
  return [p.priceFrom - 0.1 * full, p.priceTo + 0.2 * full];
}

const scaleText = (page: Page) => page.getByTestId("chart-scale");

test("the run opens on Zoom 1.0× with the price scale in auto-scale (AC-89)", async ({ page }) => {
  const { chart } = await open(page, LONG);
  await expect(scaleText(page)).toHaveText("Zoom 1.0× · Price auto");
  await expect(chart).toHaveAttribute("data-autoscale", "true");
  await expect(page.getByRole("button", { name: "Auto price scale" })).toBeDisabled();
});

test.describe("desktop price scale", () => {
  test.skip(({ isMobile }) => isMobile, "mouse drags run on the desktop project");

  test("a price-axis drag holds the factor between 0.25 and 10 (AC-87)", async ({ page }) => {
    const { chart } = await open(page, LONG);
    const axis = await priceAxis(chart);
    const auto = await probe(chart);
    const factor = async () => {
      const p = await probe(chart);
      return (auto.priceTo - auto.priceFrom) / (p.priceTo - p.priceFrom);
    };
    // Down the whole axis twice: each drag alone shrinks the factor about 5 times.
    for (let i = 0; i < 2; i++) await dragY(page, axis.x, axis.top + 10, axis.bottom - 5);
    expect(await factor()).toBeCloseTo(0.25, 6);
    await expect(scaleText(page)).toHaveText(/Price 0\.[23]×$/);
    await expect(page.getByRole("button", { name: "Auto price scale" })).toBeEnabled();
    await expect(chart).toHaveAttribute("data-autoscale", "false");
    // Up the whole axis three times: the library alone would pass 10 on the second drag.
    for (let i = 0; i < 2; i++) await dragY(page, axis.x, axis.bottom - 10, axis.top + 5);
    // A third drag, read after each painted step: the factor never passes the limit (no jitter).
    const seen: number[] = [];
    await page.mouse.move(axis.x, axis.bottom - 10);
    await page.mouse.down();
    for (let i = 1; i <= 8; i++) {
      await page.mouse.move(axis.x, axis.bottom - 10 - ((axis.bottom - axis.top - 15) * i) / 8);
      await page.waitForTimeout(50);
      seen.push(await factor());
    }
    await page.mouse.up();
    expect(Math.max(...seen)).toBeLessThanOrEqual(10 + 1e-6);
    expect(await factor()).toBeCloseTo(10, 6);
    await expect(scaleText(page)).toHaveText(/Price 10×$/);
  });

  test("a vertical drag of the chart keeps part of the candles in the pane (AC-88)", async ({
    page,
  }) => {
    const { chart, box } = await open(page, LONG);
    const axis = await priceAxis(chart);
    // A short drag up the axis makes the scale manual.
    await dragY(page, axis.x, axis.bottom - 60, axis.bottom - 120);
    await expect(chart).toHaveAttribute("data-autoscale", "false");
    const x = box.x + box.width * 0.4;
    for (const [from, to] of [
      [axis.top + 10, axis.bottom - 10],
      [axis.bottom - 10, axis.top + 10],
    ]) {
      for (let i = 0; i < 4; i++) await dragY(page, x, from as number, to as number);
      const p = await probe(chart);
      const [bottom, top] = pane(p);
      expect(p.lowHigh).not.toBeNull();
      const [low, high] = p.lowHigh as [number, number];
      expect(bottom, `pane ${bottom}..${top}, candles ${low}..${high}`).toBeLessThan(high);
      expect(top, `pane ${bottom}..${top}, candles ${low}..${high}`).toBeGreaterThan(low);
      // The drag went as far as it could: the pane is at the candles' edge, not where it began.
      expect(bottom > low || top < high).toBe(true);
    }
  });

  test("a double click on the price axis turns auto-scale back on (AC-85)", async ({ page }) => {
    const { chart } = await open(page, LONG);
    const axis = await priceAxis(chart);
    await dragY(page, axis.x, axis.bottom - 60, axis.bottom - 160);
    await expect(chart).toHaveAttribute("data-autoscale", "false");
    await expect(scaleText(page)).toHaveText(/Price \d/);
    await page.mouse.dblclick(axis.x, (axis.top + axis.bottom) / 2);
    await expect(chart).toHaveAttribute("data-autoscale", "true");
    await expect(scaleText(page)).toHaveText(/Price auto$/);
  });

  test("Auto, Whole run and − + on a manual price scale (AC-85, AC-86)", async ({ page }) => {
    const { chart } = await open(page, LONG);
    const axis = await priceAxis(chart);
    await dragY(page, axis.x, axis.bottom - 60, axis.bottom - 160);
    await page.getByRole("button", { name: "Zoom in" }).click();
    await page.waitForTimeout(300);
    await expect(chart).toHaveAttribute("data-autoscale", "false");
    await page.getByRole("button", { name: "Whole run" }).click();
    await expect(chart).toHaveAttribute("data-autoscale", "true");
    await dragY(page, axis.x, axis.bottom - 60, axis.bottom - 160);
    await expect(chart).toHaveAttribute("data-autoscale", "false");
    await page.getByRole("button", { name: "Auto price scale" }).click();
    await expect(chart).toHaveAttribute("data-autoscale", "true");
    await expect(scaleText(page)).toHaveText("Zoom 1.0× · Price auto");
  });
});
