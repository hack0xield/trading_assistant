// The chat app's frame: the list beside the thread, and below 768 px a panel over it (AC-39).

import { useQueryClient } from "@tanstack/react-query";
import { MenuIcon, XIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { useParams } from "react-router";
import { Button } from "#components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "#components/ui/sheet";
import { ApiError, keys, useChat, useChats, useLogout, useMe } from "../../api/client";
import { type StreamState, useTraderEvents } from "../../api/events";
import { Thread } from "../thread/Thread";
import { ChatList } from "./ChatList";

function Account({ stream }: { stream: StreamState }) {
  const me = useMe();
  const logout = useLogout();
  return (
    <div className="flex flex-col gap-2 border-t p-2">
      {stream === "reconnecting" && (
        <p role="status" className="rounded-md bg-warning-bg px-2 py-1 text-warning">
          ⚠ Disconnected, reconnecting…
        </p>
      )}
      {logout.isError && (
        <p role="alert" className="rounded-md bg-error-bg px-2 py-1 text-error">
          Could not log out. Try again.
        </p>
      )}
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate px-2 text-muted-foreground">
          {me.data?.trader_id}
        </span>
        <Button
          variant="ghost"
          className="max-md:h-11"
          disabled={logout.isPending}
          onClick={() => logout.mutate()}
        >
          Log out
        </Button>
      </div>
    </div>
  );
}

/** The open chat's thread; without an ID, the new chat's. */
function ThreadSlot({ chatId }: { chatId: string | undefined }) {
  const chat = useChat(chatId);
  const missing = chat.error instanceof ApiError && chat.error.status === 404;
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col">
      {chat.data && (
        <h2 className="border-b px-4 py-2 text-base font-semibold break-words max-md:sr-only">
          {chat.data.title}
        </h2>
      )}
      {chat.isError && !chat.data && (
        <p role="alert" className="m-auto p-4">
          {missing ? "This chat was not found." : "Could not load the chat."}
        </p>
      )}
      {(chatId === undefined || chat.data) && (
        <Thread key={chatId ?? "new"} chatId={chatId} chat={chat.data} />
      )}
    </main>
  );
}

export function ChatLayout() {
  const { chatId } = useParams();
  const [listOpen, setListOpen] = useState(false);
  const stream = useTraderEvents();
  const client = useQueryClient();
  const open = useChats().data?.find((chat) => chat.id === chatId);

  // A notice in the open chat marks it unread: reading it again clears that (AC-25).
  useEffect(() => {
    if (chatId !== undefined && open?.unread) {
      void client.invalidateQueries({ queryKey: keys.chat(chatId) });
    }
  }, [client, chatId, open?.unread]);

  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <aside className="hidden w-65 shrink-0 flex-col border-r bg-surface md:flex">
        <h1 className="px-4 pt-3 pb-1 text-base font-semibold">Trading Assistant</h1>
        <ChatList chatId={chatId} />
        <Account stream={stream} />
      </aside>
      <header className="flex h-12 shrink-0 items-center gap-2 border-b bg-surface px-2 md:hidden">
        <Sheet open={listOpen} onOpenChange={setListOpen}>
          <SheetTrigger render={<Button variant="ghost" className="size-11" />}>
            <MenuIcon aria-hidden="true" />
            <span className="sr-only">Chat list</span>
          </SheetTrigger>
          <SheetContent side="left" showCloseButton={false} className="gap-0 md:hidden">
            <div className="flex items-center gap-2 pr-2 pl-4">
              <SheetTitle className="flex-1">Trading Assistant</SheetTitle>
              <Button variant="ghost" className="size-11" onClick={() => setListOpen(false)}>
                <XIcon aria-hidden="true" />
                <span className="sr-only">Close</span>
              </Button>
            </div>
            <ChatList chatId={chatId} onSelect={() => setListOpen(false)} />
            <Account stream={stream} />
          </SheetContent>
        </Sheet>
        <span className="min-w-0 flex-1 truncate font-semibold">
          {open?.title ?? "Trading Assistant"}
        </span>
        {stream === "reconnecting" && (
          <span className="shrink-0 text-warning">⚠ Reconnecting…</span>
        )}
      </header>
      <ThreadSlot chatId={chatId} />
    </div>
  );
}
