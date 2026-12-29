// The chat app's frame: the list beside the thread, and below 768 px a panel over it (AC-39).

import { useQueryClient } from "@tanstack/react-query";
import { MenuIcon, XIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { Strip } from "#components/Strip";
import { Button, buttonVariants } from "#components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "#components/ui/sheet";
import { Skeleton } from "#components/ui/skeleton";
import { offsetIn } from "#lib/time";
import { cn } from "#lib/utils";
import {
  ApiError,
  keys,
  loadFailure,
  useChat,
  useChats,
  useLogout,
  useMe,
  useProfile,
} from "../../api/client";
import { type StreamState, useTraderEvents } from "../../api/events";
import { SettingsPage } from "../settings/SettingsPage";
import { Thread } from "../thread/Thread";
import { ChatList } from "./ChatList";

type AccountProps = {
  stream: StreamState;
  /** The Settings page is the one open. */
  settings: boolean;
  /** Settings was chosen. */
  onSelect?: () => void;
};

function Account({ stream, settings, onSelect }: AccountProps) {
  const me = useMe();
  const logout = useLogout();
  return (
    <div className="flex shrink-0 flex-col gap-2 border-t p-2">
      {stream === "reconnecting" && (
        <div role="status">
          <Strip tone="warning" glyph="⚠">
            Disconnected, reconnecting…
          </Strip>
        </div>
      )}
      {logout.isError && (
        <div role="alert">
          <Strip tone="error" glyph="✕">
            Could not log out. Try again.
          </Strip>
        </div>
      )}
      <div className="flex items-center gap-1">
        <span className="min-w-0 flex-1 truncate px-2 text-muted-foreground">
          {me.data?.trader_id}
        </span>
        <Link
          to="/settings"
          onClick={onSelect}
          aria-current={settings ? "page" : undefined}
          className={cn(
            buttonVariants({ variant: "ghost" }),
            "max-md:px-3",
            settings && "bg-surface-2",
          )}
        >
          Settings
        </Link>
        <Button
          variant="ghost"
          className="max-md:px-3"
          disabled={logout.isPending}
          onClick={() => logout.mutate()}
        >
          Log out
        </Button>
      </div>
    </div>
  );
}

/** A trader message and reply lines, in the shape of a chat that is loading. */
function ChatSkeleton() {
  return (
    <div aria-busy="true" className="mx-auto flex w-full max-w-180 flex-col gap-3 py-6 max-md:px-3">
      <Skeleton className="h-10 w-[55%] self-end" />
      <Skeleton className="h-3.5 w-[30%]" />
      <Skeleton className="h-3.5 w-[95%]" />
      <Skeleton className="h-3.5 w-[88%]" />
      <Skeleton className="h-3.5 w-[60%]" />
    </div>
  );
}

/** The same page for a chat that does not exist and for another trader's (`A0-runtime` AC-12). */
function ChatNotFound({ onOpenList }: { onOpenList: () => void }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-2 p-5 text-center">
      <h2 className="type-title text-balance">This chat was not found</h2>
      <p className="text-muted-foreground">The link may be wrong or cut off.</p>
      <Link
        to="/chats"
        onClick={() => {
          // Below 768 px the list is in the sheet; above it, the sidebar already shows it.
          if (window.matchMedia?.("(max-width: 767px)").matches) onOpenList();
        }}
        className={cn(buttonVariants({ variant: "outline" }), "mt-1")}
      >
        Open your chats
      </Link>
    </div>
  );
}

