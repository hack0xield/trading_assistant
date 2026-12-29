// The chat app's service worker: pushes and taps only, with no `fetch` handler, so it caches
// nothing (`A3-push` 3.3). Vite builds it to `dist/sw.js`.

import { mustShow, type PushData, pushAction, tappedWindow } from "./handlers";

// The parts of the service worker API used here: TypeScript's `webworker` library cannot be
// loaded in one project with the `DOM` library.
type WindowClient = {
  visibilityState: string;
  focused: boolean;
  focus(): Promise<unknown>;
  postMessage(message: { openChat: string }): void;
};

type Extendable = { waitUntil(promise: Promise<unknown>): void };

type Events = {
  install: Extendable;
  activate: Extendable;
  push: Extendable & { data: { json(): PushData } | null };
  notificationclick: Extendable & { notification: { data: { url: string }; close(): void } };
};

const worker = self as unknown as {
  addEventListener<K extends keyof Events>(type: K, listener: (event: Events[K]) => void): void;
  skipWaiting(): Promise<void>;
  clients: {
    claim(): Promise<void>;
    matchAll(options: { type: "window"; includeUncontrolled: boolean }): Promise<WindowClient[]>;
    openWindow(url: string): Promise<unknown>;
  };
  registration: {
    showNotification(title: string, options: object): Promise<void>;
    pushManager: { getSubscription(): Promise<{ endpoint: string } | null> };
  };
};

const appWindows = () => worker.clients.matchAll({ type: "window", includeUncontrolled: true });

/** A browser that does not name its push service counts as Apple's: one notification too many is
 * better than a revoked subscription. */
const mustShowHere = () =>
  worker.registration.pushManager.getSubscription().then(
    (subscription) => !subscription || mustShow(subscription.endpoint),
    () => true,
  );

// A new version takes over at once, and takes the windows already open.
worker.addEventListener("install", (event) => event.waitUntil(worker.skipWaiting()));
worker.addEventListener("activate", (event) => event.waitUntil(worker.clients.claim()));

worker.addEventListener("push", (event) => {
  const data = event.data?.json();
  if (!data) return;
  event.waitUntil(
    Promise.all([appWindows(), mustShowHere()]).then(([windows, always]) => {
      const notice = pushAction(data, windows, always);
      return notice && worker.registration.showNotification(notice.title, notice.options);
    }),
  );
});

worker.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const { url } = event.notification.data;
  event.waitUntil(
    appWindows().then((windows) => {
      const window = tappedWindow(windows);
      if (!window) return worker.clients.openWindow(url);
      // The app moves there itself (`onChatTapped`): `navigate` would reload it and lose typed
      // text. A refused focus changes nothing about that.
      window.postMessage({ openChat: url });
      return window.focus().catch(() => {});
    }),
  );
});
