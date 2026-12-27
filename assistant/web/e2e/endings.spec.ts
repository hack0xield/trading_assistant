// How a reply ended (`A1-chat-restyle` AC-15–AC-20; artboard ChatStates and the "How a reply
// ended" lines of NoticeStates).

import { expect, type Locator, test } from "@playwright/test";
import type { Message, MessageStatus } from "../src/api/types";
import { isDark, isPhone, mockApi, shot } from "./mock";
import { sizes, theme } from "./tokens";

const ENDINGS: [MessageStatus, string][] = [
  ["stopped", "■ Stopped."],
  ["refused", "■ The model ended this reply."],
  ["cut_off", "⚠Cut off: the model reached its output limit."],
  ["limit", "⚠Stopped at the safety limit of 20 tool rounds."],
  ["interrupted", "⚠Interrupted by a restart of the service."],
  [
    "too_long",
    "⚠This chat is too long for the model, even with its older messages summarised.Start a new chat",
  ],
  ["failed", "✕The assistant is unavailable."],
  // The last reply, so its strip holds Retry.
  ["failed", "✕The assistant is unavailable.Retry"],
];

const MESSAGES: Message[] = ENDINGS.map(([status], i) => ({
  id: `r${i}`,
  chat_id: "c1",
  role: "assistant",
  parts: [{ type: "text", text: `Reply ${i}` }],
  status,
  created_at: "2026-12-27T10:00:00Z",
  rounds: status === "limit" ? 20 : null,
}));

const signedIn = {
  openChats: [{ id: "c1", title: "Gold", messages: MESSAGES }],
};

const NONE = "rgba(0, 0, 0, 0)";

async function box(locator: Locator) {
  const bounds = await locator.boundingBox();
  if (!bounds) throw new Error("not rendered");
  return bounds;
}

test("cr_ac15_ cr_ac16_ cr_ac17_ each way a reply ends", async ({ page }, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);
  await page.goto("/chats/c1");

  const replies = page.locator("[data-role=assistant]");
  await expect(replies).toHaveCount(ENDINGS.length);
  for (const [i, [status, words]] of ENDINGS.entries()) {
    const mark = replies.nth(i).locator(":scope > :last-child");
    await expect(mark).toHaveText(words);
    if (status === "stopped" || status === "refused") {
      await expect(mark).toHaveCSS("color", c["muted-foreground"]);
      await expect(mark).toHaveCSS("background-color", NONE);
      continue;
    }
    const tone = status === "failed" ? "error" : "warning";
    await expect(mark).toHaveCSS("color", c[tone]);
    await expect(mark).toHaveCSS("background-color", c[`${tone}-bg`]);
    await expect(mark).toHaveCSS("border-radius", sizes.radius);
  }
  await shot(page, "endings");
});

test("cr_ac18_ cr_ac20_ Retry on the last strip, and a new chat", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);
  await page.goto("/chats/c1");

  const retry = page.getByRole("button", { name: "Retry" });
  await expect(retry).toHaveCount(1);
  await expect(retry).toHaveCSS("height", `${phone ? sizes.controlPhone : 28}px`);
  await expect(retry).toHaveCSS("border-top-color", c["border-strong"]);
  await expect(retry).toHaveCSS("background-color", c.surface);
  const strip = page.locator("[data-role=assistant]").last().locator("[data-tone]");
  const at = await box(strip);
  const button = await box(retry);
  expect(at.x + at.width - (button.x + button.width)).toBe(4);
  await shot(page, "endings-retry");

  await page.getByRole("link", { name: "Start a new chat" }).click();
  await expect(page).toHaveURL(/\/chats$/);
  await expect(page.locator("[data-role]")).toHaveCount(0);
});

test("cr_ac19_ a reply that reaches the limit live names its rounds", async ({ page }) => {
  const writing: Message = {
    ...(MESSAGES[0] as Message),
    id: "w",
    status: "writing",
    rounds: null,
  };
  await mockApi(page, { openChats: [{ id: "c1", title: "Gold", messages: [writing] }] });
  // After the end the chat is read again; that read never answers, so the line comes from the stream.
  let reads = 0;
  await page.route(
    (url) => url.pathname === "/api/chats/c1",
    (route) => (reads++ === 0 ? route.fallback() : undefined),
  );
  await page.route(
    (url) => url.pathname === "/api/chats/c1/replies/w/stream",
    (route) =>
      route.fulfill({
        contentType: "text/event-stream",
        body: [
          "retry: 600000\n\n",
          `data: ${JSON.stringify({ type: "snapshot", message: writing })}\n\n`,
          `data: ${JSON.stringify({ type: "end", status: "limit", rounds: 20 })}\n\n`,
        ].join(""),
      }),
  );
  await page.goto("/chats/c1");

  const mark = page.locator("[data-role=assistant]").last().locator(":scope > :last-child");
  await expect(mark).toHaveText("⚠Stopped at the safety limit of 20 tool rounds.");
  expect(reads).toBe(2);
});

test("rl_ac10_ rl_ac22_ a reply the budget ended: its strip, and no Retry", async ({
  page,
}, testInfo) => {
  const c = theme(isDark(testInfo));
  const ended: Message = {
    ...(MESSAGES[0] as Message),
    status: "budget",
    parts: [
      { type: "text", text: "Four of the six configs are in, and I was about to check its" },
      {
        type: "budget",
        spend_usd: "201.12",
        budget_usd: "200.00",
        resets_at: "2027-01-01T00:00:00.000Z",
      },
    ],
  };
  await mockApi(page, { openChats: [{ id: "c1", title: "Gold", messages: [ended] }] });
  await page.goto("/chats/c1");

  const mark = page.locator("[data-role=assistant] > :last-child");
  await expect(mark).toHaveText(
    "⚠Ended: your monthly budget is used up, 201.12 of 200.00 USD. It resets on 2027-01-01 at 02:00 (UTC+02:00).",
  );
  await expect(mark).toHaveCSS("color", c.warning);
  await expect(mark).toHaveCSS("background-color", c["warning-bg"]);
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
  await shot(page, "endings-budget");
});
