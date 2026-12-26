// The open chat: its messages and the composer, on assistant-ui's primitives.

import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  MessagePrimitive,
  ThreadPrimitive,
  useAui,
  useAuiState,
} from "@assistant-ui/react";
import { ArrowUpIcon, SquareIcon } from "lucide-react";
import { createContext, type FormEvent, useContext } from "react";
import { Button } from "#components/ui/button";
import { clockIn } from "#lib/time";
import { useProfile } from "../../api/client";
import type { CardPart, MessageStatus, OpenChat } from "../../api/types";
import { Markdown } from "./Markdown";
import { ModelMenus } from "./ModelMenus";
import { StatusMark, Thinking, ToolCall } from "./parts";
import { ResultCard } from "./ResultCard";
import { refusal, useChatRuntime } from "./useChatRuntime";

/** The one reply that can be retried, and how. */
const Retry = createContext<{ id?: string; retry: (id: string) => void }>({ retry: () => {} });

function UserMessage() {
  return (
    <MessagePrimitive.Root
      data-role="user"
      className="max-w-[85%] self-end rounded-md bg-surface-2 px-3 py-2 break-words whitespace-pre-wrap"
    >
      <MessagePrimitive.Parts>
        {({ part }) => (part.type === "text" ? part.text : null)}
      </MessagePrimitive.Parts>
    </MessagePrimitive.Root>
  );
}

function AssistantMessage() {
  const id = useAuiState((s) => s.message.id);
  const status = useAuiState((s) => s.message.metadata.custom.status) as MessageStatus | undefined;
  const notice = useAuiState((s) => s.message.metadata.custom.notice) === true;
  const createdAt = useAuiState((s) => s.message.createdAt);
  const zone = useProfile().data?.time_zone;
  // A notice with a result card is a report-back: a message the assistant sends first.
  const reportBack = useAuiState(
    (s) => notice && s.message.content.some((p) => p.type === "data" && p.name === "card"),
  );
  const { id: retryId, retry } = useContext(Retry);
  const boxed = notice && !reportBack;
  return (
    <MessagePrimitive.Root
      data-role={notice ? "notice" : "assistant"}
      className={boxed ? "flex flex-col gap-2 rounded-md border px-3 py-2" : "flex flex-col gap-2"}
    >
      {boxed && <p className="text-muted-foreground">Notice</p>}
      {reportBack && (
        <p className="text-xs text-muted-foreground">
          Sent by the assistant{zone && ` · ${clockIn(createdAt.toISOString(), zone)}`}
        </p>
      )}
      <MessagePrimitive.Parts>
        {({ part }) => {
          if (part.type === "text") return <Markdown />;
          if (part.type === "reasoning") return <Thinking />;
          if (part.type === "tool-call") return <ToolCall {...part} />;
          if (part.type === "data" && part.name === "card")
            return <ResultCard card={part.data as CardPart} />;
          return null;
        }}
      </MessagePrimitive.Parts>
      {status && (
        <StatusMark status={status} onRetry={id === retryId ? () => retry(id) : undefined} />
      )}
    </MessagePrimitive.Root>
  );
}

type ComposerProps = {
  writing: boolean;
  notice: string | null;
  setNotice: (notice: string | null) => void;
  /** Stops the reply being written; absent until the service has taken the message. */
  onStop?: () => void;
};

function Composer({ writing, notice, setNotice, onStop }: ComposerProps) {
  const aui = useAui();

  // Before the primitive's own handler, which a prevented event skips.
  const onSubmit = (event: FormEvent) => {
    const reason = writing ? null : refusal(aui.composer().getState().text);
    if (writing || reason) event.preventDefault();
    setNotice(reason);
  };

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-2 p-3">
      {notice && (
        <p role="alert" className="rounded-md bg-error-bg px-3 py-1 text-error">
          {notice}
        </p>
      )}
      <ComposerPrimitive.Root
        onSubmit={onSubmit}
        className="flex flex-col gap-0.5 rounded-md border border-border-strong bg-surface p-1.5 focus-within:border-ring max-md:p-1"
      >
        <ComposerPrimitive.Input
          aria-label="Message"
          placeholder={writing ? "Writing a reply…" : "Message the assistant"}
          disabled={writing}
          rows={1}
          maxRows={8}
          className="w-full resize-none bg-transparent px-2 py-1 type-prose outline-none disabled:opacity-50 max-md:max-h-[calc(6lh+0.5rem)] max-md:text-base"
        />
        <div className="flex items-end gap-0.5">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-0.5">
            <ModelMenus />
          </div>
          {writing ? (
            <Button
              type="button"
              variant="outline"
              className="max-md:h-11"
              disabled={!onStop}
              onClick={onStop}
            >
              <SquareIcon aria-hidden="true" />
              Stop
            </Button>
          ) : (
            <Button type="submit" aria-label="Send" className="px-3 max-md:size-11">
              <ArrowUpIcon aria-hidden="true" />
              <span className="max-md:hidden">Send</span>
            </Button>
          )}
        </div>
      </ComposerPrimitive.Root>
    </div>
  );
}

type Props = {
  /** `undefined` for a chat that its first message creates. */
  chatId: string | undefined;
  chat: OpenChat | undefined;
};

export function Thread({ chatId, chat }: Props) {
  const thread = useChatRuntime(chatId, chat);
  const { replyId } = thread;
  return (
    <AssistantRuntimeProvider runtime={thread.runtime}>
      <Retry.Provider value={{ id: thread.retryId, retry: thread.retry }}>
        <ThreadPrimitive.Root className="flex min-h-0 w-full flex-1 flex-col">
          <ThreadPrimitive.Viewport className="min-h-0 flex-1 overflow-y-auto">
            <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col gap-4 p-4">
              {chatId === undefined && !thread.isRunning && (
                <p className="m-auto text-muted-foreground">Start a new chat.</p>
              )}
              <ThreadPrimitive.Messages>
                {({ message }) =>
                  message.role === "user" ? <UserMessage /> : <AssistantMessage />
                }
              </ThreadPrimitive.Messages>
            </div>
          </ThreadPrimitive.Viewport>
          <Composer
            writing={thread.isRunning}
            notice={thread.notice}
            setNotice={thread.setNotice}
            onStop={replyId && !thread.stopping ? () => thread.stop(replyId) : undefined}
          />
        </ThreadPrimitive.Root>
      </Retry.Provider>
    </AssistantRuntimeProvider>
  );
}
