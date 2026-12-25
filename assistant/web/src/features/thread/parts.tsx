// What a reply is made of besides its text: thinking, tool calls and how it ended.

import { Link } from "react-router";
import { Button } from "#components/ui/button";
import type { MessageStatus } from "../../api/types";
import { Markdown } from "./Markdown";

/** A thinking summary, apart from the reply and collapsed until asked for (AC-15). */
export function Thinking() {
  return (
    <details className="rounded-md border px-3 py-1 text-muted-foreground">
      <summary className="cursor-pointer max-md:py-2">Thinking</summary>
      <div className="py-1">
        <Markdown />
      </div>
    </details>
  );
}

function Data({ label, text }: { label: string; text: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-muted-foreground">{label}</span>
      <pre className="max-h-64 overflow-auto rounded-md bg-surface-2 p-2 font-mono break-words whitespace-pre-wrap">
        {text}
      </pre>
    </div>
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
  const state = isError ? "✕ failed" : result === undefined ? "… running" : "✓ finished";
  return (
    <details className="rounded-md border px-3 py-1">
      <summary className="cursor-pointer max-md:py-2">
        <span className="font-mono">{toolName}</span>{" "}
        <span className={isError ? "text-error" : "text-muted-foreground"}>{state}</span>
      </summary>
      <div className="flex flex-col gap-2 py-1">
        <Data label="Arguments" text={argsText ?? ""} />
        {result !== undefined && <Data label="Result" text={show(result)} />}
      </div>
    </details>
  );
}

const MARKS: Partial<Record<MessageStatus, string>> = {
  stopped: "Stopped.",
  cut_off: "Cut off: the model reached its output limit.",
  failed: "The assistant is unavailable.",
  interrupted: "Interrupted by a restart of the service.",
  refused: "The model ended this reply.",
  limit: "Stopped at the limit of 20 tool rounds.",
  too_long: "This chat is too long for the model.",
};

type StatusMarkProps = {
  status: MessageStatus;
  /** Set on the reply that can be retried. */
  onRetry?: () => void;
};

export function StatusMark({ status, onRetry }: StatusMarkProps) {
  if (status === "writing") {
    return <p className="text-muted-foreground">Writing…</p>;
  }
  const mark = MARKS[status];
  if (!mark) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md bg-warning-bg px-3 py-1 text-warning">
      <p>⚠ {mark}</p>
      {status === "too_long" && (
        <Link to="/chats" className="underline underline-offset-2">
          Start a new chat
        </Link>
      )}
      {onRetry && (
        <Button variant="outline" className="text-foreground max-md:h-11" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}
