// The open chat: its messages and the composer, on assistant-ui's primitives.

import {
  AssistantRuntimeProvider,
  MessagePrimitive,
  ThreadPrimitive,
  useAuiState,
} from "@assistant-ui/react";
import { createContext, useContext } from "react";
import { clockIn } from "#lib/time";
import { useProfile } from "../../api/client";
import type {
  BudgetPart,
  CardPart,
  CodePart,
  CompactionPart,
  Mark,
  MarkNoticePart,
  MessageStatus,
  OpenChat,
  WakePart,
} from "../../api/types";
import { CodeRun } from "./CodeRun";
import { Composer } from "./Composer";
import { Markdown } from "./Markdown";
import {
  BudgetNotice,
  CompactionMarker,
  MarkNotice,
  StatusMark,
  Thinking,
  ToolCall,
} from "./parts";
import { ResultCard } from "./ResultCard";
import { useChatRuntime } from "./useChatRuntime";
import { WaitingCue } from "./WaitingCue";
import { WakeUp } from "./WakeUp";

type Replies = {
  /** The one reply that can be retried, and how. */
  retryId?: string;
  retry: (id: string) => void;
  /** The tool rounds of the reply `id`, if it ended at their limit. */
  rounds: (id: string) => number | null | undefined;
  /** The open chat, and the marks the reply `id` made. */
  chatId: string;
  marks: (id: string) => Mark[];
};

const RepliesContext = createContext<Replies>({
  retry: () => {},
  rounds: () => null,
  chatId: "",
  marks: () => [],
});

function UserMessage() {
  return (
    <MessagePrimitive.Root
      data-role="user"
      className="max-w-[80%] self-end rounded-md bg-surface-2 px-3 py-2 type-prose wrap-anywhere whitespace-pre-wrap"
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
  const wokeUp = useAuiState((s) => s.message.metadata.custom.wokeUp) === true;
  const review = useAuiState((s) => s.message.metadata.custom.review) === true;
  const budget = useAuiState((s) => s.message.metadata.custom.budget) as BudgetPart | null;
  const markNotice = useAuiState((s) => {
    const part = s.message.parts.find((p) => p.type === "data" && p.name === "mark_notice");
    return part?.type === "data" ? (part.data as MarkNoticePart) : undefined;
  });
  const zone = useProfile().data?.time_zone;
  const { retryId, retry, rounds, chatId, marks } = useContext(RepliesContext);
  if (notice && budget)
    return (
      <MessagePrimitive.Root data-role="notice" className="min-w-0">
        <BudgetNotice budget={budget} at={createdAt.toISOString()} zone={zone} />
      </MessagePrimitive.Root>
    );
  if (notice && markNotice)
    return (
      <MessagePrimitive.Root data-role="notice" className="min-w-0">
        <MarkNotice notice={markNotice} at={createdAt.toISOString()} zone={zone} />
      </MessagePrimitive.Root>
    );
  return (
    <MessagePrimitive.Root
      data-role={notice ? "notice" : "assistant"}
      // Activity rows stack with no gap between them.
      className="flex min-w-0 flex-col gap-2 [&>[data-row]+[data-row]]:-mt-2"
    >
      {(notice || wokeUp || review) && (
        <p className="text-xs text-muted-foreground">
          {wokeUp ? "The assistant went on by itself" : "Sent by the assistant"}
          {zone && ` · ${clockIn(createdAt.toISOString(), zone)}`}
        </p>
      )}
      <MessagePrimitive.Parts>
        {({ part }) => {
          if (part.type === "text")
            return (
              <div className="type-prose">
                <Markdown />
              </div>
            );
          if (part.type === "reasoning") return <Thinking text={part.text} />;
          if (part.type === "tool-call") return <ToolCall {...part} />;
          if (part.type === "data" && part.name === "card")
            return <ResultCard card={part.data as CardPart} />;
          if (part.type === "data" && part.name === "code")
            return <CodeRun run={part.data as CodePart} />;
          if (part.type === "data" && part.name === "wake")
            return <WakeUp wake={part.data as WakePart} />;
          if (part.type === "data" && part.name === "compaction")
            return <CompactionMarker at={(part.data as CompactionPart).at} zone={zone} />;
          return null;
        }}
      </MessagePrimitive.Parts>
      {status && (
        <StatusMark
          status={status}
          rounds={rounds(id)}
          onRetry={id === retryId ? () => retry(id) : undefined}
          budget={budget}
          zone={zone}
        />
      )}
      {marks(id).map((mark) => (
        <WaitingCue key={mark.id} chatId={chatId} mark={mark} />
      ))}
    </MessagePrimitive.Root>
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
  const replies: Replies = {
    retryId: thread.retryId,
    retry: thread.retry,
    rounds: (id) => chat?.messages.find((message) => message.id === id)?.rounds,
    chatId: chatId ?? "",
    marks: (id) => chat?.marks?.filter((mark) => mark.reply_id === id) ?? [],
  };
  return (
    <AssistantRuntimeProvider runtime={thread.runtime}>
      <RepliesContext.Provider value={replies}>
        <ThreadPrimitive.Root className="flex min-h-0 w-full flex-1 flex-col">
          {/* The thread and the composer keep the same scrollbar gutters, so a scrollbar that
              takes space moves neither column off the other (AC-9). Phones overlay theirs. */}
          <ThreadPrimitive.Viewport className="min-h-0 flex-1 overflow-y-auto md:[scrollbar-gutter:stable_both-edges]">
            <div className="flex min-h-full flex-col px-6 pt-6 pb-2 max-md:px-3 max-md:pt-4">
              <div className="mx-auto flex w-full max-w-180 flex-1 flex-col gap-6 max-md:gap-5">
                {(chatId === undefined || chat?.messages?.length === 0) && !thread.isRunning && (
                  <div className="m-auto flex flex-col items-center gap-1.5 text-center">
                    <h2 className="type-title text-balance">New chat</h2>
                    <p className="max-w-95 text-muted-foreground">
                      Ask about a strategy, a backtest or your trading day. The chat appears in the
                      list when you send the first message.
                    </p>
                  </div>
                )}
                <ThreadPrimitive.Messages>
                  {({ message }) =>
                    message.role === "user" ? <UserMessage /> : <AssistantMessage />
                  }
                </ThreadPrimitive.Messages>
              </div>
            </div>
          </ThreadPrimitive.Viewport>
          <div className="shrink-0 md:overflow-hidden md:[scrollbar-gutter:stable_both-edges]">
            <Composer
              writing={thread.isRunning}
              notice={thread.notice}
              onStop={replyId && !thread.stopping ? () => thread.stop(replyId) : undefined}
            />
          </div>
        </ThreadPrimitive.Root>
      </RepliesContext.Provider>
    </AssistantRuntimeProvider>
  );
}
