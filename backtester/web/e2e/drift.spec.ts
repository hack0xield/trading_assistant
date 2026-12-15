import { expect, test } from "@playwright/test";

// `tests/e2e_app.py`: the running live run LIVE has one closed trade and a stored replay REPLAY
// of its first 48 bars, which filled it 1.5 points better and made a second trade the run missed.
// The page is never reloaded: the live run grows while the test runs.
const LIVE = "01JFZ00000000000000000E2EA";

test("AC-33: the Drift tab shows the summary, and rows that fit the screen", async ({
  page,
  isMobile,
}) => {
  await page.goto(`/runs/${LIVE}`);
  await page.getByRole("tab", { name: /^Drift/ }).click();
  const summary = page.getByLabel("Run against its replay");
  await expect(summary).toBeVisible();
  await expect(summary.getByText("Paired", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /^Replay/ })).toBeVisible();
  const fits = () =>
    page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  if (isMobile) {
    // Two-line rows in place of the table (AC-33).
    await expect(page.getByRole("table", { name: "Trades of the run and its replay" })).toHaveCount(
      0,
    );
    const rows = page
      .getByRole("list", { name: "Trades of the run and its replay" })
      .getByRole("button");
    await expect(rows).toHaveCount(2);
    await expect(rows.filter({ hasText: /Paired/ })).toHaveCount(1);
    await expect(rows.filter({ hasText: /Missed/ })).toHaveCount(1);
    expect(await fits()).toBe(true);
  } else {
    const table = page.getByRole("table", { name: "Trades of the run and its replay" });
    await expect(table).toBeVisible();
    await expect(table.getByRole("row")).toHaveCount(3);
  }
});
