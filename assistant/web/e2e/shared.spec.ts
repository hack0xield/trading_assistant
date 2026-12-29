// The parts every screen shares: buttons (`A1-chat-restyle` AC-32), the sheets' scrim (AC-7), the
// focus outline (AC-33) and the theme (AC-36).

import { expect, type Locator, type Page, test } from "@playwright/test";
import type { Chat, OpenChat } from "../src/api/types";
import { isDark, isPhone, mockApi, shot } from "./mock";
import { sizes, theme } from "./tokens";

const CHAT: Chat = {
  id: "c1",
  title: "Run margin_zone_e50 on 2025 H1",
  updated_at: "2026-12-27T10:00:00Z",
  unread: false,
  writing: false,
};

const OPEN: OpenChat = {
  id: "c1",
  title: CHAT.title,
  messages: [
    {
      id: "m1",
      chat_id: "c1",
      role: "user",
      parts: [{ type: "text", text: "Run it" }],
      status: "complete",
      created_at: "2026-12-27T10:00:00Z",
    },
    {
      id: "m2",
      chat_id: "c1",
      role: "assistant",
      parts: [
        {
          type: "tool",
          id: "t1",
          name: "get_job",
          status: "done",
          args: { job_id: "j1" },
          result: { status: "done" },
        },
        { type: "text", text: "Done." },
      ],
      status: "failed",
      created_at: "2026-12-27T10:00:01Z",
    },
  ],
};

const signedIn = { chats: [CHAT], openChats: [OPEN] };

/** The sidebar's parts are in the sheet on a phone. */
async function openList(page: Page, phone: boolean) {
  if (phone) await page.getByRole("button", { name: "Chat list" }).click();
}

/** `foreground` in place of `surface` and the other way round would still be 32 px high: each
 * variant is told by its fill and border. */
async function expectButton(
  button: Locator,
  height: number,
  colors: { fill: string; border: string; text: string },
) {
  await expect(button).toHaveCSS("height", `${height}px`);
  await expect(button).toHaveCSS("border-radius", sizes.radius);
  await expect(button).toHaveCSS("background-color", colors.fill);
  await expect(button).toHaveCSS("border-top-color", colors.border);
  await expect(button).toHaveCSS("color", colors.text);
}

const NONE = "rgba(0, 0, 0, 0)";

test("cr_ac32_ primary, outline and ghost buttons at 32 px, 44 px on a phone", async ({
  page,
}, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  const height = phone ? sizes.controlPhone : sizes.controlDesktop;
  const primary = { fill: c.primary, border: NONE, text: c["primary-foreground"] };
  const outline = { fill: c.surface, border: c["border-strong"], text: c.foreground };
  const ghost = { fill: NONE, border: NONE, text: c.foreground };
  await mockApi(page, signedIn);

  await page.goto("/chats/c1");
  await expectButton(page.getByRole("button", { name: "Send" }), height, primary);
  // A reply strip's Retry is 28 px on a desktop (AC-18).
  await expectButton(page.getByRole("button", { name: "Retry" }), phone ? height : 28, outline);
  await shot(page, "shared-chat");

  await openList(page, phone);
  await expectButton(page.getByRole("link", { name: "New chat" }), height, outline);
  await expectButton(page.getByRole("button", { name: "Log out" }), height, ghost);
});

test("cr_ac32_ the login button is the page's primary one", async ({ page }, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, { me: null });

  await page.goto("/login");

  await expectButton(
    page.getByRole("button", { name: "Log in" }),
    isPhone(testInfo) ? sizes.controlPhone : sizes.controlDesktop,
    { fill: c.primary, border: NONE, text: c["primary-foreground"] },
  );
});

