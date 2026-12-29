// The REST calls and the queries over them. Server state lives in TanStack Query.

import {
  MutationCache,
  QueryCache,
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { Chat, Me, ModelChoice, Models, OpenChat, Profile, TimeZone } from "./types";

export class ApiError extends Error {
  readonly status: number;
  /** The service's `{"code": …}`, empty when the answer has none. */
  readonly code: string;
  /** The answer's whole body, `{}` when it has no JSON. */
  readonly body: unknown;

  constructor(status: number, code: string, body: unknown = {}) {
    super(`HTTP ${status} ${code}`.trim());
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

/** What a failed load says (`A1-chat-restyle` AC-26): the reason with the HTTP status, or that
 * the service is not answering when no HTTP answer came. */
export function loadFailure(error: Error, reason: string): string {
  return error instanceof ApiError
    ? `${reason} · HTTP ${error.status}`
    : "The service is not answering";
}

export async function request(
  path: string,
  init?: { method: "POST" | "PUT" | "DELETE"; body?: unknown },
) {
  const response = init
    ? await fetch(path, {
        method: init.method,
        headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
        body: init.body === undefined ? undefined : JSON.stringify(init.body),
      })
    : await fetch(path);
  if (!response.ok) {
    const answer: { code?: unknown } = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      typeof answer?.code === "string" ? answer.code : "",
      answer,
    );
  }
  return response;
}

async function getJson<T>(path: string): Promise<T> {
  return (await request(path)).json();
}

export const keys = {
  me: ["me"] as const,
  version: ["version"] as const,
  chats: ["chats"] as const,
  openChats: ["chat"] as const,
  chat: (id: string) => ["chat", id] as const,
  profile: ["profile"] as const,
  timeZones: ["time-zones"] as const,
  models: ["models"] as const,
  push: ["push"] as const,
};

/** Forgets the session and every chat of it (AC-4): the guard then shows the login page. */
export function endSession(client: QueryClient) {
  client.setQueryData(keys.me, null);
  client.removeQueries({ queryKey: keys.chats });
  client.removeQueries({ queryKey: keys.openChats });
  client.removeQueries({ queryKey: keys.profile });
  client.removeQueries({ queryKey: keys.models });
  client.removeQueries({ queryKey: keys.push });
}

export function createQueryClient(): QueryClient {
  // Any call can find the session gone: it ran out, or the password was changed.
  const onError = (error: Error) => {
    if (error instanceof ApiError && error.status === 401) endSession(client);
  };
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
    defaultOptions: { queries: { retry: false } },
  });
  return client;
}

/** The logged-in trader; `null` without a session. */
export function useMe() {
  return useQuery({
    queryKey: keys.me,
    queryFn: async (): Promise<Me | null> => {
      try {
        return await getJson<Me>("/api/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
  });
}

export function useVersion() {
  return useQuery({
    queryKey: keys.version,
    queryFn: () => getJson<{ version: string }>("/api/version"),
  });
}

export function useLogin() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: { trader_id: string; password: string }) => {
      await request("/api/login", { method: "POST", body });
    },
    onSuccess: async () => {
      endSession(client); // nothing of an earlier trader stays
      await client.refetchQueries({ queryKey: keys.me });
    },
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    // This device gets no push for the trader after it (`A3-push` AC-8).
    mutationFn: async () => {
      // A browser that does not answer must not hold the logout.
      const subscription = await within(1000, browserSubscription()).catch(() => null);
      const body = subscription ? { endpoint: subscription.endpoint } : undefined;
      await request("/api/logout", { method: "POST", body });
      subscription?.unsubscribe().catch(() => {}); // not waited for
    },
    onSuccess: () => endSession(client),
  });
}

/** The trader's chats, most recent activity first (AC-10). */
export function useChats() {
  return useQuery({ queryKey: keys.chats, queryFn: () => getJson<Chat[]>("/api/chats") });
}

/** One chat with its history. Reading it marks it read, here as in the service (AC-25). */
export function useChat(chatId: string | undefined) {
  const client = useQueryClient();
  return useQuery({
    queryKey: keys.chat(chatId ?? ""),
    enabled: chatId !== undefined,
    queryFn: async () => {
      const chat = await getJson<OpenChat>(`/api/chats/${encodeURIComponent(chatId ?? "")}`);
      client.setQueryData<Chat[]>(keys.chats, (chats) =>
        chats?.map((c) => (c.id === chat.id ? { ...c, unread: false } : c)),
      );
      return chat;
    },
  });
}

export function useProfile() {
  return useQuery({ queryKey: keys.profile, queryFn: () => getJson<Profile>("/api/profile") });
}

export function useTimeZones() {
  return useQuery({
    queryKey: keys.timeZones,
    queryFn: () => getJson<TimeZone[]>("/api/time-zones"),
  });
}

/** Saves the whole form; answers the profile as stored (`A1-settings` AC-5). */
export function useSaveProfile() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (profile: Profile): Promise<Profile> =>
      (await request("/api/profile", { method: "PUT", body: profile })).json(),
    onSuccess: (saved) => client.setQueryData(keys.profile, saved),
  });
}

export function useModels() {
  return useQuery({ queryKey: keys.models, queryFn: () => getJson<Models>("/api/models") });
}

