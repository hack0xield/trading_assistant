import { expect, test } from "@playwright/test";

// The running live run of `tests/e2e_app.py` (`LIVE`), where the API allows writes. Each test runs
// on desktop (1440 px) and on a phone (390 px) (B3-live-launcher AC-25).
const LIVE = "01JFZ00000000000000000E2EA";

test("AC-25: a running live run shows Stop… and its dialog opens", async ({ page }) => {
  await page.goto(`/runs/${LIVE}`);
  await expect(page.getByTestId("run-status")).toContainText("● Live");
  const stop = page.getByRole("button", { name: "Stop…" });
  await expect(stop).toBeVisible();
  await stop.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Stop the live run?" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Stop and close all" })).toBeVisible();
  // The dialog fits the screen.
  const box = await dialog.boundingBox();
  const width = page.viewportSize()?.width ?? 0;
  expect(box?.x).toBeGreaterThanOrEqual(0);
  expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(width);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByTestId("run-status")).toContainText("● Live");
});

// live-start AC-17, AC-18: every element of the Stop… dialog lies inside the dialog's box, at the
// project's width and at 320 px; the buttons are one row on desktop, stacked on phones.
for (const width of [null, 320]) {
  test(`live-start AC-18: the Stop… dialog's elements lie inside its box${width ? ` at ${width} px` : ""}`, async ({
    page,
  }) => {
    if (width) await page.setViewportSize({ width, height: 700 });
    await page.goto(`/runs/${LIVE}`);
    await page.getByRole("button", { name: "Stop…" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByRole("heading", { name: "Stop the live run?" })).toBeVisible();
    // The dialog opens with a zoom-in: measure once it has ended, or boxes read mid-scale disagree.
    await dialog.evaluate((el) =>
      Promise.all(el.getAnimations({ subtree: true }).map((a) => a.finished)),
    );
    const outer = await dialog.boundingBox();
    if (!outer) throw new Error("no dialog box");
    const boxes = await dialog.locator("*").evaluateAll((els) =>
      els.map((el) => {
        const r = el.getBoundingClientRect();
        return { tag: el.tagName, x: r.x, y: r.y, right: r.right, bottom: r.bottom, w: r.width };
      }),
    );
    for (const b of boxes.filter((b) => b.w > 0)) {
      expect(b.x, b.tag).toBeGreaterThanOrEqual(outer.x - 0.5);
      expect(b.right, b.tag).toBeLessThanOrEqual(outer.x + outer.width + 0.5);
      expect(b.y, b.tag).toBeGreaterThanOrEqual(outer.y - 0.5);
      expect(b.bottom, b.tag).toBeLessThanOrEqual(outer.y + outer.height + 0.5);
    }
    const viewport = page.viewportSize()?.width ?? 0;
    expect(outer.x).toBeGreaterThanOrEqual(0);
    expect(outer.x + outer.width).toBeLessThanOrEqual(viewport);
    const names = ["Cancel", "Stop", "Stop and close all"];
    const buttons: { x: number; y: number; width: number; height: number }[] = [];
    for (const name of names) {
      const b = await dialog.getByRole("button", { name, exact: true }).boundingBox();
      if (!b) throw new Error(name);
      buttons.push(b);
      // One line of text each.
      expect(b.height, name).toBeLessThan(48);
    }
    const row = buttons.every((b) => Math.abs(b.y - (buttons[0]?.y ?? 0)) < 2);
    if (viewport >= 768) expect(row).toBe(true);
    else expect(row).toBe(false);
  });
}
