import { useState } from "react";
import { ApiError } from "@/api/queries";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { useT } from "@/lib/i18n";

/** `Stop…` and its confirmation for a live or signal run (B3-live-launcher AC-27, AC-28). A live
 * run offers Stop (positions stay) and Stop and close all; a signal run only Stop. `stop` sends the
 * request; the dialog closes when it answers, stays open with a line on no answer or a 5xx (AC-34),
 * and closes on 409 and calls `onEnded`, so the page shows the run's ended state (AC-35). */
export function StopRunDialog({
  strategy,
  mode,
  stop,
  onEnded,
  className,
}: {
  strategy: string;
  mode: "live" | "signal";
  stop: (keepPositions: boolean) => Promise<unknown>;
  onEnded?: () => void;
  className?: string;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const live = mode === "live";

  const send = async (keepPositions: boolean) => {
    setPending(true);
    setFailed(false);
    try {
      await stop(keepPositions);
      setOpen(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setOpen(false);
        onEnded?.();
      } else {
        setFailed(true);
      }
    } finally {
      setPending(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setFailed(false);
      }}
    >
      <DialogTrigger render={<Button variant="outline" className={className} />}>
        {t("stop_button")}
      </DialogTrigger>
      <DialogContent
        showCloseButton={false}
        className="border border-border-strong bg-surface shadow-[0_12px_32px_rgba(0,0,0,.24)] ring-0 sm:max-w-md"
      >
        <DialogHeader>
          <DialogTitle className="text-base leading-snug font-semibold">
            {t(live ? "stop_title_live" : "stop_title_signal")}
          </DialogTitle>
          <DialogDescription>
            {t(live ? "stop_text_live" : "stop_text_signal", { strategy })}
          </DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-1 gap-x-3 gap-y-1 text-xs sm:grid-cols-[9.5rem_minmax(0,1fr)]">
          <dt className="font-medium">{t("stop_what_stop")}</dt>
          <dd className="m-0 break-words text-muted-foreground">
            {t(live ? "stop_keep_note" : "stop_signal_note")}
          </dd>
          {live && (
            <>
              <dt className="mt-1 font-medium sm:mt-0">{t("stop_what_close_all")}</dt>
              <dd className="m-0 break-words text-muted-foreground">{t("stop_close_note")}</dd>
            </>
          )}
        </dl>
        {failed && (
          <p
            role="alert"
            className="rounded-md bg-error-bg px-3 py-2 text-sm text-error break-words"
          >
            {t("stop_failed")}
          </p>
        )}
        <DialogFooter>
          <Button variant="ghost" className="max-md:h-11" onClick={() => setOpen(false)}>
            {t("stop_cancel")}
          </Button>
          <Button
            variant="outline"
            className="max-md:h-11"
            disabled={pending}
            onClick={() => void send(live)}
          >
            {t("stop_confirm")}
          </Button>
          {live && (
            <Button
              variant="outline"
              className="max-md:h-11"
              disabled={pending}
              onClick={() => void send(false)}
            >
              {t("stop_close_all")}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
