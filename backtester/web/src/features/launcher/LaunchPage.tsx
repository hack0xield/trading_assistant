import { RotateCcw } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  ApiError,
  type Job,
  type StrategyType,
  useAccess,
  useDatasets,
  useDatasetVersions,
  useJob,
  useMt5Account,
  usePrices,
  useRun,
  useStartLive,
  useStrategies,
  useStrategyConfig,
  useStrategyTypes,
  useSubmitJob,
} from "@/api/queries";
import type { components } from "@/api/schema";
import { SaveConfigDialog } from "@/components/SaveConfigDialog";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import { type Key, type Translate, useT } from "@/lib/i18n";
import { runConfig } from "@/lib/runConfig";
import { isRunId } from "@/lib/runId";
import { browserZone, periodEdge, type ServerTime } from "@/lib/time";
import { DeleteConfig } from "./DeleteConfig";
import { DemoAccountPanel } from "./DemoAccountPanel";
import { FieldRow, Row, RowActions, SELECT, Segmented, TypeDefault } from "./FieldRow";
import {
  accountCheck,
  applies,
  FIXED_GROUPS,
  fieldsOf,
  getPath,
  isDay,
  isEdited,
  jobBody,
  liveBody,
  type Mode,
  mergeOverrides,
  modeOf,
  type Origin,
  type Period,
  problems,
  setPath,
  setValue,
  startDatasets,
  startPeriod,
  startValues,
  unknownKeys,
  type Values,
  whole,
} from "./form";
import { StartLiveDialog } from "./StartLiveDialog";
import { type Start, Summary } from "./Summary";
import { type Entry, TierBadge, Tree } from "./Tree";

type Json = Record<string, unknown>;
type Dataset = components["schemas"]["ReferenceDatasetOut"];

/** `?type=<t>`, `?config=<t>/<n>`, `?rerun=<run_id>` or `?job=<job_id>` (AC-20, AC-41); `?mode=live`
 * or `signal` beside it presses that segment (B3-live-launcher AC-2). */
export function entryOf(search: URLSearchParams): Entry {
  const type = search.get("type");
  if (type) return { kind: "defaults", type };
  const config = search.get("config");
  const slash = config?.indexOf("/") ?? -1;
  if (config && slash > 0)
    return { kind: "config", type: config.slice(0, slash), name: config.slice(slash + 1) };
  const rerun = search.get("rerun");
  if (rerun) return { kind: "rerun", runId: rerun };
  const job = search.get("job");
  if (job) return { kind: "job", jobId: job };
  return null;
}

type Source = Exclude<NonNullable<Entry>, { kind: "job" }>;

/** What a job started from: its run, its config or its type's defaults (AC-41, 6.9). */
function sourceOf(job: Job): Source {
  if (job.rerun_of) return { kind: "rerun", runId: job.rerun_of };
  const slash = job.strategy.indexOf("/");
  if (slash > 0)
    return {
      kind: "config",
      type: job.strategy.slice(0, slash),
      name: job.strategy.slice(slash + 1),
    };
  return { kind: "defaults", type: job.strategy };
}

/** The config's datasets, each pinned to the version the run read (AC-20); `B1-run-store` 6.16:
 * a run that recorded none keeps the config's choice. */
function pinned(
  config: Json,
  read: { name: string; version: number }[] | null | undefined,
): string[] {
  return startDatasets(config).map((choice) => {
    const name = choice.split("@")[0] as string;
    const r = read?.find((d) => d.name === name);
    return r ? `${name}@${r.version}` : choice;
  });
}

type Form = { values: Values; period: Period; datasets: string[] };

type Ready = {
  type: StrategyType;
  name: string;
  origin: Origin;
  from: Start;
  start: Form;
  initial: Form;
  seed: number | null;
};

function Failed({ text }: { text: string }) {
  return (
    <p
      role="alert"
      className="self-start rounded-sm bg-error-bg px-3 py-2 text-sm break-words text-error"
    >
      ✕ {text}
    </p>
  );
}

const failure = (e: unknown, t: Translate) =>
  e instanceof ApiError && e.status !== null
    ? t("job_refused", { detail: e.detail ?? t("no_answer"), status: e.status })
    : t("no_answer");

