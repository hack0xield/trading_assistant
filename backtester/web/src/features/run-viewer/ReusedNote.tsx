import { useState } from "react";
import { useLocation } from "react-router";
import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import { formatLocal, isoSeconds } from "@/lib/time";

/** DESIGN.md "Reused run": a neutral, dismissable note when the job page opened this run with
 * `reused` true, so no new run was made (B4-launcher AC-27, AC-39). */
export function ReusedNote({ created, zone }: { created: string; zone: string }) {
  const t = useT();
  const state = useLocation().state as { reused?: unknown } | null;
  const [dismissed, setDismissed] = useState(false);
  if (state?.reused !== true || dismissed) return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-3 rounded-sm border bg-surface-2 px-3 py-2 text-sm"
    >
      <span className="flex-1">
        {t("reused_note", { time: formatLocal(isoSeconds(created), zone) })}
      </span>
      <Button variant="ghost" size="sm" className="max-md:h-11" onClick={() => setDismissed(true)}>
        {t("reused_dismiss")}
      </Button>
    </div>
  );
}