/** The open chat's thread; without an ID, the new chat's. */
function ThreadSlot({
  chatId,
  onOpenList,
}: {
  chatId: string | undefined;
  onOpenList: () => void;
}) {
  const chat = useChat(chatId);
  const missing = chat.error instanceof ApiError && chat.error.status === 404;
  const zone = useProfile().data?.time_zone;
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col bg-surface">
      {(chatId === undefined || chat.data) && (
        // On phones the header above holds the title, so this bar keeps only the times line,
        // as a quiet caption under it (AC-14).
        <div
          className={cn(
            "flex h-12 shrink-0 items-center justify-end gap-4 border-b px-6",
            "max-md:h-auto max-md:justify-start max-md:border-b-0 max-md:px-3 max-md:pt-1",
            !zone && "max-md:sr-only",
          )}
        >
          {chat.data && (
            <h2
              title={chat.data.title}
              className="min-w-0 flex-1 truncate text-sm font-semibold max-md:sr-only"
            >
              {chat.data.title}
            </h2>
          )}
          {zone && (
            <span className="shrink-0 type-caption text-muted-foreground">
              Times in {zone} (UTC{offsetIn(zone, new Date())})
            </span>
          )}
        </div>
      )}
      {chatId !== undefined && chat.isPending && <ChatSkeleton />}
      {chat.isError &&
        !chat.data &&
        (missing ? (
          <ChatNotFound onOpenList={onOpenList} />
        ) : (
          <div role="alert" className="mx-auto w-full max-w-180 py-5 max-md:px-3">
            <Strip
              tone="error"
              glyph="✕"
              action={
                <Button variant="outline" onClick={() => void chat.refetch()}>
                  Retry
                </Button>
              }
            >
              {loadFailure(chat.error, "Could not load the chat")}
            </Strip>
          </div>
        ))}
      {(chatId === undefined || chat.data) && (
        <Thread key={chatId ?? "new"} chatId={chatId} chat={chat.data} />
      )}
    </main>
  );
}

/** `settings` puts the Settings page where the thread is (`A1-settings` AC-3). */
export function ChatLayout({ settings = false }: { settings?: boolean }) {
  const { chatId } = useParams();
  const { key } = useLocation();
  const [listOpen, setListOpen] = useState(false);
  // Any move to a chat closes the panel, a tapped notification's too (`A3-push` AC-15). A move to
  // `/chats` does not: the not-found page opens the panel there.
  const [seenKey, setSeenKey] = useState(key);
  if (key !== seenKey) {
    setSeenKey(key);
    if (chatId !== undefined) setListOpen(false);
  }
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
      <aside className="hidden w-65 shrink-0 flex-col border-r bg-background md:flex">
        <h1 className="flex h-12 shrink-0 items-center border-b px-4 text-sm font-semibold">
          Trading Assistant
        </h1>
        <ChatList chatId={chatId} />
        <Account stream={stream} settings={settings} />
      </aside>
      {/* The Settings page brings its own top bar. */}
      {!settings && (
        <header className="flex h-12 shrink-0 items-center gap-1 border-b bg-surface pr-3 pl-1 md:hidden">
          <Sheet open={listOpen} onOpenChange={setListOpen}>
            <SheetTrigger render={<Button variant="ghost" className="size-11" />}>
              <MenuIcon aria-hidden="true" className="size-4.5" />
              <span className="sr-only">Chat list</span>
            </SheetTrigger>
            <SheetContent
              side="left"
              showCloseButton={false}
              className="gap-0 bg-background text-[15px] leading-[1.4] data-[side=left]:w-80 data-[side=left]:border-r-0 md:hidden"
            >
              <div className="flex h-12 shrink-0 items-center gap-2 border-b pr-1 pl-4">
                <SheetTitle className="flex-1 text-[15px] font-semibold">
                  Trading Assistant
                </SheetTitle>
                <Button variant="ghost" className="size-11" onClick={() => setListOpen(false)}>
                  <XIcon aria-hidden="true" />
                  <span className="sr-only">Close</span>
                </Button>
              </div>
              <ChatList chatId={chatId} onSelect={() => setListOpen(false)} />
              <Account stream={stream} settings={settings} onSelect={() => setListOpen(false)} />
            </SheetContent>
          </Sheet>
          <span title={open?.title} className="min-w-0 flex-1 truncate text-[15px] font-semibold">
            {open?.title ?? "Trading Assistant"}
          </span>
          {stream === "reconnecting" && (
            <span
              role="status"
              className="shrink-0 rounded-md bg-warning-bg px-2 py-0.5 text-sm text-warning"
            >
              ⚠ Reconnecting
            </span>
          )}
        </header>
      )}
      {settings ? (
        <SettingsPage reconnecting={stream === "reconnecting"} />
      ) : (
        <ThreadSlot chatId={chatId} onOpenList={() => setListOpen(true)} />
      )}
    </div>
  );
}
