// The chat app's frame (`A1-chat-restyle` AC-4–AC-6, AC-8, AC-24, AC-26, AC-27, AC-37; artboards
// Main, Chat, ChatPhone, ChatPhoneList, ChatStates).

import { expect, type Locator, type Page, test } from "@playwright/test";
import type { Chat, OpenChat } from "../src/api/types";
import { isDark, isPhone, mockApi, shot } from "./mock";
import { sizes, theme } from "./tokens";

const LONG = "Run margin_zone_e50 with eurusd_c on 2025 H1 and tell me how it did";

const chat = (id: string, title: string, unread = false): Chat => ({
  id,
  title,
  updated_at: "2026-12-27T10:00:00Z",
  unread,
  writing: false,
});

const CHATS = [chat("c1", LONG), chat("c2", "Backtest finished: margin_zone_e50 on GBPUSD", true)];

const OPEN: OpenChat = { id: "c1", title: LONG, messages: [] };

const signedIn = { chats: CHATS, openChats: [OPEN] };

const NONE = "rgba(0, 0, 0, 0)";

async function box(locator: Locator) {
  const bounds = await locator.boundingBox();
  if (!bounds) throw new Error("not rendered");
  return bounds;
}

/** The sidebar on desktop, the sheet on a phone, opened. */
async function openList(page: Page, phone: boolean): Promise<Locator> {
  if (!phone) return page.getByRole("complementary");
  await page.getByRole("button", { name: "Chat list" }).click();
  const sheet = page.getByRole("dialog");
  // It slides in.
  await expect.poll(async () => (await box(sheet)).x).toBe(0);
  return sheet;
}

/** Answers the reads of `path` with `status`, or with no answer at all, until the returned
 * function is called. */
async function breakRead(page: Page, path: string, status: number | null) {
  let broken = true;
  await page.route(
    (url) => url.pathname === path,
    (route) => {
      if (!broken) return route.fallback();
      return status === null ? route.abort() : route.fulfill({ status, json: {} });
    },
  );
  return () => {
    broken = false;
  };
}

async function expectStrip(strip: Locator, c: ReturnType<typeof theme>, text: string) {
  await expect(strip).toContainText(text);
  await expect(strip).toHaveCSS("background-color", c["error-bg"]);
  await expect(strip).toHaveCSS("color", c.error);
  await expect(strip).toHaveCSS("border-radius", sizes.radius);
  // Retry sits at the strip's right.
  const retry = await box(strip.getByRole("button", { name: "Retry" }));
  const bounds = await box(strip);
  expect(bounds.x + bounds.width - (retry.x + retry.width)).toBeLessThanOrEqual(4);
}

test("cr_ac4_ cr_ac5_ the list, its rows and the account", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  const height = phone ? sizes.controlPhone : sizes.controlDesktop;
  await mockApi(page, signedIn);
  await page.goto("/chats/c1");

  const list = await openList(page, phone);

  await expect(list).toHaveCSS("width", `${phone ? 320 : sizes.sidebar}px`);
  await expect(list).toHaveCSS("background-color", c.background);
  const name = list.getByRole("heading", { name: "Trading Assistant" });
  const newChat = list.getByRole("link", { name: "New chat" });
  const current = list.getByRole("link", { name: LONG });
  const unread = list.getByRole("link", { name: /unread$/ });
  const trader = list.getByText("founder");
  const settings = list.getByRole("link", { name: "Settings" });
  const logOut = list.getByRole("button", { name: "Log out" });

  // Top to bottom: the name's 48 px row, New chat, the chats, the foot.
  if (!phone) expect((await box(name)).height).toBeGreaterThanOrEqual(47);
  expect((await box(newChat)).y).toBeGreaterThanOrEqual(48);
  expect((await box(current)).y).toBeGreaterThan((await box(newChat)).y);
  const foot = await box(logOut);
  expect(foot.y + foot.height).toBeGreaterThan((page.viewportSize()?.height ?? 0) - 16);

  await expect(newChat).toHaveCSS("height", `${height}px`);
  await expect(newChat).toHaveCSS("border-top-color", c["border-strong"]);
  expect((await box(newChat)).width).toBe((await box(current)).width);
  await expect(trader).toHaveCSS("color", c["muted-foreground"]);
  for (const ghost of [settings, logOut]) {
    await expect(ghost).toHaveCSS("height", `${height}px`);
    await expect(ghost).toHaveCSS("background-color", NONE);
    await expect(ghost).toHaveCSS("border-top-color", NONE);
  }

  for (const row of [current, unread]) {
    await expect(row).toHaveCSS("height", `${height}px`);
    await expect(row).toHaveCSS("font-size", phone ? "15px" : "13px");
    await expect(row.locator("span").first()).toHaveCSS("text-overflow", "ellipsis");
  }
  await expect(current).toHaveAttribute("aria-current", "page");
  await expect(current).toHaveAttribute("title", LONG);
  await expect(current).toHaveCSS("background-color", c["surface-2"]);
  await expect(current).toHaveCSS("font-weight", "500");
  await expect(unread).toHaveCSS("font-weight", "600");
  await expect(unread.getByText("●")).toBeVisible();
  await expect(unread.getByText("unread")).toHaveCSS("width", "1px");
  await shot(page, "frame-list");
});

