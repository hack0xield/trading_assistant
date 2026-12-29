// The worker's own listeners, on a faked worker global: what a push shows, and what a tap closes,
// focuses, posts and opens.

import { afterEach, expect, test, vi } from "vitest";

const FCM = "https://fcm.googleapis.com/fcm/send/one";
const APPLE = "https://web.push.apple.com/QGk";
const DATA = { title: "EURUSD check", body: "The setup you asked about.", chat_id: "c1" };

function appWindow(visibilityState = "hidden", focused = false) {
  return { visibilityState, focused, focus: vi.fn(async () => {}), postMessage: vi.fn() };
}

type Setup = {
  windows?: ReturnType<typeof appWindow>[];
  getSubscription?: () => Promise<{ endpoint: string } | null>;
};

async function startWorker({ windows = [], getSubscription }: Setup = {}) {
  const listeners = new Map<string, (event: object) => void>();
  const openWindow = vi.fn(async () => {});
  const showNotification = vi.fn(async () => {});
  vi.stubGlobal("self", {
    addEventListener: (type: string, listener: (event: object) => void) =>
      listeners.set(type, listener),
    clients: { matchAll: async () => windows, openWindow },
    registration: {
      showNotification,
      pushManager: { getSubscription: getSubscription ?? (async () => ({ endpoint: FCM })) },
    },
  });
  vi.resetModules();
  await import("./sw");

  /** Ends when the work the worker asked the browser to wait for has ended. */
  const dispatch = async (type: string, event: object) => {
    const work: Promise<unknown>[] = [];
    listeners.get(type)?.({ ...event, waitUntil: (p: Promise<unknown>) => work.push(p) });
    await Promise.all(work);
  };
  const close = vi.fn();
  return {
    openWindow,
    showNotification,
    close,
    push: () => dispatch("push", { data: { json: () => DATA } }),
    tap: () =>
      dispatch("notificationclick", { notification: { data: { url: "/chats/c1" }, close } }),
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("pu_ac16_ a push shows the chat's notification", async () => {
  const worker = await startWorker({ windows: [appWindow()] });

  await worker.push();

  expect(worker.showNotification).toHaveBeenCalledExactlyOnceWith(
    "EURUSD check",
    expect.objectContaining({
      body: "The setup you asked about.",
      tag: "c1",
      data: { url: "/chats/c1" },
    }),
  );
});

test("pu_ac18_ a push shows nothing while a window is visible", async () => {
  const worker = await startWorker({ windows: [appWindow(), appWindow("visible")] });

  await worker.push();

  expect(worker.showNotification).not.toHaveBeenCalled();
});

test.each([
  ["on Apple's push service", async () => ({ endpoint: APPLE })],
  ["when the push service is not known", async () => null],
  ["when the subscription cannot be read", () => Promise.reject(new Error("no answer"))],
])("pu_ac18_ a push shows a notification with a window visible %s", async (_, getSubscription) => {
  const worker = await startWorker({ windows: [appWindow("visible", true)], getSubscription });

  await worker.push();

  expect(worker.showNotification).toHaveBeenCalledOnce();
});

test("pu_ac15_ a tap closes the notification and takes the open window to the chat", async () => {
  const [hidden, visible] = [appWindow(), appWindow("visible")];
  const worker = await startWorker({ windows: [hidden, visible] });

  await worker.tap();

  expect(worker.close).toHaveBeenCalledOnce();
  expect(visible.postMessage).toHaveBeenCalledExactlyOnceWith({ openChat: "/chats/c1" });
  expect(visible.focus).toHaveBeenCalledOnce();
  expect(hidden.postMessage).not.toHaveBeenCalled();
  expect(hidden.focus).not.toHaveBeenCalled();
  expect(worker.openWindow).not.toHaveBeenCalled();
});

test("pu_ac15_ a refused focus still takes the window to the chat, and opens no other", async () => {
  const window = appWindow();
  window.focus.mockRejectedValue(new Error("not allowed"));
  const worker = await startWorker({ windows: [window] });

  await worker.tap();

  expect(window.postMessage).toHaveBeenCalledExactlyOnceWith({ openChat: "/chats/c1" });
  expect(worker.openWindow).not.toHaveBeenCalled();
});

test("pu_ac15_ with no window open, a tap opens one at the chat", async () => {
  const worker = await startWorker();

  await worker.tap();

  expect(worker.close).toHaveBeenCalledOnce();
  expect(worker.openWindow).toHaveBeenCalledExactlyOnceWith("/chats/c1");
});
