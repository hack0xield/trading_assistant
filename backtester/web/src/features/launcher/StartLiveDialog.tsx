import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useT } from "@/lib/i18n";

/** The confirmation of Start live run… and Start signal run…; its Start button stays disabled
 * while the request has no answer, so one confirmation starts at most one run (B3-live-launcher
 * AC-14, AC-16). */
export function StartLiveDialog({
  open,
  mode,
  strategy,
  pending,
  onOpenChange,
  onConfirm,
}: {
  open: boolean;
  mode: "live" | "signal";
  strategy: string;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onConfirm: () => void;
}) {
  const t = useT();
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        className="border border-border-strong bg-surface shadow-[0_12px_32px_rgba(0,0,0,.24)] ring-0 sm:max-w-md"
      >
        <DialogHeader>
          <DialogTitle className="text-base leading-snug font-semibold">
            {t(mode === "live" ? "start_title_live" : "start_title_signal")}
          </DialogTitle>
          <DialogDescription>
            {t(mode === "live" ? "start_text_live" : "start_text_signal", { strategy })}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            {t("start_cancel")}
          </Button>
          <Button disabled={pending} onClick={onConfirm}>
            {t(mode === "live" ? "start_confirm_live" : "start_confirm_signal")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
