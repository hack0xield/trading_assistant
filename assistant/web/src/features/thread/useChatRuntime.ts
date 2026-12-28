// The open chat as an assistant-ui thread: the history from the query cache, the reply being
// written from its stream, and sending, stopping and retrying over the API.

import {
  type AppendMessage,
  MessageNotSentError,
  type ThreadMessageLike,
  useExternalStoreRuntime,
} from "@assistant-ui/react";
import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { ApiError, keys, request } from "../../api/client";
import { useReplyStream } from "../../api/stream";
import type { BudgetFields, Chat, Message, Models, OpenChat, Part } from "../../api/types";

export const MAX_TEXT = 20_000; // characters of one message (AC-21)
/** The one notice that is a warning: the send or retry was refused (AC-47). */
export const IN_PROGRESS =
  "A reply is still being written in this chat, maybe in another tab. Send again when it ends.";

/** Characters are code points, as the service counts them. */
export const characters = (text: string) => [...text].length;

function explain(error: unknown, otherwise: string): string {
  const code = error instanceof ApiError ? error.code : "";
  if (code === "reply_in_progress") return IN_PROGRESS;
  if (code === "empty") return "Write a message first.";
  if (code === "too_long") return "The message is too long: the limit is 20,000 characters.";
  if (code === "not_offered")
    return "That model or effort is no longer offered. Check the menu and try again.";
  return otherwise;
}

/** The parts in the order a reply shows them: its cards after the activity rows and before the
 * text that follows them (`DESIGN.md` Thread). A summary's marker does not move them. */
function ordered<T extends Part>(parts: T[]): T[] {
  const cards = parts.filter((part) => part.type === "card");
  const others = parts.filter((part) => part.type !== "card");
  const at = others.findLastIndex((part) => part.type !== "text" && part.type !== "compaction") + 1;
  return [...others.slice(0, at), ...cards, ...others.slice(at)];
}

function convert(message: Message): ThreadMessageLike {
  return {
    id: message.id,
    role: message.role === "user" ? "user" : "assistant",
    createdAt: new Date(message.created_at),
    content: ordered(message.parts.filter((part) => part.type !== "budget")).map((part) => {
      if (part.type === "compaction") return { type: "data-compaction", data: part };
      if (part.type === "card") return { type: "data-card", data: part };
      if (part.type === "code") return { type: "data-code", data: part };
      if (part.type === "wake") return { type: "data-wake", data: part };
      if (part.type === "review") return { type: "data-review", data: part };
      if (part.type === "mark_notice") return { type: "data-mark_notice", data: part };
      if (part.type === "text") return { type: "text", text: part.text };
      if (part.type === "thinking") return { type: "reasoning", text: part.text };
      return {
        type: "tool-call",
        toolCallId: part.id,
        toolName: part.name,
        argsText: JSON.stringify(part.args, null, 2),
        result: part.status === "running" ? undefined : part.result,
        isError: part.status === "failed",
      };
    }),
    ...(message.role !== "user" && {
      status:
        message.status === "writing" ? { type: "running" } : { type: "complete", reason: "stop" },
    }),
    metadata: {
      custom: {
        status: message.status,
        notice: message.role === "notice",
        wokeUp: message.parts[0]?.type === "wake",
        review: message.parts[0]?.type === "review",
        // Shown under the reply, or as the notice itself, not among its parts.
        budget: message.parts.find((part) => part.type === "budget") ?? null,
      },
    },
  };
}

const writingReply = (chatId: string, id: string): Message => ({
  id,
  chat_id: chatId,
  role: "assistant",
  parts: [],
  status: "writing",
  created_at: new Date().toISOString(),
});

/** Adds to the cached chat what an answer says it now holds; `without` is a replaced reply. */
async function addToChat(client: QueryClient, chatId: string, added: Message[], without?: string) {
  const key = keys.chat(chatId);
  await client.cancelQueries({ queryKey: key }); // a read begun before the change is stale
  client.setQueryData<OpenChat>(key, (chat) => {
    if (!chat) return chat;
    const messages = chat.messages.filter((m) => m.id !== without);
    const known = new Set(messages.map((m) => m.id));
    return { ...chat, messages: [...messages, ...added.filter((m) => !known.has(m.id))] };
  });
  void client.invalidateQueries({ queryKey: key });
}

type NewChat = { chat: Chat; message: Message; reply_id: string };
type Sent = { message: Message; reply_id: string };