test("cr_ac7_ a sheet covers the page with a 40 % black scrim and no blur", async ({
  page,
}, testInfo) => {
  test.skip(!isPhone(testInfo), "the chat app has sheets on phones only");
  await mockApi(page, signedIn);
  await page.goto("/chats/c1");

  for (const [trigger, sheet, name] of [
    ["Chat list", "Trading Assistant", "shared-sheet-list"],
    ["Sonnet 5.6 · medium", "Model and effort", "shared-sheet-model"],
  ] as const) {
    await page.getByRole("button", { name: trigger }).click();
    const dialog = page.getByRole("dialog", { name: sheet });
    await expect(dialog).toBeVisible();
    const scrim = page.locator('[data-slot="sheet-overlay"]');
    // Black at 0.4, however the browser writes the colour.
    await expect(scrim).toHaveCSS("background-color", /^(oklab|rgba)\(0[, ].*[ /]0?\.4\)$/);
    await expect(scrim).toHaveCSS("backdrop-filter", "none");
    await expect(scrim).toHaveCSS("opacity", "1");
    await shot(page, name);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  }
});

/** Tabs through the page and checks the outline of everything that takes focus; returns the tags
 * it met. */
async function tabThrough(page: Page, primary: string): Promise<Set<string>> {
  const met = new Set<string>();
  const seen = new Set<string>();
  for (let step = 0; step < 40; step++) {
    await page.keyboard.press("Tab");
    const at = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return null;
      element.setAttribute("data-met", element.getAttribute("data-met") ?? String(Math.random()));
      return {
        key: element.getAttribute("data-met") ?? "",
        tag: element.tagName.toLowerCase(),
        composer: element.matches("form > textarea"),
      };
    });
    if (!at) continue;
    if (seen.has(at.key)) break;
    seen.add(at.key);
    met.add(at.tag);
    const focused = page.locator(`[data-met="${at.key}"]`);
    const outlined = at.composer ? focused.locator("xpath=..") : focused;
    if (at.composer) await expect(focused).toHaveCSS("outline-style", "none");
    await expect(outlined, at.tag).toHaveCSS("outline-style", "solid");
    await expect(outlined, at.tag).toHaveCSS("outline-width", "2px");
    await expect(outlined, at.tag).toHaveCSS("outline-offset", "2px");
    await expect(outlined, at.tag).toHaveCSS("outline-color", primary);
  }
  return met;
}

test("cr_ac33_ every control of the login page has the focus outline", async ({
  page,
}, testInfo) => {
  await mockApi(page, { me: null });
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Log in" })).toBeVisible();

  const met = await tabThrough(page, theme(isDark(testInfo)).primary);

  expect([...met].sort()).toEqual(["button", "input"]);
});

test("cr_ac33_ links, buttons, rows and the composer box have it", async ({ page }, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);
  await page.goto("/chats/c1");
  await expect(page.getByText("Done.")).toBeVisible();
  await page.getByRole("textbox", { name: "Message" }).fill("x");

  await page.getByRole("textbox", { name: "Message" }).blur();
  await page.locator("body").click({ position: { x: 1, y: 1 } });
  const met = await tabThrough(page, c.primary);

  expect([...met]).toEqual(expect.arrayContaining(["button", "summary", "textarea"]));
  if (!isPhone(testInfo)) expect([...met]).toContain("a");
  // The outline leaves the box with the textarea.
  const box = page.locator("form");
  await page.getByRole("textbox", { name: "Message" }).focus();
  await expect(box).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Tab");
  await expect(box).toHaveCSS("outline-style", "none");
});

test("cr_ac33_ the selects and the textarea of Settings have it", async ({ page }, testInfo) => {
  await mockApi(page, signedIn);
  await page.goto("/settings");
  await expect(page.getByRole("textbox", { name: "Your instructions" })).toBeVisible();

  const met = await tabThrough(page, theme(isDark(testInfo)).primary);

  expect([...met]).toEqual(expect.arrayContaining(["button", "select", "textarea"]));
});

test("cr_ac36_ the theme follows the device", async ({ page }, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn);

  await page.goto("/chats/c1");

  await expect(page.locator("body")).toHaveCSS("background-color", c.background);
  await expect(page.locator("body")).toHaveCSS("color", c.foreground);
  // And with no reload when the device changes it.
  const other = theme(!isDark(testInfo));
  await page.emulateMedia({ colorScheme: isDark(testInfo) ? "light" : "dark" });
  await expect(page.locator("body")).toHaveCSS("background-color", other.background);
  await expect(page.getByRole("button", { name: "Send" })).toHaveCSS(
    "background-color",
    other.primary,
  );
});
