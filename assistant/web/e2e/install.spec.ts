// The chat app installs (`A3-push` AC-1, D-1): Chromium's own installability check, the manifest,
// the icons and the service worker. Safari's Add to Home Screen has no check to run.

import { type BrowserContext, chromium, expect, test } from "@playwright/test";
import { isPhone, mockApi } from "./mock";

test.use({ serviceWorkers: "allow" });

test("pu_ac1_ Chromium finds the app installable", async ({ baseURL }) => {
  // A profile of its own: an ordinary test context is off the record, which is never installable.
  const context = await chromium.launchPersistentContext("", { baseURL });
  try {
    const page = await context.newPage();
    await mockApi(page);
    await page.goto("/chats");
    const cdp = await context.newCDPSession(page);
    await cdp.send("Page.enable");

    const { installabilityErrors } = await cdp.send("Page.getInstallabilityErrors");

    expect(installabilityErrors).toEqual([]);
  } finally {
    await context.close();
  }
});

test("pu_ac1_ the manifest opens the chat list full screen under the app's name", async ({
  page,
  request,
}) => {
  await mockApi(page);
  await page.goto("/chats");
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute(
    "href",
    "/manifest.webmanifest",
  );
  await expect(page.locator('meta[name="apple-mobile-web-app-title"]')).toHaveAttribute(
    "content",
    "Trading Assistant",
  );
  await expect(page.locator('meta[name="apple-mobile-web-app-capable"]')).toHaveAttribute(
    "content",
    "yes",
  );

  const manifest = await (await request.get("/manifest.webmanifest")).json();

  expect(manifest).toMatchObject({
    name: "Trading Assistant",
    short_name: "Trading Assistant",
    start_url: "/chats",
    scope: "/",
    display: "standalone",
    background_color: "#f7f8fa",
    theme_color: "#ffffff",
  });
});

test("pu_ac1_ every icon has the size it is declared with", async ({ page, request }) => {
  await mockApi(page);
  await page.goto("/chats");
  const manifest = await (await request.get("/manifest.webmanifest")).json();
  const touch = await page.locator('link[rel="apple-touch-icon"]').getAttribute("href");
  const icons: { src: string; sizes: string }[] = [
    ...manifest.icons,
    { src: touch, sizes: "180x180" },
  ];
  expect(icons.map((icon) => icon.sizes)).toEqual(
    expect.arrayContaining(["180x180", "192x192", "512x512"]),
  );

  for (const icon of icons) {
    const size = await page.evaluate(async (src) => {
      const image = new Image();
      image.src = src;
      await image.decode();
      return `${image.naturalWidth}x${image.naturalHeight}`;
    }, icon.src);
    expect(size, icon.src).toBe(icon.sizes);
  }
});

test("pu_ac15_ the service worker registers for the whole app", async ({ page, baseURL }) => {
  await mockApi(page);
  await page.goto("/chats");

  const registration = await page.evaluate(async () => {
    const ready = await navigator.serviceWorker.ready;
    return { scope: ready.scope, script: ready.active?.scriptURL };
  });

  expect(registration).toEqual({ scope: `${baseURL}/`, script: `${baseURL}/sw.js` });
});

/** Taps a notification of chat `c1`. */
async function tap(context: BrowserContext) {
  const [worker] = context.serviceWorkers();
  // The browser refuses `focus()` here: no one really tapped.
  await worker.evaluate(() => {
    const tapped = Object.assign(new Event("notificationclick"), {
      notification: { data: { url: "/chats/c1" }, close() {} },
      waitUntil() {},
    });
    self.dispatchEvent(tapped);
  });
}

test("pu_ac15_ a tap moves the open window to the chat without a reload", async ({
  page,
  context,
}) => {
  await mockApi(page);
  await page.goto("/settings");
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.evaluate(() => Object.assign(window, { kept: true }));

  await tap(context);

  await expect(page).toHaveURL("/chats/c1");
  expect(await page.evaluate(() => "kept" in window)).toBe(true);
});

test("pu_ac15_ a tap on a phone closes the chat list over the chat", async ({
  page,
  context,
}, testInfo) => {
  test.skip(!isPhone(testInfo), "the list is a panel on phones only");
  const [c1, c2] = ["c1", "c2"].map((id) => ({
    id,
    title: `Chat ${id}`,
    updated_at: "2026-12-24T10:00:00Z",
    unread: false,
    writing: false,
    messages: [],
  }));
  await mockApi(page, { chats: [c1, c2], openChats: [c1, c2] });
  await page.goto("/chats/c2");
  await page.evaluate(() => navigator.serviceWorker.ready);
  const panel = page.getByRole("dialog");

  // From another chat, then with the tapped chat already open.
  for (const typed of ["", "half a thought"]) {
    await page.getByRole("textbox", { name: "Message" }).fill(typed);
    await page.getByRole("button", { name: "Chat list" }).click();
    await expect(panel).toBeVisible();

    await tap(context);

    await expect(panel).toBeHidden();
    await expect(page).toHaveURL("/chats/c1");
    await expect(page.getByRole("textbox", { name: "Message" })).toHaveValue(typed);
  }
});