test("cr_ac6_ one column under a 48 px top bar on a phone", async ({ page }, testInfo) => {
  test.skip(!isPhone(testInfo), "the top bar is the phone's");
  await mockApi(page, signedIn);
  await page.goto("/chats/c1");

  await expect(page.getByRole("complementary")).toBeHidden();
  const bar = page.locator("header");
  await expect(bar).toHaveCSS("height", "48px");
  const trigger = bar.getByRole("button", { name: "Chat list" });
  await expect(trigger).toHaveCSS("width", "44px");
  await expect(trigger).toHaveCSS("height", "44px");
  const title = bar.getByTitle(LONG);
  await expect(title).toHaveCSS("text-overflow", "ellipsis");
  await expect(title).toHaveCSS("font-size", "15px");
  // The times stay a caption under the bar (D-3).
  const times = page.getByText("Times in Europe/Kyiv (UTC+02:00)");
  expect((await box(times)).y).toBeGreaterThanOrEqual(48);
  await shot(page, "frame-phone");

  const sheet = await openList(page, true);
  await expect(sheet).toHaveCSS("width", "320px");
  await expect(sheet.getByRole("button", { name: "Close" })).toHaveCSS("height", "44px");
});

test("cr_ac8_ a lost connection shows in the foot and the top bar", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  await mockApi(page, { ...signedIn, events: "lost" });
  await page.goto("/chats/c1");

  const notice = phone
    ? page.locator("header").getByRole("status")
    : page.getByRole("complementary").getByRole("status").locator("> div");
  await expect(notice).toHaveText(phone ? "⚠ Reconnecting" : "⚠Disconnected, reconnecting…");
  await expect(notice).toHaveCSS("background-color", c["warning-bg"]);
  await expect(notice).toHaveCSS("color", c.warning);
  await shot(page, "frame-reconnecting");
});

test("cr_ac24_ skeletons while the list and the chat load", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);
  for (const path of ["/api/chats", "/api/chats/c1"]) {
    await page.route(
      (url) => url.pathname === path,
      () => {}, // held
    );
  }
  await page.goto("/chats/c1");

  const loading = page.locator('main [aria-busy="true"] > div');
  await expect(loading).toHaveCount(5);
  await expect(loading.first()).toHaveCSS("background-color", c["surface-2"]);
  await shot(page, "frame-loading-chat");

  const list = await openList(page, phone);
  const rows = list.locator('[aria-busy="true"] > div');
  await expect(rows).toHaveCount(4);
  await expect(rows.first()).toHaveCSS("background-color", c["surface-2"]);
  await expect(page.locator(".animate-spin")).toHaveCount(0);
  await shot(page, "frame-loading-list");
});

test("cr_ac37_ no chats yet", async ({ page }, testInfo) => {
  await mockApi(page);
  await page.goto("/chats");

  const list = await openList(page, isPhone(testInfo));

  await expect(list.getByText("No chats yet. Start one with New chat.")).toBeVisible();
  await shot(page, "frame-empty-list");
});

test("cr_ac26_ a chat that fails to load is retried", async ({ page }, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);
  const heal = await breakRead(page, "/api/chats/c1", 500);
  await page.goto("/chats/c1");

  const strip = page.getByRole("main").getByRole("alert").locator("> div");
  await expectStrip(strip, c, "✕Could not load the chat · HTTP 500");
  await shot(page, "frame-chat-error");

  heal();
  await strip.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeVisible();
  await expect(strip).toHaveCount(0);
});

test("cr_ac26_ a chat list that fails to load is retried", async ({ page }, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);
  const heal = await breakRead(page, "/api/chats", 503);
  await page.goto("/chats");
  const list = await openList(page, isPhone(testInfo));

  const strip = list.getByRole("alert").locator("> div");
  await expectStrip(strip, c, "✕Could not load your chats · HTTP 503");
  await shot(page, "frame-list-error");

  heal();
  await strip.getByRole("button", { name: "Retry" }).click();
  await expect(list.getByRole("link", { name: LONG })).toBeVisible();
});

test("cr_ac26_ no HTTP answer shows no status", async ({ page }) => {
  await mockApi(page, signedIn);
  await breakRead(page, "/api/chats/c1", null);
  await page.goto("/chats/c1");

  const alert = page.getByRole("main").getByRole("alert");
  await expect(alert).toContainText("✕The service is not answering");
  await expect(alert).not.toContainText("HTTP");
});

test("cr_ac27_ a chat that is not found has its own page", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);
  await page.goto("/chats/nope");

  const title = page.getByRole("heading", { name: "This chat was not found" });
  await expect(title).toHaveCSS("font-size", "16px");
  await expect(title).toHaveCSS("font-weight", "600");
  await expect(page.getByText("The link may be wrong or cut off.")).toHaveCSS(
    "color",
    c["muted-foreground"],
  );
  const button = page.getByRole("link", { name: "Open your chats" });
  await expect(button).toHaveCSS("height", `${phone ? 44 : 32}px`);
  await expect(button).toHaveCSS("border-top-color", c["border-strong"]);
  await expect(button).toHaveCSS("background-color", c.surface);
  if (!phone) await expect(page.getByRole("complementary")).toBeVisible();
  await shot(page, "frame-not-found");

  await button.click();

  await expect(page).toHaveURL(/\/chats$/);
  await expect(title).toHaveCount(0);
  if (phone) await expect(page.getByRole("dialog").getByRole("link", { name: LONG })).toBeVisible();
  else await expect(page.getByRole("dialog")).toHaveCount(0);
});
