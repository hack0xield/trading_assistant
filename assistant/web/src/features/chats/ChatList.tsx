import { PlusIcon } from "lucide-react";
import { Link } from "react-router";
import { Strip } from "#components/Strip";
import { Button, buttonVariants } from "#components/ui/button";
import { Skeleton } from "#components/ui/skeleton";
import { cn } from "#lib/utils";
import { loadFailure, useChats } from "../../api/client";

type Props = {
  /** The open chat, if one is. */
  chatId: string | undefined;
  /** A chat or "New chat" was chosen. */
  onSelect?: () => void;
};

export function ChatList({ chatId, onSelect }: Props) {
  const chats = useChats();
  return (
    <nav aria-label="Chats" className="flex min-h-0 flex-1 flex-col gap-2 px-2 py-3">
      <Link to="/chats" onClick={onSelect} className={cn(buttonVariants({ variant: "outline" }))}>
        <PlusIcon aria-hidden="true" className="size-3.5" />
        New chat
      </Link>
      {chats.isPending && (
        <div aria-busy="true" className="flex flex-col gap-2">
          <Skeleton className="h-7" />
          <Skeleton className="h-7 w-4/5" />
          <Skeleton className="h-7 w-9/10" />
          <Skeleton className="h-7 w-7/10" />
        </div>
      )}
      {chats.isError && !chats.data && (
        <div role="alert">
          <Strip
            tone="error"
            glyph="✕"
            action={
              <Button variant="outline" onClick={() => void chats.refetch()}>
                Retry
              </Button>
            }
          >
            {loadFailure(chats.error, "Could not load your chats")}
          </Strip>
        </div>
      )}
      {chats.data?.length === 0 && (
        <p className="px-2 text-muted-foreground">No chats yet. Start one with New chat.</p>
      )}
      {/* The padding keeps the list from clipping a row's focus outline (AC-33). */}
      <ul className="-m-1 flex min-h-0 flex-col gap-0.5 overflow-y-auto overscroll-contain p-1">
        {chats.data?.map((chat) => (
          <li key={chat.id}>
            <Link
              to={`/chats/${encodeURIComponent(chat.id)}`}
              onClick={onSelect}
              title={chat.title}
              aria-current={chat.id === chatId ? "page" : undefined}
              className={cn(
                "flex h-8 items-center gap-2 rounded-md px-2 hover:bg-surface-2 max-md:h-11 max-md:px-2.5",
                chat.id === chatId && "bg-surface-2 font-medium",
                chat.unread && "font-semibold",
              )}
            >
              <span className="min-w-0 flex-1 truncate">{chat.title}</span>
              {chat.unread && (
                <>
                  <span aria-hidden="true" className="shrink-0 text-[10px]">
                    ●
                  </span>
                  <span className="sr-only"> unread</span>
                </>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
