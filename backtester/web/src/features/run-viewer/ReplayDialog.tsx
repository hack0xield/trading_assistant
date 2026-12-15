import { useState } from "react";
import { ApiError, useStrategyTypes } from "@/api/queries";
import type { components } from "@/api/schema";
import { FieldRow } from "@/components/FieldRow";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { fieldsOf, getPath, type Json, problemOf, setValue } from "@/lib/fields";
import { useT } from "@/lib/i18n";

type Costs = components["schemas"]["CostsOut"];

/** The Costs fields of the type's schema with the values to start from, and the buttons
 * (B3-drift-check AC-6, AC-7, AC-8). The form lives inside the dialog's content, so every
 * opening starts again from `offer`. */
function ReplayForm({
  typeId,
  offer,
  fromTrades,
  start,
  onClose,
}: {
  typeId: string;
  offer: Costs;
  fromTrades: boolean;
  start: (costs: Costs) => Promise<unknown>;
  onClose: () => void;
}) {
  const t = useT();
  const types = useStrategyTypes();
  const schema = types.data?.types?.find((x) => x.type === typeId)?.config_schema;
  const fields = (schema ? fieldsOf(schema) : []).filter((f) => f.group === "costs");
  const opened: Json = { costs: { ...offer } };
  const [values, setValues] = useState<Json>(opened);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const wrong = Object.fromEntries(
    fields.flatMap((f) => {
      const p = problemOf(f, getPath(values, f.key), t);
      return p ? [[f.key, p]] : [];
    }),
  );
  const canStart = fields.length > 0 && Object.keys(wrong).length === 0 && !pending;

  const send = async () => {
    setPending(true);
    setFailed(null);
    try {
      await start(values.costs as Costs);
      onClose();
    } catch (error) {
      setFailed(error instanceof ApiError && error.detail ? error.detail : t("replay_failed"));
    } finally {
      setPending(false);
    }
  };

  return (
    <>
      {fields.length === 0 ? (
        <div data-testid="replay-loading" role="status">
          <Skeleton className="h-5 w-full" />
          <span className="sr-only">{t("replay_costs_loading")}</span>
        </div>
      ) : (
        <div className="rounded-sm border bg-surface">
          {fields.map((f) => (
            <FieldRow
              key={f.key}
              field={f}
              type={typeId}
              value={getPath(values, f.key)}
              start={getPath(opened, f.key)}
              problem={wrong[f.key]}
              symbols={[]}
              stacked
              onChange={(v) => setValues((old) => setValue(fields, old, f.key, v, opened))}
            />
          ))}
        </div>
      )}
      {fromTrades && <p className="text-xs text-muted-foreground">{t("replay_commission_note")}</p>}
      {failed && (
        <p role="alert" className="rounded-md bg-error-bg px-3 py-2 text-sm text-error break-words">
          {failed}
        </p>
      )}
      <DialogFooter>
        <Button variant="ghost" className="max-md:h-11" onClick={onClose}>
          {t("replay_cancel")}
        </Button>
        <Button variant="outline" className="max-md:h-11" disabled={!canStart} onClick={send}>
          {t("replay_start")}
        </Button>
      </DialogFooter>
    </>
  );
}

/** The dialog of a live run's replay: a line naming the strategy, its version and the period, the
 * Costs fields of Launch, Cancel and Start replay (B3-drift-check AC-6). `start` sends the Costs;
 * the dialog closes when it answers and stays open with the API's `detail` when it refuses. */
export function ReplayDialog({
  open,
  onOpenChange,
  strategy,
  version,
  typeId,
  from,
  to,
  offer,
  fromTrades,
  start,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  strategy: string;
  version: string;
  typeId: string;
  /** The run's start and the end of its last stored bar, as shown. */
  from: string;
  to: string;
  offer: Costs;
  /** The run has no replay yet: the commission per lot comes from its trades (AC-8). */
  fromTrades: boolean;
  start: (costs: Costs) => Promise<unknown>;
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
            {t("replay_title")}
          </DialogTitle>
          <DialogDescription>{t("replay_text", { strategy, version, from, to })}</DialogDescription>
        </DialogHeader>
        <ReplayForm
          typeId={typeId}
          offer={offer}
          fromTrades={fromTrades}
          start={start}
          onClose={() => onOpenChange(false)}
        />
      </DialogContent>
    </Dialog>
  );
}
