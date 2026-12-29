// What the service worker does with a push and a tap (`A3-push` AC-15, AC-16, AC-18), apart from
// the browser's service worker API so it can be tested: `sw.ts` carries the answers out.

/** The push payload `assistant` sends. */
export type PushData = { title: string; body: string; chat_id: string };

export type AppWindow = { visibilityState: string; focused: boolean };

export type Notice = {
  title: string;
  options: {
    body: string;
    tag: string;
    renotify: boolean;
    icon: string;
    data: { url: string };
  };
};

/** Apple's browsers must show a notification for every push, and may revoke the subscription of
 * one that does not (6.6). */
export const mustShow = (endpoint: string) => {
  const { hostname } = new URL(endpoint);
  return hostname === "push.apple.com" || hostname.endsWith(".push.apple.com");
};

/** `null` while a window of the app is visible (AC-18), unless the browser must show it. */
export function pushAction(
  data: PushData,
  windows: readonly AppWindow[],
  always: boolean,
): Notice | null {
  if (!always && windows.some((window) => window.visibilityState === "visible")) return null;
  return {
    title: data.title,
    options: {
      body: data.body,
      // One notification per chat, the newest (AC-16), and it alerts again when it replaces one.
      tag: data.chat_id,
      renotify: true,
      icon: "/icons/icon-192.png",
      data: { url: `/chats/${data.chat_id}` },
    },
  };
}

/** The open window a tap goes to: the one in use, else one in sight, else any (AC-15). Which chat
 * it shows is not asked: some browsers keep `Client.url` at the page's first URL. */
export function tappedWindow<W extends AppWindow>(windows: readonly W[]): W | undefined {
  return (
    windows.find((window) => window.focused) ??
    windows.find((window) => window.visibilityState === "visible") ??
    windows[0]
  );
}
