import { useState } from "react";
import { ApiError, type Run, useAccess, useDeleteRun } from "@/api/queries";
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

/** `Delete…` and its confirmation, only where `GET /api/v1/access` says writes are allowed
 * (AC-43–AC-46). A refused delete stays in the dialog with its reason and status. */
export function DeleteRun({ record }: { record: Run["record"] }) {
  const t = useT();
  const access = useAccess();
  const remove = useDeleteRun();
  const [open, setOpen] = useState(false);
  if (access.data !== true) return null;
  const error = remove.error;
  const status = error instanceof ApiError && error.status !== null ? error.status : null;
  const reason = error instanceof ApiError ? error.detail : null;
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) remove.reset();
      }}
    >
      <DialogTrigger render={<Button variant="outline" className="max-md:h-11" />}>
        {t("delete_button")}
      </DialogTrigger>
      <DialogContent
        showCloseButton={false}
        className="bg-surface shadow-[0_12px_32px_rgba(0,0,0,.24)] ring-0 border border-border-strong sm:max-w-md"
      >
        <DialogHeader>
          <DialogTitle translate="no" className="text-base leading-snug font-semibold break-all">
            {t("delete_title", { id: record.run_id })}
          </DialogTitle>
          <DialogDescription>{t("delete_body")}</DialogDescription>
        </DialogHeader>
        {error && (
          <p
            role="alert"
            className="rounded-md bg-error-bg px-3 py-2 text-sm text-error break-words"
          >
            {t("delete_failed", {
              reason: reason ?? t("no_answer"),
              status: status ?? t("no_answer"),
            })}
          </p>
        )}
        <DialogFooter>
          <Button variant="outline" className="max-md:h-11" onClick={() => setOpen(false)}>
            {t("delete_cancel")}
          </Button>
          <Button
            variant="destructive"
            className="max-md:h-11"
            disabled={remove.isPending}
            onClick={() => remove.mutate({ runId: record.run_id, type: record.strategy.type })}
          >
            {t("delete_confirm")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
