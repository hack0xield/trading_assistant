// The composer and the empty chat (`A1-chat-restyle` AC-25, AC-28–AC-31; artboards Composer,
// ComposerStates, ChatStates).

import { expect, type Locator, type Page, test } from "@playwright/test";
import type { Message, OpenChat } from "../src/api/types";
import { isDark, isPhone, mockApi, shot } from "./mock";
import { sizes, theme } from "./tokens";

const message = (id: string, role: Message["role"], status: Message["status"]): Message => ({
  id,
  chat_id: "c1",
  role,
  parts: [{ type: "text", text: id === "q" ? "And with a 40-point stop?" : "Looking." }],
  status,
  created_at: "2026-12-27T10:00:00Z",
});

const signedIn = (messages: Message[]) => {
  const open: OpenChat = { id: "c1", title: "Gold", messages };
  return {
    chats: [{ id: "c1", title: "Gold", updated_at: "", unread: false, writing: false }],
    openChats: [open],
  };
};

const input = (page: Page) => page.getByRole("textbox", { name: "Message" });
const send = (page: Page) => page.getByRole("button", { name: "Send" });

async function box(locator: Locator) {
  const bounds = await locator.boundingBox();
  if (!bounds) throw new Error("not rendered");
  return bounds;
}

test("cr_ac25_ cr_ac28_ the empty chat, with Send disabled", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn([]));
  await page.goto("/chats");

  const line = page.getByText(/^Ask about a strategy, a backtest or your trading day\./);
  const heading = line.locator("xpath=preceding-sibling::h2");
  await expect(heading).toHaveText("New chat");
  await expect(heading).toHaveCSS("font-size", "16px");
  await expect(heading).toHaveCSS("font-weight", "600");
  await expect(line).toHaveCSS("color", c["muted-foreground"]);
  await expect(line).toHaveCSS("text-align", "center");

  // Centred above the composer, in its column.
  const form = await box(page.locator("form"));
  const text = await box(line);
  expect(Math.abs(text.x + text.width / 2 - (form.x + form.width / 2))).toBeLessThan(1);
  expect(text.y + text.height).toBeLessThan(form.y);

  const size = phone ? sizes.controlPhone : sizes.controlDesktop;
  await expect(send(page)).toHaveCSS("height", `${size}px`);
  if (phone) await expect(send(page)).toHaveCSS("width", `${size}px`);
  await expect(send(page)).toBeDisabled();
  await expect(send(page)).toHaveCSS("opacity", "0.5");
  await expect(input(page)).toHaveCSS("font-size", phone ? "16px" : "14px");

  // The textarea has its own row, Send under it at the right.
  const area = await box(input(page));
  const button = await box(send(page));
  expect(button.y).toBeGreaterThanOrEqual(area.y + area.height);
  expect(Math.abs(button.x + button.width - (area.x + area.width))).toBeLessThan(1);
  await shot(page, "composer-empty");

  await input(page).fill("   ");
  await expect(send(page)).toBeDisabled();
  await input(page).fill("Gold?");
  await expect(send(page)).toBeEnabled();
});

test("cr_ac29_ over the limit: the error border, the line and the counter", async ({
  page,
}, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn([]));
  await page.goto("/chats");
  const form = page.locator("form");
  await input(page).fill("x".repeat(20_000));
  await expect(form).toHaveCSS("border-top-color", c["border-strong"]);
  await expect(page.getByText("/ 20,000")).toBeHidden();

  await input(page).fill("x".repeat(20_412));

  // With the focus still in the box, and after it leaves.
  await expect(form).toHaveCSS("border-top-color", c.error);
  await input(page).blur();
  await expect(form).toHaveCSS("border-top-color", c.error);
  const line = page.getByRole("alert");
  await expect(line).toHaveText("✕ Too long to send: 412 characters over the limit.");
  await expect(line).toHaveCSS("color", c.error);
  const counter = page.getByText("20,412 / 20,000");
  await expect(counter).toHaveCSS("color", c.error);
  await expect(counter).toHaveCSS("font-weight", "600");
  const outer = await box(form);
  const at = await box(counter);
  expect(at.y).toBeGreaterThanOrEqual(outer.y + outer.height);
  expect(Math.abs(at.x + at.width - (outer.x + outer.width))).toBeLessThan(1);
  await expect(send(page)).toBeDisabled();
  await shot(page, "composer-too-long");
});

test("cr_ac30_ a refused send: the text stays, a warning line under the box", async ({
  page,
}, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn([message("q", "user", "complete")]));
  await page.route(
    (url) => url.pathname === "/api/chats/c1/messages",
    (route) => route.fulfill({ status: 409, json: { code: "reply_in_progress" } }),
  );
  await page.goto("/chats/c1");
  await input(page).fill("And gold?");

  await send(page).click();

  const line = page.getByRole("alert");
  await expect(line).toHaveText(
    "⚠ A reply is still being written in this chat, maybe in another tab. Send again when it ends.",
  );
  await expect(line).toHaveCSS("color", c.warning);
  await expect(input(page)).toHaveValue("And gold?");
  expect((await box(line)).y).toBeGreaterThan((await box(page.locator("form"))).y);
  await shot(page, "composer-refused");
});

test("cr_ac31_ while a reply is written: the box locked, Stop for Send", async ({
  page,
}, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(
    page,
    signedIn([message("q", "user", "complete"), message("r", "assistant", "writing")]),
  );
  await page.goto("/chats/c1");

  await expect(input(page)).toBeDisabled();
  await expect(input(page)).toHaveAttribute("placeholder", "Writing a reply…");
  await expect(send(page)).toHaveCount(0);
  const stop = page.getByRole("button", { name: "Stop" });
  await expect(stop).toHaveText("■Stop");
  await expect(stop).toHaveCSS(
    "height",
    `${isPhone(testInfo) ? sizes.controlPhone : sizes.controlDesktop}px`,
  );
  await expect(stop).toHaveCSS("background-color", c.surface);
  await expect(stop).toHaveCSS("border-top-color", c["border-strong"]);
  await shot(page, "composer-writing");
});

test("rl_ac9_ rl_ac13_ a send over the budget: the text stays, Send stays on", async ({
  page,
}, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn([message("q", "user", "complete")]));
  await page.route(
    (url) => url.pathname === "/api/chats/c1/messages",
    (route) =>
      route.fulfill({
        status: 402,
        json: {
          code: "budget_used_up",
          spend_usd: "200.31",
          budget_usd: "200.00",
          resets_at: "2027-01-01T00:00:00.000Z",
        },
      }),
  );
  await page.goto("/chats/c1");
  await input(page).fill("Now try fast 25 and slow 60 on the same period.");

  await send(page).click();

  const line = page.getByRole("alert");
  await expect(line).toHaveText(
    "⚠ Your monthly budget is used up: 200.31 of 200.00 USD. It resets on 2027-01-01 at 02:00 (UTC+02:00). Your message stays here.",
  );
  await expect(line).toHaveCSS("color", c.warning);
  await expect(input(page)).toHaveValue("Now try fast 25 and slow 60 on the same period.");
  await expect(send(page)).toBeEnabled();
  await shot(page, "composer-budget");
});
