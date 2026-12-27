// The stream of one reply being written, `…/replies/{reply_id}/stream`: a snapshot of the reply,
// then its events up to `end`. It may close without `end`, when the service stops, so a closed or
// silent stream opens again and the new snapshot replaces what was shown.

import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { keys } from "./client";
import { RETRY_MS, SILENCE_MS } from "./events";
import type { CardPart, CodePart, Message, MessageStatus, OpenChat, Part } from "./types";

type ReplyFrame =
  | { type: "snapshot"; message: Message }
  | { type: "text"; delta: string }
  | { type: "thinking"; text: string }
  | Extract<Part, { type: "tool" }>
  // a code run as it is now
  | CodePart
  | { type: "cards"; cards: CardPart[] }
  // where the turn after a summary starts (`A1-runtime-limits` AC-15)
  | { type: "compaction"; index: number; at: string }
  // `rounds` only on a `limit` end (`A1-chat-restyle` AC-19)
  | { type: "end"; status: MessageStatus; rounds?: number };

function applyFrame(reply: Message, frame: Exclude<ReplyFrame, { type: "snapshot" }>): Message {
  if (frame.type === "cards") {
    const others = reply.parts.filter((part) => part.type !== "card");
    return { ...reply, parts: [...others, ...frame.cards] };
  }
  const parts: Part[] = [...reply.parts];
  if (frame.type === "text") {
    const last = parts.at(-1);
    if (last?.type === "text")
      parts[parts.length - 1] = { type: "text", text: last.text + frame.delta };
    else parts.push({ type: "text", text: frame.delta });
  } else if (frame.type === "thinking") {
    parts.push({ type: "thinking", text: frame.text });
  } else if (frame.type === "compaction") {
    parts.splice(frame.index, 0, { type: "compaction", at: frame.at });
  } else if (frame.type === "tool" || frame.type === "code") {
    const at = parts.findIndex((part) => part.type === frame.type && part.id === frame.id);
    if (at < 0) parts.push(frame);
    else parts[at] = frame;
  } else {
    return { ...reply, status: frame.status, rounds: frame.rounds ?? null };
  }
  return { ...reply, parts };
}

/** Puts the ended reply into its chat, then reads the chat as the service stored it. */
function settle(client: QueryClient, reply: Message) {
  const key = keys.chat(reply.chat_id);
  client.setQueryData<OpenChat>(key, (chat) =>
    chat ? { ...chat, messages: chat.messages.map((m) => (m.id === reply.id ? reply : m)) } : chat,
  );
  void client.invalidateQueries({ queryKey: key });
}

function follow(
  client: QueryClient,
  chatId: string,
  replyId: string,
  onReply: (reply: Message) => void,
  onEnd: () => void,
): () => void {
  const url = `/api/chats/${encodeURIComponent(chatId)}/replies/${encodeURIComponent(replyId)}/stream`;
  let source: EventSource;
  let reply: Message | undefined;
  let silence: ReturnType<typeof setTimeout> | undefined;
  let retry: ReturnType<typeof setTimeout> | undefined;

  const stop = () => {
    clearTimeout(silence);
    clearTimeout(retry);
    source.close();
  };

  const heard = () => {
    clearTimeout(silence);
    silence = setTimeout(() => {
      stop();
      connect();
    }, SILENCE_MS);
  };

  const connect = () => {
    source = new EventSource(url);
    heard();
    source.addEventListener("ping", heard);
    source.onmessage = (message) => {
      heard();
      const frame: ReplyFrame = JSON.parse(message.data);
      if (frame.type === "snapshot") reply = frame.message;
      else if (reply) reply = applyFrame(reply, frame);
      if (!reply) return;
      onReply(reply);
      if (frame.type !== "end") return;
      stop();
      settle(client, reply);
      onEnd();
    };
    source.onerror = () => {
      stop();
      // The reply may have ended, been replaced, or the session be over: the chat tells.
      void client.invalidateQueries({ queryKey: keys.chat(chatId) });
      retry = setTimeout(connect, RETRY_MS);
    };
  };

  connect();
  return stop;
}

/** The reply `replyId` as streamed so far; `undefined` until its snapshot arrives. */
export function useReplyStream(
  chatId: string | undefined,
  replyId: string | undefined,
  onEnd: () => void,
): Message | undefined {
  const client = useQueryClient();
  const [reply, setReply] = useState<Message>();
  useEffect(() => {
    if (chatId === undefined || replyId === undefined) return;
    return follow(client, chatId, replyId, setReply, onEnd);
  }, [client, chatId, replyId, onEnd]);
  return reply?.id === replyId ? reply : undefined;
}