export function useChatRuntime(chatId: string | undefined, chat: OpenChat | undefined) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [notice, setNotice] = useState<string | BudgetFields | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const history = chat?.messages;
  const writing = history?.findLast((m) => m.role === "assistant" && m.status === "writing");
  const onEnd = useCallback(() => {
    setNotice((n) => (n === IN_PROGRESS ? null : n));
    // The reply may have changed the profile, and with it the zone of the times shown (AC-14).
    void client.invalidateQueries({ queryKey: keys.profile });
  }, [client]);
  const live = useReplyStream(chatId, writing?.id, onEnd);
  const messages = useMemo(
    () => history?.map((m) => (m.id === live?.id && m.status === "writing" ? live : m)) ?? [],
    [history, live],
  );
  // Only the chat's last reply can be retried (AC-46); notices after it don't count. A review
  // reply never can (`A2-discipline` AC-34).
  const last = messages.findLast((m) => m.role === "assistant");
  const retryId =
    last &&
    last.parts[0]?.type !== "review" &&
    (last.status === "failed" || last.status === "interrupted")
      ? last.id
      : undefined;

  // The composer's model and effort at this moment (AC-22); before the menus are read there is
  // none, and the service uses the saved choice.
  const choice = () => client.getQueryData<Models>(keys.models)?.choice;

  const fail = (error: unknown, otherwise: string) => {
    if (error instanceof ApiError && error.code === "not_offered")
      void client.invalidateQueries({ queryKey: keys.models });
    setNotice(
      error instanceof ApiError && error.code === "budget_used_up"
        ? (error.body as BudgetFields)
        : explain(error, otherwise),
    );
    // The chat here may be behind: another tab, or a reply that has ended.
    if (chatId !== undefined) void client.invalidateQueries({ queryKey: keys.chat(chatId) });
  };

  const send = useMutation({
    mutationFn: async (text: string) => {
      if (chatId !== undefined) {
        const response = await request(`/api/chats/${encodeURIComponent(chatId)}/messages`, {
          method: "POST",
          body: { text, ...choice() },
        });
        const sent: Sent = await response.json();
        await addToChat(client, chatId, [sent.message, writingReply(chatId, sent.reply_id)]);
        return;
      }
      const response = await request("/api/chats", {
        method: "POST",
        body: { text, ...choice() },
      });
      const sent: NewChat = await response.json();
      const { id, title } = sent.chat;
      client.setQueryData<Chat[]>(keys.chats, (chats) =>
        chats && !chats.some((c) => c.id === id) ? [sent.chat, ...chats] : chats,
      );
      client.setQueryData<OpenChat>(keys.chat(id), {
        id,
        title,
        messages: [sent.message, writingReply(id, sent.reply_id)],
        marks: [],
      });
      if (mounted.current) await navigate(`/chats/${encodeURIComponent(id)}`);
    },
  });

  const stop = useMutation({
    mutationFn: async (replyId: string) => {
      await request(
        `/api/chats/${encodeURIComponent(chatId ?? "")}/replies/${encodeURIComponent(replyId)}/stop`,
        { method: "POST" },
      );
    },
    onSuccess: () => setNotice(null),
    onError: (error) => fail(error, "Could not stop the reply. Try again."),
  });

  const retry = useMutation({
    mutationFn: async (replyId: string) => {
      const id = chatId ?? "";
      const response = await request(
        `/api/chats/${encodeURIComponent(id)}/replies/${encodeURIComponent(replyId)}/retry`,
        { method: "POST", body: choice() },
      );
      const { reply_id }: { reply_id: string } = await response.json();
      await addToChat(client, id, [writingReply(id, reply_id)], replyId);
    },
    onMutate: () => setNotice(null),
    onError: (error) => fail(error, "Could not retry. Try again."),
  });

  const onNew = async (message: AppendMessage) => {
    const text = message.content.map((part) => (part.type === "text" ? part.text : "")).join("");
    setNotice(null);
    try {
      await send.mutateAsync(text);
    } catch (error) {
      fail(error, "Could not send the message. Try again.");
      throw new MessageNotSentError(); // the text goes back into the composer
    }
  };

  const isRunning = writing !== undefined || send.isPending;
  const runtime = useExternalStoreRuntime({
    messages,
    convertMessage: convert,
    isRunning,
    onNew,
  });

  return {
    runtime,
    notice,
    isRunning,
    replyId: writing?.id,
    stopping: stop.isPending,
    stop: (replyId: string) => stop.mutate(replyId),
    retryId,
    retry: (replyId: string) => {
      if (!retry.isPending) retry.mutate(replyId);
    },
  };
}
