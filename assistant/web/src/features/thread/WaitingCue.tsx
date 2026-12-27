// What the chat says under a reply about the backtests it marked.

import { Button } from "#components/ui/button";
import { useStopMark } from "../../api/client";
import type { Mark } from "../../api/types";

/** A waiting mark with Stop waiting, or that the assistant stopped waiting; nothing once the mark
 * woke it (`A1-autonomous-analysis` AC-26–AC-28). */
export function WaitingCue({ chatId, mark }: { chatId: string; mark: Mark }) {
  const stop = useStopMark(chatId);
  if (mark.state === "woke") return null;
  const waiting = mark.state === "waiting";
  const one = mark.jobs === 1;
  const backtests = `${mark.jobs}\u00a0${one ? "backtest" : "backtests"}`;
  return (
    <div className="text-muted-foreground max-md:text-sm">
      <div className="flex items-center gap-2">
        <p aria-live="polite" className="min-w-0 flex-1">
          {waiting
            ? `◌ Waiting for ${backtests} · the assistant goes on when ${one ? "it ends" : "they end"}`
            : `■ Stopped waiting for ${backtests}.`}
        </p>
        {waiting && (
          <Button
            variant="ghost"
            size="sm"
            className="text-[13px]"
            disabled={stop.isPending}
            onClick={() => stop.mutate(mark.id)}
          >
            Stop waiting
          </Button>
        )}
      </div>
      {waiting && stop.isError && (
        <p role="alert" className="text-warning">
          ⚠ Could not stop waiting. Try again.
        </p>
      )}
    </div>
  );
}
