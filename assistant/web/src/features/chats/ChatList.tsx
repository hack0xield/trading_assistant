import { PlusIcon } from "lucide-react";
import { Link } from "react-router";
import { Button, buttonVariants } from "#components/ui/button";
import { Skeleton } from "#components/ui/skeleton";
import { cn } from "#lib/utils";
import { useChats } from "../../api/client";

type Props = {
  /** The open chat, if one is. */
  chatId: string | undefined;
  /** A chat or "New chat" was chosen. */
  onSelect?: () => void;
};

export function ChatList({ chatId, onSelect }: Props) {
  const chats = useChats();
  return (
    <nav aria-label="Chats" className="flex min-h-0 flex-1 flex-col gap-2 p-2">
      <Link
        to="/chats"
        onClick={onSelect}
        className={cn(buttonVariants({ variant: "outline" }), "max-md:h-11")}
      >
        <PlusIcon aria-hidden="true" />
        New chat
      </Link>
      {chats.isPending && (
        <div aria-busy="true" className="flex flex-col gap-1">
          <Skeleton className="h-8" />
          <Skeleton className="h-8" />
          <Skeleton className="h-8" />
        </div>
      )}
      {chats.isError && !chats.data && (
        <div role="alert" className="flex flex-col gap-2 rounded-md bg-error-bg p-3 text-error">
          <p>Could not load the chats.</p>
          <Button variant="outline" className="max-md:h-11" onClick={() => void chats.refetch()}>
            Retry
          </Button>
        </div>
      )}
      {chats.data?.length === 0 && <p className="px-2 text-muted-foreground">No chats yet.</p>}
      <ul className="flex min-h-0 flex-col gap-0.5 overflow-y-auto">
        {chats.data?.map((chat) => (
          <li key={chat.id}>
            <Link
              to={`/chats/${encodeURIComponent(chat.id)}`}
              onClick={onSelect}
              aria-current={chat.id === chatId ? "page" : undefined}
              className={cn(
                "flex min-h-8 items-center gap-2 rounded-md px-2 py-1 hover:bg-surface-2 max-md:min-h-11",
                chat.id === chatId && "bg-surface-2",
                chat.unread && "font-semibold",
              )}
            >
              <span className="min-w-0 flex-1 truncate">{chat.title}</span>
              {chat.unread && (
                <>
                  <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-primary" />
                  <span className="sr-only"> (unread)</span>
                </>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
