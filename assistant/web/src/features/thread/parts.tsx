// What a reply is made of besides its text: thinking, tool calls and how it ended.

import { ChevronRightIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { Strip } from "#components/Strip";
import { Button } from "#components/ui/button";
import { clockIn, offsetIn } from "#lib/time";
import type { BudgetFields, MarkNoticePart, MessageStatus } from "../../api/types";
import { Markdown } from "./Markdown";

/** One line with no box, collapsed until asked for; the chevron turns when it is open. */
export function Row({ summary, children }: { summary: ReactNode; children: ReactNode }) {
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

/** `161.20 of 200.00 USD`. */
export const spentOf = (budget: BudgetFields) =>
  `${budget.spend_usd} of ${budget.budget_usd}\u00a0USD`;

/** `It resets on 2027-01-01 at 02:00 (UTC+02:00).`, in the trader's zone; UTC until it is read. */
export function resetWords(budget: BudgetFields, zone = "UTC"): string {
  const at = new Date(budget.resets_at);
  const offset = offsetIn(zone, at);
  const minutes = Number(offset.slice(1, 3)) * 60 + Number(offset.slice(4, 6));
  const shift = (offset.startsWith("−") ? -minutes : minutes) * 60_000;
  const local = new Date(at.getTime() + shift).toISOString();
  return `It resets on ${local.slice(0, 10)} at ${local.slice(11, 16)} (UTC${offset}).`;
}

/** A notice the service adds on its own: a warning strip with its time at the right. */
function NoticeStrip({ at, zone, children }: { at: string; zone?: string; children: ReactNode }) {
  return (
    // The glyph stays on the first line when the words wrap.
    <div className="[&>[data-tone]]:items-start">
      <Strip tone="warning" glyph="⚠">
        <div className="flex items-start gap-3">
          <p className="min-w-0 flex-1">{children}</p>
          {zone && <span className="shrink-0 text-[11px]">{clockIn(at, zone)}</span>}
        </div>
      </Strip>
    </div>
  );
}

/** The 80 % notice (`A1-runtime-limits` AC-11). */
export function BudgetNotice({
  budget,
  at,
  zone,
}: {
  budget: BudgetFields;
  at: string;
  zone?: string;
}) {
  return (
    <NoticeStrip at={at} zone={zone}>
      80% of your monthly budget is used: {spentOf(budget)}. {resetWords(budget, zone)}
    </NoticeStrip>
  );
}

/** Why the assistant no longer waits for backtests (`A1-autonomous-analysis` AC-15, AC-18). */
export function MarkNotice({
  notice,
  at,
  zone,
}: {
  notice: MarkNoticePart;
  at: string;
  zone?: string;
}) {
  if (notice.reason === "paused")
    return (
      <NoticeStrip at={at} zone={zone}>
        Paused after {notice.in_a_row} replies in a row on its own. It no longer waits for its
        backtests; write to it to go on.
      </NoticeStrip>
    );
  // A budget notice has all three budget fields.
  const budget = notice as BudgetFields;
  const jobs = notice.job_ids.length;
  return (
    <NoticeStrip at={at} zone={zone}>
      {jobs === 1 ? "The backtest" : `The ${jobs} backtests`} it was waiting for ended, but your
      monthly budget is used up, {spentOf(budget)}, so the assistant did not go on.{" "}
      {resetWords(budget, zone)} The assistant goes on when you write.
    </NoticeStrip>
  );
}

/** Where the turns above reach the model only as a summary (`A1-runtime-limits` AC-15). */
export function CompactionMarker({ at, zone }: { at: string; zone?: string }) {
  const line = <span aria-hidden="true" className="h-px min-w-4 flex-1 bg-border-strong" />;
  return (
    <div className="my-4 flex items-center gap-3 first:mt-0 last:mb-0">
      {line}
      <p className="text-center text-xs text-balance text-muted-foreground">
        The assistant sees the messages above as a summary{zone && ` ·\u00a0${clockIn(at, zone)}`}
      </p>
      {line}
    </div>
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
    return "This chat is too long for the model, even with its older messages summarised.";
  if (status === "limit")
    return rounds
      ? `Stopped at the safety limit of ${rounds} tool rounds.`
      : "Stopped at the tool-round safety limit.";
  return null;
}

type StatusMarkProps = {
  status: MessageStatus;
  /** The tool rounds of a reply that ended at their limit. */
  rounds?: number | null;
  /** Set on the reply that can be retried. */
  onRetry?: () => void;
  /** Set on a reply that ended past the monthly budget. */
  budget?: BudgetFields | null;
  /** The trader's time zone. */
  zone?: string;
};

/** How a reply ended, under it: each state with its glyph. The budget's strip never holds Retry
 * (`A1-runtime-limits` AC-22), and follows the line of a reply the model had ended. */
export function StatusMark({ budget, zone, ...ending }: StatusMarkProps) {
  if (!budget && ending.status !== "budget") return <Ending {...ending} />;
  return (
    <>
      <Ending {...ending} />
      <Strip tone="warning" glyph="⚠">
        Ended: your monthly budget is used up
        {budget ? `, ${spentOf(budget)}. ${resetWords(budget, zone)}` : "."}
      </Strip>
    </>
  );
}

function Ending({ status, rounds, onRetry }: Omit<StatusMarkProps, "budget" | "zone">) {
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
        status === "too_long" ? (
          <Link to="/chats" className="pr-1.5 underline underline-offset-2">
            Start a new chat
          </Link>
        ) : (
          onRetry && (
            <Button variant="outline" size="sm" className="text-[13px]" onClick={onRetry}>
              Retry
            </Button>
          )
        )
      }
    >
      {words}
    </Strip>
  );
}
