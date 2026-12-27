// What a reply is made of besides its text: thinking, tool calls and how it ended.

import { ChevronRightIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { Strip } from "#components/Strip";
import { Button } from "#components/ui/button";
import type { MessageStatus } from "../../api/types";
import { Markdown } from "./Markdown";

/** One line with no box, collapsed until asked for; the chevron turns when it is open. */
function Row({ summary, children }: { summary: ReactNode; children: ReactNode }) {
  return (
    <details data-row="" className="group min-w-0">
      <summary className="flex h-7 cursor-pointer list-none items-center gap-2 rounded-md text-muted-foreground hover:bg-surface-2 max-md:h-11 max-md:text-sm [&::-webkit-details-marker]:hidden">
        <ChevronRightIcon aria-hidden="true" className="size-3 shrink-0 group-open:rotate-90" />
        {summary}
      </summary>
      {children}
    </details>
  );
}

/** A thinking summary, apart from the reply (AC-15); closed, its start shows as plain text. */
export function Thinking({ text }: { text: string }) {
  const preview = text.replace(/\s+/g, " ").trim().slice(0, 200);
  return (
    <Row
      summary={
        <>
          <span className="shrink-0 font-medium text-foreground">Thinking</span>{" "}
          <span className="min-w-0 truncate">{preview}</span>
        </>
      }
    >
      <div className="ml-5 py-1 text-muted-foreground">
        <Markdown />
      </div>
    </Row>
  );
}

function Data({ label, text }: { label: string; text: string }) {
  return (
    <>
      <span className="type-label text-muted-foreground">{label}</span>
      <pre className="max-h-60 overflow-auto rounded-md bg-surface-2 px-2.5 py-1.5 type-mono wrap-anywhere whitespace-pre-wrap">
        {text}
      </pre>
    </>
  );
}

const show = (value: unknown) =>
  typeof value === "string" ? value : JSON.stringify(value, null, 2);

type ToolCallProps = {
  toolName: string;
  argsText?: string;
  result?: unknown;
  isError?: boolean;
};

/** A tool's name and state; its arguments and result on expanding (AC-16). A call without a
 * result is still running. */
export function ToolCall({ toolName, argsText, result, isError }: ToolCallProps) {
  const [glyph, word] = isError
    ? ["✕", "failed"]
    : result === undefined
      ? ["◌", "running"]
      : ["✓", "finished"];
  const tone = isError ? "text-error" : undefined;
  return (
    <Row
      summary={
        <>
          <span aria-hidden="true" className={tone}>
            {glyph}
          </span>{" "}
          <span
            translate="no"
            className="min-w-0 truncate type-mono text-foreground max-md:text-[13px]"
          >
            {toolName}
          </span>{" "}
          <span className={tone}>{word}</span>
        </>
      }
    >
      <div className="ml-5 flex flex-col gap-1.5 pt-1 pb-2">
        <Data label="Arguments" text={argsText ?? ""} />
        {result !== undefined && <Data label="Result" text={show(result)} />}
      </div>
    </Row>
  );
}

/** A reply that stopped as asked, not something gone wrong: a muted line. */
const LINES: Partial<Record<MessageStatus, string>> = {
  stopped: "Stopped.",
  refused: "The model ended this reply.",
};

function warning(status: MessageStatus, rounds: number | null | undefined) {
  if (status === "cut_off") return "Cut off: the model reached its output limit.";
  if (status === "interrupted") return "Interrupted by a restart of the service.";
  if (status === "too_long")
    return (
      <>
        This chat is too long for the model.{" "}
        <Link to="/chats" className="underline underline-offset-2">
          Start a new chat
        </Link>
      </>
    );
  if (status === "limit")
    return rounds
      ? `Stopped at the limit of ${rounds} tool rounds.`
      : "Stopped at the tool-round limit.";
  return null;
}

type StatusMarkProps = {
  status: MessageStatus;
  /** The tool rounds of a reply that ended at their limit. */
  rounds?: number | null;
  /** Set on the reply that can be retried. */
  onRetry?: () => void;
};

/** How a reply ended, under it: each state with its glyph. */
export function StatusMark({ status, rounds, onRetry }: StatusMarkProps) {
  if (status === "writing") {
    return <p className="text-muted-foreground max-md:text-sm">◌ Writing…</p>;
  }
  const line = LINES[status];
  if (line) {
    return (
      <p className="flex items-center gap-2 text-muted-foreground">
        <span aria-hidden="true">■</span> {line}
      </p>
    );
  }
  const failed = status === "failed";
  const words = failed ? "The assistant is unavailable." : warning(status, rounds);
  if (!words) return null;
  return (
    <Strip
      tone={failed ? "error" : "warning"}
      glyph={failed ? "✕" : "⚠"}
      action={
        onRetry && (
          <Button variant="outline" size="sm" className="text-[13px]" onClick={onRetry}>
            Retry
          </Button>
        )
      }
    >
      {words}
    </Strip>
  );
}
