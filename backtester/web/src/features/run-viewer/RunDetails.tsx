import { Link } from "react-router";
import type { Run } from "@/api/queries";
import { Slots } from "@/components/Slots";
import { DASH, gapLength, orDash, plain2 } from "@/lib/format";
import { type Key, type Translate, useT } from "@/lib/i18n";
import { isoSeconds } from "@/lib/time";
import { valueText } from "@/lib/values";
import { changedLines, type Days, leafRows, type Origin } from "./origin";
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

const Mono = ({ children }: { children: React.ReactNode }) => (
  <code translate="no" className="font-mono text-[13px]">
    {children}
  </code>
);

const days = (d: Days) => `${d.from} – ${d.to}`;
const side = (v: unknown, t: Translate) =>
  v === undefined ? <span className="text-muted-foreground">{DASH}</span> : valueText(v, t);

/** The block before the groups: what the run changed from the config it started from, or why it
 * says nothing (run-origin-2026-12-13 AC-6–AC-12). The base's side is the recorded one. */
function OriginBlock({ run, narrow }: { run: Run; narrow: boolean }) {
  const t = useT();
  const { record } = run;
  const origin: Origin | null | undefined = record.origin;
  if (!origin?.found || !origin.config) {
    return (
      <section className="flex max-w-[880px] flex-col gap-2">
        <h3 className="text-[13px] font-semibold max-md:text-[15px]">{t("origin_none_title")}</h3>
        <p className="text-muted-foreground">{t("origin_none")}</p>
      </section>
    );
  }
  const defaults = origin.kind === "defaults";
  const replay = origin.kind === "replay";
  const base = defaults ? `${origin.name} ${t("origin_defaults_word")}` : origin.name;
  const baseNode = (
    <>
      <Mono>{origin.name}</Mono>
      {defaults && ` ${t("origin_defaults_word")}`}
    </>
  );
  // A replay's head names the replayed run and links it (B3-drift-check AC-22).
  const headNode = replay ? (
    <>
      {t("replay_of")}{" "}
      <Link to={`/runs/${origin.name}`} className="text-primary underline underline-offset-2">
        <Mono>{origin.name}</Mono>
      </Link>
    </>
  ) : (
    <>
      {t("origin_edited_from")} {baseNode}
    </>
  );
  const own = record.strategy.name ?? "";
  const saved = replay ? null : own !== (defaults ? "" : origin.name) ? own : null;
  const savedNode = saved !== null && (
    <span>
      {t("origin_saved_as")} <Mono>{saved}</Mono>
    </span>
  );
  const { lines, period } = changedLines(origin, record.config, record.period);
  const key =
    run.base_now === "gone"
      ? "origin_gone"
      : run.base_now === "changed"
        ? defaults
          ? "origin_defaults_changed"
          : "origin_changed"
        : null;
  const note = key === null ? null : t(key, { name: "{name}" });
  const head = replay ? t("replay_col_base") : t("origin_col_base", { base });
  const label = replay ? t("replay_changes_label") : t("origin_changes_label", { base });
  const rows = [
    ...lines.map((l) => ({
      key: l.key,
      base: l.base,
      isDefault: l.baseIsDefault,
      run: side(l.run, t),
    })),
    ...(period
      ? [
          {
            key: "period",
            base: period.base ? days(period.base) : undefined,
            isDefault: false,
            run: days(period.run),
          },
        ]
      : []),
  ];
  const baseValue = (r: (typeof rows)[number]) =>
    r.base === undefined ? (
      side(undefined, t)
    ) : r.isDefault ? (
      <span className="text-muted-foreground">
        <Slots
          text={t("type_default", { type: "{type}", value: "{value}" })}
          nodes={{
            type: <code className="font-mono text-muted-foreground">{record.strategy.type}</code>,
            value: <span className="text-foreground">{valueText(r.base, t)}</span>,
          }}
        />
      </span>
    ) : r.key === "period" ? (
      (r.base as string)
    ) : (
      valueText(r.base, t)
    );
  return (
    <section
      aria-label={replay ? t("replay_of") : t("origin_edited_from")}
      className="flex max-w-[880px] flex-col gap-2"
    >
      {narrow ? (
        <>
          <h3 className="flex flex-wrap items-baseline gap-x-1.5 text-[15px] font-semibold">
            {headNode}
          </h3>
          {savedNode}
        </>
      ) : (
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <h3 className="flex flex-wrap items-baseline gap-x-1.5 text-[13px] font-semibold">
            {headNode}
          </h3>
          {savedNode && (
            <>
              <span aria-hidden="true" className="text-muted-foreground">
                ·
              </span>
              {savedNode}
            </>
          )}
        </div>
      )}
      {note !== null && (
        <p role="note" className="rounded-sm border bg-surface-2 px-2.5 py-1.5 text-xs">
          <Slots text={note} nodes={{ name: <span translate="no">{origin.name}</span> }} />
        </p>
      )}
      {rows.length === 0 ? (
        <p className="text-muted-foreground">
          {replay ? (
            t("replay_no_changes")
          ) : (
            <Slots text={t("origin_no_changes", { base: "{base}" })} nodes={{ base: baseNode }} />
          )}
        </p>
      ) : narrow ? (
        // Phone: two-line rows, key then "base → run"; read as key, base value, to, run value.
        <ul aria-label={label} className="border-t">
          {rows.map((r) => (
            <li key={r.key} className="flex flex-col gap-0.5 border-b py-1.5">
              <Mono>{r.key}</Mono>
              <span translate="no" className="[overflow-wrap:anywhere]">
                {baseValue(r)}{" "}
                <span aria-hidden="true" className="text-muted-foreground">
                  →
                </span>
                <span className="sr-only">{t("origin_to")}</span>{" "}
                <strong className="font-semibold">{r.run}</strong>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <div className="overflow-x-auto rounded-sm border">
          <table aria-label={label} className="w-full text-left text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b">
                <th scope="col" className="w-[220px] px-3 py-1 font-medium">
                  {t("origin_col_key")}
                </th>
                <th scope="col" translate="no" className="px-3 py-1 font-medium">
                  {head}
                </th>
                <th scope="col" className="w-4 p-0">
                  <span className="sr-only">{t("origin_to")}</span>
                </th>
                <th scope="col" className="px-3 py-1 font-medium">
                  {replay ? t("replay_col_run") : t("origin_col_run")}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key} className="border-b last:border-b-0">
                  <td className="px-3 py-1 font-mono text-xs">{r.key}</td>
                  <td translate="no" className="px-3 py-1 break-words">
                    {baseValue(r)}
                  </td>
                  <td aria-hidden="true" className="p-0 text-muted-foreground">
                    →
                  </td>
                  <td translate="no" className="px-3 py-1 font-semibold break-words">
                    {r.run}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** The Run details tab: the origin block, Parameters, then record, account and costs and data
 * quality (AC-18, run-origin-2026-12-13 AC-6, AC-13). A field the run does not hold shows `—`.
 * Parameters leave out the config's `period`, which the run did not run on (fixes-2026-12-13
 * AC-12). */
export function RunDetails({
  run,
  zone,
  narrow,
}: {
  run: Run;
  zone: string;
  /** Below 768 px: the origin block's lines become two-line rows (DESIGN.md, Edited from). */
  narrow: boolean;
}) {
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
  const edited = new Set(
    record.origin?.found && record.origin.config
      ? changedLines(record.origin, record.config, record.period).lines.map((l) => l.key)
      : [],
  );
  return (
    <div className="flex flex-col gap-5 p-3 tabular-nums">
      <OriginBlock run={run} narrow={narrow} />
      <section className="flex flex-col gap-1.5">
        <h3 className="text-[13px] font-semibold max-md:text-[15px]">{t("group_params")}</h3>
        <dl className="columns-[340px] gap-x-10">
          {leafRows(record.config).map(({ key, value }) => (
            <div
              key={key}
              className="flex min-h-6 break-inside-avoid items-center gap-2 max-md:min-h-7"
            >
              <dt className="flex items-center gap-1.5 text-muted-foreground">
                <code translate="no" className="font-mono text-xs">
                  {key}
                </code>
                {edited.has(key) && (
                  <span className="rounded-sm border border-foreground px-1 text-[11px] leading-4 text-foreground">
                    {t("edited")}
                  </span>
                )}
              </dt>
              <dd translate="no" className="ml-auto min-w-0 text-right text-sm break-words">
                {valueText(value, t)}
              </dd>
            </div>
          ))}
        </dl>
      </section>
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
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
      </div>
    </div>
  );
}
