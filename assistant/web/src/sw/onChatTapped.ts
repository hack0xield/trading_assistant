// The window's side of a tap on a notification (`A3-push` AC-15): the service worker posts the
// chat's path, and the app moves there itself, without a reload.

const CHAT_PATH = /^\/chats\/[\w-]+$/;

/** Calls `open` with the path of each chat whose notification was tapped, until the returned
 * function is called. */
export function onChatTapped(open: (path: string) => void): () => void {
  if (!("serviceWorker" in navigator)) return () => {};
  const { serviceWorker } = navigator;
  const listen = ({ data }: MessageEvent) => {
    if (typeof data?.openChat === "string" && CHAT_PATH.test(data.openChat)) open(data.openChat);
  };
  serviceWorker.addEventListener("message", listen);
  return () => serviceWorker.removeEventListener("message", listen);
}
