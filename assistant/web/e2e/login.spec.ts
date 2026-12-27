// The login page (`A1-chat-restyle` AC-1–AC-3; artboards Login, LoginPhoneDark).

import { expect, type Locator, type Page, test } from "@playwright/test";
import { isDark, isPhone, mockApi, shot } from "./mock";
import { sizes, theme } from "./tokens";

async function open(page: Page) {
  await mockApi(page, { me: null, version: "9f71b4a" });
  await page.goto("/login");
  await expect(page.getByText("Version 9f71b4a")).toBeVisible();
}

async function box(locator: Locator) {
  const bounds = await locator.boundingBox();
  if (!bounds) throw new Error("not rendered");
  return bounds;
}

/** Answers every login with `code` and tries one. */
async function failLogin(page: Page, status: number, code: string) {
  await page.route(
    (url) => url.pathname === "/api/login",
    (route) => route.fulfill({ status, json: { code } }),
  );
  await page.getByLabel("Trader ID").fill("founder");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Log in" }).click();
}

test("cr_ac1_ a card on the background with the version under it", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  const viewport = page.viewportSize();
  if (!viewport) throw new Error("no viewport");
  await open(page);

  const card = page.locator("main > div");
  await expect(page.locator("body")).toHaveCSS("background-color", c.background);
  await expect(card).toHaveCSS("background-color", c.surface);
  await expect(card).toHaveCSS("border-top-width", "1px");
  await expect(card).toHaveCSS("border-top-color", c.border);
  await expect(card).toHaveCSS("border-radius", sizes.radius);
  await expect(card).toContainText("Trading Assistant");
  await expect(
    card.getByText("Log in with the trader ID and password your admin gave you."),
  ).toHaveCSS("color", c["muted-foreground"]);

  const bounds = await box(card);
  if (phone) {
    expect(bounds.y).toBe(96);
    expect(bounds.x).toBe(16);
    expect(bounds.width).toBe(viewport.width - 32);
  } else {
    expect(bounds.width).toBe(360);
    expect(bounds.x).toBe((viewport.width - 360) / 2);
    // Centred with the version line under it.
    const version = await box(page.getByText("Version 9f71b4a"));
    const middle = (bounds.y + version.y + version.height) / 2;
    expect(Math.abs(middle - viewport.height / 2)).toBeLessThan(1);
  }

  const height = phone ? sizes.controlPhone : sizes.controlDesktop;
  for (const name of ["Trader ID", "Password"]) {
    const field = page.getByLabel(name);
    await expect(field).toHaveCSS("height", `${height}px`);
    await expect(field).toHaveCSS("background-color", c.surface);
    await expect(field).toHaveCSS("border-top-color", c["border-strong"]);
    await expect(field).toHaveCSS("font-size", phone ? "16px" : "13px");
  }
  const button = page.getByRole("button", { name: "Log in" });
  await expect(button).toHaveCSS("height", `${height}px`);
  await expect(button).toHaveCSS("background-color", c.primary);
  expect((await box(button)).width).toBe((await box(page.getByLabel("Password"))).width);

  const version = page.getByText("Version 9f71b4a");
  await expect(version).toHaveCSS("font-size", "11px");
  await expect(version).toHaveCSS("font-family", /Geist Mono/);
  expect((await box(version)).y).toBeGreaterThan(bounds.y + bounds.height);
  await shot(page, "login");
});

for (const [criterion, status, code, tone, glyph, text] of [
  ["cr_ac2_", 401, "bad_login", "error", "✕", "Wrong trader ID or password."],
  [
    "cr_ac3_",
    429,
    "locked",
    "warning",
    "⚠",
    "Too many failed logins for this trader ID. Try again in 15 minutes.",
  ],
] as const) {
  test(`${criterion} the ${tone} strip is led by ${glyph}`, async ({ page }, testInfo) => {
    const c = theme(isDark(testInfo));
    await open(page);

    await failLogin(page, status, code);

    const strip = page.getByRole("alert").locator("> div");
    await expect(strip).toHaveText(`${glyph}${text}`);
    await expect(strip).toHaveCSS("background-color", c[`${tone}-bg`]);
    await expect(strip).toHaveCSS("color", c[tone]);
    await expect(strip).toHaveCSS("border-radius", sizes.radius);
    await shot(page, `login-${tone}`);
  });
}
