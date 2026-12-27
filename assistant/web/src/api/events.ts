// The trader's event stream, `/api/events`: one `EventSource`, its events written into the
// query cache. A connection that drops without a reset raises no error, so a dead one is found
// from the silence: the service pings every 15 s (skill `react-spa` rule 7).

import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { keys } from "./client";
import type { Chat, OpenChat, TraderEvent } from "./types";

export const SILENCE_MS = 40_000;
export const RETRY_MS = 5_000;

export type StreamState = "connecting" | "live" | "reconnecting";

function upsert<T extends { id: string }>(items: T[], item: T): T[] {
  return items.some((i) => i.id === item.id)
    ? items.map((i) => (i.id === item.id ? item : i))
    : [...items, item];
}

export function applyEvent(client: QueryClient, event: TraderEvent) {
  if (event.type === "chat") {
    client.setQueryData<Chat[]>(keys.chats, (chats) =>
      chats
        ? upsert(chats, event.chat).sort(
            (a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at),
          )
        : chats,
    );
  } else if (event.type === "message") {
    // A reply's message comes again with the same id when it ends.
    client.setQueryData<OpenChat>(keys.chat(event.chat_id), (chat) =>
      chat ? { ...chat, messages: upsert(chat.messages, event.message) } : chat,
    );
  } else if (event.type === "mark") {
    client.setQueryData<OpenChat>(keys.chat(event.chat_id), (chat) =>
      chat ? { ...chat, marks: upsert(chat.marks ?? [], event.mark) } : chat,
    );
  }
}

function watch(client: QueryClient, onState: (state: StreamState) => void): () => void {
  let source: EventSource;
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
      onState("reconnecting");
      stop();
      connect();
    }, SILENCE_MS);
  };

  const connect = () => {
    source = new EventSource("/api/events");
    heard();
    source.onopen = () => {
      heard();
      onState("live");
      // Whatever happened while there was no stream.
      void client.invalidateQueries({ queryKey: keys.chats });
      void client.invalidateQueries({ queryKey: keys.openChats });
    };
    source.addEventListener("ping", heard);
    source.onmessage = (frame) => {
      heard();
      applyEvent(client, JSON.parse(frame.data));
    };
    source.onerror = () => {
      onState("reconnecting");
      // The browser retries by itself, except after an answer that is no stream.
      if (source.readyState !== EventSource.CLOSED) return;
      clearTimeout(silence);
      void client.invalidateQueries({ queryKey: keys.me }); // it may be the session
      clearTimeout(retry);
      retry = setTimeout(connect, RETRY_MS);
    };
  };

  connect();
  return stop;
}

/** Keeps the stream open while the caller is mounted; returns its state. */
export function useTraderEvents(): StreamState {
  const client = useQueryClient();
  const [state, setState] = useState<StreamState>("connecting");
  useEffect(() => watch(client, setState), [client]);
  return state;
}
