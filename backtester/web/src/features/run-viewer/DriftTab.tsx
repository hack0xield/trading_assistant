import { useState } from "react";
import { Link } from "react-router";
import {
  ApiError,
  type DriftRow,
  useAccess,
  useDrift,
  useRun,
  useStartReplay,
} from "@/api/queries";
import type { components } from "@/api/schema";
import { ClickRow } from "@/components/ClickRow";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { DASH, grouped, orDash, signedPct, signedPoints, signedUsd, signOf } from "@/lib/format";
import { en, type Key, type Translate, useT } from "@/lib/i18n";
import { isoSeconds } from "@/lib/time";
import { cn } from "@/lib/utils";
import { clock, PhoneRow, priceText, TabError } from "./Pager";
import { ReplayDialog } from "./ReplayDialog";

type Leg = components["schemas"]["DriftLegOut"];
type Costs = components["schemas"]["CostsOut"];

/** A row's entry: the run's, else the replay's (B3-drift-check AC-29, AC-30). */
const entryOf = (r: DriftRow): Leg | null => r.run ?? r.replay;

const JOB_STATUS: Record<components["schemas"]["DriftJobOut"]["status"], Key> = {
  queued: "drift_job_queued",
  running: "drift_job_running",
  done: "drift_job_done",
  failed: "drift_job_failed",
  cancelled: "drift_job_cancelled",
};

export const driftKey = (r: DriftRow) =>
  `drift:${r.result}:${r.direction}:${entryOf(r)?.entry_time ?? ""}`;

/** The time a row moves the chart to: its entry (AC-30). */
export const driftTime = (r: DriftRow): number | null => {
  const leg = entryOf(r);
  return leg ? isoSeconds(leg.entry_time) : null;
};

/** One decimal, signed, no unit: `+1.5` (AC-32). */
const signedAvg = (v: number) => signedPct(v).replace(/%$/, "");

const tone = (v: number | null | undefined) => {
  const s = v == null ? 0 : signOf(v);
  return s > 0 ? "text-profit" : s < 0 ? "text-loss" : "";
};

const reasonText = (reason: string, t: Translate) => {
  const key = `drift_reason_${reason}` as Key;
  return key in en ? t(key) : reason;
};

function resultText(r: DriftRow, t: Translate): string {
  if (r.result === "paired") return t("drift_paired");
  const reason = r.reason ? reasonText(r.reason, t) : "";
  if (!reason) return r.result === "missed" ? t("drift_missed") : t("drift_extra");
  return t(r.result === "missed" ? "drift_result_missed" : "drift_result_extra", { reason });
}

const costsText = (c: Costs, t: Translate) =>
  [
    t("drift_spread", { value: String(c.spread_points) }),
    t("drift_min_spread", { value: String(c.min_spread_points) }),
    t("drift_commission", { value: String(c.commission_per_lot) }),
    t("drift_slippage", { value: String(c.slippage_points) }),
  ].join(" · ");

/** `3` or `3 · rejected 2 · no order 1`: the count and the count per reason (AC-27). */
function countWithReasons(n: number, reasons: Record<string, number>, t: Translate): string {
  const parts = Object.entries(reasons)
    .filter(([, v]) => v > 0)
    .map(([k, v]) => `${reasonText(k, t)} ${grouped(v)}`);
  return [grouped(n), ...parts].join(" · ");
}