/** Loads what the entry starts from, then shows the form; or why there is none (6.1, 6.2). */
function Loader({ entry }: { entry: NonNullable<Entry> }) {
  const t = useT();
  const types = useStrategyTypes();
  const job = useJob(entry.kind === "job" ? entry.jobId : "", entry.kind === "job");
  const source: Source | null =
    entry.kind === "job" ? (job.data ? sourceOf(job.data) : null) : entry;
  const config = useStrategyConfig(
    source?.kind === "config" ? source.type : "",
    source?.kind === "config" ? source.name : "",
    source?.kind === "config",
  );
  const runId = source?.kind === "rerun" ? source.runId : "";
  const run = useRun(runId, source?.kind === "rerun" && isRunId(runId));

  if (source?.kind === "rerun" && !isRunId(runId))
    return <Failed text={t("launch_no_run", { id: runId })} />;
  const failed = [types, job, config, run].find((q) => q.isError);
  if (failed) return <Failed text={failure(failed.error, t)} />;
  const loading =
    types.isPending ||
    (entry.kind === "job" && job.isPending) ||
    (source?.kind === "config" && config.isPending) ||
    (source?.kind === "rerun" && run.isPending);
  if (loading || !source || !types.data)
    return (
      <div
        role="status"
        aria-busy="true"
        aria-label={t("loading")}
        className="flex flex-1 flex-col gap-3"
      >
        <Skeleton className="h-8 w-80" />
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <Skeleton key={i} className="h-14 w-full" />
        ))}
      </div>
    );

  let typeId: string;
  let startConfig: Json | undefined;
  let name = "";
  let seed: number | null = null;
  let datasets: string[];
  if (source.kind === "rerun") {
    const record = run.data?.record;
    if (!record) return null;
    typeId = record.strategy.type;
    // A live run's record holds no Costs: the form starts from the bar Costs (D-9, AC-54).
    startConfig = {
      ...runConfig(record),
      period: { from: record.period.from, to: record.period.to },
    };
    name = record.strategy.name ?? "";
    seed = record.seed;
    datasets = pinned(record.config, record.datasets);
  } else {
    typeId = source.type;
    if (source.kind === "config") {
      startConfig = config.data as Json;
      name = source.name;
    }
    datasets = startDatasets(startConfig);
  }
  const type = types.data.types.find((x) => x.type === typeId);
  if (!type) return <Failed text={t("unknown_type", { type: typeId })} />;
  const schema = type.config_schema;
  // Defaults, or a config that leaves `datasets` out, start from the type's default datasets
  // (fixes-2026-12-13 AC-22, AC-23).
  if (source.kind !== "rerun" && startConfig?.datasets === undefined)
    datasets = startDatasets({ datasets: getPath(schema, "properties.datasets.default") });
  const start: Form = {
    values: startValues(schema, startConfig),
    period: startPeriod(startConfig),
    datasets,
  };
  const base = whole(start.values, start.datasets);
  const origin: Origin =
    source.kind === "config"
      ? { kind: "config", strategy: `${source.type}/${source.name}`, base }
      : source.kind === "rerun"
        ? { kind: "rerun", runId: source.runId, base }
        : { kind: "defaults", type: typeId };
  const from: Start =
    source.kind === "config"
      ? { kind: "config", name: source.name }
      : source.kind === "rerun"
        ? { kind: "rerun", runId: source.runId }
        : { kind: "defaults" };
  let initial = start;
  if (entry.kind === "job" && job.data) {
    // Edit and run again: the job's values over what it started from, its overrides edited (AC-41).
    const j = job.data;
    const merged = source.kind === "defaults" ? j.config : mergeOverrides(base, j.overrides);
    initial = {
      values: startValues(schema, merged),
      period: { from: j.from, to: j.to },
      datasets: startDatasets(merged),
    };
  }
  return <LaunchForm ready={{ type, name, origin, from, start, initial, seed }} />;
}

