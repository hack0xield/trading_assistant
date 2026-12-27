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

export async function request(path: string, init?: { method: "POST" | "PUT"; body?: unknown }) {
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
};

/** Forgets the session and every chat of it (AC-4): the guard then shows the login page. */
export function endSession(client: QueryClient) {
  client.setQueryData(keys.me, null);
  client.removeQueries({ queryKey: keys.chats });
  client.removeQueries({ queryKey: keys.openChats });
  client.removeQueries({ queryKey: keys.profile });
  client.removeQueries({ queryKey: keys.models });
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
    mutationFn: async () => {
      await request("/api/logout", { method: "POST" });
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
