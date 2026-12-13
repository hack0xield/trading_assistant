import type { Run } from "@/api/queries";
import { DASH, gapLength, orDash, plain2 } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { isoSeconds } from "@/lib/time";
import { clock } from "./Pager";

type Item = [label: string, value: string];

const count = (n: number | null | undefined) => orDash(n, (v) => v.toLocaleString("en-US"));
const usd = (n: number | null | undefined) => orDash(n, (v) => `${plain2(v)} USD`);
const text = (v: unknown): string =>
  v === null || v === undefined ? DASH : typeof v === "string" ? v : JSON.stringify(v);

function Group({
  title,
  items,
  children,
}: {
  title: string;
  items: Item[];
  children?: React.ReactNode;
}) {
  return (
    <section className="flex min-w-0 flex-col gap-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      <dl className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-3 gap-y-1 text-sm">
        {items.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="font-mono text-xs break-all tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {children}
    </section>
  );
}

/** The Run details tab: record, account and costs, data quality and parameters (AC-18). A field
 * the run does not hold shows `—`. Parameters leave out the config's `period`, which the run did
 * not run on (fixes-2026-12-13 AC-12). */
export function RunDetails({ run, zone }: { run: Run; zone: string }) {
  const t = useT();
  const { record, metrics, quality } = run;
  const l = (k: Key, vars?: Record<string, string | number>) => t(k, vars);
  const stamp = (iso: string | null | undefined) =>
    orDash(iso, (v) => `${clock(isoSeconds(v), zone)}`);
  const datasets = record.datasets?.length
    ? record.datasets.map((d) => `${d.name} v${d.version}`).join(", ")
    : DASH;
  const bars = record.timeframes?.length
    ? record.timeframes.map<Item>((x) => [l("d_bars", { timeframe: x.timeframe }), count(x.count)])
    : [[l("d_bars", { timeframe: record.timeframe }), count(record.bars?.count)] as Item];
  const gaps = quality?.gaps ?? [];
  const calendar = quality?.trading_calendar;
  const days = quality?.days;
  return (
    <div className="grid gap-6 p-3 md:grid-cols-2">
      <Group
        title={t("group_record")}
        items={[
          [t("d_broker"), text(record.broker_profile?.id)],
          [t("d_engine"), text(record.engine_version)],
          [t("d_strategy"), `${record.strategy.type} v${record.strategy.version}`],
          [t("d_app"), text(record.app_version)],
          [t("d_config_hash"), text(record.config_sha256)],
          [t("d_snapshot"), text(record.data_snapshot?.id)],
          [t("d_datasets"), datasets],
          [t("d_same_bar"), text(record.fill_model?.same_bar)],
          [t("d_seed"), text(record.seed)],
          [t("d_requester"), text(record.requester)],
          [t("d_created"), stamp(record.created_utc)],
          [t("d_rerun_of"), text(record.rerun_of)],
        ]}
      />
      <Group
        title={t("group_account")}
        items={[
          [t("d_start_balance"), usd(metrics.starting_balance)],
          [t("d_final_balance"), usd(metrics.final_balance)],
          [t("d_commission"), usd(metrics.commission_usd)],
          [t("d_swap"), usd(metrics.swap_usd)],
          [t("d_gross_profit"), usd(metrics.gross_profit_usd)],
          [t("d_gross_loss"), usd(metrics.gross_loss_usd)],
        ]}
      />
      <Group
        title={t("group_quality")}
        items={[
          ...bars,
          [t("d_calendar"), calendar ? `${calendar.profile} v${calendar.version}` : DASH],
          [t("d_gaps"), quality ? count(gaps.length) : DASH],
          [t("d_outliers"), count(quality?.outliers?.length)],
          [t("d_closed"), count(quality?.missing_sessions?.length)],
          [t("d_unknown"), count(days?.unknown)],
          [t("d_after"), count(days?.after_calendar)],
        ]}
      >
        {gaps.length > 0 && (
          <section
            aria-label={t("d_gaps")}
            // biome-ignore lint/a11y/noNoninteractiveTabindex: a scroll box must take the keyboard
            tabIndex={0}
            className="max-h-48 overflow-y-auto rounded-md border p-2 font-mono text-xs tabular-nums"
          >
            <ul>
              {gaps.map((g) => (
                <li key={g.start_utc}>
                  {stamp(g.start_utc)} → {stamp(g.end_utc)} · {gapLength(g.minutes)}
                </li>
              ))}
            </ul>
          </section>
        )}
      </Group>
      <Group
        title={t("group_params")}
        items={Object.entries(record.config)
          .filter(([k]) => k !== "period")
          .map<Item>(([k, v]) => [k, text(v)])}
      />
    </div>
  );
}