function Summary({
  summary,
  t,
}: {
  summary: components["schemas"]["DriftSummaryOut"];
  t: Translate;
}) {
  const usd = (label: Key, v: number, strong = false) => (
    <Item label={t(label)} strong={strong}>
      <span className={tone(v)}>{signedUsd(v)}</span>
    </Item>
  );
  return (
    <dl
      aria-label={t("drift_title")}
      className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-3 gap-y-1 text-sm md:grid-cols-[repeat(3,minmax(0,1fr)_minmax(0,1fr))]"
    >
      <Item label={t("drift_run_trades")}>{grouped(summary.run_trades)}</Item>
      <Item label={t("drift_replay_trades")}>{grouped(summary.replay_trades)}</Item>
      <Item label={t("drift_paired")}>{grouped(summary.paired)}</Item>
      <Item label={t("drift_missed")}>
        {countWithReasons(summary.missed, summary.missed_reasons, t)}
      </Item>
      <Item label={t("drift_extra")}>
        {countWithReasons(summary.extra, summary.extra_reasons, t)}
      </Item>
      {usd("drift_run_net", summary.run_net_usd)}
      {usd("drift_replay_net", summary.replay_net_usd)}
      {usd("drift_net_diff", summary.net_difference_usd, true)}
      {usd("drift_paired_usd", summary.paired_usd)}
      {usd("drift_missed_usd", summary.missed_usd)}
      {usd("drift_extra_usd", summary.extra_usd)}
      <Item label={t("drift_entry_slip")}>{orDash(summary.entry_slippage_points, signedAvg)}</Item>
      <Item label={t("drift_exit_slip")}>{orDash(summary.exit_slippage_points, signedAvg)}</Item>
      <Item label={t("drift_extra_costs")}>
        {orDash(summary.extra_costs_usd, (v) => signedUsd(v))}
      </Item>
    </dl>
  );
}

function Item({
  label,
  strong = false,
  children,
}: {
  label: string;
  strong?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="contents">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={cn("tabular-nums", strong && "font-semibold")}>{children}</dd>
    </div>
  );
}

const sideText = (r: DriftRow, t: Translate) => t(r.direction);
const vol = (leg: Leg | null) => (leg ? leg.volume.toFixed(2) : DASH);

/** The Drift tab of a live or signal run: the newest replay's comparison, a button to check
 * again, and a row per pair, missed and extra trade (B3-drift-check AC-1–AC-5, AC-27–AC-33). */
