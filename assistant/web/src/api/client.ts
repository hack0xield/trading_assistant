// The REST calls and the queries over them. Server state lives in TanStack Query.

import {
  MutationCache,
  QueryCache,
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { Chat, Me, OpenChat } from "./types";

export class ApiError extends Error {
  readonly status: number;
  /** The service's `{"code": …}`, empty when the answer has none. */
  readonly code: string;

  constructor(status: number, code: string) {
    super(`HTTP ${status} ${code}`.trim());
    this.status = status;
    this.code = code;
  }
}

export async function request(path: string, init?: { method: "POST"; body?: unknown }) {
  const response = init
    ? await fetch(path, {
        method: init.method,
        headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
        body: init.body === undefined ? undefined : JSON.stringify(init.body),
      })
    : await fetch(path);
  if (!response.ok) {
    const answer: { code?: unknown } = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof answer?.code === "string" ? answer.code : "");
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
};

/** Forgets the session and every chat of it (AC-4): the guard then shows the login page. */
export function endSession(client: QueryClient) {
  client.setQueryData(keys.me, null);
  client.removeQueries({ queryKey: keys.chats });
  client.removeQueries({ queryKey: keys.openChats });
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
