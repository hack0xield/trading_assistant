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
