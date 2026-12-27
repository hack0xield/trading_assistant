// Every screen of the restyle at once (`A1-chat-restyle` AC-34, AC-35): each state has its glyph,
// and nothing scrolls sideways at 390 px or 360 px but a table and a code block, in their own box.
// Each screen is saved in all four projects (7.2).

import { expect, type Page, test } from "@playwright/test";
import type { Chat, Message, MessageStatus, OpenChat, Part } from "../src/api/types";
import { type Fixture, isPhone, mockApi, shot } from "./mock";

const WORD = "margin_zone_e50_".repeat(20);
const TITLE = `Run ${WORD} on 2025 H1`;

const chats: Chat[] = [
  { id: "c1", title: TITLE, updated_at: "2026-12-27T10:00:00Z", unread: false, writing: false },
  { id: "c2", title: WORD, updated_at: "2026-12-27T09:00:00Z", unread: true, writing: false },
];

const message = (
  id: string,
  role: Message["role"],
  parts: Part[] | string,
  status: MessageStatus = "complete",
): Message => ({
  id,
  chat_id: "c1",
  role,
  parts: typeof parts === "string" ? [{ type: "text", text: parts }] : parts,
  status,
  created_at: "2026-12-27T10:00:00Z",
  rounds: status === "limit" ? 500 : null,
});

const tool = (id: string, status: "done" | "failed" | "running"): Part => ({
  type: "tool",
  id,
  name: "run_backtest",
  status,
  args: { [WORD]: WORD },
  result: status === "running" ? null : { [WORD]: WORD },
});

const MARKDOWN = [
  `## ${WORD}`,
  `[${WORD}](https://example.com/${WORD}) and \`${WORD}\``,
  `- ${WORD}`,
  `> ${WORD}`,
  `\`\`\`\n${WORD}\n\`\`\``,
  `| Metric | ${WORD} |\n| --- | --- |\n| Net P&L | +$1,284.50 |`,
].join("\n\n");

const HISTORY: Message[] = [
  message("q", "user", WORD),
  message("r", "assistant", [
    { type: "thinking", text: WORD },
    tool("1", "done"),
    tool("2", "failed"),
    { type: "text", text: MARKDOWN },
  ]),
  message("n", "notice", WORD),
];

const ENDINGS: MessageStatus[] = [
  "stopped",
  "refused",
  "cut_off",
  "limit",
  "interrupted",
  "too_long",
  "failed",
];

const open = (messages: Message[]): OpenChat => ({ id: "c1", title: TITLE, messages });

const signedIn = (messages: Message[] = HISTORY): Fixture => ({
  chats,
  openChats: [open(messages)],
});

/** The page does not scroll sideways, and the only boxes in it that do are a table's and a code
 * block's. */
async function expectNoSideways(page: Page) {
  const wide = await page.evaluate(() => ({
    page: (document.scrollingElement?.scrollWidth ?? 0) - window.innerWidth,
    boxes: [...document.querySelectorAll("*")]
      .filter(
        (e) =>
          ["auto", "scroll"].includes(getComputedStyle(e).overflowX) &&
          e.scrollWidth > e.clientWidth &&
          !e.matches("pre") &&
          !e.querySelector(":scope > table"),
      )
      .map((e) => `${e.tagName} ${e.className}`),
  }));
  expect(wide.page).toBeLessThanOrEqual(0);
  expect(wide.boxes).toEqual([]);
}

/** Every strip on the page is led by its tone's glyph. */
async function expectStripGlyphs(page: Page) {
  for (const strip of await page.locator("[data-tone]").all()) {
    const glyph = (await strip.getAttribute("data-tone")) === "error" ? "✕" : "⚠";
    await expect(strip.locator(":scope > :first-child")).toHaveText(glyph);
  }
}

/** Saves the screen and checks it, on a phone at 390 px and again at 360 px. */
async function check(page: Page, name: string) {
  const size = page.viewportSize();
  if (!size) throw new Error("no viewport");
  await expectStripGlyphs(page);
  await shot(page, `app-${name}`);
  await expectNoSideways(page);
  if (!isPhone(test.info())) return;
  await page.setViewportSize({ ...size, width: 360 });
  await expectNoSideways(page);
  await page.setViewportSize(size);
}

const input = (page: Page) => page.getByRole("textbox", { name: "Message" });

const answer = (page: Page, path: string, status: number, code: string) =>
  page.route(
    (url) => url.pathname === path,
    (route) => route.fulfill({ status, json: { code } }),
  );

/** The sidebar on desktop, the sheet on a phone, opened. */
async function openList(page: Page) {
  if (!isPhone(test.info())) return page.getByRole("complementary");
  await page.getByRole("button", { name: "Chat list" }).click();
  return page.getByRole("dialog");
}

for (const [name, status, code, line] of [
  ["login-error", 401, "bad_login", "✕Wrong trader ID or password."],
  ["login-locked", 429, "locked", "⚠Too many failed logins"],
] as const) {
  test(`cr_ac34_ cr_ac35_ ${name}`, async ({ page }) => {
    await mockApi(page, { me: null });
    await answer(page, "/api/login", status, code);
    await page.goto("/login");
    await check(page, "login");

    await page.getByLabel("Trader ID").fill(WORD);
    await page.getByLabel("Password").fill("wrong");
    await page.getByRole("button", { name: "Log in" }).click();

    await expect(page.getByRole("alert")).toContainText(line);
    await check(page, name);
  });
}

