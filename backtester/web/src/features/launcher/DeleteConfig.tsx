import { useState } from "react";
import { ApiError, useDeleteConfig, useRunList } from "@/api/queries";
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

/** `Delete…` for a saved config and its confirmation: the file and the number of runs that go with
 * it, the run list's `total` for the name, not the tree's tier count (B6-open-access AC-15). A
 * refusal stays in the dialog with its reason and status (AC-17). */
export function DeleteConfig({ type, name }: { type: string; name: string }) {
  const t = useT();
  const remove = useDeleteConfig();
  const [open, setOpen] = useState(false);
  const runs = useRunList(type, name, 0, 1);
  const error = remove.error;
  const status = error instanceof ApiError && error.status !== null ? error.status : null;
  const reason = error instanceof ApiError ? error.detail : null;
  const total = runs.data?.total;
  const count =
    total === undefined
      ? t("delcfg_runs_loading")
      : total === 0
        ? t("delcfg_runs_none")
        : total === 1
          ? t("delcfg_runs_one")
          : t("delcfg_runs", { n: total });
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) remove.reset();
      }}
    >
      <DialogTrigger render={<Button variant="outline" />}>{t("delete_button")}</DialogTrigger>
      <DialogContent
        showCloseButton={false}
        className="border border-border-strong bg-surface shadow-[0_12px_32px_rgba(0,0,0,.24)] ring-0 sm:max-w-md"
      >
        <DialogHeader>
          <DialogTitle translate="no" className="text-base leading-snug font-semibold break-all">
            {t("delcfg_title", { config: `${type}/${name}` })}
          </DialogTitle>
          <DialogDescription>{t("delcfg_note")}</DialogDescription>
        </DialogHeader>
        <p className="text-xs text-muted-foreground">
          {t("delcfg_file")}{" "}
          <code translate="no" className="font-mono break-all">
            strategies/{type}/{name}.json
          </code>
        </p>
        <p role="status" className="text-sm">
          {count}
        </p>
        {error && (
          <p
            role="alert"
            className="rounded-sm bg-error-bg px-3 py-2 text-sm break-words text-error"
          >
            {t("delete_failed", {
              reason: reason ?? t("no_answer"),
              status: status ?? t("no_answer"),
            })}
          </p>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            {t("delete_cancel")}
          </Button>
          <Button
            variant="destructive"
            disabled={remove.isPending}
            onClick={() => remove.mutate({ type, name })}
          >
            {t("delcfg_confirm")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
