import type { Run } from "@/api/queries";
import { useLogPage } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { gapLength } from "@/lib/format";
import { useT } from "@/lib/i18n";
import { isoSeconds, localParts } from "@/lib/time";

type Props = {
  runId: string;
  quality: Run["quality"];
  zone: string;
  /** Opens the Log tab and scrolls it into view. */
  onOpenLog: () => void;
};

/** `⚠ <g> data gaps, longest <length> on <date> · <w> warnings · <e> errors` under the meta line,
 * only while the run has gaps or warning or error rows (AC-16). It reads the log's first page for
 * its `counts`, the page the Log tab shows first. */
export function WarningStrip({ runId, quality, zone, onOpenLog }: Props) {
  const t = useT();
  const log = useLogPage(runId, "info", 0);
  const gaps = quality?.gaps ?? [];
  const counts = log.data?.counts;
  const warnings = Math.max(0, (counts?.warning ?? 0) - gaps.length);
  const errors = counts?.error ?? 0;
  if (gaps.length === 0 && warnings === 0 && errors === 0) return null;

  const parts: string[] = [];
  const longest = gaps.reduce((a, g) => (g.minutes > (a?.minutes ?? -1) ? g : a), gaps[0]);
  if (longest) {
    parts.push(
      t("strip_gaps", {
        n: gaps.length,
        length: gapLength(longest.minutes),
        date: localParts(isoSeconds(longest.start_utc), zone).date,
      }),
    );
  }
  if (warnings > 0) parts.push(t("strip_warnings", { n: warnings }));
  if (errors > 0) parts.push(t("strip_errors", { n: errors }));
  return (
    <div
      data-testid="warning-strip"
      className="flex items-center justify-between gap-3 rounded-md bg-warning-bg px-3 py-2 text-sm text-warning"
    >
      <span className="break-words">{parts.join(" · ")}</span>
      <Button variant="ghost" className="shrink-0 text-warning max-md:h-11" onClick={onOpenLog}>
        {t("strip_log")}
      </Button>
    </div>
  );
}