test("cr_ac34_ cr_ac35_ a chat with its rows, markdown and list", async ({ page }) => {
  await mockApi(page, signedIn());
  await page.goto("/chats/c1");

  const rows = page.locator("[data-role=assistant] > details > summary");
  await expect(rows).toHaveText([
    /Thinking/,
    /^✓ run_backtest finished$/,
    /^✕ run_backtest failed$/,
  ]);
  await check(page, "thread");

  await rows.nth(1).click();
  await expect(page.locator("details[open] pre")).toHaveCount(2);
  await check(page, "thread-tool-open");

  const list = await openList(page);
  await expect(list.getByRole("link", { name: /unread$/ })).toBeVisible();
  await check(page, "list");
});

test("cr_ac34_ cr_ac35_ each way a reply ends", async ({ page }) => {
  const ended = ENDINGS.map((status, i) => message(`r${i}`, "assistant", WORD, status));
  await mockApi(page, signedIn(ended));
  await page.goto("/chats/c1");

  const replies = page.locator("[data-role=assistant]");
  await expect(replies.locator(":scope > :last-child")).toHaveText([
    /^■ Stopped\./,
    /^■ The model ended/,
    /^⚠Cut off/,
    /^⚠Stopped at the safety limit of 500/,
    /^⚠Interrupted/,
    /^⚠This chat is too long/,
    /^✕The assistant is unavailable\.Retry$/,
  ]);
  await check(page, "endings");
});

test("cr_ac31_ cr_ac34_ cr_ac35_ a reply being written", async ({ page }) => {
  const writing = message("r", "assistant", [], "writing");
  await mockApi(page, {
    ...signedIn([message("q", "user", "Run it"), writing]),
    reply: { ...writing, parts: [tool("1", "running"), { type: "text", text: WORD }] },
  });
  await page.goto("/chats/c1");

  await expect(page.locator("details > summary")).toHaveText("◌ run_backtest running");
  await expect(page.getByText("◌ Writing…")).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop" })).toHaveText("■Stop");
  await check(page, "writing");
});

test("cr_ac34_ cr_ac35_ the new chat and the composer's refusals", async ({ page }) => {
  await mockApi(page, { chats: [] });
  await answer(page, "/api/chats", 409, "reply_in_progress");
  // The list's read goes on to the mock; only the send is refused.
  await page.route(
    (url) => url.pathname === "/api/chats",
    (route) =>
      route.request().method() === "GET" ? route.fulfill({ json: [] }) : route.fallback(),
  );
  await page.goto("/chats");
  await expect(page.getByRole("heading", { name: "New chat" })).toBeVisible();
  await check(page, "new-chat");

  await input(page).fill(WORD.repeat(70));
  await expect(page.getByRole("alert")).toContainText("✕ Too long to send");
  await check(page, "too-long");

  await input(page).fill(WORD);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("alert")).toContainText("⚠ A reply is still being written");
  await check(page, "refused");

  const list = await openList(page);
  await expect(list.getByText("No chats yet. Start one with New chat.")).toBeVisible();
  await check(page, "empty-list");
});

test("cr_ac34_ cr_ac35_ a lost connection", async ({ page }) => {
  await mockApi(page, { ...signedIn(), events: "lost" });
  await page.goto("/chats/c1");

  const notice = isPhone(test.info())
    ? page.locator("header").getByRole("status")
    : page.getByRole("complementary").getByRole("status");
  await expect(notice).toHaveText(/^⚠ ?(Disconnected, reconnecting…|Reconnecting)$/);
  await check(page, "reconnecting");
});

test("cr_ac34_ cr_ac35_ loading", async ({ page }) => {
  await mockApi(page, signedIn());
  for (const path of ["/api/chats", "/api/chats/c1"]) {
    await page.route(
      (url) => url.pathname === path,
      () => {}, // held
    );
  }
  await page.goto("/chats/c1");
  await expect(page.locator('main [aria-busy="true"]')).toBeVisible();
  await check(page, "loading");
});

test("cr_ac34_ cr_ac35_ a list and a chat that fail to load", async ({ page }) => {
  await mockApi(page, signedIn());
  await answer(page, "/api/chats", 503, "unavailable");
  await answer(page, "/api/chats/c1", 500, "unavailable");
  await page.goto("/chats/c1");

  await expect(page.getByRole("main").getByRole("alert")).toContainText("✕Could not load the chat");
  await check(page, "chat-error");

  const list = await openList(page);
  await expect(list.getByText("Could not load your chats · HTTP 503")).toBeVisible();
  await check(page, "list-error");
});

test("cr_ac35_ a chat that is not found", async ({ page }) => {
  await mockApi(page, signedIn());
  await page.goto("/chats/nope");

  await expect(page.getByRole("heading", { name: "This chat was not found" })).toBeVisible();
  await check(page, "not-found");
});
