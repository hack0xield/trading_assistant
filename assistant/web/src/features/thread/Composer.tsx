// The composer (`A1-chat-restyle` AC-28–AC-31; artboards Composer, ComposerStates, ChatStates):
// one box with the textarea on its own row and a bar under it, and under the box why a message
// can't go.

import { ComposerPrimitive, useAuiState } from "@assistant-ui/react";
import { ArrowUpIcon } from "lucide-react";
import { type FormEvent, useId } from "react";
import { Button } from "#components/ui/button";
import { cn } from "#lib/utils";
import { useProfile } from "../../api/client";
import type { BudgetFields } from "../../api/types";
import { ModelMenus } from "./ModelMenus";
import { resetWords, spentOf } from "./parts";
import { characters, IN_PROGRESS, MAX_TEXT } from "./useChatRuntime";

const count = (n: number) => n.toLocaleString("en-US");

type ComposerProps = {
  writing: boolean;
  /** Why the last send, stop or retry did not go through; the budget when it was used up. */
  notice: string | BudgetFields | null;
  /** Stops the reply being written; absent until the service has taken the message. */
  onStop?: () => void;
};

export function Composer({ writing, notice, onStop }: ComposerProps) {
  const text = useAuiState((s) => s.composer.text);
  const length = characters(text);
  const over = length - MAX_TEXT;
  const unsendable = !text.trim() || over > 0;
  const overId = useId();
  const zone = useProfile().data?.time_zone;
  // A refusal that passes by itself is a warning, anything else an error (`DESIGN.md` States).
  const warns = notice === IN_PROGRESS || typeof notice === "object";
  const refusal =
    notice === null || typeof notice === "string"
      ? notice
      : `Your monthly budget is used up: ${spentOf(notice)}. ${resetWords(notice, zone)} Your message stays here.`;

  // Enter submits the form even while Send is disabled. This runs before the primitive's own
  // handler, which a prevented event skips.
  const onSubmit = (event: FormEvent) => {
    if (writing || unsendable) event.preventDefault();
  };

  return (
    <div className="px-6 pt-2 pb-5 max-md:border-t max-md:px-3 max-md:pb-3">
      <div className="mx-auto flex w-full max-w-180 flex-col gap-1.5">
        <ComposerPrimitive.Root
          onSubmit={onSubmit}
          className={cn(
            "flex flex-col gap-0.5 rounded-md border border-border-strong bg-surface p-1.5 max-md:p-1",
            over > 0 && "border-error",
          )}
        >
          <ComposerPrimitive.Input
            aria-label="Message"
            autoComplete="off"
            aria-invalid={over > 0}
            aria-describedby={over > 0 ? overId : undefined}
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
                className="gap-1.5 px-3 max-md:px-3.5"
                disabled={!onStop}
                onClick={onStop}
              >
                <span aria-hidden="true">■</span>
                Stop
              </Button>
            ) : (
              <Button
                type="submit"
                aria-label="Send"
                className="px-3 max-md:size-11 max-md:px-0"
                disabled={unsendable}
              >
                <ArrowUpIcon aria-hidden="true" />
                <span className="max-md:hidden">Send</span>
              </Button>
            )}
          </div>
        </ComposerPrimitive.Root>
        {over > 0 && (
          <div id={overId} className="flex items-start gap-3 text-xs text-error">
            <p role="alert" className="min-w-0 flex-1">
              <span aria-hidden="true">✕</span> Too long to send: {count(over)}{" "}
              {over === 1 ? "character" : "characters"} over the limit.
            </p>
            <span className="shrink-0 font-semibold">
              {count(length)} / {count(MAX_TEXT)}
            </span>
          </div>
        )}
        {refusal && (
          <p role="alert" className={cn("text-xs", warns ? "text-warning" : "text-error")}>
            <span aria-hidden="true">{warns ? "⚠" : "✕"}</span> {refusal}
          </p>
        )}
      </div>
    </div>
  );
}
