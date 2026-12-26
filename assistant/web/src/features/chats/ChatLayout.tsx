// The chat app's frame: the list beside the thread, and below 768 px a panel over it (AC-39).

import { useQueryClient } from "@tanstack/react-query";
import { MenuIcon, XIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { Button, buttonVariants } from "#components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "#components/ui/sheet";
import { offsetIn } from "#lib/time";
import { cn } from "#lib/utils";
import { ApiError, keys, useChat, useChats, useLogout, useMe, useProfile } from "../../api/client";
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
            "max-md:h-11",
            settings && "bg-surface-2",
          )}
        >
          Settings
        </Link>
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
  const zone = useProfile().data?.time_zone;
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col">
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
            <h2 className="min-w-0 flex-1 truncate text-sm font-semibold max-md:sr-only">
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

/** `settings` puts the Settings page where the thread is (`A1-settings` AC-3). */
export function ChatLayout({ settings = false }: { settings?: boolean }) {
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
        <Account stream={stream} settings={settings} />
      </aside>
      {/* The Settings page brings its own top bar. */}
      {!settings && (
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
              <Account stream={stream} settings={settings} onSelect={() => setListOpen(false)} />
            </SheetContent>
          </Sheet>
          <span className="min-w-0 flex-1 truncate font-semibold">
            {open?.title ?? "Trading Assistant"}
          </span>
          {stream === "reconnecting" && (
            <span className="shrink-0 text-warning">⚠ Reconnecting…</span>
          )}
        </header>
      )}
      {settings ? (
        <SettingsPage reconnecting={stream === "reconnecting"} />
      ) : (
        <ThreadSlot chatId={chatId} />
      )}
    </div>
  );
}
