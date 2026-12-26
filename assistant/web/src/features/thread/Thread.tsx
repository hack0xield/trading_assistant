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
import type { CardPart, MessageStatus, OpenChat } from "../../api/types";
import { Markdown } from "./Markdown";
import { StatusMark, Thinking, ToolCall } from "./parts";
import { clock, ResultCard } from "./ResultCard";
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
          Sent by the assistant · {clock(createdAt.toISOString())}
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
      <ComposerPrimitive.Root onSubmit={onSubmit} className="flex items-end gap-2">
        <ComposerPrimitive.Input
          aria-label="Message"
          placeholder={writing ? "Writing a reply…" : "Message the assistant"}
          disabled={writing}
          rows={1}
          maxRows={8}
          className="min-w-0 flex-1 resize-none rounded-md border border-input bg-surface px-3 py-2 outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50 max-md:min-h-11 max-md:text-base"
        />
        {writing ? (
          <Button
            type="button"
            variant="outline"
            className="h-9 max-md:h-11"
            disabled={!onStop}
            onClick={onStop}
          >
            <SquareIcon aria-hidden="true" />
            Stop
          </Button>
        ) : (
          <Button type="submit" className="h-9 max-md:h-11">
            <ArrowUpIcon aria-hidden="true" />
            Send
          </Button>
        )}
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