/** Saves the composer's choice, shown at once (`A1-settings` AC-23). */
export function useSaveModelChoice() {
  const client = useQueryClient();
  return useMutation({
    scope: { id: "model-choice" }, // one at a time, so the last choice is the one kept
    mutationFn: async (choice: ModelChoice) => {
      await request("/api/model-choice", { method: "PUT", body: choice });
    },
    onMutate: async (choice) => {
      await client.cancelQueries({ queryKey: keys.models }); // a read begun before is stale
      client.setQueryData<Models>(keys.models, (data) => data && { ...data, choice });
    },
    // The service holds what it held: read it again.
    onError: () => client.invalidateQueries({ queryKey: keys.models }),
  });
}

/** Stops waiting on one mark, not on its jobs (`A1-autonomous-analysis` AC-28). The chat is read
 * again whatever the answer: the mark may have ended already. */
export function useStopMark(chatId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (markId: string) => {
      await request(
        `/api/chats/${encodeURIComponent(chatId)}/marks/${encodeURIComponent(markId)}/stop`,
        { method: "POST" },
      );
    },
    onSettled: () => client.invalidateQueries({ queryKey: keys.chat(chatId) }),
  });
}

/** `undefined` when `promise` has not answered in time. */
const within = <T>(ms: number, promise: Promise<T>): Promise<T | undefined> =>
  Promise.race([promise, new Promise<undefined>((done) => setTimeout(done, ms))]);

/** This browser's push subscription, without waiting for a worker: none is registered under
 * `npm run dev` or after a failed registration. */
async function browserSubscription(): Promise<PushSubscription | null> {
  if (!("serviceWorker" in navigator)) return null;
  const registration = await navigator.serviceWorker.getRegistration();
  return (await registration?.pushManager.getSubscription()) ?? null;
}

export const pushSupported = () =>
  "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** The active worker, which may never come: `ready` alone would hang. */
const readyWorker = () => within(3000, navigator.serviceWorker.ready);

const base64url = (bytes: ArrayBuffer) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");

const fromBase64url = (text: string) =>
  Uint8Array.from(atob(text.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));

const underKey = (subscription: PushSubscription, publicKey: string) => {
  const key = subscription.options.applicationServerKey;
  return key !== null && base64url(key) === publicKey.replaceAll("=", "");
};

export type Push = {
  state: "on" | "off" | "blocked";
  /** The service's public key; empty while blocked. */
  publicKey: string;
};

/** This device's notifications (`A3-push` AC-7): on only while the service holds this browser's
 * subscription for the trader, under its current key. */
export function usePush() {
  return useQuery({
    queryKey: keys.push,
    enabled: pushSupported(),
    queryFn: async (): Promise<Push> => {
      if (Notification.permission === "denied") return { state: "blocked", publicKey: "" };
      const { public_key: publicKey } = await getJson<{ public_key: string }>("/api/push/key");
      const registration = await readyWorker();
      const subscription = await registration?.pushManager.getSubscription();
      if (!subscription || !underKey(subscription, publicKey)) return { state: "off", publicKey };
      const body = { endpoint: subscription.endpoint };
      const answer = await request("/api/push/subscription/state", { method: "POST", body });
      const { on } = (await answer.json()) as { on: boolean };
      return { state: on ? "on" : "off", publicKey };
    },
  });
}

/** Takes the permission already asked for: a browser asks only from the press itself. */
export function useTurnPushOn() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (permission: Promise<NotificationPermission>): Promise<Push["state"]> => {
      const granted = await permission;
      if (granted !== "granted") return granted === "denied" ? "blocked" : "off";
      const publicKey =
        client.getQueryData<Push>(keys.push)?.publicKey ||
        (await getJson<{ public_key: string }>("/api/push/key")).public_key;
      const registration = await readyWorker();
      if (!registration) throw new Error("no service worker");
      let subscription = await registration.pushManager.getSubscription();
      if (subscription && !underKey(subscription, publicKey)) {
        await subscription.unsubscribe();
        subscription = null;
      }
      subscription ??= await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: fromBase64url(publicKey),
      });
      const { endpoint, keys: subscriptionKeys } = subscription.toJSON();
      try {
        await request("/api/push/subscription", {
          method: "PUT",
          body: { endpoint, keys: subscriptionKeys },
        });
      } catch (error) {
        // A push service the service does not send to (AC-23).
        if (error instanceof ApiError && error.status === 422) await subscription.unsubscribe();
        throw error;
      }
      return "on";
    },
    onSuccess: (state) =>
      client.setQueryData<Push>(keys.push, (push) => ({ publicKey: "", ...push, state })),
  });
}

export function useTurnPushOff() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const subscription = await within(3000, browserSubscription());
      if (subscription === undefined) throw new Error("the browser did not answer");
      if (subscription === null) return;
      const body = { endpoint: subscription.endpoint };
      await request("/api/push/subscription", { method: "DELETE", body });
      await subscription.unsubscribe();
    },
    // Read again whatever the answer: the row shows what holds now. After a failure not waited
    // for: a browser that does not answer would hold the error line back.
    onSuccess: () => client.invalidateQueries({ queryKey: keys.push }),
    onError: () => void client.invalidateQueries({ queryKey: keys.push }),
  });
}
