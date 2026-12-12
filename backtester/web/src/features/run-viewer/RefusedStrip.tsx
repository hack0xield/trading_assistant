import type { Run } from "@/api/queries";
import { grouped } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";

// The reasons the broker writes (B6-crowded-markers AC-13); any other one shows as given.
const LABELS = new Map<string, Key>([
  ["insufficient_margin", "reason_insufficient_margin"],
  ["invalid_stops", "reason_invalid_stops"],
  ["no_position", "reason_no_position"],
  ["opposite_position", "reason_opposite_position"],
  ["volume_exceeds_position", "reason_volume_exceeds_position"],
]);

/** `⚠ Orders refused: <count> <reason> · …` in the API's order, only while the run has refused
 * orders (B6-crowded-markers AC-12, AC-13). */
export function RefusedStrip({ refused }: { refused: Run["refused_orders"] }) {
  const t = useT();
  if (refused.length === 0) return null;
  const parts = refused.map(({ reason, count }) => {
    const key = LABELS.get(reason);
    return `${grouped(count)} ${key ? t(key) : reason}`;
  });
  return (
    <div
      data-testid="refused-strip"
      className="rounded-md bg-warning-bg px-3 py-2 text-sm text-warning"
    >
      <span className="break-words">
        {t("strip_refused")}
        {parts.join(" · ")}
      </span>
    </div>
  );
}