/** One dataset of the config: Latest or a stored version (AC-10). */
function DatasetRow({
  type,
  choice,
  start,
  meta,
  onChange,
}: {
  type: string;
  choice: string;
  start: string;
  meta: Dataset | undefined;
  onChange: (choice: string) => void;
}) {
  const t = useT();
  const name = choice.split("@")[0] as string;
  const versions = useDatasetVersions(name, meta?.scope ?? "", meta !== undefined);
  const options = [
    {
      value: name,
      text: meta ? t("dataset_latest", { n: meta.latest }) : t("dataset_latest_unknown"),
    },
    ...(versions.data?.versions ?? []).map((v) => ({
      value: `${name}@${v.version}`,
      text: t("dataset_pinned", { n: v.version }),
    })),
  ];
  if (!options.some((o) => o.value === choice))
    options.push({ value: choice, text: t("dataset_pinned", { n: choice.split("@")[1] ?? "?" }) });
  return (
    <Row
      label={name}
      description={meta?.description ?? ""}
      edited={choice !== start}
      problemId={`problem-datasets-${name}`}
      aside={<TypeDefault type={type} hints={meta ? [meta.kind, meta.scope] : []} />}
      control={
        <select
          aria-label={name}
          className={SELECT}
          value={choice}
          onChange={(e) => onChange(e.target.value)}
        >
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.text}
            </option>
          ))}
        </select>
      }
      actions={
        <RowActions
          undo={
            choice === start
              ? null
              : start.includes("@")
                ? t("dataset_pinned", { n: start.split("@")[1] ?? "" })
                : t("latest")
          }
          onUndo={() => onChange(start)}
        />
      }
    />
  );
}

/** `period.from` or `period.to`, with the day as broker and browser time under it (AC-9). */
function PeriodRow({
  type,
  edge,
  value,
  start,
  problem,
  server,
  onChange,
}: {
  type: string;
  edge: "from" | "to";
  value: string;
  start: string;
  problem?: string;
  server: ServerTime | null | undefined;
  onChange: (day: string) => void;
}) {
  const t = useT();
  const key = `period.${edge}`;
  const problemId = `problem-${key}`;
  const zone = browserZone();
  let line: string | null = null;
  if (isDay(value) && server !== undefined) {
    if (server === null) line = t("period_no_server");
    else {
      const p = periodEdge(value, edge, server, zone);
      line = t(edge === "from" ? "period_starts" : "period_ends", { ...p, zone });
    }
  }
  return (
    <Row
      label={key}
      description={t(edge === "from" ? "period_from_desc" : "period_to_desc")}
      edited={value !== start}
      problem={problem}
      problemId={problemId}
      aside={
        <TypeDefault
          type={type}
          hints={[t(edge === "from" ? "period_from_hint" : "period_to_hint")]}
        />
      }
      control={
        <div className="flex flex-col gap-1">
          <input
            aria-label={key}
            placeholder="YYYY-MM-DD"
            inputMode="numeric"
            value={value}
            aria-invalid={problem ? true : undefined}
            aria-describedby={problem ? problemId : undefined}
            className={`${SELECT} w-36 tabular-nums`}
            onChange={(e) => onChange(e.target.value.trim())}
          />
          {line && <p className="text-xs text-muted-foreground tabular-nums">{line}</p>}
        </div>
      }
      actions={
        <RowActions
          undo={value === start ? null : start || t("value_empty")}
          onUndo={() => onChange(start)}
        />
      }
    />
  );
}

const groupLabel = (id: string, t: Translate) =>
  (FIXED_GROUPS as readonly string[]).includes(id) ||
  id === "params" ||
  id === "other" ||
  id === "demo"
    ? t(`launch_group_${id}` as Key)
    : id;

/** A read-only row of the form: a key, the line it says and nothing to edit (DESIGN.md Field row). */
function NoteRow({ label, note }: { label: string; note: string }) {
  return (
    <Row
      label={label}
      description={note}
      edited={false}
      problemId={`note-${label}`}
      control={<span className="text-sm text-muted-foreground">—</span>}
      aside={null}
    />
  );
}

/** The Demo account group: the terminal's account, for Live the check of it, and the
 * send-signals choice (B3-live-launcher AC-7, AC-9, AC-13). */
function DemoRows({
  mode,
  signals,
  check,
  onSignals,
}: {
  mode: Exclude<Mode, "backtest">;
  signals: boolean;
  check: string;
  onSignals: (on: boolean) => void;
}) {
  const t = useT();
  const account = useMt5Account(true);
  const a = account.data;
  const none = account.isError ? t("demo_unknown") : a ? null : t("check_loading");
  const on = mode === "signal" || signals;
  return (
    <>
      <Row
        label="server"
        description={t("demo_server")}
        edited={false}
        problemId="demo-server"
        control={<span translate="no">{none ?? a?.server}</span>}
        aside={null}
      />
      <Row
        label="login"
        description={t("demo_login")}
        edited={false}
        problemId="demo-login"
        control={<span translate="no">{a ? a.login : "—"}</span>}
        aside={null}
      />
      {mode === "live" && (
        <Row
          label="account_check"
          description={t("demo_check_desc")}
          edited={false}
          problemId="demo-check"
          control={<span role="status">{check}</span>}
          aside={null}
        />
      )}
      <Row
        label="signals"
        description={t("signals_desc")}
        edited={false}
        problemId="demo-signals"
        control={
          <span className="flex h-8 items-center gap-2 text-sm">
            <Checkbox
              aria-label={t("signals_label")}
              checked={on}
              disabled={mode === "signal"}
              onCheckedChange={(v) => onSignals(v === true)}
            />
            {on ? t("on") : t("off")}
          </span>
        }
        aside={null}
      />
    </>
  );
}