export function DriftTab({
  runId,
  zone,
  digits,
  narrow,
  selected,
  onSelect,
  onCheck,
}: {
  runId: string;
  zone: string;
  digits: number;
  narrow: boolean;
  selected?: string | null;
  onSelect: (row: DriftRow) => void;
  /** Called when the button of AC-3 is pressed; the tab itself then opens the dialog (live run) or
   * starts the replay (signal run, AC-9). */
  onCheck?: () => void;
}) {
  const t = useT();
  const drift = useDrift(runId);
  const access = useAccess();
  const run = useRun(runId);
  const startReplay = useStartReplay(runId);
  const [asking, setAsking] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const data = drift.data;
  if (!data) {
    if (drift.isError) return <TabError what="what_drift" query={drift} />;
    return (
      <div aria-hidden="true" data-testid="tab-loading" className="flex flex-col gap-2 p-3">
        <Skeleton className="h-5 w-full" />
        <Skeleton className="h-5 w-2/3" />
      </div>
    );
  }
  const { job, replay, comparison } = data;
  const active = job?.status === "queued" || job?.status === "running";
  const ended = job?.status === "failed" || job?.status === "cancelled";
  const nothingYet = data.cutoff_utc === null;
  const stamp = (iso: string) => clock(isoSeconds(iso), zone);
  const summary = comparison?.summary;
  const neither = summary !== undefined && summary.run_trades === 0 && summary.replay_trades === 0;
  const rows = comparison?.rows ?? [];
  const record = run.data?.record;
  const press = () => {
    onCheck?.();
    if (data.mode === "live") {
      setAsking(true);
      return;
    }
    // A signal run replays with its own Costs and asks nothing (AC-9, D-4).
    setRefused(null);
    startReplay.mutate(null, {
      onError: (e) => setRefused(e instanceof ApiError && e.detail ? e.detail : t("replay_failed")),
    });
  };
  return (
    <div className="flex flex-col gap-3 p-3 text-sm">
      {drift.isError && <TabError what="what_drift" query={drift} />}
      {(access.data === true || job) && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          {access.data === true && (
            <Button
              variant="outline"
              size="sm"
              className="max-md:h-11"
              disabled={active || nothingYet}
              onClick={press}
            >
              {t(replay ? "drift_check_again" : "drift_check")}
            </Button>
          )}
          {job && (
            <span className="flex flex-wrap items-center gap-x-2" data-testid="drift-job">
              <span>{t(JOB_STATUS[job.status])}</span>
              <Link
                to={`/jobs/${job.job_id}`}
                className="text-primary underline underline-offset-2"
              >
                {t("drift_job_page")}
              </Link>
            </span>
          )}
        </div>
      )}
      {refused && (
        <div
          role="alert"
          className="rounded-md bg-error-bg px-3 py-2 break-words text-error"
          data-testid="replay-refused"
        >
          {refused}
        </div>
      )}
      {data.offer && (
        <ReplayDialog
          open={asking}
          onOpenChange={setAsking}
          strategy={record?.strategy.name || record?.strategy.type || ""}
          version={String(record?.strategy.version ?? "")}
          typeId={record?.strategy.type ?? ""}
          from={record ? stamp(record.period.start_utc) : ""}
          to={data.cutoff_utc ? stamp(data.cutoff_utc) : ""}
          offer={data.offer}
          fromTrades={!replay}
          start={(costs) => startReplay.mutateAsync({ ...costs })}
        />
      )}
      {nothingYet && access.data === true && (
        <p className="text-muted-foreground">{t("drift_nothing_yet")}</p>
      )}
      {ended && job && (
        <div
          role="alert"
          className="rounded-md bg-error-bg px-3 py-2 break-words text-error"
          data-testid="drift-failed"
        >
          {t(JOB_STATUS[job.status])}
          {job.error ? ` · ${job.error}` : ""}
          {comparison ? ` · ${t("drift_earlier")}` : ""}
        </div>
      )}
      {!job && !replay && <p>{t("drift_none")}</p>}
      {replay && comparison && (
        <>
          <p className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span>
              {t("drift_cutoff")}: <span className="tabular-nums">{stamp(replay.cutoff_utc)}</span>
            </span>
            <Link
              to={`/runs/${replay.run_id}`}
              className="text-primary underline underline-offset-2"
            >
              {t("drift_replay_link")} <code className="font-mono text-xs">{replay.run_id}</code>
            </Link>
            <span>
              {t("drift_costs")}: {costsText(replay.costs, t)}
            </span>
            <span>
              {t("drift_started")}:{" "}
              <span className="tabular-nums">{stamp(replay.started_utc)}</span>
            </span>
          </p>
          {neither ? (
            <p>{t("drift_neither")}</p>
          ) : (
            <>
              {summary && <Summary summary={summary} t={t} />}
              <p className="text-xs text-muted-foreground">{t("times_caption", { zone })}</p>
              {narrow ? (
                <ul aria-label={t("drift_rows_label")}>
                  {rows.map((r) => (
                    <PhoneRow
                      key={driftKey(r)}
                      onSelect={() => onSelect(r)}
                      selected={selected === driftKey(r)}
                      left1={`${resultText(r, t)} · ${sideText(r, t)}`}
                      right1={
                        <span className={tone(r.net_difference_usd)}>
                          {orDash(r.net_difference_usd, signedUsd)}
                        </span>
                      }
                      left2={`${orDash(r.entry_slippage_points, signedPoints)} / ${orDash(r.exit_slippage_points, signedPoints)} ${t("pts_word")}`}
                      right2={clock(driftTime(r), zone)}
                    />
                  ))}
                </ul>
              ) : (
                <Table aria-label={t("drift_rows_label")}>
                  <DriftHead t={t} />
                  <TableBody className="tabular-nums">
                    {rows.map((r) => (
                      <DriftLine
                        key={driftKey(r)}
                        row={r}
                        t={t}
                        zone={zone}
                        digits={digits}
                        selected={selected === driftKey(r)}
                        onSelect={() => onSelect(r)}
                      />
                    ))}
                  </TableBody>
                </Table>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}

function DriftHead({ t }: { t: Translate }) {
  const run = t("drift_who_run");
  const rep = t("drift_who_replay");
  const right = "text-right";
  const both = (label: string, cls?: string) => (
    <>
      <TableHead className={cls}>{`${run} · ${label}`}</TableHead>
      <TableHead className={cls}>{`${rep} · ${label}`}</TableHead>
    </>
  );
  return (
    <TableHeader>
      <TableRow>
        <TableHead>{t("drift_col_result")}</TableHead>
        <TableHead>{t("col_side")}</TableHead>
        {both(t("col_entry_time"))}
        {both(t("col_entry"), right)}
        <TableHead className={right}>{t("drift_col_entry_slip")}</TableHead>
        {both(t("col_exit_time"))}
        {both(t("col_exit"), right)}
        {both(t("col_exit_reason"))}
        <TableHead className={right}>{t("drift_col_exit_slip")}</TableHead>
        {both(t("col_volume"), right)}
        <TableHead className={right}>{t("drift_col_extra_costs")}</TableHead>
        {both(t("col_pnl"), right)}
        <TableHead className={right}>{t("drift_col_net_diff")}</TableHead>
      </TableRow>
    </TableHeader>
  );
}

function DriftLine({
  row: r,
  t,
  zone,
  digits,
  selected,
  onSelect,
}: {
  row: DriftRow;
  t: Translate;
  zone: string;
  digits: number;
  selected: boolean;
  onSelect: () => void;
}) {
  const time = (iso: string | null | undefined) => (iso ? clock(isoSeconds(iso), zone) : DASH);
  const num = "text-right";
  const exitReason = (leg: Leg | null) =>
    leg ? (leg.exit_reason === "open" ? t("drift_open") : leg.exit_reason) : DASH;
  const net = (leg: Leg | null) => (
    <TableCell className={cn(num, tone(leg?.net_usd))}>{orDash(leg?.net_usd, signedUsd)}</TableCell>
  );
  return (
    <ClickRow selected={selected} onSelect={onSelect}>
      <TableCell>{resultText(r, t)}</TableCell>
      <TableCell>{sideText(r, t)}</TableCell>
      <TableCell>{time(r.run?.entry_time)}</TableCell>
      <TableCell>{time(r.replay?.entry_time)}</TableCell>
      <TableCell className={num}>{priceText(r.run?.entry_price, digits)}</TableCell>
      <TableCell className={num}>{priceText(r.replay?.entry_price, digits)}</TableCell>
      <TableCell className={num}>{orDash(r.entry_slippage_points, signedPoints)}</TableCell>
      <TableCell>{time(r.run?.exit_time)}</TableCell>
      <TableCell>{time(r.replay?.exit_time)}</TableCell>
      <TableCell className={num}>{priceText(r.run?.exit_price, digits)}</TableCell>
      <TableCell className={num}>{priceText(r.replay?.exit_price, digits)}</TableCell>
      <TableCell>{exitReason(r.run)}</TableCell>
      <TableCell>{exitReason(r.replay)}</TableCell>
      <TableCell className={num}>{orDash(r.exit_slippage_points, signedPoints)}</TableCell>
      <TableCell className={num}>{vol(r.run)}</TableCell>
      <TableCell className={num}>{vol(r.replay)}</TableCell>
      <TableCell className={num}>{orDash(r.extra_costs_usd, (v) => signedUsd(v))}</TableCell>
      {net(r.run)}
      {net(r.replay)}
      <TableCell className={cn(num, tone(r.net_difference_usd))}>
        {orDash(r.net_difference_usd, signedUsd)}
      </TableCell>
    </ClickRow>
  );
}
