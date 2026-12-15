import { ApiError, type MtAccount } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { type Translate, useT } from "@/lib/i18n";
import { getPath, type Mode, type Period, type Values } from "./form";

export type Start =
  | { kind: "config"; name: string }
  | { kind: "defaults" }
  | { kind: "rerun"; runId: string };

const num = (v: unknown, digits: number) =>
  typeof v === "number" ? v.toFixed(digits) : String(v ?? "–");

function riskText(values: Values, t: Translate): string {
  const mode = getPath(values, "risk.mode");
  if (mode === "percent")
    return t("risk_percent", { percent: num(getPath(values, "risk.percent"), 2) });
  if (mode === "money") return t("risk_money", { money: num(getPath(values, "risk.money"), 2) });
  return t("risk_fixed", { volume: num(getPath(values, "risk.volume"), 2) });
}

function editedText(n: number, from: Start, t: Translate): string {
  if (from.kind === "config") return t("edited_from_config", { n, name: from.name });
  if (from.kind === "rerun") return t("edited_from_run", { n, run: from.runId });
  return t("edited_from_defaults", { n });
}

/** The summary panel: what Run sends, what is wrong and the API's refusal (AC-11, AC-16). */
export function Summary({
  type,
  version,
  name,
  from,
  values,
  period,
  edited,
  wrong,
  error,
  pending,
  onRun,
  mode = "backtest",
  account,
  refusal = null,
  starting = null,
}: {
  type: string;
  version: number;
  /** The config name; empty for a type's defaults (D-2). */
  name: string;
  from: Start;
  values: Values;
  period: Period;
  edited: number;
  wrong: number;
  error: unknown;
  pending: boolean;
  onRun: () => void;
  /** Live and Signal show the account in place of the period (B3-live-launcher AC-10). */
  mode?: Mode;
  account?: MtAccount;
  /** Why live mode refuses the account; the button stays disabled (AC-8). */
  refusal?: string | null;
  /** The run ID of a start the API answered 202: the run is still starting (live-start AC-4). */
  starting?: string | null;
}) {
  const t = useT();
  const instruments = getPath(values, "instruments");
  const timeframes = getPath(values, "timeframes");
  const symbol = Array.isArray(instruments) ? instruments.join(", ") : "–";
  const frames = Array.isArray(timeframes) ? timeframes.join(" + ") : "–";
  const accountText = account
    ? `${account.server} · ${account.login} · ${account.trade_mode === "demo" ? "demo" : account.trade_mode}`
    : "—";
  const rows: [string, string][] = [
    [t("summary_strategy"), `${type} v${version} / ${name || t("defaults")}`],
    [t("summary_instrument"), `${symbol} · ${frames}`],
    mode === "backtest"
      ? [t("summary_period"), `${period.from || "–"} – ${period.to || "–"}`]
      : [t("summary_account"), accountText],
    [t("summary_risk"), riskText(values, t)],
    [t("summary_edited"), editedText(edited, from, t)],
  ];
  const refused = error instanceof ApiError ? error : null;
  return (
    <aside className="flex flex-col gap-3 self-start rounded-sm border bg-surface p-4 xl:w-70 xl:shrink-0">
      <h2 className="text-sm font-semibold">
        {mode === "live"
          ? t("summary_live")
          : mode === "signal"
            ? t("summary_signal")
            : from.kind === "rerun"
              ? t("launch_title_rerun")
              : t("summary_backtest")}
      </h2>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd translate="no" className="break-words tabular-nums">
              {v}
            </dd>
          </div>
        ))}
      </dl>
      {wrong > 0 && <p className="text-xs text-error">✕ {t("summary_wrong", { n: wrong })}</p>}
      {refused && (
        <p role="alert" className="rounded-sm bg-error-bg px-3 py-2 text-sm break-words text-error">
          {refused.status === null
            ? t(mode === "backtest" ? "job_no_answer" : "start_no_answer")
            : t("job_refused", { detail: refused.detail ?? "", status: refused.status })}
        </p>
      )}
      {starting && (
        <p role="status" className="rounded-sm bg-surface-2 px-3 py-2 text-sm break-words">
          {t("start_still", { run: starting })}
        </p>
      )}
      {mode === "live" && refusal && <p className="text-xs break-words text-error">{refusal}</p>}
      <Button
        disabled={wrong > 0 || pending || (mode === "live" && refusal !== null)}
        onClick={onRun}
      >
        {mode === "live"
          ? t("start_live_run")
          : mode === "signal"
            ? t("start_signal_run")
            : from.kind === "rerun"
              ? t("run_rerun")
              : t("run_backtest")}
      </Button>
    </aside>
  );
}