/** Escapes control characters of a key from a hand-edited file (9.3). */
const plain = (s: string) => JSON.stringify(s).slice(1, -1);

function LaunchForm({ ready }: { ready: Ready }) {
  const t = useT();
  const navigate = useNavigate();
  const { type, name, origin, from, start } = ready;
  const schema = type.config_schema;
  const [search] = useSearchParams();
  // A rerun is always a backtest (B3-live-launcher AC-1).
  const [mode, setMode] = useState<Mode>(
    from.kind === "rerun" ? "backtest" : modeOf(search.get("mode")),
  );
  const [signals, setSignals] = useState(false);
  const [confirming, setConfirming] = useState(false);
  // The run ID of a 202 start answer: still starting, no page to open (live-start AC-4).
  const [starting, setStarting] = useState<string | null>(null);
  const [values, setValues] = useState(ready.initial.values);
  const [period, setPeriod] = useState(ready.initial.period);
  const [datasets, setDatasets] = useState(ready.initial.datasets);
  const fields = useMemo(() => fieldsOf(schema), [schema]);
  const prices = usePrices(undefined);
  const meta = useDatasets();
  const strategies = useStrategies();
  const submit = useSubmitJob();
  const startLive = useStartLive();
  const account = useMt5Account(mode !== "backtest");
  const check = accountCheck(account.data, account.isError, t);
  const sent = useRef<{ key: string; json: string } | null>(null);

  const shown = fields.filter((f) => applies(f, values));
  const wrong = problems(fields, values, period, t, mode);
  const unknown = unknownKeys(schema, values);
  const editedKeys = new Set(
    shown.filter((f) => isEdited(start.values, values, f.key)).map((f) => f.key),
  );
  for (const edge of ["from", "to"] as const)
    if (period[edge] !== start.period[edge]) editedKeys.add(`period.${edge}`);
  datasets.forEach((d, i) => {
    if (d !== start.datasets[i]) editedKeys.add(`datasets.${d.split("@")[0]}`);
  });
  const symbols = (prices.data?.symbols ?? []).map((s) => s.symbol);
  const config = whole(values, datasets);
  const body = jobBody(origin, values, period, datasets);
  const tier = strategies.data?.types
    .find((x) => x.type === type.type)
    ?.strategies.find((s) => s.name === name && from.kind === "config");

  const groups: string[] = [];
  for (const id of [...FIXED_GROUPS, ...shown.map((f) => f.group)])
    if (
      !groups.includes(id) &&
      (id === "instrument" || id === "datasets" || shown.some((f) => f.group === id))
    )
      groups.push(id);
  if (mode !== "backtest") groups.push("demo");
  const keysOf = (id: string) => [
    ...shown.filter((f) => f.group === id).map((f) => f.key),
    ...(id === "instrument" && mode === "backtest" ? ["period.from", "period.to"] : []),
    ...(id === "datasets" ? datasets.map((d) => `datasets.${d.split("@")[0]}`) : []),
  ];
  const editedIn = (id: string) => keysOf(id).filter((k) => editedKeys.has(k)).length;

  const run = () => {
    const json = JSON.stringify(body);
    // One key per form while its values stay the same: a second press gets the first job (AC-14).
    if (sent.current?.json !== json) sent.current = { key: crypto.randomUUID(), json };
    submit.mutate(
      { body, key: sent.current.key },
      { onSuccess: (job) => navigate(`/jobs/${encodeURIComponent(job.job_id)}`) },
    );
  };
  const confirm = () => {
    setStarting(null);
    startLive.mutate(liveBody(origin, { mode, signals, values, period, datasets }), {
      onSuccess: (started) =>
        started.detail ? setStarting(started.run_id) : navigate(`/runs/${started.run_id}`),
      onSettled: () => setConfirming(false),
    });
  };
  // Back to the values the page opened with, never a job's values (fixes AC-11, D-6).
  const undoAll = () => {
    setValues(start.values);
    setPeriod(start.period);
    setDatasets(start.datasets);
  };
  const title = name ? `${type.type} / ${name}` : `${type.type} · ${t("defaults")}`;
  const startsFrom =
    from.kind === "config"
      ? t("starts_from_config", { file: `strategies/${type.type}/${name}.json` })
      : from.kind === "rerun"
        ? t("starts_from_run", { run: from.runId })
        : t("starts_from_defaults");

  return (
    <>
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <header className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <h1 className="text-base font-semibold">
              {from.kind === "rerun" ? t("launch_title_rerun") : t("launch_title_new")}{" "}
              <span translate="no" className="text-muted-foreground">
                {title}
              </span>
            </h1>
            {tier && <TierBadge tier={tier.tier} runs={tier.runs} />}
            <div className="ml-auto flex items-center gap-2">
              <Button
                variant="ghost"
                title={t("undo_all_hint")}
                disabled={editedKeys.size === 0}
                onClick={undoAll}
              >
                {t("undo_all_edits")}
              </Button>
              <SaveConfigDialog type={type.type} config={config} period={period} />
              {from.kind === "config" && tier?.saved === true && (
                <DeleteConfig type={type.type} name={name} />
              )}
            </div>
          </div>
          <p className="text-xs text-muted-foreground" translate="no">
            {type.type} v{type.version} · {startsFrom} · {t("names_are_keys")}
          </p>
          {from.kind !== "rerun" && (
            <div className="flex flex-col gap-1 pt-1">
              <Segmented
                label={t("launch_mode")}
                options={(["backtest", "live", "signal"] as const).map((m) => ({
                  text: t(`mode_${m}` as Key),
                  pressed: mode === m,
                  pick: () => setMode(m),
                }))}
              />
              <p className="text-xs text-muted-foreground">{t(`mode_note_${mode}` as Key)}</p>
            </div>
          )}
        </header>
        {from.kind === "rerun" && (
          <div className="rounded-sm border bg-surface-2 px-4 py-2 text-sm">
            <p>
              <RotateCcw aria-hidden="true" className="mr-2 inline size-3.5" />
              {t("rerun_of")}{" "}
              <Link to={`/runs/${from.runId}`} className="font-mono text-xs underline">
                {from.runId}
              </Link>
              : {t("rerun_same", { seed: ready.seed ?? 0 })}
            </p>
            <p className="text-xs text-muted-foreground">{t("rerun_hint")}</p>
          </div>
        )}
        {unknown.length > 0 && (
          <section
            aria-label={t("unknown_title")}
            className="flex flex-col gap-2 rounded-sm bg-error-bg px-4 py-3 text-sm text-error"
          >
            <p>✕ {t("unknown_title")}</p>
            <ul className="flex flex-col gap-1">
              {unknown.map((k) => (
                <li key={k} className="flex flex-wrap items-center gap-3">
                  <code translate="no" className="font-mono text-xs break-all">
                    {plain(k)} = {JSON.stringify(getPath(values, k))}
                  </code>
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={t("remove_key", { key: plain(k) })}
                    onClick={() => setValues(setPath(values, k, undefined))}
                  >
                    {t("remove")}
                  </Button>
                </li>
              ))}
            </ul>
          </section>
        )}
        <nav aria-label={t("groups")} className="flex flex-wrap gap-2">
          {groups.map((id) => {
            const n = editedIn(id);
            return (
              <a
                key={id}
                href={`#group-${id}`}
                className={`rounded-sm border px-2 py-1 text-xs ${n > 0 ? "border-primary" : ""}`}
              >
                {groupLabel(id, t)}
                {n > 0 && ` · ${t("n_edited", { n })}`}
              </a>
            );
          })}
        </nav>
        {groups.map((id) => {
          const own = shown.filter((f) => f.group === id);
          const n = editedIn(id);
          const count = keysOf(id).length;
          const params = !(FIXED_GROUPS as readonly string[]).includes(id) && id !== "other";
          return (
            <section
              key={id}
              id={`group-${id}`}
              aria-labelledby={`heading-${id}`}
              className="flex flex-col gap-2"
            >
              <h2
                id={`heading-${id}`}
                className="flex flex-wrap items-baseline gap-2 text-sm font-semibold"
              >
                {groupLabel(id, t)}
                <span className="text-xs font-normal text-muted-foreground">
                  {[
                    id === "demo" ? null : t("n_fields", { n: count }),
                    n > 0 ? t("n_edited", { n }) : null,
                    params ? t("params_of", { type: type.type }) : null,
                    id === "datasets" ? t("versions_from_data") : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </h2>
              <div className="rounded-sm border bg-surface">
                {id === "costs" && mode === "live" && (
                  <NoteRow label="costs" note={t("live_costs_note")} />
                )}
                {id === "demo" && mode !== "backtest" && (
                  <DemoRows
                    mode={mode}
                    signals={signals}
                    check={check.text}
                    onSignals={setSignals}
                  />
                )}
                {!(id === "costs" && mode === "live") &&
                  own.map((f) => (
                    <FieldRow
                      key={f.key}
                      field={
                        id === "account" && mode !== "backtest"
                          ? { ...f, description: t("live_account_note") }
                          : f
                      }
                      type={type.type}
                      value={getPath(values, f.key)}
                      start={getPath(start.values, f.key)}
                      problem={wrong[f.key]}
                      symbols={symbols}
                      onChange={(v) =>
                        setValues((old) => setValue(fields, old, f.key, v, start.values))
                      }
                    />
                  ))}
                {id === "instrument" && mode !== "backtest" && (
                  <NoteRow label="period" note={t("live_period_note")} />
                )}
                {id === "instrument" &&
                  mode === "backtest" &&
                  (["from", "to"] as const).map((edge) => (
                    <PeriodRow
                      key={edge}
                      type={type.type}
                      edge={edge}
                      value={period[edge]}
                      start={start.period[edge]}
                      problem={wrong[`period.${edge}`]}
                      server={
                        prices.data ? prices.data.server_time : prices.isError ? null : undefined
                      }
                      onChange={(day) => setPeriod((old) => ({ ...old, [edge]: day }))}
                    />
                  ))}
                {id === "datasets" &&
                  (datasets.length === 0 ? (
                    <p className="px-4 py-3 text-sm text-muted-foreground">{t("datasets_none")}</p>
                  ) : (
                    datasets.map((d, i) => (
                      <DatasetRow
                        key={d.split("@")[0]}
                        type={type.type}
                        choice={d}
                        start={start.datasets[i] ?? d}
                        meta={meta.data?.datasets.find((x) => x.name === d.split("@")[0])}
                        onChange={(c) => setDatasets((old) => old.map((x, j) => (j === i ? c : x)))}
                      />
                    ))
                  ))}
              </div>
            </section>
          );
        })}
      </div>
      <div className="flex flex-col gap-4 self-start">
        <Summary
          mode={mode}
          account={account.data}
          refusal={check.refusal}
          type={type.type}
          version={type.version}
          name={name}
          from={from}
          values={values}
          period={period}
          edited={editedKeys.size}
          wrong={Object.keys(wrong).length + unknown.length}
          error={mode === "backtest" ? submit.error : startLive.error}
          pending={mode === "backtest" ? submit.isPending : startLive.isPending}
          onRun={mode === "backtest" ? run : () => setConfirming(true)}
          starting={mode === "backtest" ? null : starting}
        />
        {mode !== "backtest" && <DemoAccountPanel />}
      </div>
      {mode !== "backtest" && (
        <StartLiveDialog
          open={confirming}
          mode={mode}
          strategy={name ? `${type.type}/${name}` : type.type}
          pending={startLive.isPending}
          onOpenChange={setConfirming}
          onConfirm={confirm}
        />
      )}
    </>
  );
}

/** Launch: the strategy tree, the form and the summary panel (B4-launcher AC-1–AC-16, AC-20,
 * AC-41); only where the API allows writes (AC-46). */
export function LaunchPage() {
  const t = useT();
  const access = useAccess();
  const [search] = useSearchParams();
  if (access.isPending)
    return (
      <div role="status" aria-busy="true" aria-label={t("loading")} className="p-6">
        <Skeleton className="h-6 w-64" />
      </div>
    );
  if (access.data !== true) return <p className="p-6 text-sm">{t("launch_tunnel_only")}</p>;
  const entry = entryOf(search);
  return (
    <div className="flex flex-1 flex-col lg:flex-row">
      <Tree entry={entry} />
      <main className="flex min-w-0 flex-1 flex-col gap-5 p-5 xl:flex-row">
        {entry ? (
          <Loader key={search.toString()} entry={entry} />
        ) : (
          <div className="flex flex-col gap-1">
            <h1 className="text-base font-semibold">{t("launch_title_new")}</h1>
            <p className="text-sm text-muted-foreground">{t("launch_pick")}</p>
          </div>
        )}
      </main>
    </div>
  );
}
