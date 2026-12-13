import { useState } from "react";
import { ApiError, useSaveConfig } from "@/api/queries";
import { Slots } from "@/components/Slots";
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
import { Input } from "@/components/ui/input";
import { useT } from "@/lib/i18n";

/** Save as config…: a name, the file it will be, and Save, which stores `config` with `period` as
 * a new config of `type` (B4-launcher AC-28, AC-29). The API judges the name and the config; its
 * refusal stays in the dialog (AC-32, AC-33). Launch, the job page and the run viewer share it.
 * With `runId` (the run viewer) or `jobId` (a queued or running job) the run moves to the new
 * config, and the dialog says so, naming the config it leaves, `from` (run-origin-2026-12-13
 * AC-14, AC-17, AC-21). */
export function SaveConfigDialog({
  type,
  config,
  period,
  runId,
  jobId,
  from = "-",
}: {
  type: string;
  config: Record<string, unknown>;
  period: { from: string; to: string };
  runId?: string;
  jobId?: string;
  from?: string;
}) {
  const t = useT();
  const save = useSaveConfig();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const error = save.error instanceof ApiError ? save.error : null;
  const file = `strategies/${type}/${name}.json`;
  const submit = () => {
    if (name === "" || save.isPending) return;
    save.mutate({
      type,
      name,
      config: { ...config, period: { from: period.from, to: period.to } },
      runId,
      jobId,
    });
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) {
          save.reset();
          setName("");
        }
      }}
    >
      <DialogTrigger render={<Button variant="outline" />}>{t("save_as_config")}</DialogTrigger>
      <DialogContent
        showCloseButton={false}
        className="border border-border-strong bg-surface shadow-[0_12px_32px_rgba(0,0,0,.24)] ring-0 sm:max-w-[460px]"
      >
        <DialogHeader>
          <DialogTitle className="text-base font-semibold">{t("save_title")}</DialogTitle>
          <DialogDescription>{t("save_body", { type })}</DialogDescription>
        </DialogHeader>
        {(runId || jobId) && !save.isSuccess && (
          <p className="text-sm">
            <Slots
              text={t(runId ? "save_moves_run" : "save_moves_job", {
                name: "{name}",
                old: "{old}",
              })}
              nodes={{
                name: (
                  <code translate="no" className="font-mono text-[13px] [overflow-wrap:anywhere]">
                    {name || "…"}
                  </code>
                ),
                old: (
                  <code translate="no" className="font-mono text-[13px] [overflow-wrap:anywhere]">
                    {from}
                  </code>
                ),
              }}
            />
          </p>
        )}
        {save.isSuccess ? (
          <p role="status" className="text-sm">
            {t("save_saved")}{" "}
            <code translate="no" className="font-mono text-xs break-all">
              {save.data.config}
            </code>
          </p>
        ) : (
          <form
            className="flex flex-col gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            <label htmlFor="save-config-name" className="text-xs font-medium">
              {t("save_name")}
            </label>
            <Input
              id="save-config-name"
              translate="no"
              autoComplete="off"
              spellCheck={false}
              value={name}
              aria-invalid={error ? true : undefined}
              className="rounded-sm border-border-strong bg-surface"
              onChange={(e) => {
                setName(e.target.value);
                if (save.isError) save.reset();
              }}
            />
            <p className="text-xs text-muted-foreground">
              {t("save_file")}{" "}
              <code translate="no" className="font-mono break-all">
                {file}
              </code>
            </p>
            {save.isError && (
              <p
                role="alert"
                className="rounded-sm bg-error-bg px-3 py-2 text-sm break-words text-error"
              >
                {error && error.status !== null
                  ? t("job_refused", { detail: error.detail ?? "", status: error.status })
                  : t("no_answer")}
              </p>
            )}
          </form>
        )}
        <DialogFooter>
          {save.isSuccess ? (
            <Button onClick={() => setOpen(false)}>{t("save_close")}</Button>
          ) : (
            <>
              <Button variant="ghost" onClick={() => setOpen(false)}>
                {t("save_cancel")}
              </Button>
              <Button disabled={name === "" || save.isPending} onClick={submit}>
                {t("save_confirm")}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
